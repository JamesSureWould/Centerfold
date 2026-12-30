"""REST API v1 routes for Centerfold (Phases 1–4)."""

from __future__ import annotations

import importlib.util
import shutil
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse

from app.api.schemas import (
    AliasCreate,
    ClassifierTestRequest,
    ClassifierTestResponse,
    CookiesStatusOut,
    CookiesUpdateRequest,
    DiscoverBoardCreate,
    DiscoverBoardOut,
    DiscoverBoardUpdate,
    DiscoverFeedOut,
    DiscoverFollowOut,
    DiscoverFollowRequest,
    DiscoverProfilePreviewOut,
    DiscoverSearchOut,
    DownloadBatchCreate,
    DownloadScheduleCreate,
    DownloadScheduleOut,
    DownloadScheduleUpdate,
    DownloadSourceProfileOut,
    DownloadSourceProfilePayload,
    ExternalIdCreate,
    FavoriteToggleRequest,
    HubTagCreate,
    HubTagOut,
    IntegrationsConfigOut,
    IntegrationsConfigUpdate,
    IntegrationTestOut,
    IntegrationTestRequest,
    JobOut,
    LibraryPreferencesOut,
    LibraryPreferencesUpdate,
    MediaDeleteOut,
    MediaItemOut,
    MediaReassignRequest,
    MediaTagCreate,
    PaginatedMediaOut,
    PaginatedPeopleOut,
    PersonCreate,
    PersonDownloadSourcesSyncOut,
    PersonOut,
    PersonProfileOut,
    PersonUpdate,
    ProvidersConfigOut,
    ProvidersConfigUpdate,
    ScanRequest,
    ScheduleRunOut,
    SourcesYamlPayload,
    SourcesYamlRawOut,
    SourcesYamlValidationOut,
    StashPersonScenesOut,
    SubjectDiscoveryAddOut,
    SubjectDiscoveryAddRequest,
    SubjectDiscoveryPreviewOut,
    SubjectDiscoveryPreviewRequest,
    TagCountOut,
    TagDetailOut,
    TagsSyncOut,
    TagsSyncRequest,
    WhisparrActionOut,
    WhisparrMonitorRequest,
    WhisparrPerformerStatusOut,
)
from app.api.streaming import build_range_response
from app.classifier import ClassificationInput, ClassificationPipeline
from app.config import Settings
from app.db.database import Database
from app.db.repositories import (
    DuplicateEntityError,
    EntityNotFoundError,
    JobRepository,
    MediaRepository,
    PeopleRepository,
    ScheduleRepository,
    TagRepository,
)
from app.integrations import (
    IntegrationRegistry,
    IntegrationsConfigStore,
    StashIntegration,
    WhisparrIntegration,
)
from app.providers import (
    DiscoverBoardsStore,
    DiscoverFilters,
    ProviderConfigStore,
    ProviderRegistry,
    board_to_filters,
)
from app.services.cookies import delete_cookies_file, get_cookies_status, save_cookies_file
from app.services.discovery import DiscoveryService
from app.services.download_profiles import DownloadProfilesStore
from app.services.downloader import InvalidDownloadUrlError, validate_download_url
from app.services.person_sources import sync_person_download_sources
from app.services.preferences import PreferencesStore
from app.services.scheduler import DownloadScheduler
from app.services.tags_sync import TagsSyncService
from app.services.worker import BackgroundWorker
from app.storage import PathConfinementError, StorageManager, classify_media_kind, safe_resolve

try:
    import httpx
except ImportError:  # pragma: no cover - installed in Docker runtime
    httpx = None  # type: ignore[assignment]

router = APIRouter(prefix="/api/v1", tags=["centerfold-v1"])


def _state(request: Request) -> Any:
    return request.app.state


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    """Verify SQLite health, migrations, volume readiness, and pre-installed media tools."""
    st = _state(request)
    settings: Settings = st.settings
    db: Database = st.db
    storage: StorageManager = st.storage
    classifier: ClassificationPipeline = st.classifier

    db_ok = db.ping()
    migration = db.current_migration_version()

    tools = {
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "ffprobe": shutil.which("ffprobe") is not None,
        "gallery_dl": shutil.which("gallery-dl") is not None,
        "yt_dlp": shutil.which("yt-dlp") is not None,
        "pillow": importlib.util.find_spec("PIL") is not None,
    }

    return {
        "status": "ok" if db_ok else "degraded",
        "app": settings.app_name,
        "version": settings.app_version,
        "database": {
            "connected": db_ok,
            "path": str(settings.db_path),
            "migration": migration,
        },
        "volumes": {
            "config_dir": str(storage.config_dir),
            "config_writable": storage.config_dir.exists(),
            "media_dir": str(storage.media_dir),
            "media_writable": storage.media_dir.exists(),
            "sources_yaml_present": storage.sources_yaml_path.exists(),
            "cookies_present": settings.cookies_path.is_file(),
        },
        "tools": tools,
        "classifier": {
            "stages": classifier.active_stage_names,
            "stage_details": classifier.describe_stages(),
            "stage1_rule_count": len(classifier.stage1.rules),
        },
    }


@router.get("/system/layout")
async def system_layout(request: Request) -> dict[str, Any]:
    """Return active /config and /media layout invariants, table counts, and registered plugins."""
    st = _state(request)
    settings: Settings = st.settings
    db: Database = st.db
    storage: StorageManager = st.storage
    people_repo: PeopleRepository = st.people_repo
    classifier: ClassificationPipeline = st.classifier
    providers: ProviderRegistry = st.providers
    integrations: IntegrationRegistry | None = getattr(st, "integrations", None)

    return {
        "app_version": settings.app_version,
        "migration_version": db.current_migration_version(),
        "counts": people_repo.system_counts(),
        "directories": {
            "config": {
                "root": str(storage.config_dir),
                "database": str(settings.db_path),
                "sources_yaml": str(storage.sources_yaml_path),
                "cookies": str(settings.cookies_path),
                "thumbnails": str(storage.thumbnails_dir),
                "previews": str(storage.previews_dir),
                "providers_cache": str(storage.providers_cache_dir),
                "logs": str(storage.logs_dir),
            },
            "media": {
                "root": str(storage.media_dir),
                "people": str(storage.people_dir),
                "artists": str(storage.artists_dir),
                "unsorted": str(storage.unsorted_dir),
                "inbox": str(storage.inbox_dir),
            },
        },
        "classifier_stages": classifier.active_stage_names,
        "stage1_rule_count": len(classifier.stage1.rules),
        "metadata_providers": providers.list_providers(),
        "external_integrations": integrations.list_integrations() if integrations else [],
    }


