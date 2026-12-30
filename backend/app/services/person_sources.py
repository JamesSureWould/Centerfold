"""Automatic detection and population of per-person download tasks from social handles and profile URLs."""

from __future__ import annotations

import ipaddress
import logging
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from app.db.repositories import ScheduleRepository
from app.services.download_profiles import DownloadProfilesStore
from app.services.downloader import InvalidDownloadUrlError, validate_download_url

logger = logging.getLogger("centerfold.person_sources")

# Metadata database providers & domains that are reference profiles, NOT media download sources.
_NON_DOWNLOADABLE_PROVIDERS = frozenset(
    {
        "tmdb",
        "tmdb_id",
        "stashdb",
        "stashdb_id",
        "stash",
        "stash_id",
        "whisparr",
        "whisparr_id",
        "babepedia",
        "babepedia_slug",
        "imdb",
        "imdb_id",
        "wikipedia",
        "wikidata",
        "iafd",
        "freeones",
        "boobpedia",
        "indexxx",
        "reddit_post",
    }
)

_NON_DOWNLOADABLE_DOMAINS = frozenset(
    {
        "themoviedb.org",
        "tmdb.org",
        "stashdb.org",
        "babepedia.com",
        "imdb.com",
        "wikipedia.org",
        "wikidata.org",
        "iafd.com",
        "freeones.com",
        "boobpedia.com",
        "indexxx.com",
    }
)

_SAFE_HANDLE_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SAFE_BSKY_HANDLE_RE = re.compile(r"^[A-Za-z0-9.-]{3,128}$")

# Provider alias -> (canonical source_slug, display_name, url_template)
_PLATFORM_REGISTRY: dict[str, tuple[str, str, str]] = {
    "instagram": ("instagram", "Instagram", "https://www.instagram.com/{handle}/"),
    "ig": ("instagram", "Instagram", "https://www.instagram.com/{handle}/"),
    "twitter": ("twitter", "Twitter / X", "https://x.com/{handle}"),
    "x": ("twitter", "Twitter / X", "https://x.com/{handle}"),
    "tiktok": ("tiktok", "TikTok", "https://www.tiktok.com/@{handle}"),
    "reddit": ("reddit", "Reddit", "https://www.reddit.com/user/{handle}/"),
    "youtube": ("youtube", "YouTube", "https://www.youtube.com/@{handle}"),
    "yt": ("youtube", "YouTube", "https://www.youtube.com/@{handle}"),
    "redgifs": ("redgifs", "RedGifs", "https://www.redgifs.com/users/{handle}"),
    "patreon": ("patreon", "Patreon", "https://www.patreon.com/{handle}"),
    "onlyfans": ("onlyfans", "OnlyFans", "https://onlyfans.com/{handle}"),
    "fansly": ("fansly", "Fansly", "https://fansly.com/{handle}"),
    "twitch": ("twitch", "Twitch", "https://www.twitch.tv/{handle}"),
    "tumblr": ("tumblr", "Tumblr", "https://{handle}.tumblr.com/"),
    "bluesky": ("bluesky", "Bluesky", "https://bsky.app/profile/{handle}"),
    "bsky": ("bluesky", "Bluesky", "https://bsky.app/profile/{handle}"),
    "threads": ("threads", "Threads", "https://www.threads.net/@{handle}"),
    "vsco": ("vsco", "VSCO", "https://vsco.co/{handle}/gallery"),
    "flickr": ("flickr", "Flickr", "https://www.flickr.com/photos/{handle}/"),
    "deviantart": ("deviantart", "DeviantArt", "https://www.deviantart.com/{handle}"),
}

