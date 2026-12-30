"""Tests for _General -> Gallery safe migration, Reddit subreddit finder, and Babepedia + Reddit subject auto-discovery."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from typing import Any

from app.db.database import Database
from app.db.repositories import JobRepository, MediaRepository, PeopleRepository, ScheduleRepository
from app.providers.babepedia import BabepediaProvider
from app.providers.base import ProviderRegistry
from app.providers.config_store import ProviderConfigStore
from app.providers.reddit import (
    RedditVisualProvider,
    build_reddit_search_fallback,
    sanitize_subreddit_name,
    score_subreddit_match,
)
from app.services.discovery import DiscoveryService
from app.services.download_profiles import DownloadProfilesStore
from app.services.media_processor import MediaProcessor
from app.storage import StorageManager


class _FakeWorker:
    """Captures queued Babepedia download jobs without spawning gallery-dl."""

    def __init__(self, jobs_repo: JobRepository) -> None:
        self.jobs_repo = jobs_repo
        self.calls: list[dict[str, Any]] = []

    async def enqueue_downloads(
        self,
        *,
        urls: list[str],
        person_id: int | None = None,
        person_name: str | None = None,
        source_override: str | None = None,
        tool: str = "auto",
        max_items: int | None = None,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        self.calls.append(
            {
                "urls": list(urls),
                "person_id": person_id,
                "person_name": person_name,
                "source_override": source_override,
                "tool": tool,
                "max_items": max_items,
            }
        )
        created = []
        for u in urls:
            job = self.jobs_repo.create_job(
                "download",
                payload={"url": u, "person_id": person_id, "source_override": source_override, "tool": tool},
                max_items=max_items,
            )
            created.append(job)
        return created


SAMPLE_BABEPEDIA_SEARCH_HTML = """<!doctype html>
<html>
<body>
  <main id="content">
    <div class="thumbsblock">
      <div class="thumbshot">
        <a href="/babe/Sofia_Gomez">
          <img class="thumbimg" src="/pics/Sofia%20Gomez_thumb3.jpg" alt="Sofia Gomez" />
        </a>
        <span class="thumbtext"><a href="/babe/Sofia_Gomez">Sofia Gomez</a></span>
      </div>
    </div>
  </main>
</body>
</html>
"""

SAMPLE_BABEPEDIA_HTML = """<!doctype html>
<html>
<head>
  <link rel="canonical" href="https://www.babepedia.com/babe/Sofia_Gomez" />
</head>
<body>
  <div id="name-block">
    <h1 id="babename">Sofia Gomez</h1>
    <div id="aka">aka Sofie G, Sofia M. Gomez</div>
  </div>
  <div id="profimg">
    <a class="img" href="/pics/Sofia%20Gomez.jpg"><img class="thumbnail" src="/pics/Sofia%20Gomez_thumb3.jpg" /></a>
  </div>
  <div id="personal-info-block">
    <div class="info-grid">
      <div class="info-item">
        <span class="label">Born:</span>
        <span class="value">Friday <a href="/birthdays/22-03">22nd of March</a> <a href="/born-in-the-year/1996">1996</a></span>
      </div>
      <div class="info-item">
        <span class="label">Birthplace:</span>
        <span class="value"><a href="/topbabespercountry/Spain">Spain</a></span>
      </div>
    </div>
  </div>
  <p id="biotext">Editorial and glamour model from Spain.</p>
  <div id="socialicons">
    <a class="proficon instagram" href="https://www.instagram.com/sofiagomez_official/"></a>
    <a class="proficon x" href="https://x.com/sofiagomez"></a>
  </div>
