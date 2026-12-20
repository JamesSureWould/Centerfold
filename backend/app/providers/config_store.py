"""Persistent /config/providers.json configuration store with 0600 permissions and redacted public reads."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

DEFAULT_SUBREDDITS = ["gentlemanboners", "OldSchoolCool", "celebs", "portraits"]
DEFAULT_STASHDB_ENDPOINT = "https://stashdb.org/graphql"
_SUBREDDIT_RE = re.compile(r"^[A-Za-z0-9_]{2,32}$")
_VALID_TIMEFRAMES = frozenset({"day", "week", "month", "year"})


def _mask_secret(secret: str | None) -> str | None:
    if not secret or not secret.strip():
        return None
    cleaned = secret.strip()
    if len(cleaned) <= 4:
        return "••••"
    return f"••••{cleaned[-4:]}"


def _sanitize_subreddits(raw_list: list[str] | None) -> list[str]:
    if not raw_list:
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw_list:
        token = str(item or "").strip()
        if token.lower().startswith("r/"):
            token = token[2:]
        token = token.strip("/")
        if not token:
            continue
        if not _SUBREDDIT_RE.fullmatch(token):
            raise ValueError(
                f"Invalid subreddit name '{item}'. Use 2–32 alphanumeric/underscore characters without spaces."
            )
        lower = token.lower()
        if lower not in seen:
            seen.add(lower)
            cleaned.append(token)
    return cleaned[:20]


def _validate_https_endpoint(raw_url: str) -> str:
    cleaned = (raw_url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("https", "http") or not parsed.hostname:
        raise ValueError("Provider endpoint must be a valid http:// or https:// URL.")
    return cleaned


class ProviderConfigStore:
    """Manages /config/providers.json safely without ever leaking raw API keys over GET."""

    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path.resolve()
        self._data: dict[str, Any] = self._default_config()
        self.load()

    @staticmethod
    def _default_config() -> dict[str, Any]:
        env_tmdb = os.environ.get("TMDB_API_KEY", "").strip()
        env_stash = os.environ.get("STASHDB_API_KEY", "").strip()
        env_stash_ep = os.environ.get("STASHDB_ENDPOINT", DEFAULT_STASHDB_ENDPOINT).strip() or DEFAULT_STASHDB_ENDPOINT
        env_subs_raw = os.environ.get("DISCOVER_SUBREDDITS", "").strip()
        subs = (
            [s.strip() for s in env_subs_raw.split(",") if s.strip()]
            if env_subs_raw
            else list(DEFAULT_SUBREDDITS)
        )

        env_babepedia = os.environ.get("BABEPEDIA_ENABLED", "true").strip().lower() not in {
            "0",
            "false",
            "no",
            "off",
        }

        return {
            "tmdb": {
                "enabled": bool(env_tmdb),
                "api_key": env_tmdb,
                "include_adult": False,
            },
            "stashdb": {
                "enabled": bool(env_stash),
                "api_key": env_stash,
                "endpoint": env_stash_ep,
            },
            "reddit": {
                "enabled": True,
                "subreddits": subs,
                "timeframe": "week",
                "posts_per_subreddit": 10,
            },
            "babepedia": {
                "enabled": env_babepedia,
                "rate_limit_sec": 1.5,
                "cache_ttl_hours": 24,
            },
        }

    def load(self) -> dict[str, Any]:
        base = self._default_config()
        if self.config_path.is_file():
            try:
                loaded = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    for key in ("tmdb", "stashdb", "reddit", "babepedia"):
                        if isinstance(loaded.get(key), dict):
                            base[key].update(loaded[key])
            except (OSError, json.JSONDecodeError):
                pass
        self._data = base
        return self._data

    def get_internal(self, provider_key: str) -> dict[str, Any]:
        return dict(self._data.get(provider_key, {}))

    def get_public_config(self) -> dict[str, Any]:
        """Return provider configuration with API keys strictly redacted."""
        tmdb = self._data["tmdb"]
        stash = self._data["stashdb"]
        reddit = self._data["reddit"]
        babepedia = self._data["babepedia"]
        return {
            "path": str(self.config_path),
            "tmdb": {
                "enabled": bool(tmdb.get("enabled", False)),
                "has_api_key": bool(str(tmdb.get("api_key") or "").strip()),
                "api_key_hint": _mask_secret(tmdb.get("api_key")),
                "include_adult": bool(tmdb.get("include_adult", False)),
            },
            "stashdb": {
                "enabled": bool(stash.get("enabled", False)),
                "has_api_key": bool(str(stash.get("api_key") or "").strip()),
                "api_key_hint": _mask_secret(stash.get("api_key")),
                "endpoint": str(stash.get("endpoint") or DEFAULT_STASHDB_ENDPOINT),
            },
            "reddit": {
                "enabled": bool(reddit.get("enabled", True)),
                "subreddits": list(reddit.get("subreddits") or []),
                "timeframe": str(reddit.get("timeframe") or "week"),
                "posts_per_subreddit": int(reddit.get("posts_per_subreddit") or 10),
            },
            "babepedia": {
                "enabled": bool(babepedia.get("enabled", True)),
                "rate_limit_sec": float(babepedia.get("rate_limit_sec", 1.5)),
                "cache_ttl_hours": int(babepedia.get("cache_ttl_hours", 24)),
            },
        }

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        """Validate and atomically persist updated provider settings to /config/providers.json (mode 0600)."""
        next_data = {
            "tmdb": dict(self._data["tmdb"]),
            "stashdb": dict(self._data["stashdb"]),
            "reddit": dict(self._data["reddit"]),
            "babepedia": dict(self._data["babepedia"]),
        }

        if isinstance(patch.get("tmdb"), dict):
            t_patch = patch["tmdb"]
            if "enabled" in t_patch and t_patch["enabled"] is not None:
                next_data["tmdb"]["enabled"] = bool(t_patch["enabled"])
            if "include_adult" in t_patch and t_patch["include_adult"] is not None:
                next_data["tmdb"]["include_adult"] = bool(t_patch["include_adult"])
            if t_patch.get("clear_api_key"):
                next_data["tmdb"]["api_key"] = ""
            elif isinstance(t_patch.get("api_key"), str) and t_patch["api_key"].strip():
                next_data["tmdb"]["api_key"] = t_patch["api_key"].strip()

        if isinstance(patch.get("stashdb"), dict):
            s_patch = patch["stashdb"]
            if "enabled" in s_patch and s_patch["enabled"] is not None:
                next_data["stashdb"]["enabled"] = bool(s_patch["enabled"])
            if isinstance(s_patch.get("endpoint"), str) and s_patch["endpoint"].strip():
                next_data["stashdb"]["endpoint"] = _validate_https_endpoint(s_patch["endpoint"])
            if s_patch.get("clear_api_key"):
                next_data["stashdb"]["api_key"] = ""
            elif isinstance(s_patch.get("api_key"), str) and s_patch["api_key"].strip():
                next_data["stashdb"]["api_key"] = s_patch["api_key"].strip()

        if isinstance(patch.get("reddit"), dict):
            r_patch = patch["reddit"]
            if "enabled" in r_patch and r_patch["enabled"] is not None:
                next_data["reddit"]["enabled"] = bool(r_patch["enabled"])
            if "subreddits" in r_patch and r_patch["subreddits"] is not None:
                next_data["reddit"]["subreddits"] = _sanitize_subreddits(r_patch["subreddits"])
            if isinstance(r_patch.get("timeframe"), str):
                tf = r_patch["timeframe"].strip().lower()
                if tf not in _VALID_TIMEFRAMES:
                    raise ValueError(f"Invalid Reddit timeframe '{tf}'.")
                next_data["reddit"]["timeframe"] = tf
            if r_patch.get("posts_per_subreddit") is not None:
                pps = int(r_patch["posts_per_subreddit"])
                next_data["reddit"]["posts_per_subreddit"] = max(2, min(pps, 25))

        if isinstance(patch.get("babepedia"), dict):
            b_patch = patch["babepedia"]
            if "enabled" in b_patch and b_patch["enabled"] is not None:
                next_data["babepedia"]["enabled"] = bool(b_patch["enabled"])
            if b_patch.get("rate_limit_sec") is not None:
                rl = float(b_patch["rate_limit_sec"])
                next_data["babepedia"]["rate_limit_sec"] = round(max(0.5, min(rl, 10.0)), 2)
            if b_patch.get("cache_ttl_hours") is not None:
                ttl = int(b_patch["cache_ttl_hours"])
                next_data["babepedia"]["cache_ttl_hours"] = max(1, min(ttl, 168))

        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".providers_", dir=str(self.config_path.parent))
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
