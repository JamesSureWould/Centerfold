import {
  ArrowDownWideNarrow,
  ArrowUpNarrowWide,
  ChevronLeft,
  ChevronRight,
  LayoutGrid,
  Rows3,
  Search,
  Shuffle,
} from 'lucide-react';
import type {
  MediaItem,
  MediaSortBy,
  MediaTypeFilter,
  MediaViewMode,
  SortDirection,
  TagCount,
} from '../types/centerfold';
import { MasonryGrid } from './MasonryGrid';
import { MediaCardFeed } from './MediaCardFeed';

export type FeedScope = 'all' | 'favorites' | 'artists' | 'unsorted';

interface FeedViewProps {
  mode: 'feed' | 'unsorted';
  items: MediaItem[];
  total: number;
  page: number;
  totalPages: number;
  loading: boolean;
  scope: FeedScope;
  mediaType: MediaTypeFilter;
  selectedTag: string;
  searchQuery: string;
  sortBy: MediaSortBy;
  sortDir: SortDirection;
  viewMode: MediaViewMode;
  tags: TagCount[];
  onScopeChange: (scope: FeedScope) => void;
  onMediaTypeChange: (mediaType: MediaTypeFilter) => void;
  onTagChange: (tag: string) => void;
  onSearchChange: (q: string) => void;
  onSortByChange: (sortBy: MediaSortBy) => void;
  onSortDirToggle: () => void;
  onReshuffle: () => void;
  onViewModeChange: (mode: MediaViewMode) => void;
  onPageChange: (page: number) => void;
  onOpenLightbox: (index: number) => void;
  onToggleFavorite: (item: MediaItem) => Promise<void>;
  onSelectPerson: (personId: number) => void;
}

