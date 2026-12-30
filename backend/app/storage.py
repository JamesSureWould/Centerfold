"""Strict filesystem layout manager, path confinement, and atomic staging moves."""

from __future__ import annotations

import hashlib
import mimetypes
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Literal

MediaKind = Literal["image", "video", "gif"]

IMAGE_EXTENSIONS = frozenset({
    ".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp", ".tif", ".tiff", ".heic", ".heif",
})
VIDEO_EXTENSIONS = frozenset({
    ".mp4", ".webm", ".mkv", ".mov", ".m4v", ".avi", ".wmv", ".flv", ".mpeg", ".mpg",
})
GIF_EXTENSIONS = frozenset({".gif"})

_INVALID_SEGMENT_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WHITESPACE_RUN = re.compile(r"\s+")
_RESERVED_NAMES = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})


class PathConfinementError(ValueError):
    """Raised when a candidate path attempts to escape its permitted root directory."""


def sanitize_path_segment(value: str, fallback: str = "Unknown") -> str:
    """Clean a single directory or filename segment so it is safe on POSIX and SMB/Windows hosts."""
    cleaned = _INVALID_SEGMENT_CHARS.sub(" ", value or "")
    cleaned = cleaned.replace("..", " ")
    cleaned = _WHITESPACE_RUN.sub(" ", cleaned).strip(" .")
    if not cleaned or cleaned.upper() in _RESERVED_NAMES:
        return fallback
    return cleaned[:160]


def sanitize_filename(filename: str, fallback_stem: str = "media") -> str:
    """Sanitize a filename while preserving a clean lowercase extension."""
    raw_path = Path(filename or "")
    ext = raw_path.suffix.lower()
    if ext and not re.fullmatch(r"\.[a-z0-9]{1,10}", ext):
        ext = ""
    stem = sanitize_path_segment(raw_path.stem, fallback=fallback_stem)
    return f"{stem}{ext}"


def safe_resolve(base_dir: Path, *parts: str) -> Path:
    """Resolve parts under base_dir and strictly enforce directory confinement."""
    base_resolved = base_dir.resolve()
    candidate = base_resolved
    for part in parts:
        candidate = candidate / part
    resolved = candidate.resolve()
    if resolved != base_resolved and not resolved.is_relative_to(base_resolved):
        raise PathConfinementError(
            f"Resolved path '{resolved}' escapes base directory '{base_resolved}'."
        )
    return resolved


def classify_media_kind(filename: str, mime_type: str | None = None) -> MediaKind:
    """Determine whether a file belongs to images, videos, or GIFs."""
    ext = Path(filename).suffix.lower()
    if ext in GIF_EXTENSIONS:
        return "gif"
    if ext in VIDEO_EXTENSIONS:
        return "video"
    if ext in IMAGE_EXTENSIONS:
        return "image"

    guessed = mime_type or mimetypes.guess_type(filename)[0] or ""
    if guessed == "image/gif":
        return "gif"
    if guessed.startswith("video/"):
        return "video"
    return "image"


