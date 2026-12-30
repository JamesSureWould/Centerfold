import type {
  ClassifierTestRequest,
  ClassifierTestResponse,
  CookiesStatusResponse,
  DiscoverBoard,
  DiscoverBoardPayload,
  DiscoverCategory,
  DiscoverFeedResponse,
  DiscoverFilterState,
  DiscoverFollowRequest,
  DiscoverFollowResponse,
  DiscoverProfilePreview,
  DiscoverSearchResponse,
  DownloadBatchPayload,
  DownloadSchedule,
  DownloadSchedulePayload,
  DownloadSourceProfile,
  DownloadSourceProfilePayload,
  HealthResponse,
  HubTag,
  HubTagCreatePayload,
  IntegrationsConfigResponse,
  IntegrationsConfigUpdatePayload,
  IntegrationTestRequest,
  IntegrationTestResponse,
  JobRecord,
  LibraryPreferences,
  LibrarySection,
  MediaItem,
  MediaReassignPayload,
  MediaSortBy,
  MediaTypeFilter,
  PaginatedMediaResponse,
  PaginatedPeopleResponse,
  PeopleSortField,
  Person,
  PersonDownloadSourcesSyncResponse,
  PersonProfileResponse,
  ProvidersConfigResponse,
  ProvidersConfigUpdatePayload,
  ScheduleRunResponse,
  SortDirection,
  SourceRule,
  SourcesYamlRawResponse,
  SourcesYamlValidationResponse,
  StashPersonScenesResponse,
  SubjectDiscoveryAddPayload,
  SubjectDiscoveryAddResponse,
  SubjectDiscoveryPreviewResponse,
  SystemLayoutResponse,
  TagCount,
  TagDetailResponse,
  TagsSyncResponse,
  TagSyncSource,
  WhisparrActionResponse,
  WhisparrPerformerStatusResponse,
} from '../types/centerfold';

const API_BASE = '/api/v1';

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  const contentType = response.headers.get('content-type') || '';
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    if (contentType.includes('application/json')) {
      const body = (await response.json().catch(() => null)) as { detail?: string } | null;
      if (body?.detail) detail = body.detail;
    }
    throw new Error(detail);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  if (!contentType.includes('application/json')) {
    throw new Error('Backend API did not return JSON.');
  }

  return (await response.json()) as T;
}