# Known social hostnames -> (source_slug, display_name)
_HOST_TO_SOURCE: dict[str, tuple[str, str]] = {
    "instagram.com": ("instagram", "Instagram"),
    "instagr.am": ("instagram", "Instagram"),
    "twitter.com": ("twitter", "Twitter / X"),
    "x.com": ("twitter", "Twitter / X"),
    "tiktok.com": ("tiktok", "TikTok"),
    "reddit.com": ("reddit", "Reddit"),
    "old.reddit.com": ("reddit", "Reddit"),
    "redd.it": ("reddit", "Reddit"),
    "youtube.com": ("youtube", "YouTube"),
    "youtu.be": ("youtube", "YouTube"),
    "redgifs.com": ("redgifs", "RedGifs"),
    "patreon.com": ("patreon", "Patreon"),
    "onlyfans.com": ("onlyfans", "OnlyFans"),
    "fansly.com": ("fansly", "Fansly"),
    "twitch.tv": ("twitch", "Twitch"),
    "tumblr.com": ("tumblr", "Tumblr"),
    "bsky.app": ("bluesky", "Bluesky"),
    "threads.net": ("threads", "Threads"),
    "vsco.co": ("vsco", "VSCO"),
    "flickr.com": ("flickr", "Flickr"),
    "deviantart.com": ("deviantart", "DeviantArt"),
}


@dataclass(slots=True)
class DetectedDownloadSource:
    source_slug: str
    display_name: str
    url: str
    canonical_key: str
    handle: str | None = None


def _strip_www(host: str) -> str:
    clean = host.strip().lower().rstrip(".")
    for prefix in ("www.", "m.", "mobile."):
        if clean.startswith(prefix) and len(clean) > len(prefix):
            clean = clean[len(prefix):]
    return clean


def _host_matches(host: str, domains: frozenset[str]) -> bool:
    return any(host == d or host.endswith(f".{d}") for d in domains)


