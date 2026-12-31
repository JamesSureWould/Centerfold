"""Async recurring download scheduler supporting per-person, per-source, and direct URL schedules."""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import urlparse

from app.classifier.stage1_rules import is_aggregator_source_name
from app.db.repositories import PeopleRepository, ScheduleRepository
from app.services.download_profiles import DownloadProfilesStore
from app.services.downloader import ToolChoice, validate_download_url
from app.services.worker import BackgroundWorker

logger = logging.getLogger("centerfold.scheduler")

# External ID providers that map cleanly to social/downloadable source URLs
_SOURCE_PROVIDER_HINTS: dict[str, set[str]] = {
    "instagram": {"instagram"},
    "twitter": {"twitter", "x"},
    "reddit": {"reddit"},
    "tiktok": {"tiktok"},
    "youtube": {"youtube"},
    "redgifs": {"redgifs"},
    "patreon": {"patreon"},
}


def _url_matches_source(
    url: str,
    source_slug: str,
    profiles: DownloadProfilesStore | None = None,
) -> bool:
    slug = source_slug.strip().lower()
    if not slug or slug == "default":
        return True
    host = (urlparse(url).hostname or "").strip().lower()
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return False
    if profiles is not None:
        prof = profiles.get_profile(slug)
        if prof and prof.get("domains"):
            for dom in prof["domains"]:
                if host == dom or host.endswith(f".{dom}"):
                    return True
            return False
    return slug in host


