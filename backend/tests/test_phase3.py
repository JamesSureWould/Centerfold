"""Phase 3 tests covering tool routing, URL validation, cookies.txt, staging sidecar pipeline, SHA-256 dedupe, and retries."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.classifier.base import ClassificationInput, ClassificationResult, ClassificationStage
from app.classifier.pipeline import ClassificationPipeline
from app.classifier.stage1_rules import SourceRule, Stage1RulesClassifier, build_clean_filename
from app.db.database import Database
from app.db.repositories import JobRepository, MediaRepository, PeopleRepository
from app.services.cookies import delete_cookies_file, get_cookies_status, save_cookies_file
from app.services.downloader import (
    DownloadCancelledError,
    DownloadExecutionError,
    DownloadRunOutcome,
    DownloadRunner,
    InvalidDownloadUrlError,
    detect_tool,
    validate_download_url,
)
from app.services.media_processor import MediaProcessor, normalize_original_date
from app.services.scanner import LibraryScanner
from app.services.staging import StagingPipeline, load_sidecar_metadata
from app.services.worker import BackgroundWorker
from app.storage import StorageManager


class _StaticStage1Stub(Stage1RulesClassifier):
    """Deterministic Stage 1 stub used in stdlib-only test environments without PyYAML."""

    def __init__(self, sources_yaml_path: Path) -> None:
        self.sources_yaml_path = sources_yaml_path
        self._rules = [
            SourceRule(
                slug="playboy",
                name="Playboy",
                category="publication",
                priority=100,
                domains=["playboy.com"],
                keywords=["playboy", "playmate"],
                patterns=[r"(?i)\bplayboy\b"],
            ),
            SourceRule(
                slug="reddit",
                name="Reddit",
                category="social",
                priority=58,
                domains=["reddit.com", "i.redd.it"],
                keywords=["reddit"],
                patterns=[r"(?i)\br/[a-z0-9_]{2,32}\b"],
            ),
            SourceRule(
                slug="instagram",
                name="Instagram",
                category="social",
                priority=65,
                domains=["instagram.com"],
                keywords=["instagram"],
                patterns=[r"(?i)\binstagram\b"],
            ),
        ]
        self._last_mtime = 0.0

    def reload_if_changed(self) -> None:
        return


class _MockStage2LLM(ClassificationStage):
    """Verifies Stage 2 extension hook runs cleanly when Stage 1 returns None."""

    stage_name = "stage2_llm"

    async def classify(self, item: ClassificationInput) -> ClassificationResult | None:
        if item.title and "llm-hint-vogue" in item.title.lower():
            return ClassificationResult(
                source_slug="vogue",
                source_name="Vogue",
                source_category="publication",
                stage=self.stage_name,
                confidence=0.88,
                matched_rule="llm_vogue",
                matched_reason="Stage 2 hook matched title hint",
                clean_filename=build_clean_filename(item.filename, "Vogue"),
            )
        return None


class _FakeDownloadRunner(DownloadRunner):
    """Simulates gallery-dl/yt-dlp writing media + JSON sidecars into /media/_Inbox/<job_id>/."""

    def __init__(self, *, storage: StorageManager, cookies_path: Path, fail_first_n: int = 0) -> None:
        super().__init__(storage=storage, cookies_path=cookies_path)
        self.fail_first_n = fail_first_n
        self.calls = 0

    def run(
        self,
        *,
        job_id: str,
        url: str,
        tool: str,
        profile=None,
        max_items_override=None,
        unlimited: bool = False,
        log_callback=None,
        cancel_event=None,
    ) -> DownloadRunOutcome:  # type: ignore[override]
        self.calls += 1
        staging_dir = self.storage.resolve_inbox_job_dir(job_id)
        if self.calls <= self.fail_first_n:
            raise DownloadExecutionError("Simulated transient 429 rate limit", retryable=True, exit_code=1)

        img_path = staging_dir / "shoot_001.jpg"
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin:
            subprocess.run(
                [ffmpeg_bin, "-y", "-f", "lavfi", "-i", "color=c=crimson:s=320x240", "-frames:v", "1", str(img_path)],
                check=True,
                capture_output=True,
            )
        else:
            img_path.write_bytes(b"fake-jpeg-bytes-for-worker-test")

        sidecar = {
            "title": "Playboy Shoot December 1999",
            "webpage_url": url,
            "uploader": "pamelaanderson",
            "tags": ["editorial", "1999"],
        }
        Path(f"{img_path}.json").write_text(json.dumps(sidecar), encoding="utf-8")

        if log_callback:
            log_callback(f"[{tool}] Downloaded shoot_001.jpg + sidecar JSON", "INFO")

        return DownloadRunOutcome(
            tool=tool,  # type: ignore[arg-type]
            staging_dir=staging_dir,
            exit_code=0,
            used_cookies=self.has_cookies(),
            log_lines=1,
        )


class Phase3DownloadAndStagingTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.config_dir = self.root / "config"
        self.media_dir = self.root / "media"
        self.storage = StorageManager(self.config_dir, self.media_dir)
        self.storage.bootstrap()

        self.db = Database(self.config_dir / "centerfold.db")
        self.db.run_migrations()
        self.people = PeopleRepository(self.db)
        self.media = MediaRepository(self.db)
        self.jobs = JobRepository(self.db)
        self.processor = MediaProcessor(self.storage)
        self.scanner = LibraryScanner(
            storage=self.storage,
            people_repo=self.people,
            media_repo=self.media,
            jobs_repo=self.jobs,
            processor=self.processor,
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_url_validation_smart_tool_routing_and_cookies_argv(self) -> None:
        # Valid URL routing
        self.assertEqual(detect_tool("https://www.instagram.com/p/ABC123/"), "gallery-dl")
        self.assertEqual(detect_tool("https://x.com/user/status/123456"), "gallery-dl")
        self.assertEqual(detect_tool("https://www.reddit.com/r/celebs/comments/abc/test/"), "gallery-dl")
        self.assertEqual(detect_tool("https://www.youtube.com/watch?v=dQw4w9WgXcQ"), "yt-dlp")
        # All redgifs.com URLs route to gallery-dl
        for redgifs_url in (
            "https://www.redgifs.com/watch/exampleclip",
            "https://www.redgifs.com/search/gifs?query=editorial",
            "https://www.redgifs.com/gifs/example",
            "https://www.redgifs.com/users/creatorname",
            "https://www.redgifs.com/niches/portraits",
        ):
            self.assertEqual(detect_tool(redgifs_url), "gallery-dl")
        self.assertEqual(detect_tool("https://www.instagram.com/reel/XYZ999/"), "yt-dlp")
        # User override honored
        self.assertEqual(detect_tool("https://www.youtube.com/watch?v=abc", preferred="gallery-dl"), "gallery-dl")
        self.assertEqual(detect_tool("https://www.instagram.com/p/ABC/", preferred="yt-dlp"), "yt-dlp")

        # Dangerous / non-HTTP / bare homepage URLs rejected
        for bad in (
            "file:///etc/passwd",
            "-o /tmp/pwn",
            "javascript:alert(1)",
            "ftp://example.com/a",
            "http://bad host",
            "https://www.redgifs.com",
            "https://www.redgifs.com/",
            "https://www.reddit.com/",
        ):
            with self.assertRaises(InvalidDownloadUrlError):
                validate_download_url(bad)

        # Command builder includes --write-metadata, Reddit REST/Firefox flags, '--', and auto-attaches cookies.txt
        cookies_path = self.config_dir / "cookies.txt"
        runner = DownloadRunner(storage=self.storage, cookies_path=cookies_path)
        staging_dir = self.storage.resolve_inbox_job_dir("download-test01")

        cmd_no_cookies, used = runner.build_command(
            tool="gallery-dl",
            url="https://www.reddit.com/r/celebs/top/?t=week",
            staging_dir=staging_dir,
            max_items_override=50,
        )
        self.assertFalse(used)
        self.assertIn("--write-metadata", cmd_no_cookies)
        self.assertIn("extractor.reddit.api=rest", cmd_no_cookies)
        self.assertIn("extractor.reddit.browser=firefox", cmd_no_cookies)
        self.assertIn("--range", cmd_no_cookies)
        self.assertIn("1-50", cmd_no_cookies)
        self.assertNotIn("--cookies", cmd_no_cookies)
        self.assertEqual(cmd_no_cookies[-2], "--")

        # Explicit unlimited omits --range
        cmd_unlimited, _ = runner.build_command(
            tool="gallery-dl",
            url="https://www.reddit.com/r/celebs/top/?t=week",
            staging_dir=staging_dir,
            unlimited=True,
        )
        self.assertNotIn("--range", cmd_unlimited)

        # Save valid Netscape cookies.txt -> 0600 permissions + auto-attached to command
        sample_cookies = (
            "# Netscape HTTP Cookie File\n"
            ".instagram.com\tTRUE\t/\tTRUE\t1893456000\tsessionid\tsecret_token_123\n"
            ".reddit.com\tTRUE\t/\tTRUE\t1893456000\treddit_session\tanother_token\n"
        )
        status = save_cookies_file(cookies_path, sample_cookies)
        self.assertTrue(status["exists"])
        self.assertEqual(status["cookie_count"], 2)
        self.assertEqual(status["domain_count"], 2)
        self.assertIn("instagram.com", status["domains"])
        self.assertEqual(os.stat(cookies_path).st_mode & 0o777, 0o600)

        cmd_gdl_cookies, used_gdl = runner.build_command(
            tool="gallery-dl",
            url="https://www.reddit.com/r/celebs/",
            staging_dir=staging_dir,
        )
        self.assertTrue(used_gdl)
        self.assertIn("--cookies", cmd_gdl_cookies)
        self.assertIn(str(cookies_path), cmd_gdl_cookies)

        cmd_with_cookies, used2 = runner.build_command(
            tool="yt-dlp",
            url="https://www.youtube.com/watch?v=test123",
            staging_dir=staging_dir,
            max_items_override=25,
        )
        self.assertTrue(used2)
        self.assertIn("--write-info-json", cmd_with_cookies)
        self.assertIn("--max-downloads", cmd_with_cookies)
        self.assertIn("25", cmd_with_cookies)
        self.assertIn("--cookies", cmd_with_cookies)
        self.assertEqual(cmd_with_cookies[-2], "--")

        deleted_status = delete_cookies_file(cookies_path)
        self.assertFalse(deleted_status["exists"])
        self.assertFalse(get_cookies_status(cookies_path)["exists"])

    def test_staging_pipeline_sidecars_person_inference_dedupe_stage2_hook_and_cleanup(self) -> None:
        # Seed a person with an Instagram external_id so staging auto-infers them
        person = self.people.create_person(
            display_name="Pamela Anderson",
            aliases=["Pam Anderson"],
            external_ids=[{"provider": "instagram", "external_id": "@pamelaanderson"}],
        )

        pipeline = ClassificationPipeline(
            stage1=_StaticStage1Stub(self.storage.sources_yaml_path),
            stage2=_MockStage2LLM(),
        )
        staging = StagingPipeline(
            storage=self.storage,
            people_repo=self.people,
            media_repo=self.media,
            jobs_repo=self.jobs,
            processor=self.processor,
            classifier=pipeline,
        )

        job = self.jobs.create_job("download", payload={"url": "https://www.playboy.com/gallery/dec-1999"})
        job_id = str(job["id"])
        inbox_dir = self.storage.resolve_inbox_job_dir(job_id)

        # 1. File with Playboy sidecar + uploader matching Pamela's Instagram handle -> People/Pamela Anderson/Playboy/
        f1 = inbox_dir / "shoot_01.jpg"
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin:
            subprocess.run(
                [ffmpeg_bin, "-y", "-f", "lavfi", "-i", "color=c=darkred:s=320x240", "-frames:v", "1", str(f1)],
                check=True,
                capture_output=True,
            )
        else:
            f1.write_bytes(b"unique-image-one-payload")
        Path(f"{f1}.json").write_text(
            json.dumps({
                "title": "Playboy December 1999",
                "webpage_url": "https://www.playboy.com/gallery/dec-1999",
                "uploader": "pamelaanderson",
                "tags": ["vintage", "editorial"],
            }),
            encoding="utf-8",
        )

        # 2. Exact SHA-256 duplicate of f1 -> must be skipped!
        f2_dup = inbox_dir / "shoot_01_copy.jpg"
        shutil.copy2(f1, f2_dup)

        # 3. File matching Stage 2 LLM hook (no Stage 1 match, title has llm-hint-vogue) -> People/Pamela Anderson/Vogue/
        f3_stage2 = inbox_dir / "editorial_frame.jpg"
        f3_stage2.write_bytes(b"unique-image-stage2-payload")
        f3_stage2.with_suffix(".info.json").write_text(
            json.dumps({
                "title": "Pam Anderson llm-hint-vogue Portrait",
                "webpage_url": "https://example.org/post/999",
            }),
            encoding="utf-8",
        )

        # 4. Unattributed file (no person match) -> /media/_Unsorted/
        f4_unsorted = inbox_dir / "mystery_clip.mp4"
        f4_unsorted.write_bytes(b"unique-unattributed-clip-payload")
        f4_unsorted.with_suffix(".info.json").write_text(
            json.dumps({"title": "Unattributed Backstage Clip", "webpage_url": "https://example.org/clip"}),
            encoding="utf-8",
        )

        self.assertEqual(load_sidecar_metadata(f1)["uploader"], "pamelaanderson")

        summary = asyncio.run(
            staging.process_job_inbox(
                job_id=job_id,
                submitted_url="https://www.playboy.com/gallery/dec-1999",
                cleanup_inbox=True,
            )
        )

        self.assertEqual(summary["staged_files"], 4)
        self.assertEqual(summary["imported"], 3)
        self.assertEqual(summary["duplicates_skipped"], 1)
        self.assertTrue(summary["inbox_cleaned"])
        self.assertFalse(inbox_dir.exists())

        # Verify strict filesystem placement
        self.assertTrue((self.media_dir / "People" / "Pamela Anderson" / "Playboy" / "Playboy shoot 01.jpg").is_file())
        self.assertTrue((self.media_dir / "People" / "Pamela Anderson" / "Vogue" / "Vogue editorial frame.jpg").is_file())
        self.assertTrue((self.media_dir / "_Unsorted" / "mystery clip.mp4").is_file())

        # Verify person profile reflects both Playboy and Vogue buckets + tags persisted
        sources = self.people.get_person_sources(person["id"])
        source_names = {s["name"] for s in sources}
        self.assertEqual(source_names, {"Playboy", "Vogue"})

        pam_media = self.media.list_media_paginated(person_id=person["id"], tag="vintage")
        self.assertEqual(pam_media["total"], 1)
        self.assertEqual(pam_media["items"][0]["source_url"], "https://www.playboy.com/gallery/dec-1999")

    def test_worker_retry_scheduling_and_manual_requeue(self) -> None:
        self.people.create_person(
            display_name="Pamela Anderson",
            external_ids=[{"provider": "instagram", "external_id": "pamelaanderson"}],
        )
        pipeline = ClassificationPipeline(stage1=_StaticStage1Stub(self.storage.sources_yaml_path))
        staging = StagingPipeline(
            storage=self.storage,
            people_repo=self.people,
            media_repo=self.media,
            jobs_repo=self.jobs,
            processor=self.processor,
            classifier=pipeline,
        )
        fake_runner = _FakeDownloadRunner(
            storage=self.storage,
            cookies_path=self.config_dir / "cookies.txt",
            fail_first_n=1,
        )
        worker = BackgroundWorker(
            jobs_repo=self.jobs,
            scanner=self.scanner,
            downloader=fake_runner,
            staging=staging,
            rate_limit_sec=0.0,
            default_max_attempts=2,
            retry_backoff_sec=0.1,
            poll_interval_sec=0.05,
        )

        async def _scenario() -> dict:
            await worker.start()
            try:
                created = await worker.enqueue_downloads(
                    urls=["https://www.playboy.com/gallery/dec-1999"],
                    tool="gallery-dl",
                    max_attempts=2,
                )
                job_id = str(created[0]["id"])
                # Wait for attempt 1 (fails -> schedules retry) and attempt 2 (succeeds)
                for _ in range(80):
                    state = self.jobs.get_job(job_id, include_logs=True)
                    if state["status"] in ("completed", "failed"):
                        return state
                    await asyncio.sleep(0.05)
                return self.jobs.get_job(job_id, include_logs=True)
            finally:
                await worker.stop()

        final_job = asyncio.run(_scenario())
        self.assertEqual(final_job["status"], "completed")
        self.assertEqual(final_job["attempt_count"], 2)
        self.assertEqual(final_job["result"]["imported"], 1)
        self.assertTrue(any("Scheduling retry 2/2" in log["message"] for log in final_job["logs"]))

    def test_yt_dlp_exit_code_101_is_success_and_max_items_migration_is_safe(self) -> None:
        from unittest import mock

        class _FakeProc:
            def __init__(self, lines: list[str], returncode: int) -> None:
                self.stdout = iter(lines)
                self._returncode = returncode

            def wait(self, timeout=None) -> int:
                return self._returncode

            def kill(self) -> None:
                pass

        runner = DownloadRunner(storage=self.storage, cookies_path=self.config_dir / "cookies.txt")
        captured_logs: list[tuple[str, str]] = []
        with mock.patch("app.services.downloader.shutil.which", return_value="/usr/bin/yt-dlp"):
            with mock.patch(
                "app.services.downloader.subprocess.Popen",
                return_value=_FakeProc(
                    ["[download] Downloading item 1 of 5\n", "ERROR: Maximum number of downloads reached, stopping\n"],
                    101,
                ),
            ):
                outcome = runner.run(
                    job_id="download-limit101",
                    url="https://www.youtube.com/@example/videos",
                    tool="yt-dlp",
                    max_items_override=5,
                    log_callback=lambda msg, lvl: captured_logs.append((msg, lvl)),
                )

        self.assertEqual(outcome.exit_code, 101)
        self.assertTrue(outcome.reached_item_limit)
        self.assertEqual(outcome.max_items_applied, 5)
        self.assertTrue(any("exit code 101" in msg for msg, _ in captured_logs))

        # Verify legacy SQLite database without jobs.max_items upgrades in place without losing rows
        legacy_db_path = self.root / "legacy_centerfold.db"
        legacy_db = Database(legacy_db_path)
        with legacy_db.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
                );
                CREATE TABLE jobs (
                    id TEXT PRIMARY KEY,
                    job_type TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    result_json TEXT,
                    error_message TEXT,
                    progress_current INTEGER NOT NULL DEFAULT 0,
                    progress_total INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                    started_at TEXT,
                    finished_at TEXT,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    max_attempts INTEGER NOT NULL DEFAULT 3,
                    next_run_at TEXT
                );
                INSERT INTO schema_migrations (version) VALUES ('001_initial_schema');
                INSERT INTO schema_migrations (version) VALUES ('002_phase2_follow_and_tags');
                INSERT INTO schema_migrations (version) VALUES ('003_phase3_download_queue');
                INSERT INTO schema_migrations (version) VALUES ('004_phase5_scheduler_and_tags');
                INSERT INTO jobs (id, job_type, status, payload_json)
                VALUES ('legacy-job-1', 'download', 'completed', '{"url":"https://example.com/a"}');
                """
            )

        legacy_db.run_migrations()
        # Second call must also be idempotent
        legacy_db.run_migrations()

        with legacy_db.connect() as conn:
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
            self.assertIn("max_items", cols)
            preserved = conn.execute("SELECT id, status, max_items FROM jobs WHERE id = 'legacy-job-1'").fetchone()
            self.assertIsNotNone(preserved)
            self.assertEqual(preserved["status"], "completed")
            self.assertIsNone(preserved["max_items"])

    def test_cancel_running_download_job_terminates_process_and_cleans_inbox(self) -> None:
        from unittest import mock

        # 1. Verify DownloadRunner.run terminates an active subprocess when cancel_event is set
        runner = DownloadRunner(storage=self.storage, cookies_path=self.config_dir / "cookies.txt")
        cancel_ev = threading.Event()

        def _trigger_cancel() -> None:
            time.sleep(0.15)
            cancel_ev.set()

        real_popen = subprocess.Popen

        def _spawn_sleeper(*_args, **_kwargs):
            return real_popen(
                [sys.executable, "-c", "import time; print('working', flush=True); time.sleep(15)"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )

        t = threading.Thread(target=_trigger_cancel, daemon=True)
        t.start()
        started = time.monotonic()
        with mock.patch("app.services.downloader.shutil.which", return_value="/usr/bin/gallery-dl"):
            with mock.patch("app.services.downloader.subprocess.Popen", side_effect=_spawn_sleeper):
                with self.assertRaises(DownloadCancelledError) as ctx:
                    runner.run(
                        job_id="download-cancel-proc",
                        url="https://www.instagram.com/p/CANCEL123/",
                        tool="gallery-dl",
                        cancel_event=cancel_ev,
                    )
        elapsed = time.monotonic() - started
        self.assertFalse(ctx.exception.retryable)
        self.assertLess(elapsed, 4.0)

        # 2. Verify BackgroundWorker.cancel_job cancels an in-progress job, cleans inbox, and prevents retries
        entered_run = threading.Event()

        class _BlockingRunner(DownloadRunner):
            def run(
                self,
                *,
                job_id: str,
                url: str,
                tool: str,
                profile=None,
                max_items_override=None,
                unlimited: bool = False,
                log_callback=None,
                cancel_event=None,
            ) -> DownloadRunOutcome:  # type: ignore[override]
                staging_dir = self.storage.resolve_inbox_job_dir(job_id)
                (staging_dir / "partial.part").write_bytes(b"incomplete-download")
                entered_run.set()
                assert cancel_event is not None
                cancel_event.wait(timeout=5.0)
                if cancel_event.is_set():
                    raise DownloadCancelledError("Download cancelled by user.")
                return DownloadRunOutcome(tool=tool, staging_dir=staging_dir, exit_code=0, used_cookies=False, log_lines=0)  # type: ignore[arg-type]

        pipeline = ClassificationPipeline(stage1=_StaticStage1Stub(self.storage.sources_yaml_path))
        staging = StagingPipeline(
            storage=self.storage,
            people_repo=self.people,
            media_repo=self.media,
            jobs_repo=self.jobs,
            processor=self.processor,
            classifier=pipeline,
        )
        worker = BackgroundWorker(
            jobs_repo=self.jobs,
            scanner=self.scanner,
            downloader=_BlockingRunner(storage=self.storage, cookies_path=self.config_dir / "cookies.txt"),
            staging=staging,
            rate_limit_sec=0.0,
            default_max_attempts=3,
            retry_backoff_sec=0.1,
            poll_interval_sec=0.05,
        )

        async def _scenario() -> tuple[dict, Path]:
            await worker.start()
            try:
                created = await worker.enqueue_downloads(
                    urls=["https://www.instagram.com/p/LIVE123/"],
                    tool="gallery-dl",
                    max_attempts=3,
                )
                job_id = str(created[0]["id"])
                for _ in range(80):
                    if entered_run.is_set():
                        break
                    await asyncio.sleep(0.05)
                self.assertTrue(entered_run.is_set())

                cancelled = await worker.cancel_job(job_id)
                self.assertEqual(cancelled["status"], "cancelled")

                # Wait briefly for worker thread to unwind and clean up inbox
                inbox_path = self.media_dir / "_Inbox" / job_id
                for _ in range(60):
                    if not inbox_path.exists():
                        break
                    await asyncio.sleep(0.05)
                return self.jobs.get_job(job_id, include_logs=True), inbox_path
            finally:
                await worker.stop()

        final_job, inbox_path = asyncio.run(_scenario())
        self.assertEqual(final_job["status"], "cancelled")
        self.assertEqual(final_job["attempt_count"], 1)
        self.assertIsNone(final_job.get("next_run_at"))
        self.assertFalse(inbox_path.exists())
        # Guard check: late worker status calls must never overwrite cancelled
        self.jobs.mark_completed(str(final_job["id"]), result={"imported": 99})
        self.assertEqual(self.jobs.get_job(str(final_job["id"]))["status"], "cancelled")

    def test_media_sorting_date_added_original_date_and_random(self) -> None:
        # 1. Original date normalization formats
        self.assertEqual(normalize_original_date("2022:07:14 18:30:45"), "2022-07-14T18:30:45Z")
        self.assertEqual(normalize_original_date("20210509"), "2021-05-09T00:00:00Z")
        self.assertEqual(normalize_original_date("2023-03-01T10:00:00Z"), "2023-03-01T10:00:00Z")
        self.assertEqual(normalize_original_date(1700000000), "2023-11-14T22:13:20Z")

        # 2. Seed 3 media items whose created_at order differs from their original_date order
        person = self.people.create_person(display_name="Sort Test Subject")
        specs = [
            # Added FIRST, captured LATEST
            ("a_old_add_new_orig.jpg", "2024-01-01T00:00:00Z", "2025-06-01T12:00:00Z", 1700000000.0),
            # Added SECOND, no captured_date -> falls back to file_mtime (2022-01-01T00:00:00Z)
            ("b_mid_add_mtime_orig.jpg", "2024-06-01T00:00:00Z", None, 1640995200.0),
            # Added LAST, captured EARLIEST
            ("c_new_add_old_orig.jpg", "2025-01-01T00:00:00Z", "2019-03-15T08:00:00Z", 1735689600.0),
        ]
        for idx, (fname, created_at, captured_date, mtime) in enumerate(specs, start=1):
            media_id, _ = self.media.upsert_scanned_media(
                person_id=person["id"],
                artist_name=None,
                library_section="people",
                source_id=None,
                relative_path=f"People/Sort Test Subject/Instagram/{fname}",
                filename=fname,
                media_type="image",
                mime_type="image/jpeg",
                file_size=1024,
                file_mtime=mtime,
                width=800,
                height=1000,
                duration_sec=None,
                fps=None,
                sha256=f"hash-{idx}",
                thumb_rel_path=None,
                preview_rel_path=None,
                captured_date=captured_date,
            )
            with self.db.connect() as conn:
                conn.execute("UPDATE media_items SET created_at = ? WHERE id = ?", (created_at, media_id))

        by_added_desc = [
            i["filename"]
            for i in self.media.list_media_paginated(person_id=person["id"], sort_by="date_added", sort_dir="desc")["items"]
        ]
        self.assertEqual(by_added_desc, ["c_new_add_old_orig.jpg", "b_mid_add_mtime_orig.jpg", "a_old_add_new_orig.jpg"])

        by_added_asc = [
            i["filename"]
            for i in self.media.list_media_paginated(person_id=person["id"], sort_by="date_added", sort_dir="asc")["items"]
        ]
        self.assertEqual(by_added_asc, ["a_old_add_new_orig.jpg", "b_mid_add_mtime_orig.jpg", "c_new_add_old_orig.jpg"])

        by_orig_desc = [
            i["filename"]
            for i in self.media.list_media_paginated(person_id=person["id"], sort_by="original_date", sort_dir="desc")["items"]
        ]
        self.assertEqual(by_orig_desc, ["a_old_add_new_orig.jpg", "b_mid_add_mtime_orig.jpg", "c_new_add_old_orig.jpg"])

        by_orig_asc = [
            i["filename"]
            for i in self.media.list_media_paginated(person_id=person["id"], sort_by="original_date", sort_dir="asc")["items"]
        ]
        self.assertEqual(by_orig_asc, ["c_new_add_old_orig.jpg", "b_mid_add_mtime_orig.jpg", "a_old_add_new_orig.jpg"])

        rand1 = [
            i["filename"]
            for i in self.media.list_media_paginated(person_id=person["id"], sort_by="random", seed=42)["items"]
        ]
        rand2 = [
            i["filename"]
            for i in self.media.list_media_paginated(person_id=person["id"], sort_by="random", seed=42)["items"]
        ]
        self.assertEqual(rand1, rand2)
        self.assertEqual(set(rand1), {"a_old_add_new_orig.jpg", "b_mid_add_mtime_orig.jpg", "c_new_add_old_orig.jpg"})

    def test_gallery_dl_backfill_skips_archived_grabs_new_and_continues_past_previous_batch(self) -> None:
        from unittest import mock
        from app.services.download_profiles import DownloadSourceProfile

        # Write a tiny Python simulator that mirrors gallery-dl's real behavior:
        # - Opens the SQLite --download-archive file
        # - For each item in feed order:
        #     * If already in archive: prints '# <dest_path>' (skipped)
        #     * Otherwise: writes media + .json sidecar, inserts into archive, prints '<dest_path>'
        # - On SIGINT (KeyboardInterrupt): commits and closes SQLite archive cleanly and exits non-zero
        sim_script = self.root / "fake_gallery_dl.py"
        sim_script.write_text(
            """
import json, sqlite3, sys, time
from pathlib import Path

args = sys.argv[1:]
staging = Path(args[args.index("-d") + 1])
archive_path = Path(args[args.index("--download-archive") + 1])
feed_file = Path(args[args.index("--feed-file") + 1])
feed = json.loads(feed_file.read_text(encoding="utf-8"))

archive_path.parent.mkdir(parents=True, exist_ok=True)
conn = sqlite3.connect(str(archive_path))
conn.execute("CREATE TABLE IF NOT EXISTS archive (entry TEXT PRIMARY KEY)")
conn.commit()

try:
    for item_id in feed:
        out_dir = staging / "instagram" / "subject"
        out_dir.mkdir(parents=True, exist_ok=True)
        dest = out_dir / f"{item_id}.jpg"
        exists = conn.execute("SELECT 1 FROM archive WHERE entry = ?", (item_id,)).fetchone()
        if exists:
            print(f"# {dest}", flush=True)
            continue
        dest.write_bytes(f"bytes-{item_id}".encode("utf-8"))
        Path(f"{dest}.json").write_text(json.dumps({"id": item_id}), encoding="utf-8")
        conn.execute("INSERT OR IGNORE INTO archive (entry) VALUES (?)", (item_id,))
        print(str(dest), flush=True)
        time.sleep(0.08)
except KeyboardInterrupt:
    conn.commit()
    conn.close()
    sys.exit(1)

conn.commit()
conn.close()
sys.exit(0)
""".strip()
            + "\n",
            encoding="utf-8",
        )

        feed_file = self.root / "feed.json"
        runner = DownloadRunner(
            storage=self.storage,
            cookies_path=self.config_dir / "cookies.txt",
            archives_dir=self.config_dir / "cache" / "archives",
        )
        ig_profile = DownloadSourceProfile(
            slug="instagram",
            display_name="Instagram",
            domains=["instagram.com"],
            preferred_tool="gallery-dl",
            max_items=3,
            sleep_request_sec=0.0,
            use_archive=True,
        )

        real_popen = subprocess.Popen

        def _spawn_sim(cmd, **kwargs):
            # Rewrite binary to python3 fake_gallery_dl.py while preserving all gallery-dl args
            sim_cmd = [sys.executable, str(sim_script), "--feed-file", str(feed_file), *cmd[1:]]
            return real_popen(sim_cmd, **kwargs)

        def _staged_ids(job_id: str) -> list[str]:
            job_dir = self.media_dir / "_Inbox" / job_id
            return sorted(p.stem for p in job_dir.rglob("*.jpg"))

        with mock.patch("app.services.downloader.shutil.which", return_value="/usr/bin/gallery-dl"):
            with mock.patch("app.services.downloader.subprocess.Popen", side_effect=_spawn_sim):
                # Run 1: Original 7 posts P1..P7 -> grabs first 3 (P1, P2, P3) and stops cleanly
                feed_file.write_text(json.dumps(["P1", "P2", "P3", "P4", "P5", "P6", "P7"]), encoding="utf-8")
                out1 = runner.run(
                    job_id="backfill-run-1",
                    url="https://www.instagram.com/subject/",
                    tool="gallery-dl",
                    profile=ig_profile,
                    max_items_override=3,
                )
                self.assertTrue(out1.reached_item_limit)
                self.assertEqual(out1.downloaded_items, 3)
                self.assertEqual(out1.skipped_archived, 0)
                self.assertEqual(_staged_ids("backfill-run-1"), ["P1", "P2", "P3"])

                # Run 2: 2 brand-new posts (N1, N2) arrive at top!
                # Must grab N1 + N2, skip already-archived P1..P3, then continue to P4 (3 new total!)
                feed_file.write_text(
                    json.dumps(["N1", "N2", "P1", "P2", "P3", "P4", "P5", "P6", "P7"]),
                    encoding="utf-8",
                )
                out2 = runner.run(
                    job_id="backfill-run-2",
                    url="https://www.instagram.com/subject/",
                    tool="gallery-dl",
                    profile=ig_profile,
                    max_items_override=3,
                )
                self.assertTrue(out2.reached_item_limit)
                self.assertEqual(out2.downloaded_items, 3)
                self.assertEqual(out2.skipped_archived, 3)
                self.assertEqual(_staged_ids("backfill-run-2"), ["N1", "N2", "P4"])

                # Run 3: No new posts -> skips N1, N2, P1, P2, P3, P4 (6 skipped) and grabs P5, P6, P7
                out3 = runner.run(
                    job_id="backfill-run-3",
                    url="https://www.instagram.com/subject/",
                    tool="gallery-dl",
                    profile=ig_profile,
                    max_items_override=3,
                )
                self.assertEqual(out3.downloaded_items, 3)
                self.assertEqual(out3.skipped_archived, 6)
                self.assertEqual(_staged_ids("backfill-run-3"), ["P5", "P6", "P7"])

                # Run 4: Fully caught up -> skips all 9, downloads 0, exits cleanly
                out4 = runner.run(
                    job_id="backfill-run-4",
                    url="https://www.instagram.com/subject/",
                    tool="gallery-dl",
                    profile=ig_profile,
                    max_items_override=3,
                )
                self.assertFalse(out4.reached_item_limit)
                self.assertEqual(out4.downloaded_items, 0)
                self.assertEqual(out4.skipped_archived, 9)
                self.assertEqual(_staged_ids("backfill-run-4"), [])


if __name__ == "__main__":
    unittest.main()
