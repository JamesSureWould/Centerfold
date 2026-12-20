import { useEffect, useState, type FormEvent } from 'react';
import {
  AlertCircle,
  Check,
  Download,
  ExternalLink,
  Eye,
  FolderPlus,
  Loader2,
  RefreshCw,
  Search,
  Settings,
  UserCheck,
  UserPlus,
  X,
} from 'lucide-react';
import type {
  DiscoverCard,
  DiscoverCategory,
  DiscoverFollowResponse,
  DiscoverProfilePreview,
  ProviderMeta,
} from '../types/centerfold';

interface DiscoverViewProps {
  cards: DiscoverCard[];
  category: DiscoverCategory;
  page: number;
  hideFollowed: boolean;
  searchQuery: string;
  isSearchMode: boolean;
  loading: boolean;
  warnings: string[];
  providers: ProviderMeta[];
  onCategoryChange: (cat: DiscoverCategory) => void;
  onPageChange: (page: number) => void;
  onHideFollowedChange: (val: boolean) => void;
  onSearchSubmit: (query: string) => void;
  onClearSearch: () => void;
  onRefresh: () => void;
  onPreviewProfile: (card: DiscoverCard) => Promise<DiscoverProfilePreview | null>;
  onFollow: (card: DiscoverCard, queueInitialDownloads: boolean) => Promise<DiscoverFollowResponse>;
  onOpenPerson: (personId: number) => void;
  onOpenProvidersSettings: () => void;
}

const CATEGORY_PILLS: Array<{ id: DiscoverCategory; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'celebs', label: 'Celebs (TMDB)' },
  { id: 'models', label: 'Models (Babepedia)' },
  { id: 'adult', label: 'Adult (StashDB)' },
  { id: 'reddit', label: 'Reddit Feed' },
];

function cardKey(card: DiscoverCard): string {
  return `${card.provider}:${card.external_id}`;
}

function sourceBadgeLabel(card: DiscoverCard): string {
  if (card.provider === 'reddit' && card.subreddit) {
    return `r/${card.subreddit}`;
  }
  if (card.provider === 'tmdb') return 'TMDB';
  if (card.provider === 'babepedia') return 'Babepedia';
  if (card.provider === 'stashdb') return 'StashDB';
  return card.provider.toUpperCase();
}

function sourceBadgeClass(provider: string): string {
  if (provider === 'tmdb') {
    return 'border-sky-500/30 bg-sky-950/75 text-sky-200';
  }
  if (provider === 'babepedia') {
    return 'border-violet-500/35 bg-violet-950/75 text-violet-200';
  }
  if (provider === 'stashdb') {
    return 'border-rose-500/35 bg-rose-950/75 text-rose-200';
  }
  return 'border-amber-500/35 bg-amber-950/75 text-amber-200';
}

