"""Unit tests for ExternalIntegration hooks (Stash GraphQL & Whisparr v3 REST)."""

from __future__ import annotations

import asyncio
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.db.database import Database
from app.db.repositories import PeopleRepository
from app.integrations.base import IntegrationRegistry, validate_integration_url
from app.integrations.config_store import IntegrationsConfigStore
from app.integrations.stash import StashIntegration
from app.integrations.whisparr import WhisparrIntegration


class TestIntegrationsConfigAndUrlValidation(unittest.TestCase):
    def test_url_validation_allows_lan_and_docker_hosts(self) -> None:
        self.assertEqual(
            validate_integration_url("http://stash:9999/", service_name="Stash"),
            "http://stash:9999",
        )
        self.assertEqual(
            validate_integration_url("https://whisparr.lan:6969", service_name="Whisparr"),
            "https://whisparr.lan:6969",
        )
        self.assertEqual(
            validate_integration_url("http://192.168.1.50:9999", service_name="Stash"),
            "http://192.168.1.50:9999",
        )
        self.assertEqual(validate_integration_url("", service_name="Stash"), "")

    def test_url_validation_blocks_unsafe_schemes_creds_and_metadata_hosts(self) -> None:
        bad_urls = [
            "ftp://stash:9999",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "http://user:pass@stash:9999",
            "http://169.254.169.254/latest/meta-data",
            "http://169.254.170.2/v2/credentials",
            "http://metadata.google.internal/computeMetadata/v1",
            "http://stash:9999\r\nX-Injected: 1",
        ]
        for bad in bad_urls:
            with self.subTest(url=bad):
                with self.assertRaises(ValueError):
                    validate_integration_url(bad, service_name="Stash")

    def test_config_store_atomic_0600_and_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "integrations.json"
            store = IntegrationsConfigStore(cfg_path)

            public = store.update(
                {
                    "stash": {
                        "enabled": True,
                        "url": "http://stash:9999/",
                        "api_key": "stash-secret-token-9876",
                    },
                    "whisparr": {
                        "enabled": True,
                        "url": "http://whisparr:6969/",
                        "api_key": "whisparr-secret-key-4321",
                        "root_folder_path": "/data/scenes",
                        "quality_profile_id": 4,
                    },
                }
            )

            self.assertTrue(cfg_path.is_file())
            mode = stat.S_IMODE(os.stat(cfg_path).st_mode)
            self.assertEqual(mode, 0o600)

            # Public config must redact raw API keys
            self.assertTrue(public["stash"]["has_api_key"])
            self.assertEqual(public["stash"]["api_key_hint"], "••••9876")
            self.assertNotIn("api_key", public["stash"])
            self.assertEqual(public["stash"]["url"], "http://stash:9999")

            self.assertTrue(public["whisparr"]["has_api_key"])
            self.assertEqual(public["whisparr"]["api_key_hint"], "••••4321")
            self.assertNotIn("api_key", public["whisparr"])
            self.assertEqual(public["whisparr"]["root_folder_path"], "/data/scenes")
            self.assertEqual(public["whisparr"]["quality_profile_id"], 4)

            # Clear API key works without dropping URL
            cleared = store.update({"stash": {"clear_api_key": True}})
            self.assertFalse(cleared["stash"]["has_api_key"])
            self.assertIsNone(cleared["stash"]["api_key_hint"])
            self.assertEqual(cleared["stash"]["url"], "http://stash:9999")


class TestStashIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.db = Database(root / "centerfold.db")
        self.db.run_migrations()
        self.people_repo = PeopleRepository(self.db)
        self.config_store = IntegrationsConfigStore(root / "integrations.json")
        self.config_store.update(
            {
                "stash": {
                    "enabled": True,
                    "url": "http://stash.local:9999",
                    "api_key": "test-stash-key",
                }
            }
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_connection_and_registry(self) -> None:
        calls: list[dict[str, Any]] = []

        async def fake_request(method: str, url: str, headers: dict, params: Any, body: Any) -> dict[str, Any]:
            calls.append({"method": method, "url": url, "headers": headers, "body": body})
            return {
                "data": {
                    "version": {"version": "v0.27.2", "build_time": "2026-01-01", "hash": "abc123"},
                    "stats": {"scene_count": 412, "performer_count": 88, "studio_count": 19},
                }
            }

        stash = StashIntegration(self.config_store, request_fn=fake_request)
        reg = IntegrationRegistry()
        reg.register(stash)
        self.assertIs(reg.get("stash"), stash)

        res = asyncio.run(stash.test_connection())
        self.assertTrue(res.ok)
        self.assertEqual(res.version, "v0.27.2")
        self.assertEqual(res.details["scene_count"], 412)
        self.assertEqual(calls[0]["url"], "http://stash.local:9999/graphql")
        self.assertEqual(calls[0]["headers"]["ApiKey"], "test-stash-key")

    def test_match_by_stashdb_id_caches_stash_id_and_lists_scenes(self) -> None:
        person = self.people_repo.create_person(display_name="Riley Reid")
        self.people_repo.add_external_id(
            person["id"],
            provider="stashdb_id",
            external_id="11111111-2222-3333-4444-555555555555",
        )
        person = self.people_repo.get_person(person["id"])
        assert person is not None

        async def fake_request(method: str, url: str, headers: dict, params: Any, body: Any) -> dict[str, Any]:
            query = body.get("query", "")
            if "FindPerformersByStashDB" in query:
                return {
                    "data": {
                        "findPerformers": {
                            "performers": [
                                {
                                    "id": "42",
                                    "name": "Riley Reid",
                                    "alias_list": ["Paige Riley"],
                                    "scene_count": 2,
                                    "stash_ids": [
                                        {
                                            "endpoint": "https://stashdb.org/graphql",
                                            "stash_id": "11111111-2222-3333-4444-555555555555",
                                        }
                                    ],
                                }
                            ]
                        }
                    }
                }
            if "FindPerformerScenes" in query:
                return {
                    "data": {
                        "findScenes": {
                            "count": 1,
                            "scenes": [
                                {
                                    "id": "9001",
                                    "title": "Sunset Studio Session",
                                    "date": "2024-06-15",
                                    "rating100": 90,
                                    "organized": True,
                                    "studio": {"id": "7", "name": "Vixen"},
                                    "files": [
                                        {
                                            "path": "/scenes/sunset.mp4",
                                            "duration": 1845.5,
                                            "width": 3840,
                                            "height": 2160,
                                            "video_codec": "h264",
                                            "size": 123456789,
                                        }
                                    ],
                                    "paths": {
                                        "screenshot": "http://stash.local:9999/scene/9001/screenshot",
                                        "preview": "http://stash.local:9999/scene/9001/preview",
                                        "stream": "http://stash.local:9999/scene/9001/stream",
                                    },
                                    "tags": [{"id": "1", "name": "4K"}, {"id": "2", "name": "Glamour"}],
                                },
                                {
                                    "id": "9002",
                                    "title": "Behind The Scenes Clip",
                                    "date": "2024-06-18",
                                    "rating100": None,
                                    "organized": False,
                                    "studio": None,
                                    "files": [
                                        {
                                            "path": "/scenes/bts.mp4",
                                            "duration": 120.0,
                                            "width": 1920,
                                            "height": 1080,
                                            "video_codec": "h264",
                                            "size": 22334455,
                                        }
                                    ],
                                    "paths": {
                                        "screenshot": "http://stash.local:9999/scene/9002/screenshot",
                                        "preview": None,
                                        "stream": "http://stash.local:9999/scene/9002/stream",
                                    },
                                    "tags": [],
                                },
                            ],
                        }
                    }
                }
            raise AssertionError(f"Unexpected GraphQL query: {query}")

        stash = StashIntegration(self.config_store, request_fn=fake_request)
        payload = asyncio.run(stash.get_person_scenes(person, self.people_repo))

        self.assertTrue(payload["matched"])
        self.assertEqual(payload["match_method"], "stashdb_id")
        self.assertTrue(payload["stash_id_cached"])
        self.assertEqual(payload["stash_performer_id"], "42")
        self.assertEqual(payload["total"], 1)

        scene = payload["scenes"][0]
        self.assertEqual(scene["id"], "9001")
        self.assertEqual(scene["resolution"], "4K")
        self.assertEqual(scene["studio_name"], "Vixen")
        self.assertEqual(scene["source_name"], "Vixen")
        self.assertEqual(scene["screenshot_url"], "/api/v1/integrations/stash/media/9001/screenshot")
        self.assertEqual(scene["stream_url"], "/api/v1/integrations/stash/media/9001/stream")
        self.assertEqual(scene["stash_url"], "http://stash.local:9999/scenes/9001")

        # Scenes without a Stash studio default to Gallery instead of "Stash"
        scene2 = payload["scenes"][1]
        self.assertIsNone(scene2["studio_name"])
        self.assertEqual(scene2["source_name"], "Gallery")

        # Verify stash_id was persisted in SQLite person_external_ids
        reloaded = self.people_repo.get_person(person["id"])
        assert reloaded is not None
        ext_map = {e["provider"]: e["external_id"] for e in reloaded["external_ids"]}
        self.assertEqual(ext_map.get("stash_id"), "42")

    def test_alias_fallback_and_strict_media_proxy_target(self) -> None:
        person = self.people_repo.create_person(display_name="Autumn Falls")
        self.people_repo.add_alias(person["id"], "Autumn F")
        person = self.people_repo.get_person(person["id"])
        assert person is not None

        async def fake_request(method: str, url: str, headers: dict, params: Any, body: Any) -> dict[str, Any]:
            return {
                "data": {
                    "findPerformers": {
                        "performers": [
                            {
                                "id": "77",
                                "name": "Autumn Falls",
                                "alias_list": ["Autumn F"],
                                "scene_count": 5,
                                "stash_ids": [
                                    {
                                        "endpoint": "https://stashdb.org/graphql",
                                        "stash_id": "aaaa1111-bbbb-2222-cccc-333333333333",
                                    }
                                ],
                            }
                        ]
                    }
                }
            }

        stash = StashIntegration(self.config_store, request_fn=fake_request)
        perf, method, cached = asyncio.run(stash.match_performer(person, self.people_repo))
        self.assertIsNotNone(perf)
        self.assertEqual(method, "alias_fallback")
        self.assertTrue(cached)

        reloaded = self.people_repo.get_person(person["id"])
        assert reloaded is not None
        ext_map = {e["provider"]: e["external_id"] for e in reloaded["external_ids"]}
        self.assertEqual(ext_map.get("stash_id"), "77")
        self.assertEqual(ext_map.get("stashdb_id"), "aaaa1111-bbbb-2222-cccc-333333333333")

        # Proxy target validation
        upstream_url, upstream_headers = stash.build_upstream_media_target("9001", "stream")
        self.assertEqual(upstream_url, "http://stash.local:9999/scene/9001/stream")
        self.assertEqual(upstream_headers["ApiKey"], "test-stash-key")

        with self.assertRaises(ValueError):
            stash.build_upstream_media_target("../admin", "stream")
        with self.assertRaises(ValueError):
            stash.build_upstream_media_target("9001", "invalid_asset")  # type: ignore[arg-type]


class TestWhisparrIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.db = Database(root / "centerfold.db")
        self.db.run_migrations()
        self.people_repo = PeopleRepository(self.db)
        self.config_store = IntegrationsConfigStore(root / "integrations.json")
        self.config_store.update(
            {
                "whisparr": {
                    "enabled": True,
                    "url": "http://whisparr.local:6969",
                    "api_key": "test-whisparr-key",
                }
            }
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_connection_discovers_root_folders_and_profiles(self) -> None:
        async def fake_request(method: str, url: str, headers: dict, params: Any, body: Any) -> Any:
            self.assertEqual(headers["X-Api-Key"], "test-whisparr-key")
            if url.endswith("/api/v3/system/status"):
                return {"appName": "Whisparr", "version": "3.0.0.451"}
            if url.endswith("/api/v3/rootfolder"):
                return [{"id": 1, "path": "/media/scenes"}]
            if url.endswith("/api/v3/qualityprofile"):
                return [{"id": 2, "name": "HD-1080p"}]
            raise AssertionError(f"Unexpected URL: {url}")

        whisparr = WhisparrIntegration(self.config_store, request_fn=fake_request)
        res = asyncio.run(whisparr.test_connection())
        self.assertTrue(res.ok)
        self.assertEqual(res.version, "3.0.0.451")
        self.assertEqual(res.details["root_folders"], ["/media/scenes"])
        self.assertEqual(res.details["quality_profiles"], [{"id": 2, "name": "HD-1080p"}])

    def test_status_add_monitor_and_trigger_search(self) -> None:
        person = self.people_repo.create_person(display_name="Emily Willis")
        self.people_repo.add_external_id(
            person["id"],
            provider="stashdb_id",
            external_id="99999999-aaaa-bbbb-cccc-dddddddddddd",
        )
        person = self.people_repo.get_person(person["id"])
        assert person is not None

        library_performers: list[dict[str, Any]] = []
        commands_sent: list[dict[str, Any]] = []

        async def fake_request(method: str, url: str, headers: dict, params: Any, body: Any) -> Any:
            if method == "GET" and url.endswith("/api/v3/performer"):
                return list(library_performers)
            if method == "GET" and url.endswith("/api/v3/performer/501"):
                return library_performers[0]
            if method == "GET" and url.endswith("/api/v3/lookup/performer"):
                return [
                    {
                        "foreignId": "99999999-aaaa-bbbb-cccc-dddddddddddd",
                        "fullName": "Emily Willis",
                    }
                ]
            if method == "GET" and url.endswith("/api/v3/rootfolder"):
                return [{"id": 1, "path": "/data/scenes"}]
            if method == "GET" and url.endswith("/api/v3/qualityprofile"):
                return [{"id": 3, "name": "Any"}]
            if method == "POST" and url.endswith("/api/v3/performer"):
                created = {
                    "id": 501,
                    "foreignId": body["foreignId"],
                    "fullName": body["fullName"],
                    "monitored": body["monitored"],
                    "qualityProfileId": body["qualityProfileId"],
                    "rootFolderPath": body["rootFolderPath"],
                }
                library_performers.append(created)
                return created
            if method == "POST" and url.endswith("/api/v3/command"):
                commands_sent.append(body)
                return {"id": 88, "name": body["name"], "status": "queued"}
            raise AssertionError(f"Unexpected call: {method} {url}")

        whisparr = WhisparrIntegration(self.config_store, request_fn=fake_request)

        # 1. Initially not in Whisparr, but addable via lookup
        initial = asyncio.run(whisparr.get_performer_status(person, self.people_repo))
        self.assertEqual(initial["status"], "not_in_whisparr")
        self.assertTrue(initial["can_add"])

        # 2. Add & Monitor in Whisparr
        added = asyncio.run(whisparr.add_and_monitor_performer(person, self.people_repo))
        self.assertTrue(added["ok"])
        self.assertEqual(added["action"], "add_and_monitor")
        self.assertEqual(added["status"]["status"], "monitored")
        self.assertEqual(added["status"]["whisparr_id"], 501)

        # Verify whisparr_id cached in SQLite
        reloaded = self.people_repo.get_person(person["id"])
        assert reloaded is not None
        ext_map = {e["provider"]: e["external_id"] for e in reloaded["external_ids"]}
        self.assertEqual(ext_map.get("whisparr_id"), "501")

        # 3. Trigger Missing Scene Search
        searched = asyncio.run(whisparr.trigger_missing_search(reloaded, self.people_repo))
        self.assertTrue(searched["ok"])
        self.assertEqual(searched["action"], "missing_search")
        self.assertEqual(searched["command_id"], 88)
        self.assertEqual(commands_sent[0]["name"], "PerformerSearch")
        self.assertEqual(commands_sent[0]["performerId"], 501)

    def test_enable_monitoring_when_unmonitored(self) -> None:
        person = self.people_repo.create_person(display_name="Lana Rhoades")
        person = self.people_repo.get_person(person["id"])
        assert person is not None

        put_bodies: list[dict[str, Any]] = []

        async def fake_request(method: str, url: str, headers: dict, params: Any, body: Any) -> Any:
            if method == "GET" and url.endswith("/api/v3/performer"):
                return [
                    {
                        "id": 77,
                        "foreignId": "eeee1111-2222-3333-4444-555555555555",
                        "fullName": "Lana Rhoades",
                        "monitored": False,
                        "qualityProfileId": 1,
                        "rootFolderPath": "/data/scenes",
                    }
                ]
            if method == "PUT" and url.endswith("/api/v3/performer/77"):
                put_bodies.append(body)
                return body
            raise AssertionError(f"Unexpected call: {method} {url}")

        whisparr = WhisparrIntegration(self.config_store, request_fn=fake_request)
        status = asyncio.run(whisparr.get_performer_status(person, self.people_repo))
        self.assertEqual(status["status"], "unmonitored")
        self.assertFalse(status["monitored"])

        monitored = asyncio.run(whisparr.add_and_monitor_performer(person, self.people_repo))
        self.assertTrue(monitored["ok"])
        self.assertEqual(monitored["action"], "monitor")
        self.assertEqual(monitored["status"]["status"], "monitored")
        self.assertTrue(put_bodies[0]["monitored"])


if __name__ == "__main__":
    unittest.main()
