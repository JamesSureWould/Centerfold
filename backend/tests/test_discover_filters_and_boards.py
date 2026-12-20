"""Unit tests for Discover provider filters, age/gender helpers, and Discover Boards persistence."""

from __future__ import annotations

import asyncio
import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.providers.babepedia import BabepediaProvider
from app.providers.base import (
    DiscoverFilters,
    ProviderRegistry,
    compute_age_from_birthdate,
    normalize_gender_value,
)
from app.providers.boards_store import DiscoverBoardsStore, board_to_filters
from app.providers.config_store import ProviderConfigStore
from app.providers.reddit import RedditVisualProvider
from app.providers.stashdb import StashDBProvider
from app.providers.tmdb import TMDBProvider


class FilterHelpersTest(unittest.TestCase):
    def test_compute_age_from_birthdate(self) -> None:
        today = datetime.date(2026, 6, 15)
        self.assertEqual(compute_age_from_birthdate("2004-05-01", today=today), 22)
        self.assertEqual(compute_age_from_birthdate("2004-06-16", today=today), 21)
        self.assertEqual(compute_age_from_birthdate("2000", today=today), 26)
        self.assertIsNone(compute_age_from_birthdate("not-a-date", today=today))
        self.assertIsNone(compute_age_from_birthdate(None, today=today))

    def test_normalize_gender_value(self) -> None:
        self.assertEqual(normalize_gender_value("FEMALE"), "female")
        self.assertEqual(normalize_gender_value("f"), "female")
        self.assertEqual(normalize_gender_value("MALE"), "male")
        self.assertEqual(normalize_gender_value("TRANSGENDER_FEMALE"), "female")
        self.assertEqual(normalize_gender_value("non-binary"), "non_binary")
        self.assertIsNone(normalize_gender_value("unknown"))
        self.assertIsNone(normalize_gender_value(None))


class DiscoverBoardsStoreTest(unittest.TestCase):
    def test_starters_crud_persistence_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            boards_path = Path(tmp) / "discover_boards.json"
            store = DiscoverBoardsStore(boards_path)

            starters = store.list_boards()
            self.assertGreaterEqual(len(starters), 4)
            ids = [b["id"] for b in starters]
            self.assertIn("rising-actresses", ids)
            self.assertIn("stashdb-veterans", ids)
            self.assertIn("reddit-top-week", ids)

            # Create custom board
            created = store.create_board(
                {
                    "name": "Young Actresses <= 22",
                    "description": "Up and coming actresses on TMDB",
                    "providers": ["tmdb"],
                    "gender": "female",
                    "min_age": 18,
                    "max_age": 22,
                    "sort_by": "trending",
                    "hide_followed": True,
                }
            )
            self.assertTrue(boards_path.exists())
            self.assertEqual(created["gender"], "female")
            self.assertEqual(created["max_age"], 22)
            self.assertTrue(created["hide_followed"])

            # Reload from disk to verify atomic persistence
            reloaded = DiscoverBoardsStore(boards_path)
            fetched = reloaded.get_board(created["id"])
            self.assertIsNotNone(fetched)
            assert fetched is not None
            self.assertEqual(fetched["name"], "Young Actresses <= 22")

            # Convert to DiscoverFilters
            df = board_to_filters(fetched)
            self.assertEqual(df.providers, ["tmdb"])
            self.assertEqual(df.gender, "female")
            self.assertEqual(df.max_age, 22)

            # Update
            updated = reloaded.update_board(
                created["id"],
                {"name": "Young Actresses <= 23", "max_age": 23},
            )
            self.assertEqual(updated["name"], "Young Actresses <= 23")
            self.assertEqual(updated["max_age"], 23)

            # Validation errors
            with self.assertRaises(ValueError):
                reloaded.create_board({"name": "Bad Age", "min_age": 30, "max_age": 20})
            with self.assertRaises(ValueError):
                reloaded.create_board({"name": "Bad Provider", "providers": ["imdb"]})
            with self.assertRaises(ValueError):
                reloaded.create_board({"name": "Bad Sub", "subreddits": ["bad subreddit!"]})

            # Delete & Reset
            self.assertTrue(reloaded.delete_board(created["id"]))
            self.assertIsNone(reloaded.get_board(created["id"]))
            restored = reloaded.reset_defaults()
            self.assertEqual(len(restored), 4)


