import { useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  AlertCircle,
  BookmarkPlus,
  Check,
  Download,
  ExternalLink,
  Eye,
  FolderPlus,
  Layers,
  LayoutGrid,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  RotateCcw,
  Rows3,
  Search,
  Settings,
  SlidersHorizontal,
  Trash2,
  UserCheck,
  UserPlus,
  X,
} from 'lucide-react';
import type {
  DiscoverBoard,
  DiscoverBoardPayload,
  DiscoverCard,
  DiscoverCategory,
  DiscoverFilterState,
  DiscoverFollowResponse,
  DiscoverGenderFilter,
  DiscoverProfilePreview,
  DiscoverProviderKey,
  DiscoverSort,
  MediaViewMode,
  ProviderMeta,
  RedditTimeframe,
} from '../types/centerfold';
import { isModifiedClick, personHref } from '../lib/router';
import { DiscoverBoardModal } from './DiscoverBoardModal';

interface DiscoverViewProps {
  cards: DiscoverCard[];
  category: DiscoverCategory;
  page: number;
  hideFollowed: boolean;
  searchQuery: string;
  isSearchMode: boolean;
  viewMode: MediaViewMode;
  loading: boolean;
  warnings: string[];
  providers: ProviderMeta[];
  boards: DiscoverBoard[];
  activeBoardId: string | null;
  filters: DiscoverFilterState;
  onCategoryChange: (cat: DiscoverCategory) => void;
  onPageChange: (page: number) => void;
  onHideFollowedChange: (val: boolean) => void;
  onViewModeChange: (mode: MediaViewMode) => void;
  onSearchSubmit: (query: string) => void;
  onClearSearch: () => void;
  onRefresh: () => void;
  onSelectBoard: (board: DiscoverBoard | null) => void;
  onFiltersChange: (next: DiscoverFilterState) => void;
  onClearFilters: () => void;
  onCreateBoard: (payload: DiscoverBoardPayload) => Promise<void>;
  onUpdateBoard: (boardId: string, payload: DiscoverBoardPayload) => Promise<void>;
  onDeleteBoard: (boardId: string) => Promise<void>;
  onResetBoards: () => Promise<void>;
  onPreviewProfile: (card: DiscoverCard) => Promise<DiscoverProfilePreview | null>;
  onFollow: (card: DiscoverCard, queueInitialDownloads: boolean) => Promise<DiscoverFollowResponse>;
  onOpenPerson: (personId: number) => void;
  onOpenProvidersSettings: () => void;
}

const CATEGORY_TABS: Array<{ id: DiscoverCategory; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'celebs', label: 'Celebs (TMDB)' },
  { id: 'models', label: 'Models (Babepedia)' },
  { id: 'adult', label: 'Adult (StashDB)' },
  { id: 'reddit', label: 'Reddit Feed' },
];

