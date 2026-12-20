"""Phase 2 verification tests: paginated People, Person Profile sources, global feed, tags, shuffle, physical reassign move, and delete."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.database import Database
from app.db.repositories import JobRepository, MediaRepository, PeopleRepository
from app.services.media_processor import MediaProcessor
from app.services.scanner import LibraryScanner
from app.storage import StorageManager


class Phase2GalleryAndActionsTest(unittest.TestCase):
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
        self.scanner = LibraryScanner(
            storage=self.storage,
            people_repo=self.people,
            media_repo=self.media,
            jobs_repo=self.jobs,
            processor=MediaProcessor(self.storage),
        )

        # Seed sample files across People, Artists, and _Unsorted
        (self.media_dir / "People" / "Pamela Anderson" / "Playboy").mkdir(parents=True)
        (self.media_dir / "People" / "Pamela Anderson" / "_General" / "Clips").mkdir(parents=True)
        (self.media_dir / "People" / "Grace Kelly" / "Vogue").mkdir(parents=True)
        (self.media_dir / "Artists" / "Hajime Sorayama").mkdir(parents=True)
        (self.media_dir / "_Unsorted").mkdir(parents=True, exist_ok=True)

        (self.media_dir / "People" / "Pamela Anderson" / "Playboy" / "pb_01.jpg").write_bytes(b"img-pb-01")
        (self.media_dir / "People" / "Pamela Anderson" / "_General" / "Clips" / "clip_01.mp4").write_bytes(b"vid-gen-01")
        (self.media_dir / "People" / "Grace Kelly" / "Vogue" / "vogue_01.jpg").write_bytes(b"img-vogue-01")
        (self.media_dir / "Artists" / "Hajime Sorayama" / "art_01.png").write_bytes(b"img-art-01")
        (self.media_dir / "_Unsorted" / "mystery_01.jpg").write_bytes(b"img-unsorted-01")

        self.scanner.scan()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_paginated_people_search_alias_follow_and_sort(self) -> None:
        all_people = self.people.list_people_paginated(sort_by="media_count", sort_dir="desc")
        self.assertEqual(all_people["total"], 2)
        self.assertEqual(all_people["items"][0]["display_name"], "Pamela Anderson")
        self.assertEqual(all_people["items"][0]["media_counts"]["total"], 2)

        pam_id = all_people["items"][0]["id"]
        self.people.add_alias(pam_id, "Pam Denise")
        self.people.update_person(pam_id, {"is_followed": True})

        by_alias = self.people.list_people_paginated(search="Denise")
        self.assertEqual(by_alias["total"], 1)
        self.assertEqual(by_alias["items"][0]["id"], pam_id)

        followed = self.people.list_people_paginated(followed_only=True)
        self.assertEqual(followed["total"], 1)
        self.assertEqual(followed["items"][0]["id"], pam_id)

    def test_person_profile_sources_and_media_type_filters(self) -> None:
        pam = self.people.list_people_paginated(search="Pamela")["items"][0]
        sources = self.people.get_person_sources(pam["id"])
        source_map = {s["name"]: s["count"] for s in sources}
        self.assertEqual(source_map, {"Playboy": 1, "_General": 1})

        photos = self.media.list_media_paginated(person_id=pam["id"], media_type="photos")
        clips = self.media.list_media_paginated(person_id=pam["id"], media_type="clips")
        playboy_only = self.media.list_media_paginated(person_id=pam["id"], source_name="Playboy")

        self.assertEqual(photos["total"], 1)
        self.assertEqual(clips["total"], 1)
        self.assertEqual(playboy_only["total"], 1)
        self.assertEqual(playboy_only["items"][0]["filename"], "pb_01.jpg")

    def test_tags_favorites_shuffle_physical_reassign_and_delete(self) -> None:
        unsorted = self.media.list_media_paginated(library_section="unsorted")
        self.assertEqual(unsorted["total"], 1)
        item = unsorted["items"][0]
        media_id = item["id"]

        # Favorite + Tag
        fav = self.media.toggle_favorite(media_id)
        self.assertTrue(fav["is_favorite"])
        tagged = self.media.add_tag(media_id, "Monochrome")
        self.assertEqual(tagged["tags"], ["monochrome"])

        by_tag = self.media.list_media_paginated(tag="monochrome", favorites_only=True)
        self.assertEqual(by_tag["total"], 1)

        # Deterministic Shuffle
        shuffled_a = self.media.list_media_paginated(shuffle=True, seed=12345)
        shuffled_b = self.media.list_media_paginated(shuffle=True, seed=12345)
        self.assertEqual([i["id"] for i in shuffled_a["items"]], [i["id"] for i in shuffled_b["items"]])

        # Reassign from _Unsorted -> Pamela Anderson / Playboy (verifying physical file move!)
        old_path = self.media_dir / "_Unsorted" / "mystery_01.jpg"
        self.assertTrue(old_path.is_file())

        reassigned = self.media.reassign_media(
            media_id,
            storage=self.storage,
            people_repo=self.people,
            person_name="Pamela Anderson",
            source_name="Playboy",
        )
        new_path = self.media_dir / "People" / "Pamela Anderson" / "Playboy" / "mystery_01.jpg"
        self.assertFalse(old_path.exists())
        self.assertTrue(new_path.is_file())
        self.assertEqual(reassigned["library_section"], "people")
        self.assertEqual(reassigned["person_name"], "Pamela Anderson")
        self.assertEqual(reassigned["source_name"], "Playboy")
        self.assertEqual(reassigned["relative_path"], "People/Pamela Anderson/Playboy/mystery_01.jpg")

        # Remove tag & Delete media + physical file
        untagged = self.media.remove_tag(media_id, "monochrome")
        self.assertEqual(untagged["tags"], [])

        deleted = self.media.delete_media(media_id, storage=self.storage, delete_file=True)
        self.assertTrue(deleted["file_deleted"])
        self.assertFalse(new_path.exists())


if __name__ == "__main__":
    unittest.main()