</body>
</html>
"""


class SubjectDiscoveryAndGalleryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.config_dir = root / "config"
        self.media_dir = root / "media"
        self.storage = StorageManager(self.config_dir, self.media_dir)
        self.storage.bootstrap()
        self.db = Database(self.config_dir / "centerfold.db")
        self.db.run_migrations()
        self.people_repo = PeopleRepository(self.db)
        self.media_repo = MediaRepository(self.db)
        self.jobs_repo = JobRepository(self.db)
        self.schedules_repo = ScheduleRepository(self.db)
        self.download_profiles = DownloadProfilesStore(self.config_dir / "download_profiles.json")
        self.provider_config = ProviderConfigStore(self.config_dir / "providers.json")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_safe_migration_renames_and_merges_legacy_general_source(self) -> None:
        person = self.people_repo.create_person(display_name="Legacy Model")
        # Simulate an existing /config DB containing both legacy _General and Gallery rows
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM schema_migrations WHERE version = '006_rename_general_to_gallery'")
            cur_legacy = conn.execute(
                "INSERT INTO sources (slug, name, category) VALUES ('_general', '_General', 'general')"
            )
            legacy_id = int(cur_legacy.lastrowid)
            cur_gallery = conn.execute(
                "INSERT INTO sources (slug, name, category) VALUES ('gallery', 'Gallery', 'general')"
            )
            gallery_id = int(cur_gallery.lastrowid)
            conn.execute(
                """
                INSERT INTO media_items (
                    library_section, person_id, source_id, media_type, relative_path, filename,
                    sha256, file_size, file_mtime, mime_type
                ) VALUES ('people', ?, ?, 'image', 'People/Legacy Model/_General/Photos/a.jpg', 'a.jpg',
                          'sha-legacy-1', 100, 1.0, 'image/jpeg')
                """,
                (person["id"], legacy_id),
            )
            conn.execute(
                """
                INSERT INTO media_items (
                    library_section, person_id, source_id, media_type, relative_path, filename,
                    sha256, file_size, file_mtime, mime_type
                ) VALUES ('people', ?, ?, 'image', 'People/Legacy Model/Gallery/Photos/b.jpg', 'b.jpg',
                          'sha-gallery-2', 120, 2.0, 'image/jpeg')
                """,
                (person["id"], gallery_id),
            )

        applied = self.db.run_migrations()
        self.assertIn("006_rename_general_to_gallery", applied)

        sources = self.people_repo.get_person_sources(person["id"])
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0]["name"], "Gallery")
        self.assertEqual(sources[0]["count"], 2)

        with self.db.transaction() as conn:
            legacy_left = conn.execute(
                "SELECT COUNT(*) AS cnt FROM sources WHERE LOWER(name) = '_general'"
            ).fetchone()["cnt"]
            self.assertEqual(legacy_left, 0)

    def test_reddit_subreddit_scoring_and_sanitization(self) -> None:
        self.assertEqual(sanitize_subreddit_name("r/AnaDeArmas/"), "AnaDeArmas")
        self.assertIsNone(sanitize_subreddit_name("u_someuser"))
        self.assertIsNone(sanitize_subreddit_name("../evil"))

        exact = score_subreddit_match(
            subreddit_name="AnaDeArmas",
            subscribers=250_000,
            target_name="Ana de Armas",
        )
        suffix = score_subreddit_match(
            subreddit_name="AnaDeArmasNSFW",
            subscribers=45_000,
            target_name="Ana de Armas",
        )
        unrelated = score_subreddit_match(
            subreddit_name="movies",
            title="Movies",
            public_description="Film discussion",
            subscribers=30_000_000,
            target_name="Ana de Armas",
        )
        self.assertIsNotNone(exact)
        self.assertIsNotNone(suffix)
        self.assertIsNone(unrelated)
        assert exact is not None and suffix is not None
        self.assertGreater(exact[0], suffix[0])

        fallback = build_reddit_search_fallback("Ana de Armas")
        self.assertIn("https://www.reddit.com/search/?q=", fallback["url"])
        self.assertIn("sort=top", fallback["url"])

    def test_subject_discovery_preview_and_confirm_pulls_babepedia_and_stages_reddit(self) -> None:
        async def fake_reddit_http(
            method: str,
            url: str,
            headers: Any = None,
            params: Any = None,
            json_body: Any = None,
        ) -> dict[str, Any]:
            if "/subreddits/search.json" in url:
                return {
                    "data": {
                        "children": [
                            {
                                "data": {
                                    "display_name": "SofiaGomez",
                                    "title": "Sofia Gomez",
                                    "public_description": "Official fan sub for Sofia Gomez",
                                    "subscribers": 82000,
                                    "over18": True,
                                    "subreddit_type": "public",
                                }
                            },
                            {
                                "data": {
                                    "display_name": "SofiaGomezPics",
                                    "title": "Sofia Gomez Photos",
                                    "public_description": "Photos of Sofia Gomez",
                                    "subscribers": 15400,
                                    "over18": False,
                                    "subreddit_type": "public",
                                }
                            },
                            {
                                "data": {
                                    "display_name": "models",
                                    "title": "Models",
                                    "public_description": "General models",
                                    "subscribers": 900000,
                                    "over18": False,
                                    "subreddit_type": "public",
                                }
                            },
                            {
                                "data": {
                                    "display_name": "SofiaGomezArchive",
                                    "title": "Sofia Gomez Archive",
                                    "public_description": "Editorial archive",
                                    "subscribers": 4200,
                                    "over18": False,
                                    "subreddit_type": "public",
                                }
                            },
                            {
                                "data": {
                                    "display_name": "SofiaGomezExtra",
                                    "title": "Sofia Gomez Extra",
                                    "public_description": "Extra shots",
                                    "subscribers": 900,
                                    "over18": False,
                                    "subreddit_type": "public",
                                }
                            },
                        ]
                    }
                }
            if "/r/sofiagomez/about.json" in url.lower():
                return {
                    "kind": "t5",
                    "data": {
                        "display_name": "SofiaGomez",
                        "title": "Sofia Gomez",
                        "public_description": "Official fan sub for Sofia Gomez",
                        "subscribers": 82000,
                        "over18": True,
                        "subreddit_type": "public",
                    },
                }
            return {}

        clock = {"now": 100.0}

        async def fake_babe_request(
            url: str,
            headers: dict[str, str] | None,
            params: dict[str, Any] | None,
        ) -> tuple[str, str]:
            if "search" in url or (params and "q" in params):
                return SAMPLE_BABEPEDIA_SEARCH_HTML, url
            return SAMPLE_BABEPEDIA_HTML, "https://www.babepedia.com/babe/Sofia_Gomez"

        async def fake_sleep(delay: float) -> None:
            clock["now"] += delay

        async def fake_portrait_fetch(url: str) -> tuple[bytes, str]:
            return b"\xff\xd8\xff\xe0fake-jpeg-bytes", "image/jpeg"

        registry = ProviderRegistry()
        babe_provider = BabepediaProvider(
            self.provider_config,
            cache_dir=self.storage.providers_cache_dir,
            request_fn=fake_babe_request,
            monotonic_fn=lambda: clock["now"],
            sleep_fn=fake_sleep,
        )
        reddit_provider = RedditVisualProvider(
            self.provider_config,
            registry=registry,
            http_request=fake_reddit_http,
        )
        registry.register(babe_provider)
        registry.register(reddit_provider)

        fake_worker = _FakeWorker(self.jobs_repo)
        service = DiscoveryService(
            registry=registry,
            storage=self.storage,
            people_repo=self.people_repo,
            media_repo=self.media_repo,
            processor=MediaProcessor(self.storage),
            worker=fake_worker,  # type: ignore[arg-type]
            schedules_repo=self.schedules_repo,
            download_profiles=self.download_profiles,
            portrait_fetcher=fake_portrait_fetch,
        )

        # Step 1: Preview lookup
        preview = asyncio.run(
            service.lookup_subject_enrichment(name="Sofia Gomez", max_subreddits=3)
        )
        self.assertIsNotNone(preview["babepedia"])
        self.assertEqual(preview["babepedia"]["slug"], "Sofia_Gomez")
        self.assertEqual(preview["babepedia"]["country"], "Spain")
        self.assertEqual(len(preview["reddit_subreddits"]), 3)
        sub_names = [s["name"] for s in preview["reddit_subreddits"]]
        self.assertEqual(sub_names[0], "SofiaGomez")
        self.assertNotIn("models", sub_names)
        self.assertFalse(preview["reddit_search_fallback"]["recommended"])
        self.assertGreaterEqual(len(preview["social_sources"]), 1)

        # Step 2: Confirm with Babepedia pull + selected subreddits + social
        result = asyncio.run(
            service.provision_subject_with_discovery(
                display_name=preview["babepedia"]["display_name"],
                bio=preview["babepedia"]["bio"],
                birthdate=preview["babepedia"]["birthdate"],
                country=preview["babepedia"]["country"],
                aliases=preview["babepedia"]["aliases"],
                babepedia_slug=preview["babepedia"]["slug"],
                babepedia_profile_url=preview["babepedia"]["profile_url"],
                avatar_url=preview["babepedia"]["avatar_url"],
                pull_babepedia=True,
                babepedia_max_items=60,
                selected_subreddits=["SofiaGomez", "SofiaGomezPics"],
                include_reddit_search_fallback=False,
                selected_social_urls=[preview["social_sources"][0]["url"]],
                external_ids=preview["babepedia"]["external_ids"],
            )
        )

        self.assertTrue(result["created"])
        self.assertTrue(result["avatar_imported"])
        # Verify cover portrait landed inside Gallery/Photos (not _General)
        person_sources = self.people_repo.get_person_sources(result["person"]["id"])
        self.assertEqual(person_sources[0]["name"], "Gallery")
        gallery_files = list((self.media_dir / "People" / "Sofia Gomez" / "Gallery" / "Photos").glob("*"))
        self.assertEqual(len(gallery_files), 1)

        # Verify Babepedia gallery-dl download was auto-queued (and ONLY Babepedia was auto-queued)
        self.assertEqual(len(result["queued_jobs"]), 1)
        self.assertEqual(len(fake_worker.calls), 1)
        self.assertEqual(fake_worker.calls[0]["urls"], ["https://www.babepedia.com/babe/Sofia_Gomez"])
        self.assertEqual(fake_worker.calls[0]["tool"], "gallery-dl")
        self.assertEqual(fake_worker.calls[0]["source_override"], "Babepedia")
        self.assertEqual(fake_worker.calls[0]["max_items"], 60)

        # Verify Reddit subreddits + selected social were staged ready-to-run (enabled=False)
        staged = result["staged_sources"]
        self.assertEqual(len(staged), 3)
        self.assertTrue(all(s["enabled"] is False for s in staged))
        staged_names = {s["name"] for s in staged}
        self.assertIn("Sofia Gomez — r/SofiaGomez", staged_names)
        self.assertIn("Sofia Gomez — r/SofiaGomezPics", staged_names)


if __name__ == "__main__":
    unittest.main()