class DownloadScheduler:
    """
    Background loop checking SQLite `download_schedules` for due schedules and enqueuing
    download jobs onto `BackgroundWorker` with per-source profiles and optional item caps.
    """

    def __init__(
        self,
        *,
        schedules_repo: ScheduleRepository,
        people_repo: PeopleRepository,
        worker: BackgroundWorker,
        download_profiles: DownloadProfilesStore | None = None,
        poll_interval_sec: float = 30.0,
    ) -> None:
        self.schedules_repo = schedules_repo
        self.people_repo = people_repo
        self.worker = worker
        self.download_profiles = download_profiles
        self.poll_interval_sec = max(1.0, float(poll_interval_sec))

        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop(), name="centerfold-download-scheduler")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.run_due_schedules()
            except Exception:
                logger.exception("Scheduler tick failed.")
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.poll_interval_sec)
            except asyncio.TimeoutError:
                pass

    def resolve_schedule_targets(
        self,
        schedule: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """
        Resolve a schedule into concrete download target descriptors:
        [{"url": ..., "person_id": ..., "person_name": ..., "source_override": ...}, ...]
        """
        scope = str(schedule["scope_type"])
        source_slug = schedule.get("source_slug")
        explicit_urls: list[str] = [str(u).strip() for u in (schedule.get("urls") or []) if str(u).strip()]

        # Explicit URLs always work for url scope, or as overrides for person/source schedules
        if explicit_urls:
            targets: list[dict[str, Any]] = []
            person_id = schedule.get("person_id")
            person_name = schedule.get("person_name")
            effective_override = (
                None if (not source_slug or is_aggregator_source_name(source_slug)) else source_slug
            )
            for u in explicit_urls:
                clean_url, _ = validate_download_url(u)
                targets.append(
                    {
                        "url": clean_url,
                        "person_id": person_id,
                        "person_name": person_name,
                        "source_override": effective_override,
                    }
                )
            return targets

        if scope == "person":
            person_id = schedule.get("person_id")
            if person_id is None:
                return []
            person = self.people_repo.get_person(int(person_id))
            return self._extract_person_urls(person, source_slug=source_slug)

        if scope == "source" and source_slug:
            # Pull matching linked source URLs across all followed people (or all people if none followed)
            followed_page = self.people_repo.list_people_paginated(
                followed_only=True,
                page=1,
                page_size=200,
            )
            candidates = followed_page["items"]
            if not candidates:
                candidates = self.people_repo.list_people_paginated(page=1, page_size=200)["items"]

            targets = []
            seen_urls: set[str] = set()
            for person in candidates:
                for entry in self._extract_person_urls(person, source_slug=source_slug):
                    if entry["url"] not in seen_urls:
                        seen_urls.add(entry["url"])
                        targets.append(entry)
            return targets

        return []

    def _extract_person_urls(
        self,
        person: dict[str, Any],
        *,
        source_slug: str | None = None,
    ) -> list[dict[str, Any]]:
        from app.services.person_sources import detect_source_from_external_id

        allowed_providers = (
            _SOURCE_PROVIDER_HINTS.get(source_slug.lower(), {source_slug.lower()})
            if source_slug
            else None
        )
        targets: list[dict[str, Any]] = []
        seen: set[str] = set()
        for ext in person.get("external_ids") or []:
            provider = str(ext.get("provider") or "").strip().lower()
            detected = detect_source_from_external_id(
                provider=provider,
                external_id=str(ext.get("external_id") or ""),
                url=ext.get("url"),
                download_profiles=self.download_profiles,
            )
            if detected is None:
                continue
            if source_slug:
                matched_prov = allowed_providers is not None and (
                    provider in allowed_providers or detected.source_slug == source_slug.lower()
                )
                matched_host = _url_matches_source(detected.url, source_slug, self.download_profiles)
                if not (matched_prov or matched_host):
                    continue
            if detected.url in seen:
                continue
            seen.add(detected.url)
            raw_override = source_slug or detected.source_slug
            effective_override = (
                None if (not raw_override or is_aggregator_source_name(raw_override)) else raw_override
            )
            targets.append(
                {
                    "url": detected.url,
                    "person_id": int(person["id"]),
                    "person_name": str(person["display_name"]),
                    "source_override": effective_override,
                }
            )
        return targets

    async def trigger_schedule(self, schedule_id: int) -> dict[str, Any]:
        """Run a single schedule immediately, enqueuing jobs onto BackgroundWorker and updating run timestamps."""
        schedule = self.schedules_repo.get_schedule(schedule_id)
        try:
            targets = self.resolve_schedule_targets(schedule)
            if not targets:
                updated = self.schedules_repo.record_run(
                    schedule_id,
                    status="skipped",
                    job_ids=[],
                    error="No downloadable URLs found for this schedule's person/source.",
                )
                return {
                    "schedule": updated,
                    "queued_jobs": [],
                    "message": "No downloadable URLs matched this schedule.",
                }

            tool: ToolChoice = schedule.get("tool") or "auto"
            max_items_override = schedule.get("max_items_override")
            queued_jobs: list[dict[str, Any]] = []

            for target in targets:
                jobs = await self.worker.enqueue_downloads(
                    urls=[target["url"]],
                    person_id=target["person_id"],
                    person_name=target["person_name"],
                    source_override=target["source_override"],
                    tool=tool,
                    max_items_override=max_items_override,
                    schedule_id=schedule_id,
                )
                queued_jobs.extend(jobs)

            job_ids = [str(j["id"]) for j in queued_jobs]
            updated = self.schedules_repo.record_run(
                schedule_id,
                status="queued",
                job_ids=job_ids,
                error=None,
            )
            return {
                "schedule": updated,
                "queued_jobs": queued_jobs,
                "message": f"Queued {len(queued_jobs)} scheduled download job(s).",
            }
        except Exception as exc:
            logger.exception("Failed running schedule %d", schedule_id)
            updated = self.schedules_repo.record_run(
                schedule_id,
                status="error",
                job_ids=[],
                error=str(exc),
            )
            return {
                "schedule": updated,
                "queued_jobs": [],
                "message": f"Schedule run failed: {exc}",
            }

    async def run_due_schedules(self) -> list[dict[str, Any]]:
        due = self.schedules_repo.list_due_schedules()
        outcomes: list[dict[str, Any]] = []
        for sched in due:
            outcomes.append(await self.trigger_schedule(int(sched["id"])))
        return outcomes
