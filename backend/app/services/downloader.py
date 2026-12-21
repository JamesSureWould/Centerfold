"""Smart download tool routing (gallery-dl / yt-dlp) and safe subprocess execution into /data/_Inbox/<job_id>/."""

from __future__ import annotations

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
from urllib.parse import urlparse

from app.storage import StorageManager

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
    """Executes gallery-dl or yt-dlp safely into /data/_Inbox/<job_id>/ with metadata sidecars enabled."""

    def __init__(
        self,
        *,
        storage: StorageManager,
        cookies_path: Path,
        archives_dir: Path | None = None,
        timeout_sec: int = 1800,
    ) -> None:
        self.storage = storage
        self.cookies_path = cookies_path.resolve()
        self.archives_dir = (archives_dir or (storage.cache_dir / "archives")).resolve()
        self.timeout_sec = max(30, int(timeout_sec))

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
        Run gallery-dl or yt-dlp strictly inside /data/_Inbox/<job_id>/.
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
