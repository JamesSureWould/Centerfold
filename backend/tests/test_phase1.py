"""Phase 1 verification tests for storage invariants, SQLite migrations, identity schema, and library scanner."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.database import Database
from app.db.repositories import DuplicateEntityError, JobRepository, MediaRepository, PeopleRepository
from app.services.media_processor import MediaProcessor
from app.services.scanner import LibraryScanner
from app.storage import PathConfinementError, StorageManager, safe_resolve


class Phase1CoreInvariantsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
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
        self.tmp.cleanup()

    def test_bootstrap_creates_strict_config_and_media_layout(self) -> None:
        self.assertTrue((self.config_dir / "cache" / "thumbnails").is_dir())
        self.assertTrue((self.config_dir / "cache" / "previews").is_dir())
        self.assertTrue((self.config_dir / "logs").is_dir())
        self.assertTrue((self.config_dir / "sources.yaml").is_file())
        self.assertTrue((self.media_dir / "People").is_dir())
        self.assertTrue((self.media_dir / "Artists").is_dir())
        self.assertTrue((self.media_dir / "_Unsorted").is_dir())
        self.assertTrue((self.media_dir / "_Inbox").is_dir())
        self.assertFalse((self.media_dir / "centerfold.db").exists())
        self.assertFalse((self.media_dir / "sources.yaml").exists())

    def test_destination_routing_invariants(self) -> None:
        known = self.storage.resolve_destination_path(
            person_name="Pamela Anderson",
            source_name="Playboy",
            filename="Playboy Shoot 12-1999 001.jpg",
        )
        self.assertEqual(
            self.storage.relative_media_path(known),
            "People/Pamela Anderson/Playboy/Playboy Shoot 12-1999 001.jpg",
        )

        unknown_photo = self.storage.resolve_destination_path(
            person_name="Pamela Anderson",
            source_name=None,
            filename="candid_01.jpg",
        )
        self.assertEqual(
            self.storage.relative_media_path(unknown_photo),
            "People/Pamela Anderson/Gallery/Photos/candid_01.jpg",
        )

        unknown_clip = self.storage.resolve_destination_path(
            person_name="Pamela Anderson",
            source_name=None,
            filename="interview_clip.mp4",
        )
        self.assertEqual(
            self.storage.relative_media_path(unknown_clip),
            "People/Pamela Anderson/Gallery/Clips/interview_clip.mp4",
        )

        unsorted = self.storage.resolve_destination_path(
            person_name=None,
            source_name="Vogue",
            filename="mystery_frame.webp",
        )
        self.assertEqual(
            self.storage.relative_media_path(unsorted),
            "_Unsorted/mystery_frame.webp",
        )

    def test_path_confinement_blocks_traversal(self) -> None:
        with self.assertRaises(PathConfinementError):
            safe_resolve(self.media_dir, "..", "config", "centerfold.db")

        sanitized = self.storage.resolve_destination_path(
            person_name="../../etc/passwd",
            source_name="../root",
            filename="../../evil.jpg",
        )
        self.assertTrue(sanitized.is_relative_to(self.media_dir / "People"))

    def test_atomic_staging_move_and_sha256(self) -> None:
        inbox = self.storage.resolve_inbox_job_dir("job-2026-001")
        staged = inbox / "sample.jpg"
        payload = b"centerfold-phase1-binary-payload"
        staged.write_bytes(payload)

        digest = self.storage.compute_sha256(staged)
        self.assertEqual(len(digest), 64)

        target = self.storage.resolve_destination_path(
            person_name="Grace Kelly",
            source_name="Vogue",
            filename="Vogue Portrait 001.jpg",
        )
        moved = self.storage.atomic_move(staged, target)
        self.assertFalse(staged.exists())
        self.assertTrue(moved.is_file())
        self.assertEqual(moved.read_bytes(), payload)

    def test_future_proof_identity_schema_aliases_and_external_ids(self) -> None:
        self.assertEqual(self.db.current_migration_version(), "006_rename_general_to_gallery")
        self.assertEqual(self.db.run_migrations(), [])

        created = self.people.create_person(
            display_name="Audrey Hepburn",
            country="Belgium",
            aliases=["Audrey Kathleen Ruston"],
            external_ids=[
                {"provider": "tmdb_id", "external_id": "1932"},
                {"provider": "stashdb_id", "external_id": "00000000-0000-0000-0000-000000000001"},
            ],
        )
        self.assertEqual(created["slug"], "audrey-hepburn")
        self.assertEqual(len(created["aliases"]), 1)
        self.assertEqual(len(created["external_ids"]), 2)

        with self.assertRaises(DuplicateEntityError):
            self.people.create_person(
                display_name="Another Subject",
                external_ids=[{"provider": "tmdb_id", "external_id": "1932"}],
            )

        updated = self.people.add_external_id(
            created["id"],
            provider="babepedia_slug",
            external_id="Audrey_Hepburn",
            url="https://example.invalid/Audrey_Hepburn",
        )
        self.assertEqual(len(updated["external_ids"]), 3)

    def test_library_scanner_walks_strict_layout_skips_inbox_and_caches_derivatives(self) -> None:
        ffmpeg_bin = shutil.which("ffmpeg")
        # Create sample folders matching every invariant
        playboy_dir = self.media_dir / "People" / "Pamela Anderson" / "Playboy"
        general_photos = self.media_dir / "People" / "Pamela Anderson" / "_General" / "Photos"
        general_clips = self.media_dir / "People" / "Pamela Anderson" / "_General" / "Clips"
        artist_dir = self.media_dir / "Artists" / "Hajime Sorayama"
        unsorted_dir = self.media_dir / "_Unsorted"
        inbox_job_dir = self.media_dir / "_Inbox" / "job-staging-99"

        for d in (playboy_dir, general_photos, general_clips, artist_dir, unsorted_dir, inbox_job_dir):
            d.mkdir(parents=True, exist_ok=True)

        img_playboy = playboy_dir / "Playboy Shoot 12-1999 001.jpg"
        img_general = general_photos / "candid_001.jpg"
        clip_general = general_clips / "clip_001.mp4"
        img_artist = artist_dir / "chrome_study_01.png"
        img_unsorted = unsorted_dir / "mystery_01.jpg"
        img_inbox = inbox_job_dir / "should_be_skipped.jpg"

        if ffmpeg_bin:
            # Generate real valid JPEG, PNG, and MP4 assets with ffmpeg so ffprobe & cache generation execute for real
            subprocess.run(
                [ffmpeg_bin, "-y", "-f", "lavfi", "-i", "color=c=crimson:s=320x240", "-frames:v", "1", str(img_playboy)],
                check=True, capture_output=True,
            )
            subprocess.run(
                [ffmpeg_bin, "-y", "-f", "lavfi", "-i", "color=c=navy:s=240x320", "-frames:v", "1", str(img_general)],
                check=True, capture_output=True,
            )
            subprocess.run(
                [
                    ffmpeg_bin, "-y", "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=15",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip_general),
                ],
                check=True, capture_output=True,
            )
            subprocess.run(
                [ffmpeg_bin, "-y", "-f", "lavfi", "-i", "color=c=gray:s=256x256", "-frames:v", "1", str(img_artist)],
                check=True, capture_output=True,
            )
            subprocess.run(
                [ffmpeg_bin, "-y", "-f", "lavfi", "-i", "color=c=olive:s=160x160", "-frames:v", "1", str(img_unsorted)],
                check=True, capture_output=True,
            )
            img_inbox.write_bytes(b"staged-inbox-file-must-never-be-scanned")
        else:
            img_playboy.write_bytes(b"fake-jpg-1")
            img_general.write_bytes(b"fake-jpg-2")
            clip_general.write_bytes(b"fake-mp4-3")
            img_artist.write_bytes(b"fake-png-4")
            img_unsorted.write_bytes(b"fake-jpg-5")
            img_inbox.write_bytes(b"staged-inbox-file-must-never-be-scanned")

        # Also drop an exact duplicate inside _Unsorted to confirm SHA-256 deduplication
        dup_unsorted = unsorted_dir / "duplicate_of_playboy.jpg"
        dup_unsorted.write_bytes(img_playboy.read_bytes())

        job = self.jobs.create_job("scan")
        summary = self.scanner.scan(job_id=job["id"])

        # 5 unique media files indexed + 1 duplicate skipped; _Inbox completely ignored
        self.assertEqual(summary["inserted"], 5)
        self.assertEqual(summary["duplicates_skipped"], 1)
        self.assertEqual(summary["people_created"], 1)
        self.assertEqual(summary["errors"], 0)

        people = self.people.list_people()
        self.assertEqual(len(people), 1)
        self.assertEqual(people[0]["display_name"], "Pamela Anderson")
        self.assertEqual(people[0]["media_counts"]["total"], 3)
        self.assertEqual(people[0]["media_counts"]["photos"], 2)
        self.assertEqual(people[0]["media_counts"]["clips"], 1)

        items = self.media.list_media(limit=50)
        by_path = {item["relative_path"]: item for item in items}

        # Verify _Inbox was strictly skipped
        self.assertFalse(any(p.startswith("_Inbox/") for p in by_path))

        # Verify source detection & legacy _General -> Gallery normalization
        self.assertEqual(by_path["People/Pamela Anderson/Playboy/Playboy Shoot 12-1999 001.jpg"]["source_name"], "Playboy")
        self.assertEqual(by_path["People/Pamela Anderson/_General/Photos/candid_001.jpg"]["source_name"], "Gallery")
        self.assertEqual(by_path["People/Pamela Anderson/_General/Clips/clip_001.mp4"]["source_name"], "Gallery")
        self.assertEqual(by_path["Artists/Hajime Sorayama/chrome_study_01.png"]["library_section"], "artists")
        self.assertEqual(by_path["Artists/Hajime Sorayama/chrome_study_01.png"]["artist_name"], "Hajime Sorayama")
        self.assertEqual(by_path["_Unsorted/mystery_01.jpg"]["library_section"], "unsorted")

        if ffmpeg_bin:
            # Verify video probe + WebP thumbnail + looping MP4 hover preview cached inside /config/cache/
            clip = by_path["People/Pamela Anderson/_General/Clips/clip_001.mp4"]
            self.assertEqual(clip["width"], 320)
            self.assertEqual(clip["height"], 240)
            self.assertIsNotNone(clip["duration_sec"])
            self.assertIsNotNone(clip["thumb_url"])
            self.assertIsNotNone(clip["preview_url"])

            thumb_rel = clip["thumb_url"].removeprefix("/api/v1/cache/")
            preview_rel = clip["preview_url"].removeprefix("/api/v1/cache/")
            self.assertTrue((self.config_dir / "cache" / thumb_rel).is_file())
            self.assertTrue((self.config_dir / "cache" / preview_rel).is_file())
            # Zero thumbnails or previews written inside /media
            self.assertEqual(list(self.media_dir.rglob("*.webp")), [])


if __name__ == "__main__":
    unittest.main()
