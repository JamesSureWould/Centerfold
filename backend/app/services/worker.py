"""SQLite-backed asynchronous background worker with per-domain rate limiting and retry scheduling."""

from __future__ import annotations

import asyncio
import logging
import shutil
import threading
import time
from typing import Any

from app.db.repositories import JobRepository
from app.services.downloader import (
    DownloadCancelledError,
    DownloadExecutionError,
    DownloadRunner,
    ToolChoice,
    detect_tool,
    validate_download_url,
)
from app.services.scanner import LibraryScanner
from app.services.staging import StagingPipeline

logger = logging.getLogger("centerfold.worker")


class BackgroundWorker:
    """
    Runs queued SQLite jobs (library scans & downloads) off the main event loop:
      - Persistent SQLite queue survives restarts
      - Per-domain rate limiting between download executions
      - Automatic exponential-backoff retries up to max_attempts
      - Live stdout/stderr log streaming into job_logs
    """

    def __init__(
        self,
        *,
        jobs_repo: JobRepository,
        scanner: LibraryScanner,
        downloader: DownloadRunner | None = None,
        staging: StagingPipeline | None = None,
        download_profiles: Any | None = None,
        rate_limit_sec: float = 2.0,
        default_max_attempts: int = 3,
        retry_backoff_sec: float = 10.0,
        poll_interval_sec: float = 1.0,
    ) -> None:
        self.jobs_repo = jobs_repo
        self.scanner = scanner
        self.downloader = downloader
        self.staging = staging
        self.download_profiles = download_profiles
        self.rate_limit_sec = max(0.0, float(rate_limit_sec))
        self.default_max_attempts = max(1, int(default_max_attempts))
        self.retry_backoff_sec = max(0.1, float(retry_backoff_sec))
        self.poll_interval_sec = max(0.1, float(poll_interval_sec))

        self._wake_event = asyncio.Event()
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._domain_last_run: dict[str, float] = {}
        self._active_cancellations: dict[str, threading.Event] = {}

    async def start(self) -> None:
        recovered = self.jobs_repo.recover_stale_running_jobs()
        if recovered:
            logger.warning("Recovered %d stale running job(s) from previous shutdown.", recovered)
        self._stop_event.clear()
        self._wake_event.set()
        self._task = asyncio.create_task(self._loop(), name="centerfold-background-worker")

    async def stop(self) -> None:
        self._stop_event.set()
        for cancel_event in list(self._active_cancellations.values()):
            cancel_event.set()
        self._wake_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def notify(self) -> None:
        """Wake the polling loop immediately when a job is enqueued or requeued."""
        self._wake_event.set()

    async def enqueue_scan(
        self,
        *,
        prune_missing: bool = True,
        force_thumbnails: bool = False,
        sync: bool = False,
    ) -> dict[str, Any]:
        payload = {
            "prune_missing": prune_missing,
            "force_thumbnails": force_thumbnails,
        }
        job = self.jobs_repo.create_job("scan", payload=payload, max_attempts=1)
        job_id = str(job["id"])

        if sync:
            await self._execute_job(job_id)
            return self.jobs_repo.get_job(job_id, include_logs=True)

        self.notify()
        return job

    async def enqueue_downloads(
        self,
        *,
        urls: list[str],
        person_id: int | None = None,
        person_name: str | None = None,
        source_override: str | None = None,
        tool: ToolChoice = "auto",
        max_attempts: int | None = None,
        max_items: int | None = None,
        max_items_override: int | None = None,
        schedule_id: int | None = None,
        sync: bool = False,
    ) -> list[dict[str, Any]]:
        """Validate one or more URLs and enqueue a dedicated SQLite download job for each."""
        if not urls:
            raise ValueError("Provide at least one download URL.")

        created_jobs: list[dict[str, Any]] = []
        attempts = max_attempts if max_attempts is not None else self.default_max_attempts

        # Distinguish explicit unlimited (max_items == 0) vs explicit cap (> 0) vs profile default (None)
        explicit_unlimited = max_items is not None and int(max_items) == 0
        explicit_cap: int | None = None
        if max_items is not None and int(max_items) > 0:
            explicit_cap = max(1, min(int(max_items), 10000))
        elif max_items_override is not None and int(max_items_override) > 0:
            explicit_cap = max(1, min(int(max_items_override), 10000))

        # Validate every URL before creating any jobs so bad batches fail atomically
        validated: list[tuple[str, str, str, str | None, int | None]] = []
        for raw in urls:
            clean_url, host = validate_download_url(raw)
            profile = (
                self.download_profiles.resolve_for_url(clean_url, source_override=source_override)
                if self.download_profiles is not None
                else None
            )
            effective_preferred: ToolChoice = tool
            if effective_preferred == "auto" and profile is not None and profile.preferred_tool != "auto":
                effective_preferred = profile.preferred_tool
            resolved_tool = detect_tool(clean_url, preferred=effective_preferred)

            if explicit_unlimited:
                effective_max: int | None = None
            elif explicit_cap is not None:
                effective_max = explicit_cap
            else:
                effective_max = profile.max_items if profile is not None else None

            validated.append((clean_url, host, resolved_tool, profile.slug if profile else None, effective_max))

        for clean_url, host, resolved_tool, profile_slug, effective_max in validated:
            payload = {
                "url": clean_url,
                "domain": host,
                "requested_tool": tool,
                "resolved_tool": resolved_tool,
                "profile_slug": profile_slug,
                "max_items": effective_max,
                "max_items_override": explicit_cap,
                "effective_max_items": effective_max,
                "unlimited": explicit_unlimited,
                "schedule_id": schedule_id,
                "person_id": person_id,
                "person_name": person_name.strip() if person_name and person_name.strip() else None,
                "source_override": source_override.strip() if source_override and source_override.strip() else None,
            }
            job = self.jobs_repo.create_job(
                "download",
                payload=payload,
                max_attempts=attempts,
                target_domain=host,
                max_items=effective_max,
            )
            cap_note = (
                f", max_items={effective_max}"
                if effective_max is not None
                else ", max_items=unlimited"
            )
            prof_note = f", profile={profile_slug}" if profile_slug else ""
            self.jobs_repo.append_log(
                str(job["id"]),
                f"Queued {resolved_tool} download for {clean_url} (domain={host}{prof_note}{cap_note}, max_attempts={attempts}).",
                level="INFO",
            )
            created_jobs.append(job)

        if sync:
            completed: list[dict[str, Any]] = []
            for job in created_jobs:
                await self._execute_job(str(job["id"]))
                completed.append(self.jobs_repo.get_job(str(job["id"]), include_logs=True))
            return completed

        self.notify()
        return created_jobs

    async def retry_job(self, job_id: str) -> dict[str, Any]:
        job = self.jobs_repo.requeue_job(job_id)
        self.notify()
        return job

    async def cancel_job(self, job_id: str) -> dict[str, Any]:
        cancel_event = self._active_cancellations.get(job_id)
        if cancel_event is not None:
            cancel_event.set()
        return self.jobs_repo.cancel_job(job_id)

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            next_job = self.jobs_repo.claim_next_ready_job()
            if next_job is not None:
                await self._execute_job(str(next_job["id"]))
                continue

            self._wake_event.clear()
            try:
                await asyncio.wait_for(self._wake_event.wait(), timeout=self.poll_interval_sec)
            except asyncio.TimeoutError:
                pass

    async def _apply_domain_rate_limit(
        self,
        job_id: str,
        domain: str | None,
        cancel_event: threading.Event | None = None,
    ) -> bool:
        if not domain or self.rate_limit_sec <= 0:
            return not (cancel_event is not None and cancel_event.is_set())
        last_run = self._domain_last_run.get(domain)
        if last_run is not None:
            elapsed = time.monotonic() - last_run
            wait_sec = self.rate_limit_sec - elapsed
            if wait_sec > 0.05:
                self.jobs_repo.append_log(
                    job_id,
                    f"Rate limit active for '{domain}': waiting {wait_sec:.1f}s before launch.",
                    level="INFO",
                )
                deadline = time.monotonic() + wait_sec
                while time.monotonic() < deadline:
                    if cancel_event is not None and cancel_event.is_set():
                        return False
                    await asyncio.sleep(min(0.2, max(0.01, deadline - time.monotonic())))
        if cancel_event is not None and cancel_event.is_set():
            return False
        self._domain_last_run[domain] = time.monotonic()
        return True

    async def _execute_job(self, job_id: str) -> None:
        job = self.jobs_repo.get_job(job_id, include_logs=False)
        if job["status"] not in ("queued", "running"):
            return

        job_type = job["job_type"]
        payload = job.get("payload") or {}

        try:
            if job_type == "scan":
                self.jobs_repo.mark_running(job_id, total=0, increment_attempt=True)
                result = await asyncio.to_thread(
                    self.scanner.scan,
                    job_id=job_id,
                    prune_missing=bool(payload.get("prune_missing", True)),
                    force_thumbnails=bool(payload.get("force_thumbnails", False)),
                )
                self.jobs_repo.mark_completed(job_id, result)
                return

            if job_type == "download":
                await self._execute_download_job(job_id, job, payload)
                return

            raise NotImplementedError(f"Job type '{job_type}' is not implemented.")
        except Exception as exc:
            logger.exception("Background job %s failed", job_id)
            self.jobs_repo.append_log(job_id, f"Fatal error: {exc}", level="ERROR")
            self.jobs_repo.mark_failed(job_id, str(exc))

    async def _execute_download_job(
        self,
        job_id: str,
        job: dict[str, Any],
        payload: dict[str, Any],
    ) -> None:
        if self.downloader is None or self.staging is None:
            raise RuntimeError("Download runner and staging pipeline are not configured on BackgroundWorker.")

        url = str(payload.get("url") or "")
        domain = payload.get("domain") or job.get("target_domain")
        requested_tool: ToolChoice = payload.get("requested_tool") or "auto"
        source_override = payload.get("source_override")
        unlimited = bool(payload.get("unlimited", False))
        job_max_items = job.get("max_items")
        max_items_override = (
            None
            if unlimited
            else (
                job_max_items
                if job_max_items is not None
                else payload.get("max_items_override")
            )
        )
        profile = (
            self.download_profiles.resolve_for_url(url, source_override=source_override)
            if self.download_profiles is not None
            else None
        )
        effective_preferred: ToolChoice = requested_tool
        if effective_preferred == "auto" and profile is not None and profile.preferred_tool != "auto":
            effective_preferred = profile.preferred_tool
        resolved_tool = detect_tool(url, preferred=effective_preferred)

        cancel_event = threading.Event()
        self._active_cancellations[job_id] = cancel_event

        def _cleanup_inbox() -> None:
            try:
                staging_dir = self.downloader.storage.resolve_inbox_job_dir(job_id)  # type: ignore[union-attr]
                if staging_dir.exists():
                    shutil.rmtree(staging_dir, ignore_errors=True)
            except Exception:
                pass

        def _log(msg: str, level: str = "INFO") -> None:
            self.jobs_repo.append_log(job_id, msg, level=level)

        try:
            proceed = await self._apply_domain_rate_limit(job_id, domain, cancel_event=cancel_event)
            current_state = self.jobs_repo.get_job(job_id, include_logs=False)
            if not proceed or cancel_event.is_set() or current_state["status"] == "cancelled":
                _cleanup_inbox()
                return

            self.jobs_repo.mark_running(job_id, total=0, increment_attempt=True)

            updated_job = self.jobs_repo.get_job(job_id, include_logs=False)
            if updated_job["status"] == "cancelled" or cancel_event.is_set():
                _cleanup_inbox()
                return
            attempt = int(updated_job.get("attempt_count", 1))
            max_attempts = int(updated_job.get("max_attempts", self.default_max_attempts))

            _log(f"Attempt {attempt}/{max_attempts} using {resolved_tool} for {url}")

            outcome = await asyncio.to_thread(
                self.downloader.run,
                job_id=job_id,
                url=url,
                tool=resolved_tool,
                profile=profile,
                max_items_override=max_items_override,
                unlimited=unlimited,
                cancel_event=cancel_event,
                log_callback=_log,
            )

            post_dl_state = self.jobs_repo.get_job(job_id, include_logs=False)
            if cancel_event.is_set() or post_dl_state["status"] == "cancelled":
                _log("Skipping staging because job was cancelled.", "WARNING")
                _cleanup_inbox()
                return

            staging_result = await self.staging.process_job_inbox(
                job_id=job_id,
                submitted_url=url,
                person_id=payload.get("person_id"),
                person_name=payload.get("person_name"),
                source_override=source_override,
                cleanup_inbox=True,
                log_callback=_log,
            )
            result_summary = {
                "tool": outcome.tool,
                "used_cookies": outcome.used_cookies,
                "profile_slug": outcome.profile_slug,
                "max_items_applied": outcome.max_items_applied,
                "reached_item_limit": outcome.reached_item_limit,
                "skipped_archived": outcome.skipped_archived,
                **staging_result,
            }
            self.jobs_repo.mark_completed(job_id, result_summary)
        except DownloadCancelledError:
            _log("Download job cancelled and partial staging cleaned up.", "WARNING")
            _cleanup_inbox()
            self.jobs_repo.cancel_job(job_id)
        except DownloadExecutionError as exc:
            post_err_state = self.jobs_repo.get_job(job_id, include_logs=False)
            if cancel_event.is_set() or post_err_state["status"] == "cancelled":
                _log("Download stopped after cancellation request.", "WARNING")
                _cleanup_inbox()
                return
            _log(str(exc), "ERROR")
            if exc.retryable and attempt < max_attempts:
                delay = self.retry_backoff_sec * (2 ** (attempt - 1))
                _log(
                    f"Scheduling retry {attempt + 1}/{max_attempts} in {delay:.1f}s.",
                    "WARNING",
                )
                self.jobs_repo.schedule_retry(job_id, error_message=str(exc), delay_seconds=delay)
            else:
                self.jobs_repo.mark_failed(job_id, str(exc))
        finally:
            self._active_cancellations.pop(job_id, None)
