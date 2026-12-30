"""Phase 4 unit & integration tests: ProviderConfigStore, TMDBProvider, StashDBProvider, RedditVisualProvider, and DiscoveryService Follow workflow."""

from __future__ import annotations

import asyncio
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.database import Database
from app.db.repositories import JobRepository, MediaRepository, PeopleRepository
from app.providers.base import ProviderRegistry
from app.providers.config_store import ProviderConfigStore
from app.providers.reddit import RedditVisualProvider, extract_candidate_name
from app.providers.stashdb import StashDBProvider
from app.providers.tmdb import TMDBProvider
from app.services.discovery import DiscoveryService
from app.services.media_processor import MediaProcessor
from app.storage import StorageManager


def _make_sample_jpeg_bytes() -> bytes:
    """Create a tiny valid JPEG via ffmpeg if present, else a minimal JPEG header payload."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "portrait.jpg"
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=crimson:s=240x320",
                    "-frames:v",
                    "1",
                    str(out_path),
                ],
                check=True,
                capture_output=True,
            )
            return out_path.read_bytes()
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"


class _FakeWorker:
    """Captures enqueue_downloads calls during Follow tests without executing external binaries."""

    def __init__(self, job_repo: JobRepository) -> None:
        self.job_repo = job_repo
        self.calls: list[dict[str, Any]] = []

    async def enqueue_downloads(
        self,
        *,
        urls: list[str],
        person_id: int | None = None,
        person_name: str | None = None,
        source_override: str | None = None,
        tool: str = "auto",
        max_attempts: int = 3,
    ) -> list[dict[str, Any]]:
        self.calls.append(
            {
                "urls": list(urls),
                "person_id": person_id,
                "person_name": person_name,
                "tool": tool,
            }
        )
        jobs: list[dict[str, Any]] = []
        for u in urls:
            job = self.job_repo.create_job(
                "download",
                payload={
                    "url": u,
                    "requested_tool": tool,
                    "person_id": person_id,
                    "person_name": person_name,
                    "source_override": source_override,
                },
                max_attempts=max_attempts,
            )
            jobs.append(job)
        return jobs


class ProviderConfigStoreTest(unittest.TestCase):
    def test_atomic_save_0600_redaction_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            cfg_path = Path(tmp_dir) / "providers.json"
            store = ProviderConfigStore(cfg_path)

            updated = store.update(
                {
                    "tmdb": {"enabled": True, "api_key": "tmdb_secret_key_9876", "include_adult": False},
                    "stashdb": {
                        "enabled": True,
                        "api_key": "stash_secret_4321",
                        "endpoint": "https://stashdb.org/graphql",
                    },
                    "reddit": {
                        "enabled": True,
                        "subreddits": ["r/OldSchoolCool", "gentlemanboners", "OldSchoolCool"],
                        "timeframe": "week",
                        "posts_per_subreddit": 8,
                    },
                }
            )

            self.assertTrue(cfg_path.is_file())
            mode = stat.S_IMODE(os.stat(cfg_path).st_mode)
            self.assertEqual(mode, 0o600)

            # Public config MUST redact raw API keys
            self.assertTrue(updated["tmdb"]["has_api_key"])
            self.assertEqual(updated["tmdb"]["api_key_hint"], "••••9876")
            self.assertNotIn("api_key", updated["tmdb"])
            self.assertEqual(updated["stashdb"]["api_key_hint"], "••••4321")
            self.assertNotIn("api_key", updated["stashdb"])
            self.assertEqual(updated["reddit"]["subreddits"], ["OldSchoolCool", "gentlemanboners"])

            # Clear API key works cleanly
            cleared = store.update({"tmdb": {"clear_api_key": True}})
            self.assertFalse(cleared["tmdb"]["has_api_key"])
            self.assertIsNone(cleared["tmdb"]["api_key_hint"])

            # Reject invalid subreddit names and bad endpoint schemes
            with self.assertRaises(ValueError):
                store.update({"reddit": {"subreddits": ["../etc/passwd"]}})
            with self.assertRaises(ValueError):
                store.update({"stashdb": {"endpoint": "file:///etc/hosts"}})


class ProvidersAndDiscoveryTest(unittest.TestCase):
    def test_extract_candidate_name_heuristics(self) -> None:
        self.assertEqual(
            extract_candidate_name("Pamela Anderson in Playboy (December 1999)"),
            "Pamela Anderson",
        )
        self.assertEqual(
            extract_candidate_name("[1995] Monica Bellucci - Photoshoot by Fabrizio Ferri"),
            "Monica Bellucci",
        )
        self.assertEqual(
            extract_candidate_name("Ana de Armas at Cannes Film Festival"),
            "Ana de Armas",
        )
        self.assertIsNone(extract_candidate_name("   "))

    def test_tmdb_stashdb_reddit_and_follow_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            storage = StorageManager(root / "config", root / "media")
            storage.bootstrap()

            db = Database(storage.config_dir / "centerfold.db")
            db.run_migrations()
            people_repo = PeopleRepository(db)
            media_repo = MediaRepository(db)
            job_repo = JobRepository(db)
            processor = MediaProcessor(storage)
            fake_worker = _FakeWorker(job_repo)

            store = ProviderConfigStore(storage.config_dir / "providers.json")
            store.update(
                {
                    "tmdb": {"enabled": True, "api_key": "v3_demo_key_1234"},
                    "stashdb": {"enabled": True, "api_key": "stash_demo_key_5678"},
                    "reddit": {
                        "enabled": True,
                        "subreddits": ["OldSchoolCool"],
                        "timeframe": "week",
                        "posts_per_subreddit": 5,
                    },
                }
            )

            seen_tmdb_calls: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

            async def mock_tmdb_http(
                method: str,
                url: str,
                headers: dict[str, str] | None,
                params: dict[str, Any] | None,
                body: dict[str, Any] | None,
            ) -> dict[str, Any]:
                seen_tmdb_calls.append((url, dict(headers or {}), dict(params or {})))
                if url.endswith("/search/person"):
                    q = str((params or {}).get("query") or "").lower()
                    if "aria" in q:
                        return {
                            "results": [
                                {
                                    "id": 1002,
                                    "name": "Aria Vance",
                                    "known_for_department": "Acting",
                                    "profile_path": "/aria.jpg",
                                    "known_for": [{"title": "Editorial"}],
                                }
                            ]
                        }
                    return {
                        "results": [
                            {
                                "id": 1001,
                                "name": "Monica Bellucci",
                                "known_for_department": "Acting",
                                "profile_path": "/monica.jpg",
                                "known_for": [{"title": "Malena"}],
                            }
                        ]
                    }
                if url.endswith("/trending/person/week"):
                    return {
                        "results": [
                            {
                                "id": 1001,
                                "name": "Monica Bellucci",
                                "known_for_department": "Acting",
                                "profile_path": "/monica.jpg",
                                "known_for": [{"title": "Malena"}],
                            }
                        ]
                    }
                if url.endswith("/person/1001"):
                    return {
                        "id": 1001,
                        "name": "Monica Bellucci",
                        "biography": "Italian actress and fashion model.",
                        "birthday": "1964-09-30",
                        "place_of_birth": "Citta di Castello, Umbria, Italy",
                        "also_known_as": ["Monica Anna Maria Bellucci"],
                        "profile_path": "/monica.jpg",
                        "external_ids": {
                            "imdb_id": "nm0000899",
                            "instagram_id": "monicabellucciofficiel",
                            "twitter_id": "",
                        },
                    }
                return {}

            async def mock_stashdb_http(
                method: str,
                url: str,
                headers: dict[str, str] | None,
                params: dict[str, Any] | None,
                body: dict[str, Any] | None,
            ) -> dict[str, Any]:
                self.assertEqual((headers or {}).get("ApiKey"), "stash_demo_key_5678")
                query = (body or {}).get("query", "")
                performer = {
                    "id": "stash-uuid-42",
                    "name": "Aria Vance",
                    "disambiguation": "Editorial model",
                    "aliases": ["Aria V"],
                    "country": "US",
                    "birth_date": "1996-04-12",
                    "career_start_year": 2019,
                    "career_end_year": None,
                    "images": [
                        {"url": "https://cdn.example.com/wide.jpg", "width": 1600, "height": 900},
                        {"url": "https://cdn.example.com/portrait.jpg", "width": 800, "height": 1200},
                    ],
                    "urls": [
                        {"url": "https://www.instagram.com/ariavance/", "site": {"name": "Instagram"}},
                        {"url": "https://www.babepedia.com/babe/Aria_Vance", "site": {"name": "Babepedia"}},
                    ],
                }
                if "searchPerformer" in query:
                    return {"data": {"searchPerformer": [performer]}}
                if "queryPerformers" in query:
                    return {"data": {"queryPerformers": {"count": 1, "performers": [performer]}}}
                if "findPerformer" in query:
                    return {"data": {"findPerformer": performer}}
                return {"data": {}}

            async def mock_reddit_http(
                method: str,
                url: str,
                headers: dict[str, str] | None,
                params: dict[str, Any] | None,
                body: dict[str, Any] | None,
            ) -> dict[str, Any]:
                return {
                    "data": {
                        "children": [
                            {
                                "data": {
                                    "id": "rdpost99",
                                    "title": "[1995] Monica Bellucci - Editorial Portrait by Fabrizio Ferri",
                                    "permalink": "/r/OldSchoolCool/comments/rdpost99/monica_bellucci/",
                                    "url_overridden_by_dest": "https://i.redd.it/monica99.jpg",
                                    "score": 4820,
                                    "stickied": False,
                                }
                            }
                        ]
                    }
                }

            jpeg_bytes = _make_sample_jpeg_bytes()

            async def mock_portrait_fetcher(url: str) -> tuple[bytes, str]:
                return jpeg_bytes, "image/jpeg"

            registry = ProviderRegistry()
            tmdb = TMDBProvider(store, http_request=mock_tmdb_http)
            stashdb = StashDBProvider(store, http_request=mock_stashdb_http)
            reddit = RedditVisualProvider(store, registry=registry, http_request=mock_reddit_http)
            registry.register(tmdb)
            registry.register(stashdb)
            registry.register(reddit)

            discovery = DiscoveryService(
                registry=registry,
                storage=storage,
                people_repo=people_repo,
                media_repo=media_repo,
                processor=processor,
                worker=fake_worker,  # type: ignore[arg-type]
                portrait_fetcher=mock_portrait_fetcher,
            )

            async def run_scenario() -> None:
                # 1. Discover Feed (All) interleaves TMDB, StashDB, and Reddit
                feed = await discovery.get_feed(category="all", page=1, hide_followed=False)
                self.assertEqual(feed["total"], 3)
                providers_seen = {item["provider"] for item in feed["items"]}
                self.assertEqual(providers_seen, {"tmdb", "stashdb", "reddit"})

                # Reddit post resolved Monica Bellucci against TMDB
                reddit_card = next(i for i in feed["items"] if i["provider"] == "reddit")
                self.assertEqual(reddit_card["display_name"], "Monica Bellucci")
                self.assertEqual(reddit_card["resolved_provider"], "tmdb")
                self.assertEqual(reddit_card["resolved_external_id"], "1001")

                # StashDB picked portrait aspect image over landscape wide image
                stash_card = next(i for i in feed["items"] if i["provider"] == "stashdb")
                self.assertEqual(stash_card["thumbnail_url"], "https://cdn.example.com/portrait.jpg")

                # 2. Follow Monica Bellucci from Reddit card -> fetches TMDB profile, creates folder, imports portrait, queues downloads
                follow_res = await discovery.follow_subject(
                    provider="reddit",
                    external_id="rdpost99",
                    resolved_provider="tmdb",
                    resolved_external_id="1001",
                    source_urls=[reddit_card["url"]],
                    queue_initial_downloads=True,
                )
                self.assertTrue(follow_res["created"])
                self.assertFalse(follow_res["merged"])
                self.assertTrue(follow_res["avatar_imported"])
                self.assertEqual(follow_res["folder_path"], "/data/People/Monica Bellucci")
                self.assertTrue((storage.people_dir / "Monica Bellucci").is_dir())

                person = follow_res["person"]
                self.assertTrue(person["is_followed"])
                self.assertEqual(person["country"], "Italy")
                self.assertIsNotNone(person["avatar_media_id"])
                self.assertIn("Monica Anna Maria Bellucci", [a["alias"] for a in person["aliases"]])
                ext_providers = {e["provider"] for e in person["external_ids"]}
                self.assertTrue({"tmdb_id", "imdb_id", "instagram"}.issubset(ext_providers))

                # Queued initial downloads included both Instagram URL and Reddit post URL
                self.assertEqual(len(follow_res["queued_jobs"]), 2)
                queued_urls = {j["payload"]["url"] for j in follow_res["queued_jobs"]}
                self.assertIn("https://www.instagram.com/monicabellucciofficiel/", queued_urls)
                self.assertIn(reddit_card["url"], queued_urls)

                # 3. Following Monica again merges cleanly without duplicate person creation
                merge_res = await discovery.follow_subject(
                    provider="tmdb",
                    external_id="1001",
                    queue_initial_downloads=False,
                )
                self.assertFalse(merge_res["created"])
                self.assertTrue(merge_res["merged"])
                self.assertEqual(merge_res["person"]["id"], person["id"])

                # 4. hide_followed=True hides both TMDB & Reddit cards for Monica, leaving only Aria Vance (StashDB)
                filtered_feed = await discovery.get_feed(category="all", page=1, hide_followed=True)
                self.assertEqual(filtered_feed["total"], 1)
                self.assertEqual(filtered_feed["items"][0]["display_name"], "Aria Vance")

                # 5. Multi-provider manual search ("Add Person") returns matches across enabled providers
                search_res = await discovery.search_providers(query="Aria", hide_followed=False)
                self.assertGreaterEqual(search_res["total"], 2)

                # Verify TMDB v3 query param auth was used for short key
                self.assertTrue(any("api_key" in params for _, _, params in seen_tmdb_calls))

            asyncio.run(run_scenario())


if __name__ == "__main__":
    unittest.main()
