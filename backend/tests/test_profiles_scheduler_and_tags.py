"""Unit tests for Per-Source Download Settings, Download Scheduler, and Unified Tags Hub."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.database import Database
from app.db.repositories import (
    JobRepository,
    MediaRepository,
    PeopleRepository,
    ScheduleRepository,
    TagRepository,
)
from app.services.download_profiles import DownloadProfilesStore
from app.services.downloader import DownloadRunner
from app.services.media_processor import MediaProcessor
from app.services.person_sources import (
    detect_source_from_external_id,
    detect_sources_for_person,
    sync_person_download_sources,
)
from app.services.scanner import LibraryScanner
from app.services.scheduler import DownloadScheduler
from app.services.tags_sync import TagsSyncService
from app.services.worker import BackgroundWorker
from app.storage import StorageManager


class DownloadProfilesAndRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.config_dir = root / "config"
        self.media_dir = root / "data"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.media_dir.mkdir(parents=True, exist_ok=True)
        self.storage = StorageManager(self.config_dir, self.media_dir)
        self.storage.bootstrap()
        self.store = DownloadProfilesStore(self.config_dir / "download_profiles.json")
        self.runner = DownloadRunner(
            storage=self.storage,
            cookies_path=self.config_dir / "cookies.txt",
            archives_dir=self.config_dir / "cache" / "archives",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_starter_profiles_and_instagram_100_cap_resolution(self) -> None:
        profiles = self.store.list_profiles()
        slugs = {p["slug"] for p in profiles}
        self.assertIn("default", slugs)
        self.assertIn("instagram", slugs)
        self.assertIn("twitter", slugs)

        ig = self.store.resolve_for_url("https://www.instagram.com/clairedelacroix/")
        self.assertEqual(ig.slug, "instagram")
        self.assertEqual(ig.max_items, 100)
        self.assertEqual(ig.sleep_request_sec, 2.5)
        self.assertEqual(ig.preferred_tool, "gallery-dl")
        self.assertTrue(ig.use_archive)

        fallback = self.store.resolve_for_url("https://example.org/gallery/set-01")
        self.assertEqual(fallback.slug, "default")

    def test_upsert_persist_and_delete_protection(self) -> None:
        created = self.store.upsert_profile(
            {
                "display_name": "Patreon",
                "domains": ["https://www.patreon.com/user"],
                "max_items": 40,
                "sleep_request_sec": 3.0,
                "preferred_tool": "gallery-dl",
                "media_filter": "images",
                "use_archive": True,
            }
        )
        self.assertEqual(created["slug"], "patreon")
        self.assertEqual(created["domains"], ["patreon.com"])
        self.assertEqual(created["max_items"], 40)

        reloaded = DownloadProfilesStore(self.config_dir / "download_profiles.json")
        resolved = reloaded.resolve_for_url("https://patreon.com/posts/12345")
        self.assertEqual(resolved.slug, "patreon")
        self.assertEqual(resolved.max_items, 40)
        self.assertEqual(resolved.media_filter, "images")

        with self.assertRaises(ValueError):
            reloaded.delete_profile("default")

        self.assertTrue(reloaded.delete_profile("patreon"))
        self.assertIsNone(reloaded.get_profile("patreon"))

    def test_build_command_applies_typed_caps_pacing_and_archives_safely(self) -> None:
        ig = self.store.resolve_for_url("https://instagram.com/clairedelacroix/")
        staging = self.storage.resolve_inbox_job_dir("job-test-ig")

        cmd, used_cookies = self.runner.build_command(
            tool="gallery-dl",
            url="https://instagram.com/clairedelacroix/",
            staging_dir=staging,
            profile=ig,
        )
        self.assertFalse(used_cookies)
        self.assertEqual(cmd[0], "gallery-dl")
        # When use_archive=True, gallery-dl omits --range so backfill skips archived items
        # and continues to older un-downloaded posts (e.g. item 26+).
        self.assertNotIn("--range", cmd)
        self.assertIn("output.mode=pipe", cmd)
        self.assertIn("output.shorten=false", cmd)
        self.assertIn("--sleep-request", cmd)
        self.assertEqual(cmd[cmd.index("--sleep-request") + 1], "2.50")
        self.assertIn("--download-archive", cmd)
        archive_path = Path(cmd[cmd.index("--download-archive") + 1])
        self.assertTrue(str(archive_path).startswith(str((self.config_dir / "cache" / "archives").resolve())))
        self.assertEqual(cmd[-2], "--")
        self.assertEqual(cmd[-1], "https://instagram.com/clairedelacroix/")

        # When use_archive=False, gallery-dl falls back to --range 1-N (and honors max_items_override)
        ig.use_archive = False
        cmd_no_archive, _ = self.runner.build_command(
            tool="gallery-dl",
            url="https://instagram.com/clairedelacroix/",
            staging_dir=staging,
            profile=ig,
        )
        self.assertIn("--range", cmd_no_archive)
        self.assertEqual(cmd_no_archive[cmd_no_archive.index("--range") + 1], "1-100")

        cmd_override, _ = self.runner.build_command(
            tool="gallery-dl",
            url="https://instagram.com/clairedelacroix/",
            staging_dir=staging,
            profile=ig,
            max_items_override=25,
        )
        self.assertEqual(cmd_override[cmd_override.index("--range") + 1], "1-25")

        # yt-dlp profile with use_archive=True omits --playlist-end so backfill downloads 25 *new* items
        yt = self.store.resolve_for_url("https://www.youtube.com/@example")
        yt_cmd, _ = self.runner.build_command(
            tool="yt-dlp",
            url="https://www.youtube.com/@example",
            staging_dir=staging,
            profile=yt,
        )
        self.assertEqual(yt_cmd[0], "yt-dlp")
        self.assertIn("--max-downloads", yt_cmd)
        self.assertEqual(yt_cmd[yt_cmd.index("--max-downloads") + 1], "25")
        self.assertIn("--download-archive", yt_cmd)
        self.assertNotIn("--playlist-end", yt_cmd)
        self.assertIn("--max-filesize", yt_cmd)
        self.assertEqual(yt_cmd[yt_cmd.index("--max-filesize") + 1], "1000M")
        self.assertEqual(yt_cmd[-2], "--")

        # When use_archive=False, yt-dlp also passes --playlist-end
        yt.use_archive = False
        yt_no_arch_cmd, _ = self.runner.build_command(
            tool="yt-dlp",
            url="https://www.youtube.com/@example",
            staging_dir=staging,
            profile=yt,
        )
        self.assertIn("--playlist-end", yt_no_arch_cmd)
        self.assertEqual(yt_no_arch_cmd[yt_no_arch_cmd.index("--playlist-end") + 1], "25")


class SchedulerAndTagsHubTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.config_dir = root / "config"
        self.media_dir = root / "data"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.media_dir.mkdir(parents=True, exist_ok=True)

        self.storage = StorageManager(self.config_dir, self.media_dir)
        self.storage.bootstrap()

        self.db = Database(self.config_dir / "centerfold.db")
        self.db.run_migrations()

        self.people_repo = PeopleRepository(self.db)
        self.media_repo = MediaRepository(self.db)
        self.jobs_repo = JobRepository(self.db)
        self.schedules_repo = ScheduleRepository(self.db)
        self.tags_repo = TagRepository(self.db)
        self.download_profiles = DownloadProfilesStore(self.config_dir / "download_profiles.json")
        self.processor = MediaProcessor(self.storage)

        self.scanner = LibraryScanner(
            storage=self.storage,
            people_repo=self.people_repo,
            media_repo=self.media_repo,
            jobs_repo=self.jobs_repo,
            processor=self.processor,
        )
        self.runner = DownloadRunner(
            storage=self.storage,
            cookies_path=self.config_dir / "cookies.txt",
            archives_dir=self.config_dir / "cache" / "archives",
        )
        self.worker = BackgroundWorker(
            jobs_repo=self.jobs_repo,
            scanner=self.scanner,
            downloader=self.runner,
            download_profiles=self.download_profiles,
        )
        self.scheduler = DownloadScheduler(
            schedules_repo=self.schedules_repo,
            people_repo=self.people_repo,
            worker=self.worker,
            download_profiles=self.download_profiles,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_schedule_crud_target_resolution_and_trigger(self) -> None:
        claire = self.people_repo.create_person(
            display_name="Claire Delacroix",
            is_followed=True,
            external_ids=[
                {"provider": "tmdb_id", "external_id": "149281", "url": "https://www.themoviedb.org/person/149281"},
                {"provider": "instagram", "external_id": "clairedelacroix", "url": "https://instagram.com/clairedelacroix"},
                {"provider": "twitter", "external_id": "claire_d", "url": "https://x.com/claire_d"},
            ],
        )
        elena = self.people_repo.create_person(
            display_name="Elena Marchetti",
            is_followed=True,
            external_ids=[
                {"provider": "instagram", "external_id": "elenamarchetti", "url": "https://instagram.com/elenamarchetti"},
            ],
        )

        # 1. Per-Source schedule should resolve Instagram URLs across all followed people (ignoring tmdb_id)
        src_sched = self.schedules_repo.create_schedule(
            name="Instagram Daily Pull",
            scope_type="source",
            source_slug="instagram",
            interval_minutes=1440,
            max_items_override=75,
        )
        targets = self.scheduler.resolve_schedule_targets(src_sched)
        self.assertEqual(len(targets), 2)
        self.assertEqual({t["person_id"] for t in targets}, {claire["id"], elena["id"]})
        self.assertTrue(all("instagram.com" in t["url"] for t in targets))

        # 2. Triggering the schedule enqueues jobs onto BackgroundWorker and records run status
        run_res = asyncio.run(self.scheduler.trigger_schedule(src_sched["id"]))
        self.assertEqual(len(run_res["queued_jobs"]), 2)
        self.assertEqual(run_res["schedule"]["last_status"], "queued")
        self.assertEqual(len(run_res["schedule"]["last_job_ids"]), 2)
        first_job = run_res["queued_jobs"][0]
        self.assertEqual(first_job["payload"]["max_items_override"], 75)
        self.assertEqual(first_job["payload"]["schedule_id"], src_sched["id"])

        # 3. Per-Person schedule skips non-downloadable metadata DB links
        person_sched = self.schedules_repo.create_schedule(
            name="Claire All Socials",
            scope_type="person",
            person_id=claire["id"],
            interval_minutes=720,
        )
        p_targets = self.scheduler.resolve_schedule_targets(person_sched)
        self.assertEqual(len(p_targets), 2)
        self.assertFalse(any("themoviedb.org" in t["url"] for t in p_targets))

        # 4. Update & delete schedule
        updated = self.schedules_repo.update_schedule(person_sched["id"], {"enabled": False, "interval_minutes": 360})
        self.assertFalse(updated["enabled"])
        self.assertEqual(updated["interval_minutes"], 360)
        self.schedules_repo.delete_schedule(person_sched["id"])
        self.assertEqual(len(self.schedules_repo.list_schedules()), 1)

    def test_tags_hub_sync_from_stash_sidecars_and_profiles(self) -> None:
        # Seed a subject with stash_id and Babepedia professions metadata
        person = self.people_repo.create_person(
            display_name="Elena Marchetti",
            is_followed=True,
            external_ids=[
                {"provider": "stash_id", "external_id": "99", "url": "http://stash:9999/performers/99"},
                {
                    "provider": "babepedia_slug",
                    "external_id": "Elena_Marchetti",
                    "url": "https://www.babepedia.com/babe/Elena_Marchetti",
                    "metadata": {"info": {"professions": "Runway Model, Actress"}},
                },
            ],
        )

        # Seed a media item with sidecar hashtags & tags in metadata_json
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO media_items (
                    library_section, person_id, media_type, relative_path, filename,
                    sha256, file_size, mime_type, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "people",
                    person["id"],
                    "image",
                    "People/Elena Marchetti/Vogue/Vogue_001.jpg",
                    "Vogue_001.jpg",
                    "abc1234567890" * 4,
                    123456,
                    "image/jpeg",
                    json.dumps(
                        {
                            "tags": ["Editorial", "35mm"],
                            "caption": "Autumn studio monochrome #Portra400 #Milan",
                        }
                    ),
                ),
            )

        # Mock StashIntegration returning catalog tags + performer tags
        mock_stash = AsyncMock()
        mock_stash.is_enabled = lambda: True
        mock_stash.is_configured = lambda: True
        mock_stash.fetch_all_tags = AsyncMock(
            return_value=[
                {
                    "external_id": "st-1",
                    "name": "4K Studio",
                    "description": "High resolution 4K studio scenes",
                    "aliases": ["UHD"],
                    "scene_count": 42,
                    "performer_count": 9,
                }
            ]
        )
        mock_stash.fetch_performer_tags = AsyncMock(
            return_value=[
                {
                    "external_id": "st-1",
                    "name": "4K Studio",
                    "description": "High resolution 4K studio scenes",
                    "aliases": ["UHD"],
                    "scene_count": 42,
                    "performer_count": 9,
                }
            ]
        )

        sync_service = TagsSyncService(
            db=self.db,
            tags_repo=self.tags_repo,
            stash=mock_stash,
            stashdb=None,
        )
        summary = asyncio.run(sync_service.sync_sources(["stash", "sidecar"]))
        self.assertGreaterEqual(summary["total_imported"], 5)
        self.assertGreaterEqual(summary["total_links_added"], 5)

        # Verify Stash tag + linked performer detail
        stash_tags = self.tags_repo.list_hub_tags(source="stash")
        self.assertEqual(len(stash_tags), 1)
        self.assertEqual(stash_tags[0]["name"], "4k studio")
        self.assertEqual(stash_tags[0]["external_scene_count"], 42)
        self.assertEqual(stash_tags[0]["local_people_count"], 1)

        stash_detail = self.tags_repo.get_tag_detail(
            stash_tags[0]["slug"],
            media_repo=self.media_repo,
            people_repo=self.people_repo,
        )
        self.assertEqual(len(stash_detail["people"]), 1)
        self.assertEqual(stash_detail["people"][0]["display_name"], "Elena Marchetti")

        # Verify Sidecar tag links directly to media item
        sidecar_tags = self.tags_repo.list_hub_tags(source="sidecar")
        sidecar_names = {t["name"] for t in sidecar_tags}
        self.assertIn("editorial", sidecar_names)
        self.assertIn("portra400", sidecar_names)

        ed_detail = self.tags_repo.get_tag_detail(
            "editorial",
            media_repo=self.media_repo,
            people_repo=self.people_repo,
        )
        self.assertEqual(ed_detail["media_total"], 1)
        self.assertEqual(ed_detail["media"][0]["filename"], "Vogue_001.jpg")

        # Verify Babepedia professions extracted and linked to subject
        babe_tags = self.tags_repo.list_hub_tags(source="babepedia")
        self.assertIn("runway model", {t["name"] for t in babe_tags})

    def test_auto_populate_person_download_sources_and_hourly_backfill(self) -> None:
        # 1. Handle normalization & security rejections
        ig = detect_source_from_external_id(
            provider="instagram",
            external_id="@claire.delacroix",
            download_profiles=self.download_profiles,
        )
        self.assertIsNotNone(ig)
        assert ig is not None
        self.assertEqual(ig.source_slug, "instagram")
        self.assertEqual(ig.url, "https://www.instagram.com/claire.delacroix/")

        tt = detect_source_from_external_id(
            provider="tiktok",
            external_id="sofia_g",
            download_profiles=self.download_profiles,
        )
        self.assertIsNotNone(tt)
        assert tt is not None
        self.assertEqual(tt.url, "https://www.tiktok.com/@sofia_g")

        rd = detect_source_from_external_id(
            provider="reddit",
            external_id="u/portrait_muse",
            download_profiles=self.download_profiles,
        )
        self.assertIsNotNone(rd)
        assert rd is not None
        self.assertEqual(rd.url, "https://www.reddit.com/user/portrait_muse/")

        # Reject metadata DBs, malformed handles, and SSRF/internal URLs
        self.assertIsNone(
            detect_source_from_external_id(
                provider="tmdb_id",
                external_id="149281",
                url="https://www.themoviedb.org/person/149281",
            )
        )
        self.assertIsNone(
            detect_source_from_external_id(
                provider="instagram",
                external_id="../../etc/passwd;rm -rf /",
            )
        )
        self.assertIsNone(
            detect_source_from_external_id(
                provider="website",
                external_id="internal",
                url="http://169.254.169.254/latest/meta-data/",
            )
        )
        self.assertIsNone(
            detect_source_from_external_id(
                provider="website",
                external_id="loopback",
                url="http://127.0.0.1:8008/api/v1/health",
            )
        )

        # 2. Auto-populate when a person has social handles + metadata IDs
        person = self.people_repo.create_person(
            display_name="Sofia Gomez",
            is_followed=True,
            external_ids=[
                {"provider": "babepedia_slug", "external_id": "Sofia_Gomez", "url": "https://www.babepedia.com/babe/Sofia_Gomez"},
                {"provider": "instagram", "external_id": "@sofiiiiagomez"},
                {"provider": "twitter", "external_id": "sofiiiiagomezzz", "url": "https://twitter.com/sofiiiiagomezzz"},
            ],
        )

        created = sync_person_download_sources(
            person,
            schedules_repo=self.schedules_repo,
            download_profiles=self.download_profiles,
            extra_source_urls=[
                "https://www.instagram.com/sofiiiiagomez/",  # duplicate of handle -> must dedupe
                "https://www.tiktok.com/@sofiiiiagomez",
            ],
        )
        self.assertEqual(len(created), 3)
        slugs = {s["source_slug"] for s in created}
        self.assertEqual(slugs, {"instagram", "twitter", "tiktok"})
        # Auto-created tasks start ready-to-run (enabled=False) with source defaults
        self.assertTrue(all(s["enabled"] is False for s in created))
        ig_sched = next(s for s in created if s["source_slug"] == "instagram")
        self.assertEqual(ig_sched["urls"], ["https://www.instagram.com/sofiiiiagomez/"])
        self.assertEqual(ig_sched["tool"], "gallery-dl")
        self.assertEqual(ig_sched["max_items_override"], 100)

        # 3. Idempotent resync creates zero duplicates
        resynced = sync_person_download_sources(
            person,
            schedules_repo=self.schedules_repo,
            download_profiles=self.download_profiles,
        )
        self.assertEqual(len(resynced), 0)

        # 4. Adding a new handle later populates only the new task
        updated_person = self.people_repo.add_external_id(
            person["id"],
            provider="youtube",
            external_id="@sofiagomez",
        )
        after_new_link = sync_person_download_sources(
            updated_person,
            schedules_repo=self.schedules_repo,
            download_profiles=self.download_profiles,
        )
        self.assertEqual(len(after_new_link), 1)
        self.assertEqual(after_new_link[0]["source_slug"], "youtube")
        self.assertEqual(after_new_link[0]["tool"], "yt-dlp")

        # 5. User adjusts Instagram task to run hourly & backfill 25 posts, then triggers it
        customized = self.schedules_repo.update_schedule(
            ig_sched["id"],
            {"enabled": True, "interval_minutes": 60, "max_items_override": 25},
        )
        self.assertTrue(customized["enabled"])
        self.assertEqual(customized["interval_minutes"], 60)
        self.assertEqual(customized["max_items_override"], 25)
        self.assertIsNotNone(customized["next_run_at"])

        run_out = asyncio.run(self.scheduler.trigger_schedule(ig_sched["id"]))
        self.assertEqual(len(run_out["queued_jobs"]), 1)
        job = run_out["queued_jobs"][0]
        self.assertEqual(job["payload"]["url"], "https://www.instagram.com/sofiiiiagomez/")
        self.assertEqual(job["payload"]["max_items_override"], 25)
        self.assertEqual(job["payload"]["source_override"], "instagram")
        self.assertEqual(len(self.schedules_repo.list_schedules(person_id=person["id"])), 4)

    def test_clip_duration_preferences_and_videos_classification(self) -> None:
        from app.services.preferences import PreferencesStore

        # 1. PreferencesStore defaults, persistence, and clamping (5..3600)
        prefs_path = self.config_dir / "preferences.json"
        store = PreferencesStore(prefs_path)
        self.assertEqual(store.get_clip_max_duration_sec(), 60)

        updated = store.update(clip_max_duration_sec=180)
        self.assertEqual(updated["clip_max_duration_sec"], 180)
        reloaded = PreferencesStore(prefs_path)
        self.assertEqual(reloaded.get_clip_max_duration_sec(), 180)

        self.assertEqual(store.update(clip_max_duration_sec=1)["clip_max_duration_sec"], 5)
        self.assertEqual(store.update(clip_max_duration_sec=99999)["clip_max_duration_sec"], 3600)

        # 2. Seed a person with 1 photo, 1 gif, 1 short video (25s), 1 mid video (90s), 1 long video (600s)
        person = self.people_repo.create_person(display_name="Mia Test", is_followed=True)
        rows = [
            ("image", "photo_01.jpg", "image/jpeg", None, "sha1"),
            ("gif", "loop_01.gif", "image/gif", 4.0, "sha2"),
            ("video", "clip_25s.mp4", "video/mp4", 25.0, "sha3"),
            ("video", "mid_90s.mp4", "video/mp4", 90.0, "sha4"),
            ("video", "feature_10m.mp4", "video/mp4", 600.0, "sha5"),
        ]
        with self.db.transaction() as conn:
            for media_type, fname, mime, dur, sha in rows:
                conn.execute(
                    """
                    INSERT INTO media_items (
                        library_section, person_id, media_type, relative_path, filename,
                        sha256, file_size, mime_type, duration_sec
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "people",
                        person["id"],
                        media_type,
                        f"People/Mia Test/_General/{fname}",
                        fname,
                        sha.ljust(64, "0"),
                        1024,
                        mime,
                        dur,
                    ),
                )

        # At 60s cutoff: 1 photo, 2 clips (gif + 25s), 2 videos (90s + 600s)
        hydrated_60 = self.people_repo.get_person(person["id"], clip_max_duration_sec=60)
        self.assertEqual(hydrated_60["media_counts"], {"total": 5, "photos": 1, "clips": 2, "videos": 2})

        photos_60 = self.media_repo.list_media_paginated(
            person_id=person["id"], media_type="photos", clip_max_duration_sec=60
        )
        clips_60 = self.media_repo.list_media_paginated(
            person_id=person["id"], media_type="clips", clip_max_duration_sec=60
        )
        videos_60 = self.media_repo.list_media_paginated(
            person_id=person["id"], media_type="videos", clip_max_duration_sec=60
        )
        self.assertEqual([i["filename"] for i in photos_60["items"]], ["photo_01.jpg"])
        self.assertEqual({i["filename"] for i in clips_60["items"]}, {"loop_01.gif", "clip_25s.mp4"})
        self.assertEqual({i["filename"] for i in videos_60["items"]}, {"mid_90s.mp4", "feature_10m.mp4"})

        # At 120s cutoff: 90s shifts from Videos into Clips -> 1 photo, 3 clips, 1 video
        hydrated_120 = self.people_repo.get_person(person["id"], clip_max_duration_sec=120)
        self.assertEqual(hydrated_120["media_counts"], {"total": 5, "photos": 1, "clips": 3, "videos": 1})
        videos_120 = self.media_repo.list_media_paginated(
            person_id=person["id"], media_type="videos", clip_max_duration_sec=120
        )
        self.assertEqual([i["filename"] for i in videos_120["items"]], ["feature_10m.mp4"])


if __name__ == "__main__":
    unittest.main()

