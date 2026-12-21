import { useState } from 'react';
import { ChevronLeft, ChevronRight, Heart, Plus, Search, UserCheck, UserPlus } from 'lucide-react';
import { isModifiedClick, personHref } from '../lib/router';
import type { PeopleSortField, Person, SortDirection } from '../types/centerfold';

interface PeopleDirectoryViewProps {
  people: Person[];
  total: number;
  page: number;
  totalPages: number;
  loading: boolean;
  searchQuery: string;
  followedOnly: boolean;
  sortBy: PeopleSortField;
  sortDir: SortDirection;
  onSearchChange: (q: string) => void;
  onFollowedOnlyChange: (followedOnly: boolean) => void;
  onSortChange: (field: PeopleSortField, dir: SortDirection) => void;
  onPageChange: (page: number) => void;
  onSelectPerson: (personId: number) => void;
  onToggleFollow: (person: Person) => Promise<void>;
  onToggleFavorite: (person: Person) => Promise<void>;
  onAddSubject: () => void;
}

export function PeopleDirectoryView({
  people,
  total,
  page,
  totalPages,
  loading,
  searchQuery,
  followedOnly,
  sortBy,
  sortDir,
  onSearchChange,
  onFollowedOnlyChange,
  onSortChange,
  onPageChange,
  onSelectPerson,
  onToggleFollow,
  onToggleFavorite,
  onAddSubject,
}: PeopleDirectoryViewProps) {
  const [brokenImages, setBrokenImages] = useState<Record<number, boolean>>({});

  const sortKey = `${sortBy}:${sortDir}`;

  return (
    <div className="space-y-8">
      {/* Header */}
      <section className="flex flex-col justify-between gap-4 border-b border-zinc-800/80 pb-6 sm:flex-row sm:items-end">
        <div>
          <h1 className="font-editorial text-3xl font-semibold tracking-tight text-white sm:text-4xl">
            People
          </h1>
          <p className="mt-1.5 text-sm text-zinc-400">
            Search by primary name or alias, filter followed subjects, and open any profile to browse by source.
          </p>
        </div>

        <div className="flex items-center gap-4">
          <span className="font-mono text-xs tabular-nums text-zinc-400">{total} subjects</span>
          <button
            type="button"
            onClick={onAddSubject}
            className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg bg-rose-600 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-rose-500"
          >
            <Plus className="h-3.5 w-3.5" />
            Add Subject
          </button>
        </div>
      </section>

      {/* Search, Follow Filter & Sort Toolbar */}
      <section className="flex flex-col items-stretch justify-between gap-3 lg:flex-row lg:items-center">
        <div className="relative max-w-md flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-zinc-500" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search by name, alias, or external ID..."
            className="w-full rounded-lg border border-zinc-800 bg-[#121215] py-2.5 pr-4 pl-10 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-rose-600 focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1 rounded-lg border border-zinc-800/80 bg-[#121215] p-1">
            <button
              type="button"
              onClick={() => onFollowedOnlyChange(false)}
              className={`whitespace-nowrap rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
                !followedOnly ? 'bg-zinc-800 text-white' : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              All People
            </button>
            <button
              type="button"
              onClick={() => onFollowedOnlyChange(true)}
              className={`whitespace-nowrap rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
                followedOnly ? 'bg-zinc-800 text-white' : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              Followed
            </button>
          </div>

          <select
            aria-label="Sort people"
            value={sortKey}
            onChange={(e) => {
              const [field, dir] = e.target.value.split(':') as [PeopleSortField, SortDirection];
              onSortChange(field, dir);
            }}
            className="rounded-lg border border-zinc-800 bg-[#121215] px-3 py-2 text-xs text-zinc-200 focus:border-rose-600 focus:outline-none"
          >
            <option value="name:asc">Sort: Name (A–Z)</option>
            <option value="name:desc">Sort: Name (Z–A)</option>
            <option value="media_count:desc">Sort: Most Media</option>
            <option value="updated_at:desc">Sort: Recently Updated</option>
          </select>
        </div>
      </section>

      {/* Directory Grid */}
      {loading ? (
        <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((n) => (
            <div key={n} className="aspect-[3/4] animate-pulse rounded-2xl border border-zinc-800 bg-[#121215]" />
          ))}
        </div>
      ) : people.length === 0 ? (
        <div className="rounded-2xl border border-zinc-800 bg-[#121215] px-8 py-16 text-center">
          <h2 className="font-editorial text-2xl font-semibold text-white">No matching subjects</h2>
          <p className="mx-auto mt-2 max-w-md text-sm text-zinc-400">
            {searchQuery || followedOnly
              ? 'Try clearing your search or switching back to All People.'
              : 'Run a library scan in Settings to auto-create subjects from /data/People/, or add one manually.'}
          </p>
        </div>
      ) : (
        <section className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {people.map((person) => {
            const portraitSrc = person.avatar_thumb_url || person.preview_portrait_url || null;
            const hasPortrait = Boolean(portraitSrc && !brokenImages[person.id]);

            const href = personHref(person.id);

            return (
              <article
                key={person.id}
                className="group relative overflow-hidden rounded-2xl border border-zinc-800/90 bg-[#121215] transition-colors hover:border-zinc-700"
              >
                <a
                  href={href}
                  onClick={(e) => {
                    if (isModifiedClick(e)) return;
                    e.preventDefault();
                    onSelectPerson(person.id);
                  }}
                  aria-label={`Open ${person.display_name} profile`}
                  className="absolute inset-0 z-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-rose-500"
                />
                <div className="relative aspect-[3/4] w-full overflow-hidden bg-zinc-900">
                  {hasPortrait && portraitSrc ? (
                    <img
                      src={portraitSrc}
                      alt={person.display_name}
                      loading="lazy"
                      referrerPolicy="no-referrer"
                      onError={() => setBrokenImages((prev) => ({ ...prev, [person.id]: true }))}
                      className="h-full w-full object-cover transition-transform duration-200 ease-out group-hover:scale-[1.03]"
                    />
                  ) : (
                    <div className="flex h-full w-full flex-col items-center justify-center bg-gradient-to-b from-zinc-900 to-[#0B0B0E] p-6 text-center">
                      <span className="font-editorial text-5xl text-zinc-600">
                        {person.display_name.charAt(0)}
                      </span>
                      <span className="mt-2 font-mono text-xs text-zinc-500">
                        People/{person.display_name}/
                      </span>
                    </div>
                  )}

                  <div
                    className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/85 via-black/25 to-transparent"
                    aria-hidden="true"
                  />

                  {/* Top Action Affordances */}
                  <div className="absolute top-3 right-3 z-20 flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void onToggleFollow(person);
                      }}
                      className={`inline-flex h-8 w-8 items-center justify-center rounded-full bg-black/65 backdrop-blur-xs transition-colors ${
                        person.is_followed
                          ? 'text-rose-400'
                          : 'text-zinc-300 opacity-0 hover:text-white group-hover:opacity-100'
                      }`}
                      aria-label={person.is_followed ? `Unfollow ${person.display_name}` : `Follow ${person.display_name}`}
                      title={person.is_followed ? 'Following' : 'Follow'}
                    >
                      {person.is_followed ? <UserCheck className="h-4 w-4" /> : <UserPlus className="h-4 w-4" />}
                    </button>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void onToggleFavorite(person);
                      }}
                      className={`inline-flex h-8 w-8 items-center justify-center rounded-full bg-black/65 backdrop-blur-xs transition-colors ${
                        person.is_favorite
                          ? 'text-rose-500'
                          : 'text-zinc-300 opacity-0 hover:text-white group-hover:opacity-100'
                      }`}
                      aria-label={person.is_favorite ? `Unfavorite ${person.display_name}` : `Favorite ${person.display_name}`}
                    >
                      <Heart className={`h-4 w-4 ${person.is_favorite ? 'fill-current' : ''}`} />
                    </button>
                  </div>

                  {/* Clean Unboxed Footer */}
                  <div className="pointer-events-none absolute inset-x-0 bottom-0 p-5">
                    <h2 className="font-editorial text-xl font-semibold tracking-tight text-white">
                      {person.display_name}
                    </h2>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-zinc-300">
                      <span className="tabular-nums">
                        {person.media_counts.total} {person.media_counts.total === 1 ? 'item' : 'items'}
                      </span>
                      <span aria-hidden="true">·</span>
                      <span>{person.country || 'Archive'}</span>
                      {person.is_followed && (
                        <>
                          <span aria-hidden="true">·</span>
                          <span className="text-rose-400">Followed</span>
                        </>
                      )}
                    </div>
                  </div>
                </div>
              </article>
            );
          })}
        </section>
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