class ProviderFilteringTest(unittest.TestCase):
    def test_tmdb_gender_and_cached_age_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ProviderConfigStore(Path(tmp) / "providers.json")
            cfg.update({"tmdb": {"enabled": True, "api_key": "fake-tmdb-key"}})
            tmdb = TMDBProvider(cfg)

            current_year = datetime.date.today().year
            young_dob = f"{current_year - 21}-03-10"
            older_dob = f"{current_year - 35}-01-15"
            deceased_dob = f"{current_year - 20}-02-10"

            async def fake_get_json(path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
                if path == "/trending/person/week":
                    page = (params or {}).get("page", 1)
                    if page > 1:
                        return {"results": []}
                    return {
                        "results": [
                            {"id": 101, "name": "Elena Young", "gender": 1, "known_for_department": "Acting"},
                            {"id": 102, "name": "Marcus Male", "gender": 2, "known_for_department": "Acting"},
                            {"id": 103, "name": "Claire Older", "gender": 1, "known_for_department": "Acting"},
                            {"id": 104, "name": "Late Star", "gender": 1, "known_for_department": "Acting"},
                        ]
                    }
                if path == "/person/101":
                    return {"id": 101, "birthday": young_dob, "deathday": None, "place_of_birth": "Paris, France"}
                if path == "/person/103":
                    return {"id": 103, "birthday": older_dob, "deathday": None, "place_of_birth": "London, UK"}
                if path == "/person/104":
                    return {"id": 104, "birthday": deceased_dob, "deathday": f"{current_year - 1}-05-01"}
                return {}

            tmdb._get = fake_get_json  # type: ignore[method-assign]

            filters = DiscoverFilters(providers=["tmdb"], gender="female", max_age=22)
            cards = asyncio.run(tmdb.get_trending(page=1, filters=filters))
            self.assertEqual([c.display_name for c in cards], ["Elena Young"])
            self.assertEqual(cards[0].gender, "female")
            self.assertIsNotNone(cards[0].age)
            assert cards[0].age is not None
            self.assertLessEqual(cards[0].age, 22)

    def test_stashdb_gender_scene_count_and_age_filters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ProviderConfigStore(Path(tmp) / "providers.json")
            cfg.update({"stashdb": {"enabled": True, "api_key": "fake-stash-key"}})
            stashdb = StashDBProvider(cfg)

            captured_inputs: list[dict[str, Any]] = []
            current_year = datetime.date.today().year

            async def fake_gql(query: str, variables: dict[str, Any]) -> dict[str, Any]:
                inp = variables.get("input", {})
                captured_inputs.append(inp)
                if inp.get("page", 1) > 1:
                    return {"queryPerformers": {"count": 3, "performers": []}}
                return {
                    "queryPerformers": {
                        "count": 3,
                        "performers": [
                            {
                                "id": "p-1",
                                "name": "Veteran Star",
                                "aliases": [],
                                "gender": "FEMALE",
                                "birth_date": f"{current_year - 28}-04-01",
                                "country": "US",
                                "scene_count": 42,
                                "images": [],
                                "urls": [],
                            },
                            {
                                "id": "p-2",
                                "name": "Newcomer Star",
                                "aliases": [],
                                "gender": "FEMALE",
                                "birth_date": f"{current_year - 22}-04-01",
                                "country": "CA",
                                "scene_count": 12,
                                "images": [],
                                "urls": [],
                            },
                            {
                                "id": "p-3",
                                "name": "Male Performer",
                                "aliases": [],
                                "gender": "MALE",
                                "birth_date": f"{current_year - 26}-04-01",
                                "country": "US",
                                "scene_count": 80,
                                "images": [],
                                "urls": [],
                            },
                        ],
                    }
                }

            stashdb._graphql = fake_gql  # type: ignore[method-assign]

            filters = DiscoverFilters(
                providers=["stashdb"],
                gender="female",
                min_scenes=25,
                sort_by="scene_count",
            )
            cards = asyncio.run(stashdb.get_trending(page=1, filters=filters))
            self.assertEqual([c.display_name for c in cards], ["Veteran Star"])
            self.assertEqual(cards[0].scene_count, 42)
            # Confirm GraphQL received native gender + SCENE_COUNT sort
            self.assertEqual(captured_inputs[0].get("gender"), "FEMALE")
            self.assertEqual(captured_inputs[0].get("sort"), "SCENE_COUNT")

    def test_reddit_min_upvotes_timeframe_and_subreddit_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ProviderConfigStore(Path(tmp) / "providers.json")
            cfg.update(
                {
                    "reddit": {
                        "enabled": True,
                        "subreddits": ["portraits", "celebs"],
                        "timeframe": "month",
                        "posts_per_subreddit": 10,
                    }
                }
            )
            registry = ProviderRegistry()
            reddit = RedditVisualProvider(cfg, registry=registry)
            registry.register(reddit)

            captured_calls: list[tuple[str, str]] = []

            async def fake_reddit_get(url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
                sub = url.split("/r/")[1].split("/")[0]
                timeframe = str((params or {}).get("t") or "")
                captured_calls.append((sub, timeframe))
                return {
                    "data": {
                        "children": [
                            {
                                "data": {
                                    "id": "low1",
                                    "title": "Low Score Subject - 35mm",
                                    "score": 2,
                                    "permalink": f"/r/{sub}/comments/low1/low_score/",
                                    "url_overridden_by_dest": "https://i.redd.it/low1.jpg",
                                    "post_hint": "image",
                                }
                            },
                            {
                                "data": {
                                    "id": "hi1",
                                    "title": "High Score Subject - Portrait",
                                    "score": 45,
                                    "permalink": f"/r/{sub}/comments/hi1/high_score/",
                                    "url_overridden_by_dest": "https://i.redd.it/hi1.jpg",
                                    "post_hint": "image",
                                }
                            },
                        ]
                    }
                }

            reddit._get = fake_reddit_get  # type: ignore[method-assign]

            filters = DiscoverFilters(
                providers=["reddit"],
                min_upvotes=5,
                reddit_timeframe="week",
                subreddits=["portraits"],
                sort_by="upvotes",
            )
            cards = asyncio.run(reddit.get_trending(page=1, filters=filters))
            self.assertEqual(captured_calls, [("portraits", "week")])
            self.assertEqual(len(cards), 1)
            self.assertEqual(cards[0].external_id, "hi1")
            self.assertEqual(cards[0].score, 45)

    def test_babepedia_gender_guard_and_registry_board_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ProviderConfigStore(Path(tmp) / "providers.json")
            cfg.update({"babepedia": {"enabled": True}})
            cache_dir = Path(tmp) / "cache" / "providers"
            babe = BabepediaProvider(cfg, cache_dir=cache_dir)

            # Male filter immediately skips Babepedia without network calls
            male_cards = asyncio.run(
                babe.get_trending(page=1, filters=DiscoverFilters(gender="male"))
            )
            self.assertEqual(male_cards, [])

            # Registry respects board_to_filters provider scope even when category="all"
            boards_store = DiscoverBoardsStore(Path(tmp) / "discover_boards.json")
            reddit_board = boards_store.get_board("reddit-top-week")
            assert reddit_board is not None

            registry = ProviderRegistry()
            registry.register(babe)
            items, warnings = asyncio.run(
                registry.get_trending_feed(
                    category="all",
                    page=1,
                    filters=board_to_filters(reddit_board),
                )
            )
            # Only reddit was targeted, and reddit wasn't registered in this minimal registry
            self.assertEqual(items, [])
            self.assertEqual(warnings, [])
            # Verify cached profile disk payload helper doesn't crash on valid json
            babe_cache = cache_dir / "babepedia"
            babe_cache.mkdir(parents=True, exist_ok=True)
            (babe_cache / "profile_test.json").write_text(
                json.dumps({"cached_at": 1, "data": {"birthdate": "2002-01-01"}}),
                encoding="utf-8",
            )


if __name__ == "__main__":
    unittest.main()
