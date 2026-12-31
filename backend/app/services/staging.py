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
from app.classifier.stage1_rules import (
    build_clean_filename,
    is_aggregator_source_name,
    is_specific_source_name,
)
from app.db.repositories import JobRepository, MediaRepository, PeopleRepository
from app.services.media_processor import (
    MediaProcessor,
    media_quality_score,
    normalize_original_date,
)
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
    duplicates_upgraded: int = 0
    duplicates_reassigned: int = 0
    thumbnails_generated: int = 0
    previews_generated: int = 0
    people_created: int = 0
    errors: int = 0
    inbox_cleaned: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class DuplicateResolution:
    """Outcome of source, posting-date, and quality arbitration between an existing and incoming duplicate."""

    winning_source_name: str | None
    winning_source_category: str
    source_changed: bool
    replace_file: bool
    winning_captured_date: str | None
    winning_source_url: str | None
    reason: str


def _earliest_iso_date(*dates: str | None) -> str | None:
    valid = [d.strip() for d in dates if isinstance(d, str) and d.strip()]
    return min(valid) if valid else None


def resolve_duplicate_arbitration(
    *,
    existing_source_name: str | None,
    existing_captured_date: str | None,
    existing_post_date: str | None,
    existing_source_url: str | None,
    existing_width: int | None,
    existing_height: int | None,
    existing_file_size: int | None,
    existing_sha256: str,
    incoming_source_name: str | None,
    incoming_source_category: str,
    incoming_captured_date: str | None,
    incoming_post_date: str | None,
    incoming_source_url: str | None,
    incoming_width: int | None,
    incoming_height: int | None,
    incoming_file_size: int | None,
    incoming_sha256: str,
) -> DuplicateResolution:
    """
    Resolve duplicates deterministically across BOTH source attribution and file quality:
      1. Source attribution:
         - A real original source (e.g. Playboy, Instagram, TikTok, Stash studio) beats unclassified Gallery.
         - Between two DIFFERENT real sources, the one with the OLDER posting date / file metadata date wins.
      2. File bytes quality:
         - When file bytes differ (e.g. perceptual duplicate at different resolution/compression),
           the higher-quality file (higher pixel resolution, then larger file size) wins.
      3. Earliest original date is always preserved.
    """
    ext_specific = is_specific_source_name(existing_source_name)
    inc_specific = is_specific_source_name(incoming_source_name)

    ext_clean_src = existing_source_name.strip() if ext_specific and existing_source_name else None
    inc_clean_src = incoming_source_name.strip() if inc_specific and incoming_source_name else None

    source_changed = False
    winning_source_name: str | None = ext_clean_src
    winning_source_category = "general" if ext_clean_src is None else "publication"
    winning_source_url = existing_source_url
    source_reason = "kept existing source"

    if not ext_specific and inc_specific:
        # Unclassified Gallery promoted to a real source (e.g. Miriam Gonzalez Gallery -> Playboy)
        winning_source_name = inc_clean_src
        winning_source_category = incoming_source_category or "publication"
        winning_source_url = incoming_source_url or existing_source_url
        source_changed = True
        source_reason = f"promoted Gallery -> '{inc_clean_src}'"
    elif ext_specific and not inc_specific:
        # Real source always beats unclassified Gallery
        winning_source_name = ext_clean_src
        source_reason = f"kept specific source '{ext_clean_src}' over Gallery"
    elif ext_specific and inc_specific:
        assert ext_clean_src is not None and inc_clean_src is not None
        if ext_clean_src.lower() == inc_clean_src.lower():
            winning_source_name = ext_clean_src
            source_reason = f"same source '{ext_clean_src}'"
        else:
            # Two different real sources: older original date (EXIF/file metadata or posting date) wins!
            ext_primary = _earliest_iso_date(existing_captured_date, existing_post_date)
            inc_primary = _earliest_iso_date(incoming_captured_date, incoming_post_date)
            incoming_is_older = False
            if inc_primary and ext_primary:
                if inc_primary < ext_primary:
                    incoming_is_older = True
                elif inc_primary == ext_primary and incoming_post_date and existing_post_date:
                    incoming_is_older = incoming_post_date < existing_post_date
            elif inc_primary and not ext_primary:
                incoming_is_older = True

            if incoming_is_older:
                winning_source_name = inc_clean_src
                winning_source_category = incoming_source_category or "publication"
                winning_source_url = incoming_source_url or existing_source_url
                source_changed = True
                source_reason = (
                    f"older source '{inc_clean_src}' ({inc_primary}) replaced "
                    f"'{ext_clean_src}' ({ext_primary or 'undated'})"
                )
            else:
                winning_source_name = ext_clean_src
                source_reason = (
                    f"kept older/existing source '{ext_clean_src}' ({ext_primary or 'undated'}) "
                    f"over '{inc_clean_src}' ({inc_primary or 'undated'})"
                )

    winning_date = _earliest_iso_date(
        existing_captured_date,
        existing_post_date,
        incoming_captured_date,
        incoming_post_date,
    )

    replace_file = False
    quality_reason = "identical bytes"
    if incoming_sha256 != existing_sha256:
        ext_q = media_quality_score(existing_width, existing_height, existing_file_size)
        inc_q = media_quality_score(incoming_width, incoming_height, incoming_file_size)
        if inc_q > ext_q:
            replace_file = True
            quality_reason = (
                f"upgraded quality ({existing_width or '?'}x{existing_height or '?'} "
                f"{existing_file_size or 0}B -> {incoming_width or '?'}x{incoming_height or '?'} "
                f"{incoming_file_size or 0}B)"
            )
        else:
            quality_reason = (
                f"kept higher/equal quality existing ({existing_width or '?'}x{existing_height or '?'} "
                f"{existing_file_size or 0}B >= {incoming_width or '?'}x{incoming_height or '?'} "
                f"{incoming_file_size or 0}B)"
            )

    return DuplicateResolution(
        winning_source_name=winning_source_name,
        winning_source_category=winning_source_category,
        source_changed=source_changed,
        replace_file=replace_file,
        winning_captured_date=winning_date,
        winning_source_url=winning_source_url,
        reason=f"{source_reason}; {quality_reason}",
    )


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
        "gallery_title",
        "gallery_folder",
        "magazine",
        "publisher",
        "origin_source",
        "studio",
        "studio_name",
        "webpage_url",
    ):
        val = sidecar.get(key)
        if isinstance(val, str) and val.strip():
            extra_metadata[key] = val.strip()
        elif key == "studio" and isinstance(val, dict):
            nested_studio = val.get("name")
            if isinstance(nested_studio, str) and nested_studio.strip():
                extra_metadata["studio"] = nested_studio.strip()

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


