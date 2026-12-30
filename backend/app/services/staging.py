"""Post-download staging, sidecar parsing, multi-stage classification, deduplication, and atomic move pipeline."""

from __future__ import annotations

import json
import logging
import mimetypes
import os
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from app.classifier import ClassificationInput, ClassificationPipeline
from app.classifier.stage1_rules import build_clean_filename
from app.db.repositories import JobRepository, MediaRepository, PeopleRepository
from app.services.media_processor import MediaProcessor, normalize_original_date
from app.storage import (
    GIF_EXTENSIONS,
    IMAGE_EXTENSIONS,
    StorageManager,
    VIDEO_EXTENSIONS,
    classify_media_kind,
)

logger = logging.getLogger("centerfold.staging")

SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS | GIF_EXTENSIONS


@dataclass(slots=True)
class StagingSummary:
    staged_files: int = 0
    imported: int = 0
    duplicates_skipped: int = 0
    thumbnails_generated: int = 0
    previews_generated: int = 0
    people_created: int = 0
    errors: int = 0
    inbox_cleaned: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_sidecar_metadata(media_path: Path) -> dict[str, Any]:
    """
    Read gallery-dl (--write-metadata) or yt-dlp (--write-info-json) JSON sidecars
    associated with a staged media file.
    Checks in priority order:
      1. <file>.json           (gallery-dl default: photo.jpg.json)
      2. <stem>.info.json      (yt-dlp default: video.info.json)
      3. <stem>.json           (alternate extractor convention)
      4. <parent>/info.json    (gallery-level sidecar fallback)
    """
    candidates = [
        Path(f"{media_path}.json"),
        media_path.with_suffix(".info.json"),
        media_path.with_suffix(".json"),
        media_path.parent / "info.json",
    ]
    merged: dict[str, Any] = {}
    for candidate in reversed(candidates):
        if not candidate.is_file():
            continue
        try:
            data = json.loads(candidate.read_text(encoding="utf-8", errors="replace"))
            if isinstance(data, dict):
                merged.update(data)
        except (OSError, json.JSONDecodeError):
            continue
    return merged


def extract_classification_fields(
    *,
    media_path: Path,
    sidecar: dict[str, Any],
    fallback_url: str | None = None,
    hint_person_name: str | None = None,
) -> tuple[ClassificationInput, list[str], str | None]:
    """
    Normalize raw gallery-dl / yt-dlp sidecar JSON into a ClassificationInput,
    extracted social handles for person inference, and canonical source_url.
    """
    title_candidates = [
        sidecar.get("title"),
        sidecar.get("fulltitle"),
        sidecar.get("gallery_title"),
        sidecar.get("album"),
        sidecar.get("post_title"),
        sidecar.get("filename"),
    ]
    title = next((str(v).strip() for v in title_candidates if isinstance(v, str) and v.strip()), None)

    desc_candidates = [
        sidecar.get("description"),
        sidecar.get("caption"),
        sidecar.get("content"),
        sidecar.get("selftext"),
    ]
    description = next((str(v).strip() for v in desc_candidates if isinstance(v, str) and v.strip()), None)

    url_candidates = [
        sidecar.get("webpage_url"),
        sidecar.get("post_url"),
        sidecar.get("original_url"),
        sidecar.get("source_url"),
        sidecar.get("url"),
        fallback_url,
    ]
    source_url = next(
        (
            str(v).strip()
            for v in url_candidates
            if isinstance(v, str) and v.strip().lower().startswith(("http://", "https://"))
        ),
        fallback_url,
    )

    tags: list[str] = []
    for key in ("tags", "categories", "hashtags"):
        raw_tags = sidecar.get(key)
        if isinstance(raw_tags, list):
            for t in raw_tags:
                if isinstance(t, str) and t.strip():
                    tags.append(t.strip())
        elif isinstance(raw_tags, str) and raw_tags.strip():
            tags.extend(part.strip() for part in raw_tags.split(",") if part.strip())

    # Collect social handles / uploader identifiers for person auto-inference
    social_handles: list[str] = []
    for key in ("uploader", "uploader_id", "username", "author", "channel", "nick", "user"):
        val = sidecar.get(key)
        if isinstance(val, str) and val.strip():
            social_handles.append(val.strip())
        elif isinstance(val, dict):
            for nested_key in ("name", "nick", "username", "handle"):
                nested_val = val.get(nested_key)
                if isinstance(nested_val, str) and nested_val.strip():
                    social_handles.append(nested_val.strip())

    extra_metadata: dict[str, Any] = {}
    for key in (
        "category",
        "subcategory",
        "subreddit",
        "site",
        "extractor",
        "extractor_key",
        "uploader",
        "album",
        "magazine",
        "webpage_url",
    ):
        val = sidecar.get(key)
        if isinstance(val, str) and val.strip():
            extra_metadata[key] = val.strip()

    classification_input = ClassificationInput(
        filename=media_path.name,
        source_url=source_url,
        title=title,
        description=description,
        tags=tags[:25],
        extra_metadata=extra_metadata,
        hint_person_name=hint_person_name,
        local_file_path=str(media_path),
    )
    return classification_input, social_handles, source_url


