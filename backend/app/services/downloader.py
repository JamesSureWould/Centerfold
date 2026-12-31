"""Smart download tool routing (gallery-dl / yt-dlp) and safe subprocess execution into /data/_Inbox/<job_id>/."""

from __future__ import annotations

import json
import logging
import re
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal
from urllib.parse import unquote, urlparse
from urllib.request import Request as UrlRequest, urlopen

try:
    import httpx
except ImportError:  # pragma: no cover - httpx is always installed in Docker runtime
    httpx = None  # type: ignore[assignment]

from app.providers._http import BROWSER_HTML_USER_AGENT, load_cookie_header
from app.providers.babepedia import (
    extract_gallery_page_details,
    extract_profile_gallery_page_urls,
    extract_profile_gallery_urls,
)
from app.storage import StorageManager, safe_resolve, sanitize_filename

logger = logging.getLogger("centerfold.downloader")

ToolChoice = Literal["auto", "gallery-dl", "yt-dlp"]
ResolvedTool = Literal["gallery-dl", "yt-dlp"]

# Hosts that should always route to gallery-dl even when path hints like /watch/ appear
_GALLERY_HOSTS = frozenset({
    "redgifs.com",
})

_VIDEO_HOSTS = frozenset({
    "youtube.com",
    "youtu.be",
    "vimeo.com",
    "tiktok.com",
    "v.redd.it",
    "twitch.tv",
    "clips.twitch.tv",
    "dailymotion.com",
    "streamable.com",
    "rumble.com",
    "bitchute.com",
    "odysee.com",
    "xvideos.com",
    "pornhub.com",
    "spankbang.com",
    "eporner.com",
})

_VIDEO_PATH_HINTS = re.compile(r"(?i)(?:/reel/|/reels/|/shorts/|/video/|/watch\b|\.(?:mp4|webm|m3u8|mov|mkv)$)")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_NON_MEDIA_EXTENSIONS = frozenset({
    ".json",
    ".part",
    ".tmp",
    ".ytdl",
    ".txt",
    ".description",
    ".nfo",
    ".sqlite",
    ".sqlite3",
})


def _classify_gallery_dl_line(
    line: str,
    staging_dir: Path,
) -> tuple[Literal["downloaded", "skipped", "other"], Path | None]:
    """
    Classify a single stdout line from gallery-dl (with output.mode=pipe, output.shorten=false):
      - Skipped / already-archived files start with '# ' (e.g. '# /data/_Inbox/<job>/.../file.jpg')
      - Newly downloaded media files print their path inside staging_dir without '#' or '[' prefixes
      - Logger / status lines (e.g. '[instagram][warning] ...') return ('other', None)
    """
    clean = line.strip()
    if not clean:
        return "other", None

    if clean.startswith("# ") or clean.startswith("#\t"):
        remainder = clean[1:].strip()
        if remainder and ("/" in remainder or "\\" in remainder):
            return "skipped", None
        return "other", None

    if clean.startswith("[") or clean.startswith("#"):
        return "other", None

    staging_prefixes = (
        str(staging_dir).rstrip("/") + "/",
        str(staging_dir.resolve()).rstrip("/") + "/",
    )
    candidate: Path | None = None
    if any(clean.startswith(prefix) for prefix in staging_prefixes):
        candidate = Path(clean)
    elif "/" in clean:
        rel_candidate = staging_dir / clean
        if rel_candidate.is_file():
            candidate = rel_candidate

    if candidate is None:
        return "other", None

    if candidate.suffix.lower() in _NON_MEDIA_EXTENSIONS:
        return "other", None

    return "downloaded", candidate


class InvalidDownloadUrlError(ValueError):
    """Raised when a submitted download URL fails strict scheme or safety validation."""


