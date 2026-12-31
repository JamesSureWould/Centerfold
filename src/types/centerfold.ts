export type MediaKind = 'image' | 'video' | 'gif';
export type MediaTypeFilter = 'all' | 'photos' | 'clips' | 'videos';
export type MediaSortBy = 'date_added' | 'original_date' | 'random';
export type MediaViewMode = 'masonry' | 'feed';
export type LibrarySection = 'people' | 'artists' | 'unsorted';
export type PeopleSortField = 'name' | 'media_count' | 'updated_at';
export type SortDirection = 'asc' | 'desc';
export type DownloadTool = 'auto' | 'gallery-dl' | 'yt-dlp';

export interface PersonAlias {
  id: number;
  alias: string;
  is_primary: boolean;
  created_at: string;
}

export interface PersonExternalId {
  id: number;
  provider: string;
  external_id: string;
  url: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface MediaCounts {
  total: number;
  photos: number;
  clips: number;
  videos?: number;
}

export interface LibraryPreferences {
  clip_max_duration_sec: number;
  updated_at?: string | null;
}

export interface Person {
  id: number;
  slug: string;
  display_name: string;
  sort_name: string;
  bio: string;
  birthdate: string | null;
  country: string | null;
  avatar_media_id: number | null;
  cover_media_id: number | null;
  avatar_thumb_url?: string | null;
  is_favorite: boolean;
  is_followed: boolean;
  aliases: PersonAlias[];
  external_ids: PersonExternalId[];
  media_counts: MediaCounts;
  created_at: string;
  updated_at: string;
  /** Optional local preview portrait used only when running standalone without /media files */
  preview_portrait_url?: string;
}

export interface PaginatedPeopleResponse {
  items: Person[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface SourceBucket {
  name: string;
  slug: string;
  count: number;
}

export interface MediaItem {
  id: number;
  library_section: LibrarySection;
  person_id: number | null;
  person_name: string | null;
  artist_name: string | null;
  source_id: number | null;
  source_name: string | null;
  media_type: MediaKind;
  relative_path: string;
  filename: string;
  sha256: string;
  file_size: number;
  mime_type: string;
  width: number | null;
  height: number | null;
  duration_sec: number | null;
  fps: number | null;
  captured_date?: string | null;
  file_mtime?: number;
  source_url: string | null;
  tags: string[];
  thumb_url: string | null;
  preview_url: string | null;
  stream_url: string;
  is_favorite: boolean;
  created_at: string;
  updated_at: string;
}

export interface PaginatedMediaResponse {
  items: MediaItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  shuffle_seed: number | null;
}

export interface PersonProfileResponse {
  person: Person;
  sources: SourceBucket[];
  media: PaginatedMediaResponse;
}

export interface TagCount {
  id: number;
  name: string;
  slug: string;
  count: number;
}

export interface MediaReassignPayload {
  person_id?: number | null;
  person_name?: string | null;
  source_name?: string | null;
  move_to_unsorted?: boolean;
}

export interface JobLog {
  id: number;
  level: 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR';
  message: string;
  created_at: string;
}

export interface JobRecord {
  id: string;
  job_type: string;
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
  payload: Record<string, unknown>;
  result: Record<string, number | string | boolean>;
  progress_current: number;
  progress_total: number;
  attempt_count?: number;
  max_attempts?: number;
  max_items?: number | null;
  next_retry_at?: string | null;
  target_domain?: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  logs: JobLog[];
}

export interface DownloadBatchPayload {
  urls: string[];
  person_id?: number | null;
  person_name?: string | null;
  source_override?: string | null;
  tool?: DownloadTool;
  max_attempts?: number;
  max_items?: number | null;
  sync?: boolean;
}

export interface SourceRule {
  slug: string;
  name: string;
  category: string;
  priority: number;
  domains: string[];
  keywords: string[];
  patterns: string[];
}

export interface SourcesYamlRawResponse {
  path: string;
  content: string;
  rule_count: number;
  rules: SourceRule[];
}

export interface SourcesYamlValidationResponse {
  valid: boolean;
  errors: string[];
  warnings: string[];
  rule_count: number;
  rules: SourceRule[];
}

export interface CookiesStatusResponse {
  exists: boolean;
  path: string;
  size_bytes: number;
  cookie_count: number;
  domain_count: number;
  domains: string[];
  modified_at: string | null;
}

export interface ClassifierTestRequest {
  filename: string;
  person_name: string | null;
  source_url: string | null;
  title: string | null;
  description: string | null;
  tags: string[];
  media_kind: MediaKind | null;
}

export interface ClassifierTestResponse {
  source_slug: string | null;
  source_name: string | null;
  source_category: string | null;
  stage: string;
  confidence: number;
  matched_rule: string | null;
  matched_reason: string | null;
  clean_filename: string;
  media_kind: MediaKind;
  destination_relative_path: string;
  destination_absolute_path: string;
}

export interface HealthResponse {
  status: string;
  app: string;
  version: string;
  database: {
    connected: boolean;
    path: string;
    migration: string | null;
  };
  volumes: {
    config_dir: string;
    config_writable: boolean;
    media_dir: string;
    media_writable: boolean;
    sources_yaml_present: boolean;
    cookies_present?: boolean;
  };
  tools: {
    ffmpeg: boolean;
    ffprobe?: boolean;
    gallery_dl: boolean;
    yt_dlp: boolean;
    pillow: boolean;
  };
  classifier: {
    stages: string[];
    stage1_rule_count: number;
  };
}

export interface SystemLayoutResponse {
  app_version: string;
  migration_version: string | null;
  counts: {
    people: number;
    person_aliases: number;
    person_external_ids: number;
    sources: number;
    media_items: number;
    tags?: number;
    jobs: number;
  };
  directories: {
    config: {
      root: string;
      database: string;
      sources_yaml: string;
      cookies?: string;
      thumbnails: string;
      previews: string;
      providers_cache?: string;
      logs: string;
    };
    media: {
      root: string;
      people: string;
      artists: string;
      unsorted: string;
      inbox: string;
    };
  };
  classifier_stages: string[];
  stage1_rule_count: number;
  metadata_providers: Array<{
    provider_key: string;
    display_name: string;
    category?: string;
    enabled?: boolean;
    configured?: boolean;
    supports_trending: boolean;
  }>;
}

// ---------------------------------------------------------------------------
// Phase 4: MetadataProvider Architecture, Discover Tab & Follow Workflow
// ---------------------------------------------------------------------------

export type DiscoverCategory = 'all' | 'celebs' | 'models' | 'adult' | 'reddit';
export type DiscoverProviderKey = 'tmdb' | 'babepedia' | 'stashdb' | 'reddit';
export type DiscoverGenderFilter = 'any' | 'female' | 'male' | 'non_binary';
export type DiscoverSort = 'trending' | 'newest' | 'scene_count' | 'upvotes';
export type RedditTimeframe = 'day' | 'week' | 'month' | 'year';

export interface DiscoverFilterState {
  providers: DiscoverProviderKey[];
  gender: DiscoverGenderFilter;
  min_age: number | null;
  max_age: number | null;
  min_scenes: number | null;
  min_upvotes: number | null;
  reddit_timeframe: RedditTimeframe | null;
  subreddits: string[];
  sort_by: DiscoverSort | null;
}

export interface DiscoverBoard {
  id: string;
  name: string;
  description: string;
  providers: DiscoverProviderKey[];
  gender: DiscoverGenderFilter;
  min_age: number | null;
  max_age: number | null;
  min_scenes: number | null;
  min_upvotes: number | null;
  reddit_timeframe: RedditTimeframe | null;
  subreddits: string[];
  sort_by: DiscoverSort | null;
  hide_followed: boolean;
  is_preset: boolean;
  created_at: string;
  updated_at: string;
}

export interface DiscoverBoardPayload {
  name: string;
  description?: string;
  providers?: DiscoverProviderKey[];
  gender?: DiscoverGenderFilter;
  min_age?: number | null;
  max_age?: number | null;
  min_scenes?: number | null;
  min_upvotes?: number | null;
  reddit_timeframe?: RedditTimeframe | null;
  subreddits?: string[];
  sort_by?: DiscoverSort | null;
  hide_followed?: boolean;
}

export interface ProviderMeta {
  provider_key: string;
  display_name: string;
  category: string;
  enabled: boolean;
  configured: boolean;
  supports_trending: boolean;
}

export interface DiscoverCard {
  provider: string;
  category: string;
  external_id: string;
  display_name: string;
  aliases: string[];
  thumbnail_url: string | null;
  country: string | null;
  summary: string | null;
  url: string | null;
  source_urls: string[];
  subreddit: string | null;
  post_title: string | null;
  score: number | null;
  resolved_provider: string | null;
  resolved_external_id: string | null;
  gender?: string | null;
  birthdate?: string | null;
  age?: number | null;
  scene_count?: number | null;
  in_library: boolean;
  is_followed: boolean;
  local_person_id: number | null;
}

export interface DiscoverFeedResponse {
  category: DiscoverCategory | string;
  page: number;
  items: DiscoverCard[];
  total: number;
  warnings: string[];
  providers: ProviderMeta[];
}

export interface DiscoverSearchResponse {
  query: string;
  items: DiscoverCard[];
  total: number;
  warnings: string[];
  providers: ProviderMeta[];
}

export interface DiscoverProfileExternalId {
  provider: string;
  external_id: string;
  url: string | null;
  metadata?: Record<string, unknown>;
}

export interface DiscoverProfilePreview {
  provider: string;
  category: string;
  external_id: string;
  display_name: string;
  aliases: string[];
  bio: string;
  birthdate: string | null;
  country: string | null;
  avatar_url: string | null;
  cover_url: string | null;
  external_ids: DiscoverProfileExternalId[];
  source_urls: string[];
  raw_metadata: Record<string, unknown>;
  in_library: boolean;
  is_followed: boolean;
  local_person_id: number | null;
}

export interface DiscoverFollowRequest {
  provider: string;
  external_id: string;
  display_name?: string | null;
  thumbnail_url?: string | null;
  bio?: string | null;
  country?: string | null;
  aliases?: string[];
  source_urls?: string[];
  resolved_provider?: string | null;
  resolved_external_id?: string | null;
  queue_initial_downloads?: boolean;
}

export interface DiscoverFollowResponse {
  person: Person;
  created: boolean;
  merged: boolean;
  folder_path: string;
  avatar_imported: boolean;
  queued_jobs: JobRecord[];
  auto_created_schedules?: DownloadSchedule[];
}

export interface ProvidersConfigResponse {
  path: string;
  tmdb: {
    enabled: boolean;
    has_api_key: boolean;
    api_key_hint: string | null;
    include_adult: boolean;
  };
  stashdb: {
    enabled: boolean;
    has_api_key: boolean;
    api_key_hint: string | null;
    endpoint: string;
  };
  reddit: {
    enabled: boolean;
    subreddits: string[];
    timeframe: 'day' | 'week' | 'month' | 'year';
    posts_per_subreddit: number;
  };
  babepedia: {
    enabled: boolean;
    rate_limit_sec: number;
    cache_ttl_hours: number;
  };
}

export interface ProvidersConfigUpdatePayload {
  tmdb?: {
    enabled?: boolean;
    api_key?: string;
    clear_api_key?: boolean;
    include_adult?: boolean;
  };
  stashdb?: {
    enabled?: boolean;
    api_key?: string;
    clear_api_key?: boolean;
    endpoint?: string;
  };
  reddit?: {
    enabled?: boolean;
    subreddits?: string[];
    timeframe?: 'day' | 'week' | 'month' | 'year';
    posts_per_subreddit?: number;
  };
  babepedia?: {
    enabled?: boolean;
    rate_limit_sec?: number;
    cache_ttl_hours?: number;
  };
}

// ---------------------------------------------------------------------------
// External Integrations: Stash (GraphQL) & Whisparr (REST v3)
// ---------------------------------------------------------------------------

export interface IntegrationsConfigResponse {
  path: string;
  stash: {
    enabled: boolean;
    url: string;
    has_api_key: boolean;
    api_key_hint: string | null;
  };
  whisparr: {
    enabled: boolean;
    url: string;
    has_api_key: boolean;
    api_key_hint: string | null;
    root_folder_path: string;
    quality_profile_id: number | null;
  };
}

export interface IntegrationsConfigUpdatePayload {
  stash?: {
    enabled?: boolean;
    url?: string;
    api_key?: string;
    clear_api_key?: boolean;
  };
  whisparr?: {
    enabled?: boolean;
    url?: string;
    api_key?: string;
    clear_api_key?: boolean;
    root_folder_path?: string;
    quality_profile_id?: number | null;
  };
}

export interface IntegrationTestRequest {
  url?: string;
  api_key?: string;
}

export interface IntegrationTestResponse {
  integration_key: string;
  ok: boolean;
  message: string;
  version: string | null;
  latency_ms: number | null;
  details: Record<string, unknown>;
}

export interface StashScene {
  id: string;
  title: string;
  date: string | null;
  duration_sec: number | null;
  width: number | null;
  height: number | null;
  resolution: string | null;
  studio_name: string | null;
  source_name?: string | null;
  rating100: number | null;
  organized: boolean;
  tags: string[];
  screenshot_url: string | null;
  preview_url: string | null;
  stream_url: string | null;
  stash_url: string | null;
}

export interface StashPersonScenesResponse {
  enabled: boolean;
  configured: boolean;
  matched: boolean;
  match_method: string | null;
  stash_id_cached: boolean;
  stash_performer_id: string | null;
  stash_performer_name: string | null;
  stash_performer_url: string | null;
  total: number;
  page: number;
  per_page: number;
  scenes: StashScene[];
  error: string | null;
}

export type WhisparrMonitorState = 'monitored' | 'unmonitored' | 'not_in_whisparr' | 'unconfigured';

export interface WhisparrPerformerStatusResponse {
  enabled: boolean;
  configured: boolean;
  status: WhisparrMonitorState;
  match_method: string | null;
  whisparr_id: number | null;
  foreign_id: string | null;
  full_name: string | null;
  monitored: boolean;
  quality_profile_id: number | null;
  root_folder_path: string | null;
  whisparr_url: string | null;
  can_add: boolean;
  error: string | null;
}

export interface WhisparrActionResponse {
  ok: boolean;
  action: string;
  message: string;
  command_id: number | null;
  status: WhisparrPerformerStatusResponse;
}

// ---------------------------------------------------------------------------
// Per-Source Download Settings, Download Scheduler & Multi-Source Tags Hub
// ---------------------------------------------------------------------------

export type DownloadMediaFilter = 'all' | 'images' | 'videos';

export interface DownloadSourceProfile {
  slug: string;
  display_name: string;
  domains: string[];
  enabled: boolean;
  preferred_tool: DownloadTool;
  max_items: number | null;
  sleep_request_sec: number;
  media_filter: DownloadMediaFilter;
  use_archive: boolean;
  max_filesize_mb: number | null;
  notes: string;
  is_builtin: boolean;
  updated_at: string;
}

export interface DownloadSourceProfilePayload {
  slug?: string | null;
  display_name: string;
  domains: string[];
  enabled: boolean;
  preferred_tool: DownloadTool;
  max_items: number | null;
  sleep_request_sec: number;
  media_filter: DownloadMediaFilter;
  use_archive: boolean;
  max_filesize_mb: number | null;
  notes: string;
}

export type DownloadScheduleScope = 'person' | 'source' | 'url';

export interface DownloadSchedule {
  id: number;
  name: string;
  scope_type: DownloadScheduleScope;
  person_id: number | null;
  person_name: string | null;
  source_slug: string | null;
  urls: string[];
  tool: DownloadTool;
  interval_minutes: number;
  max_items_override: number | null;
  enabled: boolean;
  last_run_at: string | null;
  next_run_at: string | null;
  last_status: string | null;
  last_job_ids: string[];
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface DownloadSchedulePayload {
  name: string;
  scope_type: DownloadScheduleScope;
  person_id?: number | null;
  source_slug?: string | null;
  urls?: string[];
  tool?: DownloadTool;
  interval_minutes: number;
  max_items_override?: number | null;
  enabled?: boolean;
}

export interface ScheduleRunResponse {
  schedule: DownloadSchedule;
  queued_jobs: JobRecord[];
  message: string;
}

export interface PersonDownloadSourcesSyncResponse {
  person_id: number;
  created_count: number;
  created_schedules: DownloadSchedule[];
  schedules: DownloadSchedule[];
}

export interface HubTag {
  id: number;
  name: string;
  slug: string;
  source: string;
  external_id: string | null;
  description: string;
  aliases: string[];
  category: string | null;
  local_media_count: number;
  local_people_count: number;
  external_scene_count: number;
  external_performer_count: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface HubTagCreatePayload {
  name: string;
  description?: string;
  category?: string | null;
  aliases?: string[];
}

export interface TagDetailResponse {
  tag: HubTag;
  people: Person[];
  media: MediaItem[];
  media_total: number;
}

export type TagSyncSource = 'all' | 'stash' | 'sidecar' | 'stashdb';

export interface TagSyncSourceResult {
  source: string;
  ok: boolean;
  imported: number;
  updated: number;
  links_added: number;
  message: string;
}

export interface TagsSyncResponse {
  total_imported: number;
  total_updated: number;
  total_links_added: number;
  results: TagSyncSourceResult[];
}

// ---------------------------------------------------------------------------
// Subject-First Add Flow: Babepedia + Reddit Auto-Discovery Types
// ---------------------------------------------------------------------------

export interface SubjectDiscoveryBabepediaCandidate {
  slug: string;
  display_name: string;
  thumbnail_url: string | null;
  country: string | null;
  summary: string | null;
  url: string | null;
}

export interface SubjectDiscoveryBabepediaMatch {
  slug: string;
  display_name: string;
  profile_url: string | null;
  avatar_url: string | null;
  cover_url: string | null;
  bio: string;
  birthdate: string | null;
  country: string | null;
  aliases: string[];
  gallery_portraits: string[];
  gallery_count: number;
  external_ids: Array<{
    provider: string;
    external_id: string;
    url?: string | null;
    metadata?: Record<string, unknown>;
  }>;
  source_urls: string[];
}

export interface SubjectDiscoverySubreddit {
  name: string;
  prefixed_name: string;
  url: string;
  title: string;
  description: string;
  subscribers: number;
  over18: boolean;
  match_reason: string;
  score: number;
  recommended: boolean;
}

export interface SubjectDiscoveryRedditSearchFallback {
  name: string;
  query: string;
  url: string;
  recommended: boolean;
}

export interface SubjectDiscoverySocialSource {
  source_slug: string;
  display_name: string;
  url: string;
  handle: string | null;
}

export interface SubjectDiscoveryExistingPerson {
  id: number;
  display_name: string;
  is_followed: boolean;
}

export interface SubjectDiscoveryPreviewResponse {
  query: string;
  resolved_name: string;
  babepedia: SubjectDiscoveryBabepediaMatch | null;
  babepedia_candidates: SubjectDiscoveryBabepediaCandidate[];
  reddit_subreddits: SubjectDiscoverySubreddit[];
  reddit_search_fallback: SubjectDiscoveryRedditSearchFallback | null;
  social_sources: SubjectDiscoverySocialSource[];
  existing_person: SubjectDiscoveryExistingPerson | null;
  warnings: string[];
}

export interface SubjectDiscoveryAddPayload {
  display_name: string;
  bio?: string;
  birthdate?: string | null;
  country?: string | null;
  aliases?: string[];
  babepedia_slug?: string | null;
  babepedia_profile_url?: string | null;
  avatar_url?: string | null;
  pull_babepedia: boolean;
  babepedia_max_items?: number | null;
  selected_subreddits: string[];
  include_reddit_search_fallback: boolean;
  reddit_search_url?: string | null;
  selected_social_urls: string[];
  external_ids?: Array<{
    provider: string;
    external_id: string;
    url?: string | null;
    metadata?: Record<string, unknown>;
  }>;
}

export interface SubjectDiscoveryAddResponse {
  person: Person;
  created: boolean;
  merged: boolean;
  folder_path: string;
  avatar_imported: boolean;
  queued_jobs: JobRecord[];
  staged_sources: DownloadSchedule[];
}

