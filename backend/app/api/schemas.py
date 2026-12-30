"""Pydantic v2 request and response schemas for Centerfold API v1 (Phases 1–3)."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class ExternalIdCreate(BaseModel):
    provider: str = Field(..., min_length=1, max_length=64, examples=["stashdb_id", "tmdb_id", "babepedia_slug"])
    external_id: str = Field(..., min_length=1, max_length=255)
    url: str | None = Field(default=None, max_length=1024)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExternalIdOut(BaseModel):
    id: int
    provider: str
    external_id: str
    url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str


class AliasCreate(BaseModel):
    alias: str = Field(..., min_length=1, max_length=160)
    is_primary: bool = False


class AliasOut(BaseModel):
    id: int
    alias: str
    is_primary: bool
    created_at: str


class MediaCountsOut(BaseModel):
    total: int = 0
    photos: int = 0
    clips: int = 0
    videos: int = 0


class PersonCreate(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=160)
    sort_name: str | None = Field(default=None, max_length=160)
    bio: str = Field(default="", max_length=8000)
    birthdate: str | None = Field(default=None, max_length=32)
    country: str | None = Field(default=None, max_length=80)
    is_favorite: bool = False
    is_followed: bool = False
    aliases: list[str] = Field(default_factory=list)
    external_ids: list[ExternalIdCreate] = Field(default_factory=list)


class PersonUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    sort_name: str | None = Field(default=None, max_length=160)
    bio: str | None = Field(default=None, max_length=8000)
    birthdate: str | None = Field(default=None, max_length=32)
    country: str | None = Field(default=None, max_length=80)
    is_favorite: bool | None = None
    is_followed: bool | None = None


class PersonOut(BaseModel):
    id: int
    slug: str
    display_name: str
    sort_name: str
    bio: str
    birthdate: str | None = None
    country: str | None = None
    avatar_media_id: int | None = None
    cover_media_id: int | None = None
    avatar_thumb_url: str | None = None
    is_favorite: bool
    is_followed: bool = False
    aliases: list[AliasOut] = Field(default_factory=list)
    external_ids: list[ExternalIdOut] = Field(default_factory=list)
    media_counts: MediaCountsOut
    created_at: str
    updated_at: str


class PaginatedPeopleOut(BaseModel):
    items: list[PersonOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class SourceBucketOut(BaseModel):
    name: str
    slug: str
    count: int


class MediaItemOut(BaseModel):
    id: int
    library_section: Literal["people", "artists", "unsorted"]
    person_id: int | None = None
    person_name: str | None = None
    artist_name: str | None = None
    source_id: int | None = None
    source_name: str | None = None
    media_type: Literal["image", "video", "gif"]
    relative_path: str
    filename: str
    sha256: str
    file_size: int
    mime_type: str
    width: int | None = None
    height: int | None = None
    duration_sec: float | None = None
    fps: float | None = None
    captured_date: str | None = None
    file_mtime: float = 0.0
    source_url: str | None = None
    tags: list[str] = Field(default_factory=list)
    thumb_url: str | None = None
    preview_url: str | None = None
    stream_url: str
    is_favorite: bool
    created_at: str
    updated_at: str


class PaginatedMediaOut(BaseModel):
    items: list[MediaItemOut]
    total: int
    page: int
    page_size: int
    total_pages: int
    shuffle_seed: int | None = None


class PersonProfileOut(BaseModel):
    person: PersonOut
    sources: list[SourceBucketOut]
    media: PaginatedMediaOut


class TagCountOut(BaseModel):
    id: int
    name: str
    slug: str
    count: int


class FavoriteToggleRequest(BaseModel):
    is_favorite: bool | None = None


class MediaTagCreate(BaseModel):
    tag: str = Field(..., min_length=1, max_length=64)


class MediaReassignRequest(BaseModel):
    person_id: int | None = None
    person_name: str | None = Field(default=None, max_length=160)
    source_name: str | None = Field(default=None, max_length=160)
    move_to_unsorted: bool = False


class MediaDeleteOut(BaseModel):
    deleted_id: int
    relative_path: str
    file_deleted: bool


class ClassifierTestRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    person_name: str | None = Field(default=None, max_length=160)
    source_url: str | None = Field(default=None, max_length=2048)
    title: str | None = Field(default=None, max_length=512)
    description: str | None = Field(default=None, max_length=4000)
    tags: list[str] = Field(default_factory=list)
    media_kind: Literal["image", "video", "gif"] | None = None


class ClassifierTestResponse(BaseModel):
    source_slug: str | None
    source_name: str | None
    source_category: str | None
    stage: str
    confidence: float
    matched_rule: str | None
    matched_reason: str | None
    clean_filename: str
    media_kind: Literal["image", "video", "gif"]
    destination_relative_path: str
    destination_absolute_path: str


class ScanRequest(BaseModel):
    prune_missing: bool = True
    force_thumbnails: bool = False
    sync: bool = False


class DownloadBatchCreate(BaseModel):
    urls: list[str] = Field(..., min_length=1, max_length=50)
    person_id: int | None = None
    person_name: str | None = Field(default=None, max_length=160)
    source_override: str | None = Field(default=None, max_length=160)
    tool: Literal["auto", "gallery-dl", "yt-dlp"] = "auto"
    max_attempts: int | None = Field(default=None, ge=1, le=5)
    max_items: int | None = Field(default=None, ge=0, le=10000)
    sync: bool = False


class SourcesYamlPayload(BaseModel):
    content: str = Field(..., min_length=1, max_length=524288)


class SourcesYamlValidationOut(BaseModel):
    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    rule_count: int = 0
    rules: list[dict[str, Any]] = Field(default_factory=list)


class SourcesYamlRawOut(BaseModel):
    path: str
    content: str
    rule_count: int
    rules: list[dict[str, Any]] = Field(default_factory=list)


class CookiesUpdateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=2_097_152)


class CookiesStatusOut(BaseModel):
    exists: bool
    path: str
    size_bytes: int
    cookie_count: int
    domain_count: int
    domains: list[str] = Field(default_factory=list)
    modified_at: str | None = None


class JobLogOut(BaseModel):
    id: int
    level: str
    message: str
    created_at: str


class JobOut(BaseModel):
    id: str
    job_type: str
    status: str
    payload: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    progress_current: int = 0
    progress_total: int = 0
    attempt_count: int = 0
    max_attempts: int = 3
    max_items: int | None = None
    next_retry_at: str | None = None
    target_domain: str | None = None
    error_message: str | None = None
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    logs: list[JobLogOut] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Phase 4: MetadataProvider Config & Discover Hub Schemas
# ---------------------------------------------------------------------------

class ProviderMetaOut(BaseModel):
    provider_key: str
    display_name: str
    category: Literal["celebs", "models", "adult", "reddit"]
    supports_trending: bool
    enabled: bool
    configured: bool


class DiscoverCardOut(BaseModel):
    provider: str
    category: Literal["celebs", "models", "adult", "reddit"]
    external_id: str
    display_name: str
    aliases: list[str] = Field(default_factory=list)
    thumbnail_url: str | None = None
    country: str | None = None
    summary: str | None = None
    url: str | None = None
    source_urls: list[str] = Field(default_factory=list)
    subreddit: str | None = None
    post_title: str | None = None
    score: int | None = None
    resolved_provider: str | None = None
    resolved_external_id: str | None = None
    gender: str | None = None
    birthdate: str | None = None
    age: int | None = None
    scene_count: int | None = None
    in_library: bool = False
    is_followed: bool = False
    local_person_id: int | None = None


class DiscoverFeedOut(BaseModel):
    category: str
    page: int
    items: list[DiscoverCardOut]
    total: int
    warnings: list[str] = Field(default_factory=list)
    providers: list[ProviderMetaOut] = Field(default_factory=list)


class DiscoverSearchOut(BaseModel):
    query: str
    items: list[DiscoverCardOut]
    total: int
    warnings: list[str] = Field(default_factory=list)
    providers: list[ProviderMetaOut] = Field(default_factory=list)


class DiscoverProfilePreviewOut(BaseModel):
    provider: str
    category: Literal["celebs", "models", "adult", "reddit"]
    external_id: str
    display_name: str
    aliases: list[str] = Field(default_factory=list)
    bio: str = ""
    birthdate: str | None = None
    country: str | None = None
    avatar_url: str | None = None
    cover_url: str | None = None
    external_ids: list[dict[str, Any]] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)
    in_library: bool = False
    is_followed: bool = False
    local_person_id: int | None = None


class DiscoverFollowRequest(BaseModel):
    provider: str = Field(..., min_length=1, max_length=64)
    external_id: str = Field(..., min_length=1, max_length=255)
    display_name: str | None = Field(default=None, max_length=160)
    thumbnail_url: str | None = Field(default=None, max_length=2048)
    bio: str | None = Field(default=None, max_length=8000)
    country: str | None = Field(default=None, max_length=80)
    aliases: list[str] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)
    resolved_provider: str | None = Field(default=None, max_length=64)
    resolved_external_id: str | None = Field(default=None, max_length=255)
    queue_initial_downloads: bool = False


class DiscoverFollowOut(BaseModel):
    person: PersonOut
    created: bool
    merged: bool
    folder_path: str
    avatar_imported: bool
    queued_jobs: list[JobOut] = Field(default_factory=list)
    auto_created_schedules: list[dict[str, Any]] = Field(default_factory=list)


class TMDBConfigPatch(BaseModel):
    enabled: bool | None = None
    api_key: str | None = Field(default=None, max_length=512)
    clear_api_key: bool = False
    include_adult: bool | None = None


class StashDBConfigPatch(BaseModel):
    enabled: bool | None = None
    api_key: str | None = Field(default=None, max_length=512)
    clear_api_key: bool = False
    endpoint: str | None = Field(default=None, max_length=512)


class RedditConfigPatch(BaseModel):
    enabled: bool | None = None
    subreddits: list[str] | None = None
    timeframe: Literal["day", "week", "month", "year"] | None = None
    posts_per_subreddit: int | None = Field(default=None, ge=2, le=25)


class BabepediaConfigPatch(BaseModel):
    enabled: bool | None = None
    rate_limit_sec: float | None = Field(default=None, ge=0.5, le=10.0)
    cache_ttl_hours: int | None = Field(default=None, ge=1, le=168)


class ProvidersConfigUpdate(BaseModel):
    tmdb: TMDBConfigPatch | None = None
    stashdb: StashDBConfigPatch | None = None
    reddit: RedditConfigPatch | None = None
    babepedia: BabepediaConfigPatch | None = None


class ProvidersConfigOut(BaseModel):
    path: str
    tmdb: dict[str, Any]
    stashdb: dict[str, Any]
    reddit: dict[str, Any]
    babepedia: dict[str, Any]


class DiscoverBoardCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    description: str = Field(default="", max_length=240)
    providers: list[Literal["tmdb", "babepedia", "stashdb", "reddit"]] = Field(default_factory=list)
    gender: Literal["any", "female", "male", "non_binary"] = "any"
    min_age: int | None = Field(default=None, ge=18, le=99)
    max_age: int | None = Field(default=None, ge=18, le=99)
    min_scenes: int | None = Field(default=None, ge=0, le=10000)
    min_upvotes: int | None = Field(default=None, ge=0, le=1000000)
    reddit_timeframe: Literal["day", "week", "month", "year"] | None = None
    subreddits: list[str] = Field(default_factory=list)
    sort_by: Literal["trending", "newest", "scene_count", "upvotes"] | None = None
    hide_followed: bool = False


class DiscoverBoardUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=240)
    providers: list[Literal["tmdb", "babepedia", "stashdb", "reddit"]] | None = None
    gender: Literal["any", "female", "male", "non_binary"] | None = None
    min_age: int | None = Field(default=None, ge=18, le=99)
    max_age: int | None = Field(default=None, ge=18, le=99)
    min_scenes: int | None = Field(default=None, ge=0, le=10000)
    min_upvotes: int | None = Field(default=None, ge=0, le=1000000)
    reddit_timeframe: Literal["day", "week", "month", "year"] | None = None
    subreddits: list[str] | None = None
    sort_by: Literal["trending", "newest", "scene_count", "upvotes"] | None = None
    hide_followed: bool | None = None


class DiscoverBoardOut(BaseModel):
    id: str
    name: str
    description: str = ""
    providers: list[str] = Field(default_factory=list)
    gender: Literal["any", "female", "male", "non_binary"] = "any"
    min_age: int | None = None
    max_age: int | None = None
    min_scenes: int | None = None
    min_upvotes: int | None = None
    reddit_timeframe: Literal["day", "week", "month", "year"] | None = None
    subreddits: list[str] = Field(default_factory=list)
    sort_by: Literal["trending", "newest", "scene_count", "upvotes"] | None = None
    hide_followed: bool = False
    is_preset: bool = False
    created_at: str
    updated_at: str


# ---------------------------------------------------------------------------
# External Integrations: Stash (GraphQL) & Whisparr (REST v3)
# ---------------------------------------------------------------------------

class StashConfigPatch(BaseModel):
    enabled: bool | None = None
    url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    clear_api_key: bool = False


class WhisparrConfigPatch(BaseModel):
    enabled: bool | None = None
    url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)
    clear_api_key: bool = False
    root_folder_path: str | None = Field(default=None, max_length=512)
    quality_profile_id: int | None = Field(default=None, ge=1)


class IntegrationsConfigUpdate(BaseModel):
    stash: StashConfigPatch | None = None
    whisparr: WhisparrConfigPatch | None = None


class IntegrationsConfigOut(BaseModel):
    path: str
    stash: dict[str, Any]
    whisparr: dict[str, Any]


class IntegrationTestRequest(BaseModel):
    url: str | None = Field(default=None, max_length=512)
    api_key: str | None = Field(default=None, max_length=512)


class IntegrationTestOut(BaseModel):
    integration_key: str
    ok: bool
    message: str
    version: str | None = None
    latency_ms: int | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class StashSceneOut(BaseModel):
    id: str
    title: str
    date: str | None = None
    duration_sec: float | None = None
    width: int | None = None
    height: int | None = None
    resolution: str | None = None
    studio_name: str | None = None
    rating100: int | None = None
    organized: bool = False
    tags: list[str] = Field(default_factory=list)
    screenshot_url: str | None = None
    preview_url: str | None = None
    stream_url: str | None = None
    stash_url: str | None = None


class StashPersonScenesOut(BaseModel):
    enabled: bool
    configured: bool
    matched: bool
    match_method: str | None = None
    stash_id_cached: bool = False
    stash_performer_id: str | None = None
    stash_performer_name: str | None = None
    stash_performer_url: str | None = None
    total: int = 0
    page: int = 1
    per_page: int = 24
    scenes: list[StashSceneOut] = Field(default_factory=list)
    error: str | None = None


class WhisparrPerformerStatusOut(BaseModel):
    enabled: bool
    configured: bool
    status: Literal["monitored", "unmonitored", "not_in_whisparr", "unconfigured"]
    match_method: str | None = None
    whisparr_id: int | None = None
    foreign_id: str | None = None
    full_name: str | None = None
    monitored: bool = False
    quality_profile_id: int | None = None
    root_folder_path: str | None = None
    whisparr_url: str | None = None
    can_add: bool = False
    error: str | None = None


class WhisparrMonitorRequest(BaseModel):
    root_folder_path: str | None = Field(default=None, max_length=512)
    quality_profile_id: int | None = Field(default=None, ge=1)
    search_on_add: bool = True


class WhisparrActionOut(BaseModel):
    ok: bool
    action: str
    message: str
    command_id: int | None = None
    status: WhisparrPerformerStatusOut


# ---------------------------------------------------------------------------
# Per-Source Download Settings, Download Scheduler & Multi-Source Tags Hub
# ---------------------------------------------------------------------------


class DownloadSourceProfilePayload(BaseModel):
    slug: str | None = Field(default=None, max_length=48)
    display_name: str = Field(min_length=1, max_length=64)
    domains: list[str] = Field(default_factory=list)
    enabled: bool = True
    preferred_tool: Literal["auto", "gallery-dl", "yt-dlp"] = "auto"
    max_items: int | None = Field(default=None, ge=1, le=10000)
    sleep_request_sec: float = Field(default=1.0, ge=0.0, le=30.0)
    media_filter: Literal["all", "images", "videos"] = "all"
    use_archive: bool = True
    max_filesize_mb: int | None = Field(default=None, ge=1, le=50000)
    notes: str = Field(default="", max_length=280)


class DownloadSourceProfileOut(BaseModel):
    slug: str
    display_name: str
    domains: list[str] = Field(default_factory=list)
    enabled: bool = True
    preferred_tool: Literal["auto", "gallery-dl", "yt-dlp"] = "auto"
    max_items: int | None = None
    sleep_request_sec: float = 1.0
    media_filter: Literal["all", "images", "videos"] = "all"
    use_archive: bool = True
    max_filesize_mb: int | None = None
    notes: str = ""
    is_builtin: bool = False
    updated_at: str


class DownloadScheduleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scope_type: Literal["person", "source", "url"]
    person_id: int | None = Field(default=None, ge=1)
    source_slug: str | None = Field(default=None, max_length=48)
    urls: list[str] = Field(default_factory=list, max_length=25)
    tool: Literal["auto", "gallery-dl", "yt-dlp"] = "auto"
    interval_minutes: int = Field(default=1440, ge=15, le=43200)
    max_items_override: int | None = Field(default=None, ge=1, le=10000)
    enabled: bool = True


class DownloadScheduleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    scope_type: Literal["person", "source", "url"] | None = None
    person_id: int | None = Field(default=None, ge=1)
    source_slug: str | None = Field(default=None, max_length=48)
    urls: list[str] | None = Field(default=None, max_length=25)
    tool: Literal["auto", "gallery-dl", "yt-dlp"] | None = None
    interval_minutes: int | None = Field(default=None, ge=15, le=43200)
    max_items_override: int | None = Field(default=None, ge=1, le=10000)
    enabled: bool | None = None


class DownloadScheduleOut(BaseModel):
    id: int
    name: str
    scope_type: Literal["person", "source", "url"]
    person_id: int | None = None
    person_name: str | None = None
    source_slug: str | None = None
    urls: list[str] = Field(default_factory=list)
    tool: Literal["auto", "gallery-dl", "yt-dlp"] = "auto"
    interval_minutes: int
    max_items_override: int | None = None
    enabled: bool
    last_run_at: str | None = None
    next_run_at: str | None = None
    last_status: str | None = None
    last_job_ids: list[str] = Field(default_factory=list)
    last_error: str | None = None
    created_at: str
    updated_at: str


class ScheduleRunOut(BaseModel):
    schedule: DownloadScheduleOut
    queued_jobs: list[JobOut] = Field(default_factory=list)
    message: str


class PersonDownloadSourcesSyncOut(BaseModel):
    person_id: int
    created_count: int = 0
    created_schedules: list[DownloadScheduleOut] = Field(default_factory=list)
    schedules: list[DownloadScheduleOut] = Field(default_factory=list)


class HubTagCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=500)
    category: str | None = Field(default=None, max_length=64)
    aliases: list[str] = Field(default_factory=list, max_length=24)


class HubTagOut(BaseModel):
    id: int
    name: str
    slug: str
    source: str = "local"
    external_id: str | None = None
    description: str = ""
    aliases: list[str] = Field(default_factory=list)
    category: str | None = None
    local_media_count: int = 0
    local_people_count: int = 0
    external_scene_count: int = 0
    external_performer_count: int = 0
    created_at: str | None = None
    updated_at: str | None = None


class TagDetailOut(BaseModel):
    tag: HubTagOut
    people: list[PersonOut] = Field(default_factory=list)
    media: list[MediaItemOut] = Field(default_factory=list)
    media_total: int = 0


class TagsSyncRequest(BaseModel):
    sources: list[Literal["all", "stash", "sidecar", "stashdb"]] = Field(
        default_factory=lambda: ["all"]
    )


class TagSyncSourceResultOut(BaseModel):
    source: str
    ok: bool
    imported: int = 0
    updated: int = 0
    links_added: int = 0
    message: str


class TagsSyncOut(BaseModel):
    total_imported: int = 0
    total_updated: int = 0
    total_links_added: int = 0
    results: list[TagSyncSourceResultOut] = Field(default_factory=list)


class LibraryPreferencesUpdate(BaseModel):
    clip_max_duration_sec: int = Field(..., ge=5, le=3600)


class LibraryPreferencesOut(BaseModel):
    clip_max_duration_sec: int = 60
    updated_at: str | None = None


# ---------------------------------------------------------------------------
# Subject-First Add Flow: Babepedia + Reddit Auto-Discovery Schemas
# ---------------------------------------------------------------------------

class SubjectDiscoveryPreviewRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    babepedia_slug: str | None = Field(default=None, max_length=120)
    max_subreddits: int = Field(default=3, ge=1, le=5)


class SubjectDiscoveryBabepediaCandidateOut(BaseModel):
    slug: str
    display_name: str
    thumbnail_url: str | None = None
    country: str | None = None
    summary: str | None = None
    url: str | None = None


class SubjectDiscoveryBabepediaMatchOut(BaseModel):
    slug: str
    display_name: str
    profile_url: str | None = None
    avatar_url: str | None = None
    cover_url: str | None = None
    bio: str = ""
    birthdate: str | None = None
    country: str | None = None
    aliases: list[str] = Field(default_factory=list)
    gallery_portraits: list[str] = Field(default_factory=list)
    gallery_count: int = 0
    external_ids: list[dict[str, Any]] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)


class SubjectDiscoverySubredditOut(BaseModel):
    name: str
    prefixed_name: str
    url: str
    title: str
    description: str = ""
    subscribers: int = 0
    over18: bool = False
    match_reason: str
    score: float = 0.0
    recommended: bool = True


class SubjectDiscoveryRedditSearchFallbackOut(BaseModel):
    name: str
    query: str
    url: str
    recommended: bool = False


class SubjectDiscoverySocialSourceOut(BaseModel):
    source_slug: str
    display_name: str
    url: str
    handle: str | None = None


class SubjectDiscoveryExistingPersonOut(BaseModel):
    id: int
    display_name: str
    is_followed: bool = False


class SubjectDiscoveryPreviewOut(BaseModel):
    query: str
    resolved_name: str
    babepedia: SubjectDiscoveryBabepediaMatchOut | None = None
    babepedia_candidates: list[SubjectDiscoveryBabepediaCandidateOut] = Field(default_factory=list)
    reddit_subreddits: list[SubjectDiscoverySubredditOut] = Field(default_factory=list)
    reddit_search_fallback: SubjectDiscoveryRedditSearchFallbackOut | None = None
    social_sources: list[SubjectDiscoverySocialSourceOut] = Field(default_factory=list)
    existing_person: SubjectDiscoveryExistingPersonOut | None = None
    warnings: list[str] = Field(default_factory=list)


class SubjectDiscoveryAddRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=160)
    bio: str = Field(default="", max_length=8000)
    birthdate: str | None = Field(default=None, max_length=32)
    country: str | None = Field(default=None, max_length=80)
    aliases: list[str] = Field(default_factory=list, max_length=40)
    babepedia_slug: str | None = Field(default=None, max_length=120)
    babepedia_profile_url: str | None = Field(default=None, max_length=1024)
    avatar_url: str | None = Field(default=None, max_length=2048)
    pull_babepedia: bool = True
    babepedia_max_items: int | None = Field(default=None, ge=0, le=10000)
    selected_subreddits: list[str] = Field(default_factory=list, max_length=10)
    include_reddit_search_fallback: bool = False
    reddit_search_url: str | None = Field(default=None, max_length=1024)
    selected_social_urls: list[str] = Field(default_factory=list, max_length=20)
    external_ids: list[ExternalIdCreate] = Field(default_factory=list, max_length=30)


class SubjectDiscoveryAddOut(BaseModel):
    person: PersonOut
    created: bool
    merged: bool
    folder_path: str
    avatar_imported: bool
    queued_jobs: list[JobOut] = Field(default_factory=list)
    staged_sources: list[DownloadScheduleOut] = Field(default_factory=list)



