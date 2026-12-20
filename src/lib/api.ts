import type {
  ClassifierTestRequest,
  ClassifierTestResponse,
  CookiesStatusResponse,
  DiscoverCategory,
  DiscoverFeedResponse,
  DiscoverFollowRequest,
  DiscoverFollowResponse,
  DiscoverProfilePreview,
  DiscoverSearchResponse,
  DownloadBatchPayload,
  HealthResponse,
  IntegrationsConfigResponse,
  IntegrationsConfigUpdatePayload,
  IntegrationTestRequest,
  IntegrationTestResponse,
  JobRecord,
  LibrarySection,
  MediaItem,
  MediaReassignPayload,
  MediaTypeFilter,
  PaginatedMediaResponse,
  PaginatedPeopleResponse,
  PeopleSortField,
  Person,
  PersonProfileResponse,
  ProvidersConfigResponse,
  ProvidersConfigUpdatePayload,
  SortDirection,
  SourceRule,
  SourcesYamlRawResponse,
  SourcesYamlValidationResponse,
  StashPersonScenesResponse,
  SystemLayoutResponse,
  TagCount,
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
      page?: number;
      pageSize?: number;
    },
  ) => {
    const query = new URLSearchParams();
    if (params?.source && params.source !== 'All') query.set('source', params.source);
    if (params?.mediaType && params.mediaType !== 'all') query.set('media_type', params.mediaType);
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
    favoritesOnly?: boolean;
    tag?: string | null;
    q?: string | null;
    shuffle?: boolean;
    seed?: number | null;
    page?: number;
    pageSize?: number;
  }) => {
    const query = new URLSearchParams();
    if (params?.personId !== undefined) query.set('person_id', String(params.personId));
    if (params?.section) query.set('library_section', params.section);
    if (params?.source && params.source !== 'All') query.set('source', params.source);
    if (params?.mediaType && params?.mediaType !== 'all') query.set('media_type', params.mediaType);
    if (params?.favoritesOnly) query.set('favorites_only', 'true');
    if (params?.tag) query.set('tag', params.tag);
    if (params?.q) query.set('q', params.q);
    if (params?.shuffle) query.set('shuffle', 'true');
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
  }) => {
    const query = new URLSearchParams();
    if (params?.category) query.set('category', params.category);
    if (params?.page) query.set('page', String(params.page));
    if (params?.hideFollowed) query.set('hide_followed', 'true');
    const suffix = query.toString() ? `?${query.toString()}` : '';
    return requestJson<DiscoverFeedResponse>(`/discover${suffix}`);
  },

  discoverSearch: (params: {
    q: string;
    providers?: string[];
    limit?: number;
    hideFollowed?: boolean;
  }) => {
    const query = new URLSearchParams();
    query.set('q', params.q);
    if (params.providers && params.providers.length > 0) {
      query.set('providers', params.providers.join(','));
    }
    if (params.limit) query.set('limit', String(params.limit));
    if (params.hideFollowed) query.set('hide_followed', 'true');
    return requestJson<DiscoverSearchResponse>(`/discover/search?${query.toString()}`);
  },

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
};

