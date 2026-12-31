import { useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  ArrowDownWideNarrow,
  ArrowLeft,
  ArrowUpNarrowWide,
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  Film,
  Heart,
  LayoutGrid,
  Loader2,
  Radar,
  Rows3,
  Search,
  Shuffle,
  SlidersHorizontal,
  Sparkles,
  UserCheck,
  UserPlus,
  X,
} from 'lucide-react';
import type {
  DownloadSchedule,
  DownloadSchedulePayload,
  DownloadSourceProfile,
  MediaItem,
  MediaSortBy,
  MediaTypeFilter,
  MediaViewMode,
  Person,
  PersonDownloadSourcesSyncResponse,
  ScheduleRunResponse,
  SortDirection,
  SourceBucket,
  StashPersonScenesResponse,
  StashScene,
  WhisparrActionResponse,
  WhisparrPerformerStatusResponse,
} from '../types/centerfold';
import { isModifiedClick, sectionHref } from '../lib/router';
import { MasonryGrid } from './MasonryGrid';
import { MediaCardFeed } from './MediaCardFeed';
import { PersonDownloadSourcesSection } from './PersonDownloadSourcesSection';

interface PersonProfilePageProps {
  person: Person;
  sources: SourceBucket[];
  mediaItems: MediaItem[];
  mediaTotal: number;
  mediaPage: number;
  mediaTotalPages: number;
  selectedSource: string;
  mediaType: MediaTypeFilter;
  sortBy: MediaSortBy;
  sortDir: SortDirection;
  shuffleSeed: number | null;
  viewMode: MediaViewMode;
  clipMaxDurationSec: number;
  loading: boolean;
  stashScenes: StashPersonScenesResponse | null;
  stashLoading: boolean;
  whisparrStatus: WhisparrPerformerStatusResponse | null;
  whisparrLoading: boolean;
  downloadSources: DownloadSchedule[];
  downloadProfiles: DownloadSourceProfile[];
  onBack: () => void;
  onSelectSource: (source: string) => void;
  onSelectMediaType: (mediaType: MediaTypeFilter) => void;
  onSortByChange: (sortBy: MediaSortBy) => void;
  onSortDirToggle: () => void;
  onReshuffle: () => void;
  onViewModeChange: (mode: MediaViewMode) => void;
  onPageChange: (page: number) => void;
  onStashPageChange: (page: number) => void;
  onMonitorWhisparr: (person: Person) => Promise<WhisparrActionResponse>;
  onTriggerWhisparrSearch: (person: Person) => Promise<WhisparrActionResponse>;
  onRunDownloadSource: (scheduleId: number) => Promise<ScheduleRunResponse>;
  onUpdateDownloadSource: (
    scheduleId: number,
    payload: Partial<DownloadSchedulePayload>,
  ) => Promise<DownloadSchedule>;
  onCreateDownloadSource: (payload: DownloadSchedulePayload) => Promise<DownloadSchedule>;
  onDeleteDownloadSource: (scheduleId: number) => Promise<void>;
  onSyncDownloadSources: (personId: number) => Promise<PersonDownloadSourcesSyncResponse>;
  onToggleFollow: (person: Person) => Promise<void>;
  onToggleFavoritePerson: (person: Person) => Promise<void>;
  onManageIdentity: (person: Person) => void;
  onDiscoverSources?: (person: Person) => void;
  onOpenLightbox: (index: number) => void;
  onToggleFavoriteMedia: (item: MediaItem) => Promise<void>;
}

function getStashSceneSource(scene: StashScene): string {
  return (scene.source_name || scene.studio_name || 'Gallery').trim() || 'Gallery';
}

function isSafeHttpUrl(raw: string | null | undefined): raw is string {
  if (!raw) return false;
  return /^https?:\/\//i.test(raw.trim());
}

function formatDuration(sec: number | null | undefined): string {
  if (!sec || sec <= 0) return '';
  const total = Math.round(sec);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
  }
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

function isShortStashScene(scene: StashScene, clipMaxDurationSec: number): boolean {
  return scene.duration_sec !== null && scene.duration_sec < clipMaxDurationSec;
}

