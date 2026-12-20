"""Smart download tool routing (gallery-dl / yt-dlp) and safe subprocess execution into /media/_Inbox/<job_id>/."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal
from urllib.parse import urlparse

from app.storage import StorageManager

logger = logging.getLogger("centerfold.downloader")

ToolChoice = Literal["auto", "gallery-dl", "yt-dlp"]
ResolvedTool = Literal["gallery-dl", "yt-dlp"]

_VIDEO_HOSTS = frozenset({
    "youtube.com",
    "youtu.be",
    "vimeo.com",
    "tiktok.com",
    "redgifs.com",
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


class InvalidDownloadUrlError(ValueError):
    """Raised when a submitted download URL fails strict scheme or safety validation."""


class DownloadExecutionError(RuntimeError):
    """Raised when gallery-dl or yt-dlp exits with a non-zero status or times out."""

    def __init__(self, message: str, *, retryable: bool = True, exit_code: int | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.exit_code = exit_code


def validate_download_url(raw_url: str) -> tuple[str, str]:
    """
    Validate a download URL strictly:
      - Must be http:// or https://
      - Must have a non-empty hostname without whitespace or control chars
      - Must not start with '-' (prevents CLI flag injection)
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
    if not host or "." not in host and host != "localhost":
        raise InvalidDownloadUrlError(f"Download URL has an invalid hostname: '{cleaned[:80]}'.")

    return cleaned, host


def _host_in_set(host: str, domains: frozenset[str]) -> bool:
    return any(host == d or host.endswith(f".{d}") for d in domains)


def detect_tool(url: str, preferred: ToolChoice = "auto") -> ResolvedTool:
    """
    Route URLs cleanly between gallery-dl (images/galleries/social posts) and yt-dlp (video platforms/clips).
    Honors explicit user overrides ('gallery-dl' or 'yt-dlp').
    """
    if preferred == "gallery-dl":
        return "gallery-dl"
    if preferred == "yt-dlp":
        return "yt-dlp"

    clean_url, host = validate_download_url(url)
    parsed = urlparse(clean_url)
    path_and_query = f"{parsed.path}?{parsed.query}" if parsed.query else parsed.path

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


class DownloadRunner:
    """Executes gallery-dl or yt-dlp safely into /media/_Inbox/<job_id>/ with metadata sidecars enabled."""

    def __init__(
        self,
        *,
        storage: StorageManager,
        cookies_path: Path,
        timeout_sec: int = 1800,
    ) -> None:
        self.storage = storage
        self.cookies_path = cookies_path.resolve()
        self.timeout_sec = max(30, int(timeout_sec))

    def has_cookies(self) -> bool:
        return self.cookies_path.is_file() and self.cookies_path.stat().st_size > 0

    def build_command(
        self,
        *,
        tool: ResolvedTool,
        url: str,
        staging_dir: Path,
    ) -> tuple[list[str], bool]:
        """
        Construct the exact argv list for subprocess execution (shell=False, '--' before URL).
        Automatically attaches --cookies /config/cookies.txt when present.
        """
        clean_url, _ = validate_download_url(url)
        use_cookies = self.has_cookies()

        if tool == "gallery-dl":
            cmd = [
                "gallery-dl",
                "--write-metadata",
                "--no-mtime",
                "--sleep-request",
                "1.0",
                "-d",
                str(staging_dir),
            ]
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
            "1",
            "--newline",
            "-P",
            str(staging_dir),
            "-o",
            "%(title).120B [%(id)s].%(ext)s",
        ]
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
        log_callback: Callable[[str, str], None] | None = None,
    ) -> DownloadRunOutcome:
        """
        Run gallery-dl or yt-dlp strictly inside /media/_Inbox/<job_id>/.
        Streams stdout/stderr lines live to log_callback(message, level).
        """
        def _emit(msg: str, level: str = "INFO") -> None:
            if log_callback:
                log_callback(msg, level)

        binary = shutil.which(tool)
        if binary is None:
            raise DownloadExecutionError(
                f"Required downloader binary '{tool}' is not installed in PATH.",
                retryable=False,
            )

        staging_dir = self.storage.resolve_inbox_job_dir(job_id)
        cmd, used_cookies = self.build_command(tool=tool, url=url, staging_dir=staging_dir)
        cmd[0] = binary

        _emit(
            f"Starting {tool} into /media/_Inbox/{staging_dir.name}/ "
            f"(cookies={'enabled' if used_cookies else 'none'}, metadata=enabled).",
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

        line_count = 0
        tail_errors: list[str] = []
        try:
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                line_count += 1
                level = "ERROR" if ("error:" in line.lower() or "traceback" in line.lower()) else "INFO"
                if "warning:" in line.lower():
                    level = "WARNING"
                if level == "ERROR":
                    tail_errors.append(line)
                # Keep logs bounded and responsive
                if line_count <= 400:
                    _emit(f"[{tool}] {line}", level)

            exit_code = proc.wait(timeout=self.timeout_sec)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            proc.wait(timeout=10)
            raise DownloadExecutionError(
                f"{tool} timed out after {self.timeout_sec}s.",
                retryable=True,
            ) from exc

        if exit_code != 0:
            err_hint = tail_errors[-1] if tail_errors else f"exited with status {exit_code}"
            raise DownloadExecutionError(
                f"{tool} failed (code {exit_code}): {err_hint}",
                retryable=True,
                exit_code=exit_code,
            )

        _emit(f"{tool} finished cleanly (exit code 0).", "INFO")
        return DownloadRunOutcome(
            tool=tool,
            staging_dir=staging_dir,
            exit_code=exit_code,
            used_cookies=used_cookies,
            log_lines=line_count,
        )