const PROVIDER_FILTER_OPTIONS: Array<{ key: DiscoverProviderKey; label: string }> = [
  { key: 'tmdb', label: 'TMDB' },
  { key: 'babepedia', label: 'Babepedia' },
  { key: 'stashdb', label: 'StashDB' },
  { key: 'reddit', label: 'Reddit' },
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

function formatProviderLabel(key: DiscoverProviderKey): string {
  if (key === 'tmdb') return 'TMDB';
  if (key === 'babepedia') return 'Babepedia';
  if (key === 'stashdb') return 'StashDB';
  return 'Reddit';
}

function describeBoardRules(board: DiscoverBoard): string {
  const parts: string[] = [];
  if (board.providers.length > 0) {
    parts.push(board.providers.map(formatProviderLabel).join(' + '));
  } else {
    parts.push('All Providers');
  }
  if (board.gender && board.gender !== 'any') {
    parts.push(
      board.gender === 'female'
        ? 'Female'
        : board.gender === 'male'
          ? 'Male'
          : 'Non-binary',
    );
  }
  if (board.min_age != null && board.max_age != null) {
    parts.push(`Age ${board.min_age}–${board.max_age}`);
  } else if (board.min_age != null) {
    parts.push(`Age ${board.min_age}+`);
  } else if (board.max_age != null) {
    parts.push(`Age ≤ ${board.max_age}`);
  }
  if (board.min_scenes != null) {
    parts.push(`≥ ${board.min_scenes} scenes`);
  }
  if (board.min_upvotes != null) {
    parts.push(`≥ ${board.min_upvotes} upvotes`);
  }
  if (board.reddit_timeframe) {
    const tfMap: Record<RedditTimeframe, string> = {
      day: 'Past 24h',
      week: 'Past week',
      month: 'Past month',
      year: 'Past year',
    };
    parts.push(tfMap[board.reddit_timeframe]);
  }
  if (board.subreddits.length > 0) {
    parts.push(board.subreddits.map((s) => `r/${s}`).join(', '));
  }
  if (board.sort_by && board.sort_by !== 'trending') {
    const sortMap: Record<DiscoverSort, string> = {
      trending: 'Trending',
      newest: 'Newest',
      scene_count: 'Most scenes',
      upvotes: 'Top upvotes',
    };
    parts.push(`Sorted by ${sortMap[board.sort_by]}`);
  }
  return parts.join(' · ');
}

function countActiveFilters(f: DiscoverFilterState): number {
  let count = 0;
  if (f.providers.length > 0) count += 1;
  if (f.gender !== 'any') count += 1;
  if (f.min_age != null || f.max_age != null) count += 1;
  if (f.min_scenes != null) count += 1;
  if (f.min_upvotes != null) count += 1;
  if (f.reddit_timeframe != null) count += 1;
  if (f.subreddits.length > 0) count += 1;
  if (f.sort_by != null) count += 1;
  return count;
}

function formatCardMetaLine(card: DiscoverCard): string | null {
  const parts: string[] = [];
  if (card.age != null) {
    parts.push(`${card.age} yrs`);
  }
  if (card.scene_count != null) {
    parts.push(`${card.scene_count.toLocaleString()} ${card.scene_count === 1 ? 'scene' : 'scenes'}`);
  }
  if (card.score != null && card.provider === 'reddit') {
    parts.push(`${card.score.toLocaleString()} pts`);
  }
  if (card.country) {
    parts.push(card.country);
  }
  return parts.length > 0 ? parts.join(' · ') : null;
}

export function DiscoverView({
  cards,
  category,
  page,
  hideFollowed,
  searchQuery,
  isSearchMode,
  viewMode,
  loading,
  warnings,
  providers,
  boards,
  activeBoardId,
  filters,
  onCategoryChange,
  onPageChange,
  onHideFollowedChange,
  onViewModeChange,
  onSearchSubmit,
  onClearSearch,
  onRefresh,
  onSelectBoard,
  onFiltersChange,
  onClearFilters,
  onCreateBoard,
  onUpdateBoard,
  onDeleteBoard,
  onResetBoards,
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

  // Filter drawer & local draft inputs for numeric/text filters
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [draftMinAge, setDraftMinAge] = useState(filters.min_age != null ? String(filters.min_age) : '');
  const [draftMaxAge, setDraftMaxAge] = useState(filters.max_age != null ? String(filters.max_age) : '');
  const [draftMinScenes, setDraftMinScenes] = useState(
    filters.min_scenes != null ? String(filters.min_scenes) : '',
  );
  const [draftMinUpvotes, setDraftMinUpvotes] = useState(
    filters.min_upvotes != null ? String(filters.min_upvotes) : '',
  );
  const [draftSubreddits, setDraftSubreddits] = useState(filters.subreddits.join(', '));

  // Discover Board Modal & Delete confirmation
  const [boardModalOpen, setBoardModalOpen] = useState(false);
  const [editingBoard, setEditingBoard] = useState<DiscoverBoard | null>(null);
  const [confirmDeleteBoardId, setConfirmDeleteBoardId] = useState<string | null>(null);
  const [deletingBoard, setDeletingBoard] = useState(false);
  const [resettingBoards, setResettingBoards] = useState(false);

  // Quick Preview Modal State
  const [previewCard, setPreviewCard] = useState<DiscoverCard | null>(null);
  const [previewProfile, setPreviewProfile] = useState<DiscoverProfilePreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [queueDownloadsOnFollow, setQueueDownloadsOnFollow] = useState(true);

  const activeBoard = useMemo(
    () => boards.find((b) => b.id === activeBoardId) ?? null,
    [boards, activeBoardId],
  );

  const activeFilterCount = useMemo(() => countActiveFilters(filters), [filters]);

  useEffect(() => {
    setSearchInput(searchQuery);
  }, [searchQuery]);

  // Sync draft text inputs when filters change externally (e.g. Clear Filters or Board switch)
  useEffect(() => {
    setDraftMinAge(filters.min_age != null ? String(filters.min_age) : '');
    setDraftMaxAge(filters.max_age != null ? String(filters.max_age) : '');
    setDraftMinScenes(filters.min_scenes != null ? String(filters.min_scenes) : '');
    setDraftMinUpvotes(filters.min_upvotes != null ? String(filters.min_upvotes) : '');
    setDraftSubreddits(filters.subreddits.join(', '));
  }, [filters]);

  useEffect(() => {
    setConfirmDeleteBoardId(null);
  }, [activeBoardId]);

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

  const parseOptInt = (val: string): number | null => {
    const trimmed = val.trim();
    if (!trimmed) return null;
    const num = Number.parseInt(trimmed, 10);
    return Number.isFinite(num) ? num : null;
  };

  const applyDraftNumericFilters = (e?: FormEvent) => {
    if (e) e.preventDefault();
    const minAgeVal = parseOptInt(draftMinAge);
    const maxAgeVal = parseOptInt(draftMaxAge);
    if (minAgeVal != null && maxAgeVal != null && minAgeVal > maxAgeVal) {
      setActionError('Minimum age cannot exceed maximum age.');
      return;
    }
    setActionError(null);
    const subs = draftSubreddits
      .split(/[,\s]+/)
      .map((s) => s.trim().replace(/^r\//i, ''))
      .filter(Boolean);
    onFiltersChange({
      ...filters,
      min_age: minAgeVal,
      max_age: maxAgeVal,
      min_scenes: parseOptInt(draftMinScenes),
      min_upvotes: parseOptInt(draftMinUpvotes),
      subreddits: subs,
    });
  };

  const toggleFilterProvider = (key: DiscoverProviderKey) => {
    const nextProviders = filters.providers.includes(key)
      ? filters.providers.filter((p) => p !== key)
      : [...filters.providers, key];
    onFiltersChange({ ...filters, providers: nextProviders });
  };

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

  const handleSaveBoardModal = async (payload: DiscoverBoardPayload, existingBoardId?: string) => {
    if (existingBoardId) {
      await onUpdateBoard(existingBoardId, payload);
    } else {
      await onCreateBoard(payload);
    }
  };

  const handleConfirmDeleteBoard = async (boardId: string) => {
    setDeletingBoard(true);
    setActionError(null);
    try {
      await onDeleteBoard(boardId);
      setConfirmDeleteBoardId(null);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Unable to delete board.');
    } finally {
      setDeletingBoard(false);
    }
  };

  const handleResetBoardsClick = async () => {
    setResettingBoards(true);
    setActionError(null);
    try {
      await onResetBoards();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Unable to restore starter boards.');
    } finally {
      setResettingBoards(false);
    }
  };

  const enabledConfiguredCount = providers.filter((p) => p.enabled && p.configured).length;
  const showStashFilter = filters.providers.length === 0 || filters.providers.includes('stashdb');
  const showRedditFilter = filters.providers.length === 0 || filters.providers.includes('reddit');

  return (
    <div className="space-y-7">
      {/* Editorial Header */}
      <header className="space-y-4">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-[#D6B46C]">
              Talent &amp; Feed Scout
            </p>
            <h1 className="font-editorial mt-1 text-3xl font-semibold tracking-tight text-white sm:text-4xl">
              Discover
            </h1>
            <p className="mt-1.5 max-w-2xl text-sm text-zinc-400">
              Browse trending subjects across TMDB, Babepedia, StashDB, and Reddit visual feeds, or
              jump straight into focused Discover Boards with saved provider and age rules.
            </p>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onRefresh}
              disabled={loading}
              className="inline-flex items-center gap-2 rounded-lg border border-zinc-800 bg-[#111114] px-3.5 py-2 text-xs font-medium text-zinc-300 transition-colors hover:border-[#D6B46C]/50 hover:text-white disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
            <button
              type="button"
              onClick={onOpenProvidersSettings}
              className="inline-flex items-center gap-2 rounded-lg border border-zinc-800 bg-[#111114] px-3.5 py-2 text-xs font-medium text-zinc-200 transition-colors hover:border-[#D6B46C]/50 hover:bg-[#17171D]"
            >
              <Settings className="h-3.5 w-3.5 text-[#D6B46C]" />
              Configure Providers
            </button>
          </div>
        </div>
        <div className="cf-gold-rule" />
      </header>

      {/* Manual "Add Person" Multi-Provider Search Bar */}
      <form
        onSubmit={handleSearchFormSubmit}
        className="rounded-xl border border-zinc-800/80 bg-[#111114] p-4 sm:p-5"
      >
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Add Person — search across all enabled providers (TMDB, Babepedia, StashDB, Reddit)..."
              className="w-full rounded-lg border border-zinc-800 bg-[#08080A] py-2.5 pl-10 pr-10 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-[#D6B46C] focus:outline-none"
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
            className="inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg bg-[#E11D48] px-5 py-2.5 text-sm font-medium text-white shadow-lg shadow-rose-950/35 transition-colors hover:bg-[#F43F5E] disabled:opacity-50"
          >
            <UserPlus className="h-4 w-4" />
            Search Providers
          </button>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-500">
          <span>
            Queries all enabled providers simultaneously. Active gender, age, and provider filters
            apply to both feeds and searches.
          </span>
          {isSearchMode && (
            <button
              type="button"
              onClick={() => {
                setSearchInput('');
                onClearSearch();
              }}
              className="font-medium text-[#E5C989] hover:text-white"
            >
              Return to Feed
            </button>
          )}
        </div>
      </form>

      {/* Discover Boards Switcher Bar */}
      <section className="space-y-3 rounded-xl border border-zinc-800/80 bg-[#111114] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-[#D6B46C]" />
            <h2 className="text-xs font-semibold uppercase tracking-[0.16em] text-[#E5C989]">
              Discover Boards
            </h2>
            <span className="text-xs text-zinc-500">
              One-click focused feeds with preset provider &amp; demographic rules
            </span>
          </div>

          <div className="flex items-center gap-2">
            {boards.length === 0 && (
              <button
                type="button"
                disabled={resettingBoards}
                onClick={() => void handleResetBoardsClick()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-[#08080A] px-3 py-1.5 text-xs font-medium text-zinc-300 transition-colors hover:border-[#D6B46C]/50 hover:text-white disabled:opacity-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Restore Starter Boards
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                setEditingBoard(null);
                setBoardModalOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-[#17171D] px-3 py-1.5 text-xs font-medium text-zinc-100 transition-colors hover:border-[#D6B46C]/60 hover:text-white"
            >
              <Plus className="h-3.5 w-3.5 text-[#D6B46C]" />
              New Board
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {boards.map((board) => {
            const isSelected = activeBoardId === board.id && !isSearchMode;
            return (
              <button
                key={board.id}
                type="button"
                onClick={() => {
                  if (isSearchMode) {
                    setSearchInput('');
                    onClearSearch();
                  }
                  onSelectBoard(isSelected ? null : board);
                }}
                className={`inline-flex items-center gap-2 rounded-lg border px-3.5 py-2 text-xs font-medium transition-colors ${
                  isSelected
                    ? 'border-[#D6B46C]/70 bg-[#D6B46C]/15 text-[#E5C989]'
                    : 'border-zinc-800 bg-[#08080A] text-zinc-300 hover:border-zinc-700 hover:text-white'
                }`}
              >
                <span>{board.name}</span>
              </button>
            );
          })}
        </div>

        {/* Active Board Summary & Actions Strip */}
        {activeBoard && (
          <div className="flex flex-col gap-3 border-t border-zinc-800/80 pt-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
                <span className="text-sm font-medium text-white">{activeBoard.name}</span>
                <span className="font-mono text-[11px] text-[#E5C989]/90">
                  {describeBoardRules(activeBoard)}
                </span>
              </div>
              {activeBoard.description && (
                <p className="mt-0.5 text-xs text-zinc-400">{activeBoard.description}</p>
              )}
            </div>

            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setEditingBoard(activeBoard);
                  setBoardModalOpen(true);
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-[#08080A] px-2.5 py-1.5 text-xs text-zinc-300 hover:border-[#D6B46C]/50 hover:text-white"
              >
                <Pencil className="h-3.5 w-3.5" />
                Edit
              </button>

              {confirmDeleteBoardId === activeBoard.id ? (
                <div className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-950/30 px-2.5 py-1 text-xs">
                  <span className="text-rose-200">Delete?</span>
                  <button
                    type="button"
                    disabled={deletingBoard}
                    onClick={() => void handleConfirmDeleteBoard(activeBoard.id)}
                    className="font-semibold text-rose-300 hover:text-white disabled:opacity-50"
                  >
                    Confirm
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmDeleteBoardId(null)}
                    className="text-zinc-400 hover:text-zinc-200"
                  >
                    Cancel
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => setConfirmDeleteBoardId(activeBoard.id)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-[#08080A] px-2.5 py-1.5 text-xs text-zinc-400 hover:border-rose-500/40 hover:text-rose-300"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Delete
                </button>
              )}

              <button
                type="button"
                onClick={() => onSelectBoard(null)}
                className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 bg-[#08080A] px-2.5 py-1.5 text-xs text-zinc-400 hover:border-zinc-700 hover:text-white"
              >
                <X className="h-3.5 w-3.5" />
                Exit Board
              </button>
            </div>
          </div>
        )}
      </section>

      {/* Category Controls + Live Filters Toggle + Hide Followed + Grid/Feed Switcher */}
      <div className="space-y-3">
        <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            {CATEGORY_TABS.map((tab) => {
              const active =
                !isSearchMode &&
                !activeBoardId &&
                filters.providers.length === 0 &&
                category === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => {
                    if (isSearchMode) {
                      setSearchInput('');
                      onClearSearch();
                    }
                    if (activeBoardId) {
                      onSelectBoard(null);
                    }
                    if (filters.providers.length > 0) {
                      onFiltersChange({ ...filters, providers: [] });
                    }
                    onCategoryChange(tab.id);
                  }}
                  className={`whitespace-nowrap rounded-lg border px-3.5 py-1.5 text-xs font-medium transition-colors ${
                    active
                      ? 'border-[#D6B46C]/65 bg-[#D6B46C]/15 text-[#E5C989]'
                      : 'border-zinc-800 bg-[#111114] text-zinc-400 hover:border-zinc-700 hover:text-zinc-200'
                  }`}
                >
                  {tab.label}
                </button>
              );
            })}

            <button
              type="button"
              onClick={() => setFiltersOpen((v) => !v)}
              className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border px-3.5 py-1.5 text-xs font-medium transition-colors ${
                filtersOpen || activeFilterCount > 0
                  ? 'border-[#D6B46C]/60 bg-[#D6B46C]/15 text-[#E5C989]'
                  : 'border-zinc-800 bg-[#111114] text-zinc-300 hover:border-zinc-700 hover:text-white'
              }`}
            >
              <SlidersHorizontal className="h-3.5 w-3.5 text-[#D6B46C]" />
              Filters
              {activeFilterCount > 0 && (
                <span className="ml-0.5 font-mono text-[11px] text-[#E5C989]">
                  ({activeFilterCount})
                </span>
              )}
            </button>

            {activeFilterCount > 0 && !activeBoardId && (
              <button
                type="button"
                onClick={onClearFilters}
                className="text-xs font-medium text-zinc-400 hover:text-white"
              >
                Clear filters
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label className="inline-flex cursor-pointer select-none items-center gap-2 text-xs text-zinc-300">
              <input
                type="checkbox"
                checked={hideFollowed}
                onChange={(e) => onHideFollowedChange(e.target.checked)}
                className="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-[#E11D48]"
              />
              <span>Hide already followed</span>
            </label>

            {/* Grid vs Reddit-Style Card Feed Switcher */}
            <div
              className="inline-flex items-center gap-0.5 rounded-lg border border-zinc-800/80 bg-[#111114] p-1"
              role="group"
              aria-label="Discover layout mode"
            >
              <button
                type="button"
                onClick={() => onViewModeChange('masonry')}
                aria-pressed={viewMode === 'masonry'}
                title="Portrait grid"
                className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                  viewMode === 'masonry'
                    ? 'bg-[#D6B46C]/15 text-[#E5C989] ring-1 ring-inset ring-[#D6B46C]/35'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                <LayoutGrid className="h-3.5 w-3.5" />
                <span>Grid</span>
              </button>
              <button
                type="button"
                onClick={() => onViewModeChange('feed')}
                aria-pressed={viewMode === 'feed'}
                title="Reddit-style card feed"
                className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                  viewMode === 'feed'
                    ? 'bg-[#D6B46C]/15 text-[#E5C989] ring-1 ring-inset ring-[#D6B46C]/35'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                <Rows3 className="h-3.5 w-3.5" />
                <span>Card Feed</span>
              </button>
            </div>
          </div>
        </div>

        {/* Collapsible Provider & Demographic Filter Panel */}
        {filtersOpen && (
          <form
            onSubmit={applyDraftNumericFilters}
            className="space-y-4 rounded-xl border border-zinc-800/80 bg-[#111114] p-4 sm:p-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800/80 pb-3">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
                  Provider &amp; Demographic Filters
                </h3>
                <p className="mt-0.5 text-xs text-zinc-500">
                  Restrict results by provider, gender, age range, StashDB scene count, or Reddit
                  upvotes.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setEditingBoard(null);
                    setBoardModalOpen(true);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-950/25 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-950/45"
                >
                  <BookmarkPlus className="h-3.5 w-3.5" />
                  Save as Board
                </button>
                <button
                  type="button"
                  onClick={onClearFilters}
                  className="rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-1.5 text-xs text-zinc-400 hover:border-zinc-700 hover:text-white"
                >
                  Reset
                </button>
              </div>
            </div>

            {/* Provider Focus Row */}
            <div className="flex flex-wrap items-center gap-2">
              <span className="mr-1 text-xs font-medium text-zinc-400">Providers:</span>
              {PROVIDER_FILTER_OPTIONS.map((opt) => {
                const checked = filters.providers.includes(opt.key);
                return (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => toggleFilterProvider(opt.key)}
                    className={`rounded-lg border px-3 py-1 text-xs font-medium transition-colors ${
                      checked
                        ? 'border-rose-500/70 bg-rose-600/20 text-white'
                        : 'border-zinc-800 bg-[#09090B] text-zinc-400 hover:border-zinc-700 hover:text-zinc-200'
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
              {filters.providers.length === 0 && (
                <span className="text-[11px] text-zinc-500">
                  All enabled providers (or active category tab)
                </span>
              )}
            </div>

            {/* Main Filter Inputs Grid */}
            <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="block text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                  Gender
                </label>
                <select
                  value={filters.gender}
                  onChange={(e) =>
                    onFiltersChange({
                      ...filters,
                      gender: e.target.value as DiscoverGenderFilter,
                    })
                  }
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-xs text-zinc-100 focus:border-rose-500/70 focus:outline-none"
                >
                  <option value="any">Any gender</option>
                  <option value="female">Female only</option>
                  <option value="male">Male only</option>
                  <option value="non_binary">Non-binary</option>
                </select>
              </div>

              <div>
                <label className="block text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                  Age Range
                </label>
                <div className="mt-1.5 flex items-center gap-2">
                  <input
                    type="number"
                    min={18}
                    max={99}
                    value={draftMinAge}
                    onChange={(e) => setDraftMinAge(e.target.value)}
                    placeholder="Min"
                    className="w-full rounded-lg border border-zinc-800 bg-[#09090B] px-2.5 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                  />
                  <span className="text-xs text-zinc-500">–</span>
                  <input
                    type="number"
                    min={18}
                    max={99}
                    value={draftMaxAge}
                    onChange={(e) => setDraftMaxAge(e.target.value)}
                    placeholder="Max"
                    className="w-full rounded-lg border border-zinc-800 bg-[#09090B] px-2.5 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                  Sort Order
                </label>
                <select
                  value={filters.sort_by ?? ''}
                  onChange={(e) =>
                    onFiltersChange({
                      ...filters,
                      sort_by: (e.target.value as DiscoverSort) || null,
                    })
                  }
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-xs text-zinc-100 focus:border-rose-500/70 focus:outline-none"
                >
                  <option value="">Provider Default</option>
                  <option value="trending">Trending</option>
                  <option value="newest">Newest Added</option>
                  <option value="scene_count">Most Scenes (StashDB)</option>
                  <option value="upvotes">Highest Upvotes (Reddit)</option>
                </select>
              </div>

              {showStashFilter && (
                <div>
                  <label className="block text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                    Min StashDB Scenes
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={10000}
                    value={draftMinScenes}
                    onChange={(e) => setDraftMinScenes(e.target.value)}
                    placeholder="e.g. 20"
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                  />
                </div>
              )}

              {showRedditFilter && (
                <>
                  <div>
                    <label className="block text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                      Min Reddit Upvotes
                    </label>
                    <input
                      type="number"
                      min={0}
                      max={1000000}
                      value={draftMinUpvotes}
                      onChange={(e) => setDraftMinUpvotes(e.target.value)}
                      placeholder="e.g. 5"
                      className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="block text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                      Reddit Timeframe
                    </label>
                    <select
                      value={filters.reddit_timeframe ?? ''}
                      onChange={(e) =>
                        onFiltersChange({
                          ...filters,
                          reddit_timeframe: (e.target.value as RedditTimeframe) || null,
                        })
                      }
                      className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-xs text-zinc-100 focus:border-rose-500/70 focus:outline-none"
                    >
                      <option value="">Default from Settings</option>
                      <option value="day">Past 24 hours</option>
                      <option value="week">Past week</option>
                      <option value="month">Past month</option>
                      <option value="year">Past year</option>
                    </select>
                  </div>

                  <div className="sm:col-span-2">
                    <label className="block text-[11px] font-medium uppercase tracking-wider text-zinc-500">
                      Subreddit Override (optional)
                    </label>
                    <input
                      type="text"
                      value={draftSubreddits}
                      onChange={(e) => setDraftSubreddits(e.target.value)}
                      placeholder="e.g. celebs, portraits (leave blank for Settings defaults)"
                      className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                    />
                  </div>
                </>
              )}
            </div>

            <div className="flex items-center justify-end gap-2 pt-1">
              <button
                type="submit"
                disabled={loading}
                className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-rose-500 disabled:opacity-50"
              >
                Apply Filters
              </button>
            </div>
          </form>
        )}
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
            <a
              href={personHref(followBanner.personId)}
              onClick={(e) => {
                if (isModifiedClick(e)) return;
                e.preventDefault();
                onOpenPerson(followBanner.personId);
              }}
              className="whitespace-nowrap rounded-md bg-emerald-500/20 px-3 py-1 font-medium text-emerald-200 hover:bg-emerald-500/30"
            >
              Open Profile
            </a>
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
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800/80 pb-3 text-xs text-zinc-400">
          <span>
            Search matches for <span className="font-semibold text-white">"{searchQuery}"</span> (
            <span className="font-mono tabular-nums text-zinc-200">{cards.length}</span>)
          </span>
          {activeFilterCount > 0 && (
            <div className="flex items-center gap-2 text-[#E5C989]">
              <span>
                {activeFilterCount} {activeFilterCount === 1 ? 'filter' : 'filters'} narrowing
                search
              </span>
              <button
                type="button"
                onClick={onClearFilters}
                className="underline decoration-[#D6B46C]/60 underline-offset-2 hover:text-white"
              >
                Clear filters
              </button>
            </div>
          )}
        </div>
      )}

      {/* Portrait Discovery Grid or Reddit-Style Card Feed */}
      {loading ? (
        viewMode === 'feed' ? (
          <div className="mx-auto max-w-3xl space-y-6">
            {Array.from({ length: 4 }).map((_, idx) => (
              <div
                key={idx}
                className="h-[460px] animate-pulse rounded-2xl border border-zinc-800/70 bg-[#111114]"
              />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-5">
            {Array.from({ length: 8 }).map((_, idx) => (
              <div
                key={idx}
                className="aspect-[3/4] animate-pulse rounded-xl border border-zinc-800/70 bg-[#111114]"
              />
            ))}
          </div>
        )
      ) : cards.length === 0 ? (
        <div className="rounded-2xl border border-zinc-800/80 bg-[#111114] px-6 py-14 text-center">
          <p className="font-editorial text-xl text-white">
            {isSearchMode
              ? `No provider matches for "${searchQuery}"`
              : enabledConfiguredCount === 0
                ? 'No metadata providers are configured yet'
                : activeBoard
                  ? `No matches found for "${activeBoard.name}"`
                  : 'No discovery cards match the active filters'}
          </p>
          <p className="mx-auto mt-2 max-w-md text-sm text-zinc-400">
            {enabledConfiguredCount === 0
              ? 'Add your TMDB or StashDB API key, or configure Discovery subreddits in Settings -> Providers to populate this feed.'
              : activeBoard || activeFilterCount > 0
                ? 'Try relaxing the age, scene count, or upvote thresholds, or ensure the targeted provider is enabled in Settings.'
                : hideFollowed
                  ? 'Try disabling "Hide already followed" or switching to another provider filter.'
                  : 'Adjust your search query or check provider API keys in Settings -> Providers.'}
          </p>
          <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
            {(activeBoard || activeFilterCount > 0) && (
              <button
                type="button"
                onClick={() => {
                  onSelectBoard(null);
                  onClearFilters();
                }}
                className="inline-flex items-center gap-2 rounded-lg border border-zinc-700 bg-[#17171D] px-4 py-2 text-xs font-medium text-zinc-200 hover:border-[#D6B46C]/50 hover:text-white"
              >
                Clear Board &amp; Filters
              </button>
            )}
            <button
              type="button"
              onClick={onOpenProvidersSettings}
              className="inline-flex items-center gap-2 rounded-lg bg-[#E11D48] px-4 py-2 text-xs font-medium text-white hover:bg-[#F43F5E]"
            >
              <Settings className="h-3.5 w-3.5" />
              Open Provider Settings
            </button>
          </div>
        </div>
      ) : viewMode === 'feed' ? (
        /* Reddit-Style Single-Column Discovery Card Feed */
        <div className="mx-auto max-w-3xl space-y-6">
          {cards.map((card) => {
            const key = cardKey(card);
            const busy = Boolean(followingKeys[key]);
            const metaLine = formatCardMetaLine(card);
            return (
              <article
                key={key}
                className="overflow-hidden rounded-2xl border border-zinc-800/85 bg-[#111114] transition-colors hover:border-[#D6B46C]/45"
              >
                {/* Card Header */}
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-800/75 px-5 py-3.5">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2.5">
                      <span
                        className={`inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium ${sourceBadgeClass(card.provider)}`}
                      >
                        {sourceBadgeLabel(card)}
                      </span>
                      <button
                        type="button"
                        onClick={() => void handleOpenPreview(card)}
                        className="font-editorial truncate text-left text-xl font-semibold text-white transition-colors hover:text-[#E5C989]"
                      >
                        {card.display_name}
                      </button>
                    </div>
                    {metaLine && (
                      <p className="mt-1 font-mono text-[11px] tabular-nums text-zinc-400">
                        {metaLine}
                      </p>
                    )}
                  </div>

                  {card.is_followed && card.local_person_id ? (
                    <a
                      href={personHref(card.local_person_id)}
                      onClick={(e) => {
                        if (isModifiedClick(e)) return;
                        e.preventDefault();
                        onOpenPerson(card.local_person_id!);
                      }}
                      className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-emerald-500/35 bg-emerald-950/40 px-3.5 py-1.5 text-xs font-medium text-emerald-300 transition-colors hover:bg-emerald-900/50"
                    >
                      <UserCheck className="h-3.5 w-3.5" />
                      Following
                    </a>
                  ) : (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleFollowCard(card, false)}
                      className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-[#E11D48] px-3.5 py-1.5 text-xs font-medium text-white shadow-md shadow-rose-950/35 transition-colors hover:bg-[#F43F5E] disabled:opacity-50"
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

                {/* Full-Width Showcase Portrait Stage */}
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
                  className="relative flex cursor-pointer items-center justify-center bg-[#08080A]"
                >
                  {card.thumbnail_url ? (
                    <img
                      src={card.thumbnail_url}
                      alt={card.display_name}
                      loading="lazy"
                      className="max-h-[72vh] w-full object-contain"
                    />
                  ) : (
                    <div className="flex h-72 w-full items-center justify-center bg-gradient-to-b from-[#17171D] to-[#08080A] font-editorial text-6xl text-[#D6B46C]/45">
                      {card.display_name.slice(0, 1).toUpperCase()}
                    </div>
                  )}
                </div>

                {/* Card Caption & Action Footer */}
                <div className="space-y-3 border-t border-zinc-800/75 px-5 py-3.5">
                  {(card.post_title || card.summary) && (
                    <p className="text-sm leading-relaxed text-zinc-300">
                      {card.post_title || card.summary}
                    </p>
                  )}

                  {card.aliases.length > 0 && (
                    <p className="text-xs text-zinc-500">
                      Aliases:{' '}
                      <span className="font-editorial italic text-zinc-300">
                        {card.aliases.slice(0, 5).join(', ')}
                      </span>
                    </p>
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
                    <button
                      type="button"
                      onClick={() => void handleOpenPreview(card)}
                      className="inline-flex items-center gap-1.5 font-medium text-zinc-300 transition-colors hover:text-[#E5C989]"
                    >
                      <Eye className="h-3.5 w-3.5" />
                      Quick Preview &amp; Sources
                    </button>

                    {card.url && (
                      <a
                        href={card.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-zinc-400 transition-colors hover:text-zinc-100"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                        View on {sourceBadgeLabel(card)}
                      </a>
                    )}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      ) : (
        /* Glossy Portrait Cover Grid */
        <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-5">
          {cards.map((card) => {
            const key = cardKey(card);
            const busy = Boolean(followingKeys[key]);
            const metaLine = formatCardMetaLine(card);
            return (
              <article
                key={key}
                className="group relative flex flex-col overflow-hidden rounded-xl border border-zinc-800/80 bg-[#111114] transition-all duration-300 hover:border-[#D6B46C]/55 hover:shadow-xl hover:shadow-black/50"
              >
                {/* 3:4 Glossy Cover Portrait Canvas */}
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
                  className="relative aspect-[3/4] w-full cursor-pointer overflow-hidden bg-[#08080A]"
                >
                  {card.thumbnail_url ? (
                    <img
                      src={card.thumbnail_url}
                      alt={card.display_name}
                      loading="lazy"
                      className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-[1.03]"
                    />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center bg-gradient-to-b from-[#17171D] to-[#08080A] font-editorial text-4xl text-[#D6B46C]/45">
                      {card.display_name.slice(0, 1).toUpperCase()}
                    </div>
                  )}

                  {/* Subtle Magazine Cover Inner Hairline */}
                  <div className="pointer-events-none absolute inset-2 rounded-lg border border-transparent transition-colors duration-300 group-hover:border-[#D6B46C]/35" />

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
                      className="pointer-events-auto inline-flex h-8 w-8 items-center justify-center rounded-lg border border-zinc-700/80 bg-[#08080A]/80 text-zinc-200 backdrop-blur-md transition-colors hover:border-[#D6B46C]/60 hover:text-white"
                    >
                      <Eye className="h-4 w-4" />
                    </button>
                  </div>

                  {/* Glossy bottom vignette */}
                  <div className="pointer-events-none absolute inset-x-0 bottom-0 h-36 bg-gradient-to-t from-[#0B0B0F] via-[#0B0B0F]/80 to-transparent" />

                  <div className="pointer-events-none absolute inset-x-4 bottom-3">
                    <div className="mb-1.5 h-px w-7 bg-[#D6B46C]/70" />
                    <h3 className="font-editorial truncate text-xl font-semibold text-white">
                      {card.display_name}
                    </h3>
                    {metaLine && (
                      <p className="mt-0.5 truncate font-mono text-[11px] text-zinc-300/90">
                        {metaLine}
                      </p>
                    )}
                    {card.summary && (
                      <p className="mt-0.5 truncate text-xs text-zinc-400">{card.summary}</p>
                    )}
                  </div>
                </div>

                {/* Card Footer Actions */}
                <div className="flex items-center justify-between gap-2 border-t border-zinc-800/75 px-4 py-3">
                  <button
                    type="button"
                    onClick={() => void handleOpenPreview(card)}
                    className="text-xs font-medium text-zinc-400 transition-colors hover:text-[#E5C989]"
                  >
                    Quick Preview
                  </button>

                  {card.is_followed && card.local_person_id ? (
                    <a
                      href={personHref(card.local_person_id)}
                      onClick={(e) => {
                        if (isModifiedClick(e)) return;
                        e.preventDefault();
                        onOpenPerson(card.local_person_id!);
                      }}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/35 bg-emerald-950/40 px-3 py-1.5 text-xs font-medium text-emerald-300 transition-colors hover:bg-emerald-900/50"
                    >
                      <UserCheck className="h-3.5 w-3.5" />
                      Following
                    </a>
                  ) : (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleFollowCard(card, false)}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-[#E11D48] px-3.5 py-1.5 text-xs font-medium text-white shadow-sm shadow-rose-950/35 transition-colors hover:bg-[#F43F5E] disabled:opacity-50"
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

      {/* Create / Edit Discover Board Modal */}
      <DiscoverBoardModal
        open={boardModalOpen}
        editingBoard={editingBoard}
        seedFilters={editingBoard ? undefined : filters}
        seedHideFollowed={hideFollowed}
        onClose={() => {
          setBoardModalOpen(false);
          setEditingBoard(null);
        }}
        onSave={handleSaveBoardModal}
      />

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
                        previewCard.age != null ? `Age ${previewCard.age}` : null,
                        previewProfile?.birthdate ? `Born ${previewProfile.birthdate}` : null,
                        previewCard.scene_count != null
                          ? `${previewCard.scene_count.toLocaleString()} scenes`
                          : null,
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
                        <p className="mt-1 text-xs text-zinc-300">
                          {(previewProfile?.aliases ?? previewCard.aliases).slice(0, 8).join(' · ')}
                        </p>
                      </div>
                    )}

                    {previewProfile && previewProfile.external_ids.length > 0 && (
                      <div>
                        <h4 className="font-mono text-[11px] uppercase tracking-wider text-zinc-500">
                          External IDs to Link
                        </h4>
                        <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 font-mono text-[11px] text-zinc-300">
                          {previewProfile.external_ids.map((ext) => (
                            <span key={`${ext.provider}:${ext.external_id}`}>
                              <span className="text-zinc-500">{ext.provider}:</span>{' '}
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
                    <a
                      href={personHref(
                        (previewProfile?.local_person_id ?? previewCard.local_person_id)!,
                      )}
                      onClick={(e) => {
                        if (isModifiedClick(e)) return;
                        e.preventDefault();
                        const pid = previewProfile?.local_person_id ?? previewCard.local_person_id;
                        setPreviewCard(null);
                        setPreviewProfile(null);
                        if (pid) onOpenPerson(pid);
                      }}
                      className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-medium text-white hover:bg-emerald-500"
                    >
                      <UserCheck className="h-4 w-4" />
                      Open Person Profile
                    </a>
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
