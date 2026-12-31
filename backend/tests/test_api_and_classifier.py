"""Optional FastAPI, Stage 1 YAML, Scan Trigger, Phase 2 Actions, Phase 3 Config/Downloads, and HTTP 206 Range tests."""

from __future__ import annotations

import asyncio
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

HAS_FASTAPI = importlib.util.find_spec("fastapi") is not None
HAS_YAML = importlib.util.find_spec("yaml") is not None


@unittest.skipUnless(HAS_YAML, "PyYAML is required for Stage 1 rules tests")
class Stage1ClassifierTest(unittest.TestCase):
    def test_stage1_matches_publications_social_reddit_and_validation(self) -> None:
        from app.classifier import ClassificationInput, ClassificationPipeline, Stage1RulesClassifier
        from app.storage import StorageManager

        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            storage = StorageManager(root / "config", root / "media")
            storage.bootstrap()
            stage1 = Stage1RulesClassifier(storage.sources_yaml_path)
            pipeline = ClassificationPipeline(stage1)

            res_playboy = asyncio.run(
                pipeline.classify(
                    ClassificationInput(
                        filename="Shoot_12-1999_001.jpg",
                        source_url="https://www.playboy.com/gallery/december-1999",
                        title="December 1999 Shoot",
                    )
                )
            )
            self.assertEqual(res_playboy.source_name, "Playboy")
            self.assertEqual(res_playboy.stage, "stage1_rules")
            self.assertGreaterEqual(res_playboy.confidence, 0.95)
            self.assertTrue(res_playboy.clean_filename and res_playboy.clean_filename.startswith("Playboy "))

            res_twitter = asyncio.run(
                pipeline.classify(
                    ClassificationInput(
                        filename="post_img.jpg",
                        source_url="https://x.com/handle/status/1234567890",
                    )
                )
            )
            self.assertEqual(res_twitter.source_name, "Twitter X")

            res_tiktok = asyncio.run(
                pipeline.classify(
                    ClassificationInput(
                        filename="clip.mp4",
                        source_url="https://www.tiktok.com/@creator/video/71234567890",
                    )
                )
            )
            self.assertEqual(res_tiktok.source_name, "TikTok")

            # Generic Reddit re-host leaves source blank -> Gallery (not "Reddit")
            res_reddit_generic = asyncio.run(
                pipeline.classify(
                    ClassificationInput(
                        filename="editorial_shot.jpg",
                        source_url="https://www.reddit.com/r/OldSchoolCool/comments/abc123/classic_shot/",
                        title="Classic cover shoot",
                        extra_metadata={"subreddit": "OldSchoolCool"},
                    )
                )
            )
            self.assertIsNone(res_reddit_generic.source_name)
            self.assertEqual(res_reddit_generic.stage, "unclassified")

            # Reddit post naming the original publication resolves to that publication
            res_reddit_playboy = asyncio.run(
                pipeline.classify(
                    ClassificationInput(
                        filename="editorial_shot.jpg",
                        source_url="https://www.reddit.com/r/OldSchoolCool/comments/def456/playboy/",
                        title="Playboy centerfold 1994",
                        extra_metadata={"subreddit": "OldSchoolCool"},
                    )
                )
            )
            self.assertEqual(res_reddit_playboy.source_name, "Playboy")

            # Explicit Stash studio metadata resolves directly to the studio name
            res_studio = asyncio.run(
                pipeline.classify(
                    ClassificationInput(
                        filename="scene_01.mp4",
                        extra_metadata={"studio": "Vixen"},
                    )
                )
            )
            self.assertEqual(res_studio.source_name, "Vixen")

            res_unknown = asyncio.run(
                pipeline.classify(
                    ClassificationInput(
                        filename="raw_camera_roll_0042.mp4",
                        title="Backstage clip",
                    )
                )
            )
            self.assertIsNone(res_unknown.source_name)
            self.assertEqual(res_unknown.stage, "unclassified")

            # YAML validator catches bad regex patterns cleanly
            bad_validation = stage1.validate_yaml(
                "version: 1\nrules:\n  - slug: broken\n    name: Broken\n    patterns:\n      - '[unclosed('\n"
            )
            self.assertFalse(bad_validation["valid"])
            self.assertTrue(any("invalid regex" in err for err in bad_validation["errors"]))


