"""Local library scanner walking /media/People/, /media/Artists/, and /media/_Unsorted/ while skipping /media/_Inbox/."""

from __future__ import annotations

import logging
import mimetypes
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.db.repositories import JobRepository, MediaRepository, PeopleRepository
from app.services.media_processor import MediaProcessor
from app.storage import (
    GIF_EXTENSIONS,
    IMAGE_EXTENSIONS,
    StorageManager,
    VIDEO_EXTENSIONS,
    classify_media_kind,
)

logger = logging.getLogger("centerfold.scanner")

SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS | GIF_EXTENSIONS


@dataclass(slots=True)
class ScanSummary:
    scanned_files: int = 0
    inserted: int = 0
    updated: int = 0
    moved: int = 0
    skipped_unchanged: int = 0
    duplicates_skipped: int = 0
    pruned_missing: int = 0
    people_created: int = 0
    thumbnails_generated: int = 0
    previews_generated: int = 0
    errors: int = 0

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


@dataclass(slots=True)
class ParsedMediaLocation:
    library_section: str  # 'people' | 'artists' | 'unsorted'
    person_name: str | None = None
    artist_name: str | None = None
    source_name: str | None = None


class LibraryScanner:
    """
    Walks /media/People/, /media/Artists/, and /media/_Unsorted/ (explicitly skipping /media/_Inbox/).
    Auto-creates Person records and Sources, computes SHA-256 hashes, extracts dimensions/duration,
    and caches WebP thumbnails and looping hover previews under /config/cache/.
    """

    def __init__(
        self,
        *,
        storage: StorageManager,
        people_repo: PeopleRepository,
        media_repo: MediaRepository,
        jobs_repo: JobRepository,
        processor: MediaProcessor,
    ) -> None:
        self.storage = storage
        self.people_repo = people_repo
        self.media_repo = media_repo
        self.jobs_repo = jobs_repo
        self.processor = processor

    def _log(self, job_id: str | None, message: str, level: str = "INFO") -> None:
        logger.log(getattr(logging, level, logging.INFO), message)
        if job_id:
            self.jobs_repo.append_log(job_id, message, level=level)

    @staticmethod
    def _is_hidden_or_temp(path: Path) -> bool:
        name = path.name
        if name.startswith(".") or name.startswith("_cf_stage"):
            return True
        if name.lower().endswith((".part", ".tmp", ".crdownload", ".ytdl")):
            return True
        return False

    def _discover_candidate_files(self) -> list[Path]:
        """Collect all supported media files from People/, Artists/, and _Unsorted/, strictly skipping _Inbox/."""
        inbox_resolved = self.storage.inbox_dir.resolve()
        scan_roots = [
            self.storage.people_dir,
            self.storage.artists_dir,
            self.storage.unsorted_dir,
        ]
        discovered: list[Path] = []

        for root in scan_roots:
            if not root.exists():
                continue
            for dirpath, dirnames, filenames in os.walk(root):
                current_dir = Path(dirpath).resolve()
                # Defense-in-depth: never descend into /media/_Inbox/ or hidden directories
                if current_dir == inbox_resolved or current_dir.is_relative_to(inbox_resolved):
                    dirnames.clear()
                    continue
                dirnames[:] = sorted(
                    d for d in dirnames
                    if not d.startswith(".") and (current_dir / d).resolve() != inbox_resolved
                )
                for filename in sorted(filenames):
                    candidate = current_dir / filename
                    if self._is_hidden_or_temp(candidate):
                        continue
                    if candidate.suffix.lower() not in SUPPORTED_EXTENSIONS:
                        continue
                    discovered.append(candidate)

        return discovered

    def parse_location(self, relative_path: str) -> ParsedMediaLocation | None:
        """
        Interpret a /media-relative POSIX path according to Centerfold's strict layout:
          - People/<Person>/<Source>/...             -> person=<Person>, source=<Source>
          - People/<Person>/Gallery/Photos/...       -> person=<Person>, source="Gallery"
          - People/<Person>/Gallery/Clips/...        -> person=<Person>, source="Gallery"
          - People/<Person>/_General/... (legacy)    -> person=<Person>, source="Gallery"
          - People/<Person>/<file>                   -> person=<Person>, source="Gallery"
          - Artists/<Artist>/...                     -> section='artists', artist=<Artist>
          - _Unsorted/...                            -> section='unsorted'
          - _Inbox/...                               -> None (always skipped)
        """
        parts = [p for p in relative_path.split("/") if p]
        if len(parts) < 2:
            return None

        top = parts[0]
        if top == "_Inbox":
            return None

        if top == "People":
            # Need at least People/<Person Name>/<filename>
            if len(parts) < 3:
                return None
            person_name = parts[1].strip()
            if not person_name:
                return None
            if len(parts) == 3:
                # File sitting directly inside People/<Person Name>/
                return ParsedMediaLocation(
                    library_section="people",
                    person_name=person_name,
                    source_name="Gallery",
                )
            subfolder = parts[2].strip()
            if subfolder.lower() in ("gallery", "_general"):
                return ParsedMediaLocation(
                    library_section="people",
                    person_name=person_name,
                    source_name="Gallery",
                )
            return ParsedMediaLocation(
                library_section="people",
                person_name=person_name,
                source_name=subfolder or "Gallery",
            )

        if top == "Artists":
            if len(parts) >= 3:
                artist_name = parts[1].strip()
                source_name = parts[2].strip() if len(parts) >= 4 else None
                return ParsedMediaLocation(
                    library_section="artists",
                    artist_name=artist_name or None,
                    source_name=source_name,
                )
            return ParsedMediaLocation(library_section="artists", artist_name=None, source_name=None)

        if top == "_Unsorted":
            return ParsedMediaLocation(library_section="unsorted")

        return None

    def scan(
        self,
        *,
        job_id: str | None = None,
        prune_missing: bool = True,
        force_thumbnails: bool = False,
    ) -> dict[str, Any]:
        """Run a full incremental scan across /media/People, /media/Artists, and /media/_Unsorted."""
        summary = ScanSummary()

        # First ensure any empty /data/People/<Name>/ folders still auto-create Person records
        if self.storage.people_dir.exists():
            for child in sorted(self.storage.people_dir.iterdir()):
                if child.is_dir() and not child.name.startswith("."):
                    _, created = self.people_repo.get_or_create_by_name(child.name)
                    if created:
                        summary.people_created += 1
                        self._log(job_id, f"Auto-created subject '{child.name}' from /data/People/")

        candidates = self._discover_candidate_files()
        total = len(candidates)

        if job_id:
            self.jobs_repo.mark_running(job_id, total=total)
        self._log(
            job_id,
            f"Scanning /data (People, Artists, _Unsorted; skipping _Inbox) — {total} media file(s) found.",
        )

        seen_paths: set[str] = set()

        for idx, file_path in enumerate(candidates, start=1):
            try:
                rel_path = self.storage.relative_media_path(file_path)
                parsed = self.parse_location(rel_path)
                if parsed is None:
                    continue

                seen_paths.add(rel_path)
                summary.scanned_files += 1

                stat = file_path.stat()
                file_size = int(stat.st_size)
                file_mtime = float(stat.st_mtime)
                media_kind = classify_media_kind(file_path.name)
                mime_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"

                # Resolve person & source records
                person_id: int | None = None
                if parsed.person_name:
                    person_id, created_person = self.people_repo.get_or_create_by_name(parsed.person_name)
                    if created_person:
                        summary.people_created += 1
                        self._log(job_id, f"Auto-created subject '{parsed.person_name}'")

                source_id: int | None = None
                if parsed.source_name:
                    source_id = self.media_repo.get_or_create_source(parsed.source_name)

                # Incremental fast-path: unchanged path + size + mtime + existing thumbnail cache
                existing_by_path = self.media_repo.get_by_relative_path(rel_path)
                if (
                    existing_by_path is not None
                    and not force_thumbnails
                    and int(existing_by_path["file_size"]) == file_size
                    and abs(float(existing_by_path["file_mtime"]) - file_mtime) < 0.01
                    and existing_by_path["person_id"] == person_id
                    and existing_by_path["source_id"] == source_id
                ):
                    thumb_rel = existing_by_path.get("thumb_rel_path")
                    thumb_ok = bool(thumb_rel and (self.storage.cache_dir / thumb_rel).is_file())
                    preview_rel = existing_by_path.get("preview_rel_path")
                    preview_ok = media_kind == "image" or bool(
                        preview_rel and (self.storage.cache_dir / preview_rel).is_file()
                    )
                    if thumb_ok and preview_ok:
                        summary.skipped_unchanged += 1
                        if job_id:
                            self.jobs_repo.update_progress(job_id, idx, total)
                        continue

                sha256 = self.storage.compute_sha256(file_path)

                # Duplicate SHA-256 detection when another live file already holds this hash
                existing_by_sha = self.media_repo.get_by_sha256(sha256)
                if existing_by_sha is not None and existing_by_sha["relative_path"] != rel_path:
                    existing_abs = self.storage.media_dir / str(existing_by_sha["relative_path"])
                    if existing_abs.is_file():
                        summary.duplicates_skipped += 1
                        self._log(
                            job_id,
                            f"Duplicate SHA-256 skipped: '{rel_path}' matches existing '{existing_by_sha['relative_path']}'.",
                            level="WARNING",
                        )
                        if job_id:
                            self.jobs_repo.update_progress(job_id, idx, total)
                        continue

                probe = self.processor.probe(file_path, media_kind)
                derivatives = self.processor.ensure_derivatives(
                    file_path=file_path,
                    sha256=sha256,
                    media_kind=media_kind,
                    probe=probe,
                    force=force_thumbnails,
                )

                if derivatives.thumb_rel_path:
                    summary.thumbnails_generated += 1
                if derivatives.preview_rel_path:
                    summary.previews_generated += 1

                media_id, action = self.media_repo.upsert_scanned_media(
                    library_section=parsed.library_section,
                    person_id=person_id,
                    artist_name=parsed.artist_name,
                    source_id=source_id,
                    media_type=media_kind,
                    relative_path=rel_path,
                    filename=file_path.name,
                    sha256=sha256,
                    file_size=file_size,
                    file_mtime=file_mtime,
                    mime_type=mime_type,
                    width=probe.width,
                    height=probe.height,
                    duration_sec=probe.duration_sec,
                    fps=probe.fps,
                    captured_date=probe.captured_date,
                    phash=probe.phash,
                    thumb_rel_path=derivatives.thumb_rel_path,
                    preview_rel_path=derivatives.preview_rel_path,
                )

                if person_id is not None:
                    self.people_repo.set_avatar_if_missing(person_id, media_id)

                if action == "inserted":
                    summary.inserted += 1
                elif action == "moved":
                    summary.moved += 1
                else:
                    summary.updated += 1

                self._log(
                    job_id,
                    f"[{action.upper()}] {rel_path} ({media_kind}, {probe.width or '?'}x{probe.height or '?'}, sha256={sha256[:10]})",
                )
            except Exception as exc:
                summary.errors += 1
                self._log(job_id, f"Error scanning '{file_path.name}': {exc}", level="ERROR")
            finally:
                if job_id:
                    self.jobs_repo.update_progress(job_id, idx, total)

        if prune_missing:
            pruned = self.media_repo.prune_missing_paths(seen_paths)
            summary.pruned_missing = pruned
            if pruned:
                self._log(job_id, f"Pruned {pruned} missing media record(s) no longer present on disk.")

        result_dict = summary.to_dict()
        self._log(
            job_id,
            (
                f"Scan complete: {summary.inserted} inserted, {summary.updated} updated, "
                f"{summary.moved} moved, {summary.skipped_unchanged} unchanged, "
                f"{summary.duplicates_skipped} duplicates skipped, {summary.errors} errors."
            ),
        )
        return result_dict
