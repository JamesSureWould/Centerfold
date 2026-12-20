import { useEffect, useState } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  Film,
  Heart,
  Loader2,
  Play,
  Radar,
  Search,
  SlidersHorizontal,
  UserCheck,
  UserPlus,
  X,
} from 'lucide-react';
import type {
  DownloadSchedule,
  DownloadSchedulePayload,
  DownloadSourceProfile,
  MediaItem,
  MediaTypeFilter,
  Person,
  PersonDownloadSourcesSyncResponse,
  ScheduleRunResponse,
  SourceBucket,
  StashPersonScenesResponse,
  StashScene,
  WhisparrActionResponse,
  WhisparrPerformerStatusResponse,
} from '../types/centerfold';
import { MasonryGrid } from './MasonryGrid';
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
  onOpenLightbox: (index: number) => void;
  onToggleFavoriteMedia: (item: MediaItem) => Promise<void>;
}

const STASH_TAB_KEY = '__stash_scenes__';
const DOWNLOAD_SOURCES_TAB_KEY = '__download_sources__';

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

export function PersonProfilePage({
  person,
  sources,
  mediaItems,
  mediaTotal,
  mediaPage,
  mediaTotalPages,
  selectedSource,
  mediaType,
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
  onOpenLightbox,
  onToggleFavoriteMedia,
}: PersonProfilePageProps) {
  const [imgError, setImgError] = useState(false);
  const [activeScene, setActiveScene] = useState<StashScene | null>(null);
  const [whisparrBusy, setWhisparrBusy] = useState<'monitor' | 'search' | null>(null);
  const [whisparrNotice, setWhisparrNotice] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    setImgError(false);
    setActiveScene(null);
    setWhisparrNotice(null);
  }, [person.id]);

  // Close inline Stash scene player on Esc
  useEffect(() => {
    if (!activeScene) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setActiveScene(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [activeScene]);

  const portraitSrc = person.avatar_thumb_url || person.preview_portrait_url || null;
  const isStashTabActive = selectedSource === STASH_TAB_KEY;
  const isDownloadSourcesTabActive = selectedSource === DOWNLOAD_SOURCES_TAB_KEY;
  const showStashTab = Boolean(stashScenes?.matched);
  const showWhisparrBar = Boolean(
    whisparrStatus && whisparrStatus.enabled && whisparrStatus.configured,
  );
  const stashTotalPages = stashScenes
    ? Math.max(1, Math.ceil(stashScenes.total / Math.max(1, stashScenes.per_page)))
    : 1;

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
    <div className="space-y-10">
      {/* Back Nav */}
      <div>
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-2 text-xs font-medium text-zinc-400 transition-colors hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to People
        </button>
      </div>

      {/* Editorial Profile Header */}
      <section className="grid grid-cols-1 gap-8 border-b border-zinc-800/80 pb-10 md:grid-cols-[200px_1fr]">
        <div className="aspect-[3/4] w-44 overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-900 md:w-full">
          {portraitSrc && !imgError ? (
            <img
              src={portraitSrc}
              alt={person.display_name}
              referrerPolicy="no-referrer"
              onError={() => setImgError(true)}
              className="h-full w-full object-cover"
            />
          ) : (
            <div className="flex h-full w-full flex-col items-center justify-center bg-gradient-to-b from-zinc-900 to-[#09090B] p-4 text-center">
              <span className="font-editorial text-5xl text-zinc-600">
                {person.display_name.charAt(0)}
              </span>
            </div>
          )}
        </div>

        <div className="flex flex-col justify-between gap-6">
          <div className="space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h1 className="font-editorial text-4xl font-semibold tracking-tight text-white sm:text-5xl">
                  {person.display_name}
                </h1>
                <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-zinc-400">
                  <span>{person.country || 'Archive Subject'}</span>
                  {person.birthdate && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="font-mono tabular-nums">{person.birthdate}</span>
                    </>
                  )}
                  <span aria-hidden="true">·</span>
                  <span className="font-mono tabular-nums">
                    {person.media_counts.photos} photos / {person.media_counts.clips} clips
                  </span>
                </div>
              </div>

              <div className="flex shrink-0 items-center gap-2">
                <button
                  type="button"
                  onClick={() => void onToggleFollow(person)}
                  className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-4 py-2 text-xs font-medium transition-colors ${
                    person.is_followed
                      ? 'bg-rose-600 text-white hover:bg-rose-500'
                      : 'border border-zinc-700 bg-zinc-900 text-zinc-100 hover:bg-zinc-800'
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
                      ? 'border-rose-600/60 bg-rose-600/15 text-rose-400'
                      : 'border-zinc-800 text-zinc-400 hover:border-zinc-700 hover:text-white'
                  }`}
                  aria-label={person.is_favorite ? 'Unfavorite subject' : 'Favorite subject'}
                >
                  <Heart className={`h-4 w-4 ${person.is_favorite ? 'fill-current' : ''}`} />
                </button>

                <button
                  type="button"
                  onClick={() => onManageIdentity(person)}
                  className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-800 px-3.5 py-2 text-xs font-medium text-zinc-300 transition-colors hover:border-zinc-700 hover:text-white"
                >
                  <SlidersHorizontal className="h-3.5 w-3.5" />
                  Identity &amp; IDs
                </button>
              </div>
            </div>

            {person.bio && (
              <p className="max-w-3xl text-sm leading-relaxed text-zinc-300">{person.bio}</p>
            )}

            {/* Unboxed Aliases & External IDs Metadata */}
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
                    {person.external_ids.map((e) => `${e.provider}:${e.external_id}`).join('  ·  ')}
                  </span>
                </div>
              )}
            </div>

            {/* Whisparr Monitoring Status & Action Controls */}
            {showWhisparrBar && whisparrStatus && (
              <div className="space-y-2 pt-1">
                <div className="flex flex-wrap items-center gap-2.5 rounded-xl border border-zinc-800/80 bg-[#121215] px-4 py-2.5 text-xs">
                  <div className="flex items-center gap-2">
                    <Radar className="h-3.5 w-3.5 text-sky-400" />
                    <span className="font-medium text-zinc-300">Whisparr:</span>
                    {whisparrLoading ? (
                      <span className="inline-flex items-center gap-1.5 text-zinc-400">
                        <Loader2 className="h-3 w-3 animate-spin" />
                        Checking...
                      </span>
                    ) : whisparrStatus.status === 'monitored' ? (
                      <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/35 bg-emerald-950/50 px-2 py-0.5 font-mono text-[11px] text-emerald-300">
                        Monitored
                      </span>
                    ) : whisparrStatus.status === 'unmonitored' ? (
                      <span className="inline-flex items-center gap-1.5 rounded-md border border-amber-500/35 bg-amber-950/50 px-2 py-0.5 font-mono text-[11px] text-amber-300">
                        Unmonitored
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-zinc-900 px-2 py-0.5 font-mono text-[11px] text-zinc-400">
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
                        className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 transition-colors hover:border-zinc-600 hover:bg-zinc-800 disabled:opacity-50"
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

          <div className="flex flex-wrap items-center justify-between gap-3 font-mono text-xs text-zinc-500">
            <span>/data/People/{person.display_name}/</span>
            {stashScenes?.matched && isSafeHttpUrl(stashScenes.stash_performer_url) && (
              <a
                href={stashScenes.stash_performer_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 text-zinc-400 hover:text-rose-400"
              >
                <Film className="h-3.5 w-3.5" />
                Stash Performer #{stashScenes.stash_performer_id}
                <ExternalLink className="h-3 w-3" />
              </a>
            )}
          </div>
        </div>
      </section>

      {/* Source Filter Tabs + Local Scenes (Stash) Tab + Photos/Clips Toggle */}
      <section className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div className="flex flex-wrap items-center gap-1 rounded-lg border border-zinc-800/80 bg-[#121215] p-1">
          <button
            type="button"
            onClick={() => onSelectSource('All')}
            className={`whitespace-nowrap rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
              selectedSource === 'All' ? 'bg-zinc-800 text-white' : 'text-zinc-400 hover:text-zinc-200'
            }`}
          >
            All <span className="ml-1 font-mono tabular-nums text-zinc-500">{person.media_counts.total}</span>
          </button>
          {sources.map((src) => (
            <button
              key={src.name}
              type="button"
              onClick={() => onSelectSource(src.name)}
              className={`whitespace-nowrap rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
                selectedSource === src.name
                  ? 'bg-zinc-800 text-white'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              {src.name} <span className="ml-1 font-mono tabular-nums text-zinc-500">{src.count}</span>
            </button>
          ))}

          <button
            type="button"
            onClick={() => onSelectSource(DOWNLOAD_SOURCES_TAB_KEY)}
            className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
              isDownloadSourcesTabActive
                ? 'bg-zinc-800 text-white'
                : 'text-zinc-300 hover:bg-zinc-900 hover:text-white'
            }`}
          >
            <Download className="h-3.5 w-3.5 text-rose-500" />
            Download Sources
            <span className="ml-0.5 font-mono tabular-nums text-zinc-400">
              {downloadSources.length}
            </span>
          </button>

          {showStashTab && stashScenes && (
            <button
              type="button"
              onClick={() => onSelectSource(STASH_TAB_KEY)}
              className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
                isStashTabActive
                  ? 'bg-rose-600 text-white'
                  : 'text-rose-300 hover:bg-rose-950/40 hover:text-rose-200'
              }`}
            >
              <Film className="h-3.5 w-3.5" />
              Local Scenes (Stash)
              <span
                className={`ml-0.5 font-mono tabular-nums ${
                  isStashTabActive ? 'text-rose-100' : 'text-rose-400/80'
                }`}
              >
                {stashScenes.total}
              </span>
            </button>
          )}
        </div>

        {!isStashTabActive && !isDownloadSourcesTabActive && (
          <div className="flex items-center gap-1 self-start rounded-lg border border-zinc-800/80 bg-[#121215] p-1 sm:self-auto">
            {(
              [
                { id: 'all', label: 'All' },
                { id: 'photos', label: 'Photos' },
                { id: 'clips', label: 'Clips' },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => onSelectMediaType(tab.id)}
                className={`whitespace-nowrap rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
                  mediaType === tab.id ? 'bg-zinc-800 text-white' : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        )}
      </section>

      {/* Content Area: Download Sources OR Local Scenes (Stash) OR Local Media Masonry Grid */}
      {isDownloadSourcesTabActive ? (
        <PersonDownloadSourcesSection
          person={person}
          schedules={downloadSources}
          profiles={downloadProfiles}
          onRunNow={onRunDownloadSource}
          onUpdate={onUpdateDownloadSource}
          onCreate={onCreateDownloadSource}
          onDelete={onDeleteDownloadSource}
          onSyncFromLinks={onSyncDownloadSources}
          onManageIdentity={onManageIdentity}
        />
      ) : isStashTabActive && stashScenes ? (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-zinc-400">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium text-zinc-200">
                Matched in Stash as {stashScenes.stash_performer_name}
              </span>
              {stashScenes.match_method && (
                <span className="font-mono text-[11px] text-zinc-500">
                  (via {stashScenes.match_method})
                </span>
              )}
              {stashScenes.stash_id_cached && (
                <span className="rounded-md border border-emerald-500/30 bg-emerald-950/30 px-2 py-0.5 font-mono text-[11px] text-emerald-300">
                  Cached stash_id:{stashScenes.stash_performer_id}
                </span>
              )}
            </div>
            {isSafeHttpUrl(stashScenes.stash_performer_url) && (
              <a
                href={stashScenes.stash_performer_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 text-rose-400 hover:text-rose-300"
              >
                Open Performer in Stash
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            )}
          </div>

          {stashLoading ? (
            <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3">
              {[1, 2, 3].map((n) => (
                <div
                  key={n}
                  className="aspect-video animate-pulse rounded-xl border border-zinc-800 bg-[#121215]"
                />
              ))}
            </div>
          ) : stashScenes.scenes.length === 0 ? (
            <div className="rounded-xl border border-zinc-800/80 bg-[#121215] px-6 py-12 text-center">
              <p className="font-editorial text-xl text-white">No Stash scenes indexed yet</p>
              <p className="mt-2 text-sm text-zinc-400">
                {stashScenes.stash_performer_name} is linked to Stash (ID #{stashScenes.stash_performer_id}),
                but has no local scenes currently attached in Stash.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3">
              {stashScenes.scenes.map((scene) => (
                <article
                  key={scene.id}
                  className="group flex flex-col overflow-hidden rounded-xl border border-zinc-800/80 bg-[#121215] transition-colors hover:border-zinc-700"
                >
                  <div
                    role="button"
                    tabIndex={0}
                    onClick={() => setActiveScene(scene)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        setActiveScene(scene);
                      }
                    }}
                    className="relative aspect-video w-full cursor-pointer overflow-hidden bg-zinc-950"
                  >
                    {scene.screenshot_url ? (
                      <img
                        src={scene.screenshot_url}
                        alt={scene.title}
                        loading="lazy"
                        className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-[1.03]"
                      />
                    ) : (
                      <div className="flex h-full w-full items-center justify-center bg-zinc-900 text-zinc-600">
                        <Film className="h-8 w-8" />
                      </div>
                    )}

                    <div className="absolute inset-0 flex items-center justify-center bg-black/25 opacity-0 transition-opacity group-hover:opacity-100">
                      <span className="inline-flex h-12 w-12 items-center justify-center rounded-full bg-rose-600/90 text-white shadow-lg">
                        <Play className="ml-0.5 h-5 w-5 fill-current" />
                      </span>
                    </div>

                    <div className="pointer-events-none absolute inset-x-3 top-3 flex items-center justify-between gap-2">
                      {scene.resolution ? (
                        <span className="rounded bg-black/75 px-2 py-0.5 font-mono text-[11px] font-medium text-zinc-100 backdrop-blur-sm">
                          {scene.resolution}
                        </span>
                      ) : (
                        <span />
                      )}
                      {scene.duration_sec ? (
                        <span className="rounded bg-black/75 px-2 py-0.5 font-mono text-[11px] tabular-nums text-zinc-100 backdrop-blur-sm">
                          {formatDuration(scene.duration_sec)}
                        </span>
                      ) : null}
                    </div>
                  </div>

                  <div className="flex flex-1 flex-col justify-between gap-4 p-4">
                    <div>
                      <h3 className="line-clamp-2 text-sm font-semibold text-white">{scene.title}</h3>
                      <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-zinc-400">
                        {scene.studio_name && (
                          <span className="font-medium text-zinc-300">{scene.studio_name}</span>
                        )}
                        {scene.studio_name && scene.date && <span aria-hidden="true">·</span>}
                        {scene.date && <span className="font-mono tabular-nums">{scene.date}</span>}
                      </div>
                      {scene.tags.length > 0 && (
                        <div className="mt-2.5 flex flex-wrap gap-1.5">
                          {scene.tags.slice(0, 4).map((tag) => (
                            <span
                              key={tag}
                              className="rounded border border-zinc-800 bg-[#09090B] px-1.5 py-0.5 text-[11px] text-zinc-400"
                            >
                              {tag}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>

                    <div className="flex items-center justify-between gap-2 border-t border-zinc-800/70 pt-3">
                      <button
                        type="button"
                        onClick={() => setActiveScene(scene)}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-medium text-white transition-colors hover:bg-rose-500"
                      >
                        <Play className="h-3.5 w-3.5 fill-current" />
                        Play Scene
                      </button>

                      {isSafeHttpUrl(scene.stash_url) && (
                        <a
                          href={scene.stash_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-xs text-zinc-400 hover:text-zinc-100"
                        >
                          Open in Stash
                          <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                      )}
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}

          {stashTotalPages > 1 && (
            <div className="flex items-center justify-between border-t border-zinc-800/80 pt-5 text-xs text-zinc-400">
              <span className="font-mono tabular-nums">
                Stash page {stashScenes.page} of {stashTotalPages} ({stashScenes.total} scenes)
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
        </div>
      ) : loading ? (
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="aspect-[3/4] animate-pulse rounded-2xl border border-zinc-800 bg-[#121215]" />
          ))}
        </div>
      ) : (
        <MasonryGrid
          items={mediaItems}
          onOpenLightbox={onOpenLightbox}
          onToggleFavorite={onToggleFavoriteMedia}
          emptyTitle="No matching media for this filter"
          emptyMessage={`No ${mediaType === 'all' ? 'items' : mediaType} found in ${
            selectedSource === 'All' ? person.display_name : `${person.display_name} / ${selectedSource}`
          }.`}
        />
      )}

      {/* Local Media Pagination */}
      {!isStashTabActive && mediaTotalPages > 1 && (
        <div className="flex items-center justify-between border-t border-zinc-800/80 pt-6 text-xs text-zinc-400">
          <span className="font-mono tabular-nums">
            Showing page {mediaPage} of {mediaTotalPages} ({mediaTotal} total)
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={mediaPage <= 1}
              onClick={() => onPageChange(mediaPage - 1)}
              className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 px-3 py-1.5 text-zinc-200 hover:bg-zinc-900 disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Previous
            </button>
            <button
              type="button"
              disabled={mediaPage >= mediaTotalPages}
              onClick={() => onPageChange(mediaPage + 1)}
              className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 px-3 py-1.5 text-zinc-200 hover:bg-zinc-900 disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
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
                    activeScene.studio_name,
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