class DownloadExecutionError(RuntimeError):
    """Raised when gallery-dl or yt-dlp exits with a non-zero status or times out."""

    def __init__(self, message: str, *, retryable: bool = True, exit_code: int | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.exit_code = exit_code


class DownloadCancelledError(DownloadExecutionError):
    """Raised when an active download job is cancelled by the user."""

    def __init__(self, message: str = "Download cancelled by user.") -> None:
        super().__init__(message, retryable=False, exit_code=None)


def validate_download_url(raw_url: str) -> tuple[str, str]:
    """
    Validate a download URL strictly:
      - Must be http:// or https://
      - Must have a non-empty hostname without whitespace or control chars
      - Must not start with '-' (prevents CLI flag injection)
      - Must not be a bare homepage URL without a path or query
    Returns (cleaned_url, normalized_hostname).
    """
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise InvalidDownloadUrlError("Download URL cannot be empty.")
    if len(cleaned) > 2048:
        raise InvalidDownloadUrlError("Download URL exceeds 2048 characters.")
    if cleaned.startswith("-") or _CONTROL_CHARS.search(cleaned) or any(ch.isspace() for ch in cleaned):
        raise InvalidDownloadUrlError(f"Download URL contains invalid characters: '{cleaned[:80]}'.")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https"):
        raise InvalidDownloadUrlError(
            f"Unsupported URL scheme '{parsed.scheme or 'none'}'. Only http:// and https:// URLs are allowed."
        )
    host = (parsed.hostname or "").strip().lower()
    if not host or ("." not in host and host != "localhost"):
        raise InvalidDownloadUrlError(f"Download URL has an invalid hostname: '{cleaned[:80]}'.")

    if not parsed.path.strip("/") and not parsed.query.strip():
        raise InvalidDownloadUrlError(
            f"Bare homepage URLs ('{cleaned}') are not supported. "
            "Paste a specific profile, search, gallery, post, or video URL instead."
        )

    return cleaned, host


def _host_in_set(host: str, domains: frozenset[str]) -> bool:
    return any(host == d or host.endswith(f".{d}") for d in domains)


def detect_tool(url: str, preferred: ToolChoice = "auto") -> ResolvedTool:
    """
    Route URLs cleanly between gallery-dl (images/galleries/social posts/RedGifs) and yt-dlp (video platforms/clips).
    Honors explicit user overrides ('gallery-dl' or 'yt-dlp').
    """
    if preferred == "gallery-dl":
        return "gallery-dl"
    if preferred == "yt-dlp":
        return "yt-dlp"

    clean_url, host = validate_download_url(url)
    parsed = urlparse(clean_url)
    path_and_query = f"{parsed.path}?{parsed.query}" if parsed.query else parsed.path

    if _host_in_set(host, _GALLERY_HOSTS):
        return "gallery-dl"
    if _host_in_set(host, _VIDEO_HOSTS):
        return "yt-dlp"
    if _VIDEO_PATH_HINTS.search(path_and_query):
        return "yt-dlp"

    return "gallery-dl"


def is_babepedia_gallery_url(url: str) -> bool:
    """Return True when url targets a Babepedia sub-gallery page (/gallery/<Slug>/<id>)."""
    try:
        clean_url, host = validate_download_url(url)
    except InvalidDownloadUrlError:
        return False
    clean_host = host.lower().removeprefix("www.")
    if clean_host != "babepedia.com":
        return False
    parsed = urlparse(clean_url)
    path_parts = [p for p in parsed.path.split("/") if p]
    return len(path_parts) >= 3 and path_parts[0].lower() == "gallery"


def is_babepedia_profile_url(url: str) -> bool:
    """Return True when url targets a Babepedia profile (/babe/<Slug>) or gallery (/gallery/<Slug>/<id>) page."""
    try:
        clean_url, host = validate_download_url(url)
    except InvalidDownloadUrlError:
        return False
    clean_host = host.lower().removeprefix("www.")
    if clean_host != "babepedia.com":
        return False
    parsed = urlparse(clean_url)
    path_parts = [p for p in parsed.path.split("/") if p]
    if len(path_parts) >= 2 and path_parts[0].lower() == "babe":
        return True
    if len(path_parts) >= 3 and path_parts[0].lower() == "gallery":
        return True
    return False


_BABEPEDIA_CONTENT_TYPE_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
}


@dataclass(slots=True)
class DownloadRunOutcome:
    tool: ResolvedTool
    staging_dir: Path
    exit_code: int
    used_cookies: bool
    log_lines: int
    profile_slug: str | None = None
    max_items_applied: int | None = None
    reached_item_limit: bool = False
    downloaded_items: int = 0
    skipped_archived: int = 0