class StagingPipeline:
    """
    Post-download staging processor:
      1. Walks /media/_Inbox/<job_id>/ and reads gallery-dl/yt-dlp JSON sidecars
      2. Checks SHA-256 against SQLite to skip exact duplicates
      3. Resolves Person (explicit assignment OR inference via DB names/aliases/handles OR _Unsorted)
      4. Runs multi-stage classifier (Stage 1 YAML rules -> Stage 2 LLM hook -> Stage 3 OCR hook)
         unless a user Source override was provided
      5. Renames cleanly and atomically moves into /media/People/<Name>/<Source>/
         (or Gallery/Photos, Gallery/Clips, or _Unsorted/)
      6. Generates cached WebP thumbnails & hover previews in /config/cache/
      7. Cleans up /media/_Inbox/<job_id>/
    """

    def __init__(
        self,
        *,
        storage: StorageManager,
        people_repo: PeopleRepository,
        media_repo: MediaRepository,
        jobs_repo: JobRepository,
        processor: MediaProcessor,
        classifier: ClassificationPipeline,
    ) -> None:
        self.storage = storage
        self.people_repo = people_repo
        self.media_repo = media_repo
        self.jobs_repo = jobs_repo
        self.processor = processor
        self.classifier = classifier

    @staticmethod
    def _discover_staged_media(staging_dir: Path) -> list[Path]:
        discovered: list[Path] = []
        if not staging_dir.exists():
            return discovered
        for dirpath, dirnames, filenames in os.walk(staging_dir):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for filename in sorted(filenames):
                if filename.startswith("."):
                    continue
                candidate = Path(dirpath) / filename
                lower = filename.lower()
                if lower.endswith((".json", ".part", ".tmp", ".ytdl", ".txt", ".description")):
                    continue
                if candidate.suffix.lower() not in SUPPORTED_EXTENSIONS:
                    continue
                discovered.append(candidate)
        return discovered

    async def process_job_inbox(
        self,
        *,
        job_id: str,
        submitted_url: str | None = None,
        person_id: int | None = None,
        person_name: str | None = None,
        source_override: str | None = None,
        cleanup_inbox: bool = True,
        log_callback: Callable[[str, str], None] | None = None,
    ) -> dict[str, Any]:
        """Classify, deduplicate, move, and index every media file inside /media/_Inbox/<job_id>/."""
        summary = StagingSummary()

        def _log(msg: str, level: str = "INFO") -> None:
            logger.log(getattr(logging, level, logging.INFO), msg)
            if log_callback:
                log_callback(msg, level)
            else:
                self.jobs_repo.append_log(job_id, msg, level=level)

        staging_dir = self.storage.resolve_inbox_job_dir(job_id)
        staged_files = self._discover_staged_media(staging_dir)
        summary.staged_files = len(staged_files)

        self.jobs_repo.update_progress(job_id, 0, len(staged_files))
        _log(f"Post-processing /data/_Inbox/{staging_dir.name}/: {len(staged_files)} media file(s) staged.")

        # Resolve explicit person assignment once up front if provided
        explicit_person_id: int | None = None
        explicit_person_name: str | None = None
        if person_id is not None:
            person_record = self.people_repo.get_person(person_id)
            explicit_person_id = int(person_record["id"])
            explicit_person_name = str(person_record["display_name"])
        elif person_name and person_name.strip():
            explicit_person_id, created = self.people_repo.get_or_create_by_name(person_name.strip())
            person_record = self.people_repo.get_person(explicit_person_id)
            explicit_person_name = str(person_record["display_name"])
            if created:
                summary.people_created += 1
                _log(f"Created new subject '{explicit_person_name}' for download job.")

        clean_source_override = (source_override or "").strip() or None

        try:
            for idx, staged_file in enumerate(staged_files, start=1):
                try:
                    sidecar = load_sidecar_metadata(staged_file)
                    cls_input, social_handles, canonical_url = extract_classification_fields(
                        media_path=staged_file,
                        sidecar=sidecar,
                        fallback_url=submitted_url,
                        hint_person_name=explicit_person_name,
                    )

                    # 1. Exact SHA-256 duplicate check before moving anything
                    sha256 = self.storage.compute_sha256(staged_file)
                    existing = self.media_repo.get_by_sha256(sha256)
                    if existing is not None:
                        existing_abs = self.storage.media_dir / str(existing["relative_path"])
                        if existing_abs.is_file():
                            summary.duplicates_skipped += 1
                            _log(
                                f"[DUPLICATE] Skipped '{staged_file.name}' (matches '{existing['relative_path']}').",
                                "WARNING",
                            )
                            staged_file.unlink(missing_ok=True)
                            continue

                    # 2. Person attribution (explicit assignment -> DB alias/handle inference -> _Unsorted)
                    target_person_id = explicit_person_id
                    target_person_name = explicit_person_name
                    if target_person_id is None:
                        inferred = self.people_repo.match_person_from_hints(
                            text_hints=[
                                cls_input.filename,
                                cls_input.title or "",
                                cls_input.description or "",
                                " ".join(cls_input.tags),
                            ],
                            social_handles=social_handles,
                        )
                        if inferred is not None:
                            target_person_id, target_person_name = inferred
                            _log(
                                f"Inferred subject '{target_person_name}' from sidecar metadata for '{staged_file.name}'."
                            )

                    # 3. Multi-stage Source classification (or user Source override)
                    if clean_source_override:
                        if clean_source_override.lower() in ("_general", "gallery"):
                            matched_source_name: str | None = None
                            matched_source_category = "general"
                            cls_stage = "user_override"
                            cls_confidence = 1.0
                            clean_filename = build_clean_filename(staged_file.name, None)
                        else:
                            matched_source_name = clean_source_override
                            matched_source_category = "publication"
                            cls_stage = "user_override"
                            cls_confidence = 1.0
                            clean_filename = build_clean_filename(staged_file.name, matched_source_name)
                    else:
                        cls_result = await self.classifier.classify(cls_input)
                        matched_source_name = cls_result.source_name
                        matched_source_category = cls_result.source_category or "publication"
                        cls_stage = cls_result.stage
                        cls_confidence = cls_result.confidence
                        clean_filename = cls_result.clean_filename or build_clean_filename(
                            staged_file.name, matched_source_name
                        )

                    # 4. Strict /media destination resolution + atomic move
                    media_kind = classify_media_kind(clean_filename)
                    dest_abs = self.storage.resolve_destination_path(
                        person_name=target_person_name,
                        source_name=matched_source_name,
                        filename=clean_filename,
                        media_kind=media_kind,
                    )
                    final_abs = self.storage.atomic_move(
                        staged_file,
                        dest_abs,
                        allow_rename_on_collision=True,
                    )
                    rel_path = self.storage.relative_media_path(final_abs)

                    # 5. Probe dimensions/duration and generate cached derivatives in /config/cache/
                    stat = final_abs.stat()
                    mime_type = mimetypes.guess_type(final_abs.name)[0] or "application/octet-stream"
                    probe = self.processor.probe(final_abs, media_kind)
                    derivatives = self.processor.ensure_derivatives(
                        file_path=final_abs,
                        sha256=sha256,
                        media_kind=media_kind,
                        probe=probe,
                    )
                    if derivatives.thumb_rel_path:
                        summary.thumbnails_generated += 1
                    if derivatives.preview_rel_path:
                        summary.previews_generated += 1

                    # 6. Persist source & media record in SQLite
                    library_section = "people" if target_person_id is not None else "unsorted"
                    source_id: int | None = None
                    if library_section == "people":
                        effective_source_label = matched_source_name or "Gallery"
                        source_id = self.media_repo.get_or_create_source(
                            effective_source_label,
                            category=matched_source_category if matched_source_name else "general",
                        )
                    elif matched_source_name:
                        source_id = self.media_repo.get_or_create_source(
                            matched_source_name,
                            category=matched_source_category,
                        )

                    compact_meta = {
                        "title": cls_input.title,
                        "uploader": cls_input.extra_metadata.get("uploader"),
                        "subreddit": cls_input.extra_metadata.get("subreddit"),
                        "extractor": cls_input.extra_metadata.get("extractor") or cls_input.extra_metadata.get("category"),
                        "job_id": job_id,
                    }
                    compact_meta = {k: v for k, v in compact_meta.items() if v}

                    sidecar_captured_date: str | None = None
                    for date_key in (
                        "date",
                        "taken_at",
                        "created_utc",
                        "timestamp",
                        "release_timestamp",
                        "upload_date",
                        "published_at",
                        "publish_date",
                        "created_at",
                        "createDate",
                    ):
                        parsed_dt = normalize_original_date(sidecar.get(date_key))
                        if parsed_dt:
                            sidecar_captured_date = parsed_dt
                            break

                    media_id, _ = self.media_repo.upsert_scanned_media(
                        library_section=library_section,
                        person_id=target_person_id,
                        artist_name=None,
                        source_id=source_id,
                        media_type=media_kind,
                        relative_path=rel_path,
                        filename=final_abs.name,
                        sha256=sha256,
                        file_size=int(stat.st_size),
                        file_mtime=float(stat.st_mtime),
                        mime_type=mime_type,
                        width=probe.width,
                        height=probe.height,
                        duration_sec=probe.duration_sec,
                        fps=probe.fps,
                        captured_date=sidecar_captured_date or probe.captured_date,
                        thumb_rel_path=derivatives.thumb_rel_path,
                        preview_rel_path=derivatives.preview_rel_path,
                        classification_stage=cls_stage,
                        classification_confidence=cls_confidence,
                        source_url=canonical_url,
                        metadata_json=json.dumps(compact_meta),
                    )

                    if target_person_id is not None:
                        self.people_repo.set_avatar_if_missing(target_person_id, media_id)

                    # Attach up to 6 concise sidecar tags if present
                    for raw_tag in cls_input.tags[:6]:
                        clean_tag = raw_tag.strip().lstrip("#")
                        if 2 <= len(clean_tag) <= 40:
                            try:
                                self.media_repo.add_tag(media_id, clean_tag)
                            except ValueError:
                                pass

                    summary.imported += 1
                    _log(f"[IMPORTED] {rel_path} (stage={cls_stage}, sha256={sha256[:10]})")
                except Exception as exc:
                    summary.errors += 1
                    _log(f"Failed to import staged file '{staged_file.name}': {exc}", "ERROR")
                finally:
                    self.jobs_repo.update_progress(job_id, idx, len(staged_files))
        finally:
            if cleanup_inbox:
                self._cleanup_job_dir(staging_dir)
                summary.inbox_cleaned = not staging_dir.exists()
                _log(f"Cleaned staging directory /data/_Inbox/{staging_dir.name}/.")

        _log(
            f"Staging complete: {summary.imported} imported, {summary.duplicates_skipped} duplicates skipped, "
            f"{summary.errors} errors."
        )
        return summary.to_dict()

    def _cleanup_job_dir(self, staging_dir: Path) -> None:
        """Strictly remove /media/_Inbox/<job_id>/ without ever touching parent roots."""
        resolved = staging_dir.resolve()
        inbox_root = self.storage.inbox_dir.resolve()
        if resolved != inbox_root and resolved.is_relative_to(inbox_root):
            shutil.rmtree(resolved, ignore_errors=True)