export function DiscoverView({
  cards,
  category,
  page,
  hideFollowed,
  searchQuery,
  isSearchMode,
  loading,
  warnings,
  providers,
  onCategoryChange,
  onPageChange,
  onHideFollowedChange,
  onSearchSubmit,
  onClearSearch,
  onRefresh,
  onPreviewProfile,
  onFollow,
  onOpenPerson,
  onOpenProvidersSettings,
}: DiscoverViewProps) {
  const [searchInput, setSearchInput] = useState(searchQuery);
  const [followingKeys, setFollowingKeys] = useState<Record<string, boolean>>({});
  const [followBanner, setFollowBanner] = useState<{
    personId: number;
    displayName: string;
    folderPath: string;
    created: boolean;
    queuedCount: number;
  } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Quick Preview Modal State
  const [previewCard, setPreviewCard] = useState<DiscoverCard | null>(null);
  const [previewProfile, setPreviewProfile] = useState<DiscoverProfilePreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [queueDownloadsOnFollow, setQueueDownloadsOnFollow] = useState(true);

  useEffect(() => {
    setSearchInput(searchQuery);
  }, [searchQuery]);

  // Close Quick Preview on Esc
  useEffect(() => {
    if (!previewCard) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setPreviewCard(null);
        setPreviewProfile(null);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [previewCard]);

  const handleSearchFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    const cleaned = searchInput.trim();
    if (!cleaned) {
      onClearSearch();
      return;
    }
    onSearchSubmit(cleaned);
  };

  const handleOpenPreview = async (card: DiscoverCard) => {
    setPreviewCard(card);
    setPreviewProfile(null);
    setPreviewLoading(true);
    setActionError(null);
    setQueueDownloadsOnFollow(card.source_urls.length > 0);
    try {
      const profile = await onPreviewProfile(card);
      setPreviewProfile(profile);
      if (profile && profile.source_urls.length > 0) {
        setQueueDownloadsOnFollow(true);
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Unable to load subject preview.');
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleFollowCard = async (card: DiscoverCard, queueDownloads: boolean) => {
    const key = cardKey(card);
    setFollowingKeys((prev) => ({ ...prev, [key]: true }));
    setActionError(null);
    try {
      const res = await onFollow(card, queueDownloads);
      setFollowBanner({
        personId: res.person.id,
        displayName: res.person.display_name,
        folderPath: res.folder_path,
        created: res.created,
        queuedCount: res.queued_jobs.length,
      });
      if (previewCard && cardKey(previewCard) === key) {
        setPreviewProfile((prev) =>
          prev
            ? {
                ...prev,
                in_library: true,
                is_followed: true,
                local_person_id: res.person.id,
              }
            : prev,
        );
        setPreviewCard((prev) =>
          prev
            ? {
                ...prev,
                in_library: true,
                is_followed: true,
                local_person_id: res.person.id,
              }
            : prev,
        );
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Follow action failed.');
    } finally {
      setFollowingKeys((prev) => ({ ...prev, [key]: false }));
    }
  };

  const enabledConfiguredCount = providers.filter((p) => p.enabled && p.configured).length;

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="font-editorial text-3xl font-semibold tracking-tight text-white">
            Discover
          </h1>
          <p className="mt-1.5 text-sm text-zinc-400">
            Browse trending subjects across TMDB, Babepedia, StashDB, and curated Reddit visual
            feeds, or search all enabled providers to follow directly into{' '}
            <span className="font-mono text-zinc-300">/media/People/</span>.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            className="inline-flex items-center gap-2 rounded-lg border border-zinc-800 bg-[#121215] px-3.5 py-2 text-xs font-medium text-zinc-300 transition-colors hover:border-zinc-700 hover:text-white disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
          <button
            type="button"
            onClick={onOpenProvidersSettings}
            className="inline-flex items-center gap-2 rounded-lg border border-zinc-800 bg-[#121215] px-3.5 py-2 text-xs font-medium text-zinc-200 transition-colors hover:border-zinc-700 hover:bg-zinc-900"
          >
            <Settings className="h-3.5 w-3.5 text-rose-500" />
            Configure Providers
          </button>
        </div>
      </div>

      {/* Manual "Add Person" Multi-Provider Search Bar */}
      <form
        onSubmit={handleSearchFormSubmit}
        className="rounded-xl border border-zinc-800/80 bg-[#121215] p-4 sm:p-5"
      >
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Add Person — search across all enabled providers (TMDB, Babepedia, StashDB, Reddit)..."
              className="w-full rounded-lg border border-zinc-800 bg-[#09090B] py-2.5 pl-10 pr-10 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-rose-500/70 focus:outline-none"
            />
            {searchInput && (
              <button
                type="button"
                onClick={() => {
                  setSearchInput('');
                  if (isSearchMode) onClearSearch();
                }}
                aria-label="Clear search"
                className="absolute right-3 top-1/2 -translate-y-1/2 text-zinc-500 hover:text-zinc-200"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>

          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg bg-rose-600 px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-rose-500 disabled:opacity-50"
          >
            <UserPlus className="h-4 w-4" />
            Search Providers
          </button>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-500">
          <span>
            Queries all enabled providers simultaneously. Pick the matching portrait to save bio,
            aliases, external IDs, and create their library directory.
          </span>
          {isSearchMode && (
            <button
              type="button"
              onClick={() => {
                setSearchInput('');
                onClearSearch();
              }}
              className="font-medium text-rose-400 hover:text-rose-300"
            >
              Return to Trending Feed
            </button>
          )}
        </div>
      </form>

      {/* Filter Pills + Hide Already Followed Toggle */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-2">
          {CATEGORY_PILLS.map((pill) => {
            const active = !isSearchMode && category === pill.id;
            return (
              <button
                key={pill.id}
                type="button"
                onClick={() => {
                  if (isSearchMode) {
                    setSearchInput('');
                    onClearSearch();
                  }
                  onCategoryChange(pill.id);
                }}
                className={`whitespace-nowrap rounded-full border px-4 py-1.5 text-xs font-medium transition-colors ${
                  active
                    ? 'border-rose-500/70 bg-rose-600/20 text-white'
                    : 'border-zinc-800 bg-[#121215] text-zinc-400 hover:border-zinc-700 hover:text-zinc-200'
                }`}
              >
                {pill.label}
              </button>
            );
          })}
        </div>

        <label className="inline-flex cursor-pointer select-none items-center gap-2.5 text-xs text-zinc-300">
          <input
            type="checkbox"
            checked={hideFollowed}
            onChange={(e) => onHideFollowedChange(e.target.checked)}
            className="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
          />
          <span>Hide already followed</span>
        </label>
      </div>

      {/* Follow Confirmation Banner */}
      {followBanner && (
        <div className="flex flex-col gap-3 rounded-xl border border-emerald-500/30 bg-emerald-950/25 px-4 py-3.5 text-xs text-emerald-100 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-2.5">
            <Check className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
            <div>
              <span className="font-semibold text-white">{followBanner.displayName}</span>{' '}
              {followBanner.created ? 'added and followed.' : 'merged and followed.'}{' '}
              <span className="font-mono text-emerald-300/90">{followBanner.folderPath}</span>
              {followBanner.queuedCount > 0 && (
                <span className="ml-2 text-zinc-300">
                  · Queued {followBanner.queuedCount} initial download
                  {followBanner.queuedCount === 1 ? '' : 's'}
                </span>
              )}
            </div>
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => onOpenPerson(followBanner.personId)}
              className="whitespace-nowrap rounded-md bg-emerald-500/20 px-3 py-1 font-medium text-emerald-200 hover:bg-emerald-500/30"
            >
              Open Profile
            </button>
            <button
              type="button"
              onClick={() => setFollowBanner(null)}
              aria-label="Dismiss notification"
              className="text-zinc-400 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}

      {/* Action Error or Provider Warnings */}
      {(actionError || warnings.length > 0) && (
        <div className="space-y-2 rounded-xl border border-amber-500/30 bg-amber-950/20 px-4 py-3 text-xs text-amber-200">
          {actionError && (
            <div className="flex items-center gap-2 text-rose-300">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{actionError}</span>
            </div>
          )}
          {warnings.map((w, idx) => (
            <div key={idx} className="flex items-center gap-2">
              <AlertCircle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
              <span>{w}</span>
            </div>
          ))}
        </div>
      )}

      {/* Search Mode Heading */}
      {isSearchMode && (
        <div className="flex items-center justify-between border-b border-zinc-800/80 pb-3 text-xs text-zinc-400">
          <span>
            Search matches for <span className="font-semibold text-white">"{searchQuery}"</span> (
            <span className="font-mono tabular-nums text-zinc-200">{cards.length}</span>)
          </span>
        </div>
      )}

      {/* Portrait Discovery Grid */}
      {loading ? (
        <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {Array.from({ length: 8 }).map((_, idx) => (
            <div
              key={idx}
              className="aspect-[3/4] animate-pulse rounded-xl border border-zinc-800/70 bg-[#121215]"
            />
          ))}
        </div>
      ) : cards.length === 0 ? (
        <div className="rounded-xl border border-zinc-800/80 bg-[#121215] px-6 py-14 text-center">
          <p className="font-editorial text-xl text-white">
            {isSearchMode
              ? `No provider matches for "${searchQuery}"`
              : enabledConfiguredCount === 0
                ? 'No metadata providers are configured yet'
                : 'No discovery cards match the active filters'}
          </p>
          <p className="mx-auto mt-2 max-w-md text-sm text-zinc-400">
            {enabledConfiguredCount === 0
              ? 'Add your TMDB or StashDB API key, or configure Discovery subreddits in Settings -> Providers to populate this feed.'
              : hideFollowed
                ? 'Try disabling "Hide already followed" or switching to another provider filter.'
                : 'Adjust your search query or check provider API keys in Settings -> Providers.'}
          </p>
          <button
            type="button"
            onClick={onOpenProvidersSettings}
            className="mt-5 inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-xs font-medium text-white hover:bg-rose-500"
          >
            <Settings className="h-3.5 w-3.5" />
            Open Provider Settings
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {cards.map((card) => {
            const key = cardKey(card);
            const busy = Boolean(followingKeys[key]);
            return (
              <article
                key={key}
                className="group relative flex flex-col overflow-hidden rounded-xl border border-zinc-800/80 bg-[#121215] transition-colors hover:border-zinc-700"
              >
                {/* 3:4 Portrait Canvas */}
                <div
                  role="button"
                  tabIndex={0}
                  onClick={() => void handleOpenPreview(card)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      void handleOpenPreview(card);
                    }
                  }}
                  className="relative aspect-[3/4] w-full cursor-pointer overflow-hidden bg-zinc-950"
                >
                  {card.thumbnail_url ? (
                    <img
                      src={card.thumbnail_url}
                      alt={card.display_name}
                      loading="lazy"
                      className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-[1.03]"
                    />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center bg-zinc-900 font-editorial text-4xl text-zinc-700">
                      {card.display_name.slice(0, 1).toUpperCase()}
                    </div>
                  )}

                  {/* Top Row: Source Badge + Quick Preview */}
                  <div className="pointer-events-none absolute inset-x-3 top-3 flex items-center justify-between gap-2">
                    <span
                      className={`inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium backdrop-blur-md ${sourceBadgeClass(card.provider)}`}
                    >
                      {sourceBadgeLabel(card)}
                    </span>

                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleOpenPreview(card);
                      }}
                      title="Quick preview"
                      className="pointer-events-auto inline-flex h-8 w-8 items-center justify-center rounded-lg border border-zinc-700/80 bg-zinc-950/75 text-zinc-200 backdrop-blur-md transition-colors hover:border-zinc-500 hover:text-white"
                    >
                      <Eye className="h-4 w-4" />
                    </button>
                  </div>

                  {/* Subtle bottom gradient scrim */}
                  <div className="pointer-events-none absolute inset-x-0 bottom-0 h-28 bg-gradient-to-t from-[#121215] via-[#121215]/70 to-transparent" />

                  <div className="pointer-events-none absolute inset-x-4 bottom-3">
                    <h3 className="font-editorial truncate text-xl font-semibold text-white">
                      {card.display_name}
                    </h3>
                    {card.summary && (
                      <p className="mt-0.5 truncate text-xs text-zinc-300/90">{card.summary}</p>
                    )}
                  </div>
                </div>

                {/* Card Footer Actions */}
                <div className="flex items-center justify-between gap-2 border-t border-zinc-800/70 px-4 py-3">
                  <button
                    type="button"
                    onClick={() => void handleOpenPreview(card)}
                    className="text-xs font-medium text-zinc-400 transition-colors hover:text-zinc-100"
                  >
                    Quick Preview
                  </button>

                  {card.is_followed && card.local_person_id ? (
                    <button
                      type="button"
                      onClick={() => onOpenPerson(card.local_person_id!)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/35 bg-emerald-950/40 px-3 py-1.5 text-xs font-medium text-emerald-300 transition-colors hover:bg-emerald-900/50"
                    >
                      <UserCheck className="h-3.5 w-3.5" />
                      Following
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleFollowCard(card, false)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3.5 py-1.5 text-xs font-medium text-white transition-colors hover:bg-rose-500 disabled:opacity-50"
                    >
                      {busy ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <UserPlus className="h-3.5 w-3.5" />
                      )}
                      {card.in_library ? 'Follow & Merge' : 'Follow'}
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Feed Pagination (non-search mode) */}
      {!isSearchMode && cards.length > 0 && (
        <div className="flex items-center justify-between border-t border-zinc-800/80 pt-5 text-xs text-zinc-400">
          <span className="font-mono tabular-nums">
            Page {page} · {cards.length} cards loaded
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1 || loading}
              onClick={() => onPageChange(Math.max(1, page - 1))}
              className="rounded-lg border border-zinc-800 bg-[#121215] px-3.5 py-1.5 font-medium text-zinc-300 transition-colors hover:border-zinc-700 hover:text-white disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => onPageChange(page + 1)}
              className="rounded-lg border border-zinc-800 bg-[#121215] px-3.5 py-1.5 font-medium text-zinc-300 transition-colors hover:border-zinc-700 hover:text-white disabled:opacity-40"
            >
              Next Page
            </button>
          </div>
        </div>
      )}

      {/* Quick Preview & Follow Modal */}
      {previewCard && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
          onClick={() => {
            setPreviewCard(null);
            setPreviewProfile(null);
          }}
        >
          <div
            className="relative grid max-h-[90vh] w-full max-w-3xl grid-cols-1 overflow-hidden rounded-2xl border border-zinc-800 bg-[#121215] shadow-2xl md:grid-cols-5"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Left Portrait */}
            <div className="relative aspect-[3/4] max-h-80 w-full bg-zinc-950 md:col-span-2 md:aspect-auto md:max-h-none">
              {previewProfile?.avatar_url || previewCard.thumbnail_url ? (
                <img
                  src={previewProfile?.avatar_url || previewCard.thumbnail_url || ''}
                  alt={previewCard.display_name}
                  className="h-full w-full object-cover"
                />
              ) : (
                <div className="flex h-full min-h-[260px] w-full items-center justify-center font-editorial text-5xl text-zinc-700">
                  {previewCard.display_name.slice(0, 1).toUpperCase()}
                </div>
              )}
              <span
                className={`absolute left-3 top-3 rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium backdrop-blur-md ${sourceBadgeClass(previewCard.provider)}`}
              >
                {sourceBadgeLabel(previewCard)}
              </span>
            </div>

            {/* Right Metadata + Follow Options */}
            <div className="flex flex-col justify-between overflow-y-auto p-6 md:col-span-3">
              <div className="space-y-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h2 className="font-editorial text-2xl font-semibold text-white">
                      {previewProfile?.display_name || previewCard.display_name}
                    </h2>
                    <p className="mt-1 text-xs text-zinc-400">
                      {[
                        previewProfile?.country || previewCard.country,
                        previewProfile?.birthdate ? `Born ${previewProfile.birthdate}` : null,
                      ]
                        .filter(Boolean)
                        .join(' · ') || previewCard.summary}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setPreviewCard(null);
                      setPreviewProfile(null);
                    }}
                    aria-label="Close preview"
                    className="rounded-lg p-1.5 text-zinc-400 hover:bg-zinc-800 hover:text-white"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>

                {previewLoading ? (
                  <div className="flex items-center gap-2 py-8 text-xs text-zinc-400">
                    <Loader2 className="h-4 w-4 animate-spin text-rose-500" />
                    <span>Fetching full profile metadata, aliases, and linked URLs...</span>
                  </div>
                ) : (
                  <>
                    {previewCard.post_title && (
                      <div className="rounded-lg border border-zinc-800 bg-[#09090B] px-3.5 py-2.5 text-xs text-zinc-300">
                        <span className="font-mono text-[11px] uppercase tracking-wider text-zinc-500">
                          Reddit Post Title
                        </span>
                        <p className="mt-1 text-zinc-200">{previewCard.post_title}</p>
                      </div>
                    )}

                    <p className="text-sm leading-relaxed text-zinc-300">
                      {previewProfile?.bio ||
                        'No biography provided by upstream provider. Following creates the subject record and library directory.'}
                    </p>

                    {(previewProfile?.aliases.length || previewCard.aliases.length) > 0 && (
                      <div>
                        <h4 className="font-mono text-[11px] uppercase tracking-wider text-zinc-500">
                          Aliases
                        </h4>
                        <div className="mt-1.5 flex flex-wrap gap-1.5">
                          {(previewProfile?.aliases ?? previewCard.aliases).slice(0, 8).map((alias) => (
                            <span
                              key={alias}
                              className="rounded-md border border-zinc-800 bg-[#09090B] px-2 py-0.5 text-xs text-zinc-300"
                            >
                              {alias}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {previewProfile && previewProfile.external_ids.length > 0 && (
                      <div>
                        <h4 className="font-mono text-[11px] uppercase tracking-wider text-zinc-500">
                          External IDs to Link
                        </h4>
                        <div className="mt-1.5 flex flex-wrap gap-1.5">
                          {previewProfile.external_ids.map((ext) => (
                            <span
                              key={`${ext.provider}:${ext.external_id}`}
                              className="inline-flex items-center gap-1 rounded-md border border-zinc-800 bg-[#09090B] px-2 py-0.5 font-mono text-[11px] text-zinc-300"
                            >
                              <span className="text-zinc-500">{ext.provider}:</span>
                              <span>{ext.external_id}</span>
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* Initial Download Queue Option */}
                    {((previewProfile?.source_urls.length ?? 0) > 0 ||
                      previewCard.source_urls.length > 0) && (
                      <div className="rounded-lg border border-zinc-800 bg-[#09090B] p-3.5">
                        <label className="flex cursor-pointer items-start gap-2.5 text-xs text-zinc-200">
                          <input
                            type="checkbox"
                            checked={queueDownloadsOnFollow}
                            onChange={(e) => setQueueDownloadsOnFollow(e.target.checked)}
                            className="mt-0.5 h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
                          />
                          <div>
                            <div className="flex items-center gap-1.5 font-medium text-white">
                              <Download className="h-3.5 w-3.5 text-rose-500" />
                              Queue initial gallery-dl / yt-dlp pull
                            </div>
                            <div className="mt-1 space-y-0.5 font-mono text-[11px] text-zinc-400">
                              {(previewProfile?.source_urls ?? previewCard.source_urls)
                                .slice(0, 3)
                                .map((u) => (
                                  <div key={u} className="truncate">
                                    {u}
                                  </div>
                                ))}
                            </div>
                          </div>
                        </label>
                      </div>
                    )}
                  </>
                )}
              </div>

              {/* Modal Footer */}
              <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-zinc-800/80 pt-4">
                {previewCard.url ? (
                  <a
                    href={previewCard.url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 text-xs text-zinc-400 hover:text-zinc-200"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                    View on {sourceBadgeLabel(previewCard)}
                  </a>
                ) : (
                  <span />
                )}

                <div className="flex items-center gap-2">
                  {(previewProfile?.is_followed || previewCard.is_followed) &&
                  (previewProfile?.local_person_id || previewCard.local_person_id) ? (
                    <button
                      type="button"
                      onClick={() => {
                        const pid = previewProfile?.local_person_id ?? previewCard.local_person_id;
                        setPreviewCard(null);
                        setPreviewProfile(null);
                        if (pid) onOpenPerson(pid);
                      }}
                      className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-medium text-white hover:bg-emerald-500"
                    >
                      <UserCheck className="h-4 w-4" />
                      Open Person Profile
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={Boolean(followingKeys[cardKey(previewCard)])}
                      onClick={() => void handleFollowCard(previewCard, queueDownloadsOnFollow)}
                      className="inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-rose-500 disabled:opacity-50"
                    >
                      {followingKeys[cardKey(previewCard)] ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <FolderPlus className="h-4 w-4" />
                      )}
                      {previewCard.in_library ? 'Follow & Merge Into Library' : 'Follow & Create Folder'}
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
