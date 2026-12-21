"""Per-source download settings store (/config/download_profiles.json) with safe typed caps and pacing."""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

PreferredTool = Literal["auto", "gallery-dl", "yt-dlp"]
MediaFilter = Literal["all", "images", "videos"]

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
_DOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{0,127}$")
_VALID_TOOLS = frozenset({"auto", "gallery-dl", "yt-dlp"})
_VALID_MEDIA_FILTERS = frozenset({"all", "images", "videos"})


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return cleaned[:48]


@dataclass(slots=True)
class DownloadSourceProfile:
    """Strictly typed per-source download rules mapped safely to gallery-dl / yt-dlp arguments."""

    slug: str
    display_name: str
    domains: list[str] = field(default_factory=list)
    enabled: bool = True
    preferred_tool: PreferredTool = "auto"
    max_items: int | None = None
    sleep_request_sec: float = 1.0
    media_filter: MediaFilter = "all"
    use_archive: bool = True
    max_filesize_mb: int | None = None
    notes: str = ""
    is_builtin: bool = False
    updated_at: str = field(default_factory=_utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _starter_profiles() -> list[dict[str, Any]]:
    now = _utc_now()
    return [
        {
            "slug": "default",
            "display_name": "Global Default",
            "domains": [],
            "enabled": True,
            "preferred_tool": "auto",
            "max_items": None,
            "sleep_request_sec": 1.0,
            "media_filter": "all",
            "use_archive": True,
            "max_filesize_mb": None,
            "notes": "Fallback settings applied to any URL that does not match a specific source rule.",
            "is_builtin": True,
            "updated_at": now,
        },
        {
            "slug": "instagram",
            "display_name": "Instagram",
            "domains": ["instagram.com", "instagr.am"],
            "enabled": True,
            "preferred_tool": "gallery-dl",
            "max_items": 100,
            "sleep_request_sec": 2.5,
            "media_filter": "all",
            "use_archive": True,
            "max_filesize_mb": None,
            "notes": "Downloads up to 100 items per run with gentle pacing to avoid Instagram rate limits.",
            "is_builtin": True,
            "updated_at": now,
        },
        {
            "slug": "twitter",
            "display_name": "Twitter / X",
            "domains": ["twitter.com", "x.com"],
            "enabled": True,
            "preferred_tool": "gallery-dl",
            "max_items": 150,
            "sleep_request_sec": 2.0,
            "media_filter": "all",
            "use_archive": True,
            "max_filesize_mb": None,
            "notes": "Pulls up to 150 media posts per run and skips previously archived items.",
            "is_builtin": True,
            "updated_at": now,
        },
        {
            "slug": "reddit",
            "display_name": "Reddit",
            "domains": ["reddit.com", "redd.it", "old.reddit.com"],
            "enabled": True,
            "preferred_tool": "gallery-dl",
            "max_items": 100,
            "sleep_request_sec": 1.5,
            "media_filter": "all",
            "use_archive": True,
            "max_filesize_mb": None,
            "notes": "Caps subreddit or user pulls to 100 items per batch with incremental archive tracking.",
            "is_builtin": True,
            "updated_at": now,
        },
        {
            "slug": "tiktok",
            "display_name": "TikTok",
            "domains": ["tiktok.com"],
            "enabled": True,
            "preferred_tool": "yt-dlp",
            "max_items": 50,
            "sleep_request_sec": 2.0,
            "media_filter": "videos",
            "use_archive": True,
            "max_filesize_mb": 250,
            "notes": "Fetches up to 50 clips per run via yt-dlp with a 250 MB per-file cap.",
            "is_builtin": True,
            "updated_at": now,
        },
        {
            "slug": "youtube",
            "display_name": "YouTube",
            "domains": ["youtube.com", "youtu.be"],
            "enabled": True,
            "preferred_tool": "yt-dlp",
            "max_items": 25,
            "sleep_request_sec": 1.5,
            "media_filter": "videos",
            "use_archive": True,
            "max_filesize_mb": 1000,
            "notes": "Caps channel or playlist pulls to 25 videos per run via yt-dlp.",
            "is_builtin": True,
            "updated_at": now,
        },
        {
            "slug": "redgifs",
            "display_name": "RedGifs",
            "domains": ["redgifs.com"],
            "enabled": True,
            "preferred_tool": "gallery-dl",
            "max_items": 50,
            "sleep_request_sec": 1.5,
            "media_filter": "videos",
            "use_archive": True,
            "max_filesize_mb": 250,
            "notes": "Caps RedGifs pulls to 50 clips per batch via gallery-dl.",
            "is_builtin": True,
            "updated_at": now,
        },
    ]


def _normalize_domains(raw: Any) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("domains must be a list of hostnames.")
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw:
        host = str(item or "").strip().lower()
        if host.startswith(("http://", "https://")):
            host = (urlparse(host).hostname or "").strip().lower()
        host = host.lstrip(".")
        if host.startswith("www."):
            host = host[4:]
        if not host:
            continue
        if not _DOMAIN_RE.match(host) or "." not in host:
            raise ValueError(f"Invalid domain '{item}'. Use hostnames like 'instagram.com'.")
        if host not in seen:
            seen.add(host)
            cleaned.append(host)
    return cleaned


def _validate_profile_dict(
    raw: dict[str, Any],
    *,
    existing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    now = _utc_now()
    base = dict(existing or {})

    raw_name = raw.get("display_name", base.get("display_name"))
    display_name = str(raw_name or "").strip()
    if not display_name or len(display_name) > 64:
        raise ValueError("display_name is required and must be 1-64 characters.")

    raw_slug = raw.get("slug", base.get("slug")) or _slugify(display_name)
    slug = str(raw_slug).strip().lower()
    if not _SLUG_RE.match(slug):
        raise ValueError("slug must contain only lowercase letters, numbers, dashes, or underscores.")

    domains = _normalize_domains(raw["domains"] if "domains" in raw else base.get("domains", []))
    if slug == "default":
        domains = []

    enabled = bool(raw["enabled"]) if "enabled" in raw else bool(base.get("enabled", True))

    tool = str(raw.get("preferred_tool", base.get("preferred_tool", "auto"))).strip().lower()
    if tool not in _VALID_TOOLS:
        raise ValueError("preferred_tool must be one of: auto, gallery-dl, yt-dlp.")

    media_filter = str(raw.get("media_filter", base.get("media_filter", "all"))).strip().lower()
    if media_filter not in _VALID_MEDIA_FILTERS:
        raise ValueError("media_filter must be one of: all, images, videos.")

    raw_max_items = raw["max_items"] if "max_items" in raw else base.get("max_items")
    if raw_max_items is None or raw_max_items == "":
        max_items: int | None = None
    else:
        max_items = int(raw_max_items)
        if max_items < 1 or max_items > 10000:
            raise ValueError("max_items must be between 1 and 10000 (or null for unlimited).")

    raw_sleep = raw["sleep_request_sec"] if "sleep_request_sec" in raw else base.get("sleep_request_sec", 1.0)
    sleep_request_sec = round(float(raw_sleep), 2)
    if sleep_request_sec < 0.0 or sleep_request_sec > 30.0:
        raise ValueError("sleep_request_sec must be between 0 and 30 seconds.")

    use_archive = bool(raw["use_archive"]) if "use_archive" in raw else bool(base.get("use_archive", True))

    raw_filesize = raw["max_filesize_mb"] if "max_filesize_mb" in raw else base.get("max_filesize_mb")
    if raw_filesize is None or raw_filesize == "":
        max_filesize_mb: int | None = None
    else:
        max_filesize_mb = int(raw_filesize)
        if max_filesize_mb < 1 or max_filesize_mb > 50000:
            raise ValueError("max_filesize_mb must be between 1 and 50000 MB (or null for unlimited).")

    notes = str(raw.get("notes", base.get("notes", "")) or "").strip()[:280]
    is_builtin = bool(base.get("is_builtin", slug in {"default", "instagram", "twitter", "reddit", "tiktok", "youtube", "redgifs"}))

    return {
        "slug": slug,
        "display_name": display_name,
        "domains": domains,
        "enabled": enabled,
        "preferred_tool": tool,
        "max_items": max_items,
        "sleep_request_sec": sleep_request_sec,
        "media_filter": media_filter,
        "use_archive": use_archive,
        "max_filesize_mb": max_filesize_mb,
        "notes": notes,
        "is_builtin": is_builtin,
        "updated_at": now,
    }


class DownloadProfilesStore:
    """Thread-safe atomic JSON store for per-source download settings at /config/download_profiles.json."""

    def __init__(self, path: Path) -> None:
        self.path = path.resolve()
        self._lock = threading.RLock()

    def _load_raw(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return _starter_profiles()
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return _starter_profiles()
        items = payload.get("profiles") if isinstance(payload, dict) else None
        if not isinstance(items, list) or not items:
            return _starter_profiles()
        validated: list[dict[str, Any]] = []
        seen: set[str] = set()
        for entry in items:
            if not isinstance(entry, dict):
                continue
            try:
                norm = _validate_profile_dict(entry)
                # Seamlessly migrate legacy builtin RedGifs profile from yt-dlp to gallery-dl
                if (
                    norm["slug"] == "redgifs"
                    and norm.get("is_builtin")
                    and norm.get("preferred_tool") == "yt-dlp"
                    and norm.get("notes") == "Caps RedGifs pulls to 50 clips per batch."
                ):
                    norm["preferred_tool"] = "gallery-dl"
                    norm["notes"] = "Caps RedGifs pulls to 50 clips per batch via gallery-dl."
                if norm["slug"] not in seen:
                    seen.add(norm["slug"])
                    validated.append(norm)
            except Exception:
                continue
        if "default" not in seen:
            validated.insert(0, _starter_profiles()[0])
        return validated

    def _save_raw(self, profiles: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"profiles": profiles}, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)

    def list_profiles(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._load_raw()

    def get_profile(self, slug: str) -> dict[str, Any] | None:
        target = slug.strip().lower()
        with self._lock:
            for item in self._load_raw():
                if item["slug"] == target:
                    return item
        return None

    def upsert_profile(self, payload: dict[str, Any], *, slug: str | None = None) -> dict[str, Any]:
        with self._lock:
            profiles = self._load_raw()
            target_slug = (slug or payload.get("slug") or "").strip().lower()
            existing_idx = next(
                (i for i, item in enumerate(profiles) if item["slug"] == target_slug),
                None,
            )
            existing = profiles[existing_idx] if existing_idx is not None else None
            merged_payload = dict(payload)
            if slug:
                merged_payload["slug"] = target_slug
            validated = _validate_profile_dict(merged_payload, existing=existing)

            if existing_idx is not None:
                profiles[existing_idx] = validated
            else:
                if any(p["slug"] == validated["slug"] for p in profiles):
                    raise ValueError(f"Download source profile '{validated['slug']}' already exists.")
                profiles.append(validated)

            self._save_raw(profiles)
            return validated

    def delete_profile(self, slug: str) -> bool:
        target = slug.strip().lower()
        if target == "default":
            raise ValueError("The Global Default profile cannot be deleted.")
        with self._lock:
            profiles = self._load_raw()
            next_profiles = [p for p in profiles if p["slug"] != target]
            if len(next_profiles) == len(profiles):
                return False
            self._save_raw(next_profiles)
            return True

    def reset_defaults(self) -> list[dict[str, Any]]:
        with self._lock:
            starters = _starter_profiles()
            self._save_raw(starters)
            return starters

    def resolve_for_url(
        self,
        url: str,
        *,
        source_override: str | None = None,
    ) -> DownloadSourceProfile:
        """
        Resolve the most specific enabled DownloadSourceProfile for a URL:
          1. Explicit source_override matching slug or display_name
          2. Hostname match against profile.domains
          3. Fallback to 'default' profile
        """
        profiles = self.list_profiles()
        by_slug = {p["slug"]: p for p in profiles}

        if source_override and source_override.strip():
            needle = source_override.strip().lower()
            needle_slug = _slugify(needle)
            for item in profiles:
                if not item.get("enabled", True):
                    continue
                if item["slug"] in (needle, needle_slug) or item["display_name"].lower() == needle:
                    return DownloadSourceProfile(**item)

        host = (urlparse(url).hostname or "").strip().lower()
        if host.startswith("www."):
            host = host[4:]

        if host:
            for item in profiles:
                if item["slug"] == "default" or not item.get("enabled", True):
                    continue
                for dom in item.get("domains") or []:
                    if host == dom or host.endswith(f".{dom}"):
                        return DownloadSourceProfile(**item)

        default_item = by_slug.get("default") or _starter_profiles()[0]
        return DownloadSourceProfile(**default_item)
