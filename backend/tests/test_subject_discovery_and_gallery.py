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
        self.assertIsNone(fake_worker.calls[0]["source_override"])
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

        # Stage Run 1: Babepedia profile photos have no specific original publication -> Gallery/Photos/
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
                source_override="Babepedia",  # Even legacy aggregator overrides are ignored
            )
        )
        self.assertEqual(ingest["imported"], 3)
        gallery_dir = self.media_dir / "People" / "Sofia Gomez" / "Gallery" / "Photos"
        self.assertEqual(len(list(gallery_dir.glob("*.jpg"))), 3)
        sources = self.people_repo.get_person_sources(int(person["id"]))
        self.assertEqual(sources[0]["name"], "Gallery")
        self.assertEqual(sources[0]["count"], 3)

        # Run 2 with archive enabled: skips first 3 already-archived photos and downloads the next 3!
        job2 = self.jobs_repo.create_job(
            "download",
            payload={"url": "https://www.babepedia.com/babe/Sofia_Gomez", "source_override": None},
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
        self.assertIsNone(fake_worker.calls[0]["source_override"])

        # Matching Reddit subreddits discovered via autocomplete MUST be staged automatically as Download Sources
        staged_urls = {u for s in follow_res["auto_created_schedules"] for u in s["urls"]}
        self.assertIn("https://www.reddit.com/r/SofiaGomez/", staged_urls)
        self.assertIn("https://www.reddit.com/r/SofiaGomezPics/", staged_urls)

    def test_babepedia_downloader_crawls_linked_sub_galleries_and_direct_gallery_urls(self) -> None:
        from app.services.download_profiles import DownloadSourceProfile
        from app.services.downloader import (
            DownloadRunner,
            is_babepedia_gallery_url,
            is_babepedia_profile_url,
        )

        sydney_profile_html = """<!doctype html>
        <html>
        <head><link rel="canonical" href="https://www.babepedia.com/babe/Sydney_Sweeney" /></head>
        <body>
          <main id="content">
            <h1 id="babename">Sydney Sweeney</h1>
            <div id="profimg">
              <a class="img" href="/pics/Sydney%20Sweeney.jpg"><img class="thumbnail" src="/pics/Sydney%20Sweeney_thumb3.jpg" /></a>
            </div>
            <div class="separate">
              <h2>Sydney Sweeney Galleries</h2>
              <div id="thumbs" class="thumbsblock">
                <div class="thumbshot thumb-top">
                  <a href="/gallery/Sydney_Sweeney/387656">
                    <img data-src="/galleries-thumbs/SYRN-SydneySweeneyTheater/001.jpg" class="thumbimg lazy" />
                    <span class="thumbtext">Sydney Sweeney poses playfully in lingerie in an empty theater</span>
                  </a>
                </div>
              </div>
            </div>
            <div class="separate">
              <h2>Sydney Sweeney Photos</h2>
              <div class="gallery useruploads2">
                <div class="thumbnail"><a href="/user-uploads/Sydney Sweeney.jpg" class="img" rel="gallery"></a></div>
                <div class="thumbnail"><a href="/user-uploads/Sydney Sweeney2.jpg" class="img" rel="gallery"></a></div>
              </div>
            </div>
            <div id="morelikethumbs">
              <a href="/gallery/Other_Model/999999">Other Model Gallery</a>
            </div>
          </main>
        </body>
        </html>
        """

        sydney_gallery_html = """<!doctype html>
        <html>
        <head>
          <link rel="apple-touch-icon" href="/apple-touch-icon.png" />
        </head>
        <body>
          <main id="content">
            <div class="separate">
              <div id="gallery">
                <div class="gallerynavigation"></div>
                <h1>Sydney Sweeney poses playfully in lingerie in an empty theater</h1>
                <h2 class="featuring">featuring <a href="/babe/Sydney_Sweeney">Sydney Sweeney</a></h2>
                <a href="/galleries/SYRN-SydneySweeneyTheater/001.jpg" class="img" rel="gallery">
                  <img src="/galleries-thumbs/SYRN-SydneySweeneyTheater/001.jpg" />
                </a>
                <a href="/galleries/SYRN-SydneySweeneyTheater/002.jpg" class="img" rel="gallery">
                  <img src="/galleries-thumbs/SYRN-SydneySweeneyTheater/002.jpg" />
                </a>
                <a href="/galleries/SYRN-SydneySweeneyTheater/003.jpg" class="img" rel="gallery">
                  <img src="/galleries-thumbs/SYRN-SydneySweeneyTheater/003.jpg" />
                </a>
              </div>
            </div>
          </main>
        </body>
        </html>
        """

        self.assertTrue(is_babepedia_profile_url("https://www.babepedia.com/babe/Sydney_Sweeney"))
        self.assertTrue(is_babepedia_profile_url("https://www.babepedia.com/gallery/Sydney_Sweeney/387656"))
        self.assertTrue(is_babepedia_gallery_url("https://www.babepedia.com/gallery/Sydney_Sweeney/387656"))
        self.assertFalse(is_babepedia_gallery_url("https://www.babepedia.com/babe/Sydney_Sweeney"))

        html_calls: list[str] = []
        img_calls: list[str] = []

        def fake_html(url: str, headers: dict[str, str]) -> tuple[str, str]:
            html_calls.append(url)
            if "/gallery/Sydney_Sweeney/387656" in url:
                return sydney_gallery_html, "https://www.babepedia.com/gallery/Sydney_Sweeney/387656"
            return sydney_profile_html, "https://www.babepedia.com/babe/Sydney_Sweeney"

        def fake_img(url: str, headers: dict[str, str]) -> tuple[bytes, str]:
            img_calls.append(url)
            return (b"\xff\xd8\xff\xe0" + url.encode("utf-8") + b"0" * 120), "image/jpeg"

        runner = DownloadRunner(
            storage=self.storage,
            cookies_path=self.config_dir / "cookies.txt",
            archives_dir=self.storage.cache_dir / "archives",
            html_fetcher=fake_html,
            image_fetcher=fake_img,
        )
        profile = DownloadSourceProfile(
            slug="babepedia",
            display_name="Babepedia",
            domains=["babepedia.com"],
            max_items=None,
            sleep_request_sec=0.0,
            use_archive=False,
        )

        # 1. Profile URL must download portrait + 2 user uploads + 3 sub-gallery photos = 6 total (ignoring Other_Model)
        job_profile = self.jobs_repo.create_job(
            "download",
            payload={"url": "https://www.babepedia.com/babe/Sydney_Sweeney"},
        )
        outcome = runner.run(
            job_id=job_profile["id"],
            url="https://www.babepedia.com/babe/Sydney_Sweeney",
            tool="gallery-dl",
            profile=profile,
        )
        self.assertEqual(outcome.exit_code, 0)
        self.assertEqual(outcome.downloaded_items, 6)
        self.assertIn("https://www.babepedia.com/gallery/Sydney_Sweeney/387656", html_calls)
        self.assertFalse(any("Other_Model" in u for u in html_calls))
        self.assertTrue(any("/galleries/SYRN-SydneySweeneyTheater/001.jpg" in u for u in img_calls))
        self.assertFalse(any("galleries-thumbs" in u or "apple-touch-icon" in u for u in img_calls))
        staged_names = sorted(p.name for p in outcome.staging_dir.glob("*.jpg"))
        self.assertIn("Gallery_387656_001.jpg", staged_names)
        self.assertIn("Gallery_387656_003.jpg", staged_names)

        # 2. Direct /gallery/<Slug>/<id> URL also works cleanly on its own
        img_calls.clear()
        job_gal = self.jobs_repo.create_job(
            "download",
            payload={"url": "https://www.babepedia.com/gallery/Sydney_Sweeney/387656"},
        )
        outcome_gal = runner.run(
            job_id=job_gal["id"],
            url="https://www.babepedia.com/gallery/Sydney_Sweeney/387656",
            tool="gallery-dl",
            profile=profile,
        )
        self.assertEqual(outcome_gal.exit_code, 0)
        self.assertEqual(outcome_gal.downloaded_items, 3)

    def test_reddit_over18_probe_and_canonical_subreddit_fallback_when_blocked(self) -> None:
        from app.providers.reddit import (
            build_canonical_subreddit_slug,
            parse_old_reddit_subreddit_search_html,
            parse_reddit_subreddit_html_probe,
        )

        # 1. Verify /over18?dest=...%2Fr%2FSydneySweeney%2F redirect is recognized as an existing NSFW subreddit
        self.assertEqual(build_canonical_subreddit_slug("Sydney Sweeney"), "SydneySweeney")
        probed = parse_reddit_subreddit_html_probe(
            "SydneySweeney",
            "<html><head><title>over 18?</title></head><body>You must be at least eighteen to view this content.</body></html>",
            "https://old.reddit.com/over18?dest=https%3A%2F%2Fold.reddit.com%2Fr%2FSydneySweeney%2F",
        )
        self.assertIsNotNone(probed)
        assert probed is not None
        self.assertEqual(probed["display_name"], "SydneySweeney")
        self.assertTrue(probed["over18"])

        # 2. Verify old.reddit.com HTML search parser extracts matching subreddits
        parsed_html_subs = parse_old_reddit_subreddit_search_html(
            '<div class="search-result-subreddit">'
            '<a class="search-subreddit-link may-blank" href="https://old.reddit.com/r/SydneySweeney/">r/SydneySweeney</a>'
            '<span class="search-subscribers">412,500 subscribers</span>'
            '</div>'
        )
        self.assertEqual(len(parsed_html_subs), 1)
        self.assertEqual(parsed_html_subs[0]["display_name"], "SydneySweeney")
        self.assertEqual(parsed_html_subs[0]["subscribers"], 412500)

        # 3. Verify that when Reddit blocks ALL unauthenticated API requests (403 Blocked),
        # Centerfold suggests & stages https://www.reddit.com/r/SydneySweeney/ instead of /search/?q=...
        async def blocked_reddit_http(*args: Any, **kwargs: Any) -> dict[str, Any]:
            raise RuntimeError("HTTP 403 Blocked")

        sydney_html = """<!doctype html>
        <html>
        <head><link rel="canonical" href="https://www.babepedia.com/babe/Sydney_Sweeney" /></head>
        <body>
          <h1 id="babename">Sydney Sweeney</h1>
          <div id="profimg"><a class="img" href="/pics/Sydney%20Sweeney.jpg"></a></div>
        </body>
        </html>
        """

        async def fake_babe(url: str, headers: Any, params: Any) -> tuple[str, str]:
            return sydney_html, "https://www.babepedia.com/babe/Sydney_Sweeney"

        async def fake_portrait(url: str) -> tuple[bytes, str]:
            return b"\xff\xd8\xff\xe0fake-jpeg-bytes", "image/jpeg"

        registry = ProviderRegistry()
        registry.register(
            BabepediaProvider(
                self.provider_config,
                cache_dir=self.storage.providers_cache_dir,
                request_fn=fake_babe,
            )
        )
        registry.register(
            RedditVisualProvider(
                self.provider_config,
                registry=registry,
                http_request=blocked_reddit_http,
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
            portrait_fetcher=fake_portrait,
        )

        follow_res = asyncio.run(
            service.follow_subject(
                provider="babepedia",
                external_id="Sydney_Sweeney",
                queue_initial_downloads=False,
            )
        )
        staged_urls = {u for s in follow_res["auto_created_schedules"] for u in s["urls"]}
        self.assertIn("https://www.reddit.com/r/SydneySweeney/", staged_urls)
        self.assertFalse(any("/search/?q=" in u for u in staged_urls))

    def test_origin_based_source_rules_exclude_aggregators_and_accept_platforms_and_studios(self) -> None:
        import re
        from app.classifier import ClassificationInput, ClassificationPipeline, Stage1RulesClassifier
        from app.classifier.stage1_rules import SourceRule

        stage1 = Stage1RulesClassifier(self.storage.sources_yaml_path)
        if not stage1.rules:
            # Sandbox without PyYAML: seed equivalent core rules directly
            stage1._rules = [
                SourceRule(
                    slug="playboy",
                    name="Playboy",
                    category="publication",
                    priority=100,
                    domains=["playboy.com"],
                    keywords=["playboy", "playmate"],
                    patterns=[r"\bplayboy\b"],
                    compiled_patterns=[re.compile(r"\bplayboy\b", re.IGNORECASE)],
                ),
                SourceRule(
                    slug="instagram",
                    name="Instagram",
                    category="social",
                    priority=70,
                    domains=["instagram.com", "instagr.am"],
                    keywords=["instagram"],
                    patterns=[r"\binstagram\b"],
                    compiled_patterns=[re.compile(r"\binstagram\b", re.IGNORECASE)],
                ),
                SourceRule(
                    slug="tiktok",
                    name="TikTok",
                    category="social",
                    priority=70,
                    domains=["tiktok.com"],
                    keywords=["tiktok"],
                    patterns=[r"\btiktok\b"],
                    compiled_patterns=[re.compile(r"\btiktok\b", re.IGNORECASE)],
                ),
                SourceRule(
                    slug="twitter_x",
                    name="Twitter X",
                    category="social",
                    priority=65,
                    domains=["x.com", "twitter.com"],
                    keywords=["twitter"],
                    patterns=[r"\btwitter\b"],
                    compiled_patterns=[re.compile(r"\btwitter\b", re.IGNORECASE)],
                ),
                # Even if an old config still has a legacy reddit rule, aggregator hosts must NOT match
                SourceRule(
                    slug="reddit",
                    name="Reddit",
                    category="social",
                    priority=60,
                    domains=["reddit.com"],
                    keywords=["reddit"],
                    patterns=[r"\breddit\b"],
                    compiled_patterns=[re.compile(r"\breddit\b", re.IGNORECASE)],
                ),
            ]
        pipeline = ClassificationPipeline(stage1=stage1)

        # First-party platforms stay as their own source
        ig = asyncio.run(
            pipeline.classify(
                ClassificationInput(
                    filename="post_001.jpg",
                    source_url="https://www.instagram.com/p/ABC123/",
                )
            )
        )
        self.assertEqual(ig.source_name, "Instagram")

        tt = asyncio.run(
            pipeline.classify(
                ClassificationInput(
                    filename="dance_clip.mp4",
                    source_url="https://www.tiktok.com/@creator/video/987654321",
                )
            )
        )
        self.assertEqual(tt.source_name, "TikTok")

        # Aggregators (Reddit & Babepedia) leave source blank (Gallery) when no original credit exists
        reddit_plain = asyncio.run(
            pipeline.classify(
                ClassificationInput(
                    filename="candid_01.jpg",
                    source_url="https://www.reddit.com/r/MiriamGonzalez/comments/xyz/candid/",
                    title="Miriam Gonzalez smiling",
                    extra_metadata={"subreddit": "MiriamGonzalez", "extractor": "reddit"},
                )
            )
        )
        self.assertIsNone(reddit_plain.source_name)

        babe_plain = asyncio.run(
            pipeline.classify(
                ClassificationInput(
                    filename="Miriam_Gonzalez.jpg",
                    source_url="https://www.babepedia.com/babe/Miriam_Gonzalez",
                    title="Miriam Gonzalez",
                )
            )
        )
        self.assertIsNone(babe_plain.source_name)

        # Aggregator post that explicitly names the publication/watermark resolves to that publication
        reddit_playboy = asyncio.run(
            pipeline.classify(
                ClassificationInput(
                    filename="scan_02.jpg",
                    source_url="https://www.reddit.com/r/MiriamGonzalez/comments/abc/playboy/",
                    title="Miriam Gonzalez - Playboy Cyber Girl",
                    extra_metadata={"subreddit": "MiriamGonzalez"},
                )
            )
        )
        self.assertEqual(reddit_playboy.source_name, "Playboy")

        # Stash studio metadata resolves directly to that studio
        stash_studio = asyncio.run(
            pipeline.classify(
                ClassificationInput(
                    filename="scene_4k.mp4",
                    extra_metadata={"studio": "Vixen"},
                )
            )
        )
        self.assertEqual(stash_studio.source_name, "Vixen")

    def test_babepedia_miriam_gonzalez_profile_gallery_and_playboy_album_duplicate_quality_arbitration(self) -> None:
        """
        End-to-end verification of the Miriam Gonzalez example:
          - https://www.babepedia.com/babe/Miriam_Gonzalez profile photos -> Gallery/Photos/
          - https://www.babepedia.com/gallery/Miriam_Gonzalez/370020 (Source: Playboy) -> Playboy/
          - Duplicate photo 1 (profile lower-res 800x1200 in Gallery, album higher-res 1600x2400 in Playboy):
              upgrades file bytes in-place to 1600x2400 AND promotes source from Gallery -> Playboy.
          - Duplicate photo 2 (profile higher-res 2000x3000 in Gallery, album lower-res 1000x1500 in Playboy):
              keeps higher-res 2000x3000 bytes AND promotes source from Gallery -> Playboy.
          - Unique profile photo 3 stays in Gallery/Photos/.
          - Unique album photo 4 lands in Playboy/.
        """
        import re
        import struct
        from app.classifier import ClassificationPipeline, Stage1RulesClassifier
        from app.classifier.stage1_rules import SourceRule
        from app.services.download_profiles import DownloadSourceProfile
        from app.services.downloader import DownloadRunner
        from app.services.staging import StagingPipeline

        def make_png(width: int, height: int, marker: bytes) -> bytes:
            ihdr = struct.pack(">I4sIIBBBBB", 13, b"IHDR", width, height, 8, 2, 0, 0, 0)
            return b"\x89PNG\r\n\x1a\n" + ihdr + b"\x00\x00\x00\x00" + marker + (b"\x00" * 128)

        miriam_profile_html = """<!doctype html>
        <html>
        <head><link rel="canonical" href="https://www.babepedia.com/babe/Miriam_Gonzalez" /></head>
        <body>
          <main id="content">
            <h1 id="babename">Miriam Gonzalez</h1>
            <div id="profimg">
              <a class="img" href="/pics/Miriam_Gonzalez_dup1_low.png"></a>
            </div>
            <div class="gallery useruploads2">
              <a class="img" href="/pics/Miriam_Gonzalez_dup2_high.png"></a>
              <a class="img" href="/pics/Miriam_Gonzalez_only_profile.png"></a>
            </div>
            <div class="separate">
              <h2>Miriam Gonzalez Galleries</h2>
              <div id="thumbs" class="thumbsblock">
                <div class="thumbshot">
                  <a href="/gallery/Miriam_Gonzalez/370020">
                    <span class="thumbtext">Miriam Gonzalez in Playboy</span>
                  </a>
                </div>
              </div>
            </div>
          </main>
        </body>
        </html>
        """

        miriam_playboy_gallery_html = """<!doctype html>
        <html>
        <head>
          <title>Miriam Gonzalez - Playboy Gallery - Babepedia</title>
          <link rel="canonical" href="https://www.babepedia.com/gallery/Miriam_Gonzalez/370020" />
        </head>
        <body>
          <main id="content">
            <h1>Miriam Gonzalez</h1>
            <div class="gallerysource">Source: <a href="/site/Playboy">Playboy</a> · <time datetime="2001-03-01">March 2001</time></div>
            <div id="thumbs">
              <a href="/galleries/Playboy-MiriamGonzalez/001.png"></a>
              <a href="/galleries/Playboy-MiriamGonzalez/002.png"></a>
              <a href="/galleries/Playboy-MiriamGonzalez/003.png"></a>
            </div>
          </main>
        </body>
        </html>
        """

        image_payloads = {
            "https://www.babepedia.com/pics/Miriam_Gonzalez_dup1_low.png": make_png(800, 1200, b"HASH:aaaaaaaaaaaaaaaa:low1"),
            "https://www.babepedia.com/pics/Miriam_Gonzalez_dup2_high.png": make_png(2000, 3000, b"HASH:bbbbbbbbbbbbbbbb:high2" + b"X" * 512),
            "https://www.babepedia.com/pics/Miriam_Gonzalez_only_profile.png": make_png(1200, 1800, b"HASH:cccccccccccccccc:uniq3"),
            "https://www.babepedia.com/galleries/Playboy-MiriamGonzalez/001.png": make_png(1600, 2400, b"HASH:aaaaaaaaaaaaaaaa:high1" + b"Y" * 512),
            "https://www.babepedia.com/galleries/Playboy-MiriamGonzalez/002.png": make_png(1000, 1500, b"HASH:bbbbbbbbbbbbbbbb:low2"),
            "https://www.babepedia.com/galleries/Playboy-MiriamGonzalez/003.png": make_png(1800, 2700, b"HASH:dddddddddddddddd:uniq4"),
        }

        class _DeterministicHashProcessor(MediaProcessor):
            def probe(self, file_path: Path, media_type: str = "image"):  # type: ignore[override]
                res = super().probe(file_path, media_type)
                raw = file_path.read_bytes()
                m = re.search(rb"HASH:([0-9a-f]{16}):", raw)
                if m:
                    res.phash = m.group(1).decode("ascii")
                return res

        def fake_html_fetch(url: str, headers: dict[str, str]) -> tuple[str, str]:
            if "/gallery/Miriam_Gonzalez/370020" in url:
                return miriam_playboy_gallery_html, "https://www.babepedia.com/gallery/Miriam_Gonzalez/370020"
            return miriam_profile_html, "https://www.babepedia.com/babe/Miriam_Gonzalez"

        def fake_img_fetch(url: str, headers: dict[str, str]) -> tuple[bytes, str]:
            return image_payloads[url], "image/png"

        runner = DownloadRunner(
            storage=self.storage,
            cookies_path=self.config_dir / "cookies.txt",
            archives_dir=self.storage.cache_dir / "archives",
            html_fetcher=fake_html_fetch,
            image_fetcher=fake_img_fetch,
        )
        profile = DownloadSourceProfile(
            slug="babepedia",
            display_name="Babepedia",
            domains=["babepedia.com"],
            max_items=20,
            sleep_request_sec=0.0,
            use_archive=False,
        )

        job = self.jobs_repo.create_job(
            "download",
            payload={"url": "https://www.babepedia.com/babe/Miriam_Gonzalez"},
        )
        outcome = runner.run(
            job_id=job["id"],
            url="https://www.babepedia.com/babe/Miriam_Gonzalez",
            tool="gallery-dl",
            profile=profile,
        )
        self.assertEqual(outcome.exit_code, 0)
        self.assertEqual(outcome.downloaded_items, 6)

        person = self.people_repo.create_person(display_name="Miriam Gonzalez")
        stage1 = Stage1RulesClassifier(self.storage.sources_yaml_path)
        if not stage1.rules:
            stage1._rules = [
                SourceRule(
                    slug="playboy",
                    name="Playboy",
                    category="publication",
                    priority=100,
                    domains=["playboy.com"],
                    keywords=["playboy"],
                    patterns=[r"\bplayboy\b"],
                    compiled_patterns=[re.compile(r"\bplayboy\b", re.IGNORECASE)],
                ),
            ]
        staging = StagingPipeline(
            storage=self.storage,
            people_repo=self.people_repo,
            media_repo=self.media_repo,
            jobs_repo=self.jobs_repo,
            processor=_DeterministicHashProcessor(self.storage),
            classifier=ClassificationPipeline(stage1=stage1),
        )

        summary = asyncio.run(
            staging.process_job_inbox(
                job_id=job["id"],
                submitted_url="https://www.babepedia.com/babe/Miriam_Gonzalez",
                person_id=int(person["id"]),
            )
        )
        # 4 unique photos remain (3 in Playboy, 1 in Gallery), 0 duplicates left behind:
        # 1 lower-res duplicate skipped + 1 higher-res duplicate upgraded in-place inside Playboy.
        self.assertEqual(summary["imported"], 4)
        self.assertEqual(summary["duplicates_skipped"], 1)
        self.assertEqual(summary["duplicates_upgraded"], 1)
        self.assertEqual(summary["duplicates_reassigned"], 0)

        sources = {s["name"]: s["count"] for s in self.people_repo.get_person_sources(int(person["id"]))}
        self.assertEqual(sources, {"Playboy": 3, "Gallery": 1})

        # Verify dimensions of each surviving photo: both duplicate pairs kept the highest resolution
        all_items = self.media_repo.list_media_paginated(person_id=int(person["id"]), page=1, page_size=20)["items"]
        self.assertEqual(len(all_items), 4)
        by_phash: dict[str, dict[str, Any]] = {}
        with self.db.connect() as conn:
            for row in conn.execute(
                "SELECT m.id, m.phash, m.width, m.height, m.relative_path, s.name AS source_name "
                "FROM media_items m JOIN sources s ON s.id = m.source_id WHERE m.person_id = ?",
                (int(person["id"]),),
            ).fetchall():
                by_phash[str(row["phash"])] = dict(row)

        # dup1: upgraded from 800x1200 (Gallery) -> 1600x2400 (Playboy)
        self.assertEqual(by_phash["aaaaaaaaaaaaaaaa"]["source_name"], "Playboy")
        self.assertEqual((by_phash["aaaaaaaaaaaaaaaa"]["width"], by_phash["aaaaaaaaaaaaaaaa"]["height"]), (1600, 2400))
        self.assertIn("/Playboy/", by_phash["aaaaaaaaaaaaaaaa"]["relative_path"])

        # dup2: kept higher-res 2000x3000 bytes AND promoted from Gallery -> Playboy
        self.assertEqual(by_phash["bbbbbbbbbbbbbbbb"]["source_name"], "Playboy")
        self.assertEqual((by_phash["bbbbbbbbbbbbbbbb"]["width"], by_phash["bbbbbbbbbbbbbbbb"]["height"]), (2000, 3000))
        self.assertIn("/Playboy/", by_phash["bbbbbbbbbbbbbbbb"]["relative_path"])

        # uniq3: profile-only photo stays in Gallery/Photos/
        self.assertEqual(by_phash["cccccccccccccccc"]["source_name"], "Gallery")
        self.assertIn("/Gallery/Photos/", by_phash["cccccccccccccccc"]["relative_path"])

        # uniq4: album-only photo in Playboy/
        self.assertEqual(by_phash["dddddddddddddddd"]["source_name"], "Playboy")
        self.assertIn("/Playboy/", by_phash["dddddddddddddddd"]["relative_path"])

    def test_duplicate_arbitration_prefers_older_source_date_and_higher_quality_file(self) -> None:
        """
        When the same image arrives from two real sources (e.g. Twitter X and Instagram):
          - The older posting/metadata date determines the winning source.
          - The higher-resolution file bytes always survive.
        """
        import json
        import re
        import struct
        from app.classifier import ClassificationPipeline, Stage1RulesClassifier
        from app.classifier.stage1_rules import SourceRule
        from app.services.staging import StagingPipeline

        def make_png(width: int, height: int, marker: bytes) -> bytes:
            ihdr = struct.pack(">I4sIIBBBBB", 13, b"IHDR", width, height, 8, 2, 0, 0, 0)
            return b"\x89PNG\r\n\x1a\n" + ihdr + b"\x00\x00\x00\x00" + marker + (b"\x00" * 128)

        class _DeterministicHashProcessor(MediaProcessor):
            def probe(self, file_path: Path, media_type: str = "image"):  # type: ignore[override]
                res = super().probe(file_path, media_type)
                raw = file_path.read_bytes()
                m = re.search(rb"HASH:([0-9a-f]{16}):", raw)
                if m:
                    res.phash = m.group(1).decode("ascii")
                return res

        person = self.people_repo.create_person(display_name="Ana de Armas")
        stage1 = Stage1RulesClassifier(self.storage.sources_yaml_path)
        if not stage1.rules:
            stage1._rules = [
                SourceRule(
                    slug="instagram",
                    name="Instagram",
                    category="social",
                    priority=70,
                    domains=["instagram.com"],
                    keywords=["instagram"],
                    patterns=[r"\binstagram\b"],
                    compiled_patterns=[re.compile(r"\binstagram\b", re.IGNORECASE)],
                ),
                SourceRule(
                    slug="twitter_x",
                    name="Twitter X",
                    category="social",
                    priority=65,
                    domains=["x.com", "twitter.com"],
                    keywords=["twitter"],
                    patterns=[r"\btwitter\b"],
                    compiled_patterns=[re.compile(r"\btwitter\b", re.IGNORECASE)],
                ),
            ]
        staging = StagingPipeline(
            storage=self.storage,
            people_repo=self.people_repo,
            media_repo=self.media_repo,
            jobs_repo=self.jobs_repo,
            processor=_DeterministicHashProcessor(self.storage),
            classifier=ClassificationPipeline(stage1=stage1),
        )

        # Job 1: Newer Twitter X repost arrives first (2024-05-10), lower res 900x1200
        job1 = self.jobs_repo.create_job("download", payload={"url": "https://x.com/example/status/1"})
        inbox1 = self.storage.resolve_inbox_job_dir(job1["id"])
        inbox1.mkdir(parents=True, exist_ok=True)
        img1 = inbox1 / "tweet_img.png"
        img1.write_bytes(make_png(900, 1200, b"HASH:1122334455667788:twitter"))
        (inbox1 / "tweet_img.png.json").write_text(
            json.dumps(
                {
                    "webpage_url": "https://x.com/example/status/1",
                    "date": "2024-05-10T18:00:00Z",
                    "title": "Beach photo",
                }
            ),
            encoding="utf-8",
        )
        res1 = asyncio.run(
            staging.process_job_inbox(
                job_id=job1["id"],
                submitted_url="https://x.com/example/status/1",
                person_id=int(person["id"]),
            )
        )
        self.assertEqual(res1["imported"], 1)

        # Job 2: Older original Instagram post arrives later (2024-05-02), higher res 1800x2400
        job2 = self.jobs_repo.create_job("download", payload={"url": "https://www.instagram.com/p/orig1/"})
        inbox2 = self.storage.resolve_inbox_job_dir(job2["id"])
        inbox2.mkdir(parents=True, exist_ok=True)
        img2 = inbox2 / "ig_orig.png"
        img2.write_bytes(make_png(1800, 2400, b"HASH:1122334455667788:instagram" + b"Z" * 256))
        (inbox2 / "ig_orig.png.json").write_text(
            json.dumps(
                {
                    "webpage_url": "https://www.instagram.com/p/orig1/",
                    "date": "2024-05-02T10:00:00Z",
                    "title": "Original IG post",
                }
            ),
            encoding="utf-8",
        )
        res2 = asyncio.run(
            staging.process_job_inbox(
                job_id=job2["id"],
                submitted_url="https://www.instagram.com/p/orig1/",
                person_id=int(person["id"]),
            )
        )
        self.assertEqual(res2["imported"], 0)
        self.assertEqual(res2["duplicates_upgraded"], 1)
        self.assertEqual(res2["duplicates_reassigned"], 1)

        # Job 3: Even newer Twitter X repost (2024-06-01), lower res 720x960 -> must NOT overwrite Instagram
        job3 = self.jobs_repo.create_job("download", payload={"url": "https://x.com/example/status/2"})
        inbox3 = self.storage.resolve_inbox_job_dir(job3["id"])
        inbox3.mkdir(parents=True, exist_ok=True)
        img3 = inbox3 / "tweet_repost.png"
        img3.write_bytes(make_png(720, 960, b"HASH:1122334455667788:repost"))
        (inbox3 / "tweet_repost.png.json").write_text(
            json.dumps(
                {
                    "webpage_url": "https://x.com/example/status/2",
                    "date": "2024-06-01T12:00:00Z",
                    "title": "Later repost",
                }
            ),
            encoding="utf-8",
        )
        res3 = asyncio.run(
            staging.process_job_inbox(
                job_id=job3["id"],
                submitted_url="https://x.com/example/status/2",
                person_id=int(person["id"]),
            )
        )
        self.assertEqual(res3["imported"], 0)
        self.assertEqual(res3["duplicates_upgraded"], 0)
        self.assertEqual(res3["duplicates_reassigned"], 0)

        # Final library state: 1 item, in Instagram (older date), 1800x2400 (highest quality), date 2024-05-02
        items = self.media_repo.list_media_paginated(person_id=int(person["id"]), page=1, page_size=10)["items"]
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["source_name"], "Instagram")
        self.assertEqual((item["width"], item["height"]), (1800, 2400))
        self.assertTrue(str(item["captured_date"]).startswith("2024-05-02"))


if __name__ == "__main__":
    unittest.main()