# ---------------------------------------------------------------------------
# Scans, Downloads & Background Jobs
# ---------------------------------------------------------------------------

@router.post("/scans", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
async def trigger_scan(
    request: Request,
    payload: ScanRequest | None = None,
) -> dict[str, Any]:
    """Trigger a local library scan across /media/People, /media/Artists, and /media/_Unsorted (skipping _Inbox)."""
    worker: BackgroundWorker = _state(request).worker
    req = payload or ScanRequest()
    return await worker.enqueue_scan(
        prune_missing=req.prune_missing,
        force_thumbnails=req.force_thumbnails,
        sync=req.sync,
    )


@router.post("/downloads", response_model=list[JobOut], status_code=status.HTTP_202_ACCEPTED)
async def enqueue_downloads(
    payload: DownloadBatchCreate,
    request: Request,
) -> list[dict[str, Any]]:
    """
    Enqueue one or multiple URLs into the SQLite-backed download worker.
    Always stages into /media/_Inbox/<job_id>/ with metadata sidecars enabled and auto-passes /config/cookies.txt.
    """
    st = _state(request)
    worker: BackgroundWorker = st.worker
    people_repo: PeopleRepository = st.people_repo

    if payload.person_id is not None:
        try:
            people_repo.get_person(payload.person_id)
        except EntityNotFoundError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    try:
        return await worker.enqueue_downloads(
            urls=payload.urls,
            person_id=payload.person_id,
            person_name=payload.person_name,
            source_override=payload.source_override,
            tool=payload.tool,
            max_attempts=payload.max_attempts,
            max_items=payload.max_items,
            sync=payload.sync,
        )
    except (InvalidDownloadUrlError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/jobs", response_model=list[JobOut])
async def list_jobs(
    request: Request,
    job_type: Literal["download", "scan", "classify", "thumbnail", "enrich"] | None = Query(default=None),
    job_status: Literal["queued", "running", "completed", "failed", "cancelled"] | None = Query(
        default=None, alias="status"
    ),
    include_logs: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    jobs_repo: JobRepository = _state(request).jobs_repo
    return jobs_repo.list_jobs(
        limit=limit,
        job_type=job_type,
        status=job_status,
        include_logs=include_logs,
    )


@router.get("/jobs/{job_id}", response_model=JobOut)
async def get_job(job_id: str, request: Request) -> dict[str, Any]:
    jobs_repo: JobRepository = _state(request).jobs_repo
    try:
        return jobs_repo.get_job(job_id, include_logs=True)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/jobs/{job_id}/retry", response_model=JobOut)
async def retry_job(job_id: str, request: Request) -> dict[str, Any]:
    """Requeue a failed or cancelled job for execution."""
    worker: BackgroundWorker = _state(request).worker
    try:
        return await worker.retry_job(job_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
async def cancel_job(job_id: str, request: Request) -> dict[str, Any]:
    """Cancel a queued job before it starts."""
    worker: BackgroundWorker = _state(request).worker
    try:
        return await worker.cancel_job(job_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Library Preferences (Clip Max Duration, etc.)
# ---------------------------------------------------------------------------

@router.get("/config/preferences", response_model=LibraryPreferencesOut)
async def get_preferences(request: Request) -> dict[str, Any]:
    """Return user library preferences such as the clip vs. video duration threshold."""
    store: PreferencesStore = _state(request).preferences_store
    return store.get()


@router.put("/config/preferences", response_model=LibraryPreferencesOut)
async def update_preferences(
    payload: LibraryPreferencesUpdate,
    request: Request,
) -> dict[str, Any]:
    """Update and persist user library preferences."""
    store: PreferencesStore = _state(request).preferences_store
    return store.update(clip_max_duration_sec=payload.clip_max_duration_sec)


# ---------------------------------------------------------------------------
# Paginated People Directory & Person Profile
# ---------------------------------------------------------------------------

@router.get("/people", response_model=PaginatedPeopleOut)
async def list_people(
    request: Request,
    q: str | None = Query(default=None, max_length=160),
    followed_only: bool = Query(default=False),
    favorites_only: bool = Query(default=False),
    sort_by: Literal["name", "media_count", "updated_at"] = Query(default="name"),
    sort_dir: Literal["asc", "desc"] = Query(default="asc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=200),
) -> dict[str, Any]:
    """Paginated People directory with search (name OR alias), Followed filter, and sorting."""
    st = _state(request)
    people_repo: PeopleRepository = st.people_repo
    clip_limit = st.preferences_store.get_clip_max_duration_sec()
    return people_repo.list_people_paginated(
        search=q,
        followed_only=followed_only,
        favorites_only=favorites_only,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
        clip_max_duration_sec=clip_limit,
    )


@router.post("/people", response_model=PersonOut, status_code=status.HTTP_201_CREATED)
async def create_person(payload: PersonCreate, request: Request) -> dict[str, Any]:
    """Create a new first-class Person entity and auto-populate download tasks from detected social handles/URLs."""
    st = _state(request)
    people_repo: PeopleRepository = st.people_repo
    try:
        person = people_repo.create_person(
            display_name=payload.display_name,
            sort_name=payload.sort_name,
            bio=payload.bio,
            birthdate=payload.birthdate,
            country=payload.country,
            is_favorite=payload.is_favorite,
            is_followed=payload.is_followed,
            aliases=payload.aliases,
            external_ids=[ext.model_dump() for ext in payload.external_ids],
        )
    except DuplicateEntityError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    sync_person_download_sources(
        person,
        schedules_repo=st.schedules_repo,
        download_profiles=st.download_profiles,
    )
    return person


@router.post("/people/discover-preview", response_model=SubjectDiscoveryPreviewOut)
async def preview_subject_discovery(
    payload: SubjectDiscoveryPreviewRequest,
    request: Request,
) -> dict[str, Any]:
    """
    Search Babepedia and Reddit concurrently for a person name so the user can review
    matched profile metadata, portraits, up to 3 closest subreddits (+ search fallback),
    and social handles before confirming creation.
    """
    discovery: DiscoveryService = _state(request).discovery
    try:
        return await discovery.lookup_subject_enrichment(
            name=payload.name,
            babepedia_slug=payload.babepedia_slug,
            max_subreddits=payload.max_subreddits,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/people/discover-add",
    response_model=SubjectDiscoveryAddOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_subject_with_discovery(
    payload: SubjectDiscoveryAddRequest,
    request: Request,
) -> dict[str, Any]:
    """
    Create or enrich a subject from the discovery preview:
      - Saves profile, aliases, and external IDs
      - Immediately imports cover portrait into Gallery/Photos and queues Babepedia gallery-dl download
      - Stages selected Reddit subreddits, optional search fallback, and social links as ready-to-run sources
    """
    discovery: DiscoveryService = _state(request).discovery
    try:
        return await discovery.provision_subject_with_discovery(
            display_name=payload.display_name,
            bio=payload.bio,
            birthdate=payload.birthdate,
            country=payload.country,
            aliases=payload.aliases,
            babepedia_slug=payload.babepedia_slug,
            babepedia_profile_url=payload.babepedia_profile_url,
            avatar_url=payload.avatar_url,
            pull_babepedia=payload.pull_babepedia,
            babepedia_max_items=payload.babepedia_max_items,
            selected_subreddits=payload.selected_subreddits,
            include_reddit_search_fallback=payload.include_reddit_search_fallback,
            reddit_search_url=payload.reddit_search_url,
            selected_social_urls=payload.selected_social_urls,
            external_ids=[ext.model_dump() for ext in payload.external_ids],
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/people/{person_id}", response_model=PersonOut)
async def get_person(person_id: int, request: Request) -> dict[str, Any]:
    st = _state(request)
    people_repo: PeopleRepository = st.people_repo
    clip_limit = st.preferences_store.get_clip_max_duration_sec()
    try:
        return people_repo.get_person(person_id, clip_max_duration_sec=clip_limit)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/people/{person_id}/profile", response_model=PersonProfileOut)
async def get_person_profile(
    person_id: int,
    request: Request,
    source: str | None = Query(default=None, max_length=160),
    media_type: Literal["all", "photos", "clips", "videos"] = Query(default="all"),
    clip_max_duration_sec: int | None = Query(default=None, ge=5, le=3600),
    sort_by: Literal["date_added", "original_date", "random"] = Query(default="date_added"),
    sort_dir: Literal["desc", "asc"] = Query(default="desc"),
    seed: int | None = Query(default=None, ge=1, le=2_147_483_647),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=48, ge=1, le=200),
) -> dict[str, Any]:
    """Return full Person profile (bio, aliases, external_ids), Source folder counts, and paginated media."""
    st = _state(request)
    people_repo: PeopleRepository = st.people_repo
    media_repo: MediaRepository = st.media_repo
    effective_clip_limit = (
        clip_max_duration_sec
        if clip_max_duration_sec is not None
        else st.preferences_store.get_clip_max_duration_sec()
    )

    try:
        person = people_repo.get_person(person_id, clip_max_duration_sec=effective_clip_limit)
        sources = people_repo.get_person_sources(person_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    media = media_repo.list_media_paginated(
        person_id=person_id,
        source_name=source,
        media_type=media_type,
        clip_max_duration_sec=effective_clip_limit,
        sort_by=sort_by,
        sort_dir=sort_dir,
        shuffle=(sort_by == "random"),
        seed=seed,
        page=page,
        page_size=page_size,
    )
    return {
        "person": person,
        "sources": sources,
        "media": media,
    }


@router.patch("/people/{person_id}", response_model=PersonOut)
async def update_person(person_id: int, payload: PersonUpdate, request: Request) -> dict[str, Any]:
    people_repo: PeopleRepository = _state(request).people_repo
    try:
        updates = payload.model_dump(exclude_unset=True)
        return people_repo.update_person(person_id, updates)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete(
    "/people/{person_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    response_model=None,
)
async def delete_person(person_id: int, request: Request) -> Response:
    people_repo: PeopleRepository = _state(request).people_repo
    try:
        people_repo.delete_person(person_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/people/{person_id}/aliases", response_model=PersonOut, status_code=status.HTTP_201_CREATED)
async def add_person_alias(person_id: int, payload: AliasCreate, request: Request) -> dict[str, Any]:
    people_repo: PeopleRepository = _state(request).people_repo
    try:
        return people_repo.add_alias(person_id, payload.alias, is_primary=payload.is_primary)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DuplicateEntityError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/people/{person_id}/aliases/{alias_id}", response_model=PersonOut)
async def delete_person_alias(person_id: int, alias_id: int, request: Request) -> dict[str, Any]:
    people_repo: PeopleRepository = _state(request).people_repo
    try:
        return people_repo.delete_alias(person_id, alias_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/people/{person_id}/external-ids", response_model=PersonOut, status_code=status.HTTP_201_CREATED)
async def add_person_external_id(
    person_id: int, payload: ExternalIdCreate, request: Request
) -> dict[str, Any]:
    st = _state(request)
    people_repo: PeopleRepository = st.people_repo
    try:
        person = people_repo.add_external_id(
            person_id,
            provider=payload.provider,
            external_id=payload.external_id,
            url=payload.url,
            metadata=payload.metadata,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DuplicateEntityError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    sync_person_download_sources(
        person,
        schedules_repo=st.schedules_repo,
        download_profiles=st.download_profiles,
    )
    return person


@router.delete("/people/{person_id}/external-ids/{external_id_row_id}", response_model=PersonOut)
async def delete_person_external_id(
    person_id: int, external_id_row_id: int, request: Request
) -> dict[str, Any]:
    people_repo: PeopleRepository = _state(request).people_repo
    try:
        return people_repo.delete_external_id(person_id, external_id_row_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/people/{person_id}/download-sources", response_model=list[DownloadScheduleOut])
async def list_person_download_sources(person_id: int, request: Request) -> list[dict[str, Any]]:
    """List all per-person download tasks (auto-populated or manually added) for a subject."""
    st = _state(request)
    try:
        st.people_repo.get_person(person_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return st.schedules_repo.list_schedules(person_id=person_id)


@router.post("/people/{person_id}/download-sources/sync", response_model=PersonDownloadSourcesSyncOut)
async def sync_person_download_sources_route(person_id: int, request: Request) -> dict[str, Any]:
    """Scan a person's social handles and linked URLs and populate any missing ready-to-run download tasks."""
    st = _state(request)
    try:
        person = st.people_repo.get_person(person_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    created = sync_person_download_sources(
        person,
        schedules_repo=st.schedules_repo,
        download_profiles=st.download_profiles,
    )
    schedules = st.schedules_repo.list_schedules(person_id=person_id)
    return {
        "person_id": person_id,
        "created_count": len(created),
        "created_schedules": created,
        "schedules": schedules,
    }


# ---------------------------------------------------------------------------
# Global Media Feed, Tags, Actions, Cache & Range Streaming
# ---------------------------------------------------------------------------

@router.get("/media", response_model=PaginatedMediaOut)
async def list_media(
    request: Request,
    person_id: int | None = Query(default=None),
    library_section: Literal["people", "artists", "unsorted"] | None = Query(default=None),
    source: str | None = Query(default=None, max_length=160),
    media_type: Literal["all", "photos", "clips", "videos", "image", "video", "gif"] = Query(default="all"),
    clip_max_duration_sec: int | None = Query(default=None, ge=5, le=3600),
    favorites_only: bool = Query(default=False),
    tag: str | None = Query(default=None, max_length=64),
    q: str | None = Query(default=None, max_length=160),
    sort_by: Literal["date_added", "original_date", "random"] = Query(default="date_added"),
    sort_dir: Literal["desc", "asc"] = Query(default="desc"),
    shuffle: bool = Query(default=False),
    seed: int | None = Query(default=None, ge=1, le=2_147_483_647),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=48, ge=1, le=200),
) -> dict[str, Any]:
    """Global paginated media feed with Unsorted/Artists views, Favorites, Tags, and Date/Original/Random sorting."""
    st = _state(request)
    media_repo: MediaRepository = st.media_repo
    effective_clip_limit = (
        clip_max_duration_sec
        if clip_max_duration_sec is not None
        else st.preferences_store.get_clip_max_duration_sec()
    )
    return media_repo.list_media_paginated(
        person_id=person_id,
        library_section=library_section,
        source_name=source,
        media_type=media_type,
        clip_max_duration_sec=effective_clip_limit,
        favorites_only=favorites_only,
        tag=tag,
        search=q,
        sort_by=sort_by,
        sort_dir=sort_dir,
        shuffle=shuffle or (sort_by == "random"),
        seed=seed,
        page=page,
        page_size=page_size,
    )


@router.get("/tags", response_model=list[TagCountOut])
async def list_tags(request: Request) -> list[dict[str, Any]]:
    media_repo: MediaRepository = _state(request).media_repo
    return media_repo.list_tags()


@router.post("/media/{media_id}/favorite", response_model=MediaItemOut)
async def toggle_media_favorite(
    media_id: int,
    request: Request,
    payload: FavoriteToggleRequest | None = None,
) -> dict[str, Any]:
    media_repo: MediaRepository = _state(request).media_repo
    try:
        desired = payload.is_favorite if payload is not None else None
        return media_repo.toggle_favorite(media_id, is_favorite=desired)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/media/{media_id}/tags", response_model=MediaItemOut, status_code=status.HTTP_201_CREATED)
async def add_media_tag(media_id: int, payload: MediaTagCreate, request: Request) -> dict[str, Any]:
    media_repo: MediaRepository = _state(request).media_repo
    try:
        return media_repo.add_tag(media_id, payload.tag)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/media/{media_id}/tags/{tag_name}", response_model=MediaItemOut)
async def remove_media_tag(media_id: int, tag_name: str, request: Request) -> dict[str, Any]:
    media_repo: MediaRepository = _state(request).media_repo
    try:
        return media_repo.remove_tag(media_id, tag_name)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/media/{media_id}/reassign", response_model=MediaItemOut)
async def reassign_media(
    media_id: int, payload: MediaReassignRequest, request: Request
) -> dict[str, Any]:
    """
    Reassign a media item to a Person/Source (or _Unsorted).
    Physically moves the file into /media/People/<Name>/<Source>/ (or Gallery/Photos|Clips) and updates DB.
    """
    st = _state(request)
    media_repo: MediaRepository = st.media_repo
    people_repo: PeopleRepository = st.people_repo
    storage: StorageManager = st.storage

    if not payload.move_to_unsorted and payload.person_id is None and not (payload.person_name and payload.person_name.strip()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide person_id, person_name, or set move_to_unsorted=true.",
        )

    try:
        return media_repo.reassign_media(
            media_id,
            storage=storage,
            people_repo=people_repo,
            person_id=payload.person_id,
            person_name=payload.person_name,
            source_name=payload.source_name,
            move_to_unsorted=payload.move_to_unsorted,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PathConfinementError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/media/{media_id}", response_model=MediaDeleteOut)
async def delete_media(
    media_id: int,
    request: Request,
    delete_file: bool = Query(default=True),
) -> dict[str, Any]:
    """Delete a media item from SQLite, removing its cached thumbnails/previews and (by default) the file on disk."""
    st = _state(request)
    media_repo: MediaRepository = st.media_repo
    storage: StorageManager = st.storage
    try:
        return media_repo.delete_media(media_id, storage=storage, delete_file=delete_file)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/media/{media_id}/stream", response_class=StreamingResponse, response_model=None)
async def stream_media(media_id: int, request: Request) -> StreamingResponse:
    """Stream an original /media asset with HTTP 206 Partial Content Range support."""
    st = _state(request)
    media_repo: MediaRepository = st.media_repo
    storage: StorageManager = st.storage

    try:
        item = media_repo.get_by_id(media_id)
        file_path = safe_resolve(storage.media_dir, item["relative_path"])
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PathConfinementError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid media path.") from exc

    return build_range_response(
        file_path,
        request,
        media_type=item.get("mime_type"),
        cache_control="private, max-age=86400",
    )


@router.get("/cache/{cache_path:path}", response_class=StreamingResponse, response_model=None)
async def serve_cache_asset(cache_path: str, request: Request) -> StreamingResponse:
    """Serve cached WebP thumbnails and looping hover previews strictly from /config/cache/ with Range support."""
    storage: StorageManager = _state(request).storage
    try:
        asset_path = safe_resolve(storage.cache_dir, cache_path)
    except PathConfinementError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid cache path.") from exc

    return build_range_response(
        asset_path,
        request,
        cache_control="public, max-age=604800, immutable",
    )


# ---------------------------------------------------------------------------
# Stage 1 Classifier, sources.yaml Editor & cookies.txt Config
# ---------------------------------------------------------------------------

@router.get("/config/sources")
async def list_source_rules(request: Request) -> dict[str, Any]:
    """Return the currently loaded Stage 1 rules from /config/sources.yaml."""
    st = _state(request)
    storage: StorageManager = st.storage
    classifier: ClassificationPipeline = st.classifier
    return {
        "path": str(storage.sources_yaml_path),
        "rules": [rule.to_dict() for rule in classifier.stage1.rules],
    }


@router.get("/config/sources/raw", response_model=SourcesYamlRawOut)
async def get_sources_yaml_raw(request: Request) -> dict[str, Any]:
    """Return raw /config/sources.yaml contents for the in-browser Settings editor."""
    st = _state(request)
    storage: StorageManager = st.storage
    classifier: ClassificationPipeline = st.classifier
    rules = [r.to_dict() for r in classifier.stage1.rules]
    return {
        "path": str(storage.sources_yaml_path),
        "content": classifier.stage1.read_raw_yaml(),
        "rule_count": len(rules),
        "rules": rules,
    }


@router.post("/config/sources/validate", response_model=SourcesYamlValidationOut)
async def validate_sources_yaml(payload: SourcesYamlPayload, request: Request) -> dict[str, Any]:
    """Validate candidate sources.yaml syntax, rule schemas, and regex patterns without saving."""
    classifier: ClassificationPipeline = _state(request).classifier
    return classifier.stage1.validate_yaml(payload.content)


@router.put("/config/sources", response_model=SourcesYamlValidationOut)
async def update_sources_yaml(payload: SourcesYamlPayload, request: Request) -> dict[str, Any]:
    """Validate, atomically write /config/sources.yaml, and hot-reload Stage 1 rules."""
    classifier: ClassificationPipeline = _state(request).classifier
    try:
        return classifier.stage1.save_raw_yaml(payload.content)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/config/sources/reset", response_model=SourcesYamlRawOut)
async def reset_sources_yaml(request: Request) -> dict[str, Any]:
    """Restore /config/sources.yaml to the bundled starter ruleset."""
    st = _state(request)
    storage: StorageManager = st.storage
    classifier: ClassificationPipeline = st.classifier
    if not storage.default_sources_yaml.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Default sources.yaml not found.")
    default_content = storage.default_sources_yaml.read_text(encoding="utf-8")
    classifier.stage1.save_raw_yaml(default_content)
    rules = [r.to_dict() for r in classifier.stage1.rules]
    return {
        "path": str(storage.sources_yaml_path),
        "content": default_content,
        "rule_count": len(rules),
        "rules": rules,
    }


@router.get("/config/cookies", response_model=CookiesStatusOut)
async def get_cookies_config(request: Request) -> dict[str, Any]:
    """Return safe status metadata for /config/cookies.txt without exposing raw session tokens."""
    settings: Settings = _state(request).settings
    return get_cookies_status(settings.cookies_path)


@router.put("/config/cookies", response_model=CookiesStatusOut)
async def upload_cookies_config(payload: CookiesUpdateRequest, request: Request) -> dict[str, Any]:
    """Validate Netscape cookies.txt and write atomically to /config/cookies.txt with 0600 permissions."""
    settings: Settings = _state(request).settings
    try:
        return save_cookies_file(settings.cookies_path, payload.content)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/config/cookies", response_model=CookiesStatusOut)
async def remove_cookies_config(request: Request) -> dict[str, Any]:
    """Delete /config/cookies.txt."""
    settings: Settings = _state(request).settings
    return delete_cookies_file(settings.cookies_path)


@router.post("/classifier/test", response_model=ClassifierTestResponse)
async def test_classifier(payload: ClassifierTestRequest, request: Request) -> ClassifierTestResponse:
    """Dry-run the multi-stage classifier and preview the strict /media destination path."""
    st = _state(request)
    storage: StorageManager = st.storage
    classifier: ClassificationPipeline = st.classifier

    item = ClassificationInput(
        filename=payload.filename,
        source_url=payload.source_url,
        title=payload.title,
        description=payload.description,
        tags=payload.tags,
        hint_person_name=payload.person_name,
    )
    result = await classifier.classify(item)
    clean_file = result.clean_filename or payload.filename
    kind = payload.media_kind or classify_media_kind(clean_file)

    try:
        dest_abs = storage.resolve_destination_path(
            person_name=payload.person_name,
            source_name=result.source_name,
            filename=clean_file,
            media_kind=kind,
        )
        dest_rel = storage.relative_media_path(dest_abs)
    except PathConfinementError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return ClassifierTestResponse(
        source_slug=result.source_slug,
        source_name=result.source_name,
        source_category=result.source_category,
        stage=result.stage,
        confidence=result.confidence,
        matched_rule=result.matched_rule,
        matched_reason=result.matched_reason,
        clean_filename=clean_file,
        media_kind=kind,
        destination_relative_path=dest_rel,
        destination_absolute_path=str(dest_abs),
    )


# ---------------------------------------------------------------------------
# Phase 4: Discover Hub, Multi-Provider Search, Follow & Provider Settings
# ---------------------------------------------------------------------------

@router.get("/discover/boards", response_model=list[DiscoverBoardOut])
async def list_discover_boards(request: Request) -> list[dict[str, Any]]:
    """List saved and preset one-click Discover Boards."""
    boards_store: DiscoverBoardsStore = _state(request).discover_boards
    return boards_store.list_boards()


@router.post("/discover/boards", response_model=DiscoverBoardOut, status_code=status.HTTP_201_CREATED)
async def create_discover_board(
    payload: DiscoverBoardCreate,
    request: Request,
) -> dict[str, Any]:
    """Create a custom Discover Board with saved provider & filter restrictions."""
    boards_store: DiscoverBoardsStore = _state(request).discover_boards
    try:
        return boards_store.create_board(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/discover/boards/reset", response_model=list[DiscoverBoardOut])
async def reset_discover_boards(request: Request) -> list[dict[str, Any]]:
    """Restore built-in starter Discover Boards."""
    boards_store: DiscoverBoardsStore = _state(request).discover_boards
    return boards_store.reset_defaults()


@router.put("/discover/boards/{board_id}", response_model=DiscoverBoardOut)
async def update_discover_board(
    board_id: str,
    payload: DiscoverBoardUpdate,
    request: Request,
) -> dict[str, Any]:
    """Update an existing Discover Board's name, provider scope, or filter restrictions."""
    boards_store: DiscoverBoardsStore = _state(request).discover_boards
    try:
        patch = payload.model_dump(exclude_unset=True)
        return boards_store.update_board(board_id, patch)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete(
    "/discover/boards/{board_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    response_model=None,
)
async def delete_discover_board(board_id: str, request: Request) -> Response:
    """Delete a Discover Board by ID."""
    boards_store: DiscoverBoardsStore = _state(request).discover_boards
    if not boards_store.delete_board(board_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Discover board not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/discover", response_model=DiscoverFeedOut)
async def discover_feed(
    request: Request,
    category: Literal["all", "celebs", "models", "adult", "reddit"] = Query(default="all"),
    page: int = Query(default=1, ge=1, le=20),
    hide_followed: bool = Query(default=False),
    board_id: str | None = Query(default=None, max_length=64),
    providers: str | None = Query(default=None, max_length=120),
    gender: Literal["any", "female", "male", "non_binary"] = Query(default="any"),
    min_age: int | None = Query(default=None, ge=18, le=99),
    max_age: int | None = Query(default=None, ge=18, le=99),
    min_scenes: int | None = Query(default=None, ge=0, le=10000),
    min_upvotes: int | None = Query(default=None, ge=0, le=1000000),
    reddit_timeframe: Literal["day", "week", "month", "year"] | None = Query(default=None),
    subreddits: str | None = Query(default=None, max_length=400),
    sort_by: Literal["trending", "newest", "scene_count", "upvotes"] | None = Query(default=None),
) -> dict[str, Any]:
    """Return trending/discovery cards across enabled providers with optional Board presets and live filters."""
    st = _state(request)
    discovery: DiscoveryService = st.discovery

    if min_age is not None and max_age is not None and min_age > max_age:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="min_age cannot be greater than max_age.",
        )

    effective_hide_followed = hide_followed
    base_filters = DiscoverFilters()

    if board_id:
        boards_store: DiscoverBoardsStore = st.discover_boards
        board = boards_store.get_board(board_id)
        if board is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Board '{board_id}' not found.")
        base_filters = board_to_filters(board)
        if board.get("hide_followed") and not hide_followed:
            effective_hide_followed = True

    provider_list = [p.strip().lower() for p in providers.split(",") if p.strip()] if providers else None
    sub_list = [s.strip().removeprefix("r/") for s in subreddits.split(",") if s.strip()] if subreddits else None

    filters = DiscoverFilters(
        providers=provider_list if provider_list is not None else base_filters.providers,
        gender=gender if gender != "any" else base_filters.gender,
        min_age=min_age if min_age is not None else base_filters.min_age,
        max_age=max_age if max_age is not None else base_filters.max_age,
        min_scenes=min_scenes if min_scenes is not None else base_filters.min_scenes,
        min_upvotes=min_upvotes if min_upvotes is not None else base_filters.min_upvotes,
        reddit_timeframe=reddit_timeframe if reddit_timeframe is not None else base_filters.reddit_timeframe,
        subreddits=sub_list if sub_list is not None else base_filters.subreddits,
        sort_by=sort_by if sort_by is not None else base_filters.sort_by,
    )

    return await discovery.get_feed(
        category=category,
        page=page,
        hide_followed=effective_hide_followed,
        filters=filters if filters.is_active() else None,
    )


@router.get("/discover/search", response_model=DiscoverSearchOut)
async def discover_search(
    request: Request,
    q: str = Query(..., min_length=1, max_length=160),
    providers: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=12, ge=1, le=40),
    hide_followed: bool = Query(default=False),
    gender: Literal["any", "female", "male", "non_binary"] = Query(default="any"),
    min_age: int | None = Query(default=None, ge=18, le=99),
    max_age: int | None = Query(default=None, ge=18, le=99),
    min_scenes: int | None = Query(default=None, ge=0, le=10000),
    min_upvotes: int | None = Query(default=None, ge=0, le=1000000),
) -> dict[str, Any]:
    """Query enabled MetadataProviders concurrently with optional gender, age, scene, and upvote filters."""
    discovery: DiscoveryService = _state(request).discovery
    provider_keys = [p.strip().lower() for p in providers.split(",") if p.strip()] if providers else None
    filters = DiscoverFilters(
        providers=provider_keys,
        gender=gender,
        min_age=min_age,
        max_age=max_age,
        min_scenes=min_scenes,
        min_upvotes=min_upvotes,
    )
    return await discovery.search_providers(
        query=q.strip(),
        limit=limit,
        provider_keys=provider_keys,
        hide_followed=hide_followed,
        filters=filters if filters.is_active() else None,
    )


@router.get("/discover/profile/{provider_key}/{external_id}", response_model=DiscoverProfilePreviewOut)
async def discover_profile_preview(
    provider_key: str,
    external_id: str,
    request: Request,
    resolved_provider: str | None = Query(default=None, max_length=64),
    resolved_external_id: str | None = Query(default=None, max_length=255),
) -> dict[str, Any]:
    """Fetch full biographical preview, portrait, aliases, and linked URLs for a Discover card."""
    discovery: DiscoveryService = _state(request).discovery
    try:
        profile = await discovery.preview_profile(
            provider_key=provider_key,
            external_id=external_id,
            resolved_provider=resolved_provider,
            resolved_external_id=resolved_external_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider profile not found.")
    return profile


@router.post("/discover/follow", response_model=DiscoverFollowOut, status_code=status.HTTP_201_CREATED)
async def discover_follow(
    payload: DiscoverFollowRequest,
    request: Request,
) -> dict[str, Any]:
    """
    Follow a discovered subject:
      - Creates or merges into a local Person record with bio, aliases, portrait, and external_ids
      - Creates /media/People/<Person Name>/
      - Optionally queues initial gallery-dl/yt-dlp downloads from linked social/source URLs
    """
    discovery: DiscoveryService = _state(request).discovery
    try:
        return await discovery.follow_subject(
            provider=payload.provider,
            external_id=payload.external_id,
            display_name=payload.display_name,
            thumbnail_url=payload.thumbnail_url,
            bio=payload.bio,
            country=payload.country,
            aliases=payload.aliases,
            source_urls=payload.source_urls,
            resolved_provider=payload.resolved_provider,
            resolved_external_id=payload.resolved_external_id,
            queue_initial_downloads=payload.queue_initial_downloads,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/config/providers", response_model=ProvidersConfigOut)
async def get_providers_config(request: Request) -> dict[str, Any]:
    """Return redacted provider configuration (never exposes raw API keys)."""
    provider_config: ProviderConfigStore = _state(request).provider_config
    return provider_config.get_public_config()


@router.put("/config/providers", response_model=ProvidersConfigOut)
async def update_providers_config(
    payload: ProvidersConfigUpdate,
    request: Request,
) -> dict[str, Any]:
    """Update provider API keys, enabled toggles, StashDB endpoint, and Discovery subreddits."""
    provider_config: ProviderConfigStore = _state(request).provider_config
    try:
        patch = payload.model_dump(exclude_none=True)
        return provider_config.update(patch)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# External Integrations: Stash (GraphQL) & Whisparr (REST v3)
# ---------------------------------------------------------------------------

@router.get("/config/integrations", response_model=IntegrationsConfigOut)
async def get_integrations_config(request: Request) -> dict[str, Any]:
    """Return Stash and Whisparr configuration with API keys strictly redacted."""
    cfg_store: IntegrationsConfigStore = _state(request).integrations_config
    return cfg_store.get_public_config()


@router.put("/config/integrations", response_model=IntegrationsConfigOut)
async def update_integrations_config(
    payload: IntegrationsConfigUpdate,
    request: Request,
) -> dict[str, Any]:
    """Validate and atomically persist Stash and Whisparr credentials to /config/integrations.json (0600)."""
    cfg_store: IntegrationsConfigStore = _state(request).integrations_config
    try:
        patch = payload.model_dump(exclude_none=True)
        return cfg_store.update(patch)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/integrations/stash/test", response_model=IntegrationTestOut)
async def test_stash_connection(
    request: Request,
    payload: IntegrationTestRequest | None = None,
) -> dict[str, Any]:
    """Verify Stash GraphQL connectivity and API key auth (accepts optional unsaved form overrides)."""
    stash: StashIntegration = _state(request).stash
    url_override = payload.url.strip() if (payload and payload.url and payload.url.strip()) else None
    key_override = payload.api_key.strip() if (payload and payload.api_key and payload.api_key.strip()) else None
    result = await stash.test_connection(url_override=url_override, api_key_override=key_override)
    return result.to_dict()


@router.post("/integrations/whisparr/test", response_model=IntegrationTestOut)
async def test_whisparr_connection(
    request: Request,
    payload: IntegrationTestRequest | None = None,
) -> dict[str, Any]:
    """Verify Whisparr v3 REST connectivity and X-Api-Key auth (accepts optional unsaved form overrides)."""
    whisparr: WhisparrIntegration = _state(request).whisparr
    url_override = payload.url.strip() if (payload and payload.url and payload.url.strip()) else None
    key_override = payload.api_key.strip() if (payload and payload.api_key and payload.api_key.strip()) else None
    result = await whisparr.test_connection(url_override=url_override, api_key_override=key_override)
    return result.to_dict()


@router.get("/people/{person_id}/stash/scenes", response_model=StashPersonScenesOut)
async def get_person_stash_scenes(
    person_id: int,
    request: Request,
    page: int = Query(default=1, ge=1, le=200),
    per_page: int = Query(default=24, ge=1, le=60),
) -> dict[str, Any]:
    """Match a Centerfold Person to Stash via external_ids or aliases, cache stash_id, and list Stash scenes."""
    st = _state(request)
    people_repo: PeopleRepository = st.people_repo
    stash: StashIntegration = st.stash
    try:
        person = people_repo.get_person(person_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return await stash.get_person_scenes(person, people_repo, page=page, per_page=per_page)


@router.get(
    "/integrations/stash/media/{scene_id}/{asset}",
    response_class=StreamingResponse,
    response_model=None,
)
async def proxy_stash_scene_media(
    scene_id: str,
    asset: Literal["screenshot", "preview", "stream"],
    request: Request,
) -> StreamingResponse:
    """
    Proxy Stash scene thumbnails, previews, and video streams server-side with HTTP Range pass-through
    so Centerfold plays Stash scenes directly without duplicating files or exposing the Stash API key.
    """
    stash: StashIntegration = _state(request).stash
    try:
        target_url, auth_headers = stash.build_upstream_media_target(scene_id, asset)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if httpx is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="httpx is required for Stash media streaming proxy.",
        )

    req_headers = dict(auth_headers)
    range_header = request.headers.get("range")
    if range_header:
        req_headers["Range"] = range_header

    client = httpx.AsyncClient(timeout=httpx.Timeout(30.0, read=None), follow_redirects=True)
    try:
        upstream = await client.send(
            client.build_request("GET", target_url, headers=req_headers),
            stream=True,
        )
    except Exception as exc:
        await client.aclose()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Stash media fetch failed: {exc}") from exc

    if upstream.status_code >= 400:
        code = upstream.status_code
        await upstream.aclose()
        await client.aclose()
        raise HTTPException(status_code=code, detail=f"Stash returned HTTP {code} for scene {scene_id} {asset}.")

    passthrough_headers: dict[str, str] = {}
    for header_name in ("content-length", "content-range", "accept-ranges", "etag", "last-modified"):
        val = upstream.headers.get(header_name)
        if val:
            passthrough_headers[header_name.title()] = val
    if asset == "screenshot":
        passthrough_headers["Cache-Control"] = "private, max-age=300"

    media_type = upstream.headers.get("content-type") or (
        "image/jpeg" if asset == "screenshot" else "video/mp4"
    )

    async def _stream_body():
        try:
            async for chunk in upstream.aiter_bytes(65536):
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(
        _stream_body(),
        status_code=upstream.status_code,
        media_type=media_type,
        headers=passthrough_headers,
    )


@router.get("/people/{person_id}/whisparr/status", response_model=WhisparrPerformerStatusOut)
async def get_person_whisparr_status(person_id: int, request: Request) -> dict[str, Any]:
    """Return Whisparr monitoring status (Monitored / Unmonitored / Not in Whisparr) for a Person."""
    st = _state(request)
    people_repo: PeopleRepository = st.people_repo
    whisparr: WhisparrIntegration = st.whisparr
    try:
        person = people_repo.get_person(person_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return await whisparr.get_performer_status(person, people_repo)


@router.post("/people/{person_id}/whisparr/monitor", response_model=WhisparrActionOut)
async def monitor_person_in_whisparr(
    person_id: int,
    request: Request,
    payload: WhisparrMonitorRequest | None = None,
) -> dict[str, Any]:
    """Add the Person to Whisparr and enable monitoring (or enable monitoring if already present)."""
    st = _state(request)
    people_repo: PeopleRepository = st.people_repo
    whisparr: WhisparrIntegration = st.whisparr
    try:
        person = people_repo.get_person(person_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    try:
        return await whisparr.add_and_monitor_performer(
            person,
            people_repo,
            root_folder_path=payload.root_folder_path if payload else None,
            quality_profile_id=payload.quality_profile_id if payload else None,
            search_on_add=payload.search_on_add if payload else True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.post("/people/{person_id}/whisparr/search", response_model=WhisparrActionOut)
async def trigger_whisparr_missing_search(person_id: int, request: Request) -> dict[str, Any]:
    """Trigger a Whisparr missing scene search for a Person."""
    st = _state(request)
    people_repo: PeopleRepository = st.people_repo
    whisparr: WhisparrIntegration = st.whisparr
    try:
        person = people_repo.get_person(person_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    try:
        return await whisparr.trigger_missing_search(person, people_repo)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Per-Source Download Settings (/config/download_profiles.json)
# ---------------------------------------------------------------------------


@router.get("/config/download-profiles", response_model=list[DownloadSourceProfileOut])
async def list_download_profiles(request: Request) -> list[dict[str, Any]]:
    """Return all configured per-source download rules (limits, pacing, archives, tool defaults)."""
    store: DownloadProfilesStore = _state(request).download_profiles
    return store.list_profiles()


@router.post(
    "/config/download-profiles",
    response_model=DownloadSourceProfileOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_download_profile(
    payload: DownloadSourceProfilePayload,
    request: Request,
) -> dict[str, Any]:
    """Create a new per-source download profile."""
    store: DownloadProfilesStore = _state(request).download_profiles
    try:
        return store.upsert_profile(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/config/download-profiles/reset", response_model=list[DownloadSourceProfileOut])
async def reset_download_profiles(request: Request) -> list[dict[str, Any]]:
    """Restore starter per-source download profiles (Instagram, Twitter/X, Reddit, TikTok, YouTube, RedGifs)."""
    store: DownloadProfilesStore = _state(request).download_profiles
    return store.reset_defaults()


@router.put("/config/download-profiles/{slug}", response_model=DownloadSourceProfileOut)
async def update_download_profile(
    slug: str,
    payload: DownloadSourceProfilePayload,
    request: Request,
) -> dict[str, Any]:
    """Update settings for a specific download source profile."""
    store: DownloadProfilesStore = _state(request).download_profiles
    try:
        return store.upsert_profile(payload.model_dump(), slug=slug)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete(
    "/config/download-profiles/{slug}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    response_model=None,
)
async def delete_download_profile(slug: str, request: Request) -> Response:
    """Delete a custom per-source download profile (Global Default cannot be removed)."""
    store: DownloadProfilesStore = _state(request).download_profiles
    try:
        deleted = store.delete_profile(slug)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Download profile not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Download Scheduler (Per Person, Per Source, or Custom URLs)
# ---------------------------------------------------------------------------


@router.get("/schedules", response_model=list[DownloadScheduleOut])
async def list_download_schedules(
    request: Request,
    person_id: int | None = Query(default=None, ge=1),
) -> list[dict[str, Any]]:
    """List all recurring download schedules (optionally filtered by person_id)."""
    repo: ScheduleRepository = _state(request).schedules_repo
    return repo.list_schedules(person_id=person_id)


@router.post(
    "/schedules",
    response_model=DownloadScheduleOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_download_schedule(
    payload: DownloadScheduleCreate,
    request: Request,
) -> dict[str, Any]:
    """Create a recurring per-person, per-source, or URL download schedule."""
    repo: ScheduleRepository = _state(request).schedules_repo
    cleaned_urls: list[str] = []
    try:
        for raw_url in payload.urls:
            if raw_url.strip():
                clean_url, _ = validate_download_url(raw_url)
                cleaned_urls.append(clean_url)
        return repo.create_schedule(
            name=payload.name,
            scope_type=payload.scope_type,
            person_id=payload.person_id,
            source_slug=payload.source_slug,
            urls=cleaned_urls,
            tool=payload.tool,
            interval_minutes=payload.interval_minutes,
            max_items_override=payload.max_items_override,
            enabled=payload.enabled,
        )
    except (InvalidDownloadUrlError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.put("/schedules/{schedule_id}", response_model=DownloadScheduleOut)
async def update_download_schedule(
    schedule_id: int,
    payload: DownloadScheduleUpdate,
    request: Request,
) -> dict[str, Any]:
    """Update interval, scope, URLs, item cap, or enabled toggle for a download schedule."""
    repo: ScheduleRepository = _state(request).schedules_repo
    updates = payload.model_dump(exclude_unset=True)
    try:
        if "urls" in updates and updates["urls"] is not None:
            cleaned: list[str] = []
            for raw_url in updates["urls"]:
                if str(raw_url).strip():
                    clean_url, _ = validate_download_url(str(raw_url))
                    cleaned.append(clean_url)
            updates["urls"] = cleaned
        return repo.update_schedule(schedule_id, updates)
    except (InvalidDownloadUrlError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.delete(
    "/schedules/{schedule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    response_model=None,
)
async def delete_download_schedule(schedule_id: int, request: Request) -> Response:
    """Delete a download schedule."""
    repo: ScheduleRepository = _state(request).schedules_repo
    try:
        repo.delete_schedule(schedule_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/schedules/{schedule_id}/run", response_model=ScheduleRunOut)
async def run_download_schedule_now(schedule_id: int, request: Request) -> dict[str, Any]:
    """Immediately execute a schedule, resolving target URLs and queuing download jobs."""
    scheduler: DownloadScheduler = _state(request).scheduler
    try:
        return await scheduler.trigger_schedule(schedule_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Unified Tags Hub (Local Library, Stash, Sidecar Metadata, Subject Profiles, StashDB)
# ---------------------------------------------------------------------------


@router.get("/tags/hub", response_model=list[HubTagOut])
async def list_hub_tags(
    request: Request,
    source: str = Query(default="all", max_length=32),
    q: str | None = Query(default=None, max_length=120),
    sort_by: Literal["count", "name", "stash_scenes"] = Query(default="count"),
    limit: int = Query(default=250, ge=1, le=500),
) -> list[dict[str, Any]]:
    """List tags across local media, Stash, sidecar metadata, and metadata providers."""
    repo: TagRepository = _state(request).tags_repo
    return repo.list_hub_tags(source=source, q=q, sort_by=sort_by, limit=limit)


@router.post("/tags", response_model=HubTagOut, status_code=status.HTTP_201_CREATED)
async def create_hub_tag(payload: HubTagCreate, request: Request) -> dict[str, Any]:
    """Create or update a local tag directly in the Tags Hub."""
    repo: TagRepository = _state(request).tags_repo
    try:
        tag_id, _ = repo.upsert_tag(
            name=payload.name,
            source="local",
            description=payload.description,
            category=payload.category,
            aliases=payload.aliases,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    tags = repo.list_hub_tags(q=payload.name, limit=50)
    match = next((t for t in tags if t["id"] == tag_id), None)
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tag not found after creation.")
    return match


@router.delete(
    "/tags/{tag_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    response_model=None,
)
async def delete_hub_tag(tag_id: int, request: Request) -> Response:
    """Delete a tag and unlink it from media items and people."""
    repo: TagRepository = _state(request).tags_repo
    try:
        repo.delete_tag(tag_id)
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/tags/sync", response_model=TagsSyncOut)
async def sync_hub_tags(
    request: Request,
    payload: TagsSyncRequest | None = None,
) -> dict[str, Any]:
    """Pull and merge tags from Stash, indexed media sidecars/profiles, and StashDB."""
    sync_service: TagsSyncService = _state(request).tags_sync
    sources = list(payload.sources) if payload else ["all"]
    return await sync_service.sync_sources(sources)


@router.get("/tags/{tag_slug}/detail", response_model=TagDetailOut)
async def get_hub_tag_detail(
    tag_slug: str,
    request: Request,
    limit: int = Query(default=48, ge=1, le=120),
) -> dict[str, Any]:
    """Return tag metadata alongside linked People and matching local media items."""
    st = _state(request)
    repo: TagRepository = st.tags_repo
    try:
        return repo.get_tag_detail(
            tag_slug,
            media_repo=st.media_repo,
            people_repo=st.people_repo,
            limit=limit,
        )
    except EntityNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