class StorageManager:
    """Owns /config and /media directory invariants and atomic media placement."""

    def __init__(self, config_dir: Path, media_dir: Path, default_sources_yaml: Path | None = None) -> None:
        self.config_dir = config_dir.resolve()
        self.media_dir = media_dir.resolve()
        self.default_sources_yaml = (
            default_sources_yaml
            if default_sources_yaml is not None
            else Path(__file__).resolve().parent / "defaults" / "sources.yaml"
        )

    @property
    def people_dir(self) -> Path:
        return self.media_dir / "People"

    @property
    def artists_dir(self) -> Path:
        return self.media_dir / "Artists"

    @property
    def unsorted_dir(self) -> Path:
        return self.media_dir / "_Unsorted"

    @property
    def inbox_dir(self) -> Path:
        return self.media_dir / "_Inbox"

    @property
    def cache_dir(self) -> Path:
        return self.config_dir / "cache"

    @property
    def thumbnails_dir(self) -> Path:
        return self.cache_dir / "thumbnails"

    @property
    def previews_dir(self) -> Path:
        return self.cache_dir / "previews"

    @property
    def providers_cache_dir(self) -> Path:
        return self.cache_dir / "providers"

    @property
    def logs_dir(self) -> Path:
        return self.config_dir / "logs"

    @property
    def sources_yaml_path(self) -> Path:
        return self.config_dir / "sources.yaml"

    def bootstrap(self) -> dict[str, str]:
        """Create all required /config and /media directories and seed default sources.yaml."""
        dirs = [
            self.config_dir,
            self.cache_dir,
            self.thumbnails_dir,
            self.previews_dir,
            self.providers_cache_dir,
            self.logs_dir,
            self.media_dir,
            self.people_dir,
            self.artists_dir,
            self.unsorted_dir,
            self.inbox_dir,
        ]
        for directory in dirs:
            directory.mkdir(parents=True, exist_ok=True)

        if not self.sources_yaml_path.exists() and self.default_sources_yaml.exists():
            shutil.copy2(self.default_sources_yaml, self.sources_yaml_path)

        return {
            "config_dir": str(self.config_dir),
            "media_dir": str(self.media_dir),
            "people_dir": str(self.people_dir),
            "artists_dir": str(self.artists_dir),
            "unsorted_dir": str(self.unsorted_dir),
            "inbox_dir": str(self.inbox_dir),
            "sources_yaml": str(self.sources_yaml_path),
            "thumbnails_dir": str(self.thumbnails_dir),
            "previews_dir": str(self.previews_dir),
            "providers_cache_dir": str(self.providers_cache_dir),
        }

    def resolve_inbox_job_dir(self, job_id: str) -> Path:
        """Return the confined staging directory /media/_Inbox/<job_id>/."""
        safe_job_id = sanitize_path_segment(job_id, fallback="job")
        job_dir = safe_resolve(self.inbox_dir, safe_job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        return job_dir

    def resolve_destination_path(
        self,
        *,
        person_name: str | None,
        source_name: str | None,
        filename: str,
        media_kind: MediaKind | None = None,
    ) -> Path:
        """
        Compute the strict /media destination path according to Centerfold invariants:
          - Identified person + known source:
              /media/People/<Person Name>/<Source Name>/<filename>
          - Identified person + default/unknown source (image):
              /media/People/<Person Name>/Gallery/Photos/<filename>
          - Identified person + default/unknown source (video/GIF):
              /media/People/<Person Name>/Gallery/Clips/<filename>
          - Unattributed media:
              /media/_Unsorted/<filename>
        """
        safe_file = sanitize_filename(filename)
        kind = media_kind or classify_media_kind(safe_file)

        if person_name and person_name.strip():
            safe_person = sanitize_path_segment(person_name, fallback="Unknown Person")
            cleaned_source = (source_name or "").strip()
            if cleaned_source and cleaned_source.lower() not in ("_general", "gallery"):
                safe_source = sanitize_path_segment(cleaned_source, fallback="Gallery")
                return safe_resolve(self.people_dir, safe_person, safe_source, safe_file)
            gallery_leaf = "Photos" if kind == "image" else "Clips"
            return safe_resolve(self.people_dir, safe_person, "Gallery", gallery_leaf, safe_file)

        return safe_resolve(self.unsorted_dir, safe_file)

    def relative_media_path(self, absolute_path: Path) -> str:
        """Convert a confined path under /media into a clean POSIX relative path."""
        resolved = absolute_path.resolve()
        if not resolved.is_relative_to(self.media_dir):
            raise PathConfinementError(f"Path '{resolved}' is outside media root '{self.media_dir}'.")
        return resolved.relative_to(self.media_dir).as_posix()

    def deduplicate_target_path(self, target_path: Path) -> Path:
        """If target_path already exists on disk, append a clean numeric suffix before moving."""
        if not target_path.exists():
            return target_path
        stem = target_path.stem
        suffix = target_path.suffix
        parent = target_path.parent
        counter = 2
        while True:
            candidate = parent / f"{stem} ({counter}){suffix}"
            if not candidate.exists():
                return candidate
            counter += 1

    def atomic_move(self, src_path: Path, dst_path: Path, *, allow_rename_on_collision: bool = True) -> Path:
        """
        Atomically move a staged file into its final library location.
        Handles both same-filesystem os.replace and cross-device temp-copy + fsync + os.replace.
        """
        src_resolved = src_path.resolve()
        dst_resolved = dst_path.resolve()
        if not dst_resolved.is_relative_to(self.media_dir):
            raise PathConfinementError(f"Destination '{dst_resolved}' escapes media root '{self.media_dir}'.")

        dst_resolved.parent.mkdir(parents=True, exist_ok=True)
        final_dst = self.deduplicate_target_path(dst_resolved) if allow_rename_on_collision else dst_resolved

        try:
            os.replace(src_resolved, final_dst)
            return final_dst
        except OSError:
            # Cross-device fallback: write to sibling temp file, fsync, atomic rename, remove source.
            fd, tmp_name = tempfile.mkstemp(prefix=".cf_stage_", dir=str(final_dst.parent))
            os.close(fd)
            tmp_path = Path(tmp_name)
            try:
                shutil.copy2(src_resolved, tmp_path)
                with open(tmp_path, "rb") as handle:
                    os.fsync(handle.fileno())
                os.chmod(tmp_path, 0o664)
                os.replace(tmp_path, final_dst)
                src_resolved.unlink(missing_ok=True)
                return final_dst
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise

    @staticmethod
    def compute_sha256(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
        """Stream-hash a file in 1 MiB chunks to detect exact duplicates without loading into RAM."""
        digest = hashlib.sha256()
        with open(file_path, "rb") as handle:
            while chunk := handle.read(chunk_size):
                digest.update(chunk)
        return digest.hexdigest()