export const centerfoldApi = {
  health: () => requestJson<HealthResponse>('/health'),
  layout: () => requestJson<SystemLayoutResponse>('/system/layout'),
  listSourceRules: () => requestJson<{ path: string; rules: SourceRule[] }>('/config/sources'),
  testClassifier: (payload: ClassifierTestRequest) =>
    requestJson<ClassifierTestResponse>('/classifier/test', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  triggerScan: (payload?: { prune_missing?: boolean; force_thumbnails?: boolean; sync?: boolean }) =>
    requestJson<JobRecord>('/scans', {
      method: 'POST',
      body: JSON.stringify(payload ?? {}),
    }),

  // Phase 3: Download Queue, Retries & Config Editors
  enqueueDownloads: (payload: DownloadBatchPayload) =>
    requestJson<JobRecord[]>('/downloads', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  listJobs: (params?: {
    limit?: number;
    jobType?: 'download' | 'scan' | 'classify' | 'thumbnail' | 'enrich';
    status?: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
    includeLogs?: boolean;
  }) => {
    const query = new URLSearchParams();
    query.set('limit', String(params?.limit ?? 50));
    if (params?.jobType) query.set('job_type', params.jobType);
    if (params?.status) query.set('status', params.status);
    if (params?.includeLogs) query.set('include_logs', 'true');
    return requestJson<JobRecord[]>(`/jobs?${query.toString()}`);
  },

  getJob: (jobId: string) => requestJson<JobRecord>(`/jobs/${encodeURIComponent(jobId)}`),

  retryJob: (jobId: string) =>
    requestJson<JobRecord>(`/jobs/${encodeURIComponent(jobId)}/retry`, {
      method: 'POST',
    }),

  cancelJob: (jobId: string) =>
    requestJson<JobRecord>(`/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: 'POST',
    }),

  getSourcesYamlRaw: () => requestJson<SourcesYamlRawResponse>('/config/sources/raw'),

  validateSourcesYaml: (content: string) =>
    requestJson<SourcesYamlValidationResponse>('/config/sources/validate', {
      method: 'POST',
      body: JSON.stringify({ content }),
    }),

  saveSourcesYaml: (content: string) =>
    requestJson<SourcesYamlValidationResponse>('/config/sources', {
      method: 'PUT',
      body: JSON.stringify({ content }),
    }),

  resetSourcesYaml: () =>
    requestJson<SourcesYamlRawResponse>('/config/sources/reset', {
      method: 'POST',
    }),

  getCookiesStatus: () => requestJson<CookiesStatusResponse>('/config/cookies'),

  saveCookies: (content: string) =>
    requestJson<CookiesStatusResponse>('/config/cookies', {
      method: 'PUT',
      body: JSON.stringify({ content }),
    }),

  deleteCookies: () =>
    requestJson<CookiesStatusResponse>('/config/cookies', {
      method: 'DELETE',
    }),

  getPreferences: () => requestJson<LibraryPreferences>('/config/preferences'),

  updatePreferences: (payload: { clip_max_duration_sec: number }) =>
    requestJson<LibraryPreferences>('/config/preferences', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  // Phase 2: Paginated People Directory & Profile
  listPeople: (params?: {
    q?: string;
    followedOnly?: boolean;
    favoritesOnly?: boolean;
    sortBy?: PeopleSortField;
    sortDir?: SortDirection;
    page?: number;
    pageSize?: number;
  }) => {
    const query = new URLSearchParams();
    if (params?.q) query.set('q', params.q);
    if (params?.followedOnly) query.set('followed_only', 'true');
    if (params?.favoritesOnly) query.set('favorites_only', 'true');
    if (params?.sortBy) query.set('sort_by', params.sortBy);
    if (params?.sortDir) query.set('sort_dir', params.sortDir);
    if (params?.page) query.set('page', String(params.page));
    if (params?.pageSize) query.set('page_size', String(params.pageSize));
    const suffix = query.toString() ? `?${query.toString()}` : '';
    return requestJson<PaginatedPeopleResponse>(`/people${suffix}`);
  },

  getPersonProfile: (
    personId: number,
    params?: {
      source?: string | null;
      mediaType?: MediaTypeFilter;
      clipMaxDurationSec?: number;
      sortBy?: MediaSortBy;
      sortDir?: SortDirection;
      seed?: number | null;
      page?: number;
      pageSize?: number;
    },
  ) => {
    const query = new URLSearchParams();
    if (params?.source && params.source !== 'All') query.set('source', params.source);
    if (params?.mediaType && params.mediaType !== 'all') query.set('media_type', params.mediaType);
    if (params?.clipMaxDurationSec) {
      query.set('clip_max_duration_sec', String(params.clipMaxDurationSec));
    }
    if (params?.sortBy) query.set('sort_by', params.sortBy);
    if (params?.sortDir) query.set('sort_dir', params.sortDir);
    if (params?.seed) query.set('seed', String(params.seed));
    if (params?.page) query.set('page', String(params.page));
    if (params?.pageSize) query.set('page_size', String(params.pageSize));
    const suffix = query.toString() ? `?${query.toString()}` : '';
    return requestJson<PersonProfileResponse>(`/people/${personId}/profile${suffix}`);
  },

  createPerson: (payload: {
    display_name: string;
    sort_name?: string;
    bio?: string;
    birthdate?: string | null;
    country?: string | null;
    is_favorite?: boolean;
    is_followed?: boolean;
    aliases?: string[];
    external_ids?: Array<{ provider: string; external_id: string; url?: string | null }>;
  }) =>
    requestJson<Person>('/people', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  updatePerson: (
    personId: number,
    payload: Partial<
      Pick<
        Person,
        'display_name' | 'sort_name' | 'bio' | 'birthdate' | 'country' | 'is_favorite' | 'is_followed'
      >
    >,
  ) =>
    requestJson<Person>(`/people/${personId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  deletePerson: (personId: number) =>
    requestJson<void>(`/people/${personId}`, {
      method: 'DELETE',
    }),

  addAlias: (personId: number, alias: string, isPrimary = false) =>
    requestJson<Person>(`/people/${personId}/aliases`, {
      method: 'POST',
      body: JSON.stringify({ alias, is_primary: isPrimary }),
    }),

  deleteAlias: (personId: number, aliasId: number) =>
    requestJson<Person>(`/people/${personId}/aliases/${aliasId}`, {
      method: 'DELETE',
    }),

  addExternalId: (
    personId: number,
    payload: { provider: string; external_id: string; url?: string | null },
  ) =>
    requestJson<Person>(`/people/${personId}/external-ids`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteExternalId: (personId: number, externalIdRowId: number) =>
    requestJson<Person>(`/people/${personId}/external-ids/${externalIdRowId}`, {
      method: 'DELETE',
    }),

  // Phase 2: Global Media Feed, Tags, Actions
  listMedia: (params?: {
    personId?: number;
    section?: LibrarySection | null;
    source?: string | null;
    mediaType?: MediaTypeFilter;
    clipMaxDurationSec?: number;
    favoritesOnly?: boolean;
    tag?: string | null;
    q?: string | null;
    sortBy?: MediaSortBy;
    sortDir?: SortDirection;
    shuffle?: boolean;
    seed?: number | null;
    page?: number;
    pageSize?: number;
  }) => {
    const query = new URLSearchParams();
    if (params?.personId !== undefined) query.set('person_id', String(params.personId));
    if (params?.section) query.set('library_section', params.section);
    if (params?.source && params.source !== 'All') query.set('source', params.source);
    if (params?.mediaType && params.mediaType !== 'all') query.set('media_type', params.mediaType);
    if (params?.clipMaxDurationSec) {
      query.set('clip_max_duration_sec', String(params.clipMaxDurationSec));
    }
    if (params?.favoritesOnly) query.set('favorites_only', 'true');
    if (params?.tag) query.set('tag', params.tag);
    if (params?.q) query.set('q', params.q);
    if (params?.sortBy) query.set('sort_by', params.sortBy);
    if (params?.sortDir) query.set('sort_dir', params.sortDir);
    if (params?.shuffle || params?.sortBy === 'random') query.set('shuffle', 'true');
    if (params?.seed) query.set('seed', String(params.seed));
    if (params?.page) query.set('page', String(params.page));
    if (params?.pageSize) query.set('page_size', String(params.pageSize));
    const suffix = query.toString() ? `?${query.toString()}` : '';
    return requestJson<PaginatedMediaResponse>(`/media${suffix}`);
  },

  listTags: () => requestJson<TagCount[]>('/tags'),

  toggleMediaFavorite: (mediaId: number, isFavorite?: boolean) =>
    requestJson<MediaItem>(`/media/${mediaId}/favorite`, {
      method: 'POST',
      body: JSON.stringify(isFavorite === undefined ? {} : { is_favorite: isFavorite }),
    }),

  addMediaTag: (mediaId: number, tag: string) =>
    requestJson<MediaItem>(`/media/${mediaId}/tags`, {
      method: 'POST',
      body: JSON.stringify({ tag }),
    }),

  removeMediaTag: (mediaId: number, tag: string) =>
    requestJson<MediaItem>(`/media/${mediaId}/tags/${encodeURIComponent(tag)}`, {
      method: 'DELETE',
    }),

  reassignMedia: (mediaId: number, payload: MediaReassignPayload) =>
    requestJson<MediaItem>(`/media/${mediaId}/reassign`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteMedia: (mediaId: number, deleteFile = true) =>
    requestJson<{ deleted_id: number; relative_path: string; file_deleted: boolean }>(
      `/media/${mediaId}?delete_file=${deleteFile ? 'true' : 'false'}`,
      { method: 'DELETE' },
    ),

  // Phase 4: MetadataProvider Discovery, Multi-Provider Search, Follow & Provider Config
  discoverFeed: (params?: {
    category?: DiscoverCategory;
    page?: number;
    hideFollowed?: boolean;
    boardId?: string | null;
    filters?: Partial<DiscoverFilterState>;
  }) => {
    const query = new URLSearchParams();
    if (params?.category) query.set('category', params.category);
    if (params?.page) query.set('page', String(params.page));
    if (params?.hideFollowed) query.set('hide_followed', 'true');
    if (params?.boardId) query.set('board_id', params.boardId);
    const f = params?.filters;
    if (f?.providers && f.providers.length > 0) query.set('providers', f.providers.join(','));
    if (f?.gender && f.gender !== 'any') query.set('gender', f.gender);
    if (f?.min_age != null) query.set('min_age', String(f.min_age));
    if (f?.max_age != null) query.set('max_age', String(f.max_age));
    if (f?.min_scenes != null && f.min_scenes > 0) query.set('min_scenes', String(f.min_scenes));
    if (f?.min_upvotes != null && f.min_upvotes > 0) query.set('min_upvotes', String(f.min_upvotes));
    if (f?.reddit_timeframe) query.set('reddit_timeframe', f.reddit_timeframe);
    if (f?.subreddits && f.subreddits.length > 0) query.set('subreddits', f.subreddits.join(','));
    if (f?.sort_by) query.set('sort_by', f.sort_by);
    const suffix = query.toString() ? `?${query.toString()}` : '';
    return requestJson<DiscoverFeedResponse>(`/discover${suffix}`);
  },

  discoverSearch: (params: {
    q: string;
    providers?: string[];
    limit?: number;
    hideFollowed?: boolean;
    filters?: Partial<DiscoverFilterState>;
  }) => {
    const query = new URLSearchParams();
    query.set('q', params.q);
    const provs = params.providers?.length ? params.providers : params.filters?.providers;
    if (provs && provs.length > 0) {
      query.set('providers', provs.join(','));
    }
    if (params.limit) query.set('limit', String(params.limit));
    if (params.hideFollowed) query.set('hide_followed', 'true');
    const f = params.filters;
    if (f?.gender && f.gender !== 'any') query.set('gender', f.gender);
    if (f?.min_age != null) query.set('min_age', String(f.min_age));
    if (f?.max_age != null) query.set('max_age', String(f.max_age));
    if (f?.min_scenes != null && f.min_scenes > 0) query.set('min_scenes', String(f.min_scenes));
    if (f?.min_upvotes != null && f.min_upvotes > 0) query.set('min_upvotes', String(f.min_upvotes));
    return requestJson<DiscoverSearchResponse>(`/discover/search?${query.toString()}`);
  },

  listDiscoverBoards: () => requestJson<DiscoverBoard[]>('/discover/boards'),

  createDiscoverBoard: (payload: DiscoverBoardPayload) =>
    requestJson<DiscoverBoard>('/discover/boards', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  updateDiscoverBoard: (boardId: string, payload: Partial<DiscoverBoardPayload>) =>
    requestJson<DiscoverBoard>(`/discover/boards/${encodeURIComponent(boardId)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  deleteDiscoverBoard: (boardId: string) =>
    requestJson<void>(`/discover/boards/${encodeURIComponent(boardId)}`, {
      method: 'DELETE',
    }),

  resetDiscoverBoards: () =>
    requestJson<DiscoverBoard[]>('/discover/boards/reset', {
      method: 'POST',
    }),

  discoverPreviewProfile: (
    providerKey: string,
    externalId: string,
    params?: { resolvedProvider?: string | null; resolvedExternalId?: string | null },
  ) => {
    const query = new URLSearchParams();
    if (params?.resolvedProvider) query.set('resolved_provider', params.resolvedProvider);
    if (params?.resolvedExternalId) query.set('resolved_external_id', params.resolvedExternalId);
    const suffix = query.toString() ? `?${query.toString()}` : '';
    return requestJson<DiscoverProfilePreview>(
      `/discover/profile/${encodeURIComponent(providerKey)}/${encodeURIComponent(externalId)}${suffix}`,
    );
  },

  followDiscoveredSubject: (payload: DiscoverFollowRequest) =>
    requestJson<DiscoverFollowResponse>('/discover/follow', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getProvidersConfig: () => requestJson<ProvidersConfigResponse>('/config/providers'),

  updateProvidersConfig: (payload: ProvidersConfigUpdatePayload) =>
    requestJson<ProvidersConfigResponse>('/config/providers', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  // External Integrations: Stash (GraphQL) & Whisparr (REST v3)
  getIntegrationsConfig: () => requestJson<IntegrationsConfigResponse>('/config/integrations'),

  updateIntegrationsConfig: (payload: IntegrationsConfigUpdatePayload) =>
    requestJson<IntegrationsConfigResponse>('/config/integrations', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  testStashConnection: (payload?: IntegrationTestRequest) =>
    requestJson<IntegrationTestResponse>('/integrations/stash/test', {
      method: 'POST',
      body: JSON.stringify(payload ?? {}),
    }),

  testWhisparrConnection: (payload?: IntegrationTestRequest) =>
    requestJson<IntegrationTestResponse>('/integrations/whisparr/test', {
      method: 'POST',
      body: JSON.stringify(payload ?? {}),
    }),

  getPersonStashScenes: (personId: number, params?: { page?: number; perPage?: number }) => {
    const query = new URLSearchParams();
    if (params?.page) query.set('page', String(params.page));
    if (params?.perPage) query.set('per_page', String(params.perPage));
    const suffix = query.toString() ? `?${query.toString()}` : '';
    return requestJson<StashPersonScenesResponse>(`/people/${personId}/stash/scenes${suffix}`);
  },

  getPersonWhisparrStatus: (personId: number) =>
    requestJson<WhisparrPerformerStatusResponse>(`/people/${personId}/whisparr/status`),

  monitorPersonInWhisparr: (
    personId: number,
    payload?: { root_folder_path?: string; quality_profile_id?: number; search_on_add?: boolean },
  ) =>
    requestJson<WhisparrActionResponse>(`/people/${personId}/whisparr/monitor`, {
      method: 'POST',
      body: JSON.stringify(payload ?? {}),
    }),

  triggerWhisparrMissingSearch: (personId: number) =>
    requestJson<WhisparrActionResponse>(`/people/${personId}/whisparr/search`, {
      method: 'POST',
    }),

  // Per-Source Download Settings (/config/download_profiles.json)
  listDownloadProfiles: () =>
    requestJson<DownloadSourceProfile[]>('/config/download-profiles'),

  createDownloadProfile: (payload: DownloadSourceProfilePayload) =>
    requestJson<DownloadSourceProfile>('/config/download-profiles', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  updateDownloadProfile: (slug: string, payload: DownloadSourceProfilePayload) =>
    requestJson<DownloadSourceProfile>(
      `/config/download-profiles/${encodeURIComponent(slug)}`,
      {
        method: 'PUT',
        body: JSON.stringify(payload),
      },
    ),

  deleteDownloadProfile: (slug: string) =>
    requestJson<void>(`/config/download-profiles/${encodeURIComponent(slug)}`, {
      method: 'DELETE',
    }),

  resetDownloadProfiles: () =>
    requestJson<DownloadSourceProfile[]>('/config/download-profiles/reset', {
      method: 'POST',
    }),

  // Download Scheduler & Per-Person Auto-Populated Download Sources
  listDownloadSchedules: (personId?: number) =>
    requestJson<DownloadSchedule[]>(
      personId != null ? `/schedules?person_id=${personId}` : '/schedules',
    ),

  listPersonDownloadSources: (personId: number) =>
    requestJson<DownloadSchedule[]>(`/people/${personId}/download-sources`),

  syncPersonDownloadSources: (personId: number) =>
    requestJson<PersonDownloadSourcesSyncResponse>(
      `/people/${personId}/download-sources/sync`,
      { method: 'POST' },
    ),

  createDownloadSchedule: (payload: DownloadSchedulePayload) =>
    requestJson<DownloadSchedule>('/schedules', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  updateDownloadSchedule: (
    scheduleId: number,
    payload: Partial<DownloadSchedulePayload>,
  ) =>
    requestJson<DownloadSchedule>(`/schedules/${scheduleId}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  deleteDownloadSchedule: (scheduleId: number) =>
    requestJson<void>(`/schedules/${scheduleId}`, {
      method: 'DELETE',
    }),

  runDownloadScheduleNow: (scheduleId: number) =>
    requestJson<ScheduleRunResponse>(`/schedules/${scheduleId}/run`, {
      method: 'POST',
    }),

  // Unified Multi-Source Tags Hub
  listHubTags: (params?: {
    source?: string;
    q?: string;
    sortBy?: 'count' | 'name' | 'stash_scenes';
    limit?: number;
  }) => {
    const query = new URLSearchParams();
    if (params?.source && params.source !== 'all') query.set('source', params.source);
    if (params?.q) query.set('q', params.q);
    if (params?.sortBy) query.set('sort_by', params.sortBy);
    if (params?.limit) query.set('limit', String(params.limit));
    const suffix = query.toString() ? `?${query.toString()}` : '';
    return requestJson<HubTag[]>(`/tags/hub${suffix}`);
  },

  createHubTag: (payload: HubTagCreatePayload) =>
    requestJson<HubTag>('/tags', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteHubTag: (tagId: number) =>
    requestJson<void>(`/tags/${tagId}`, {
      method: 'DELETE',
    }),

  syncHubTags: (sources: TagSyncSource[] = ['all']) =>
    requestJson<TagsSyncResponse>('/tags/sync', {
      method: 'POST',
      body: JSON.stringify({ sources }),
    }),

  getHubTagDetail: (tagSlug: string, limit = 48) =>
    requestJson<TagDetailResponse>(
      `/tags/${encodeURIComponent(tagSlug)}/detail?limit=${limit}`,
    ),

  // Subject-First Add Flow: Babepedia + Reddit Subreddit Auto-Discovery
  previewSubjectDiscovery: (payload: {
    name: string;
    babepedia_slug?: string | null;
    max_subreddits?: number;
  }) =>
    requestJson<SubjectDiscoveryPreviewResponse>('/people/discover-preview', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  addSubjectWithDiscovery: (payload: SubjectDiscoveryAddPayload) =>
    requestJson<SubjectDiscoveryAddResponse>('/people/discover-add', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};