class DownloadRunner:
    """Executes gallery-dl, yt-dlp, or native Babepedia gallery downloads safely into /data/_Inbox/<job_id>/."""

    def __init__(
        self,
        *,
        storage: StorageManager,
        cookies_path: Path,
        archives_dir: Path | None = None,
        timeout_sec: int = 1800,
        html_fetcher: Callable[[str, dict[str, str]], tuple[str, str]] | None = None,
        image_fetcher: Callable[[str, dict[str, str]], tuple[bytes, str]] | None = None,
    ) -> None:
        self.storage = storage
        self.cookies_path = cookies_path.resolve()
        self.archives_dir = (archives_dir or (storage.cache_dir / "archives")).resolve()
        self.timeout_sec = max(30, int(timeout_sec))
        self._html_fetcher = html_fetcher
        self._image_fetcher = image_fetcher

    def has_cookies(self) -> bool:
        return self.cookies_path.is_file() and self.cookies_path.stat().st_size > 0

    def _resolve_archive_file(self, profile_slug: str, tool: ResolvedTool) -> Path:
        safe_slug = re.sub(r"[^a-z0-9_-]+", "_", (profile_slug or "default").lower()).strip("_") or "default"
        ext = "sqlite3" if tool == "gallery-dl" else "txt"
        self.archives_dir.mkdir(parents=True, exist_ok=True)
        candidate = (self.archives_dir / f"{safe_slug}.{ext}").resolve()
        if not str(candidate).startswith(str(self.archives_dir) + "/"):
            raise ValueError("Archive path escaped archives directory.")
        return candidate

    @staticmethod
    def _resolve_effective_max_items(
        *,
        profile: Any | None = None,
        max_items_override: int | None = None,
        unlimited: bool = False,
    ) -> int | None:
        if unlimited:
            return None
        if max_items_override is not None:
            raw = int(max_items_override)
            if raw <= 0:
                return None
            return max(1, min(raw, 10000))
        profile_cap = getattr(profile, "max_items", None) if profile is not None else None
        if profile_cap is None:
            return None
        raw = int(profile_cap)
        if raw <= 0:
            return None
        return max(1, min(raw, 10000))

    def build_command(
        self,
        *,
        tool: ResolvedTool,
        url: str,
        staging_dir: Path,
        profile: Any | None = None,
        max_items_override: int | None = None,
        unlimited: bool = False,
    ) -> tuple[list[str], bool]:
        """
        Construct the exact argv list for subprocess execution (shell=False, '--' before URL).
        Applies Reddit REST API + Firefox UA flags for gallery-dl, strictly typed per-source
        DownloadSourceProfile settings (max_items, pacing, media filter, max filesize,
        incremental download archive), and --cookies whenever /config/cookies.txt is non-empty.
        """
        clean_url, _ = validate_download_url(url)
        use_cookies = self.has_cookies()

        effective_max_items = self._resolve_effective_max_items(
            profile=profile,
            max_items_override=max_items_override,
            unlimited=unlimited,
        )

        sleep_sec = float(getattr(profile, "sleep_request_sec", 1.0)) if profile is not None else 1.0
        sleep_sec = max(0.0, min(sleep_sec, 30.0))
        media_filter = str(getattr(profile, "media_filter", "all") or "all") if profile is not None else "all"
        use_archive = bool(getattr(profile, "use_archive", False)) if profile is not None else False
        max_filesize_mb = getattr(profile, "max_filesize_mb", None) if profile is not None else None
        profile_slug = str(getattr(profile, "slug", "default") or "default") if profile is not None else "default"

        if tool == "gallery-dl":
            cmd = [
                "gallery-dl",
                "--write-metadata",
                "--no-mtime",
                "-o",
                "output.mode=pipe",
                "-o",
                "output.shorten=false",
                "-o",
                "extractor.reddit.api=rest",
                "-o",
                "extractor.reddit.browser=firefox",
                "--sleep-request",
                f"{sleep_sec:.1f}" if sleep_sec.is_integer() else f"{sleep_sec:.2f}",
                "-d",
                str(staging_dir),
            ]
            # When incremental archive is active, omit --range because gallery-dl's --range
            # counts skipped/already-archived items too and would stop before reaching older
            # un-downloaded items (e.g. item 26+). Instead, run() counts newly downloaded
            # files live and stops gallery-dl cleanly via SIGINT once effective_max_items
            # new items have been fetched.
            if effective_max_items is not None and not use_archive:
                cmd.extend(["--range", f"1-{effective_max_items}"])
            if media_filter == "images":
                cmd.extend(["--filter", "extension not in ('mp4', 'webm', 'mov', 'mkv', 'm4v')"])
            elif media_filter == "videos":
                cmd.extend(["--filter", "extension in ('mp4', 'webm', 'mov', 'mkv', 'm4v', 'gif')"])
            if use_archive:
                archive_file = self._resolve_archive_file(profile_slug, "gallery-dl")
                cmd.extend(["--download-archive", str(archive_file)])
            if use_cookies:
                cmd.extend(["--cookies", str(self.cookies_path)])
            cmd.extend(["--", clean_url])
            return cmd, use_cookies

        # yt-dlp
        cmd = [
            "yt-dlp",
            "--write-info-json",
            "--no-overwrites",
            "--restrict-filenames",
            "--sleep-requests",
            str(int(round(sleep_sec))) if sleep_sec.is_integer() else f"{sleep_sec:.2f}",
            "--newline",
            "-P",
            str(staging_dir),
            "-o",
            "%(title).120B [%(id)s].%(ext)s",
        ]
        if effective_max_items is not None:
            cmd.extend(["--max-downloads", str(effective_max_items)])
            # When incremental archive is active, omit --playlist-end so yt-dlp skips
            # already-downloaded posts and backfills up to effective_max_items new items.
            if not use_archive:
                cmd.extend(["--playlist-end", str(effective_max_items)])
        if max_filesize_mb is not None and int(max_filesize_mb) > 0:
            cmd.extend(["--max-filesize", f"{int(max_filesize_mb)}M"])
        if use_archive:
            archive_file = self._resolve_archive_file(profile_slug, "yt-dlp")
            cmd.extend(["--download-archive", str(archive_file)])
        if use_cookies:
            cmd.extend(["--cookies", str(self.cookies_path)])
        cmd.extend(["--", clean_url])
        return cmd, use_cookies

    def _fetch_babepedia_html_sync(self, url: str, headers: dict[str, str]) -> tuple[str, str]:
        if self._html_fetcher is not None:
            return self._html_fetcher(url, headers)
        max_bytes = 5 * 1024 * 1024
        if httpx is not None:
            with httpx.Client(timeout=25.0, follow_redirects=True) as client:
                with client.stream("GET", url, headers=headers) as resp:
                    resp.raise_for_status()
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes(65536):
                        total += len(chunk)
                        if total > max_bytes:
                            raise DownloadExecutionError("Babepedia HTML exceeded 5 MB safety limit.", retryable=False)
                        chunks.append(chunk)
                    encoding = resp.encoding or "utf-8"
                    return b"".join(chunks).decode(encoding, errors="replace"), str(resp.url)
        req = UrlRequest(url, headers=headers, method="GET")
        with urlopen(req, timeout=25.0) as resp:  # noqa: S310 - babepedia URL allowlisted
            raw = resp.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise DownloadExecutionError("Babepedia HTML exceeded 5 MB safety limit.", retryable=False)
            return raw.decode("utf-8", errors="replace"), resp.geturl() or url

    def _fetch_babepedia_image_sync(self, url: str, headers: dict[str, str]) -> tuple[bytes, str]:
        if self._image_fetcher is not None:
            return self._image_fetcher(url, headers)
        max_bytes = 25 * 1024 * 1024
        if httpx is not None:
            with httpx.Client(timeout=25.0, follow_redirects=True) as client:
                with client.stream("GET", url, headers=headers) as resp:
                    resp.raise_for_status()
                    ctype = resp.headers.get("content-type", "image/jpeg").split(";")[0].strip().lower()
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes(65536):
                        total += len(chunk)
                        if total > max_bytes:
                            raise ValueError("Image exceeded 25 MB safety limit.")
                        chunks.append(chunk)
                    return b"".join(chunks), ctype
        req = UrlRequest(url, headers=headers, method="GET")
        with urlopen(req, timeout=25.0) as resp:  # noqa: S310 - babepedia image URL allowlisted
            ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip().lower()
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError("Image exceeded 25 MB safety limit.")
            return data, ctype

    def _run_babepedia_native(
        self,
        *,
        job_id: str,
        clean_url: str,
        profile: Any | None = None,
        max_items_override: int | None = None,
        unlimited: bool = False,
        cancel_event: threading.Event | None = None,
        log_callback: Callable[[str, str], None] | None = None,
    ) -> DownloadRunOutcome:
        """
        Native Babepedia gallery downloader: fetches the profile page HTML, extracts all full-resolution
        profile and user-uploaded gallery images, writes each photo + .json metadata sidecar directly
        into /data/_Inbox/<job_id>/ so StagingPipeline deduplicates, thumbnails, and files them cleanly
        into /data/People/<Name>/Babepedia/Photos/.
        """
        log_lines = 0

        def _emit(msg: str, level: str = "INFO") -> None:
            nonlocal log_lines
            log_lines += 1
            if log_callback:
                log_callback(msg, level)

        staging_dir = self.storage.resolve_inbox_job_dir(job_id)
        effective_max_items = self._resolve_effective_max_items(
            profile=profile,
            max_items_override=max_items_override,
            unlimited=unlimited,
        )
        use_archive = bool(getattr(profile, "use_archive", False)) if profile is not None else False
        sleep_sec = float(getattr(profile, "sleep_request_sec", 0.35)) if profile is not None else 0.35
        sleep_sec = max(0.0, min(sleep_sec, 3.0))
        profile_slug = str(getattr(profile, "slug", "babepedia") or "babepedia")

        cookie_hdr = load_cookie_header(self.cookies_path, clean_url)
        used_cookies = bool(cookie_hdr)

        html_headers: dict[str, str] = {
            "User-Agent": BROWSER_HTML_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.babepedia.com/",
        }
        if cookie_hdr:
            html_headers["Cookie"] = cookie_hdr

        limit_note = f", max_items={effective_max_items}" if effective_max_items is not None else ", max_items=unlimited"
        _emit(
            f"[babepedia] Fetching {clean_url} into /data/_Inbox/{staging_dir.name}/ "
            f"(cookies={'enabled' if used_cookies else 'none'}{limit_note}).",
            "INFO",
        )

        archive_file: Path | None = None
        archived_urls: set[str] = set()
        if use_archive:
            archive_file = self._resolve_archive_file(f"{profile_slug}_babepedia", "yt-dlp")
            if archive_file.is_file():
                try:
                    archived_urls = {
                        ln.strip().lower()
                        for ln in archive_file.read_text(encoding="utf-8", errors="replace").splitlines()
                        if ln.strip()
                    }
                except OSError:
                    archived_urls = set()

        try:
            html, final_url = self._fetch_babepedia_html_sync(clean_url, html_headers)
        except DownloadExecutionError:
            raise
        except Exception as exc:
            raise DownloadExecutionError(
                f"Failed to fetch Babepedia page: {exc}",
                retryable=True,
            ) from exc

        if cancel_event is not None and cancel_event.is_set():
            _emit("[babepedia] Cancelled after fetching initial page.", "WARNING")
            raise DownloadCancelledError()

        # Queue entries: (img_url, referer_url, item_title, filename_prefix, origin_source, gallery_date)
        queued_items: list[tuple[str, str, str | None, str | None, str | None, str | None]] = []
        seen_img_urls: set[str] = set()
        unarchived_ready = 0

        def _enqueue_image(
            img_url: str,
            referer: str,
            title_hint: str | None = None,
            prefix: str | None = None,
            origin_source: str | None = None,
            gallery_date: str | None = None,
        ) -> None:
            nonlocal unarchived_ready
            key = img_url.strip().lower()
            if key in seen_img_urls:
                return
            seen_img_urls.add(key)
            queued_items.append((img_url, referer, title_hint, prefix, origin_source, gallery_date))
            if not (use_archive and key in archived_urls):
                unarchived_ready += 1

        def _gallery_id_from_url(gallery_url: str) -> str | None:
            parts = [p for p in urlparse(gallery_url).path.split("/") if p]
            if len(parts) >= 3 and parts[0].lower() == "gallery":
                return re.sub(r"[^A-Za-z0-9_-]+", "", parts[2]) or None
            return None

        def _crawl_gallery_pages(start_url: str, start_html: str | None, referer: str) -> tuple[str | None, int]:
            """Extract images + publication/source credit from a /gallery/<Slug>/<id> page and pagination sub-pages."""
            pages_to_visit: list[tuple[str, str | None]] = [(start_url, start_html)]
            visited_pages: set[str] = set()
            resolved_person: str | None = None
            resolved_source: str | None = None
            resolved_date: str | None = None
            added_from_gallery = 0
            gal_id = _gallery_id_from_url(start_url)
            prefix = f"Gallery_{gal_id}" if gal_id else "Gallery"

            while pages_to_visit and len(visited_pages) < 10:
                if cancel_event is not None and cancel_event.is_set():
                    _emit("[babepedia] Cancelled while crawling sub-gallery.", "WARNING")
                    raise DownloadCancelledError()
                page_url, preloaded_html = pages_to_visit.pop(0)
                page_key = page_url.rstrip("/").lower()
                if page_key in visited_pages:
                    continue
                visited_pages.add(page_key)

                if preloaded_html is not None:
                    p_html, p_final = preloaded_html, page_url
                else:
                    sub_headers = {**html_headers, "Referer": referer}
                    try:
                        p_html, p_final = self._fetch_babepedia_html_sync(page_url, sub_headers)
                    except Exception as exc:
                        _emit(f"[babepedia] Skipped gallery page {page_url}: {exc}", "WARNING")
                        continue

                details = extract_gallery_page_details(p_html, final_url=p_final)
                g_person = details["person_name"]
                g_title = details["gallery_title"]
                g_source = details["gallery_source"]
                g_date = details["gallery_date"]
                g_imgs = details["image_urls"]
                g_next_pages = details["next_pages"]

                if g_person and not resolved_person:
                    resolved_person = g_person
                if g_source and not resolved_source:
                    resolved_source = g_source
                if g_date and not resolved_date:
                    resolved_date = g_date

                before_len = len(queued_items)
                for img_u in g_imgs:
                    _enqueue_image(
                        img_u,
                        p_final or page_url,
                        g_title,
                        prefix,
                        resolved_source or g_source,
                        resolved_date or g_date,
                    )
                added_from_gallery += len(queued_items) - before_len

                for np in g_next_pages:
                    if np.rstrip("/").lower() not in visited_pages:
                        pages_to_visit.append((np, None))

                if effective_max_items is not None and unarchived_ready >= effective_max_items:
                    break

            return resolved_person, added_from_gallery

        display_name: str | None = None
        if is_babepedia_gallery_url(final_url or clean_url):
            g_person, added = _crawl_gallery_pages(final_url or clean_url, html, "https://www.babepedia.com/")
            display_name = g_person
            _emit(
                f"[babepedia] Found {added} gallery image(s) on {final_url or clean_url}.",
                "INFO",
            )
        else:
            display_name, profile_imgs = extract_profile_gallery_urls(html, final_url=final_url)
            for img_u in profile_imgs:
                _enqueue_image(img_u, final_url or clean_url, None, None, None, None)

            # Determine canonical slug to safely filter linked /gallery/<Slug>/<id> pages
            path_parts = [p for p in urlparse(final_url or clean_url).path.split("/") if p]
            expected_slug = path_parts[1] if (len(path_parts) >= 2 and path_parts[0].lower() == "babe") else None
            sub_gallery_urls = extract_profile_gallery_page_urls(html, expected_slug=expected_slug)

            if sub_gallery_urls:
                _emit(
                    f"[babepedia] Found {len(profile_imgs)} profile/user-uploaded photo(s) and "
                    f"{len(sub_gallery_urls)} linked gallery page(s) for {display_name or clean_url}.",
                    "INFO",
                )
                for g_idx, gal_url in enumerate(sub_gallery_urls[:25], start=1):
                    if effective_max_items is not None and unarchived_ready >= effective_max_items:
                        break
                    if cancel_event is not None and cancel_event.is_set():
                        _emit("[babepedia] Cancelled while crawling galleries.", "WARNING")
                        raise DownloadCancelledError()
                    _emit(
                        f"[babepedia] Crawling gallery {g_idx}/{min(len(sub_gallery_urls), 25)}: {gal_url}",
                        "INFO",
                    )
                    g_person, added_cnt = _crawl_gallery_pages(gal_url, None, final_url or clean_url)
                    if g_person and not display_name:
                        display_name = g_person
                    _emit(f"[babepedia] Extracted {added_cnt} image(s) from {gal_url}.", "INFO")
                    if sleep_sec > 0 and g_idx < min(len(sub_gallery_urls), 25):
                        if cancel_event is not None:
                            if cancel_event.wait(timeout=min(sleep_sec, 1.0)):
                                raise DownloadCancelledError()
                        else:
                            time.sleep(min(sleep_sec, 1.0))

        if not queued_items:
            if display_name:
                _emit(f"[babepedia] Profile '{display_name}' had no downloadable gallery images.", "WARNING")
                return DownloadRunOutcome(
                    tool="gallery-dl",
                    staging_dir=staging_dir,
                    exit_code=0,
                    used_cookies=used_cookies,
                    log_lines=log_lines,
                    profile_slug=profile_slug,
                    max_items_applied=effective_max_items,
                    reached_item_limit=False,
                    downloaded_items=0,
                    skipped_archived=0,
                )
            raise DownloadExecutionError(
                "Babepedia page did not contain a recognizable model profile or gallery images.",
                retryable=False,
            )

        _emit(
            f"[babepedia] Queued {len(queued_items)} total image(s) for {display_name or clean_url}.",
            "INFO",
        )

        downloaded = 0
        skipped_archived = 0
        reached_limit = False
        fetch_errors: list[str] = []
        used_filenames: set[str] = set()
        target_cap = effective_max_items if effective_max_items is not None else len(queued_items)

        for idx, (img_url, item_referer, item_title, filename_prefix, item_origin_source, item_gallery_date) in enumerate(queued_items, start=1):
            if cancel_event is not None and cancel_event.is_set():
                _emit("[babepedia] Cancelled by user.", "WARNING")
                raise DownloadCancelledError()

            norm_key = img_url.strip().lower()
            if use_archive and norm_key in archived_urls:
                skipped_archived += 1
                continue

            if effective_max_items is not None and downloaded >= effective_max_items:
                reached_limit = True
                break

            img_headers: dict[str, str] = {
                "User-Agent": BROWSER_HTML_USER_AGENT,
                "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": item_referer or final_url or clean_url,
            }
            if cookie_hdr:
                img_headers["Cookie"] = cookie_hdr

            try:
                data, content_type = self._fetch_babepedia_image_sync(img_url, img_headers)
            except Exception as exc:
                msg = f"Skipped {img_url}: {exc}"
                fetch_errors.append(msg)
                _emit(f"[babepedia] {msg}", "WARNING")
                continue

            if not data or len(data) < 64:
                fetch_errors.append(f"Empty image response for {img_url}")
                continue
            head_probe = data[:32].lstrip().lower()
            if head_probe.startswith((b"<!doctype", b"<html", b"<head")):
                fetch_errors.append(f"Non-image HTML returned for {img_url}")
                _emit(f"[babepedia] Skipped non-image response for {img_url}", "WARNING")
                continue

            raw_name = unquote(urlparse(img_url).path.rsplit("/", 1)[-1]).strip()
            if not raw_name or "." not in raw_name:
                ext = _BABEPEDIA_CONTENT_TYPE_EXT.get(content_type, ".jpg")
                raw_name = f"{display_name or 'Photo'}_{idx:03d}{ext}"
            if filename_prefix:
                raw_name = f"{filename_prefix}_{raw_name}"
            safe_name = sanitize_filename(raw_name) or f"photo_{idx:03d}.jpg"
            stem, dot, suffix = safe_name.rpartition(".")
            if not dot:
                stem = safe_name
                suffix = _BABEPEDIA_CONTENT_TYPE_EXT.get(content_type, ".jpg").lstrip(".")
                safe_name = f"{stem}.{suffix}"
            candidate_name = safe_name
            counter = 2
            while candidate_name.lower() in used_filenames or (staging_dir / candidate_name).exists():
                candidate_name = f"{stem}_{counter}.{suffix}"
                counter += 1
            used_filenames.add(candidate_name.lower())

            dest_file = safe_resolve(staging_dir, candidate_name)
            dest_file.write_bytes(data)

            # Extract gallery folder hint from /galleries/<FolderName>/001.jpg when present
            img_path_parts = [unquote(p) for p in urlparse(img_url).path.split("/") if p]
            gallery_folder_hint: str | None = None
            if len(img_path_parts) >= 3 and img_path_parts[0].lower() == "galleries":
                gallery_folder_hint = img_path_parts[1]

            # Do NOT set Babepedia as the media source: profile photos file under Gallery
            # while sub-galleries carry their true publication/studio credit (e.g. Playboy).
            sidecar: dict[str, Any] = {
                "extractor": "babepedia",
                "category": "babepedia",
                "person_name": display_name,
                "url": img_url,
                "source_url": item_referer or clean_url,
                "filename": candidate_name,
            }
            if item_title:
                sidecar["title"] = item_title
                sidecar["gallery_title"] = item_title
            if item_origin_source:
                sidecar["origin_source"] = item_origin_source
            if gallery_folder_hint:
                sidecar["gallery_folder"] = gallery_folder_hint
            if item_gallery_date:
                sidecar["date"] = item_gallery_date
            Path(f"{dest_file}.json").write_text(json.dumps(sidecar, indent=2), encoding="utf-8")

            if use_archive and archive_file is not None:
                try:
                    with archive_file.open("a", encoding="utf-8") as fh:
                        fh.write(f"{img_url}\n")
                    archived_urls.add(norm_key)
                except OSError:
                    pass

            downloaded += 1
            _emit(f"[babepedia] Downloaded {downloaded}/{target_cap}: {candidate_name}", "INFO")

            if effective_max_items is not None and downloaded >= effective_max_items:
                reached_limit = True
                break

            if sleep_sec > 0 and idx < len(queued_items):
                if cancel_event is not None:
                    if cancel_event.wait(timeout=sleep_sec):
                        _emit("[babepedia] Cancelled by user.", "WARNING")
                        raise DownloadCancelledError()
                else:
                    time.sleep(sleep_sec)

        if downloaded == 0 and skipped_archived == 0 and fetch_errors:
            raise DownloadExecutionError(
                f"Babepedia gallery download failed: {fetch_errors[-1]}",
                retryable=True,
            )

        skip_note = f"; skipped {skipped_archived} already-archived image(s)" if skipped_archived > 0 else ""
        _emit(
            f"[babepedia] Finished cleanly: downloaded {downloaded} image(s){skip_note}.",
            "INFO",
        )
        return DownloadRunOutcome(
            tool="gallery-dl",
            staging_dir=staging_dir,
            exit_code=0,
            used_cookies=used_cookies,
            log_lines=log_lines,
            profile_slug=profile_slug,
            max_items_applied=effective_max_items,
            reached_item_limit=reached_limit,
            downloaded_items=downloaded,
            skipped_archived=skipped_archived,
        )

    def run(
        self,
        *,
        job_id: str,
        url: str,
        tool: ResolvedTool,
        profile: Any | None = None,
        max_items_override: int | None = None,
        unlimited: bool = False,
        cancel_event: threading.Event | None = None,
        log_callback: Callable[[str, str], None] | None = None,
    ) -> DownloadRunOutcome:
        """
        Run gallery-dl, yt-dlp, or native Babepedia downloader strictly inside /data/_Inbox/<job_id>/.
        Streams stdout/stderr lines live to log_callback(message, level).
        Treats yt-dlp exit code 101 ('Maximum download limit reached') as a clean success.
        Terminates the subprocess promptly if cancel_event is triggered while running.
        """
        def _emit(msg: str, level: str = "INFO") -> None:
            if log_callback:
                log_callback(msg, level)

        if cancel_event is not None and cancel_event.is_set():
            _emit("Download cancelled before process launch.", "WARNING")
            raise DownloadCancelledError()

        clean_url, _ = validate_download_url(url)
        if is_babepedia_profile_url(clean_url):
            return self._run_babepedia_native(
                job_id=job_id,
                clean_url=clean_url,
                profile=profile,
                max_items_override=max_items_override,
                unlimited=unlimited,
                cancel_event=cancel_event,
                log_callback=log_callback,
            )

        binary = shutil.which(tool)
        if binary is None:
            raise DownloadExecutionError(
                f"Required downloader binary '{tool}' is not installed in PATH.",
                retryable=False,
            )

        staging_dir = self.storage.resolve_inbox_job_dir(job_id)
        cmd, used_cookies = self.build_command(
            tool=tool,
            url=url,
            staging_dir=staging_dir,
            profile=profile,
            max_items_override=max_items_override,
            unlimited=unlimited,
        )
        cmd[0] = binary

        effective_max_items = self._resolve_effective_max_items(
            profile=profile,
            max_items_override=max_items_override,
            unlimited=unlimited,
        )
        use_archive = bool(getattr(profile, "use_archive", False)) if profile is not None else False
        enforce_live_backfill_cap = (
            tool == "gallery-dl" and use_archive and effective_max_items is not None
        )
        profile_slug = str(getattr(profile, "slug", "default")) if profile is not None else None
        limit_note = (
            f", max_new_items={effective_max_items}"
            if (effective_max_items is not None and use_archive)
            else (
                f", max_items={effective_max_items}"
                if effective_max_items is not None
                else ", max_items=unlimited"
            )
        )
        profile_note = f", profile={profile_slug}" if profile_slug else ""
        archive_note = ", archive=enabled" if use_archive else ""
        _emit(
            f"Starting {tool} into /data/_Inbox/{staging_dir.name}/ "
            f"(cookies={'enabled' if used_cookies else 'none'}, metadata=enabled{archive_note}{profile_note}{limit_note}).",
            "INFO",
        )

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            shell=False,
        )

        done_event = threading.Event()
        watcher: threading.Thread | None = None
        if cancel_event is not None:
            def _watch_cancellation() -> None:
                while not done_event.is_set():
                    if cancel_event.wait(timeout=0.1):
                        if not done_event.is_set():
                            try:
                                if proc.poll() is None:
                                    proc.terminate()
                                    try:
                                        proc.wait(timeout=3.0)
                                    except subprocess.TimeoutExpired:
                                        if proc.poll() is None:
                                            proc.kill()
                            except OSError:
                                pass
                        return

            watcher = threading.Thread(
                target=_watch_cancellation,
                name=f"centerfold-cancel-{job_id[:12]}",
                daemon=True,
            )
            watcher.start()

        def _graceful_stop_for_limit(last_downloaded: Path | None) -> None:
            # Give gallery-dl's per-file postprocessor (--write-metadata + archive.add)
            # a short window to finish writing the Nth item's sidecar before sending SIGINT.
            if last_downloaded is not None and last_downloaded.is_file():
                sidecar = Path(f"{last_downloaded}.json")
                deadline = time.monotonic() + 0.6
                while time.monotonic() < deadline and not sidecar.is_file():
                    time.sleep(0.05)
                # Brief extra beat so archive.add() completes after sidecar write
                time.sleep(0.05)

            if proc.poll() is not None:
                return
            try:
                if hasattr(signal, "SIGINT") and hasattr(proc, "send_signal"):
                    proc.send_signal(signal.SIGINT)
                else:
                    proc.terminate()
            except OSError:
                return
            try:
                proc.wait(timeout=8.0)
                return
            except subprocess.TimeoutExpired:
                pass
            try:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=3.0)
            except (OSError, subprocess.TimeoutExpired):
                if proc.poll() is None:
                    try:
                        proc.kill()
                    except OSError:
                        pass

        line_count = 0
        emitted_log_count = 0
        tail_errors: list[str] = []
        downloaded_paths: set[str] = set()
        skipped_archived = 0
        logged_skips = 0
        limit_stop_triggered = False

        try:
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                line_count += 1

                suppress_log = False
                last_dl_path: Path | None = None
                if tool == "gallery-dl":
                    kind, dl_path = _classify_gallery_dl_line(line, staging_dir)
                    if kind == "skipped":
                        skipped_archived += 1
                        logged_skips += 1
                        if logged_skips > 10:
                            suppress_log = True
                    elif kind == "downloaded" and dl_path is not None:
                        downloaded_paths.add(str(dl_path))
                        last_dl_path = dl_path
                else:
                    if "has already been recorded in the archive" in line.lower():
                        skipped_archived += 1
                        logged_skips += 1
                        if logged_skips > 10:
                            suppress_log = True

                level = "ERROR" if ("error:" in line.lower() or "traceback" in line.lower()) else "INFO"
                if "warning:" in line.lower():
                    level = "WARNING"
                if level == "ERROR":
                    tail_errors.append(line)

                if not suppress_log and emitted_log_count < 400:
                    emitted_log_count += 1
                    _emit(f"[{tool}] {line}", level)

                if (
                    enforce_live_backfill_cap
                    and effective_max_items is not None
                    and len(downloaded_paths) >= effective_max_items
                ):
                    limit_stop_triggered = True
                    _graceful_stop_for_limit(last_dl_path)
                    break

            exit_code = proc.wait(timeout=self.timeout_sec)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            proc.wait(timeout=10)
            raise DownloadExecutionError(
                f"{tool} timed out after {self.timeout_sec}s.",
                retryable=True,
            ) from exc
        finally:
            done_event.set()
            if proc.stdout is not None and hasattr(proc.stdout, "close"):
                try:
                    proc.stdout.close()
                except Exception:
                    pass
            if watcher is not None:
                watcher.join(timeout=1.0)

        if cancel_event is not None and cancel_event.is_set():
            _emit(f"{tool} terminated after user cancellation.", "WARNING")
            raise DownloadCancelledError()

        # yt-dlp returns exit code 101 cleanly when --max-downloads limit is reached;
        # gallery-dl backfill stops cleanly via SIGINT once effective_max_items new files finish.
        reached_limit = (
            (tool == "yt-dlp" and exit_code == 101 and effective_max_items is not None)
            or limit_stop_triggered
        )
        if exit_code != 0 and not reached_limit:
            err_hint = tail_errors[-1] if tail_errors else f"exited with status {exit_code}"
            raise DownloadExecutionError(
                f"{tool} failed (code {exit_code}): {err_hint}",
                retryable=True,
                exit_code=exit_code,
            )

        skip_note = (
            f"; skipped {skipped_archived} already-archived item(s)"
            if skipped_archived > 0
            else ""
        )
        if limit_stop_triggered:
            _emit(
                f"{tool} stopped cleanly after downloading {len(downloaded_paths)} new item(s) "
                f"(backfill limit={effective_max_items}{skip_note}).",
                "INFO",
            )
        elif reached_limit:
            _emit(
                f"{tool} stopped cleanly after reaching max_items={effective_max_items} "
                f"(exit code 101{skip_note}).",
                "INFO",
            )
        else:
            _emit(f"{tool} finished cleanly (exit code 0{skip_note}).", "INFO")

        return DownloadRunOutcome(
            tool=tool,
            staging_dir=staging_dir,
            exit_code=exit_code,
            used_cookies=used_cookies,
            log_lines=line_count,
            profile_slug=profile_slug,
            max_items_applied=effective_max_items,
            reached_item_limit=reached_limit,
            downloaded_items=len(downloaded_paths),
            skipped_archived=skipped_archived,
        )