export function FeedView({
  mode,
  items,
  total,
  page,
  totalPages,
  loading,
  scope,
  mediaType,
  selectedTag,
  searchQuery,
  sortBy,
  sortDir,
  viewMode,
  tags,
  onScopeChange,
  onMediaTypeChange,
  onTagChange,
  onSearchChange,
  onSortByChange,
  onSortDirToggle,
  onReshuffle,
  onViewModeChange,
  onPageChange,
  onOpenLightbox,
  onToggleFavorite,
  onSelectPerson,
}: FeedViewProps) {
  const isUnsorted = mode === 'unsorted';

  return (
    <div className="space-y-7">
      {/* Magazine Section Masthead */}
      <section className="space-y-4">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div>
            <p className="font-editorial text-xs italic tracking-wide text-[#D6B46C]">
              {isUnsorted ? 'Inbox Triage' : 'The Collection'}
            </p>
            <h1 className="font-editorial mt-0.5 text-3xl font-semibold tracking-tight text-white sm:text-4xl">
              {isUnsorted ? 'Unsorted Queue' : 'Media Feed'}
            </h1>
            <p className="mt-1.5 max-w-2xl text-sm text-zinc-400">
              {isUnsorted
                ? 'Unattributed files waiting in /data/_Unsorted/. Open any item to assign its Subject and Source.'
                : 'Browse high-res photography, looping clips, and videos across your archive.'}
            </p>
          </div>

          <div className="flex shrink-0 items-center gap-3">
            <span className="font-mono text-xs tabular-nums text-[#D6B46C]/90">
              {total.toLocaleString()} {total === 1 ? 'item' : 'items'}
            </span>
          </div>
        </div>
        <div className="cf-gold-rule h-px w-full" aria-hidden="true" />
      </section>

      {/* Filter, Sort & View Mode Toolbar */}
      <section className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
        <div className="flex flex-wrap items-center gap-2.5">
          {!isUnsorted && (
            <div className="flex items-center gap-1 rounded-lg border border-zinc-800/85 bg-[#111114] p-1">
              {(
                [
                  { id: 'all', label: 'All' },
                  { id: 'favorites', label: 'Favorites' },
                  { id: 'artists', label: 'Artists' },
                  { id: 'unsorted', label: 'Unsorted' },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => onScopeChange(tab.id)}
                  className={`whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                    scope === tab.id
                      ? 'bg-[#1C1C23] text-[#F5E4BC] ring-1 ring-[#D6B46C]/35'
                      : 'text-zinc-400 hover:text-zinc-100'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          )}

          <div className="flex items-center gap-1 rounded-lg border border-zinc-800/85 bg-[#111114] p-1">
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
                onClick={() => onMediaTypeChange(tab.id)}
                className={`whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                  mediaType === tab.id
                    ? 'bg-[#1C1C23] text-white ring-1 ring-zinc-700'
                    : 'text-zinc-400 hover:text-zinc-100'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {!isUnsorted && tags.length > 0 && (
            <select
              aria-label="Filter by tag"
              value={selectedTag}
              onChange={(e) => onTagChange(e.target.value)}
              className="rounded-lg border border-zinc-800 bg-[#111114] px-3 py-2 text-xs text-zinc-200 focus:border-[#D6B46C] focus:outline-none"
            >
              <option value="">All Tags</option>
              {tags.map((t) => (
                <option key={t.name} value={t.name}>
                  #{t.name} ({t.count})
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {/* Local Search Filter (mirrors top masthead search on mobile / narrow screens) */}
          <div className="relative min-w-[190px] flex-1 sm:flex-initial lg:hidden">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-zinc-500" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Filter filename, subject, source..."
              className="w-full rounded-lg border border-zinc-800 bg-[#111114] py-2 pr-3 pl-8 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-[#D6B46C] focus:outline-none"
            />
          </div>

          {/* Sort Controls */}
          <div className="flex items-center gap-1.5">
            <select
              aria-label="Sort media"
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
                className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-rose-500/50 bg-rose-600/15 px-3 py-2 text-xs font-medium text-rose-300 transition-colors hover:bg-rose-600/25"
              >
                <Shuffle className="h-3.5 w-3.5" />
                Reshuffle
              </button>
            ) : (
              <button
                type="button"
                onClick={onSortDirToggle}
                title={sortDir === 'desc' ? 'Showing newest first' : 'Showing oldest first'}
                className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-800 bg-[#111114] px-3 py-2 text-xs font-medium text-zinc-300 transition-colors hover:border-[#D6B46C]/45 hover:text-white"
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

          {/* Switchable Masonry Wall / Reddit-Style Card Feed */}
          <div
            className="flex items-center gap-1 rounded-lg border border-zinc-800/85 bg-[#111114] p-1"
            role="group"
            aria-label="Layout view"
          >
            <button
              type="button"
              onClick={() => onViewModeChange('masonry')}
              className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                viewMode === 'masonry'
                  ? 'bg-[#1C1C23] text-[#F5E4BC] ring-1 ring-[#D6B46C]/35'
                  : 'text-zinc-400 hover:text-zinc-100'
              }`}
              aria-pressed={viewMode === 'masonry'}
            >
              <LayoutGrid className="h-3.5 w-3.5" />
              Masonry
            </button>
            <button
              type="button"
              onClick={() => onViewModeChange('feed')}
              className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                viewMode === 'feed'
                  ? 'bg-[#1C1C23] text-[#F5E4BC] ring-1 ring-[#D6B46C]/35'
                  : 'text-zinc-400 hover:text-zinc-100'
              }`}
              aria-pressed={viewMode === 'feed'}
            >
              <Rows3 className="h-3.5 w-3.5" />
              Card Feed
            </button>
          </div>
        </div>
      </section>

      {/* Media Canvas: Masonry Wall or Reddit-Style Card Feed */}
      {loading ? (
        viewMode === 'feed' ? (
          <div className="mx-auto max-w-3xl space-y-6">
            {[1, 2, 3].map((n) => (
              <div
                key={n}
                className="aspect-[4/3] animate-pulse rounded-xl border border-zinc-800/80 bg-[#111114]"
              />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[1, 2, 3, 4].map((n) => (
              <div
                key={n}
                className="aspect-[3/4] animate-pulse rounded-xl border border-zinc-800/80 bg-[#111114]"
              />
            ))}
          </div>
        )
      ) : viewMode === 'feed' ? (
        <MediaCardFeed
          items={items}
          onOpenLightbox={onOpenLightbox}
          onToggleFavorite={onToggleFavorite}
          onSelectPerson={onSelectPerson}
          onSelectTag={!isUnsorted ? onTagChange : undefined}
          emptyTitle={isUnsorted ? 'Unsorted queue is clear' : 'No media matches these filters'}
          emptyMessage={
            isUnsorted
              ? 'All files under /data/_Unsorted/ have been triaged into subject folders.'
              : 'Try clearing your active tag, search, or media type filters, or run a library scan in Settings.'
          }
        />
      ) : (
        <MasonryGrid
          items={items}
          onOpenLightbox={onOpenLightbox}
          onToggleFavorite={onToggleFavorite}
          onSelectPerson={onSelectPerson}
          emptyTitle={isUnsorted ? 'Unsorted queue is clear' : 'No media matches these filters'}
          emptyMessage={
            isUnsorted
              ? 'All files under /data/_Unsorted/ have been triaged into subject folders.'
              : 'Try clearing your active tag, search, or media type filters, or run a library scan in Settings.'
          }
        />
      )}

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between border-t border-zinc-800/80 pt-6 text-xs text-zinc-400">
          <span className="font-mono tabular-nums">
            Page {page} of {totalPages} ({total.toLocaleString()} total)
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => onPageChange(page - 1)}
              className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 bg-[#111114] px-3 py-1.5 text-zinc-200 transition-colors hover:border-[#D6B46C]/45 hover:text-white disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Previous
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => onPageChange(page + 1)}
              className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 bg-[#111114] px-3 py-1.5 text-zinc-200 transition-colors hover:border-[#D6B46C]/45 hover:text-white disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
