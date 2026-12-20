"""Unit tests for BabepediaProvider: real HTML parsing, caching, rate limiting, and Follow integration."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.database import Database
from app.db.repositories import MediaRepository, PeopleRepository
from app.providers.babepedia import (
    BabepediaProvider,
    parse_profile_html,
    parse_search_html,
    parse_trending_html,
)
from app.providers.base import ProviderRegistry
from app.providers.config_store import ProviderConfigStore
from app.services.discovery import DiscoveryService
from app.services.media_processor import MediaProcessor
from app.storage import StorageManager

REAL_PROFILE_FIXTURE = (
    REPO_ROOT
    / "public"
    / "assets"
    / "aistudio"
    / "Paste_December_20__2026_-_12_31PM_57d0f50a"
)

SAMPLE_SEARCH_HTML = """<!doctype html>
<html>
<body>
  <main id="content">
    <h2>Search Results</h2>
    <div class="thumbsblock">
      <div class="thumbshot">
        <a href="/babe/Autumn_Falls">
          <img class="thumbimg lazy" width="250" height="350" data-src="/pics/Autumn Falls_thumb3.jpg" alt="Autumn Falls">
        </a>
        <span class="thumbtext"><a href="/babe/Autumn_Falls">Autumn Falls</a></span>
      </div>
      <div class="thumbshot">
        <a href="/babe/Sofia_Gomez">
          <img class="thumbimg" width="250" height="350" src="/pics/Sofia Gomez_thumb3.jpg" alt="Sofia Gomez">
        </a>
        <span class="thumbtext"><a href="/babe/Sofia_Gomez">Sofia Gomez</a></span>
      </div>
    </div>
    <div id="morelikethumbs" class="thumbsblock">
      <div class="thumbshot">
        <a href="/babe/Should_Be_Ignored">
          <img class="thumbimg lazy" data-src="/pics/Should Be Ignored_thumb3.jpg" alt="Should Be Ignored">
        </a>
        <span class="thumbtext"><a href="/babe/Should_Be_Ignored">Should Be Ignored</a></span>
      </div>
    </div>
  </main>
  <aside id="sidebar">
    <div id="top25">
      <ol class="lists">
        <li><a href="/babe/Alexandra_Daddario" onmouseover='showthumbs("pics/Alexandra Daddario_thumb.jpg", "Alexandra Daddario")'>Alexandra Daddario</a></li>
      </ol>
    </div>
  </aside>
</body>
</html>
"""

SAMPLE_AKA_PROFILE_HTML = """<!doctype html>
<html>
<head>
  <link rel="canonical" href="https://www.babepedia.com/babe/Sample_Model" />
</head>
<body>
  <div id="name-block">
    <h1 id="babename">Sample Model</h1>
    <div id="aka">aka Jane Doe, J. Model · SampleM</div>
  </div>
  <div id="profimg">
    <a class="img" href="/pics/Sample%20Model.jpg"><img class="thumbnail" src="/pics/Sample%20Model_thumb3.jpg" /></a>
  </div>
  <div id="personal-info-block">
    <div class="info-grid">
      <div class="info-item">
        <span class="label">Born:</span>
        <span class="value">Friday <a href="/birthdays/14-02">14th of February</a> <a href="/born-in-the-year/1998">1998</a></span>
      </div>
      <div class="info-item">
        <span class="label">Birthplace:</span>
        <span class="value"><a href="/topbabespercountry/Canada">Canada</a></span>
      </div>
    </div>
  </div>
  <p id="biotext">Editorial and glamour model from Toronto.<br />Featured in print magazines.</p>
  <div id="socialicons">
    <a class="proficon instagram" href="https://instagram.com/samplemodel"></a>
    <a class="proficon x" href="https://x.com/samplemodel_x"></a>
    <a class="proficon onlyfans" href="https://www.babepedia.com/ofclick?id=999"></a>
  </div>