def is_safe_public_url(raw_url: str) -> tuple[str, str] | None:
    """
    Validate a URL for auto-populated download sources:
      - Passes validate_download_url (http/https, no whitespace/control chars/leading '-')
      - Rejects embedded credentials (user:pass@host)
      - Rejects loopback, private, link-local, multicast, or internal hosts (SSRF defense)
      - Rejects known non-downloadable metadata DB hosts
    """
    try:
        clean_url, host = validate_download_url(raw_url)
    except InvalidDownloadUrlError:
        return None

    parsed = urlparse(clean_url)
    if parsed.username or parsed.password:
        return None

    clean_host = _strip_www(host)
    if not clean_host or clean_host == "localhost" or clean_host.endswith((".local", ".internal", ".localhost")):
        return None

    try:
        ip = ipaddress.ip_address(clean_host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            return None
    except ValueError:
        pass

    if _host_matches(clean_host, _NON_DOWNLOADABLE_DOMAINS):
        return None

    return clean_url, clean_host


def canonicalize_url_key(url: str) -> str:
    """Produce a normalized deduplication key for a download URL."""
    parsed = urlparse(url.strip())
    host = _strip_www(parsed.hostname or "")
    if host == "twitter.com":
        host = "x.com"
    elif host == "instagr.am":
        host = "instagram.com"
    elif host == "old.reddit.com":
        host = "reddit.com"
    path = parsed.path.rstrip("/").lower()
    if path.endswith("/search") and parsed.query:
        return f"{host}{path}?{parsed.query.strip().lower()}"
    return f"{host}{path}"


def _resolve_source_for_host(
    clean_host: str,
    download_profiles: DownloadProfilesStore | None = None,
) -> tuple[str, str]:
    # 1. Check user-configured download profiles first (includes custom profiles)
    if download_profiles is not None:
        for prof in download_profiles.list_profiles():
            if prof["slug"] == "default" or not prof.get("enabled", True):
                continue
            for dom in prof.get("domains") or []:
                if clean_host == dom or clean_host.endswith(f".{dom}"):
                    return str(prof["slug"]), str(prof["display_name"])

    # 2. Check built-in social host map
    for dom, meta in _HOST_TO_SOURCE.items():
        if clean_host == dom or clean_host.endswith(f".{dom}"):
            return meta

    # 3. Fallback to domain label
    parts = clean_host.split(".")
    label = parts[-2] if len(parts) >= 2 else clean_host
    safe_slug = re.sub(r"[^a-z0-9_-]+", "-", label.lower()).strip("-") or "default"
    return safe_slug, label.capitalize()


def _normalize_handle_for_provider(provider_key: str, raw_value: str) -> tuple[str, str, str, str] | None:
    """
    Convert a social provider + handle into (source_slug, display_name, canonical_url, clean_handle).
    Returns None if the provider is unknown or the handle contains unsafe characters.
    """
    entry = _PLATFORM_REGISTRY.get(provider_key)
    if entry is None:
        return None
    source_slug, display_name, template = entry

    cleaned = raw_value.strip()
    if not cleaned:
        return None

    # Handle Reddit u/name or r/sub prefixes cleanly
    if source_slug == "reddit":
        lowered = cleaned.lstrip("/")
        if lowered.lower().startswith("r/"):
            sub = lowered[2:].strip("/")
            if not _SAFE_HANDLE_RE.match(sub):
                return None
            return source_slug, display_name, f"https://www.reddit.com/r/{sub}/", f"r/{sub}"
        if lowered.lower().startswith(("u/", "user/")):
            user = lowered.split("/", 1)[1].strip("/")
        else:
            user = lowered.lstrip("@").strip("/")
        if not _SAFE_HANDLE_RE.match(user):
            return None
        return source_slug, display_name, f"https://www.reddit.com/user/{user}/", f"u/{user}"

    # Handle YouTube channel IDs vs @handles
    if source_slug == "youtube":
        trimmed = cleaned.strip("/")
        if trimmed.lower().startswith("channel/"):
            chan_id = trimmed.split("/", 1)[1].strip("/")
            if not _SAFE_HANDLE_RE.match(chan_id):
                return None
            return source_slug, display_name, f"https://www.youtube.com/channel/{chan_id}", chan_id
        if trimmed.startswith("UC") and len(trimmed) >= 16 and _SAFE_HANDLE_RE.match(trimmed):
            return source_slug, display_name, f"https://www.youtube.com/channel/{trimmed}", trimmed
        handle = trimmed.lstrip("@")
        if not _SAFE_HANDLE_RE.match(handle):
            return None
        return source_slug, display_name, f"https://www.youtube.com/@{handle}", f"@{handle}"

    # Handle Bluesky domain handles
    if source_slug == "bluesky":
        handle = cleaned.lstrip("@").strip("/")
        if not _SAFE_BSKY_HANDLE_RE.match(handle):
            return None
        if "." not in handle:
            handle = f"{handle}.bsky.social"
        return source_slug, display_name, template.format(handle=handle), f"@{handle}"

    # Standard @handle platforms
    handle = cleaned.lstrip("@").strip("/")
    if not _SAFE_HANDLE_RE.match(handle):
        return None
    return source_slug, display_name, template.format(handle=handle), f"@{handle}"


def detect_source_from_external_id(
    *,
    provider: str,
    external_id: str,
    url: str | None = None,
    download_profiles: DownloadProfilesStore | None = None,
) -> DetectedDownloadSource | None:
    """
    Resolve a single person_external_ids entry into a safe, downloadable source descriptor.
    Supports both explicit URLs and bare/at-prefixed social handles (e.g. instagram + @username).
    """
    prov = (provider or "").strip().lower()
    ext_val = (external_id or "").strip()
    raw_url = (url or "").strip()

    if prov in _NON_DOWNLOADABLE_PROVIDERS:
        return None

    # Case 1: Explicit URL provided on the external_id row (or pasted directly into external_id)
    candidate_url = raw_url if raw_url.startswith(("http://", "https://")) else ""
    if not candidate_url and ext_val.startswith(("http://", "https://")):
        candidate_url = ext_val

    if candidate_url:
        validated = is_safe_public_url(candidate_url)
        if validated is None:
            return None
        clean_url, clean_host = validated
        source_slug, display_name = _resolve_source_for_host(clean_host, download_profiles)
        # Prefer explicit provider slug if it's in our platform registry and host fell back to generic
        if prov in _PLATFORM_REGISTRY and source_slug == "default":
            source_slug, display_name, _ = _PLATFORM_REGISTRY[prov]
        handle_hint = ext_val if ext_val and not ext_val.startswith(("http://", "https://")) else None
        return DetectedDownloadSource(
            source_slug=source_slug,
            display_name=display_name,
            url=clean_url,
            canonical_key=canonicalize_url_key(clean_url),
            handle=handle_hint,
        )

    # Case 2: Handle-only entry for a known social platform (e.g. provider='instagram', external_id='@name')
    normalized = _normalize_handle_for_provider(prov, ext_val)
    if normalized is None:
        return None
    source_slug, display_name, constructed_url, clean_handle = normalized
    validated = is_safe_public_url(constructed_url)
    if validated is None:
        return None
    clean_url, _ = validated
    return DetectedDownloadSource(
        source_slug=source_slug,
        display_name=display_name,
        url=clean_url,
        canonical_key=canonicalize_url_key(clean_url),
        handle=clean_handle,
    )


def detect_sources_for_person(
    person: dict[str, Any],
    *,
    download_profiles: DownloadProfilesStore | None = None,
    extra_source_urls: list[str] | None = None,
) -> list[DetectedDownloadSource]:
    """Extract all deduplicated, validated downloadable sources from a Person's external IDs and links."""
    detected: list[DetectedDownloadSource] = []
    seen_keys: set[str] = set()

    for ext in person.get("external_ids") or []:
        item = detect_source_from_external_id(
            provider=str(ext.get("provider") or ""),
            external_id=str(ext.get("external_id") or ""),
            url=ext.get("url"),
            download_profiles=download_profiles,
        )
        if item is not None and item.canonical_key not in seen_keys:
            seen_keys.add(item.canonical_key)
            detected.append(item)

    for raw_url in extra_source_urls or []:
        if not raw_url or not str(raw_url).strip().startswith(("http://", "https://")):
            continue
        validated = is_safe_public_url(str(raw_url))
        if validated is None:
            continue
        clean_url, clean_host = validated
        key = canonicalize_url_key(clean_url)
        if key in seen_keys:
            continue
        source_slug, display_name = _resolve_source_for_host(clean_host, download_profiles)
        seen_keys.add(key)
        detected.append(
            DetectedDownloadSource(
                source_slug=source_slug,
                display_name=display_name,
                url=clean_url,
                canonical_key=key,
                handle=None,
            )
        )

    return detected


def sync_person_download_sources(
    person: dict[str, Any],
    *,
    schedules_repo: ScheduleRepository,
    download_profiles: DownloadProfilesStore | None = None,
    extra_source_urls: list[str] | None = None,
) -> list[dict[str, Any]]:
    """
    Auto-populate ready-to-run per-person download tasks (download_schedules with scope_type='person')
    for every detected social handle or downloadable link that does not already have a task.
    Tasks start with enabled=False (manual 1-click ready) so users can hit Run Now immediately
    or flip Auto-run on with their desired interval and backfill post cap.
    Returns the list of newly created schedules.
    """
    person_id = int(person["id"])
    display_name = str(person.get("display_name") or f"Subject #{person_id}").strip()

    candidates = detect_sources_for_person(
        person,
        download_profiles=download_profiles,
        extra_source_urls=extra_source_urls,
    )
    if not candidates:
        return []

    existing_schedules = schedules_repo.list_schedules(person_id=person_id)
    existing_keys: set[str] = set()
    for sched in existing_schedules:
        for u in sched.get("urls") or []:
            if str(u).strip():
                existing_keys.add(canonicalize_url_key(str(u)))

    created: list[dict[str, Any]] = []
    for src in candidates:
        if src.canonical_key in existing_keys:
            continue

        profile = (
            download_profiles.resolve_for_url(src.url, source_override=src.source_slug)
            if download_profiles is not None
            else None
        )
        preferred_tool = profile.preferred_tool if profile is not None else "auto"
        default_max_items = profile.max_items if profile is not None else None
        source_label = profile.display_name if (profile is not None and profile.slug != "default") else src.display_name
        # Give Reddit subreddit and Reddit search tasks clear, distinct labels
        if src.source_slug == "reddit":
            parsed_src = urlparse(src.url)
            path_parts = [p for p in parsed_src.path.split("/") if p]
            if len(path_parts) >= 2 and path_parts[0].lower() == "r":
                source_label = f"r/{path_parts[1]}"
            elif path_parts and path_parts[0].lower() == "search":
                source_label = "Reddit Search"
        task_name = f"{display_name} — {source_label}"[:120]

        try:
            sched = schedules_repo.create_schedule(
                name=task_name,
                scope_type="person",
                person_id=person_id,
                source_slug=src.source_slug,
                urls=[src.url],
                tool=preferred_tool,
                interval_minutes=1440,
                max_items_override=default_max_items,
                enabled=False,
            )
            existing_keys.add(src.canonical_key)
            created.append(sched)
        except Exception as exc:
            logger.warning(
                "Could not auto-create download source '%s' for person %d: %s",
                src.url,
                person_id,
                exc,
            )

    return created