@unittest.skipUnless(HAS_FASTAPI and HAS_YAML, "FastAPI and PyYAML are required for HTTP API tests")
class FastAPIPhase3IntegrationTest(unittest.TestCase):
    def test_scan_people_profile_media_actions_config_and_download_queue(self) -> None:
        from fastapi.testclient import TestClient
        from app.config import Settings
        from app.main import create_app

        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            media_dir = root / "media"
            sample_dir = media_dir / "People" / "Pamela Anderson" / "Playboy"
            unsorted_dir = media_dir / "_Unsorted"
            sample_dir.mkdir(parents=True, exist_ok=True)
            unsorted_dir.mkdir(parents=True, exist_ok=True)
            sample_img = sample_dir / "Playboy Shoot 12-1999 001.jpg"
            unsorted_img = unsorted_dir / "triage_001.jpg"

            ffmpeg_bin = shutil.which("ffmpeg")
            if ffmpeg_bin:
                subprocess.run(
                    [ffmpeg_bin, "-y", "-f", "lavfi", "-i", "color=c=crimson:s=320x240", "-frames:v", "1", str(sample_img)],
                    check=True, capture_output=True,
                )
                subprocess.run(
                    [ffmpeg_bin, "-y", "-f", "lavfi", "-i", "color=c=navy:s=240x320", "-frames:v", "1", str(unsorted_img)],
                    check=True, capture_output=True,
                )
            else:
                sample_img.write_bytes(b"0123456789abcdef" * 8)
                unsorted_img.write_bytes(b"fedcba9876543210" * 8)

            cfg = Settings(
                CONFIG_DIR=root / "config",
                MEDIA_DIR=media_dir,
                STATIC_DIR=root / "static",
            )
            app = create_app(cfg)
            with TestClient(app) as client:
                self.assertEqual(client.get("/api/v1/health").status_code, 200)

                # Trigger synchronous scan
                scan_res = client.post("/api/v1/scans", json={"sync": True, "prune_missing": True})
                self.assertEqual(scan_res.status_code, 202)
                self.assertEqual(scan_res.json()["result"]["inserted"], 2)

                # Paginated People directory & Profile
                people_res = client.get("/api/v1/people?sort_by=media_count&sort_dir=desc").json()
                self.assertEqual(people_res["total"], 1)
                person_id = people_res["items"][0]["id"]

                profile = client.get(f"/api/v1/people/{person_id}/profile").json()
                self.assertEqual(profile["sources"][0]["name"], "Playboy")
                self.assertEqual(profile["media"]["total"], 1)

                # Unsorted media -> favorite, tag, reassign physically, Range stream, delete
                unsorted_feed = client.get("/api/v1/media?library_section=unsorted").json()
                media_id = unsorted_feed["items"][0]["id"]
                self.assertEqual(client.post(f"/api/v1/media/{media_id}/favorite").json()["is_favorite"], True)
                self.assertEqual(
                    client.post(f"/api/v1/media/{media_id}/tags", json={"tag": "editorial"}).json()["tags"],
                    ["editorial"],
                )
                moved = client.post(
                    f"/api/v1/media/{media_id}/reassign",
                    json={"person_id": person_id, "source_name": "Vogue"},
                ).json()
                self.assertEqual(moved["relative_path"], "People/Pamela Anderson/Vogue/triage_001.jpg")

                ranged = client.get(f"/api/v1/media/{media_id}/stream", headers={"Range": "bytes=0-15"})
                self.assertEqual(ranged.status_code, 206)
                self.assertEqual(len(ranged.content), 16)
                self.assertTrue(client.delete(f"/api/v1/media/{media_id}").json()["file_deleted"])

                # Phase 3: sources.yaml raw read, validate, save
                raw_sources = client.get("/api/v1/config/sources/raw")
                self.assertEqual(raw_sources.status_code, 200)
                self.assertGreaterEqual(raw_sources.json()["rule_count"], 10)

                val_ok = client.post("/api/v1/config/sources/validate", json={"content": raw_sources.json()["content"]})
                self.assertTrue(val_ok.json()["valid"])

                val_bad = client.post("/api/v1/config/sources/validate", json={"content": "rules: not-a-list"})
                self.assertFalse(val_bad.json()["valid"])

                # Phase 3: cookies.txt upload, inspect, delete
                cookies_text = "# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t1893456000\tsid\tabc\n"
                put_cookies = client.put("/api/v1/config/cookies", json={"content": cookies_text})
                self.assertEqual(put_cookies.status_code, 200)
                self.assertTrue(put_cookies.json()["exists"])
                self.assertEqual(put_cookies.json()["cookie_count"], 1)
                self.assertFalse(client.delete("/api/v1/config/cookies").json()["exists"])

                # Phase 3: Download URL validation rejects bad schemes
                bad_dl = client.post("/api/v1/downloads", json={"urls": ["file:///etc/passwd"]})
                self.assertEqual(bad_dl.status_code, 400)

                # Phase 4: Provider config persistence + redaction + Discover endpoint
                put_prov = client.put(
                    "/api/v1/config/providers",
                    json={
                        "tmdb": {"enabled": True, "api_key": "tmdb_test_secret_7777"},
                        "reddit": {"enabled": True, "subreddits": ["r/OldSchoolCool", "portraits"]},
                    },
                )
                self.assertEqual(put_prov.status_code, 200)
                prov_body = put_prov.json()
                self.assertTrue(prov_body["tmdb"]["has_api_key"])
                self.assertEqual(prov_body["tmdb"]["api_key_hint"], "••••7777")
                self.assertNotIn("api_key", prov_body["tmdb"])
                self.assertEqual(prov_body["reddit"]["subreddits"], ["OldSchoolCool", "portraits"])

                get_prov = client.get("/api/v1/config/providers")
                self.assertEqual(get_prov.status_code, 200)
                self.assertEqual(get_prov.json()["tmdb"]["api_key_hint"], "••••7777")



if __name__ == "__main__":
    unittest.main()
