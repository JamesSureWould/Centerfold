import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import {
  Compass,
  Download,
  Inbox,
  Layers,
  LayoutGrid,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Search,
  Settings,
  Tag,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import { AddDownloadModal } from './components/AddDownloadModal';
import { AddSubjectModal } from './components/AddSubjectModal';
import { ArchitectureView } from './components/ArchitectureView';
import { ClassifierView } from './components/ClassifierView';
import { CookiesSettingsView } from './components/CookiesSettingsView';
import { DiscoverView } from './components/DiscoverView';
import { DownloadProfilesView } from './components/DownloadProfilesView';
import { DownloadsView } from './components/DownloadsView';
import { FeedView, type FeedScope } from './components/FeedView';
import { IntegrationsSettingsView } from './components/IntegrationsSettingsView';
import { LibraryPreferencesView } from './components/LibraryPreferencesView';
import { Lightbox } from './components/Lightbox';
import { PeopleDirectoryView } from './components/PeopleDirectoryView';
import { PersonProfilePage } from './components/PersonProfilePage';
import { ProvidersSettingsView } from './components/ProvidersSettingsView';
import { ScannerView } from './components/ScannerView';
import { SourcesYamlEditorView } from './components/SourcesYamlEditorView';
import { SubjectDrawer } from './components/SubjectDrawer';
import { TagsView } from './components/TagsView';
import { centerfoldApi } from './lib/api';
import {
  buildRouteHref,
  downloadsTabHref,
  isModifiedClick,
  parseLocation,
  personHref,
  pushRouteUrl,
  sectionHref,
  settingsTabHref,
  type DownloadsSubTab,
  type PrimarySection,
  type SettingsSubTab,
} from './lib/router';
import {
  buildFallbackLayout,
  buildPreviewDiscoverProfile,
  buildPreviewStashScenes,
  buildPreviewWhisparrStatus,
  DEFAULT_SOURCE_RULES,
  DEFAULT_SOURCES_YAML_TEXT,
  detectPreviewDownloadSourcesForPerson,
  FALLBACK_HEALTH,
  INITIAL_PREVIEW_DISCOVER_BOARDS,
  INITIAL_PREVIEW_DISCOVER_CARDS,
  INITIAL_PREVIEW_DOWNLOAD_JOBS,
  INITIAL_PREVIEW_DOWNLOAD_PROFILES,
  INITIAL_PREVIEW_HUB_TAGS,
  INITIAL_PREVIEW_INTEGRATIONS_CONFIG,
  INITIAL_PREVIEW_MEDIA,
  INITIAL_PREVIEW_PEOPLE,
  INITIAL_PREVIEW_PROVIDERS_CONFIG,
  INITIAL_PREVIEW_SCHEDULES,
  runLocalStage1Classifier,
} from './lib/sampleData';
import type {
  ClassifierTestRequest,
  ClassifierTestResponse,
  CookiesStatusResponse,
  DiscoverBoard,
  DiscoverBoardPayload,
  DiscoverCard,
  DiscoverCategory,
  DiscoverFilterState,
  DiscoverFollowResponse,
  DiscoverProfilePreview,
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
  MediaItem,
  MediaReassignPayload,
  MediaSortBy,
  MediaTypeFilter,
  MediaViewMode,
  PeopleSortField,
  Person,
  PersonDownloadSourcesSyncResponse,
  ProviderMeta,
  ProvidersConfigResponse,
  ProvidersConfigUpdatePayload,
  ScheduleRunResponse,
  SortDirection,
  SourceBucket,
  SourceRule,
  SourcesYamlValidationResponse,
  StashPersonScenesResponse,
  SubjectDiscoveryAddPayload,
  SubjectDiscoveryPreviewResponse,
  SystemLayoutResponse,
  TagCount,
  TagDetailResponse,
  TagsSyncResponse,
  TagSyncSource,
  WhisparrActionResponse,
  WhisparrPerformerStatusResponse,
} from './types/centerfold';

function seededShuffle<T>(arr: T[], seed: number): T[] {
  const copy = [...arr];
  let s = seed % 2147483647;
  if (s <= 0) s += 2147483646;
  for (let i = copy.length - 1; i > 0; i--) {
    s = (s * 16807) % 2147483647;
    const j = s % (i + 1);
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

function getMediaOriginalSortKey(item: MediaItem): string {
  if (item.captured_date && item.captured_date.trim()) {
    return item.captured_date.trim();
  }
  if (typeof item.file_mtime === 'number' && item.file_mtime > 0) {
    return new Date(item.file_mtime * 1000).toISOString();
  }
  return item.created_at;
}

function sortMediaItemsLocally(
  items: MediaItem[],
  sortBy: MediaSortBy,
  sortDir: SortDirection,
  seed: number | null,
): MediaItem[] {
  if (sortBy === 'random') {
    return seededShuffle(items, seed ?? 1);
  }
  const factor = sortDir === 'asc' ? 1 : -1;
  return [...items].sort((a, b) => {
    const keyA = sortBy === 'original_date' ? getMediaOriginalSortKey(a) : a.created_at;
    const keyB = sortBy === 'original_date' ? getMediaOriginalSortKey(b) : b.created_at;
    const cmp = keyA.localeCompare(keyB);
    if (cmp !== 0) return cmp * factor;
    return (a.id - b.id) * factor;
  });
}

const CLIP_MAX_DURATION_STORAGE_KEY = 'centerfold.clip_max_duration_sec';
const DEFAULT_CLIP_MAX_DURATION_SEC = 60;
const RAIL_COLLAPSED_STORAGE_KEY = 'centerfold.rail_collapsed';
const MEDIA_VIEW_MODE_STORAGE_KEY = 'centerfold.view_mode';
const DISCOVER_VIEW_MODE_STORAGE_KEY = 'centerfold.discover_view_mode';

function clampClipDurationSec(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_CLIP_MAX_DURATION_SEC;
  return Math.max(5, Math.min(3600, Math.round(value)));
}

function readStoredClipMaxDuration(): number {
  try {
    const raw = window.localStorage.getItem(CLIP_MAX_DURATION_STORAGE_KEY);
    if (!raw) return DEFAULT_CLIP_MAX_DURATION_SEC;
    return clampClipDurationSec(Number.parseInt(raw, 10));
  } catch {
    return DEFAULT_CLIP_MAX_DURATION_SEC;
  }
}

function readStoredBool(key: string, fallback = false): boolean {
  try {
    const raw = window.localStorage.getItem(key);
    if (raw === null) return fallback;
    return raw === '1' || raw === 'true';
  } catch {
    return fallback;
  }
}

function readStoredViewMode(key: string, fallback: MediaViewMode = 'masonry'): MediaViewMode {
  try {
    const raw = window.localStorage.getItem(key);
    return raw === 'feed' || raw === 'masonry' ? raw : fallback;
  } catch {
    return fallback;
  }
}

function isLocalMediaClip(item: MediaItem, clipMaxDurationSec: number): boolean {
  if (item.media_type === 'gif') return true;
  if (item.media_type === 'video') {
    return item.duration_sec === null || item.duration_sec < clipMaxDurationSec;
  }
  return false;
}

function isLocalMediaLongVideo(item: MediaItem, clipMaxDurationSec: number): boolean {
  return (
    item.media_type === 'video' &&
    item.duration_sec !== null &&
    item.duration_sec >= clipMaxDurationSec
  );
}

function matchesMediaTypeFilter(
  item: MediaItem,
  filter: MediaTypeFilter,
  clipMaxDurationSec: number,
): boolean {
  if (filter === 'all') return true;
  if (filter === 'photos') return item.media_type === 'image';
  if (filter === 'clips') return isLocalMediaClip(item, clipMaxDurationSec);
  if (filter === 'videos') return isLocalMediaLongVideo(item, clipMaxDurationSec);
  return true;
}

const EMPTY_DISCOVER_FILTERS: DiscoverFilterState = {
  providers: [],
  gender: 'any',
  min_age: null,
  max_age: null,
  min_scenes: null,
  min_upvotes: null,
  reddit_timeframe: null,
  subreddits: [],
  sort_by: null,
};

function boardToFilterState(board: DiscoverBoard): DiscoverFilterState {
  return {
    providers: [...board.providers],
    gender: board.gender,
    min_age: board.min_age,
    max_age: board.max_age,
    min_scenes: board.min_scenes,
    min_upvotes: board.min_upvotes,
    reddit_timeframe: board.reddit_timeframe,
    subreddits: [...board.subreddits],
    sort_by: board.sort_by,
  };
}

export default function App() {
  const [initialRoute] = useState(() => parseLocation());
  const [section, setSection] = useState<PrimarySection>(initialRoute.section);
  const [settingsTab, setSettingsTab] = useState<SettingsSubTab>(initialRoute.settingsTab);
  const [downloadsTab, setDownloadsTab] = useState<DownloadsSubTab>(initialRoute.downloadsTab);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [railCollapsed, setRailCollapsed] = useState<boolean>(() =>
    readStoredBool(RAIL_COLLAPSED_STORAGE_KEY, false),
  );
  const [mediaViewMode, setMediaViewMode] = useState<MediaViewMode>(() =>
    readStoredViewMode(MEDIA_VIEW_MODE_STORAGE_KEY, 'masonry'),
  );
  const [discoverViewMode, setDiscoverViewMode] = useState<MediaViewMode>(() =>
    readStoredViewMode(DISCOVER_VIEW_MODE_STORAGE_KEY, 'masonry'),
  );
  const [globalSearchDraft, setGlobalSearchDraft] = useState('');
  const globalSearchInputRef = useRef<HTMLInputElement | null>(null);

  // Backend connectivity & system state
  const [backendConnected, setBackendConnected] = useState(false);
  const [backendChecked, setBackendChecked] = useState(false);
  const [health, setHealth] = useState<HealthResponse>(FALLBACK_HEALTH);
  const [layout, setLayout] = useState<SystemLayoutResponse>(() =>
    buildFallbackLayout(INITIAL_PREVIEW_PEOPLE, INITIAL_PREVIEW_MEDIA.length),
  );
  const [rules, setRules] = useState<SourceRule[]>(DEFAULT_SOURCE_RULES);

  // Local preview stores (used seamlessly when running Vite without FastAPI)
  const [localPeople, setLocalPeople] = useState<Person[]>(INITIAL_PREVIEW_PEOPLE);
  const [localMedia, setLocalMedia] = useState<MediaItem[]>(INITIAL_PREVIEW_MEDIA);

  // Backend-fetched directories & feeds
  const [allPeopleOptions, setAllPeopleOptions] = useState<Person[]>(INITIAL_PREVIEW_PEOPLE);
  const [peoplePageData, setPeoplePageData] = useState<{
    items: Person[];
    total: number;
    page: number;
    totalPages: number;
  }>({
    items: INITIAL_PREVIEW_PEOPLE,
    total: INITIAL_PREVIEW_PEOPLE.length,
    page: 1,
    totalPages: 1,
  });
  const [peopleLoading, setPeopleLoading] = useState(true);

  // People directory filters
  const [peopleSearch, setPeopleSearch] = useState('');
  const [peopleFollowedOnly, setPeopleFollowedOnly] = useState(false);
  const [peopleSortBy, setPeopleSortBy] = useState<PeopleSortField>('name');
  const [peopleSortDir, setPeopleSortDir] = useState<SortDirection>('asc');
  const [peoplePage, setPeoplePage] = useState(1);

  // Selected Person Profile page state
  const [activePersonId, setActivePersonId] = useState<number | null>(initialRoute.personId);
  const [profilePerson, setProfilePerson] = useState<Person | null>(null);
  const [profileSources, setProfileSources] = useState<SourceBucket[]>([]);
  const [profileMedia, setProfileMedia] = useState<MediaItem[]>([]);
  const [profileMediaTotal, setProfileMediaTotal] = useState(0);
  const [profileMediaPage, setProfileMediaPage] = useState(1);
  const [profileMediaTotalPages, setProfileMediaTotalPages] = useState(1);
  const [profileSourceFilter, setProfileSourceFilter] = useState<string>('All');
  const [profileMediaType, setProfileMediaType] = useState<MediaTypeFilter>('all');
  const [profileSortBy, setProfileSortBy] = useState<MediaSortBy>('date_added');
  const [profileSortDir, setProfileSortDir] = useState<SortDirection>('desc');
  const [profileShuffleSeed, setProfileShuffleSeed] = useState<number | null>(null);
  const [profileLoading, setProfileLoading] = useState(initialRoute.personId !== null);

  // Feed & Unsorted state
  const [feedScope, setFeedScope] = useState<FeedScope>('all');
  const [feedMediaType, setFeedMediaType] = useState<MediaTypeFilter>('all');
  const [clipMaxDurationSec, setClipMaxDurationSec] = useState<number>(readStoredClipMaxDuration);
  const [feedTag, setFeedTag] = useState(initialRoute.feedTag);
  const [feedSearch, setFeedSearch] = useState('');
  const [feedSortBy, setFeedSortBy] = useState<MediaSortBy>('date_added');
  const [feedSortDir, setFeedSortDir] = useState<SortDirection>('desc');
  const [feedShuffleSeed, setFeedShuffleSeed] = useState<number | null>(null);
  const [feedPage, setFeedPage] = useState(1);
  const [feedItems, setFeedItems] = useState<MediaItem[]>(INITIAL_PREVIEW_MEDIA);
  const [feedTotal, setFeedTotal] = useState(INITIAL_PREVIEW_MEDIA.length);
  const [feedTotalPages, setFeedTotalPages] = useState(1);
  const [feedLoading, setFeedLoading] = useState(true);
  const [tags, setTags] = useState<TagCount[]>([]);

  // Scanner & Background Worker state
  const [activeJob, setActiveJob] = useState<JobRecord | null>(null);
  const [recentJobs, setRecentJobs] = useState<JobRecord[]>([]);
  const [scanning, setScanning] = useState(false);

  // Phase 3: Download Queue & Config state
  const [downloadJobs, setDownloadJobs] = useState<JobRecord[]>(INITIAL_PREVIEW_DOWNLOAD_JOBS);
  const [expandedJobLogs, setExpandedJobLogs] = useState<Record<string, JobRecord>>({});
  const [downloadsLoading, setDownloadsLoading] = useState(false);
  const [addDownloadOpen, setAddDownloadOpen] = useState(false);
  const [sourcesYamlPath, setSourcesYamlPath] = useState('/config/sources.yaml');
  const [sourcesYamlContent, setSourcesYamlContent] = useState(DEFAULT_SOURCES_YAML_TEXT);
  const [cookiesStatus, setCookiesStatus] = useState<CookiesStatusResponse>({
    exists: false,
    path: '/config/cookies.txt',
    size_bytes: 0,
    cookie_count: 0,
    domain_count: 0,
    domains: [],
    modified_at: null,
  });

  // Phase 4: MetadataProviders & Discover Tab state
  const [providersConfig, setProvidersConfig] = useState<ProvidersConfigResponse>(
    INITIAL_PREVIEW_PROVIDERS_CONFIG,
  );
  const [discoverCards, setDiscoverCards] = useState<DiscoverCard[]>(INITIAL_PREVIEW_DISCOVER_CARDS);
  const [discoverCategory, setDiscoverCategory] = useState<DiscoverCategory>('all');
  const [discoverPage, setDiscoverPage] = useState(1);
  const [discoverHideFollowed, setDiscoverHideFollowed] = useState(false);
  const [discoverSearchQuery, setDiscoverSearchQuery] = useState('');
  const [discoverLoading, setDiscoverLoading] = useState(false);
  const [discoverWarnings, setDiscoverWarnings] = useState<string[]>([]);
  const [discoverBoards, setDiscoverBoards] = useState<DiscoverBoard[]>(
    INITIAL_PREVIEW_DISCOVER_BOARDS,
  );
  const [activeDiscoverBoardId, setActiveDiscoverBoardId] = useState<string | null>(null);
  const [discoverFilters, setDiscoverFilters] =
    useState<DiscoverFilterState>(EMPTY_DISCOVER_FILTERS);
  const [discoverProviders, setDiscoverProviders] = useState<ProviderMeta[]>([
    {
      provider_key: 'tmdb',
      display_name: 'TMDB (Celebs & Models)',
      category: 'celebs',
      enabled: true,
      configured: true,
      supports_trending: true,
    },
    {
      provider_key: 'babepedia',
      display_name: 'Babepedia (Models & Glamour)',
      category: 'models',
      enabled: true,
      configured: true,
      supports_trending: true,
    },
    {
      provider_key: 'stashdb',
      display_name: 'StashDB (Adult)',
      category: 'adult',
      enabled: true,
      configured: true,
      supports_trending: true,
    },
    {
      provider_key: 'reddit',
      display_name: 'Reddit Visual Feed',
      category: 'reddit',
      enabled: true,
      configured: true,
      supports_trending: true,
    },
  ]);

  // External Integrations (Stash & Whisparr) state
  const [integrationsConfig, setIntegrationsConfig] = useState<IntegrationsConfigResponse>(
    INITIAL_PREVIEW_INTEGRATIONS_CONFIG,
  );
  const [profileStashScenes, setProfileStashScenes] = useState<StashPersonScenesResponse | null>(null);
  const [profileStashPage, setProfileStashPage] = useState(1);
  const [profileStashLoading, setProfileStashLoading] = useState(false);
  const [profileWhisparrStatus, setProfileWhisparrStatus] =
    useState<WhisparrPerformerStatusResponse | null>(null);
  const [profileWhisparrLoading, setProfileWhisparrLoading] = useState(false);
  const [previewWhisparrOverrides, setPreviewWhisparrOverrides] = useState<
    Record<number, 'monitored' | 'unmonitored'>
  >({});

  // Per-Source Download Settings, Download Scheduler & Multi-Source Tags Hub state
  const [downloadProfiles, setDownloadProfiles] = useState<DownloadSourceProfile[]>(
    INITIAL_PREVIEW_DOWNLOAD_PROFILES,
  );
  const [downloadSchedules, setDownloadSchedules] = useState<DownloadSchedule[]>(
    INITIAL_PREVIEW_SCHEDULES,
  );
  const [hubTags, setHubTags] = useState<HubTag[]>(INITIAL_PREVIEW_HUB_TAGS);
  const [hubTagsLoading, setHubTagsLoading] = useState(false);

  // Modals, Drawers & Lightbox
  const [identityDrawerPersonId, setIdentityDrawerPersonId] = useState<number | null>(null);
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [addModalInitialQuery, setAddModalInitialQuery] = useState('');
  const [discoveryToast, setDiscoveryToast] = useState<string | null>(null);
  const [lightboxItems, setLightboxItems] = useState<MediaItem[]>([]);
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);

  useEffect(() => {
    if (!discoveryToast) return;
    const t = window.setTimeout(() => setDiscoveryToast(null), 6500);
    return () => window.clearTimeout(t);
  }, [discoveryToast]);

  // ---------------------------------------------------------------------------
  // Initial system probe
  // ---------------------------------------------------------------------------
  const probeSystem = useCallback(async () => {
    try {
      const [
        h,
        lay,
        sourcesRaw,
        scanJobs,
        dlJobs,
        peopleOpts,
        tagList,
        cookiesInfo,
        provCfg,
        intCfg,
        boardsList,
        profilesList,
        schedulesList,
        hubTagList,
        prefs,
      ] = await Promise.all([
        centerfoldApi.health(),
        centerfoldApi.layout(),
        centerfoldApi.getSourcesYamlRaw(),
        centerfoldApi.listJobs({ limit: 15, jobType: 'scan' }),
        centerfoldApi.listJobs({ limit: 50, jobType: 'download' }),
        centerfoldApi.listPeople({ page: 1, pageSize: 200, sortBy: 'name', sortDir: 'asc' }),
        centerfoldApi.listTags(),
        centerfoldApi.getCookiesStatus(),
        centerfoldApi.getProvidersConfig(),
        centerfoldApi.getIntegrationsConfig(),
        centerfoldApi.listDiscoverBoards().catch(() => INITIAL_PREVIEW_DISCOVER_BOARDS),
        centerfoldApi.listDownloadProfiles().catch(() => INITIAL_PREVIEW_DOWNLOAD_PROFILES),
        centerfoldApi.listDownloadSchedules().catch(() => []),
        centerfoldApi.listHubTags({ limit: 250 }).catch(() => []),
        centerfoldApi.getPreferences().catch(() => null),
      ]);
      setHealth(h);
      setLayout(lay);
      setRules(sourcesRaw.rules);
      setSourcesYamlPath(sourcesRaw.path);
      setSourcesYamlContent(sourcesRaw.content);
      setRecentJobs(scanJobs);
      setDownloadJobs(dlJobs);
      setAllPeopleOptions(peopleOpts.items);
      setTags(tagList);
      setCookiesStatus(cookiesInfo);
      setProvidersConfig(provCfg);
      setIntegrationsConfig(intCfg);
      setDiscoverBoards(boardsList);
      setDownloadProfiles(profilesList);
      setDownloadSchedules(schedulesList);
      setHubTags(hubTagList);
      if (prefs?.clip_max_duration_sec) {
        const clamped = clampClipDurationSec(prefs.clip_max_duration_sec);
        setClipMaxDurationSec(clamped);
        try {
          window.localStorage.setItem(CLIP_MAX_DURATION_STORAGE_KEY, String(clamped));
        } catch {
          // ignore storage quota errors
        }
      }
      setBackendConnected(true);
    } catch {
      setBackendConnected(false);
    } finally {
      setBackendChecked(true);
    }
  }, []);

  const handleChangeClipMaxDuration = useCallback(
    async (nextSec: number) => {
      const clamped = clampClipDurationSec(nextSec);
      setClipMaxDurationSec(clamped);
      setFeedPage(1);
      setProfileMediaPage(1);
      try {
        window.localStorage.setItem(CLIP_MAX_DURATION_STORAGE_KEY, String(clamped));
      } catch {
        // ignore storage quota errors
      }
      if (backendConnected) {
        await centerfoldApi.updatePreferences({ clip_max_duration_sec: clamped });
      }
    },
    [backendConnected],
  );

  useEffect(() => {
    void probeSystem();
  }, [probeSystem]);

  // ---------------------------------------------------------------------------
  // Sync local preview tags & layout when standalone
  // ---------------------------------------------------------------------------
  useEffect(() => {
    if (backendConnected) return;
    setAllPeopleOptions(localPeople);
    setLayout(buildFallbackLayout(localPeople, localMedia.length));
    const tagMap = new Map<string, number>();
    for (const item of localMedia) {
      for (const t of item.tags) {
        tagMap.set(t, (tagMap.get(t) ?? 0) + 1);
      }
    }
    setTags(
      Array.from(tagMap.entries())
        .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
        .map(([name, count], idx) => ({ id: idx + 1, name, slug: name, count })),
    );
  }, [backendConnected, localPeople, localMedia]);

  // ---------------------------------------------------------------------------
  // Load Paginated People Directory
  // ---------------------------------------------------------------------------
  const loadPeople = useCallback(async () => {
    setPeopleLoading(true);
    if (backendConnected) {
      try {
        const res = await centerfoldApi.listPeople({
          q: peopleSearch || undefined,
          followedOnly: peopleFollowedOnly,
          sortBy: peopleSortBy,
          sortDir: peopleSortDir,
          page: peoplePage,
          pageSize: 24,
        });
        setPeoplePageData({
          items: res.items,
          total: res.total,
          page: res.page,
          totalPages: res.total_pages,
        });
      } finally {
        setPeopleLoading(false);
      }
      return;
    }

    const q = peopleSearch.trim().toLowerCase();
    const filtered = localPeople.filter((p) => {
      if (peopleFollowedOnly && !p.is_followed) return false;
      if (!q) return true;
      return (
        p.display_name.toLowerCase().includes(q) ||
        p.aliases.some((a) => a.alias.toLowerCase().includes(q)) ||
        p.external_ids.some((e) => e.external_id.toLowerCase().includes(q))
      );
    });
    const sorted = [...filtered].sort((a, b) => {
      let cmp = 0;
      if (peopleSortBy === 'media_count') {
        cmp = a.media_counts.total - b.media_counts.total;
      } else if (peopleSortBy === 'updated_at') {
        cmp = a.updated_at.localeCompare(b.updated_at);
      } else {
        cmp = a.sort_name.localeCompare(b.sort_name);
      }
      return peopleSortDir === 'desc' ? -cmp : cmp;
    });
    setPeoplePageData({
      items: sorted,
      total: sorted.length,
      page: 1,
      totalPages: 1,
    });
    setPeopleLoading(false);
  }, [
    backendConnected,
    localPeople,
    peopleSearch,
    peopleFollowedOnly,
    peopleSortBy,
    peopleSortDir,
    peoplePage,
  ]);

  useEffect(() => {
    void loadPeople();
  }, [loadPeople]);

  // ---------------------------------------------------------------------------
  // Load Global Feed / Unsorted View
  // ---------------------------------------------------------------------------
  const loadFeed = useCallback(async () => {
    const isUnsortedView = section === 'unsorted';
    const effectiveSection = isUnsortedView
      ? 'unsorted'
      : feedScope === 'artists'
        ? 'artists'
        : feedScope === 'unsorted'
          ? 'unsorted'
          : null;
    const effectiveFavorites = !isUnsortedView && feedScope === 'favorites';

    setFeedLoading(true);
    if (backendConnected) {
      try {
        const res = await centerfoldApi.listMedia({
          section: effectiveSection,
          mediaType: feedMediaType,
          clipMaxDurationSec,
          favoritesOnly: effectiveFavorites,
          tag: isUnsortedView ? null : feedTag || null,
          q: feedSearch || null,
          sortBy: feedSortBy,
          sortDir: feedSortDir,
          shuffle: feedSortBy === 'random',
          seed: feedSortBy === 'random' ? feedShuffleSeed : null,
          page: feedPage,
          pageSize: 48,
        });
        setFeedItems(res.items);
        setFeedTotal(res.total);
        setFeedTotalPages(res.total_pages);
      } finally {
        setFeedLoading(false);
      }
      return;
    }

    const q = feedSearch.trim().toLowerCase();
    let filtered = localMedia.filter((item) => {
      if (effectiveSection && item.library_section !== effectiveSection) return false;
      if (effectiveFavorites && !item.is_favorite) return false;
      if (!matchesMediaTypeFilter(item, feedMediaType, clipMaxDurationSec)) return false;
      if (!isUnsortedView && feedTag && !item.tags.includes(feedTag)) return false;
      if (q) {
        const hay = `${item.filename} ${item.person_name ?? ''} ${item.artist_name ?? ''} ${item.source_name ?? ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    filtered = sortMediaItemsLocally(filtered, feedSortBy, feedSortDir, feedShuffleSeed);

    setFeedItems(filtered);
    setFeedTotal(filtered.length);
    setFeedTotalPages(1);
    setFeedLoading(false);
  }, [
    backendConnected,
    localMedia,
    section,
    feedScope,
    feedMediaType,
    clipMaxDurationSec,
    feedTag,
    feedSearch,
    feedSortBy,
    feedSortDir,
    feedShuffleSeed,
    feedPage,
  ]);

  useEffect(() => {
    void loadFeed();
  }, [loadFeed]);

  // ---------------------------------------------------------------------------
  // Load Active Person Profile
  // ---------------------------------------------------------------------------
  const loadPersonProfile = useCallback(async () => {
    if (activePersonId === null) {
      setProfilePerson(null);
      return;
    }
    const effectiveSource =
      profileSourceFilter === '__stash_scenes__' ? 'All' : profileSourceFilter;

    setProfileLoading(true);
    if (backendConnected) {
      try {
        const res = await centerfoldApi.getPersonProfile(activePersonId, {
          source: effectiveSource,
          mediaType: profileMediaType,
          clipMaxDurationSec,
          sortBy: profileSortBy,
          sortDir: profileSortDir,
          seed: profileSortBy === 'random' ? profileShuffleSeed : null,
          page: profileMediaPage,
          pageSize: 48,
        });
        setProfilePerson(res.person);
        setProfileSources(res.sources);
        setProfileMedia(res.media.items);
        setProfileMediaTotal(res.media.total);
        setProfileMediaTotalPages(res.media.total_pages);
      } catch {
        setActivePersonId(null);
        setProfilePerson(null);
        pushRouteUrl('/people', true);
      } finally {
        setProfileLoading(false);
      }
      return;
    }

    // Wait for initial backend probe before falling back to local preview people on direct /people/:id reloads
    if (!backendChecked) {
      return;
    }

    const found = localPeople.find((p) => p.id === activePersonId) ?? null;
    if (!found) {
      setActivePersonId(null);
      setProfilePerson(null);
      setProfileLoading(false);
      pushRouteUrl('/people', true);
      return;
    }

    const allForPerson = localMedia.filter((m) => m.person_id === activePersonId);
    const sourceCounts = new Map<string, number>();
    for (const item of allForPerson) {
      const src = item.source_name || 'Gallery';
      sourceCounts.set(src, (sourceCounts.get(src) ?? 0) + 1);
    }
    const sourcesArr: SourceBucket[] = Array.from(sourceCounts.entries())
      .map(([name, count]) => ({
        name,
        slug: name.toLowerCase().replace(/[^a-z0-9]+/g, '-'),
        count,
      }))
      .sort((a, b) => (a.name === 'Gallery' ? 1 : b.name === 'Gallery' ? -1 : b.count - a.count));

    const filteredMedia = sortMediaItemsLocally(
      allForPerson.filter((m) => {
        if (effectiveSource !== 'All' && (m.source_name || 'Gallery') !== effectiveSource) {
          return false;
        }
        return matchesMediaTypeFilter(m, profileMediaType, clipMaxDurationSec);
      }),
      profileSortBy,
      profileSortDir,
      profileShuffleSeed,
    );

    setProfilePerson({
      ...found,
      media_counts: {
        total: allForPerson.length,
        photos: allForPerson.filter((m) => m.media_type === 'image').length,
        clips: allForPerson.filter((m) => isLocalMediaClip(m, clipMaxDurationSec)).length,
        videos: allForPerson.filter((m) => isLocalMediaLongVideo(m, clipMaxDurationSec)).length,
      },
    });
    setProfileSources(sourcesArr);
    setProfileMedia(filteredMedia);
    setProfileMediaTotal(filteredMedia.length);
    setProfileMediaTotalPages(1);
    setProfileLoading(false);
  }, [
    activePersonId,
    backendChecked,
    backendConnected,
    localPeople,
    localMedia,
    profileSourceFilter,
    profileMediaType,
    clipMaxDurationSec,
    profileSortBy,
    profileSortDir,
    profileShuffleSeed,
    profileMediaPage,
  ]);

  useEffect(() => {
    void loadPersonProfile();
  }, [loadPersonProfile]);

  // ---------------------------------------------------------------------------
  // Load Stash Local Scenes & Whisparr Status for Active Person Profile
  // ---------------------------------------------------------------------------
  const loadPersonIntegrations = useCallback(async () => {
    if (activePersonId === null) {
      setProfileStashScenes(null);
      setProfileWhisparrStatus(null);
      return;
    }

    setProfileStashLoading(true);
    setProfileWhisparrLoading(true);

    if (backendConnected) {
      const [stashRes, whisparrRes] = await Promise.all([
        centerfoldApi
          .getPersonStashScenes(activePersonId, { page: profileStashPage, perPage: 48 })
          .catch(() => null),
        centerfoldApi.getPersonWhisparrStatus(activePersonId).catch(() => null),
      ]);
      setProfileStashScenes(stashRes);
      setProfileWhisparrStatus(whisparrRes);
      setProfileStashLoading(false);
      setProfileWhisparrLoading(false);
      if (stashRes?.stash_id_cached) {
        void loadPersonProfile();
      }
      return;
    }

    const localMatch = localPeople.find((p) => p.id === activePersonId) ?? null;
    if (localMatch) {
      setProfileStashScenes(buildPreviewStashScenes(localMatch, integrationsConfig));
      setProfileWhisparrStatus(
        buildPreviewWhisparrStatus(
          localMatch,
          integrationsConfig,
          previewWhisparrOverrides[localMatch.id],
        ),
      );
    }
    setProfileStashLoading(false);
    setProfileWhisparrLoading(false);
  }, [
    activePersonId,
    backendConnected,
    profileStashPage,
    localPeople,
    integrationsConfig,
    previewWhisparrOverrides,
    loadPersonProfile,
  ]);

  useEffect(() => {
    void loadPersonIntegrations();
  }, [loadPersonIntegrations]);

  // ---------------------------------------------------------------------------
  // Poll active background scan job until terminal state
  // ---------------------------------------------------------------------------
  useEffect(() => {
    if (!backendConnected || !activeJob) return;
    if (activeJob.status !== 'queued' && activeJob.status !== 'running') return;

    const timer = window.setInterval(() => {
      void centerfoldApi
        .getJob(activeJob.id)
        .then((updated) => {
          setActiveJob(updated);
          if (updated.status !== 'queued' && updated.status !== 'running') {
            setScanning(false);
            void probeSystem();
            void loadPeople();
            void loadFeed();
            if (activePersonId !== null) void loadPersonProfile();
          }
        })
        .catch(() => setScanning(false));
    }, 800);

    return () => window.clearInterval(timer);
  }, [backendConnected, activeJob, probeSystem, loadPeople, loadFeed, loadPersonProfile, activePersonId]);

  // ---------------------------------------------------------------------------
  // Phase 3: Refresh & Poll Download Queue while jobs are queued or running
  // ---------------------------------------------------------------------------
  const refreshDownloadQueue = useCallback(async () => {
    if (!backendConnected) return;
    setDownloadsLoading(true);
    try {
      const dlJobs = await centerfoldApi.listJobs({ limit: 50, jobType: 'download' });
      setDownloadJobs(dlJobs);
      const openIds = Object.keys(expandedJobLogs);
      if (openIds.length > 0) {
        const refreshedLogs = await Promise.all(
          openIds.map((id) => centerfoldApi.getJob(id).catch(() => null)),
        );
        setExpandedJobLogs((prev) => {
          const next = { ...prev };
          for (const rec of refreshedLogs) {
            if (rec) next[rec.id] = rec;
          }
          return next;
        });
      }
    } finally {
      setDownloadsLoading(false);
    }
  }, [backendConnected, expandedJobLogs]);

  const hasActiveDownloads = useMemo(
    () => downloadJobs.some((j) => j.status === 'queued' || j.status === 'running'),
    [downloadJobs],
  );

  useEffect(() => {
    if (!backendConnected || !hasActiveDownloads) return;

    const timer = window.setInterval(() => {
      void centerfoldApi
        .listJobs({ limit: 50, jobType: 'download' })
        .then((nextJobs) => {
          const stillActive = nextJobs.some((j) => j.status === 'queued' || j.status === 'running');
          setDownloadJobs(nextJobs);
          if (!stillActive) {
            void probeSystem();
            void loadPeople();
            void loadFeed();
            if (activePersonId !== null) void loadPersonProfile();
          }
          const openIds = Object.keys(expandedJobLogs);
          if (openIds.length > 0) {
            void Promise.all(openIds.map((id) => centerfoldApi.getJob(id).catch(() => null))).then(
              (hydratedList) => {
                setExpandedJobLogs((prev) => {
                  const next = { ...prev };
                  for (const rec of hydratedList) {
                    if (rec) next[rec.id] = rec;
                  }
                  return next;
                });
              },
            );
          }
        })
        .catch(() => {});
    }, 1500);

    return () => window.clearInterval(timer);
  }, [
    backendConnected,
    hasActiveDownloads,
    expandedJobLogs,
    probeSystem,
    loadPeople,
    loadFeed,
    loadPersonProfile,
    activePersonId,
  ]);

  // ---------------------------------------------------------------------------
  // Helpers to keep Lightbox synced with mutated MediaItems
  // ---------------------------------------------------------------------------
  const syncUpdatedMediaItem = (updated: MediaItem) => {
    setFeedItems((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
    setProfileMedia((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
    setLightboxItems((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
    if (!backendConnected) {
      setLocalMedia((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
    }
  };

  const syncDeletedMediaItem = (deletedId: number) => {
    setFeedItems((prev) => prev.filter((m) => m.id !== deletedId));
    setProfileMedia((prev) => prev.filter((m) => m.id !== deletedId));
    setLightboxItems((prev) => prev.filter((m) => m.id !== deletedId));
    if (!backendConnected) {
      setLocalMedia((prev) => prev.filter((m) => m.id !== deletedId));
    }
  };

  // ---------------------------------------------------------------------------
  // Media Actions (Favorite, Tags, Reassign Move, Delete)
  // ---------------------------------------------------------------------------
  const handleToggleMediaFavorite = async (item: MediaItem) => {
    if (backendConnected) {
      const updated = await centerfoldApi.toggleMediaFavorite(item.id);
      syncUpdatedMediaItem(updated);
      if (feedScope === 'favorites') void loadFeed();
      return;
    }
    const updated = { ...item, is_favorite: !item.is_favorite };
    syncUpdatedMediaItem(updated);
  };

  const handleAddMediaTag = async (mediaId: number, tag: string) => {
    if (backendConnected) {
      const updated = await centerfoldApi.addMediaTag(mediaId, tag);
      syncUpdatedMediaItem(updated);
      const nextTags = await centerfoldApi.listTags();
      setTags(nextTags);
      return;
    }
    const clean = tag.trim().toLowerCase();
    const existing = localMedia.find((m) => m.id === mediaId);
    if (!existing) return;
    const nextTags = existing.tags.includes(clean) ? existing.tags : [...existing.tags, clean];
    syncUpdatedMediaItem({ ...existing, tags: nextTags });
  };

  const handleRemoveMediaTag = async (mediaId: number, tag: string) => {
    if (backendConnected) {
      const updated = await centerfoldApi.removeMediaTag(mediaId, tag);
      syncUpdatedMediaItem(updated);
      const nextTags = await centerfoldApi.listTags();
      setTags(nextTags);
      return;
    }
    const existing = localMedia.find((m) => m.id === mediaId);
    if (!existing) return;
    syncUpdatedMediaItem({ ...existing, tags: existing.tags.filter((t) => t !== tag) });
  };

  const handleReassignMedia = async (mediaId: number, payload: MediaReassignPayload) => {
    if (backendConnected) {
      const updated = await centerfoldApi.reassignMedia(mediaId, payload);
      syncUpdatedMediaItem(updated);
      await Promise.all([probeSystem(), loadPeople(), loadFeed(), loadPersonProfile()]);
      return;
    }

    const existing = localMedia.find((m) => m.id === mediaId);
    if (!existing) return;

    let targetPerson: Person | null = null;
    if (!payload.move_to_unsorted) {
      if (payload.person_id) {
        targetPerson = localPeople.find((p) => p.id === payload.person_id) ?? null;
      } else if (payload.person_name?.trim()) {
        const cleanName = payload.person_name.trim();
        targetPerson =
          localPeople.find((p) => p.display_name.toLowerCase() === cleanName.toLowerCase()) ?? null;
        if (!targetPerson) {
          const now = new Date().toISOString();
          const newId = localPeople.reduce((m, p) => Math.max(m, p.id), 0) + 1;
          targetPerson = {
            id: newId,
            slug: cleanName.toLowerCase().replace(/[^a-z0-9]+/g, '-'),
            display_name: cleanName,
            sort_name: cleanName,
            bio: '',
            birthdate: null,
            country: null,
            avatar_media_id: mediaId,
            cover_media_id: mediaId,
            avatar_thumb_url: existing.thumb_url,
            is_favorite: false,
            is_followed: false,
            aliases: [],
            external_ids: [],
            media_counts: { total: 1, photos: 1, clips: 0 },
            created_at: now,
            updated_at: now,
          };
          setLocalPeople((prev) => [...prev, targetPerson!]);
        }
      }
    }

    let nextRelPath: string;
    let nextSection: MediaItem['library_section'] = 'unsorted';
    let nextSourceName: string | null = null;

    if (targetPerson) {
      nextSection = 'people';
      const srcClean = (payload.source_name || '').trim();
      if (!srcClean || srcClean.toLowerCase() === '_general' || srcClean.toLowerCase() === 'gallery') {
        nextSourceName = 'Gallery';
        const leaf = existing.media_type === 'image' ? 'Photos' : 'Clips';
        nextRelPath = `People/${targetPerson.display_name}/Gallery/${leaf}/${existing.filename}`;
      } else {
        nextSourceName = srcClean;
        nextRelPath = `People/${targetPerson.display_name}/${srcClean}/${existing.filename}`;
      }
    } else {
      nextRelPath = `_Unsorted/${existing.filename}`;
    }

    const updated: MediaItem = {
      ...existing,
      library_section: nextSection,
      person_id: targetPerson?.id ?? null,
      person_name: targetPerson?.display_name ?? null,
      artist_name: null,
      source_name: nextSourceName,
      relative_path: nextRelPath,
      updated_at: new Date().toISOString(),
    };
    syncUpdatedMediaItem(updated);
  };

  const handleDeleteMedia = async (mediaId: number) => {
    if (backendConnected) {
      await centerfoldApi.deleteMedia(mediaId, true);
      syncDeletedMediaItem(mediaId);
      await Promise.all([probeSystem(), loadPeople(), loadFeed(), loadPersonProfile()]);
      return;
    }
    syncDeletedMediaItem(mediaId);
  };

  // ---------------------------------------------------------------------------
  // People CRUD, Follow, Aliases & External IDs
  // ---------------------------------------------------------------------------
  const syncUpdatedPerson = (updated: Person) => {
    setPeoplePageData((prev) => ({
      ...prev,
      items: prev.items.map((p) => (p.id === updated.id ? updated : p)),
    }));
    setAllPeopleOptions((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
    if (profilePerson?.id === updated.id) setProfilePerson(updated);
    if (!backendConnected) {
      setLocalPeople((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
    }
  };

  const handleToggleFollowPerson = async (person: Person) => {
    const nextVal = !person.is_followed;
    if (backendConnected) {
      const updated = await centerfoldApi.updatePerson(person.id, { is_followed: nextVal });
      syncUpdatedPerson(updated);
      if (peopleFollowedOnly) void loadPeople();
      return;
    }
    syncUpdatedPerson({ ...person, is_followed: nextVal });
  };

  const handleToggleFavoritePerson = async (person: Person) => {
    const nextVal = !person.is_favorite;
    if (backendConnected) {
      const updated = await centerfoldApi.updatePerson(person.id, { is_favorite: nextVal });
      syncUpdatedPerson(updated);
      return;
    }
    syncUpdatedPerson({ ...person, is_favorite: nextVal });
  };

  const handleCreatePerson = async (payload: {
    display_name: string;
    country: string | null;
    bio: string;
    aliases: string[];
    external_ids: Array<{ provider: string; external_id: string; url?: string | null }>;
  }) => {
    if (backendConnected) {
      const created = await centerfoldApi.createPerson(payload);
      const [, , nextSchedules] = await Promise.all([
        probeSystem(),
        loadPeople(),
        centerfoldApi.listDownloadSchedules().catch(() => null),
      ]);
      if (nextSchedules) setDownloadSchedules(nextSchedules);
      openPersonProfile(created.id);
      return;
    }
    const now = new Date().toISOString();
    const nextId = localPeople.reduce((m, p) => Math.max(m, p.id), 0) + 1;
    const created: Person = {
      id: nextId,
      slug: payload.display_name.toLowerCase().replace(/[^a-z0-9]+/g, '-') || `subject-${nextId}`,
      display_name: payload.display_name,
      sort_name: payload.display_name,
      bio: payload.bio,
      birthdate: null,
      country: payload.country,
      avatar_media_id: null,
      cover_media_id: null,
      is_favorite: false,
      is_followed: false,
      aliases: payload.aliases.map((alias, idx) => ({
        id: nextId * 100 + idx,
        alias,
        is_primary: false,
        created_at: now,
      })),
      external_ids: payload.external_ids.map((ext, idx) => ({
        id: nextId * 200 + idx,
        provider: ext.provider,
        external_id: ext.external_id,
        url: ext.url ?? null,
        metadata: {},
        created_at: now,
        updated_at: now,
      })),
      media_counts: { total: 0, photos: 0, clips: 0 },
      created_at: now,
      updated_at: now,
    };
    setLocalPeople((prev) => [...prev, created]);
    const autoSources = detectPreviewDownloadSourcesForPerson(
      created,
      downloadSchedules,
      downloadProfiles,
    );
    if (autoSources.length > 0) {
      setDownloadSchedules((prev) => [...autoSources, ...prev]);
    }
    openPersonProfile(created.id);
  };

  const handlePreviewSubjectDiscovery = async (
    name: string,
    babepediaSlug?: string | null,
  ): Promise<SubjectDiscoveryPreviewResponse> => {
    if (backendConnected) {
      return centerfoldApi.previewSubjectDiscovery({
        name,
        babepedia_slug: babepediaSlug ?? null,
        max_subreddits: 3,
      });
    }

    // Standalone preview fallback when FastAPI backend is not attached
    const cleanName = name.trim();
    const compact = cleanName.replace(/[^A-Za-z0-9]+/g, '');
    const slug = (babepediaSlug || cleanName.replace(/\s+/g, '_')).trim();
    const matchingCard = INITIAL_PREVIEW_DISCOVER_CARDS.find(
      (c) =>
        c.display_name.toLowerCase().includes(cleanName.toLowerCase()) ||
        (babepediaSlug && c.external_id.toLowerCase() === babepediaSlug.toLowerCase()),
    );
    const existingLocal = localPeople.find(
      (p) => p.display_name.toLowerCase() === cleanName.toLowerCase(),
    );
    const resolvedName = matchingCard?.display_name ?? cleanName;
    const subCompact = resolvedName.replace(/[^A-Za-z0-9]+/g, '') || compact || 'Subject';

    return {
      query: cleanName,
      resolved_name: resolvedName,
      babepedia: {
        slug,
        display_name: resolvedName,
        profile_url: `https://www.babepedia.com/babe/${encodeURIComponent(slug)}`,
        avatar_url: matchingCard?.thumbnail_url ?? null,
        cover_url: matchingCard?.thumbnail_url ?? null,
        bio: matchingCard?.summary ?? `${resolvedName} — matched via Babepedia preview.`,
        birthdate: matchingCard?.birthdate ?? null,
        country: matchingCard?.country ?? null,
        aliases: matchingCard?.aliases ?? [],
        gallery_portraits: matchingCard?.thumbnail_url ? [matchingCard.thumbnail_url] : [],
        gallery_count: matchingCard?.thumbnail_url ? 1 : 0,
        external_ids: [
          {
            provider: 'babepedia_slug',
            external_id: slug,
            url: `https://www.babepedia.com/babe/${encodeURIComponent(slug)}`,
          },
        ],
        source_urls: matchingCard?.source_urls ?? [],
      },
      babepedia_candidates: INITIAL_PREVIEW_DISCOVER_CARDS.filter(
        (c) => c.provider === 'babepedia' || c.display_name.toLowerCase().includes(cleanName.toLowerCase()),
      )
        .slice(0, 4)
        .map((c) => ({
          slug: c.external_id,
          display_name: c.display_name,
          thumbnail_url: c.thumbnail_url,
          country: c.country,
          summary: c.summary,
          url: c.url,
        })),
      reddit_subreddits: [
        {
          name: subCompact,
          prefixed_name: `r/${subCompact}`,
          url: `https://www.reddit.com/r/${subCompact}/`,
          title: resolvedName,
          description: `Community dedicated to ${resolvedName}`,
          subscribers: 48200,
          over18: false,
          match_reason: 'Exact name match',
          score: 112,
          recommended: true,
        },
        {
          name: `${subCompact}Pics`,
          prefixed_name: `r/${subCompact}Pics`,
          url: `https://www.reddit.com/r/${subCompact}Pics/`,
          title: `${resolvedName} Photos`,
          description: `Photos & editorials featuring ${resolvedName}`,
          subscribers: 12400,
          over18: false,
          match_reason: 'Dedicated subreddit',
          score: 96,
          recommended: true,
        },
      ],
      reddit_search_fallback: {
        name: `Reddit Search: ${resolvedName}`,
        query: resolvedName,
        url: `https://www.reddit.com/search/?q=${encodeURIComponent(`"${resolvedName}"`)}&sort=top&t=all`,
        recommended: false,
      },
      social_sources: [],
      existing_person: existingLocal
        ? {
            id: existingLocal.id,
            display_name: existingLocal.display_name,
            is_followed: existingLocal.is_followed,
          }
        : null,
      warnings: ['Preview mode: live Babepedia & Reddit lookups run when connected to the Centerfold backend.'],
    };
  };

  const handleConfirmSubjectDiscovery = async (payload: SubjectDiscoveryAddPayload) => {
    if (backendConnected) {
      const res = await centerfoldApi.addSubjectWithDiscovery(payload);
      const [, , nextSchedules, nextJobs] = await Promise.all([
        probeSystem(),
        loadPeople(),
        centerfoldApi.listDownloadSchedules().catch(() => null),
        centerfoldApi.listJobs({ limit: 50, jobType: 'download' }).catch(() => null),
      ]);
      if (nextSchedules) setDownloadSchedules(nextSchedules);
      if (nextJobs) setDownloadJobs(nextJobs);

      const parts: string[] = [];
      if (res.queued_jobs.length > 0) parts.push('Babepedia pull started');
      if (res.staged_sources.length > 0) {
        parts.push(
          `${res.staged_sources.length} source${res.staged_sources.length === 1 ? '' : 's'} staged`,
        );
      }
      const actionVerb = res.merged ? 'Enriched' : 'Added';
      setDiscoveryToast(
        parts.length > 0
          ? `${actionVerb} ${res.person.display_name} — ${parts.join(', ')}.`
          : `${actionVerb} ${res.person.display_name}.`,
      );
      openPersonProfile(res.person.id);
      return;
    }

    // Standalone preview fallback
    const now = new Date().toISOString();
    const existing = localPeople.find(
      (p) => p.display_name.toLowerCase() === payload.display_name.toLowerCase(),
    );
    let targetPerson: Person;
    if (existing) {
      targetPerson = {
        ...existing,
        bio: existing.bio || payload.bio || '',
        country: existing.country || payload.country || null,
        is_followed: true,
        updated_at: now,
      };
      setLocalPeople((prev) => prev.map((p) => (p.id === targetPerson.id ? targetPerson : p)));
    } else {
      const nextId = localPeople.reduce((m, p) => Math.max(m, p.id), 0) + 1;
      targetPerson = {
        id: nextId,
        slug: payload.display_name.toLowerCase().replace(/[^a-z0-9]+/g, '-') || `subject-${nextId}`,
        display_name: payload.display_name,
        sort_name: payload.display_name,
        bio: payload.bio || '',
        birthdate: payload.birthdate ?? null,
        country: payload.country ?? null,
        avatar_media_id: null,
        cover_media_id: null,
        avatar_thumb_url: payload.avatar_url ?? null,
        is_favorite: false,
        is_followed: true,
        aliases: (payload.aliases || []).map((alias, idx) => ({
          id: nextId * 100 + idx,
          alias,
          is_primary: false,
          created_at: now,
        })),
        external_ids: (payload.external_ids || []).map((ext, idx) => ({
          id: nextId * 200 + idx,
          provider: ext.provider,
          external_id: ext.external_id,
          url: ext.url ?? null,
          metadata: {},
          created_at: now,
          updated_at: now,
        })),
        media_counts: { total: 0, photos: 0, clips: 0 },
        created_at: now,
        updated_at: now,
      };
      setLocalPeople((prev) => [...prev, targetPerson]);
    }

    const nextSchedIdStart = downloadSchedules.reduce((m, s) => Math.max(m, s.id), 0) + 1;
    const newSchedules: DownloadSchedule[] = [];
    let offset = 0;
    for (const sub of payload.selected_subreddits) {
      newSchedules.push({
        id: nextSchedIdStart + offset++,
        name: `${targetPerson.display_name} — r/${sub}`,
        scope_type: 'person',
        person_id: targetPerson.id,
        person_name: targetPerson.display_name,
        source_slug: 'reddit',
        urls: [`https://www.reddit.com/r/${sub}/`],
        tool: 'gallery-dl',
        interval_minutes: 1440,
        max_items_override: 40,
        enabled: false,
        last_run_at: null,
        next_run_at: null,
        last_status: null,
        last_job_ids: [],
        last_error: null,
        created_at: now,
        updated_at: now,
      });
    }
    if (payload.include_reddit_search_fallback && payload.reddit_search_url) {
      newSchedules.push({
        id: nextSchedIdStart + offset++,
        name: `${targetPerson.display_name} — Reddit Search`,
        scope_type: 'person',
        person_id: targetPerson.id,
        person_name: targetPerson.display_name,
        source_slug: 'reddit',
        urls: [payload.reddit_search_url],
        tool: 'gallery-dl',
        interval_minutes: 1440,
        max_items_override: 40,
        enabled: false,
        last_run_at: null,
        next_run_at: null,
        last_status: null,
        last_job_ids: [],
        last_error: null,
        created_at: now,
        updated_at: now,
      });
    }
    if (newSchedules.length > 0) {
      setDownloadSchedules((prev) => [...newSchedules, ...prev]);
    }
    setDiscoveryToast(
      `Added ${targetPerson.display_name} — ${newSchedules.length} source${
        newSchedules.length === 1 ? '' : 's'
      } staged.`,
    );
    openPersonProfile(targetPerson.id);
  };

  const handleDeletePerson = async (personId: number) => {
    if (backendConnected) {
      await centerfoldApi.deletePerson(personId);
      if (activePersonId === personId) {
        setActivePersonId(null);
        pushRouteUrl('/people', true);
      }
      await Promise.all([probeSystem(), loadPeople(), loadFeed()]);
      return;
    }
    setLocalPeople((prev) => prev.filter((p) => p.id !== personId));
    if (activePersonId === personId) {
      setActivePersonId(null);
      pushRouteUrl('/people', true);
    }
  };

  const handleAddAlias = async (personId: number, alias: string) => {
    if (backendConnected) {
      const updated = await centerfoldApi.addAlias(personId, alias);
      syncUpdatedPerson(updated);
      return;
    }
    const existing = localPeople.find((p) => p.id === personId);
    if (!existing) return;
    if (existing.aliases.some((a) => a.alias.toLowerCase() === alias.toLowerCase())) {
      throw new Error(`Alias '${alias}' already exists for this subject.`);
    }
    syncUpdatedPerson({
      ...existing,
      aliases: [
        ...existing.aliases,
        { id: Date.now(), alias, is_primary: false, created_at: new Date().toISOString() },
      ],
    });
  };

  const handleDeleteAlias = async (personId: number, aliasId: number) => {
    if (backendConnected) {
      const updated = await centerfoldApi.deleteAlias(personId, aliasId);
      syncUpdatedPerson(updated);
      return;
    }
    const existing = localPeople.find((p) => p.id === personId);
    if (!existing) return;
    syncUpdatedPerson({
      ...existing,
      aliases: existing.aliases.filter((a) => a.id !== aliasId),
    });
  };

  const handleAddExternalId = async (
    personId: number,
    payload: { provider: string; external_id: string; url?: string | null },
  ) => {
    if (backendConnected) {
      const updated = await centerfoldApi.addExternalId(personId, payload);
      syncUpdatedPerson(updated);
      const nextSchedules = await centerfoldApi.listDownloadSchedules().catch(() => null);
      if (nextSchedules) setDownloadSchedules(nextSchedules);
      return;
    }
    const duplicate = localPeople.some((p) =>
      p.external_ids.some(
        (e) =>
          e.provider === payload.provider.toLowerCase() &&
          e.external_id.toLowerCase() === payload.external_id.toLowerCase(),
      ),
    );
    if (duplicate) {
      throw new Error(`External ID '${payload.provider}:${payload.external_id}' is already assigned.`);
    }
    const existing = localPeople.find((p) => p.id === personId);
    if (!existing) return;
    const now = new Date().toISOString();
    const updatedPerson: Person = {
      ...existing,
      external_ids: [
        ...existing.external_ids,
        {
          id: Date.now(),
          provider: payload.provider.toLowerCase(),
          external_id: payload.external_id,
          url: payload.url ?? null,
          metadata: {},
          created_at: now,
          updated_at: now,
        },
      ],
    };
    syncUpdatedPerson(updatedPerson);
    const autoSources = detectPreviewDownloadSourcesForPerson(
      updatedPerson,
      downloadSchedules,
      downloadProfiles,
    );
    if (autoSources.length > 0) {
      setDownloadSchedules((prev) => [...autoSources, ...prev]);
    }
  };

  const handleDeleteExternalId = async (personId: number, externalIdRowId: number) => {
    if (backendConnected) {
      const updated = await centerfoldApi.deleteExternalId(personId, externalIdRowId);
      syncUpdatedPerson(updated);
      return;
    }
    const existing = localPeople.find((p) => p.id === personId);
    if (!existing) return;
    syncUpdatedPerson({
      ...existing,
      external_ids: existing.external_ids.filter((e) => e.id !== externalIdRowId),
    });
  };

  // ---------------------------------------------------------------------------
  // Scanner & Classifier actions
  // ---------------------------------------------------------------------------
  const handleTriggerScan = async (options: { prune_missing: boolean; force_thumbnails: boolean }) => {
    setScanning(true);
    if (backendConnected) {
      try {
        const job = await centerfoldApi.triggerScan({
          prune_missing: options.prune_missing,
          force_thumbnails: options.force_thumbnails,
          sync: false,
        });
        setActiveJob(job);
        setRecentJobs((prev) => [job, ...prev.filter((j) => j.id !== job.id)]);
      } catch {
        setScanning(false);
      }
      return;
    }

    const now = new Date().toISOString();
    const simulated: JobRecord = {
      id: `scan-preview-${Date.now().toString(36)}`,
      job_type: 'scan',
      status: 'completed',
      payload: options,
      result: {
        scanned_files: localMedia.length,
        inserted: 0,
        skipped_unchanged: localMedia.length,
        duplicates_skipped: 0,
        people_created: 0,
        thumbnails_generated: 0,
        previews_generated: 0,
      },
      progress_current: localMedia.length,
      progress_total: localMedia.length,
      error_message: null,
      created_at: now,
      started_at: now,
      finished_at: now,
      logs: [
        {
          id: 1,
          level: 'INFO',
          message:
            'Standalone preview mode: run `docker compose up --build` to scan live /media volumes and write WebP thumbnails to /config/cache/.',
          created_at: now,
        },
      ],
    };
    setActiveJob(simulated);
    setRecentJobs((prev) => [simulated, ...prev]);
    setScanning(false);
  };

  const handleSelectJob = async (jobId: string) => {
    if (backendConnected) {
      const fullJob = await centerfoldApi.getJob(jobId);
      setActiveJob(fullJob);
      return;
    }
    setActiveJob(recentJobs.find((j) => j.id === jobId) ?? null);
  };

  const handleRunClassifier = async (
    payload: ClassifierTestRequest,
  ): Promise<ClassifierTestResponse> => {
    if (backendConnected) return centerfoldApi.testClassifier(payload);
    return runLocalStage1Classifier(payload, rules);
  };

  // ---------------------------------------------------------------------------
  // Phase 3: Download Queue, sources.yaml Editor & cookies.txt Actions
  // ---------------------------------------------------------------------------
  const handleEnqueueDownloads = async (payload: DownloadBatchPayload) => {
    if (backendConnected) {
      const created = await centerfoldApi.enqueueDownloads(payload);
      setDownloadJobs((prev) => [...created, ...prev]);
      return;
    }

    const now = new Date().toISOString();
    const assignedPerson = payload.person_id
      ? localPeople.find((p) => p.id === payload.person_id)?.display_name ?? null
      : payload.person_name?.trim() || null;

    const created: JobRecord[] = payload.urls.map((url, idx) => {
      let domain = 'example.com';
      try {
        domain = new URL(url).hostname.toLowerCase();
      } catch {
        // ignore
      }
      const isGalleryHost = /(?:^|\.)redgifs\.com$/i.test(domain);
      const isVideoHost =
        !isGalleryHost && /youtube|youtu\.be|vimeo|tiktok|v\.redd\.it/i.test(domain);
      const resolvedTool =
        payload.tool && payload.tool !== 'auto'
          ? payload.tool
          : isVideoHost
            ? 'yt-dlp'
            : 'gallery-dl';
      const appliedMax =
        payload.max_items !== undefined && payload.max_items !== null && payload.max_items > 0
          ? payload.max_items
          : null;
      const jobId = `download-prev-${Date.now().toString(36)}-${idx}`;
      return {
        id: jobId,
        job_type: 'download',
        status: 'completed',
        payload: {
          url,
          domain,
          requested_tool: payload.tool ?? 'auto',
          resolved_tool: resolvedTool,
          max_items: appliedMax,
          person_id: payload.person_id ?? null,
          person_name: assignedPerson,
          source_override: payload.source_override ?? null,
        },
        result: {
          tool: resolvedTool,
          used_cookies: cookiesStatus.exists,
          max_items_applied: appliedMax ?? 0,
          staged_files: 3,
          imported: 2,
          duplicates_skipped: 1,
          errors: 0,
          inbox_cleaned: true,
        },
        progress_current: 3,
        progress_total: 3,
        attempt_count: 1,
        max_attempts: payload.max_attempts ?? 3,
        max_items: appliedMax,
        next_retry_at: null,
        target_domain: domain,
        error_message: null,
        created_at: now,
        started_at: now,
        finished_at: now,
        logs: [
          {
            id: 1,
            level: 'INFO',
            message: `Preview mode: staged into /data/_Inbox/${jobId}/ via ${resolvedTool} (--write-metadata${appliedMax ? `, max_items=${appliedMax}` : ', unlimited'}${cookiesStatus.exists ? ', --cookies /config/cookies.txt' : ''}).`,
            created_at: now,
          },
          {
            id: 2,
            level: 'INFO',
            message:
              'Run `docker compose up --build` to execute real gallery-dl / yt-dlp downloads into /media.',
            created_at: now,
          },
        ],
      };
    });

    setDownloadJobs((prev) => [...created, ...prev]);
  };

  const handleExpandDownloadJob = async (jobId: string) => {
    if (backendConnected) {
      const full = await centerfoldApi.getJob(jobId);
      setExpandedJobLogs((prev) => ({ ...prev, [jobId]: full }));
      return;
    }
    const found = downloadJobs.find((j) => j.id === jobId);
    if (found) {
      setExpandedJobLogs((prev) => ({ ...prev, [jobId]: found }));
    }
  };

  const handleRetryDownloadJob = async (jobId: string) => {
    if (backendConnected) {
      const updated = await centerfoldApi.retryJob(jobId);
      setDownloadJobs((prev) => prev.map((j) => (j.id === jobId ? updated : j)));
      setExpandedJobLogs((prev) => ({ ...prev, [jobId]: updated }));
      return;
    }
    const now = new Date().toISOString();
    setDownloadJobs((prev) =>
      prev.map((j) =>
        j.id === jobId
          ? {
              ...j,
              status: 'completed',
              attempt_count: 1,
              error_message: null,
              result: {
                tool: String(j.payload.resolved_tool ?? 'gallery-dl'),
                staged_files: 2,
                imported: 2,
                duplicates_skipped: 0,
                errors: 0,
              },
              logs: [
                ...j.logs,
                { id: Date.now(), level: 'INFO', message: 'Preview retry completed cleanly.', created_at: now },
              ],
            }
          : j,
      ),
    );
  };

  const handleCancelDownloadJob = async (jobId: string) => {
    if (backendConnected) {
      const updated = await centerfoldApi.cancelJob(jobId);
      setDownloadJobs((prev) => prev.map((j) => (j.id === jobId ? updated : j)));
      setExpandedJobLogs((prev) =>
        prev[jobId] ? { ...prev, [jobId]: updated } : prev,
      );
      return;
    }
    setDownloadJobs((prev) =>
      prev.map((j) =>
        j.id === jobId
          ? {
              ...j,
              status: 'cancelled',
              finished_at: new Date().toISOString(),
            }
          : j,
      ),
    );
  };

  const handleValidateSourcesYaml = async (
    content: string,
  ): Promise<SourcesYamlValidationResponse> => {
    if (backendConnected) return centerfoldApi.validateSourcesYaml(content);
    const hasRulesKey = /^\s*rules\s*:/m.test(content);
    const slugMatches = content.match(/^\s*-\s*slug\s*:\s*([a-z0-9_-]+)/gm) ?? [];
    if (!hasRulesKey) {
      return {
        valid: false,
        errors: ["Missing top-level 'rules:' list."],
        warnings: [],
        rule_count: 0,
        rules: [],
      };
    }
    return {
      valid: true,
      errors: [],
      warnings: [],
      rule_count: slugMatches.length,
      rules,
    };
  };

  const handleSaveSourcesYaml = async (
    content: string,
  ): Promise<SourcesYamlValidationResponse> => {
    if (backendConnected) {
      const res = await centerfoldApi.saveSourcesYaml(content);
      setSourcesYamlContent(content);
      setRules(res.rules);
      return res;
    }
    const validation = await handleValidateSourcesYaml(content);
    if (!validation.valid) {
      throw new Error(validation.errors.join('; '));
    }
    setSourcesYamlContent(content);
    return validation;
  };

  const handleResetSourcesYaml = async (): Promise<string> => {
    if (backendConnected) {
      const res = await centerfoldApi.resetSourcesYaml();
      setSourcesYamlContent(res.content);
      setRules(res.rules);
      return res.content;
    }
    setSourcesYamlContent(DEFAULT_SOURCES_YAML_TEXT);
    setRules(DEFAULT_SOURCE_RULES);
    return DEFAULT_SOURCES_YAML_TEXT;
  };

  const handleSaveCookies = async (content: string): Promise<CookiesStatusResponse> => {
    if (backendConnected) {
      const updated = await centerfoldApi.saveCookies(content);
      setCookiesStatus(updated);
      return updated;
    }
    const lines = content.split(/\r?\n/);
    const domains = new Set<string>();
    let count = 0;
    for (const raw of lines) {
      const trimmed = raw.trim();
      if (!trimmed || (trimmed.startsWith('#') && !trimmed.startsWith('#HttpOnly_'))) continue;
      const clean = trimmed.startsWith('#HttpOnly_') ? trimmed.slice(10) : raw;
      const cols = clean.split('\t');
      if (cols.length >= 7 && cols[0].trim()) {
        count += 1;
        domains.add(cols[0].trim().replace(/^\./, '').toLowerCase());
      }
    }
    if (count === 0) {
      throw new Error('No valid Netscape tab-delimited cookie entries found (7 tab-separated columns required).');
    }
    const nextStatus: CookiesStatusResponse = {
      exists: true,
      path: '/config/cookies.txt',
      size_bytes: new Blob([content]).size,
      cookie_count: count,
      domain_count: domains.size,
      domains: Array.from(domains).sort(),
      modified_at: new Date().toISOString(),
    };
    setCookiesStatus(nextStatus);
    return nextStatus;
  };

  const handleDeleteCookies = async (): Promise<CookiesStatusResponse> => {
    if (backendConnected) {
      const updated = await centerfoldApi.deleteCookies();
      setCookiesStatus(updated);
      return updated;
    }
    const empty: CookiesStatusResponse = {
      exists: false,
      path: '/config/cookies.txt',
      size_bytes: 0,
      cookie_count: 0,
      domain_count: 0,
      domains: [],
      modified_at: null,
    };
    setCookiesStatus(empty);
    return empty;
  };

  // ---------------------------------------------------------------------------
  // Phase 4: Discover Feed, Boards, Filters, Search, Follow & Provider Config
  // ---------------------------------------------------------------------------
  const loadDiscover = useCallback(async () => {
    setDiscoverLoading(true);
    const activeBoard = activeDiscoverBoardId
      ? discoverBoards.find((b) => b.id === activeDiscoverBoardId) ?? null
      : null;
    const effectiveFilters = activeBoard ? boardToFilterState(activeBoard) : discoverFilters;

    if (backendConnected) {
      try {
        if (discoverSearchQuery.trim()) {
          const res = await centerfoldApi.discoverSearch({
            q: discoverSearchQuery.trim(),
            limit: 16,
            hideFollowed: discoverHideFollowed,
            filters: effectiveFilters,
          });
          setDiscoverCards(res.items);
          setDiscoverWarnings(res.warnings);
          setDiscoverProviders(res.providers);
        } else {
          const res = await centerfoldApi.discoverFeed({
            category: discoverCategory,
            page: discoverPage,
            hideFollowed: discoverHideFollowed,
            boardId: activeBoard ? activeBoard.id : null,
            filters: activeBoard ? undefined : discoverFilters,
          });
          setDiscoverCards(res.items);
          setDiscoverWarnings(res.warnings);
          setDiscoverProviders(res.providers);
        }
      } catch (err) {
        setDiscoverWarnings([
          err instanceof Error ? err.message : 'Unable to fetch discovery feed.',
        ]);
      } finally {
        setDiscoverLoading(false);
      }
      return;
    }

    // Standalone preview mode: sync cards against localPeople, providersConfig & active board/filters
    const provMeta: ProviderMeta[] = [
      {
        provider_key: 'tmdb',
        display_name: 'TMDB (Celebs & Models)',
        category: 'celebs',
        enabled: providersConfig.tmdb.enabled,
        configured: providersConfig.tmdb.has_api_key,
        supports_trending: true,
      },
      {
        provider_key: 'babepedia',
        display_name: 'Babepedia (Models & Glamour)',
        category: 'models',
        enabled: providersConfig.babepedia?.enabled ?? true,
        configured: true,
        supports_trending: true,
      },
      {
        provider_key: 'stashdb',
        display_name: 'StashDB (Adult)',
        category: 'adult',
        enabled: providersConfig.stashdb.enabled,
        configured: providersConfig.stashdb.has_api_key,
        supports_trending: true,
      },
      {
        provider_key: 'reddit',
        display_name: 'Reddit Visual Feed',
        category: 'reddit',
        enabled: providersConfig.reddit.enabled,
        configured: providersConfig.reddit.subreddits.length > 0,
        supports_trending: true,
      },
    ];
    setDiscoverProviders(provMeta);
    setDiscoverWarnings([]);

    const q = discoverSearchQuery.trim().toLowerCase();
    const effectiveHideFollowed =
      discoverHideFollowed || Boolean(activeBoard?.hide_followed);
    const subSet = new Set(effectiveFilters.subreddits.map((s) => s.toLowerCase()));

    const annotated = INITIAL_PREVIEW_DISCOVER_CARDS.map((card) => {
      const matched = localPeople.find(
        (p) =>
          p.display_name.toLowerCase() === card.display_name.toLowerCase() ||
          p.aliases.some((a) => a.alias.toLowerCase() === card.display_name.toLowerCase()),
      );
      return {
        ...card,
        in_library: Boolean(matched),
        is_followed: Boolean(matched?.is_followed),
        local_person_id: matched?.id ?? null,
      };
    }).filter((card) => {
      const pMeta = provMeta.find((pm) => pm.provider_key === card.provider);
      if (pMeta && (!pMeta.enabled || !pMeta.configured)) return false;
      if (effectiveHideFollowed && card.is_followed) return false;
      if (effectiveFilters.providers.length > 0) {
        if (!effectiveFilters.providers.includes(card.provider as 'tmdb' | 'babepedia' | 'stashdb' | 'reddit')) {
          return false;
        }
      } else if (!q && discoverCategory !== 'all' && card.category !== discoverCategory) {
        return false;
      }
      if (effectiveFilters.gender !== 'any') {
        if (!card.gender || card.gender !== effectiveFilters.gender) return false;
      }
      if (effectiveFilters.min_age != null) {
        if (card.age == null || card.age < effectiveFilters.min_age) return false;
      }
      if (effectiveFilters.max_age != null) {
        if (card.age == null || card.age > effectiveFilters.max_age) return false;
      }
      if (effectiveFilters.min_scenes != null && card.provider === 'stashdb') {
        if (card.scene_count == null || card.scene_count < effectiveFilters.min_scenes) return false;
      }
      if (effectiveFilters.min_upvotes != null && card.provider === 'reddit') {
        if (card.score == null || card.score < effectiveFilters.min_upvotes) return false;
      }
      if (subSet.size > 0 && card.provider === 'reddit') {
        if (!card.subreddit || !subSet.has(card.subreddit.toLowerCase())) return false;
      }
      if (q) {
        const hay = `${card.display_name} ${card.aliases.join(' ')} ${card.summary ?? ''} ${card.post_title ?? ''}`.toLowerCase();
        return hay.includes(q);
      }
      return true;
    });

    if (effectiveFilters.sort_by === 'scene_count') {
      annotated.sort((a, b) => (b.scene_count ?? -1) - (a.scene_count ?? -1));
    } else if (effectiveFilters.sort_by === 'upvotes') {
      annotated.sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
    }

    setDiscoverCards(annotated);
    setDiscoverLoading(false);
  }, [
    backendConnected,
    discoverCategory,
    discoverPage,
    discoverHideFollowed,
    discoverSearchQuery,
    activeDiscoverBoardId,
    discoverBoards,
    discoverFilters,
    localPeople,
    providersConfig,
  ]);

  useEffect(() => {
    if (section === 'discover') {
      void loadDiscover();
    }
  }, [section, loadDiscover]);

  const handleSelectDiscoverBoard = (board: DiscoverBoard | null) => {
    if (!board) {
      setActiveDiscoverBoardId(null);
      setDiscoverFilters(EMPTY_DISCOVER_FILTERS);
      setDiscoverPage(1);
      return;
    }
    setActiveDiscoverBoardId(board.id);
    setDiscoverFilters(boardToFilterState(board));
    setDiscoverHideFollowed(Boolean(board.hide_followed));
    setDiscoverPage(1);
  };

  const handleDiscoverFiltersChange = (next: DiscoverFilterState) => {
    setActiveDiscoverBoardId(null);
    setDiscoverFilters(next);
    setDiscoverPage(1);
  };

  const handleClearDiscoverFilters = () => {
    setActiveDiscoverBoardId(null);
    setDiscoverFilters(EMPTY_DISCOVER_FILTERS);
    setDiscoverPage(1);
  };

  const handleCreateDiscoverBoard = async (payload: DiscoverBoardPayload) => {
    if (backendConnected) {
      const created = await centerfoldApi.createDiscoverBoard(payload);
      setDiscoverBoards((prev) => [...prev, created]);
      setActiveDiscoverBoardId(created.id);
      setDiscoverFilters(boardToFilterState(created));
      setDiscoverHideFollowed(Boolean(created.hide_followed));
      setDiscoverPage(1);
      return;
    }
    const now = new Date().toISOString();
    const slug =
      payload.name
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-|-$/g, '') || `board-${Date.now().toString(36)}`;
    const uniqueId = discoverBoards.some((b) => b.id === slug)
      ? `${slug}-${Date.now().toString(36).slice(-4)}`
      : slug;
    const created: DiscoverBoard = {
      id: uniqueId,
      name: payload.name,
      description: payload.description ?? '',
      providers: payload.providers ?? [],
      gender: payload.gender ?? 'any',
      min_age: payload.min_age ?? null,
      max_age: payload.max_age ?? null,
      min_scenes: payload.min_scenes ?? null,
      min_upvotes: payload.min_upvotes ?? null,
      reddit_timeframe: payload.reddit_timeframe ?? null,
      subreddits: payload.subreddits ?? [],
      sort_by: payload.sort_by ?? null,
      hide_followed: Boolean(payload.hide_followed),
      is_preset: false,
      created_at: now,
      updated_at: now,
    };
    setDiscoverBoards((prev) => [...prev, created]);
    setActiveDiscoverBoardId(created.id);
    setDiscoverFilters(boardToFilterState(created));
    setDiscoverHideFollowed(Boolean(created.hide_followed));
    setDiscoverPage(1);
  };

  const handleUpdateDiscoverBoard = async (
    boardId: string,
    payload: DiscoverBoardPayload,
  ) => {
    if (backendConnected) {
      const updated = await centerfoldApi.updateDiscoverBoard(boardId, payload);
      setDiscoverBoards((prev) => prev.map((b) => (b.id === boardId ? updated : b)));
      if (activeDiscoverBoardId === boardId) {
        setDiscoverFilters(boardToFilterState(updated));
        setDiscoverHideFollowed(Boolean(updated.hide_followed));
        setDiscoverPage(1);
      }
      return;
    }
    const now = new Date().toISOString();
    let updatedBoard: DiscoverBoard | null = null;
    setDiscoverBoards((prev) =>
      prev.map((b) => {
        if (b.id !== boardId) return b;
        updatedBoard = {
          ...b,
          name: payload.name,
          description: payload.description ?? b.description,
          providers: payload.providers ?? b.providers,
          gender: payload.gender ?? b.gender,
          min_age: payload.min_age ?? null,
          max_age: payload.max_age ?? null,
          min_scenes: payload.min_scenes ?? null,
          min_upvotes: payload.min_upvotes ?? null,
          reddit_timeframe: payload.reddit_timeframe ?? null,
          subreddits: payload.subreddits ?? [],
          sort_by: payload.sort_by ?? null,
          hide_followed: Boolean(payload.hide_followed),
          updated_at: now,
        };
        return updatedBoard;
      }),
    );
    if (updatedBoard && activeDiscoverBoardId === boardId) {
      setDiscoverFilters(boardToFilterState(updatedBoard));
      setDiscoverHideFollowed(Boolean((updatedBoard as DiscoverBoard).hide_followed));
      setDiscoverPage(1);
    }
  };

  const handleDeleteDiscoverBoard = async (boardId: string) => {
    if (backendConnected) {
      await centerfoldApi.deleteDiscoverBoard(boardId);
    }
    setDiscoverBoards((prev) => prev.filter((b) => b.id !== boardId));
    if (activeDiscoverBoardId === boardId) {
      setActiveDiscoverBoardId(null);
      setDiscoverFilters(EMPTY_DISCOVER_FILTERS);
      setDiscoverPage(1);
    }
  };

  const handleResetDiscoverBoards = async () => {
    if (backendConnected) {
      const restored = await centerfoldApi.resetDiscoverBoards();
      setDiscoverBoards(restored);
      setActiveDiscoverBoardId(null);
      setDiscoverFilters(EMPTY_DISCOVER_FILTERS);
      return;
    }
    setDiscoverBoards(INITIAL_PREVIEW_DISCOVER_BOARDS);
    setActiveDiscoverBoardId(null);
    setDiscoverFilters(EMPTY_DISCOVER_FILTERS);
  };

  const handlePreviewDiscoverProfile = async (
    card: DiscoverCard,
  ): Promise<DiscoverProfilePreview | null> => {
    if (backendConnected) {
      return centerfoldApi.discoverPreviewProfile(card.provider, card.external_id, {
        resolvedProvider: card.resolved_provider,
        resolvedExternalId: card.resolved_external_id,
      });
    }
    return buildPreviewDiscoverProfile(card);
  };

  const handleFollowDiscoveredSubject = async (
    card: DiscoverCard,
    queueInitialDownloads: boolean,
  ): Promise<DiscoverFollowResponse> => {
    if (backendConnected) {
      const res = await centerfoldApi.followDiscoveredSubject({
        provider: card.provider,
        external_id: card.external_id,
        display_name: card.display_name,
        thumbnail_url: card.thumbnail_url,
        country: card.country,
        aliases: card.aliases,
        source_urls: card.source_urls,
        resolved_provider: card.resolved_provider,
        resolved_external_id: card.resolved_external_id,
        queue_initial_downloads: queueInitialDownloads,
      });
      const [, , , nextSchedules] = await Promise.all([
        probeSystem(),
        loadPeople(),
        loadDiscover(),
        centerfoldApi.listDownloadSchedules().catch(() => null),
      ]);
      if (nextSchedules) setDownloadSchedules(nextSchedules);
      return res;
    }

    const now = new Date().toISOString();
    const existing = localPeople.find(
      (p) => p.display_name.toLowerCase() === card.display_name.toLowerCase(),
    );

    let resultPerson: Person;
    let created = false;
    let merged = false;

    if (existing) {
      resultPerson = {
        ...existing,
        is_followed: true,
        updated_at: now,
      };
      setLocalPeople((prev) => prev.map((p) => (p.id === existing.id ? resultPerson : p)));
      merged = true;
    } else {
      const nextId = localPeople.reduce((m, p) => Math.max(m, p.id), 0) + 1;
      const previewProf = buildPreviewDiscoverProfile(card);
      resultPerson = {
        id: nextId,
        slug: card.display_name.toLowerCase().replace(/[^a-z0-9]+/g, '-') || `subject-${nextId}`,
        display_name: card.display_name,
        sort_name: card.display_name,
        bio: previewProf.bio,
        birthdate: previewProf.birthdate,
        country: card.country,
        avatar_media_id: null,
        cover_media_id: null,
        avatar_thumb_url: card.thumbnail_url,
        preview_portrait_url: card.thumbnail_url ?? undefined,
        is_favorite: false,
        is_followed: true,
        aliases: card.aliases.map((alias, idx) => ({
          id: nextId * 100 + idx,
          alias,
          is_primary: false,
          created_at: now,
        })),
        external_ids: previewProf.external_ids.map((ext, idx) => ({
          id: nextId * 200 + idx,
          provider: ext.provider,
          external_id: ext.external_id,
          url: ext.url,
          metadata: {},
          created_at: now,
          updated_at: now,
        })),
        media_counts: { total: 0, photos: 0, clips: 0 },
        created_at: now,
        updated_at: now,
      };
      setLocalPeople((prev) => [...prev, resultPerson]);
      created = true;
    }

    let queuedJobs: JobRecord[] = [];
    if (queueInitialDownloads && card.source_urls.length > 0) {
      const urlsToQueue = card.source_urls.slice(0, 3);
      queuedJobs = urlsToQueue.map((u, idx) => ({
        id: `download-follow-${Date.now().toString(36)}-${idx}`,
        job_type: 'download',
        status: 'queued',
        payload: {
          url: u,
          domain: new URL(u).hostname.toLowerCase(),
          requested_tool: 'auto',
          resolved_tool: 'gallery-dl',
          person_id: resultPerson.id,
          person_name: resultPerson.display_name,
          source_override: null,
        },
        result: {},
        progress_current: 0,
        progress_total: 0,
        attempt_count: 0,
        max_attempts: 3,
        next_retry_at: null,
        target_domain: new URL(u).hostname.toLowerCase(),
        error_message: null,
        created_at: now,
        started_at: null,
        finished_at: null,
        logs: [],
      }));
      setDownloadJobs((prev) => [...queuedJobs, ...prev]);
    }

    const autoSources = detectPreviewDownloadSourcesForPerson(
      resultPerson,
      downloadSchedules,
      downloadProfiles,
      card.source_urls,
    );
    if (autoSources.length > 0) {
      setDownloadSchedules((prev) => [...autoSources, ...prev]);
    }

    return {
      person: resultPerson,
      created,
      merged,
      folder_path: `/data/People/${resultPerson.display_name}`,
      avatar_imported: Boolean(card.thumbnail_url),
      queued_jobs: queuedJobs,
      auto_created_schedules: autoSources,
    };
  };

  const handleSaveProvidersConfig = async (
    payload: ProvidersConfigUpdatePayload,
  ): Promise<ProvidersConfigResponse> => {
    if (backendConnected) {
      const updated = await centerfoldApi.updateProvidersConfig(payload);
      setProvidersConfig(updated);
      await probeSystem();
      return updated;
    }

    const maskKey = (k: string) => (k.length <= 4 ? '••••' : `••••${k.slice(-4)}`);
    const nextCfg: ProvidersConfigResponse = {
      ...providersConfig,
      tmdb: {
        ...providersConfig.tmdb,
        enabled: payload.tmdb?.enabled ?? providersConfig.tmdb.enabled,
        include_adult: payload.tmdb?.include_adult ?? providersConfig.tmdb.include_adult,
        has_api_key: payload.tmdb?.clear_api_key
          ? false
          : payload.tmdb?.api_key
            ? true
            : providersConfig.tmdb.has_api_key,
        api_key_hint: payload.tmdb?.clear_api_key
          ? null
          : payload.tmdb?.api_key
            ? maskKey(payload.tmdb.api_key)
            : providersConfig.tmdb.api_key_hint,
      },
      stashdb: {
        ...providersConfig.stashdb,
        enabled: payload.stashdb?.enabled ?? providersConfig.stashdb.enabled,
        endpoint: payload.stashdb?.endpoint ?? providersConfig.stashdb.endpoint,
        has_api_key: payload.stashdb?.clear_api_key
          ? false
          : payload.stashdb?.api_key
            ? true
            : providersConfig.stashdb.has_api_key,
        api_key_hint: payload.stashdb?.clear_api_key
          ? null
          : payload.stashdb?.api_key
            ? maskKey(payload.stashdb.api_key)
            : providersConfig.stashdb.api_key_hint,
      },
      reddit: {
        ...providersConfig.reddit,
        enabled: payload.reddit?.enabled ?? providersConfig.reddit.enabled,
        subreddits: payload.reddit?.subreddits ?? providersConfig.reddit.subreddits,
        timeframe: payload.reddit?.timeframe ?? providersConfig.reddit.timeframe,
        posts_per_subreddit:
          payload.reddit?.posts_per_subreddit ?? providersConfig.reddit.posts_per_subreddit,
      },
      babepedia: {
        ...providersConfig.babepedia,
        enabled: payload.babepedia?.enabled ?? providersConfig.babepedia?.enabled ?? true,
        rate_limit_sec:
          payload.babepedia?.rate_limit_sec ?? providersConfig.babepedia?.rate_limit_sec ?? 1.5,
        cache_ttl_hours:
          payload.babepedia?.cache_ttl_hours ?? providersConfig.babepedia?.cache_ttl_hours ?? 24,
      },
    };
    setProvidersConfig(nextCfg);
    return nextCfg;
  };

  // ---------------------------------------------------------------------------
  // External Integrations (Stash & Whisparr) Actions
  // ---------------------------------------------------------------------------
  const handleSaveIntegrationsConfig = async (
    payload: IntegrationsConfigUpdatePayload,
  ): Promise<IntegrationsConfigResponse> => {
    if (backendConnected) {
      const updated = await centerfoldApi.updateIntegrationsConfig(payload);
      setIntegrationsConfig(updated);
      await probeSystem();
      return updated;
    }

    const maskKey = (k: string) => (k.length <= 4 ? '••••' : `••••${k.slice(-4)}`);
    const nextCfg: IntegrationsConfigResponse = {
      ...integrationsConfig,
      stash: {
        ...integrationsConfig.stash,
        enabled: payload.stash?.enabled ?? integrationsConfig.stash.enabled,
        url: payload.stash?.url ?? integrationsConfig.stash.url,
        has_api_key: payload.stash?.clear_api_key
          ? false
          : payload.stash?.api_key
            ? true
            : integrationsConfig.stash.has_api_key,
        api_key_hint: payload.stash?.clear_api_key
          ? null
          : payload.stash?.api_key
            ? maskKey(payload.stash.api_key)
            : integrationsConfig.stash.api_key_hint,
      },
      whisparr: {
        ...integrationsConfig.whisparr,
        enabled: payload.whisparr?.enabled ?? integrationsConfig.whisparr.enabled,
        url: payload.whisparr?.url ?? integrationsConfig.whisparr.url,
        root_folder_path:
          payload.whisparr?.root_folder_path ?? integrationsConfig.whisparr.root_folder_path,
        quality_profile_id:
          payload.whisparr?.quality_profile_id !== undefined
            ? payload.whisparr.quality_profile_id
            : integrationsConfig.whisparr.quality_profile_id,
        has_api_key: payload.whisparr?.clear_api_key
          ? false
          : payload.whisparr?.api_key
            ? true
            : integrationsConfig.whisparr.has_api_key,
        api_key_hint: payload.whisparr?.clear_api_key
          ? null
          : payload.whisparr?.api_key
            ? maskKey(payload.whisparr.api_key)
            : integrationsConfig.whisparr.api_key_hint,
      },
    };
    setIntegrationsConfig(nextCfg);
    return nextCfg;
  };

  const handleTestStashConnection = async (
    payload?: IntegrationTestRequest,
  ): Promise<IntegrationTestResponse> => {
    if (backendConnected) {
      return centerfoldApi.testStashConnection(payload);
    }
    const target = payload?.url || integrationsConfig.stash.url;
    if (!target || !/^https?:\/\//i.test(target)) {
      return {
        integration_key: 'stash',
        ok: false,
        message: 'Stash URL must start with http:// or https://.',
        version: null,
        latency_ms: 4,
        details: {},
      };
    }
    return {
      integration_key: 'stash',
      ok: true,
      message: 'Preview mode: Stash v0.27.2 reachable (1,240 scenes, 184 performers).',
      version: 'v0.27.2',
      latency_ms: 18,
      details: { scene_count: 1240, performer_count: 184 },
    };
  };

  const handleTestWhisparrConnection = async (
    payload?: IntegrationTestRequest,
  ): Promise<IntegrationTestResponse> => {
    if (backendConnected) {
      return centerfoldApi.testWhisparrConnection(payload);
    }
    const target = payload?.url || integrationsConfig.whisparr.url;
    if (!target || !/^https?:\/\//i.test(target)) {
      return {
        integration_key: 'whisparr',
        ok: false,
        message: 'Whisparr URL must start with http:// or https://.',
        version: null,
        latency_ms: 4,
        details: {},
      };
    }
    return {
      integration_key: 'whisparr',
      ok: true,
      message: 'Preview mode: Whisparr v3.0.0 reachable (1 root folder, 2 quality profiles).',
      version: '3.0.0',
      latency_ms: 21,
      details: {
        root_folders: ['/media/scenes'],
        quality_profiles: [
          { id: 1, name: 'HD-1080p' },
          { id: 2, name: 'Ultra-HD' },
        ],
      },
    };
  };

  const handleMonitorWhisparr = async (person: Person): Promise<WhisparrActionResponse> => {
    if (backendConnected) {
      const res = await centerfoldApi.monitorPersonInWhisparr(person.id);
      setProfileWhisparrStatus(res.status);
      void loadPersonProfile();
      return res;
    }
    setPreviewWhisparrOverrides((prev) => ({ ...prev, [person.id]: 'monitored' }));
    const nextStatus = buildPreviewWhisparrStatus(person, integrationsConfig, 'monitored');
    setProfileWhisparrStatus(nextStatus);
    return {
      ok: true,
      action: 'add_and_monitor',
      message: `Added and monitored ${person.display_name} in Whisparr (preview mode).`,
      command_id: null,
      status: nextStatus,
    };
  };

  const handleTriggerWhisparrSearch = async (person: Person): Promise<WhisparrActionResponse> => {
    if (backendConnected) {
      const res = await centerfoldApi.triggerWhisparrMissingSearch(person.id);
      setProfileWhisparrStatus(res.status);
      return res;
    }
    const status =
      profileWhisparrStatus ?? buildPreviewWhisparrStatus(person, integrationsConfig, 'monitored');
    return {
      ok: true,
      action: 'missing_search',
      message: `Triggered Whisparr missing scene search for ${person.display_name} (command #420).`,
      command_id: 420,
      status,
    };
  };

  // ---------------------------------------------------------------------------
  // Per-Source Download Settings Actions
  // ---------------------------------------------------------------------------
  const handleCreateDownloadProfile = async (
    payload: DownloadSourceProfilePayload,
  ): Promise<DownloadSourceProfile> => {
    if (backendConnected) {
      const created = await centerfoldApi.createDownloadProfile(payload);
      setDownloadProfiles((prev) => [...prev.filter((p) => p.slug !== created.slug), created]);
      return created;
    }
    const slug =
      (payload.slug || payload.display_name)
        .toLowerCase()
        .replace(/[^a-z0-9_-]+/g, '-')
        .replace(/^-|-$/g, '') || `source-${Date.now().toString(36)}`;
    const created: DownloadSourceProfile = {
      slug,
      display_name: payload.display_name,
      domains: payload.domains,
      enabled: payload.enabled,
      preferred_tool: payload.preferred_tool,
      max_items: payload.max_items,
      sleep_request_sec: payload.sleep_request_sec,
      media_filter: payload.media_filter,
      use_archive: payload.use_archive,
      max_filesize_mb: payload.max_filesize_mb,
      notes: payload.notes,
      is_builtin: false,
      updated_at: new Date().toISOString(),
    };
    setDownloadProfiles((prev) => [...prev.filter((p) => p.slug !== slug), created]);
    return created;
  };

  const handleUpdateDownloadProfile = async (
    slug: string,
    payload: DownloadSourceProfilePayload,
  ): Promise<DownloadSourceProfile> => {
    if (backendConnected) {
      const updated = await centerfoldApi.updateDownloadProfile(slug, payload);
      setDownloadProfiles((prev) => prev.map((p) => (p.slug === slug ? updated : p)));
      return updated;
    }
    let updatedProfile: DownloadSourceProfile | null = null;
    const now = new Date().toISOString();
    setDownloadProfiles((prev) =>
      prev.map((p) => {
        if (p.slug !== slug) return p;
        updatedProfile = {
          ...p,
          display_name: payload.display_name,
          domains: slug === 'default' ? [] : payload.domains,
          enabled: slug === 'default' ? true : payload.enabled,
          preferred_tool: payload.preferred_tool,
          max_items: payload.max_items,
          sleep_request_sec: payload.sleep_request_sec,
          media_filter: payload.media_filter,
          use_archive: payload.use_archive,
          max_filesize_mb: payload.max_filesize_mb,
          notes: payload.notes,
          updated_at: now,
        };
        return updatedProfile;
      }),
    );
    return (
      updatedProfile ?? {
        slug,
        display_name: payload.display_name,
        domains: payload.domains,
        enabled: payload.enabled,
        preferred_tool: payload.preferred_tool,
        max_items: payload.max_items,
        sleep_request_sec: payload.sleep_request_sec,
        media_filter: payload.media_filter,
        use_archive: payload.use_archive,
        max_filesize_mb: payload.max_filesize_mb,
        notes: payload.notes,
        is_builtin: false,
        updated_at: now,
      }
    );
  };

  const handleDeleteDownloadProfile = async (slug: string) => {
    if (backendConnected) {
      await centerfoldApi.deleteDownloadProfile(slug);
    }
    setDownloadProfiles((prev) => prev.filter((p) => p.slug !== slug));
  };

  const handleResetDownloadProfiles = async () => {
    if (backendConnected) {
      const restored = await centerfoldApi.resetDownloadProfiles();
      setDownloadProfiles(restored);
      return;
    }
    setDownloadProfiles(INITIAL_PREVIEW_DOWNLOAD_PROFILES);
  };

  // ---------------------------------------------------------------------------
  // Download Scheduler Actions
  // ---------------------------------------------------------------------------
  const handleCreateSchedule = async (
    payload: DownloadSchedulePayload,
  ): Promise<DownloadSchedule> => {
    if (backendConnected) {
      const created = await centerfoldApi.createDownloadSchedule(payload);
      setDownloadSchedules((prev) => [created, ...prev]);
      return created;
    }
    const now = new Date();
    const nextRun = new Date(now.getTime() + payload.interval_minutes * 60_000).toISOString();
    const person = payload.person_id
      ? localPeople.find((p) => p.id === payload.person_id)
      : null;
    const nextId = downloadSchedules.reduce((m, s) => Math.max(m, s.id), 0) + 1;
    const created: DownloadSchedule = {
      id: nextId,
      name: payload.name,
      scope_type: payload.scope_type,
      person_id: payload.person_id ?? null,
      person_name: person?.display_name ?? null,
      source_slug: payload.source_slug ?? null,
      urls: payload.urls ?? [],
      tool: payload.tool ?? 'auto',
      interval_minutes: payload.interval_minutes,
      max_items_override: payload.max_items_override ?? null,
      enabled: payload.enabled ?? true,
      last_run_at: null,
      next_run_at: nextRun,
      last_status: null,
      last_job_ids: [],
      last_error: null,
      created_at: now.toISOString(),
      updated_at: now.toISOString(),
    };
    setDownloadSchedules((prev) => [created, ...prev]);
    return created;
  };

  const handleUpdateSchedule = async (
    scheduleId: number,
    payload: Partial<DownloadSchedulePayload>,
  ): Promise<DownloadSchedule> => {
    if (backendConnected) {
      const updated = await centerfoldApi.updateDownloadSchedule(scheduleId, payload);
      setDownloadSchedules((prev) => prev.map((s) => (s.id === scheduleId ? updated : s)));
      return updated;
    }
    const now = new Date();
    let updatedRec: DownloadSchedule | null = null;
    setDownloadSchedules((prev) =>
      prev.map((s) => {
        if (s.id !== scheduleId) return s;
        const nextInterval = payload.interval_minutes ?? s.interval_minutes;
        const personId = payload.person_id !== undefined ? payload.person_id : s.person_id;
        const person = personId ? localPeople.find((p) => p.id === personId) : null;
        updatedRec = {
          ...s,
          name: payload.name ?? s.name,
          scope_type: payload.scope_type ?? s.scope_type,
          person_id: personId ?? null,
          person_name: person?.display_name ?? null,
          source_slug:
            payload.source_slug !== undefined ? payload.source_slug : s.source_slug,
          urls: payload.urls ?? s.urls,
          tool: payload.tool ?? s.tool,
          interval_minutes: nextInterval,
          max_items_override:
            payload.max_items_override !== undefined
              ? payload.max_items_override
              : s.max_items_override,
          enabled: payload.enabled !== undefined ? payload.enabled : s.enabled,
          next_run_at: new Date(now.getTime() + nextInterval * 60_000).toISOString(),
          updated_at: now.toISOString(),
        };
        return updatedRec;
      }),
    );
    return updatedRec!;
  };

  const handleDeleteSchedule = async (scheduleId: number) => {
    if (backendConnected) {
      await centerfoldApi.deleteDownloadSchedule(scheduleId);
    }
    setDownloadSchedules((prev) => prev.filter((s) => s.id !== scheduleId));
  };

  const handleRunScheduleNow = async (scheduleId: number): Promise<ScheduleRunResponse> => {
    if (backendConnected) {
      const res = await centerfoldApi.runDownloadScheduleNow(scheduleId);
      setDownloadSchedules((prev) =>
        prev.map((s) => (s.id === scheduleId ? res.schedule : s)),
      );
      if (res.queued_jobs.length > 0) {
        setDownloadJobs((prev) => [...res.queued_jobs, ...prev]);
      }
      return res;
    }
    const now = new Date();
    const target = downloadSchedules.find((s) => s.id === scheduleId);
    if (!target) {
      throw new Error('Schedule not found.');
    }
    const jobId = `download-sched-${Date.now().toString(36)}`;
    const sampleUrl =
      target.urls[0] ||
      (target.source_slug === 'instagram'
        ? 'https://instagram.com/clairedelacroix'
        : 'https://x.com/example_handle');
    const profile =
      downloadProfiles.find((p) => p.slug === target.source_slug) ??
      downloadProfiles.find((p) => p.slug === 'default');
    const effectiveCap = target.max_items_override ?? profile?.max_items ?? null;
    const fakeJob: JobRecord = {
      id: jobId,
      job_type: 'download',
      status: 'completed',
      payload: {
        url: sampleUrl,
        domain: new URL(sampleUrl).hostname.toLowerCase(),
        requested_tool: target.tool,
        resolved_tool: profile?.preferred_tool === 'yt-dlp' ? 'yt-dlp' : 'gallery-dl',
        person_id: target.person_id,
        person_name: target.person_name,
        source_override: target.source_slug,
        profile_slug: profile?.slug ?? 'default',
        max_items_override: effectiveCap,
      },
      result: {
        tool: profile?.preferred_tool === 'yt-dlp' ? 'yt-dlp' : 'gallery-dl',
        profile_slug: profile?.slug ?? 'default',
        ...(effectiveCap != null ? { max_items_applied: effectiveCap } : {}),
        staged_files: 4,
        imported: 4,
        duplicates_skipped: 0,
        errors: 0,
      },
      progress_current: 4,
      progress_total: 4,
      attempt_count: 1,
      max_attempts: 3,
      next_retry_at: null,
      target_domain: new URL(sampleUrl).hostname.toLowerCase(),
      error_message: null,
      created_at: now.toISOString(),
      started_at: now.toISOString(),
      finished_at: now.toISOString(),
      logs: [
        {
          id: 1,
          level: 'INFO',
          message: `Triggered from schedule '${target.name}' (cap=${effectiveCap ?? 'unlimited'}).`,
          created_at: now.toISOString(),
        },
      ],
    };
    const updatedSched: DownloadSchedule = {
      ...target,
      last_run_at: now.toISOString(),
      next_run_at: new Date(now.getTime() + target.interval_minutes * 60_000).toISOString(),
      last_status: 'queued',
      last_job_ids: [jobId],
      last_error: null,
      updated_at: now.toISOString(),
    };
    setDownloadSchedules((prev) =>
      prev.map((s) => (s.id === scheduleId ? updatedSched : s)),
    );
    setDownloadJobs((prev) => [fakeJob, ...prev]);
    return {
      schedule: updatedSched,
      queued_jobs: [fakeJob],
      message: `Queued 1 job for schedule '${target.name}' (preview mode).`,
    };
  };

  const handleSyncPersonDownloadSources = async (
    personId: number,
  ): Promise<PersonDownloadSourcesSyncResponse> => {
    if (backendConnected) {
      const res = await centerfoldApi.syncPersonDownloadSources(personId);
      const allSchedules = await centerfoldApi.listDownloadSchedules().catch(() => null);
      if (allSchedules) {
        setDownloadSchedules(allSchedules);
      } else if (res.created_schedules.length > 0) {
        setDownloadSchedules((prev) => [...res.created_schedules, ...prev]);
      }
      return res;
    }

    const person =
      localPeople.find((p) => p.id === personId) ??
      (profilePerson?.id === personId ? profilePerson : null);
    if (!person) {
      throw new Error('Subject not found.');
    }
    const created = detectPreviewDownloadSourcesForPerson(
      person,
      downloadSchedules,
      downloadProfiles,
    );
    const nextAll = created.length > 0 ? [...created, ...downloadSchedules] : downloadSchedules;
    if (created.length > 0) {
      setDownloadSchedules(nextAll);
    }
    return {
      person_id: personId,
      created_count: created.length,
      created_schedules: created,
      schedules: nextAll.filter((s) => s.person_id === personId),
    };
  };

  // ---------------------------------------------------------------------------
  // Unified Multi-Source Tags Hub Actions
  // ---------------------------------------------------------------------------
  const refreshHubTags = useCallback(async () => {
    if (!backendConnected) return;
    setHubTagsLoading(true);
    try {
      const [hubList, simpleTags] = await Promise.all([
        centerfoldApi.listHubTags({ limit: 250 }),
        centerfoldApi.listTags(),
      ]);
      setHubTags(hubList);
      setTags(simpleTags);
    } finally {
      setHubTagsLoading(false);
    }
  }, [backendConnected]);

  const handleSyncHubTags = async (sources: TagSyncSource[]): Promise<TagsSyncResponse> => {
    if (backendConnected) {
      const res = await centerfoldApi.syncHubTags(sources);
      await refreshHubTags();
      return res;
    }
    const wantAll = sources.includes('all');
    const results = [];
    if (wantAll || sources.includes('stash')) {
      results.push({
        source: 'stash',
        ok: Boolean(integrationsConfig.stash.enabled && integrationsConfig.stash.url),
        imported: 0,
        updated: 2,
        links_added: 3,
        message: 'Preview mode: synced Stash tag catalog and performer tag links.',
      });
    }
    if (wantAll || sources.includes('sidecar')) {
      results.push({
        source: 'sidecar',
        ok: true,
        imported: 0,
        updated: 2,
        links_added: 2,
        message: 'Preview mode: extracted tags from sidecar metadata and Babepedia profiles.',
      });
    }
    if (wantAll || sources.includes('stashdb')) {
      results.push({
        source: 'stashdb',
        ok: Boolean(providersConfig.stashdb.enabled && providersConfig.stashdb.has_api_key),
        imported: 0,
        updated: 1,
        links_added: 0,
        message: 'Preview mode: synced StashDB taxonomy.',
      });
    }
    return {
      total_imported: 0,
      total_updated: results.reduce((acc, r) => acc + r.updated, 0),
      total_links_added: results.reduce((acc, r) => acc + r.links_added, 0),
      results,
    };
  };

  const handleCreateHubTag = async (payload: HubTagCreatePayload): Promise<HubTag> => {
    if (backendConnected) {
      const created = await centerfoldApi.createHubTag(payload);
      await refreshHubTags();
      return created;
    }
    const slug =
      payload.name
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/^-|-$/g, '') || `tag-${Date.now().toString(36)}`;
    const existing = hubTags.find((t) => t.slug === slug);
    if (existing) return existing;
    const now = new Date().toISOString();
    const created: HubTag = {
      id: hubTags.reduce((m, t) => Math.max(m, t.id), 0) + 1,
      name: payload.name,
      slug,
      source: 'local',
      external_id: null,
      description: payload.description ?? '',
      aliases: payload.aliases ?? [],
      category: payload.category ?? null,
      local_media_count: 0,
      local_people_count: 0,
      external_scene_count: 0,
      external_performer_count: 0,
      created_at: now,
      updated_at: now,
    };
    setHubTags((prev) => [created, ...prev]);
    return created;
  };

  const handleDeleteHubTag = async (tagId: number) => {
    if (backendConnected) {
      await centerfoldApi.deleteHubTag(tagId);
      await refreshHubTags();
      return;
    }
    setHubTags((prev) => prev.filter((t) => t.id !== tagId));
  };

  const handleLoadTagDetail = async (tagSlug: string): Promise<TagDetailResponse> => {
    if (backendConnected) {
      return centerfoldApi.getHubTagDetail(tagSlug, 48);
    }
    const tag = hubTags.find((t) => t.slug === tagSlug);
    if (!tag) throw new Error('Tag not found.');
    const matchingMedia = localMedia.filter((m) =>
      m.tags.some((t) => t.toLowerCase() === tag.name.toLowerCase() || t.toLowerCase() === tag.slug),
    );
    const mediaPersonIds = new Set(
      matchingMedia.map((m) => m.person_id).filter((id): id is number => id != null),
    );
    const matchingPeople =
      mediaPersonIds.size > 0
        ? localPeople.filter((p) => mediaPersonIds.has(p.id))
        : tag.local_people_count > 0
          ? localPeople.slice(0, tag.local_people_count)
          : [];
    return {
      tag,
      people: matchingPeople,
      media: matchingMedia,
      media_total: matchingMedia.length,
    };
  };

  // ---------------------------------------------------------------------------
  // Browser History routing & document title sync
  // ---------------------------------------------------------------------------
  useEffect(() => {
    const handlePopState = () => {
      const next = parseLocation();
      setSection(next.section);
      setSettingsTab(next.settingsTab);
      setDownloadsTab(next.downloadsTab);
      setActivePersonId(next.personId);
      if (next.section === 'feed') {
        setFeedTag(next.feedTag);
        setFeedPage(1);
      }
      setMobileNavOpen(false);
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  useEffect(() => {
    const sectionLabels: Record<PrimarySection, string> = {
      feed: feedTag ? `#${feedTag} · Feed` : 'Feed',
      people: activePersonId !== null && profilePerson ? profilePerson.display_name : 'People',
      tags: 'Tags',
      discover: 'Discover',
      downloads:
        downloadsTab === 'scheduler'
          ? 'Scheduler · Downloads'
          : downloadsTab === 'profiles'
            ? 'Source Settings · Downloads'
            : 'Downloads',
      unsorted: 'Unsorted',
      settings: 'Settings',
    };
    document.title = `${sectionLabels[section]} — Centerfold`;
  }, [section, activePersonId, profilePerson, downloadsTab, feedTag]);

  // ---------------------------------------------------------------------------
  // Navigation helpers
  // ---------------------------------------------------------------------------
  const openPersonProfile = (personId: number) => {
    setSection('people');
    setActivePersonId(personId);
    setProfileSourceFilter('All');
    setProfileMediaType('all');
    setProfileMediaPage(1);
    setProfileStashPage(1);
    setMobileNavOpen(false);
    pushRouteUrl(buildRouteHref({ section: 'people', personId }));
  };

  const navigateSection = (target: PrimarySection) => {
    setSection(target);
    setActivePersonId(null);
    if (target === 'feed') {
      setFeedTag('');
    }
    setFeedPage(1);
    setMobileNavOpen(false);
    pushRouteUrl(
      buildRouteHref({
        section: target,
        settingsTab: target === 'settings' ? settingsTab : undefined,
        downloadsTab: target === 'downloads' ? downloadsTab : undefined,
      }),
    );
  };

  const navigateSettingsTab = (tab: SettingsSubTab) => {
    setSettingsTab(tab);
    setSection('settings');
    setActivePersonId(null);
    setMobileNavOpen(false);
    pushRouteUrl(settingsTabHref(tab));
  };

  const navigateDownloadsTab = (tab: DownloadsSubTab) => {
    setDownloadsTab(tab);
    setSection('downloads');
    setActivePersonId(null);
    setMobileNavOpen(false);
    pushRouteUrl(downloadsTabHref(tab));
  };

  const openLightbox = (items: MediaItem[], index: number) => {
    setLightboxItems(items);
    setLightboxIndex(index);
  };

  const identityDrawerPerson = useMemo(
    () =>
      allPeopleOptions.find((p) => p.id === identityDrawerPersonId) ??
      (profilePerson?.id === identityDrawerPersonId ? profilePerson : null),
    [allPeopleOptions, identityDrawerPersonId, profilePerson],
  );

  const handleToggleRailCollapsed = () => {
    setRailCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(RAIL_COLLAPSED_STORAGE_KEY, next ? '1' : '0');
      } catch {
        // Ignore storage restrictions
      }
      return next;
    });
  };

  const handleMediaViewModeChange = (mode: MediaViewMode) => {
    setMediaViewMode(mode);
    try {
      window.localStorage.setItem(MEDIA_VIEW_MODE_STORAGE_KEY, mode);
    } catch {
      // Ignore storage restrictions
    }
  };

  const handleDiscoverViewModeChange = (mode: MediaViewMode) => {
    setDiscoverViewMode(mode);
    try {
      window.localStorage.setItem(DISCOVER_VIEW_MODE_STORAGE_KEY, mode);
    } catch {
      // Ignore storage restrictions
    }
  };

  // Sync top masthead search draft with the active section's search state
  useEffect(() => {
    if (section === 'feed' || section === 'unsorted') {
      setGlobalSearchDraft(feedSearch);
    } else if (section === 'people' && activePersonId === null) {
      setGlobalSearchDraft(peopleSearch);
    } else if (section === 'discover') {
      setGlobalSearchDraft(discoverSearchQuery);
    } else {
      setGlobalSearchDraft('');
    }
  }, [section, activePersonId, feedSearch, peopleSearch, discoverSearchQuery]);

  // Global keyboard shortcut: '/' or Cmd/Ctrl+K focuses the top masthead search bar
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isEditing =
        target !== null &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable);

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        globalSearchInputRef.current?.focus();
        globalSearchInputRef.current?.select();
        return;
      }

      if (e.key === '/' && !isEditing && !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        globalSearchInputRef.current?.focus();
        globalSearchInputRef.current?.select();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const handleGlobalSearchChange = (value: string) => {
    setGlobalSearchDraft(value);
    if (section === 'feed' || section === 'unsorted') {
      setFeedSearch(value);
      setFeedPage(1);
    } else if (section === 'people' && activePersonId === null) {
      setPeopleSearch(value);
      setPeoplePage(1);
    } else if (section === 'discover' && !value.trim()) {
      setDiscoverSearchQuery('');
      setDiscoverPage(1);
    }
  };

  const handleGlobalSearchSubmit = (e: FormEvent) => {
    e.preventDefault();
    const cleaned = globalSearchDraft.trim();
    if (section === 'discover') {
      setDiscoverSearchQuery(cleaned);
      setDiscoverPage(1);
      return;
    }
    if (section === 'feed' || section === 'unsorted') {
      setFeedSearch(cleaned);
      setFeedPage(1);
      return;
    }
    if (section === 'people' && activePersonId === null) {
      setPeopleSearch(cleaned);
      setPeoplePage(1);
      return;
    }
    // From a profile or utility page, submitting jumps directly to People search
    if (cleaned) {
      setPeopleSearch(cleaned);
      setPeoplePage(1);
      navigateSection('people');
    }
  };

  const globalSearchPlaceholder =
    section === 'feed' || section === 'unsorted'
      ? 'Search feed, subjects, filenames...'
      : section === 'people' && activePersonId === null
        ? 'Search people & aliases...'
        : section === 'discover'
          ? 'Search TMDB, Babepedia, StashDB, Reddit...'
          : 'Search subjects across archive...';

  const quickFollowedPeople = useMemo(
    () => allPeopleOptions.filter((p) => p.is_followed).slice(0, 6),
    [allPeopleOptions],
  );

  const navItems: Array<{ id: PrimarySection; label: string; icon: typeof LayoutGrid }> = [
    { id: 'feed', label: 'Feed', icon: LayoutGrid },
    { id: 'people', label: 'People', icon: Users },
    { id: 'tags', label: 'Tags', icon: Tag },
    { id: 'discover', label: 'Discover', icon: Compass },
    { id: 'downloads', label: 'Downloads', icon: Download },
    { id: 'unsorted', label: 'Unsorted', icon: Inbox },
    { id: 'settings', label: 'Settings', icon: Settings },
  ];

  const isPeopleDirectory = section === 'people' && activePersonId === null;

  return (
    <div className="flex min-h-screen flex-col bg-[#08080A] text-zinc-100">
      {/* Sticky Top Masthead Bar */}
      <header className="sticky top-0 z-30 h-16 border-b border-zinc-800/80 bg-[#0A0A0E]/92 backdrop-blur-md">
        <div className="flex h-full items-center gap-3 px-4 sm:px-6">
          {/* Left: Rail Toggle + Mobile Menu + Masthead Wordmark */}
          <div className="flex shrink-0 items-center gap-2.5">
            <button
              type="button"
              onClick={handleToggleRailCollapsed}
              title={railCollapsed ? 'Expand navigation rail' : 'Collapse navigation rail'}
              aria-label={railCollapsed ? 'Expand navigation rail' : 'Collapse navigation rail'}
              className="hidden h-9 w-9 items-center justify-center rounded-lg border border-zinc-800/85 bg-[#111114] text-zinc-400 transition-colors hover:border-[#D6B46C]/50 hover:text-white lg:inline-flex"
            >
              {railCollapsed ? (
                <PanelLeftOpen className="h-4 w-4" />
              ) : (
                <PanelLeftClose className="h-4 w-4" />
              )}
            </button>

            <button
              type="button"
              onClick={() => setMobileNavOpen((v) => !v)}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-800 bg-[#111114] text-zinc-300 lg:hidden"
              aria-label="Toggle navigation menu"
            >
              {mobileNavOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>

            <a
              href={sectionHref('feed')}
              onClick={(e) => {
                if (isModifiedClick(e)) return;
                e.preventDefault();
                navigateSection('feed');
              }}
              className="cf-masthead whitespace-nowrap text-xl font-bold text-white transition-opacity hover:opacity-90 sm:text-[22px]"
            >
              Centerfold
            </a>
          </div>

          {/* Center: Unified Global Search Omnibox */}
          <form
            onSubmit={handleGlobalSearchSubmit}
            className="relative mx-auto hidden min-w-0 flex-1 max-w-xl sm:block"
          >
            <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-zinc-500" />
            <input
              ref={globalSearchInputRef}
              type="search"
              value={globalSearchDraft}
              onChange={(e) => handleGlobalSearchChange(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Escape') {
                  e.currentTarget.blur();
                }
              }}
              placeholder={globalSearchPlaceholder}
              aria-label="Global archive search"
              className="w-full rounded-lg border border-zinc-800/90 bg-[#111114] py-2 pr-14 pl-10 text-sm text-zinc-100 placeholder:text-zinc-500 transition-colors focus:border-[#D6B46C]/75 focus:bg-[#0D0D11] focus:outline-none"
            />
            {globalSearchDraft ? (
              <button
                type="button"
                onClick={() => handleGlobalSearchChange('')}
                aria-label="Clear search"
                className="absolute top-1/2 right-3 -translate-y-1/2 text-zinc-500 hover:text-zinc-200"
              >
                <X className="h-4 w-4" />
              </button>
            ) : (
              <kbd className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 rounded border border-zinc-800 bg-[#08080A] px-1.5 py-0.5 font-mono text-[10px] text-zinc-500">
                /
              </kbd>
            )}
          </form>

          {/* Right: Single Contextual Primary Action */}
          <div className="ml-auto flex shrink-0 items-center sm:ml-0">
            {isPeopleDirectory ? (
              <button
                type="button"
                onClick={() => setAddModalOpen(true)}
                className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg bg-[#E11D48] px-3.5 py-2 text-xs font-semibold text-white shadow-md shadow-rose-950/35 transition-colors hover:bg-[#F43F5E]"
              >
                <UserPlus className="h-3.5 w-3.5" />
                <span>Add Subject</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setAddDownloadOpen(true)}
                className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg bg-[#E11D48] px-3.5 py-2 text-xs font-semibold text-white shadow-md shadow-rose-950/35 transition-colors hover:bg-[#F43F5E]"
              >
                <Plus className="h-3.5 w-3.5" />
                <span>Download</span>
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Mobile Slide-Down Navigation */}
      {mobileNavOpen && (
        <div className="border-b border-zinc-800 bg-[#0B0B0F] px-4 py-4 lg:hidden">
          <form onSubmit={handleGlobalSearchSubmit} className="relative mb-3 sm:hidden">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-zinc-500" />
            <input
              type="search"
              value={globalSearchDraft}
              onChange={(e) => handleGlobalSearchChange(e.target.value)}
              placeholder={globalSearchPlaceholder}
              className="w-full rounded-lg border border-zinc-800 bg-[#111114] py-2 pr-3 pl-9 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-[#D6B46C] focus:outline-none"
            />
          </form>
          <nav className="grid grid-cols-2 gap-1.5" aria-label="Mobile navigation">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = section === item.id;
              return (
                <a
                  key={item.id}
                  href={sectionHref(item.id)}
                  onClick={(e) => {
                    if (isModifiedClick(e)) return;
                    e.preventDefault();
                    navigateSection(item.id);
                  }}
                  aria-current={active ? 'page' : undefined}
                  className={`flex items-center gap-2.5 rounded-lg px-3 py-2.5 text-sm font-medium ${
                    active
                      ? 'bg-[#D6B46C]/15 text-[#E5C989] ring-1 ring-inset ring-[#D6B46C]/30'
                      : 'text-zinc-400 hover:bg-[#17171D] hover:text-zinc-100'
                  }`}
                >
                  <Icon className={`h-4 w-4 ${active ? 'text-[#E11D48]' : 'text-zinc-500'}`} />
                  <span>{item.label}</span>
                </a>
              );
            })}
          </nav>
        </div>
      )}

      {/* Workspace Body: Collapsible Left Rail + Glossy Main Canvas */}
      <div className="flex min-w-0 flex-1">
        {/* Desktop Collapsible Left Rail */}
        <aside
          aria-label="Primary sidebar"
          className={`sticky top-16 hidden h-[calc(100vh-4rem)] shrink-0 flex-col justify-between overflow-y-auto border-r border-zinc-800/80 bg-[#0B0B0F] py-5 transition-[width] duration-200 lg:flex ${
            railCollapsed ? 'w-[68px] px-2.5' : 'w-[232px] px-3.5'
          }`}
        >
          <div className="space-y-6">
            {/* Core Navigation */}
            <nav className="space-y-1" aria-label="Workspace navigation">
              {navItems.map((item) => {
                const Icon = item.icon;
                const active = section === item.id;
                return (
                  <a
                    key={item.id}
                    href={sectionHref(item.id)}
                    title={railCollapsed ? item.label : undefined}
                    aria-label={railCollapsed ? item.label : undefined}
                    onClick={(e) => {
                      if (isModifiedClick(e)) return;
                      e.preventDefault();
                      navigateSection(item.id);
                    }}
                    aria-current={active ? 'page' : undefined}
                    className={`flex items-center whitespace-nowrap rounded-lg py-2.5 text-sm font-medium transition-colors ${
                      railCollapsed ? 'justify-center px-0' : 'gap-3 px-3'
                    } ${
                      active
                        ? 'bg-[#D6B46C]/14 text-white ring-1 ring-inset ring-[#D6B46C]/30'
                        : 'text-zinc-400 hover:bg-[#17171D]/80 hover:text-zinc-100'
                    }`}
                  >
                    <Icon
                      className={`h-4 w-4 shrink-0 ${
                        active ? 'text-[#E11D48]' : 'text-zinc-500'
                      }`}
                    />
                    {!railCollapsed && <span>{item.label}</span>}
                  </a>
                );
              })}
            </nav>

            {/* Quick Shortcuts (Expanded Rail Only) */}
            {!railCollapsed && quickFollowedPeople.length > 0 && (
              <div className="space-y-2 border-t border-zinc-800/75 pt-5">
                <div className="flex items-center justify-between px-2">
                  <span className="text-[10px] font-semibold uppercase tracking-[0.18em] text-[#D6B46C]/85">
                    Followed
                  </span>
                  <span className="font-mono text-[10px] tabular-nums text-zinc-600">
                    {allPeopleOptions.filter((p) => p.is_followed).length}
                  </span>
                </div>
                <div className="space-y-0.5">
                  {quickFollowedPeople.map((p) => {
                    const thumb = p.avatar_thumb_url || p.preview_portrait_url;
                    const isCurrent = section === 'people' && activePersonId === p.id;
                    return (
                      <a
                        key={p.id}
                        href={personHref(p.id)}
                        onClick={(e) => {
                          if (isModifiedClick(e)) return;
                          e.preventDefault();
                          openPersonProfile(p.id);
                        }}
                        className={`flex items-center gap-2.5 rounded-lg px-2 py-1.5 text-xs transition-colors ${
                          isCurrent
                            ? 'bg-[#17171D] text-[#E5C989]'
                            : 'text-zinc-400 hover:bg-[#17171D]/70 hover:text-zinc-100'
                        }`}
                      >
                        <span className="h-6 w-6 shrink-0 overflow-hidden rounded-full border border-zinc-700/80 bg-[#17171D]">
                          {thumb ? (
                            <img
                              src={thumb}
                              alt=""
                              referrerPolicy="no-referrer"
                              className="h-full w-full object-cover"
                            />
                          ) : (
                            <span className="flex h-full w-full items-center justify-center font-editorial text-[11px] text-[#D6B46C]">
                              {p.display_name.charAt(0)}
                            </span>
                          )}
                        </span>
                        <span className="truncate font-medium">{p.display_name}</span>
                      </a>
                    );
                  })}
                </div>
              </div>
            )}

            {!railCollapsed && discoverBoards.length > 0 && (
              <div className="space-y-2 border-t border-zinc-800/75 pt-5">
                <div className="px-2 text-[10px] font-semibold uppercase tracking-[0.18em] text-[#D6B46C]/85">
                  Boards
                </div>
                <div className="space-y-0.5">
                  {discoverBoards.slice(0, 5).map((board) => {
                    const isCurrent = section === 'discover' && activeDiscoverBoardId === board.id;
                    return (
                      <button
                        key={board.id}
                        type="button"
                        onClick={() => {
                          if (section !== 'discover') {
                            navigateSection('discover');
                          }
                          handleSelectDiscoverBoard(board);
                        }}
                        className={`flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left text-xs transition-colors ${
                          isCurrent
                            ? 'bg-[#17171D] text-[#E5C989]'
                            : 'text-zinc-400 hover:bg-[#17171D]/70 hover:text-zinc-100'
                        }`}
                      >
                        <Layers
                          className={`h-3.5 w-3.5 shrink-0 ${
                            isCurrent ? 'text-[#D6B46C]' : 'text-zinc-600'
                          }`}
                        />
                        <span className="truncate">{board.name}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>

          {/* Rail Footer */}
          <div className="mt-6 border-t border-zinc-800/80 pt-4 text-xs text-zinc-500">
            {railCollapsed ? (
              <div
                title={`${layout.counts.people} subjects · ${layout.counts.media_items} files`}
                className="text-center font-mono text-[11px] tabular-nums text-zinc-500"
              >
                {layout.counts.media_items}
              </div>
            ) : (
              <div className="px-2">
                <div className="font-mono text-[11px] tabular-nums text-zinc-400">
                  {layout.counts.people} subjects · {layout.counts.media_items} files
                </div>
                <div className="mt-1 text-[11px] text-zinc-600">
                  {backendConnected ? 'Connected to /config' : 'Preview workspace'}
                </div>
              </div>
            )}
          </div>
        </aside>

        {/* Main Workspace Canvas */}
        <main className="cf-glossy-canvas min-w-0 flex-1">
          <div className="mx-auto w-full max-w-[1600px] px-5 py-7 sm:px-8 sm:py-9 lg:px-10">
            {section === 'feed' && (
              <FeedView
                mode="feed"
                items={feedItems}
                total={feedTotal}
                page={feedPage}
                totalPages={feedTotalPages}
                loading={feedLoading}
                scope={feedScope}
                mediaType={feedMediaType}
                selectedTag={feedTag}
                searchQuery={feedSearch}
                sortBy={feedSortBy}
                sortDir={feedSortDir}
                viewMode={mediaViewMode}
                tags={tags}
                onScopeChange={(next) => {
                  setFeedScope(next);
                  setFeedPage(1);
                }}
                onMediaTypeChange={(next) => {
                  setFeedMediaType(next);
                  setFeedPage(1);
                }}
                onTagChange={(next) => {
                  setFeedTag(next);
                  setFeedPage(1);
                  pushRouteUrl(buildRouteHref({ section: 'feed', feedTag: next }), true);
                }}
                onSearchChange={(q) => {
                  setFeedSearch(q);
                  setFeedPage(1);
                }}
                onSortByChange={(next) => {
                  setFeedSortBy(next);
                  if (next === 'random' && feedShuffleSeed === null) {
                    setFeedShuffleSeed(Math.floor(Math.random() * 1_900_000_000) + 1);
                  }
                  setFeedPage(1);
                }}
                onSortDirToggle={() => {
                  setFeedSortDir((d) => (d === 'desc' ? 'asc' : 'desc'));
                  setFeedPage(1);
                }}
                onReshuffle={() => {
                  setFeedSortBy('random');
                  setFeedShuffleSeed(Math.floor(Math.random() * 1_900_000_000) + 1);
                  setFeedPage(1);
                }}
                onViewModeChange={handleMediaViewModeChange}
                onPageChange={setFeedPage}
                onOpenLightbox={(idx) => openLightbox(feedItems, idx)}
                onToggleFavorite={handleToggleMediaFavorite}
                onSelectPerson={openPersonProfile}
              />
            )}

            {section === 'unsorted' && (
              <FeedView
                mode="unsorted"
                items={feedItems}
                total={feedTotal}
                page={feedPage}
                totalPages={feedTotalPages}
                loading={feedLoading}
                scope="unsorted"
                mediaType={feedMediaType}
                selectedTag=""
                searchQuery={feedSearch}
                sortBy={feedSortBy}
                sortDir={feedSortDir}
                viewMode={mediaViewMode}
                tags={[]}
                onScopeChange={() => {}}
                onMediaTypeChange={(next) => {
                  setFeedMediaType(next);
                  setFeedPage(1);
                }}
                onTagChange={() => {}}
                onSearchChange={(q) => {
                  setFeedSearch(q);
                  setFeedPage(1);
                }}
                onSortByChange={(next) => {
                  setFeedSortBy(next);
                  if (next === 'random' && feedShuffleSeed === null) {
                    setFeedShuffleSeed(Math.floor(Math.random() * 1_900_000_000) + 1);
                  }
                  setFeedPage(1);
                }}
                onSortDirToggle={() => {
                  setFeedSortDir((d) => (d === 'desc' ? 'asc' : 'desc'));
                  setFeedPage(1);
                }}
                onReshuffle={() => {
                  setFeedSortBy('random');
                  setFeedShuffleSeed(Math.floor(Math.random() * 1_900_000_000) + 1);
                  setFeedPage(1);
                }}
                onViewModeChange={handleMediaViewModeChange}
                onPageChange={setFeedPage}
                onOpenLightbox={(idx) => openLightbox(feedItems, idx)}
                onToggleFavorite={handleToggleMediaFavorite}
                onSelectPerson={openPersonProfile}
              />
            )}

            {section === 'people' && activePersonId !== null && !profilePerson && (
              <div className="space-y-8">
                <div className="h-5 w-32 animate-pulse rounded bg-[#17171D]" />
                <div className="grid grid-cols-1 gap-8 rounded-2xl border border-zinc-800/80 bg-[#111114] p-8 md:grid-cols-[216px_1fr]">
                  <div className="aspect-[3/4] w-44 animate-pulse rounded-xl bg-[#17171D] md:w-full" />
                  <div className="space-y-4 py-2">
                    <div className="h-10 w-64 animate-pulse rounded-lg bg-[#17171D]" />
                    <div className="h-4 w-48 animate-pulse rounded bg-[#17171D]" />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-5 md:grid-cols-4">
                  {Array.from({ length: 8 }).map((_, idx) => (
                    <div
                      key={idx}
                      className="aspect-[3/4] animate-pulse rounded-2xl border border-zinc-800/70 bg-[#111114]"
                    />
                  ))}
                </div>
              </div>
            )}

            {section === 'people' && activePersonId !== null && profilePerson && (
              <PersonProfilePage
                person={profilePerson}
                sources={profileSources}
                mediaItems={profileMedia}
                mediaTotal={profileMediaTotal}
                mediaPage={profileMediaPage}
                mediaTotalPages={profileMediaTotalPages}
                selectedSource={profileSourceFilter}
                mediaType={profileMediaType}
                sortBy={profileSortBy}
                sortDir={profileSortDir}
                shuffleSeed={profileShuffleSeed}
                viewMode={mediaViewMode}
                clipMaxDurationSec={clipMaxDurationSec}
                loading={profileLoading}
                stashScenes={profileStashScenes}
                stashLoading={profileStashLoading}
                whisparrStatus={profileWhisparrStatus}
                whisparrLoading={profileWhisparrLoading}
                downloadSources={downloadSchedules.filter((s) => s.person_id === profilePerson.id)}
                downloadProfiles={downloadProfiles}
                onBack={() => {
                  setActivePersonId(null);
                  pushRouteUrl(sectionHref('people'));
                }}
                onSelectSource={(src) => {
                  setProfileSourceFilter(src);
                  setProfileMediaPage(1);
                }}
                onSelectMediaType={(mt) => {
                  setProfileMediaType(mt);
                  setProfileMediaPage(1);
                }}
                onSortByChange={(next) => {
                  setProfileSortBy(next);
                  if (next === 'random' && profileShuffleSeed === null) {
                    setProfileShuffleSeed(Math.floor(Math.random() * 1_900_000_000) + 1);
                  }
                  setProfileMediaPage(1);
                }}
                onSortDirToggle={() => {
                  setProfileSortDir((d) => (d === 'desc' ? 'asc' : 'desc'));
                  setProfileMediaPage(1);
                }}
                onReshuffle={() => {
                  setProfileSortBy('random');
                  setProfileShuffleSeed(Math.floor(Math.random() * 1_900_000_000) + 1);
                  setProfileMediaPage(1);
                }}
                onViewModeChange={handleMediaViewModeChange}
                onPageChange={setProfileMediaPage}
                onStashPageChange={setProfileStashPage}
                onMonitorWhisparr={handleMonitorWhisparr}
                onTriggerWhisparrSearch={handleTriggerWhisparrSearch}
                onRunDownloadSource={handleRunScheduleNow}
                onUpdateDownloadSource={handleUpdateSchedule}
                onCreateDownloadSource={handleCreateSchedule}
                onDeleteDownloadSource={handleDeleteSchedule}
                onSyncDownloadSources={handleSyncPersonDownloadSources}
                onToggleFollow={handleToggleFollowPerson}
                onToggleFavoritePerson={handleToggleFavoritePerson}
                onManageIdentity={(p) => setIdentityDrawerPersonId(p.id)}
                onDiscoverSources={(p) => {
                  setAddModalInitialQuery(p.display_name);
                  setAddModalOpen(true);
                }}
                onOpenLightbox={(idx) => openLightbox(profileMedia, idx)}
                onToggleFavoriteMedia={handleToggleMediaFavorite}
              />
            )}

            {section === 'people' && activePersonId === null && (
              <PeopleDirectoryView
                people={peoplePageData.items}
                total={peoplePageData.total}
                page={peoplePageData.page}
                totalPages={peoplePageData.totalPages}
                loading={peopleLoading}
                searchQuery={peopleSearch}
                followedOnly={peopleFollowedOnly}
                sortBy={peopleSortBy}
                sortDir={peopleSortDir}
                onSearchChange={(q) => {
                  setPeopleSearch(q);
                  setPeoplePage(1);
                }}
                onFollowedOnlyChange={(val) => {
                  setPeopleFollowedOnly(val);
                  setPeoplePage(1);
                }}
                onSortChange={(field, dir) => {
                  setPeopleSortBy(field);
                  setPeopleSortDir(dir);
                  setPeoplePage(1);
                }}
                onPageChange={setPeoplePage}
                onSelectPerson={openPersonProfile}
                onToggleFollow={handleToggleFollowPerson}
                onToggleFavorite={handleToggleFavoritePerson}
                onAddSubject={() => setAddModalOpen(true)}
              />
            )}

            {section === 'discover' && (
              <DiscoverView
                cards={discoverCards}
                category={discoverCategory}
                page={discoverPage}
                hideFollowed={discoverHideFollowed}
                searchQuery={discoverSearchQuery}
                isSearchMode={Boolean(discoverSearchQuery.trim())}
                viewMode={discoverViewMode}
                loading={discoverLoading}
                warnings={discoverWarnings}
                providers={discoverProviders}
                boards={discoverBoards}
                activeBoardId={activeDiscoverBoardId}
                filters={discoverFilters}
                onCategoryChange={(cat) => {
                  setDiscoverCategory(cat);
                  setDiscoverPage(1);
                }}
                onPageChange={setDiscoverPage}
                onHideFollowedChange={(val) => {
                  setDiscoverHideFollowed(val);
                  setDiscoverPage(1);
                }}
                onViewModeChange={handleDiscoverViewModeChange}
                onSearchSubmit={(q) => {
                  setDiscoverSearchQuery(q);
                  setDiscoverPage(1);
                }}
                onClearSearch={() => {
                  setDiscoverSearchQuery('');
                  setDiscoverPage(1);
                }}
                onRefresh={() => void loadDiscover()}
                onSelectBoard={handleSelectDiscoverBoard}
                onFiltersChange={handleDiscoverFiltersChange}
                onClearFilters={handleClearDiscoverFilters}
                onCreateBoard={handleCreateDiscoverBoard}
                onUpdateBoard={handleUpdateDiscoverBoard}
                onDeleteBoard={handleDeleteDiscoverBoard}
                onResetBoards={handleResetDiscoverBoards}
                onPreviewProfile={handlePreviewDiscoverProfile}
                onFollow={handleFollowDiscoveredSubject}
                onOpenPerson={openPersonProfile}
                onOpenProvidersSettings={() => navigateSettingsTab('providers')}
              />
            )}

            {section === 'tags' && (
              <TagsView
                tags={hubTags}
                loading={hubTagsLoading}
                stashConfigured={Boolean(
                  integrationsConfig.stash.enabled && integrationsConfig.stash.url,
                )}
                onSyncTags={handleSyncHubTags}
                onCreateTag={handleCreateHubTag}
                onDeleteTag={handleDeleteHubTag}
                onLoadTagDetail={handleLoadTagDetail}
                onOpenTagInFeed={(tagName) => {
                  setFeedScope('all');
                  setFeedTag(tagName);
                  setFeedPage(1);
                  setSection('feed');
                  setActivePersonId(null);
                  pushRouteUrl(buildRouteHref({ section: 'feed', feedTag: tagName }));
                }}
                onOpenPerson={openPersonProfile}
                onOpenLightbox={openLightbox}
                onOpenIntegrationsSettings={() => navigateSettingsTab('integrations')}
              />
            )}

            {section === 'downloads' && (
              <DownloadsView
                jobs={downloadJobs}
                expandedJobLogs={expandedJobLogs}
                loading={downloadsLoading}
                cookiesConfigured={cookiesStatus.exists}
                people={allPeopleOptions}
                profiles={downloadProfiles}
                schedules={downloadSchedules}
                activeTab={downloadsTab}
                onTabChange={navigateDownloadsTab}
                onOpenAddModal={() => setAddDownloadOpen(true)}
                onRefresh={() => void refreshDownloadQueue()}
                onExpandJob={handleExpandDownloadJob}
                onRetryJob={handleRetryDownloadJob}
                onCancelJob={handleCancelDownloadJob}
                onOpenCookiesSettings={() => navigateSettingsTab('cookies')}
                onOpenSourcesSettings={() => navigateSettingsTab('sources_yaml')}
                onCreateProfile={handleCreateDownloadProfile}
                onUpdateProfile={handleUpdateDownloadProfile}
                onDeleteProfile={handleDeleteDownloadProfile}
                onResetProfiles={handleResetDownloadProfiles}
                onCreateSchedule={handleCreateSchedule}
                onUpdateSchedule={handleUpdateSchedule}
                onDeleteSchedule={handleDeleteSchedule}
                onRunScheduleNow={handleRunScheduleNow}
              />
            )}

            {section === 'settings' && (
              <div className="space-y-8">
                <div className="flex w-fit flex-wrap items-center gap-1 self-start rounded-lg border border-zinc-800/80 bg-[#111114] p-1">
                  {(
                    [
                      { id: 'preferences', label: 'Library' },
                      { id: 'providers', label: 'Providers' },
                      { id: 'integrations', label: 'Stash & Whisparr' },
                      { id: 'download_profiles', label: 'Download Sources' },
                      { id: 'scanner', label: 'Library Scanner' },
                      { id: 'classifier', label: 'Stage 1 Classifier' },
                      { id: 'sources_yaml', label: 'sources.yaml' },
                      { id: 'cookies', label: 'cookies.txt' },
                      { id: 'architecture', label: 'System & Volumes' },
                    ] as const
                  ).map((tab) => (
                    <a
                      key={tab.id}
                      href={settingsTabHref(tab.id)}
                      onClick={(e) => {
                        if (isModifiedClick(e)) return;
                        e.preventDefault();
                        navigateSettingsTab(tab.id);
                      }}
                      aria-current={settingsTab === tab.id ? 'page' : undefined}
                      className={`whitespace-nowrap rounded-md px-4 py-1.5 text-xs font-medium transition-colors ${
                        settingsTab === tab.id
                          ? 'bg-[#D6B46C]/15 text-[#E5C989] ring-1 ring-inset ring-[#D6B46C]/35'
                          : 'text-zinc-400 hover:text-zinc-200'
                      }`}
                    >
                      {tab.label}
                    </a>
                  ))}
                </div>

              {settingsTab === 'preferences' && (
                <LibraryPreferencesView
                  clipMaxDurationSec={clipMaxDurationSec}
                  backendConnected={backendConnected}
                  onSaveClipMaxDuration={handleChangeClipMaxDuration}
                />
              )}

              {settingsTab === 'providers' && (
                <ProvidersSettingsView
                  config={providersConfig}
                  backendConnected={backendConnected}
                  onSaveConfig={handleSaveProvidersConfig}
                />
              )}

              {settingsTab === 'integrations' && (
                <IntegrationsSettingsView
                  config={integrationsConfig}
                  backendConnected={backendConnected}
                  onSaveConfig={handleSaveIntegrationsConfig}
                  onTestStash={handleTestStashConnection}
                  onTestWhisparr={handleTestWhisparrConnection}
                />
              )}

              {settingsTab === 'download_profiles' && (
                <DownloadProfilesView
                  profiles={downloadProfiles}
                  loading={downloadsLoading}
                  onCreateProfile={handleCreateDownloadProfile}
                  onUpdateProfile={handleUpdateDownloadProfile}
                  onDeleteProfile={handleDeleteDownloadProfile}
                  onResetProfiles={handleResetDownloadProfiles}
                />
              )}

              {settingsTab === 'scanner' && (
                <ScannerView
                  mediaItems={feedItems}
                  activeJob={activeJob}
                  recentJobs={recentJobs}
                  scanning={scanning}
                  backendConnected={backendConnected}
                  onTriggerScan={handleTriggerScan}
                  onSelectJob={handleSelectJob}
                />
              )}

              {settingsTab === 'classifier' && (
                <ClassifierView rules={rules} onRunTest={handleRunClassifier} />
              )}

              {settingsTab === 'sources_yaml' && (
                <SourcesYamlEditorView
                  path={sourcesYamlPath}
                  initialContent={sourcesYamlContent}
                  ruleCount={rules.length}
                  backendConnected={backendConnected}
                  onValidate={handleValidateSourcesYaml}
                  onSave={handleSaveSourcesYaml}
                  onReset={handleResetSourcesYaml}
                />
              )}

              {settingsTab === 'cookies' && (
                <CookiesSettingsView
                  status={cookiesStatus}
                  backendConnected={backendConnected}
                  onSaveCookies={handleSaveCookies}
                  onDeleteCookies={handleDeleteCookies}
                />
              )}

              {settingsTab === 'architecture' && (
                <ArchitectureView
                  health={health}
                  layout={layout}
                  backendConnected={backendConnected}
                />
              )}
            </div>
          )}
          </div>
        </main>
      </div>

      {/* Fullscreen Keyboard Lightbox */}
      <Lightbox
        items={lightboxItems}
        currentIndex={lightboxIndex}
        people={allPeopleOptions}
        onClose={() => setLightboxIndex(null)}
        onNavigate={setLightboxIndex}
        onToggleFavorite={handleToggleMediaFavorite}
        onAddTag={handleAddMediaTag}
        onRemoveTag={handleRemoveMediaTag}
        onReassign={handleReassignMedia}
        onDelete={handleDeleteMedia}
        onOpenPerson={openPersonProfile}
      />

      {/* Subject Aliases & External IDs Drawer */}
      <SubjectDrawer
        person={identityDrawerPerson}
        onClose={() => setIdentityDrawerPersonId(null)}
        onToggleFavorite={handleToggleFavoritePerson}
        onDeletePerson={handleDeletePerson}
        onAddAlias={handleAddAlias}
        onDeleteAlias={handleDeleteAlias}
        onAddExternalId={handleAddExternalId}
        onDeleteExternalId={handleDeleteExternalId}
      />

      {/* Add New Subject & Auto-Discovery Modal */}
      <AddSubjectModal
        open={addModalOpen}
        initialQuery={addModalInitialQuery}
        onClose={() => {
          setAddModalOpen(false);
          setAddModalInitialQuery('');
        }}
        onPreviewDiscovery={handlePreviewSubjectDiscovery}
        onConfirmDiscovery={handleConfirmSubjectDiscovery}
        onCreateManual={handleCreatePerson}
      />

      {discoveryToast && (
        <div
          role="status"
          className="fixed bottom-5 right-5 z-50 flex items-center gap-3 rounded-xl border border-[#D6B46C]/45 bg-[#121216]/95 px-4 py-3 text-xs font-medium text-zinc-100 shadow-2xl shadow-black/70 backdrop-blur-md"
        >
          <span className="h-2 w-2 rounded-full bg-[#E11D48]" />
          <span>{discoveryToast}</span>
          <button
            type="button"
            onClick={() => setDiscoveryToast(null)}
            className="text-zinc-400 transition-colors hover:text-white"
            aria-label="Dismiss notification"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Phase 3: Add Download Modal */}
      <AddDownloadModal
        open={addDownloadOpen}
        people={allPeopleOptions}
        sourceRules={rules}
        cookiesConfigured={cookiesStatus.exists}
        onClose={() => setAddDownloadOpen(false)}
        onSubmit={handleEnqueueDownloads}
      />
    </div>
  );
}
