import {
  ArrowDownWideNarrow,
  ArrowUpNarrowWide,
  ChevronLeft,
  ChevronRight,
  Search,
  Shuffle,
} from 'lucide-react';
import type {
  MediaItem,
  MediaSortBy,
  MediaTypeFilter,
  SortDirection,
  TagCount,
} from '../types/centerfold';
import { MasonryGrid } from './MasonryGrid';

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
  tags: TagCount[];
  onScopeChange: (scope: FeedScope) => void;
  onMediaTypeChange: (mediaType: MediaTypeFilter) => void;
  onTagChange: (tag: string) => void;
  onSearchChange: (q: string) => void;
  onSortByChange: (sortBy: MediaSortBy) => void;
  onSortDirToggle: () => void;
  onReshuffle: () => void;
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
  tags,
  onScopeChange,
  onMediaTypeChange,
  onTagChange,
  onSearchChange,
  onSortByChange,
  onSortDirToggle,
  onReshuffle,
  onPageChange,
  onOpenLightbox,
  onToggleFavorite,
  onSelectPerson,
}: FeedViewProps) {
  const isUnsorted = mode === 'unsorted';

  return (
    <div className="space-y-8">
      {/* Header */}
      <section className="flex flex-col justify-between gap-4 border-b border-zinc-800/80 pb-6 sm:flex-row sm:items-end">
        <div>
          <h1 className="font-editorial text-3xl font-semibold tracking-tight text-white sm:text-4xl">
            {isUnsorted ? 'Unsorted Triage' : 'Media Feed'}
          </h1>
          <p className="mt-1.5 text-sm text-zinc-400">
            {isUnsorted
              ? 'Unattributed files in /data/_Unsorted/. Open any item in the Lightbox to reassign its Subject and Source and move it cleanly into /data/People/.'
              : 'Browse cached thumbnails and looping video previews across your entire library. Click any tile for keyboard-driven Lightbox inspection.'}
          </p>
        </div>

        <span className="font-mono text-xs tabular-nums text-zinc-400">{total} items</span>
      </section>

      {/* Filter Toolbar */}
      <section className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
        <div className="flex flex-wrap items-center gap-3">
          {!isUnsorted && (
            <div className="flex items-center gap-1 rounded-lg border border-zinc-800/80 bg-[#121215] p-1">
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
                    scope === tab.id ? 'bg-zinc-800 text-white' : 'text-zinc-400 hover:text-zinc-200'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          )}

          <div className="flex items-center gap-1 rounded-lg border border-zinc-800/80 bg-[#121215] p-1">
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
                  mediaType === tab.id ? 'bg-zinc-800 text-white' : 'text-zinc-400 hover:text-zinc-200'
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
              className="rounded-lg border border-zinc-800 bg-[#121215] px-3 py-2 text-xs text-zinc-200 focus:border-rose-600 focus:outline-none"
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

        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-[220px] flex-1 sm:flex-initial">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-zinc-500" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Filter filename, subject, source..."
              className="w-full rounded-lg border border-zinc-800 bg-[#121215] py-2 pr-3 pl-9 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-rose-600 focus:outline-none"
            />
          </div>

          <div className="flex items-center gap-1.5">
            <select
              aria-label="Sort media"
              value={sortBy}
              onChange={(e) => onSortByChange(e.target.value as MediaSortBy)}
              className="rounded-lg border border-zinc-800 bg-[#121215] px-3 py-2 text-xs text-zinc-200 focus:border-rose-600 focus:outline-none"
            >
              <option value="date_added">Sort: Date Added</option>
              <option value="original_date">Sort: Original Date</option>
              <option value="random">Sort: Random</option>
            </select>

            {sortBy === 'random' ? (
              <button
                type="button"
                onClick={onReshuffle}
                className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-rose-600/60 bg-rose-600/15 px-3 py-2 text-xs font-medium text-rose-300 transition-colors hover:bg-rose-600/25"
              >
                <Shuffle className="h-3.5 w-3.5" />
                Reshuffle
              </button>
            ) : (
              <button
                type="button"
                onClick={onSortDirToggle}
                title={sortDir === 'desc' ? 'Showing newest first' : 'Showing oldest first'}
                className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-800 bg-[#121215] px-3 py-2 text-xs font-medium text-zinc-300 transition-colors hover:border-zinc-700 hover:text-white"
              >
                {sortDir === 'desc' ? (
                  <ArrowDownWideNarrow className="h-3.5 w-3.5 text-zinc-400" />
                ) : (
                  <ArrowUpNarrowWide className="h-3.5 w-3.5 text-zinc-400" />
                )}
                {sortDir === 'desc' ? 'Newest' : 'Oldest'}
              </button>
            )}
          </div>
        </div>
      </section>

      {/* Masonry Grid */}
      {loading ? (
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="aspect-[3/4] animate-pulse rounded-2xl border border-zinc-800 bg-[#121215]" />
          ))}
        </div>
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
            Page {page} of {totalPages} ({total} total)
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => onPageChange(page - 1)}
              className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 px-3 py-1.5 text-zinc-200 hover:bg-zinc-900 disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Previous
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => onPageChange(page + 1)}
              className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 px-3 py-1.5 text-zinc-200 hover:bg-zinc-900 disabled:opacity-40"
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
