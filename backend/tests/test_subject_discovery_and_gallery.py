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

    def test_cross_provider_search_ranks_exact_matches_first_and_recovers_babepedia_profile(self) -> None:
        """
        Reproduces the reported 'pamela anderson' bug:
          - Babepedia /search/?search_term_string= returns unrelated recent/menu babes
          - Babepedia /babe/Pamela_Anderson exists directly
          - TMDB returns many partial matches before exact match
          - StashDB returns Pamela Anderson
          - Reddit returns both an unrelated post and a Pamela Anderson post
        Verifies:
          1. Unrelated recent/menu Babepedia models are discarded (0 noise).
          2. Pamela Anderson's Babepedia profile is recovered directly via /babe/Pamela_Anderson.
          3. Exact matches from Babepedia, TMDB, and StashDB ALL rank at the very top (Row 1),
             ahead of partial matches and individual Reddit posts.
        """
        from app.providers.stashdb import StashDBProvider
        from app.providers.tmdb import TMDBProvider

        self.provider_config.update(
            {
                "tmdb": {"enabled": True, "api_key": "fake-tmdb"},
                "babepedia": {"enabled": True},
                "stashdb": {"enabled": True, "api_key": "fake-stash"},
                "reddit": {"enabled": True, "subreddits": ["OldSchoolCool"]},
            }
        )

        bogus_recent_html = """<!doctype html>
        <html><body>
          <nav>
            <div class="thumbshot thumbshotsmall menuthumb">
              <a href="/babe/Natalia_Mallmann"><img src="/pics/Natalia.jpg" alt="Natalia Mallmann"></a>
            </div>
          </nav>
          <main id="content">
            <div class="thumbsblock">
              <div class="thumbshot"><a href="/babe/Recent_Model_One"><img src="/pics/r1.jpg" alt="Recent Model One"></a></div>
              <div class="thumbshot"><a href="/babe/Recent_Model_Two"><img src="/pics/r2.jpg" alt="Recent Model Two"></a></div>
              <div class="thumbshot"><a href="/babe/Recent_Model_Three"><img src="/pics/r3.jpg" alt="Recent Model Three"></a></div>
            </div>
          </main>
        </body></html>
        """

        pamela_babe_html = """<!doctype html>
        <html>
        <head><link rel="canonical" href="https://www.babepedia.com/babe/Pamela_Anderson" /></head>
        <body>
          <div id="name-block"><h1 id="babename">Pamela Anderson</h1></div>
          <div id="profimg"><a class="img" href="/pics/Pamela%20Anderson.jpg"><img class="thumbnail" src="/pics/Pamela%20Anderson_thumb3.jpg" /></a></div>
          <div id="personal-info-block"><div class="info-grid">
            <div class="info-item"><span class="label">Birthplace:</span><span class="value"><a href="/topbabespercountry/Canada">Canada</a></span></div>
          </div></div>
          <p id="biotext">Canadian-American actress and glamour model.</p>
        </body>
        </html>
        """

        clock = {"now": 100.0}

        async def fake_babe_request(url: str, headers: Any, params: Any) -> tuple[str, str]:
            if "/babe/Pamela_Anderson" in url:
                return pamela_babe_html, "https://www.babepedia.com/babe/Pamela_Anderson"
            return bogus_recent_html, url

        async def fake_sleep(delay: float) -> None:
            clock["now"] += delay

        async def fake_tmdb_http(method: str, url: str, headers: Any, params: Any, body: Any) -> dict[str, Any]:
            # Simulate TMDB returning many partial matches BEFORE the exact match
            results = [
                {"id": 500 + i, "name": f"Anderson Crew {i}", "profile_path": f"/c{i}.jpg", "gender": 2}
                for i in range(10)
            ]
            results.append(
                {"id": 999, "name": "Pamela Anderson", "profile_path": "/pam.jpg", "gender": 1}
            )
            return {"results": results}

        async def fake_stashdb_http(method: str, url: str, headers: Any, params: Any, body: Any) -> dict[str, Any]:
            return {
                "data": {
                    "searchPerformer": [
                        {
                            "id": "stash-pam-1",
                            "name": "Pamela Anderson",
                            "aliases": ["Pam Anderson"],
                            "gender": "FEMALE",
                            "country": "CA",
                            "birth_date": "1967-07-01",
                            "scene_count": 5,
                            "images": [{"url": "https://cdn.example.com/pam.jpg", "width": 800, "height": 1200}],
                            "urls": [],
                        }
                    ]
                }
            }

        async def fake_reddit_http(method: str, url: str, headers: Any, params: Any, body: Any) -> dict[str, Any]:
            return {
                "data": {
                    "children": [
                        {
                            "data": {
                                "id": "rd_unrelated",
                                "title": "Gillian Anderson on set 1996",
                                "permalink": "/r/OldSchoolCool/comments/rd_unrelated/gillian/",
                                "url_overridden_by_dest": "https://i.redd.it/gillian.jpg",
                                "score": 9000,
                                "stickied": False,
                            }
                        },
                        {
                            "data": {
                                "id": "rd_pam",
                                "title": "Pamela Anderson in Playboy (1999)",
                                "permalink": "/r/OldSchoolCool/comments/rd_pam/pamela/",
                                "url_overridden_by_dest": "https://i.redd.it/pamela.jpg",
                                "score": 3200,
                                "stickied": False,
                            }
                        },
                    ]
                }
            }

        registry = ProviderRegistry()
        registry.register(TMDBProvider(self.provider_config, http_request=fake_tmdb_http))
        registry.register(
            BabepediaProvider(
                self.provider_config,
                cache_dir=self.storage.providers_cache_dir,
                request_fn=fake_babe_request,
                monotonic_fn=lambda: clock["now"],
                sleep_fn=fake_sleep,
            )
        )
        registry.register(StashDBProvider(self.provider_config, http_request=fake_stashdb_http))
        registry.register(
            RedditVisualProvider(
                self.provider_config,
                registry=registry,
                http_request=fake_reddit_http,
            )
        )

        merged, warnings = asyncio.run(registry.search_all("pamela anderson", limit=16))
        self.assertEqual(warnings, [])

        # Zero unrelated recent Babepedia models or Gillian Anderson posts leaked through
        names = [c.display_name for c in merged]
        self.assertNotIn("Recent Model One", names)
        self.assertNotIn("Natalia Mallmann", names)
        self.assertNotIn("Gillian Anderson", names)

        # Row 1 (first 3 results) MUST be the exact catalog matches from TMDB, Babepedia, and StashDB!
        top3 = merged[:3]
        self.assertEqual([c.display_name for c in top3], ["Pamela Anderson", "Pamela Anderson", "Pamela Anderson"])
        self.assertEqual({c.provider for c in top3}, {"babepedia", "tmdb", "stashdb"})

        # Row 1 col 4 should be the matching Reddit post for Pamela Anderson, ahead of partial "Anderson Crew" matches
        self.assertEqual(merged[3].provider, "reddit")
        self.assertEqual(merged[3].display_name, "Pamela Anderson")

    def test_native_babepedia_downloader_extracts_full_gallery_and_stages_into_library(self) -> None:
        from app.classifier.pipeline import ClassificationPipeline
        from app.classifier.stage1_rules import Stage1RulesClassifier
        from app.providers.babepedia import extract_profile_gallery_urls
        from app.services.download_profiles import DownloadSourceProfile
        from app.services.downloader import DownloadRunner, is_babepedia_profile_url
        from app.services.staging import StagingPipeline

        fixture_path = (
            Path(__file__).resolve().parents[2]
            / "public"
            / "assets"
            / "aistudio"
            / "Paste_December_20__2026_-_12_31PM_57d0f50a"
        )
        self.assertTrue(fixture_path.is_file(), f"Missing real Babepedia fixture: {fixture_path}")
        real_html = fixture_path.read_text(encoding="utf-8", errors="replace")

        self.assertTrue(is_babepedia_profile_url("https://www.babepedia.com/babe/Sofia_Gomez"))
        self.assertFalse(is_babepedia_profile_url("https://www.reddit.com/r/SofiaGomez/"))

        display_name, gallery_urls = extract_profile_gallery_urls(
            real_html,
            final_url="https://www.babepedia.com/babe/Sofia_Gomez",
        )
        self.assertEqual(display_name, "Sofia Gomez")
        # Must extract primary portrait, alternate portraits, AND user-uploaded gallery images (15+)
        self.assertGreaterEqual(len(gallery_urls), 15)
        self.assertIn("https://www.babepedia.com/pics/Sofia%20Gomez.jpg", gallery_urls)
        self.assertTrue(any("/user-uploads/" in u for u in gallery_urls))
        self.assertFalse(any("_thumb" in u.lower() for u in gallery_urls))

        fetched_urls: list[str] = []
        seen_headers: list[dict[str, str]] = []

        def fake_html_fetch(url: str, headers: dict[str, str]) -> tuple[str, str]:
            seen_headers.append(headers)
            return real_html, "https://www.babepedia.com/babe/Sofia_Gomez"

        def fake_img_fetch(url: str, headers: dict[str, str]) -> tuple[bytes, str]:
            fetched_urls.append(url)
            seen_headers.append(headers)
            # Unique valid-looking JPEG header + payload per URL so SHA-256 differs per image
            return (b"\xff\xd8\xff\xe0" + url.encode("utf-8") + b"0" * 120), "image/jpeg"

        runner = DownloadRunner(
            storage=self.storage,
            cookies_path=self.config_dir / "cookies.txt",
            archives_dir=self.storage.cache_dir / "archives",
            html_fetcher=fake_html_fetch,
            image_fetcher=fake_img_fetch,
        )
        babe_profile = DownloadSourceProfile(
            slug="babepedia",
            display_name="Babepedia",
            domains=["babepedia.com"],
            max_items=3,
            sleep_request_sec=0.0,
            use_archive=True,
        )

        # Run 1: grabs first 3 full-res gallery photos natively (no gallery-dl binary needed)
        job1 = self.jobs_repo.create_job(
            "download",
            payload={"url": "https://www.babepedia.com/babe/Sofia_Gomez", "source_override": "Babepedia"},
        )
        outcome1 = runner.run(
            job_id=job1["id"],
            url="https://www.babepedia.com/babe/Sofia_Gomez",
            tool="gallery-dl",
            profile=babe_profile,
        )
        self.assertEqual(outcome1.exit_code, 0)
        self.assertEqual(outcome1.downloaded_items, 3)
        self.assertTrue(outcome1.reached_item_limit)
        self.assertEqual(len(fetched_urls), 3)
        self.assertTrue(all("Mozilla/5.0" in h.get("User-Agent", "") for h in seen_headers))
        self.assertTrue(all("babepedia.com" in h.get("Referer", "") for h in seen_headers))

        # Stage Run 1 into /data/People/Sofia Gomez/Babepedia/Photos/
        person = self.people_repo.create_person(display_name="Sofia Gomez")
        stage1 = Stage1RulesClassifier(self.storage.sources_yaml_path)
        staging = StagingPipeline(
            storage=self.storage,
            people_repo=self.people_repo,
            media_repo=self.media_repo,
            jobs_repo=self.jobs_repo,
            processor=MediaProcessor(self.storage),
            classifier=ClassificationPipeline(stage1=stage1),
        )
        ingest = asyncio.run(
            staging.process_job_inbox(
                job_id=job1["id"],
                submitted_url="https://www.babepedia.com/babe/Sofia_Gomez",
                person_id=int(person["id"]),
                source_override="Babepedia",
            )
        )
        self.assertEqual(ingest["imported"], 3)
        babe_dir = self.media_dir / "People" / "Sofia Gomez" / "Babepedia"
        self.assertEqual(len(list(babe_dir.glob("*.jpg"))), 3)
        sources = self.people_repo.get_person_sources(int(person["id"]))
        self.assertEqual(sources[0]["name"], "Babepedia")
        self.assertEqual(sources[0]["count"], 3)

        # Run 2 with archive enabled: skips first 3 already-archived photos and downloads the next 3!
        job2 = self.jobs_repo.create_job(
            "download",
            payload={"url": "https://www.babepedia.com/babe/Sofia_Gomez", "source_override": "Babepedia"},
        )
        outcome2 = runner.run(
            job_id=job2["id"],
            url="https://www.babepedia.com/babe/Sofia_Gomez",
            tool="gallery-dl",
            profile=babe_profile,
        )
        self.assertEqual(outcome2.skipped_archived, 3)
        self.assertEqual(outcome2.downloaded_items, 3)
        self.assertEqual(len(set(fetched_urls)), 6)

    def test_reddit_autocomplete_cookies_and_follow_auto_stages_subreddits_and_babepedia(self) -> None:
        from app.providers._http import load_cookie_header

        # 1. Verify Netscape cookies.txt loader extracts matching reddit.com cookies safely
        cookies_file = self.config_dir / "cookies.txt"
        cookies_file.write_text(
            "# Netscape HTTP Cookie File\n"
            ".reddit.com\tTRUE\t/\tTRUE\t0\treddit_session\ttest_sess_123\n"
            ".reddit.com\tTRUE\t/\tFALSE\t0\tover18\t1\n"
            ".otherdomain.com\tTRUE\t/\tTRUE\t0\tignored\txyz\n",
            encoding="utf-8",
        )
        cookie_hdr = load_cookie_header(cookies_file, "https://www.reddit.com/subreddits/search.json")
        self.assertIsNotNone(cookie_hdr)
        assert cookie_hdr is not None
        self.assertIn("reddit_session=test_sess_123", cookie_hdr)
        self.assertIn("over18=1", cookie_hdr)
        self.assertNotIn("ignored=xyz", cookie_hdr)

        # 2. Simulate /subreddits/search.json failing with 403 while /api/subreddit_autocomplete_v2.json succeeds
        async def fake_reddit_http(
            method: str,
            url: str,
            headers: Any = None,
            params: Any = None,
            json_body: Any = None,
        ) -> dict[str, Any]:
            if "/subreddits/search.json" in url:
                raise RuntimeError("HTTP 403 Forbidden")
            if "/api/subreddit_autocomplete_v2.json" in url:
                return {
                    "data": {
                        "children": [
                            {
                                "kind": "t5",
                                "data": {
                                    "display_name": "SofiaGomez",
                                    "title": "Sofia Gomez",
                                    "public_description": "Sofia Gomez community",
                                    "subscribers": 91000,
                                    "over18": True,
                                    "subreddit_type": "public",
                                },
                            },
                            {
                                "kind": "t5",
                                "data": {
                                    "display_name": "SofiaGomezPics",
                                    "title": "Sofia Gomez Pics",
                                    "public_description": "Gallery",
                                    "subscribers": 12000,
                                    "over18": False,
                                    "subreddit_type": "public",
                                },
                            },
                        ]
                    }
                }
            return {}

        clock = {"now": 100.0}

        async def fake_babe_request(url: str, headers: Any, params: Any) -> tuple[str, str]:
            if "search" in url:
                return SAMPLE_BABEPEDIA_SEARCH_HTML, url
            return SAMPLE_BABEPEDIA_HTML, "https://www.babepedia.com/babe/Sofia_Gomez"

        async def fake_sleep(delay: float) -> None:
            clock["now"] += delay

        async def fake_portrait_fetch(url: str) -> tuple[bytes, str]:
            return b"\xff\xd8\xff\xe0fake-jpeg-bytes", "image/jpeg"

        registry = ProviderRegistry()
        registry.register(
            BabepediaProvider(
                self.provider_config,
                cache_dir=self.storage.providers_cache_dir,
                request_fn=fake_babe_request,
                monotonic_fn=lambda: clock["now"],
                sleep_fn=fake_sleep,
            )
        )
        registry.register(
            RedditVisualProvider(
                self.provider_config,
                registry=registry,
                http_request=fake_reddit_http,
                cookies_path=cookies_file,
            )
        )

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

        # Follow directly from Discover (with queue_initial_downloads=False)
        follow_res = asyncio.run(
            service.follow_subject(
                provider="babepedia",
                external_id="Sofia_Gomez",
                queue_initial_downloads=False,
            )
        )
        self.assertTrue(follow_res["created"])
        # Babepedia gallery pull MUST be queued automatically in the background
        self.assertEqual(len(follow_res["queued_jobs"]), 1)
        self.assertEqual(fake_worker.calls[0]["urls"], ["https://www.babepedia.com/babe/Sofia_Gomez"])
        self.assertEqual(fake_worker.calls[0]["source_override"], "Babepedia")

        # Matching Reddit subreddits discovered via autocomplete MUST be staged automatically as Download Sources
        staged_urls = {u for s in follow_res["auto_created_schedules"] for u in s["urls"]}
        self.assertIn("https://www.reddit.com/r/SofiaGomez/", staged_urls)
        self.assertIn("https://www.reddit.com/r/SofiaGomezPics/", staged_urls)


if __name__ == "__main__":
    unittest.main()
