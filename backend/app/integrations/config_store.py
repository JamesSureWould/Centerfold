"""Persistent /config/integrations.json store for Stash and Whisparr credentials with 0600 permissions."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from app.integrations.base import validate_integration_url


def _mask_secret(secret: str | None) -> str | None:
    if not secret or not secret.strip():
        return None
    cleaned = secret.strip()
    if len(cleaned) <= 4:
        return "••••"
    return f"••••{cleaned[-4:]}"


class IntegrationsConfigStore:
    """Manages /config/integrations.json without ever exposing raw API keys over GET."""

    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path.resolve()
        self._data: dict[str, Any] = self._default_config()
        self.load()

    @staticmethod
    def _default_config() -> dict[str, Any]:
        env_stash_url = os.environ.get("STASH_URL", "").strip().rstrip("/")
        env_stash_key = os.environ.get("STASH_API_KEY", "").strip()
        env_whisparr_url = os.environ.get("WHISPARR_URL", "").strip().rstrip("/")
        env_whisparr_key = os.environ.get("WHISPARR_API_KEY", "").strip()

        return {
            "stash": {
                "enabled": bool(env_stash_url),
                "url": env_stash_url,
                "api_key": env_stash_key,
            },
            "whisparr": {
                "enabled": bool(env_whisparr_url),
                "url": env_whisparr_url,
                "api_key": env_whisparr_key,
                "root_folder_path": "",
                "quality_profile_id": None,
            },
        }

    def load(self) -> dict[str, Any]:
        base = self._default_config()
        if self.config_path.is_file():
            try:
                loaded = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    for key in ("stash", "whisparr"):
                        if isinstance(loaded.get(key), dict):
                            base[key].update(loaded[key])
            except (OSError, json.JSONDecodeError):
                pass
        self._data = base
        return self._data

    def get_internal(self, key: str) -> dict[str, Any]:
        return dict(self._data.get(key, {}))

    def get_public_config(self) -> dict[str, Any]:
        stash = self._data["stash"]
        whisparr = self._data["whisparr"]
        return {
            "path": str(self.config_path),
            "stash": {
                "enabled": bool(stash.get("enabled", False)),
                "url": str(stash.get("url") or ""),
                "has_api_key": bool(str(stash.get("api_key") or "").strip()),
                "api_key_hint": _mask_secret(stash.get("api_key")),
            },
            "whisparr": {
                "enabled": bool(whisparr.get("enabled", False)),
                "url": str(whisparr.get("url") or ""),
                "has_api_key": bool(str(whisparr.get("api_key") or "").strip()),
                "api_key_hint": _mask_secret(whisparr.get("api_key")),
                "root_folder_path": str(whisparr.get("root_folder_path") or ""),
                "quality_profile_id": whisparr.get("quality_profile_id"),
            },
        }

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        """Validate and atomically persist updated integration credentials to /config/integrations.json (0600)."""
        next_data = {
            "stash": dict(self._data["stash"]),
            "whisparr": dict(self._data["whisparr"]),
        }

        if isinstance(patch.get("stash"), dict):
            s_patch = patch["stash"]
            if "enabled" in s_patch and s_patch["enabled"] is not None:
                next_data["stash"]["enabled"] = bool(s_patch["enabled"])
            if "url" in s_patch and s_patch["url"] is not None:
                next_data["stash"]["url"] = validate_integration_url(
                    str(s_patch["url"]), service_name="Stash"
                )
            if s_patch.get("clear_api_key"):
                next_data["stash"]["api_key"] = ""
            elif isinstance(s_patch.get("api_key"), str) and s_patch["api_key"].strip():
                next_data["stash"]["api_key"] = s_patch["api_key"].strip()

        if isinstance(patch.get("whisparr"), dict):
            w_patch = patch["whisparr"]
            if "enabled" in w_patch and w_patch["enabled"] is not None:
                next_data["whisparr"]["enabled"] = bool(w_patch["enabled"])
            if "url" in w_patch and w_patch["url"] is not None:
                next_data["whisparr"]["url"] = validate_integration_url(
                    str(w_patch["url"]), service_name="Whisparr"
                )
            if w_patch.get("clear_api_key"):
                next_data["whisparr"]["api_key"] = ""
            elif isinstance(w_patch.get("api_key"), str) and w_patch["api_key"].strip():
                next_data["whisparr"]["api_key"] = w_patch["api_key"].strip()
            if "root_folder_path" in w_patch and w_patch["root_folder_path"] is not None:
                next_data["whisparr"]["root_folder_path"] = str(w_patch["root_folder_path"]).strip()
            if "quality_profile_id" in w_patch:
                qpid = w_patch["quality_profile_id"]
                next_data["whisparr"]["quality_profile_id"] = int(qpid) if qpid not in (None, "") else None

        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".integrations_", dir=str(self.config_path.parent))
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            tmp_path.write_text(json.dumps(next_data, indent=2) + "\n", encoding="utf-8")
            os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, self.config_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

        self._data = next_data
        return self.get_public_config()