</body>
</html>
"""


class BabepediaProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.config_dir = self.root / "config"
        self.media_dir = self.root / "media"
        self.storage = StorageManager(self.config_dir, self.media_dir)
        self.storage.bootstrap()
        self.cfg_store = ProviderConfigStore(self.config_dir / "providers.json")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_parse_real_sofia_gomez_profile_fixture(self) -> None:
        self.assertTrue(
            REAL_PROFILE_FIXTURE.is_file(),
            f"Expected real Babepedia HTML fixture at {REAL_PROFILE_FIXTURE}",
        )
        html = REAL_PROFILE_FIXTURE.read_text(encoding="utf-8", errors="replace")
        profile = parse_profile_html(
            html,
            requested_slug="Sofia_Gomez",
            final_url="https://www.babepedia.com/babe/Sofia_Gomez",
        )
        self.assertIsNotNone(profile)
        assert profile is not None

        self.assertEqual(profile.provider, "babepedia")
        self.assertEqual(profile.category, "models")
        self.assertEqual(profile.external_id, "Sofia_Gomez")
        self.assertEqual(profile.display_name, "Sofia Gomez")
        self.assertEqual(profile.birthdate, "2002-06-30")
        self.assertEqual(profile.country, "United States")
        self.assertEqual(profile.avatar_url, "https://www.babepedia.com/pics/Sofia%20Gomez.jpg")
        self.assertIn("Sofia Gomez, also known as sofiiiiagomez, is an American cosplayer", profile.bio)
        self.assertIn("sofiiiiagomez", profile.aliases)

        ext_map = {(e.provider, e.external_id): e.url for e in profile.external_ids}
        self.assertIn(("babepedia_slug", "Sofia_Gomez"), ext_map)
        self.assertIn(("instagram", "sofiiiiagomez"), ext_map)
        self.assertIn(("onlyfans", "sofiiiiagomez"), ext_map)
        self.assertEqual(ext_map[("onlyfans", "sofiiiiagomez")], "https://onlyfans.com/sofiiiiagomez")
        self.assertIn(("tiktok", "sofiiiiagomez"), ext_map)
        self.assertIn(("youtube", "Sofiiiiagomez"), ext_map)
        self.assertIn(("twitch", "sofiiiiagomez"), ext_map)
        self.assertIn(("imdb_id", "nm13941601"), ext_map)
        self.assertIn(("twitter", "sofiiiiagomezzz"), ext_map)
        self.assertIn(("website", "sofiiiiagomez.com"), ext_map)
        self.assertIn(("boobpedia_slug", "Sofia_Gomez"), ext_map)

        # Verify affiliate redirects are excluded and social URLs are preserved for downloader
        self.assertIn("https://instagram.com/sofiiiiagomez", profile.source_urls)
        self.assertIn("https://x.com/sofiiiiagomezzz", profile.source_urls)
        self.assertFalse(any("/ofclick" in u for u in profile.source_urls))

        # Verify ranked sidebar list extraction on the real page
        ranked = parse_trending_html(html, page=1, per_page=10)
        self.assertEqual(len(ranked), 10)
        self.assertEqual(ranked[0].external_id, "Alexandra_Daddario")
        self.assertEqual(ranked[0].display_name, "Alexandra Daddario")
        self.assertEqual(
            ranked[0].thumbnail_url,
            "https://www.babepedia.com/pics/Alexandra%20Daddario_thumb.jpg",
        )

    def test_parse_aka_aliases_and_affiliate_skip(self) -> None:
        profile = parse_profile_html(SAMPLE_AKA_PROFILE_HTML, requested_slug="Sample_Model")
        self.assertIsNotNone(profile)
        assert profile is not None
        self.assertEqual(profile.display_name, "Sample Model")
        self.assertEqual(profile.aliases, ["Jane Doe", "J. Model", "SampleM"])
        self.assertEqual(profile.birthdate, "1998-02-14")
        self.assertEqual(profile.country, "Canada")
        # Affiliate /ofclick must be ignored
        self.assertFalse(any(e.provider == "onlyfans" for e in profile.external_ids))
        self.assertIn("https://instagram.com/samplemodel", profile.source_urls)
        self.assertIn("https://x.com/samplemodel_x", profile.source_urls)

    def test_parse_search_grid_and_exact_match_redirect(self) -> None:
        cards = parse_search_html(SAMPLE_SEARCH_HTML, limit=10)
        self.assertEqual([c.external_id for c in cards], ["Autumn_Falls", "Sofia_Gomez"])
        self.assertEqual(
            cards[0].thumbnail_url,
            "https://www.babepedia.com/pics/Autumn%20Falls_thumb3.jpg",
        )
        # Ensure sidebar and #morelikethumbs are excluded
        self.assertNotIn("Alexandra_Daddario", [c.external_id for c in cards])
        self.assertNotIn("Should_Be_Ignored", [c.external_id for c in cards])

        # Exact-match redirect returns the profile as a single search card
        exact_cards = parse_search_html(
            SAMPLE_AKA_PROFILE_HTML,
            final_url="https://www.babepedia.com/babe/Sample_Model",
            limit=10,
        )
        self.assertEqual(len(exact_cards), 1)
        self.assertEqual(exact_cards[0].external_id, "Sample_Model")
        self.assertEqual(exact_cards[0].aliases, ["Jane Doe", "J. Model", "SampleM"])

    def test_disk_cache_and_polite_rate_limiting(self) -> None:
        calls: list[tuple[str, dict | None]] = []
        sleeps: list[float] = []
        clock = {"now": 100.0}

        async def fake_request(url: str, headers: dict | None, params: dict | None) -> tuple[str, str]:
            calls.append((url, params))
            if "search" in url:
                return SAMPLE_SEARCH_HTML, url
            return SAMPLE_AKA_PROFILE_HTML, url

        async def fake_sleep(delay: float) -> None:
            sleeps.append(round(delay, 3))
            clock["now"] += delay

        provider = BabepediaProvider(
            self.cfg_store,
            cache_dir=self.storage.providers_cache_dir,
            request_fn=fake_request,
            monotonic_fn=lambda: clock["now"],
            sleep_fn=fake_sleep,
        )

        # 1st fetch: network call, no sleep needed, writes cache file into /config/cache/providers/babepedia/
        p1 = asyncio.run(provider.get_profile("Sample_Model"))
        self.assertIsNotNone(p1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(sleeps, [])
        cache_files = list(provider.cache_dir.glob("*.json"))
        self.assertEqual(len(cache_files), 1)

        # 2nd identical fetch: served purely from cache (no network, no sleep)
        p2 = asyncio.run(provider.get_profile("Sample_Model"))
        self.assertIsNotNone(p2)
        self.assertEqual(len(calls), 1)
        self.assertEqual(sleeps, [])

        # 3rd distinct fetch after 0.3s elapsed: polite rate limiter sleeps remaining 1.2s
        clock["now"] += 0.3
        search_res = asyncio.run(provider.search("Autumn"))
        self.assertEqual(len(search_res), 2)
        self.assertEqual(len(calls), 2)
        self.assertEqual(sleeps, [1.2])

        # Toggling Babepedia off in ProviderConfigStore disables live queries cleanly
        self.cfg_store.update({"babepedia": {"enabled": False}})
        self.assertFalse(provider.is_enabled())
        self.assertEqual(asyncio.run(provider.search("Autumn")), [])
        self.assertIsNone(asyncio.run(provider.get_profile("Sample_Model")))
        self.assertEqual(asyncio.run(provider.get_trending()), [])

    def test_registry_and_follow_workflow_with_babepedia(self) -> None:
        html = REAL_PROFILE_FIXTURE.read_text(encoding="utf-8", errors="replace")

        async def fake_request(url: str, headers: dict | None, params: dict | None) -> tuple[str, str]:
            return html, "https://www.babepedia.com/babe/Sofia_Gomez"

        async def fake_portrait(url: str) -> tuple[bytes, str]:
            return b"\xff\xd8\xff\xe0MOCK_JPEG_BYTES", "image/jpeg"

        db = Database(self.config_dir / "centerfold.db")
        db.run_migrations()
        people_repo = PeopleRepository(db)
        media_repo = MediaRepository(db)
        processor = MediaProcessor(self.storage)

        registry = ProviderRegistry()
        registry.register(
            BabepediaProvider(
                self.cfg_store,
                cache_dir=self.storage.providers_cache_dir,
                request_fn=fake_request,
            )
        )
        discovery = DiscoveryService(
            registry=registry,
            storage=self.storage,
            people_repo=people_repo,
            media_repo=media_repo,
            processor=processor,
            portrait_fetcher=fake_portrait,
        )

        outcome = asyncio.run(
            discovery.follow_subject(
                provider="babepedia",
                external_id="Sofia_Gomez",
                queue_initial_downloads=False,
            )
        )
        self.assertTrue(outcome["created"])
        self.assertTrue(outcome["avatar_imported"])
        self.assertEqual(outcome["person"]["display_name"], "Sofia Gomez")
        self.assertEqual(outcome["person"]["birthdate"], "2002-06-30")
        self.assertEqual(outcome["person"]["country"], "United States")
        self.assertTrue((self.storage.people_dir / "Sofia Gomez").is_dir())

        saved_ext = {(e["provider"], e["external_id"]) for e in outcome["person"]["external_ids"]}
        self.assertIn(("babepedia_slug", "Sofia_Gomez"), saved_ext)
        self.assertIn(("instagram", "sofiiiiagomez"), saved_ext)
        self.assertIn(("imdb_id", "nm13941601"), saved_ext)


if __name__ == "__main__":
    unittest.main()