def _extract_sidecar_post_date(sidecar: dict[str, Any]) -> str | None:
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
            return parsed_dt
    return None


def _parse_existing_post_date(existing: dict[str, Any]) -> str | None:
    raw_meta = existing.get("metadata_json")
    if not raw_meta or not isinstance(raw_meta, str):
        return None
    try:
        parsed = json.loads(raw_meta)
        if isinstance(parsed, dict):
            return normalize_original_date(parsed.get("post_date"))
    except json.JSONDecodeError:
        return None
    return None


class StagingPipeline:
    """
    Post-download staging processor:
      1. Walks /data/_Inbox/<job_id>/ and reads gallery-dl/yt-dlp/Babepedia JSON sidecars
      2. Probes dimensions, EXIF/container date, and 64-bit perceptual dHash
      3. Resolves Person (explicit assignment OR inference via DB names/aliases/handles OR _Unsorted)
      4. Runs multi-stage origin classifier (Stage 1 YAML rules -> Stage 2 LLM hook -> Stage 3 OCR hook)
         so original publications/studios/first-party social platforms are attributed and aggregators
         (Reddit, Babepedia) default cleanly to Gallery unless an origin credit/title is present
      5. Deduplicates via exact SHA-256 AND same-person visual dHash:
         - Promotes Gallery -> real source, or picks the older original source when two sources differ
         - Upgrades the stored file in-place whenever the duplicate is higher quality
      6. Renames cleanly and atomically moves into /data/People/<Name>/<Source>/
         (or Gallery/Photos, Gallery/Clips, or _Unsorted/)
      7. Generates cached WebP thumbnails & hover previews in /config/cache/
      8. Cleans up /data/_Inbox/<job_id>/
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
        """Classify, deduplicate, move, and index every media file inside /data/_Inbox/<job_id>/."""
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

        # Aggregator names (Babepedia, Reddit, default) are download sources, NOT original media sources.
        raw_override = (source_override or "").strip() or None
        clean_source_override = (
            None if (raw_override and is_aggregator_source_name(raw_override)) else raw_override
        )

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

                    # 1. Inspect staged file (SHA-256, dimensions, EXIF/container date, perceptual dHash)
                    sha256 = self.storage.compute_sha256(staged_file)
                    staged_stat = staged_file.stat()
                    staged_size = int(staged_stat.st_size)
                    media_kind = classify_media_kind(staged_file.name)
                    probe = self.processor.probe(staged_file, media_kind)

                    sidecar_post_date = _extract_sidecar_post_date(sidecar)
                    effective_captured_date = _earliest_iso_date(sidecar_post_date, probe.captured_date)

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

                    # 3. Multi-stage Origin Source classification (or explicit non-aggregator override)
                    if clean_source_override:
                        if clean_source_override.lower() in ("_general", "gallery"):
                            matched_source_name: str | None = None
                            matched_source_category = "general"
                            cls_stage = "user_override"
                            cls_confidence = 1.0
                            clean_filename = build_clean_filename(staged_file.name, None)
                        else:
                            norm_name, norm_cat = self.classifier.stage1.resolve_canonical_source(
                                clean_source_override
                            )
                            matched_source_name = norm_name or clean_source_override
                            matched_source_category = norm_cat or "publication"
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

                    compact_meta = {
                        "title": cls_input.title,
                        "uploader": cls_input.extra_metadata.get("uploader"),
                        "subreddit": cls_input.extra_metadata.get("subreddit"),
                        "extractor": cls_input.extra_metadata.get("extractor")
                        or cls_input.extra_metadata.get("category"),
                        "studio": cls_input.extra_metadata.get("studio")
                        or cls_input.extra_metadata.get("studio_name"),
                        "origin_source": cls_input.extra_metadata.get("origin_source"),
                        "post_date": sidecar_post_date,
                        "job_id": job_id,
                    }
                    compact_meta = {k: v for k, v in compact_meta.items() if v}

                    # 4. Exact SHA-256 or same-person visual dHash duplicate resolution
                    existing = self.media_repo.get_by_sha256(sha256)
                    match_kind = "exact"
                    if (
                        existing is None
                        and media_kind == "image"
                        and target_person_id is not None
                        and probe.phash
                    ):
                        existing = self.media_repo.find_visual_duplicate(
                            person_id=target_person_id,
                            phash=probe.phash,
                            width=probe.width,
                            height=probe.height,
                        )
                        match_kind = "visual"

                    if existing is not None:
                        existing_abs = self.storage.media_dir / str(existing["relative_path"])
                        if existing_abs.is_file():
                            existing_post_date = _parse_existing_post_date(existing)
                            resolution = resolve_duplicate_arbitration(
                                existing_source_name=existing.get("source_name"),
                                existing_captured_date=existing.get("captured_date"),
                                existing_post_date=existing_post_date,
                                existing_source_url=existing.get("source_url"),
                                existing_width=existing.get("width"),
                                existing_height=existing.get("height"),
                                existing_file_size=existing.get("file_size"),
                                existing_sha256=str(existing["sha256"]),
                                incoming_source_name=matched_source_name,
                                incoming_source_category=matched_source_category,
                                incoming_captured_date=effective_captured_date,
                                incoming_post_date=sidecar_post_date,
                                incoming_source_url=canonical_url,
                                incoming_width=probe.width,
                                incoming_height=probe.height,
                                incoming_file_size=staged_size,
                                incoming_sha256=sha256,
                            )

                            existing_id = int(existing["id"])
                            eff_person_id = (
                                int(existing["person_id"])
                                if existing.get("person_id") is not None
                                else target_person_id
                            )
                            eff_person_name = (
                                str(existing["person_name"])
                                if existing.get("person_name")
                                else target_person_name
                            )
                            library_section = "people" if eff_person_id is not None else "unsorted"

                            if resolution.replace_file:
                                # Incoming duplicate is higher quality: atomically replace file in-place!
                                win_filename = build_clean_filename(
                                    staged_file.name, resolution.winning_source_name
                                )
                                dest_abs = self.storage.resolve_destination_path(
                                    person_name=eff_person_name,
                                    source_name=resolution.winning_source_name,
                                    filename=win_filename,
                                    media_kind=media_kind,
                                )
                                final_abs = self.storage.atomic_move(
                                    staged_file,
                                    dest_abs,
                                    allow_rename_on_collision=True,
                                )
                                rel_path = self.storage.relative_media_path(final_abs)
                                final_stat = final_abs.stat()
                                mime_type = (
                                    mimetypes.guess_type(final_abs.name)[0]
                                    or "application/octet-stream"
                                )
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

                                win_source_id: int | None = None
                                if library_section == "people":
                                    win_label = resolution.winning_source_name or "Gallery"
                                    win_source_id = self.media_repo.get_or_create_source(
                                        win_label,
                                        category=resolution.winning_source_category
                                        if resolution.winning_source_name
                                        else "general",
                                    )
                                elif resolution.winning_source_name:
                                    win_source_id = self.media_repo.get_or_create_source(
                                        resolution.winning_source_name,
                                        category=resolution.winning_source_category,
                                    )

                                self.media_repo.replace_media_file_in_place(
                                    existing_id,
                                    storage=self.storage,
                                    library_section=library_section,
                                    person_id=eff_person_id,
                                    source_id=win_source_id,
                                    media_type=media_kind,
                                    relative_path=rel_path,
                                    filename=final_abs.name,
                                    sha256=sha256,
                                    file_size=int(final_stat.st_size),
                                    file_mtime=float(final_stat.st_mtime),
                                    mime_type=mime_type,
                                    width=probe.width,
                                    height=probe.height,
                                    duration_sec=probe.duration_sec,
                                    fps=probe.fps,
                                    captured_date=resolution.winning_captured_date,
                                    phash=probe.phash,
                                    thumb_rel_path=derivatives.thumb_rel_path,
                                    preview_rel_path=derivatives.preview_rel_path,
                                    classification_stage=cls_stage,
                                    classification_confidence=cls_confidence,
                                    source_url=resolution.winning_source_url,
                                    metadata_json=json.dumps(compact_meta),
                                )
                                summary.duplicates_upgraded += 1
                                if resolution.source_changed:
                                    summary.duplicates_reassigned += 1
                                _log(
                                    f"[DUPLICATE->UPGRADED] ({match_kind}) Replaced '{existing['relative_path']}' "
                                    f"with '{rel_path}' ({resolution.reason}).",
                                    "INFO",
                                )
                                continue

                            if resolution.source_changed and eff_person_id is not None:
                                # Keep existing higher/equal quality bytes, but move to winning source (e.g. Gallery -> Playboy or older source)
                                self.media_repo.reassign_media(
                                    existing_id,
                                    storage=self.storage,
                                    people_repo=self.people_repo,
                                    person_id=eff_person_id,
                                    source_name=resolution.winning_source_name or "Gallery",
                                )
                                self.media_repo.update_media_origin_metadata(
                                    existing_id,
                                    captured_date=resolution.winning_captured_date,
                                    source_url=resolution.winning_source_url,
                                    metadata_json=json.dumps(compact_meta),
                                    phash=probe.phash,
                                )
                                staged_file.unlink(missing_ok=True)
                                summary.duplicates_reassigned += 1
                                _log(
                                    f"[DUPLICATE->PROMOTED] ({match_kind}) Moved '{existing['relative_path']}' "
                                    f"to source '{resolution.winning_source_name or 'Gallery'}' ({resolution.reason}).",
                                    "INFO",
                                )
                                continue

                            # Existing copy already has the winning source and equal/higher quality
                            if (
                                resolution.winning_captured_date
                                and resolution.winning_captured_date != existing.get("captured_date")
                            ) or (probe.phash and not existing.get("phash")):
                                self.media_repo.update_media_origin_metadata(
                                    existing_id,
                                    captured_date=resolution.winning_captured_date,
                                    phash=probe.phash,
                                )
                            summary.duplicates_skipped += 1
                            _log(
                                f"[DUPLICATE] Skipped '{staged_file.name}' (matches '{existing['relative_path']}'; {resolution.reason}).",
                                "WARNING",
                            )
                            staged_file.unlink(missing_ok=True)
                            continue

                    # 5. Strict /data destination resolution + atomic move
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

                    # 6. Generate cached derivatives in /config/cache/
                    stat = final_abs.stat()
                    mime_type = mimetypes.guess_type(final_abs.name)[0] or "application/octet-stream"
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

                    # 7. Persist source & media record in SQLite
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
                        captured_date=effective_captured_date,
                        phash=probe.phash,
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
            f"Staging complete: {summary.imported} imported, {summary.duplicates_upgraded} upgraded, "
            f"{summary.duplicates_reassigned} promoted, {summary.duplicates_skipped} duplicates skipped, "
            f"{summary.errors} errors."
        )
        return summary.to_dict()

    def _cleanup_job_dir(self, staging_dir: Path) -> None:
        """Strictly remove /data/_Inbox/<job_id>/ without ever touching parent roots."""
        resolved = staging_dir.resolve()
        inbox_root = self.storage.inbox_dir.resolve()
        if resolved != inbox_root and resolved.is_relative_to(inbox_root):
            shutil.rmtree(resolved, ignore_errors=True)