export function PersonProfilePage({
  person,
  sources,
  mediaItems,
  mediaTotal,
  mediaPage,
  mediaTotalPages,
  selectedSource,
  mediaType,
  sortBy,
  sortDir,
  shuffleSeed,
  viewMode,
  clipMaxDurationSec,
  loading,
  stashScenes,
  stashLoading,
  whisparrStatus,
  whisparrLoading,
  downloadSources,
  downloadProfiles,
  onBack,
  onSelectSource,
  onSelectMediaType,
  onSortByChange,
  onSortDirToggle,
  onReshuffle,
  onViewModeChange,
  onPageChange,
  onStashPageChange,
  onMonitorWhisparr,
  onTriggerWhisparrSearch,
  onRunDownloadSource,
  onUpdateDownloadSource,
  onCreateDownloadSource,
  onDeleteDownloadSource,
  onSyncDownloadSources,
  onToggleFollow,
  onToggleFavoritePerson,
  onManageIdentity,
  onDiscoverSources,
  onOpenLightbox,
  onToggleFavoriteMedia,
}: PersonProfilePageProps) {
  const [imgError, setImgError] = useState(false);
  const [activeScene, setActiveScene] = useState<StashScene | null>(null);
  const [downloadDrawerOpen, setDownloadDrawerOpen] = useState(false);
  const [whisparrBusy, setWhisparrBusy] = useState<'monitor' | 'search' | null>(null);
  const [whisparrNotice, setWhisparrNotice] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    setImgError(false);
    setActiveScene(null);
    setDownloadDrawerOpen(false);
    setWhisparrNotice(null);
  }, [person.id]);

  // Close inline Stash scene player or Download Sources drawer on Esc
  useEffect(() => {
    if (!activeScene && !downloadDrawerOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      if (activeScene) {
        setActiveScene(null);
      } else if (downloadDrawerOpen) {
        setDownloadDrawerOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [activeScene, downloadDrawerOpen]);

  const portraitSrc = person.avatar_thumb_url || person.preview_portrait_url || null;
  const showWhisparrBar = Boolean(
    whisparrStatus && whisparrStatus.enabled && whisparrStatus.configured,
  );
  const stashTotalPages = stashScenes
    ? Math.max(1, Math.ceil(stashScenes.total / Math.max(1, stashScenes.per_page)))
    : 1;

  // Merge local library sources with Stash scenes grouped by studio (falling back to Gallery)
  const mergedSources = useMemo<SourceBucket[]>(() => {
    const byKey = new Map<string, SourceBucket>();
    for (const src of sources) {
      const normalized = src.name.trim() || 'Gallery';
      const key = normalized.toLowerCase();
      const existing = byKey.get(key);
      if (existing) {
        existing.count += src.count;
      } else {
        byKey.set(key, { name: normalized, slug: src.slug, count: src.count });
      }
    }
    if (stashScenes?.matched && stashScenes.scenes.length > 0) {
      for (const scene of stashScenes.scenes) {
        const srcName = getStashSceneSource(scene);
        const key = srcName.toLowerCase();
        const existing = byKey.get(key);
        if (existing) {
          existing.count += 1;
        } else {
          const slug =
            srcName
              .toLowerCase()
              .replace(/[^a-z0-9]+/g, '-')
              .replace(/^-+|-+$/g, '') || 'gallery';
          byKey.set(key, { name: srcName, slug, count: 1 });
        }
      }
    }
    return Array.from(byKey.values()).sort((a, b) => {
      const aIsGallery = a.name.toLowerCase() === 'gallery';
      const bIsGallery = b.name.toLowerCase() === 'gallery';
      if (aIsGallery !== bIsGallery) return aIsGallery ? 1 : -1;
      if (b.count !== a.count) return b.count - a.count;
      return a.name.localeCompare(b.name);
    });
  }, [sources, stashScenes]);

  // Combine local media and matched Stash scenes inside one unified feed
  const visibleLocalItems = mediaItems;

  const visibleStashScenes = useMemo(() => {
    if (!stashScenes?.matched || stashScenes.scenes.length === 0) return [];
    if (mediaType === 'photos') return [];
    let filtered = stashScenes.scenes;
    if (selectedSource !== 'All') {
      const target = selectedSource.toLowerCase();
      filtered = filtered.filter((scene) => getStashSceneSource(scene).toLowerCase() === target);
    }
    if (mediaType === 'clips') {
      filtered = filtered.filter((scene) => isShortStashScene(scene, clipMaxDurationSec));
    } else if (mediaType === 'videos') {
      filtered = filtered.filter((scene) => !isShortStashScene(scene, clipMaxDurationSec));
    }
    if (sortBy === 'random') {
      const copy = [...filtered];
      let s = (shuffleSeed ?? 1337) % 2147483647;
      if (s <= 0) s += 2147483646;
      for (let i = copy.length - 1; i > 0; i--) {
        s = (s * 16807) % 2147483647;
        const j = s % (i + 1);
        [copy[i], copy[j]] = [copy[j], copy[i]];
      }
      return copy;
    }
    const mult = sortDir === 'asc' ? 1 : -1;
    return [...filtered].sort((a, b) => {
      const da = a.date || '';
      const db = b.date || '';
      if (da !== db) return da.localeCompare(db) * mult;
      return a.id.localeCompare(b.id) * mult;
    });
  }, [
    stashScenes,
    selectedSource,
    mediaType,
    clipMaxDurationSec,
    sortBy,
    sortDir,
    shuffleSeed,
  ]);

  // Combined photo / clip / video totals for header stats
  const stashShortCount = useMemo(() => {
    if (!stashScenes?.matched) return 0;
    return stashScenes.scenes.filter((scene) => isShortStashScene(scene, clipMaxDurationSec)).length;
  }, [stashScenes, clipMaxDurationSec]);

  const stashVideoCount = useMemo(() => {
    if (!stashScenes?.matched) return 0;
    return Math.max(0, stashScenes.total - stashShortCount);
  }, [stashScenes, stashShortCount]);

  const combinedTotal = person.media_counts.total + (stashScenes?.matched ? stashScenes.total : 0);
  const combinedClips = person.media_counts.clips + stashShortCount;
  const combinedVideos = (person.media_counts.videos ?? 0) + stashVideoCount;

  const isFeedLoading =
    loading || (stashLoading && mediaItems.length === 0 && visibleStashScenes.length === 0);

  const handleWhisparrMonitor = async () => {
    setWhisparrBusy('monitor');
    setWhisparrNotice(null);
    try {
      const res = await onMonitorWhisparr(person);
      setWhisparrNotice({ ok: true, text: res.message });
    } catch (err) {
      setWhisparrNotice({
        ok: false,
        text: err instanceof Error ? err.message : 'Whisparr monitoring request failed.',
      });
    } finally {
      setWhisparrBusy(null);
    }
  };

  const handleWhisparrSearch = async () => {
    setWhisparrBusy('search');
    setWhisparrNotice(null);
    try {
      const res = await onTriggerWhisparrSearch(person);
      setWhisparrNotice({ ok: true, text: res.message });
    } catch (err) {
      setWhisparrNotice({
        ok: false,
        text: err instanceof Error ? err.message : 'Failed to trigger Whisparr missing search.',
      });
    } finally {
      setWhisparrBusy(null);
    }
  };

  return (
    <div className="space-y-8">
      {/* Back Nav */}
      <div>
        <a
          href={sectionHref('people')}
          onClick={(e) => {
            if (isModifiedClick(e)) return;
            e.preventDefault();
            onBack();
          }}
          className="inline-flex items-center gap-2 text-xs font-medium text-zinc-400 transition-colors hover:text-[#E5C989]"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to People
        </a>
      </div>

      {/* Centerfold Feature Spread Hero */}
      <section className="relative overflow-hidden rounded-2xl border border-zinc-800/90 bg-[#111114] p-6 shadow-2xl shadow-black/50 sm:p-8">
        {/* Ambient Blurred Portrait Backdrop */}
        {portraitSrc && !imgError && (
          <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
            <img
              src={portraitSrc}
              alt=""
              referrerPolicy="no-referrer"
              className="h-full w-full scale-110 object-cover opacity-20 blur-3xl"
            />
            <div className="absolute inset-0 bg-gradient-to-r from-[#08080A]/92 via-[#0E0E12]/88 to-[#08080A]/95" />
            <div className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-[#D6B46C]/45 to-transparent" />
          </div>
        )}

        <div className="relative grid grid-cols-1 gap-7 md:grid-cols-[216px_1fr] lg:gap-9">
          {/* Framed 3:4 Glossy Cover Portrait */}
          <div className="relative aspect-[3/4] w-44 shrink-0 overflow-hidden rounded-xl border border-[#D6B46C]/35 bg-[#08080A] shadow-2xl shadow-black/70 md:w-full">
            {portraitSrc && !imgError ? (
              <img
                src={portraitSrc}
                alt={person.display_name}
                referrerPolicy="no-referrer"
                onError={() => setImgError(true)}
                className="h-full w-full object-cover"
              />
            ) : (
              <div className="flex h-full w-full flex-col items-center justify-center bg-gradient-to-b from-[#17171D] to-[#08080A] p-4 text-center">
                <span className="font-editorial text-5xl text-[#D6B46C]/50">
                  {person.display_name.charAt(0)}
                </span>
              </div>
            )}
            <div className="pointer-events-none absolute inset-1.5 rounded-lg border border-[#D6B46C]/20" />
          </div>

          <div className="flex flex-col justify-between gap-6">
            <div className="space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0">
                  <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-[#D6B46C]">
                    {person.country ? `${person.country} · Centerfold Feature` : 'Centerfold Feature'}
                  </p>
                  <h1 className="font-editorial mt-1 text-4xl font-semibold tracking-tight text-white sm:text-5xl">
                    {person.display_name}
                  </h1>
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-zinc-400">
                    {person.birthdate && (
                      <span className="font-mono tabular-nums text-zinc-300">
                        Born {person.birthdate}
                      </span>
                    )}
                    {person.birthdate && person.aliases.length > 0 && (
                      <span aria-hidden="true" className="text-zinc-600">
                        ·
                      </span>
                    )}
                    {person.aliases.length > 0 && (
                      <span className="font-editorial italic text-zinc-300">
                        a.k.a. {person.aliases.slice(0, 4).map((a) => a.alias).join(', ')}
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void onToggleFollow(person)}
                    className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-4 py-2 text-xs font-medium transition-colors ${
                      person.is_followed
                        ? 'bg-[#E11D48] text-white shadow-lg shadow-rose-950/40 hover:bg-[#F43F5E]'
                        : 'border border-[#D6B46C]/45 bg-[#17171D] text-[#E5C989] hover:border-[#D6B46C] hover:bg-[#D6B46C]/15'
                    }`}
                  >
                    {person.is_followed ? (
                      <>
                        <UserCheck className="h-3.5 w-3.5" />
                        Following
                      </>
                    ) : (
                      <>
                        <UserPlus className="h-3.5 w-3.5" />
                        Follow
                      </>
                    )}
                  </button>

                  <button
                    type="button"
                    onClick={() => void onToggleFavoritePerson(person)}
                    className={`inline-flex h-9 w-9 items-center justify-center rounded-lg border transition-colors ${
                      person.is_favorite
                        ? 'border-[#E11D48]/60 bg-[#E11D48]/15 text-rose-400'
                        : 'border-zinc-800 bg-[#0B0B0F] text-zinc-400 hover:border-[#D6B46C]/45 hover:text-white'
                    }`}
                    aria-label={person.is_favorite ? 'Unfavorite subject' : 'Favorite subject'}
                  >
                    <Heart className={`h-4 w-4 ${person.is_favorite ? 'fill-current' : ''}`} />
                  </button>

                  <button
                    type="button"
                    onClick={() => setDownloadDrawerOpen(true)}
                    className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-800 bg-[#0B0B0F]/90 px-3.5 py-2 text-xs font-medium text-zinc-200 transition-colors hover:border-[#D6B46C]/50 hover:text-white"
                  >
                    <Download className="h-3.5 w-3.5 text-[#D6B46C]" />
                    Download Sources
                    <span className="font-mono tabular-nums text-[#E5C989]">
                      {downloadSources.length}
                    </span>
                  </button>

                  {onDiscoverSources && (
                    <button
                      type="button"
                      onClick={() => onDiscoverSources(person)}
                      className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-[#D6B46C]/35 bg-[#D6B46C]/10 px-3.5 py-2 text-xs font-medium text-[#E5C989] transition-colors hover:border-[#D6B46C]/70 hover:bg-[#D6B46C]/20 hover:text-white"
                    >
                      <Sparkles className="h-3.5 w-3.5" />
                      Find Sources
                    </button>
                  )}

                  <button
                    type="button"
                    onClick={() => onManageIdentity(person)}
                    className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-800 bg-[#0B0B0F]/90 px-3.5 py-2 text-xs font-medium text-zinc-300 transition-colors hover:border-[#D6B46C]/50 hover:text-white"
                  >
                    <SlidersHorizontal className="h-3.5 w-3.5 text-zinc-400" />
                    Identity &amp; IDs
                  </button>
                </div>
              </div>

              <div className="cf-gold-rule" />

              {/* Editorial Stat Ledger */}
              <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                <div>
                  <dt className="text-[10px] font-semibold uppercase tracking-[0.18em] text-zinc-500">
                    Photos
                  </dt>
                  <dd className="mt-1 font-mono text-xl font-semibold tabular-nums text-white">
                    {person.media_counts.photos.toLocaleString()}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] font-semibold uppercase tracking-[0.18em] text-zinc-500">
                    Clips
                  </dt>
                  <dd className="mt-1 font-mono text-xl font-semibold tabular-nums text-white">
                    {combinedClips.toLocaleString()}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] font-semibold uppercase tracking-[0.18em] text-zinc-500">
                    Videos
                  </dt>
                  <dd className="mt-1 font-mono text-xl font-semibold tabular-nums text-white">
                    {combinedVideos.toLocaleString()}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] font-semibold uppercase tracking-[0.18em] text-[#D6B46C]/85">
                    {stashScenes?.matched ? 'Stash Scenes' : 'Total Archive'}
                  </dt>
                  <dd className="mt-1 font-mono text-xl font-semibold tabular-nums text-[#E5C989]">
                    {(stashScenes?.matched ? stashScenes.total : combinedTotal).toLocaleString()}
                  </dd>
                </div>
              </dl>

              {person.bio && (
                <p className="max-w-3xl text-sm leading-relaxed text-zinc-300">{person.bio}</p>
              )}

              {/* Unboxed Aliases & External IDs Metadata */}
              {(person.aliases.length > 0 || person.external_ids.length > 0) && (
                <div className="space-y-1.5 text-xs text-zinc-400">
                  {person.aliases.length > 0 && (
                    <div>
                      <span className="text-zinc-500">Aliases: </span>
                      <span className="text-zinc-300">
                        {person.aliases.map((a) => a.alias).join(' · ')}
                      </span>
                    </div>
                  )}
                  {person.external_ids.length > 0 && (
                    <div className="font-mono">
                      <span className="font-sans text-zinc-500">External IDs: </span>
                      <span className="text-zinc-300">
                        {person.external_ids
                          .map((e) => `${e.provider}:${e.external_id}`)
                          .join('  ·  ')}
                      </span>
                    </div>
                  )}
                </div>
              )}

              {/* Whisparr Monitoring Status & Action Controls */}
              {showWhisparrBar && whisparrStatus && (
                <div className="space-y-2 pt-1">
                  <div className="flex flex-wrap items-center gap-2.5 rounded-xl border border-zinc-800/80 bg-[#0B0B0F]/90 px-4 py-2.5 text-xs">
                    <div className="flex items-center gap-2">
                      <Radar className="h-3.5 w-3.5 text-sky-400" />
                      <span className="font-medium text-zinc-300">Whisparr:</span>
                      {whisparrLoading ? (
                        <span className="inline-flex items-center gap-1.5 text-zinc-400">
                          <Loader2 className="h-3 w-3 animate-spin" />
                          Checking...
                        </span>
                      ) : whisparrStatus.status === 'monitored' ? (
                        <span className="font-mono text-[11px] font-medium text-emerald-300">
                          Monitored
                        </span>
                      ) : whisparrStatus.status === 'unmonitored' ? (
                        <span className="font-mono text-[11px] font-medium text-[#E5C989]">
                          Unmonitored
                        </span>
                      ) : (
                        <span className="font-mono text-[11px] text-zinc-400">
                          Not in Whisparr
                        </span>
                      )}
                    </div>

                    <div className="ml-auto flex flex-wrap items-center gap-2">
                      {whisparrStatus.status !== 'monitored' && (
                        <button
                          type="button"
                          disabled={whisparrBusy !== null || whisparrLoading}
                          onClick={() => void handleWhisparrMonitor()}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-sky-500 disabled:opacity-50"
                        >
                          {whisparrBusy === 'monitor' ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <UserPlus className="h-3.5 w-3.5" />
                          )}
                          {whisparrStatus.status === 'unmonitored'
                            ? 'Monitor in Whisparr'
                            : 'Add & Monitor in Whisparr'}
                        </button>
                      )}

                      {(whisparrStatus.status === 'monitored' ||
                        whisparrStatus.status === 'unmonitored') && (
                        <button
                          type="button"
                          disabled={whisparrBusy !== null || whisparrLoading}
                          onClick={() => void handleWhisparrSearch()}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-[#17171D] px-3 py-1.5 text-xs font-medium text-zinc-200 transition-colors hover:border-[#D6B46C]/50 hover:text-white disabled:opacity-50"
                        >
                          {whisparrBusy === 'search' ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <Search className="h-3.5 w-3.5 text-sky-400" />
                          )}
                          Trigger Missing Scene Search
                        </button>
                      )}

                      {isSafeHttpUrl(whisparrStatus.whisparr_url) && (
                        <a
                          href={whisparrStatus.whisparr_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 px-2.5 py-1.5 text-xs text-zinc-400 transition-colors hover:border-zinc-700 hover:text-zinc-100"
                        >
                          <ExternalLink className="h-3 w-3" />
                          Whisparr
                        </a>
                      )}
                    </div>
                  </div>

                  {whisparrNotice && (
                    <div
                      className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs ${
                        whisparrNotice.ok
                          ? 'border-emerald-500/30 bg-emerald-950/25 text-emerald-200'
                          : 'border-rose-500/35 bg-rose-950/25 text-rose-200'
                      }`}
                    >
                      {whisparrNotice.ok ? (
                        <Check className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                      ) : (
                        <AlertCircle className="h-3.5 w-3.5 shrink-0 text-rose-400" />
                      )}
                      <span>{whisparrNotice.text}</span>
                    </div>
                  )}

                  {whisparrStatus.error && !whisparrNotice && (
                    <p className="text-[11px] text-amber-400/90">
                      Whisparr check warning: {whisparrStatus.error}
                    </p>
                  )}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-zinc-800/70 pt-3 font-mono text-xs text-zinc-500">
              <span>/data/People/{person.display_name}/</span>
              {stashScenes?.matched && isSafeHttpUrl(stashScenes.stash_performer_url) && (
                <a
                  href={stashScenes.stash_performer_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 text-zinc-400 transition-colors hover:text-[#E5C989]"
                >
                  <Film className="h-3.5 w-3.5 text-[#E11D48]" />
                  Stash Performer #{stashScenes.stash_performer_id}
                  <ExternalLink className="h-3 w-3" />
                </a>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Source Filter Bar + Photos / Clips / Videos Filter + Sort + View Switcher */}
      <section className="flex flex-col justify-between gap-4 xl:flex-row xl:items-center">
        <div className="flex flex-wrap items-center gap-1 rounded-lg border border-zinc-800/80 bg-[#111114] p-1">
          <button
            type="button"
            onClick={() => onSelectSource('All')}
            className={`whitespace-nowrap rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
              selectedSource === 'All'
                ? 'bg-[#D6B46C]/15 text-[#E5C989] ring-1 ring-inset ring-[#D6B46C]/35'
                : 'text-zinc-400 hover:text-zinc-200'
            }`}
          >
            All <span className="ml-1 font-mono tabular-nums text-zinc-500">{combinedTotal}</span>
          </button>

          {mergedSources.map((src) => (
            <button
              key={src.name}
              type="button"
              onClick={() => onSelectSource(src.name)}
              className={`whitespace-nowrap rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
                selectedSource.toLowerCase() === src.name.toLowerCase()
                  ? 'bg-[#D6B46C]/15 text-[#E5C989] ring-1 ring-inset ring-[#D6B46C]/35'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              {src.name}{' '}
              <span className="ml-1 font-mono tabular-nums text-zinc-500">{src.count}</span>
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start xl:self-auto">
          <div className="flex items-center gap-1 rounded-lg border border-zinc-800/80 bg-[#111114] p-1">
            {(
              [
                { id: 'all', label: 'All' },
                { id: 'photos', label: 'Photos' },
                { id: 'clips', label: 'Clips' },
                { id: 'videos', label: 'Videos' },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => onSelectMediaType(tab.id)}
                className={`whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                  mediaType === tab.id
                    ? 'bg-[#D6B46C]/15 text-[#E5C989] ring-1 ring-inset ring-[#D6B46C]/35'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            <select
              aria-label="Sort subject media"
              value={sortBy}
              onChange={(e) => onSortByChange(e.target.value as MediaSortBy)}
              className="rounded-lg border border-zinc-800 bg-[#111114] px-3 py-2 text-xs text-zinc-200 focus:border-[#D6B46C] focus:outline-none"
            >
              <option value="date_added">Sort: Date Added</option>
              <option value="original_date">Sort: Original Date</option>
              <option value="random">Sort: Random</option>
            </select>

            {sortBy === 'random' ? (
              <button
                type="button"
                onClick={onReshuffle}
                className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-[#E11D48]/60 bg-[#E11D48]/15 px-3 py-2 text-xs font-medium text-rose-300 transition-colors hover:bg-[#E11D48]/25"
              >
                <Shuffle className="h-3.5 w-3.5" />
                Reshuffle
              </button>
            ) : (
              <button
                type="button"
                onClick={onSortDirToggle}
                title={sortDir === 'desc' ? 'Showing newest first' : 'Showing oldest first'}
                className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-800 bg-[#111114] px-3 py-2 text-xs font-medium text-zinc-300 transition-colors hover:border-[#D6B46C]/50 hover:text-white"
              >
                {sortDir === 'desc' ? (
                  <ArrowDownWideNarrow className="h-3.5 w-3.5 text-[#D6B46C]" />
                ) : (
                  <ArrowUpNarrowWide className="h-3.5 w-3.5 text-[#D6B46C]" />
                )}
                {sortDir === 'desc' ? 'Newest' : 'Oldest'}
              </button>
            )}
          </div>

          {/* Masonry vs Card Feed Toggle */}
          <div
            className="inline-flex items-center gap-0.5 rounded-lg border border-zinc-800/80 bg-[#111114] p-1"
            role="group"
            aria-label="Layout view mode"
          >
            <button
              type="button"
              onClick={() => onViewModeChange('masonry')}
              aria-pressed={viewMode === 'masonry'}
              title="Masonry wall"
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                viewMode === 'masonry'
                  ? 'bg-[#D6B46C]/15 text-[#E5C989] ring-1 ring-inset ring-[#D6B46C]/35'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              <LayoutGrid className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Masonry</span>
            </button>
            <button
              type="button"
              onClick={() => onViewModeChange('feed')}
              aria-pressed={viewMode === 'feed'}
              title="Card feed"
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                viewMode === 'feed'
                  ? 'bg-[#D6B46C]/15 text-[#E5C989] ring-1 ring-inset ring-[#D6B46C]/35'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              <Rows3 className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Feed</span>
            </button>
          </div>
        </div>
      </section>

      {/* Unified Media Feed (Masonry Wall or Reddit-Style Card Feed) */}
      {isFeedLoading ? (
        viewMode === 'feed' ? (
          <div className="mx-auto max-w-3xl space-y-6">
            {[1, 2, 3].map((n) => (
              <div
                key={n}
                className="h-[460px] animate-pulse rounded-2xl border border-zinc-800/70 bg-[#111114]"
              />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {[1, 2, 3, 4].map((n) => (
              <div
                key={n}
                className="aspect-[3/4] animate-pulse rounded-2xl border border-zinc-800 bg-[#111114]"
              />
            ))}
          </div>
        )
      ) : viewMode === 'feed' ? (
        <MediaCardFeed
          items={visibleLocalItems}
          stashScenes={visibleStashScenes}
          onOpenLightbox={onOpenLightbox}
          onOpenStashScene={setActiveScene}
          onToggleFavorite={onToggleFavoriteMedia}
          emptyTitle="No matching media for this filter"
          emptyMessage={`No ${mediaType === 'all' ? 'items' : mediaType} found in ${
            selectedSource === 'All'
              ? person.display_name
              : `${person.display_name} / ${selectedSource}`
          }.`}
        />
      ) : (
        <MasonryGrid
          items={visibleLocalItems}
          stashScenes={visibleStashScenes}
          onOpenLightbox={onOpenLightbox}
          onOpenStashScene={setActiveScene}
          onToggleFavorite={onToggleFavoriteMedia}
          emptyTitle="No matching media for this filter"
          emptyMessage={`No ${mediaType === 'all' ? 'items' : mediaType} found in ${
            selectedSource === 'All'
              ? person.display_name
              : `${person.display_name} / ${selectedSource}`
          }.`}
        />
      )}

      {/* Local Media Pagination */}
      {mediaTotalPages > 1 && (
        <div className="flex items-center justify-between border-t border-zinc-800/80 pt-6 text-xs text-zinc-400">
          <span className="font-mono tabular-nums">
            Local library page {mediaPage} of {mediaTotalPages} ({mediaTotal} items)
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={mediaPage <= 1}
              onClick={() => onPageChange(mediaPage - 1)}
              className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 bg-[#111114] px-3 py-1.5 text-zinc-200 hover:border-[#D6B46C]/45 hover:text-white disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Previous
            </button>
            <button
              type="button"
              disabled={mediaPage >= mediaTotalPages}
              onClick={() => onPageChange(mediaPage + 1)}
              className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 bg-[#111114] px-3 py-1.5 text-zinc-200 hover:border-[#D6B46C]/45 hover:text-white disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Stash Scenes Pagination (when matched performer spans multiple pages) */}
      {(selectedSource === 'All' || visibleStashScenes.length > 0) &&
        mediaType !== 'photos' &&
        stashScenes?.matched &&
        stashTotalPages > 1 && (
          <div className="flex items-center justify-between border-t border-zinc-800/80 pt-5 text-xs text-zinc-400">
            <span className="font-mono tabular-nums">
              Stash scenes page {stashScenes.page} of {stashTotalPages} ({stashScenes.total} scenes)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={stashScenes.page <= 1 || stashLoading}
                onClick={() => onStashPageChange(stashScenes.page - 1)}
                className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 px-3 py-1.5 text-zinc-200 hover:bg-zinc-900 disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Previous
              </button>
              <button
                type="button"
                disabled={stashScenes.page >= stashTotalPages || stashLoading}
                onClick={() => onStashPageChange(stashScenes.page + 1)}
                className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 px-3 py-1.5 text-zinc-200 hover:bg-zinc-900 disabled:opacity-40"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}

      {/* Download Sources Slide-Over Drawer */}
      {downloadDrawerOpen && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-xs"
          onClick={() => setDownloadDrawerOpen(false)}
        >
          <aside
            role="dialog"
            aria-label={`Download sources for ${person.display_name}`}
            onClick={(e) => e.stopPropagation()}
            className="flex h-full w-full max-w-2xl flex-col border-l border-zinc-800 bg-[#0E0E11] shadow-2xl"
          >
            <div className="flex items-center justify-between gap-4 border-b border-zinc-800 px-6 py-4">
              <div>
                <h2 className="font-editorial text-xl font-semibold text-white">
                  {person.display_name} · Download Sources
                </h2>
                <p className="mt-0.5 text-xs text-zinc-400">
                  Auto-detected social accounts, linked galleries, and recurring fetch schedules.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setDownloadDrawerOpen(false)}
                aria-label="Close download sources drawer"
                className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-800 text-zinc-400 hover:border-zinc-700 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto px-6 py-6">
              <PersonDownloadSourcesSection
                person={person}
                schedules={downloadSources}
                profiles={downloadProfiles}
                onRunNow={onRunDownloadSource}
                onUpdate={onUpdateDownloadSource}
                onCreate={onCreateDownloadSource}
                onDelete={onDeleteDownloadSource}
                onSyncFromLinks={onSyncDownloadSources}
                onManageIdentity={(p) => {
                  setDownloadDrawerOpen(false);
                  onManageIdentity(p);
                }}
              />
            </div>
          </aside>
        </div>
      )}

      {/* Direct Stash Scene Streaming Player Modal (Zero File Duplication) */}
      {activeScene && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/90 p-4 backdrop-blur-sm"
          onClick={() => setActiveScene(null)}
        >
          <div
            className="w-full max-w-5xl overflow-hidden rounded-2xl border border-zinc-800 bg-[#121215] shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between gap-4 border-b border-zinc-800 px-5 py-3.5">
              <div className="min-w-0">
                <h3 className="truncate text-sm font-semibold text-white">{activeScene.title}</h3>
                <p className="mt-0.5 text-xs text-zinc-400">
                  {[
                    getStashSceneSource(activeScene),
                    activeScene.date,
                    activeScene.resolution,
                    formatDuration(activeScene.duration_sec),
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {isSafeHttpUrl(activeScene.stash_url) && (
                  <a
                    href={activeScene.stash_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800"
                  >
                    Open in Stash
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                )}
                <button
                  type="button"
                  onClick={() => setActiveScene(null)}
                  aria-label="Close scene player"
                  className="rounded-lg p-1.5 text-zinc-400 hover:bg-zinc-800 hover:text-white"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>

            <div className="aspect-video w-full bg-black">
              {activeScene.stream_url ? (
                <video
                  key={activeScene.id}
                  src={activeScene.stream_url}
                  poster={activeScene.screenshot_url || undefined}
                  controls
                  autoPlay
                  playsInline
                  className="h-full w-full"
                />
              ) : (
                <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center text-sm text-zinc-400">
                  <Film className="h-8 w-8 text-zinc-600" />
                  <p>
                    Direct stream preview is available when connected to your self-hosted Stash
                    server.
                  </p>
                  {isSafeHttpUrl(activeScene.stash_url) && (
                    <a
                      href={activeScene.stash_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-4 py-2 text-xs font-medium text-white hover:bg-rose-500"
                    >
                      Open Scene in Stash
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
