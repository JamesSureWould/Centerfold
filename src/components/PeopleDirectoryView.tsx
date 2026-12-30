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
    <div className="space-y-7">
      {/* Magazine Cover Roster Masthead */}
      <section className="space-y-4">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div>
            <p className="font-editorial text-xs italic tracking-wide text-[#D6B46C]">
              Centerfold Roster
            </p>
            <h1 className="font-editorial mt-0.5 text-3xl font-semibold tracking-tight text-white sm:text-4xl">
              People
            </h1>
            <p className="mt-1.5 text-sm text-zinc-400">
              Browse cover portraits, search by name or alias, and open any spread to view photos, clips, and Stash scenes.
            </p>
          </div>

          <div className="flex shrink-0 items-center gap-4">
            <span className="font-mono text-xs tabular-nums text-[#D6B46C]/90">
              {total.toLocaleString()} {total === 1 ? 'subject' : 'subjects'}
            </span>
            <button
              type="button"
              onClick={onAddSubject}
              className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg bg-rose-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-rose-500"
            >
              <Plus className="h-3.5 w-3.5" />
              Add Subject
            </button>
          </div>
        </div>
        <div className="cf-gold-rule h-px w-full" aria-hidden="true" />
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
            className="w-full rounded-lg border border-zinc-800 bg-[#111114] py-2 pr-4 pl-10 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-[#D6B46C] focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-1 rounded-lg border border-zinc-800/85 bg-[#111114] p-1">
            <button
              type="button"
              onClick={() => onFollowedOnlyChange(false)}
              className={`whitespace-nowrap rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
                !followedOnly
                  ? 'bg-[#1C1C23] text-[#F5E4BC] ring-1 ring-[#D6B46C]/35'
                  : 'text-zinc-400 hover:text-zinc-100'
              }`}
            >
              All People
            </button>
            <button
              type="button"
              onClick={() => onFollowedOnlyChange(true)}
              className={`whitespace-nowrap rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
                followedOnly
                  ? 'bg-[#1C1C23] text-[#F5E4BC] ring-1 ring-[#D6B46C]/35'
                  : 'text-zinc-400 hover:text-zinc-100'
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
            className="rounded-lg border border-zinc-800 bg-[#111114] px-3 py-2 text-xs text-zinc-200 focus:border-[#D6B46C] focus:outline-none"
          >
            <option value="name:asc">Sort: Name (A–Z)</option>
            <option value="name:desc">Sort: Name (Z–A)</option>
            <option value="media_count:desc">Sort: Most Media</option>
            <option value="updated_at:desc">Sort: Recently Updated</option>
          </select>
        </div>
      </section>

      {/* Glossy Magazine Cover Grid */}
      {loading ? (
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-5">
          {[1, 2, 3, 4, 5].map((n) => (
            <div
              key={n}
              className="aspect-[3/4] animate-pulse rounded-xl border border-zinc-800/80 bg-[#111114]"
            />
          ))}
        </div>
      ) : people.length === 0 ? (
        <div className="rounded-xl border border-zinc-800/90 bg-[#111114] px-8 py-16 text-center">
          <h2 className="font-editorial text-2xl font-semibold text-white">No matching subjects</h2>
          <p className="mx-auto mt-2 max-w-md text-sm text-zinc-400">
            {searchQuery || followedOnly
              ? 'Try clearing your search or switching back to All People.'
              : 'Run a library scan in Settings to auto-create subjects from /data/People/, or add one manually.'}
          </p>
        </div>
      ) : (
        <section className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-5">
          {people.map((person) => {
            const portraitSrc = person.avatar_thumb_url || person.preview_portrait_url || null;
            const hasPortrait = Boolean(portraitSrc && !brokenImages[person.id]);
            const href = personHref(person.id);
            const firstAlias = person.aliases.find(
              (a) => a.alias.toLowerCase() !== person.display_name.toLowerCase(),
            )?.alias;

            return (
              <article
                key={person.id}
                className="group relative overflow-hidden rounded-xl border border-zinc-800/85 bg-[#111114] transition-all duration-200 hover:border-[#D6B46C]/55 hover:shadow-[0_18px_36px_-16px_rgba(0,0,0,0.92)]"
              >
                <a
                  href={href}
                  onClick={(e) => {
                    if (isModifiedClick(e)) return;
                    e.preventDefault();
                    onSelectPerson(person.id);
                  }}
                  aria-label={`Open ${person.display_name} profile`}
                  className="absolute inset-0 z-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#D6B46C]"
                />
                <div className="relative aspect-[3/4] w-full overflow-hidden bg-[#060608]">
                  {hasPortrait && portraitSrc ? (
                    <img
                      src={portraitSrc}
                      alt={person.display_name}
                      loading="lazy"
                      referrerPolicy="no-referrer"
                      onError={() => setBrokenImages((prev) => ({ ...prev, [person.id]: true }))}
                      className="h-full w-full object-cover transition-transform duration-300 ease-out group-hover:scale-[1.04]"
                    />
                  ) : (
                    <div className="flex h-full w-full flex-col items-center justify-center bg-gradient-to-b from-[#1A1714] via-[#111114] to-[#08080A] p-6 text-center">
                      <span className="font-editorial text-6xl font-semibold text-[#D6B46C]/45">
                        {person.display_name.charAt(0)}
                      </span>
                      <span className="mt-2 font-mono text-[11px] text-zinc-500">
                        People/{person.display_name}/
                      </span>
                    </div>
                  )}

                  {/* Magazine Cover Inset Hairline Frame */}
                  <div
                    className="pointer-events-none absolute inset-2.5 rounded-lg border border-[#D6B46C]/15 transition-colors duration-200 group-hover:border-[#D6B46C]/45"
                    aria-hidden="true"
                  />

                  <div
                    className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#08080A] via-black/25 to-black/15"
                    aria-hidden="true"
                  />

                  {/* Top-Left Subtle Origin Eyebrow */}
                  {person.country && (
                    <span className="pointer-events-none absolute top-4 left-4 text-[11px] font-medium tracking-wide text-[#F5E4BC]/85 drop-shadow">
                      {person.country}
                    </span>
                  )}

                  {/* Top-Right Action Affordances */}
                  <div className="absolute top-3.5 right-3.5 z-20 flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void onToggleFollow(person);
                      }}
                      className={`inline-flex h-8 w-8 items-center justify-center rounded-full bg-black/70 backdrop-blur-xs transition-all ${
                        person.is_followed
                          ? 'text-[#E5C989] ring-1 ring-[#D6B46C]/45'
                          : 'text-zinc-300 opacity-0 hover:text-white group-hover:opacity-100 focus-visible:opacity-100'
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
                      className={`inline-flex h-8 w-8 items-center justify-center rounded-full bg-black/70 backdrop-blur-xs transition-all ${
                        person.is_favorite
                          ? 'text-rose-500 ring-1 ring-rose-500/45'
                          : 'text-zinc-300 opacity-0 hover:text-white group-hover:opacity-100 focus-visible:opacity-100'
                      }`}
                      aria-label={person.is_favorite ? `Unfavorite ${person.display_name}` : `Favorite ${person.display_name}`}
                    >
                      <Heart className={`h-4 w-4 ${person.is_favorite ? 'fill-current' : ''}`} />
                    </button>
                  </div>

                  {/* Magazine Cover Titleplate */}
                  <div className="pointer-events-none absolute inset-x-0 bottom-0 p-4">
                    <div className="mb-2 h-px w-8 bg-[#D6B46C]/60 transition-all duration-200 group-hover:w-14 group-hover:bg-[#E5C989]" />
                    <h2 className="font-editorial text-2xl font-semibold leading-tight tracking-tight text-white">
                      {person.display_name}
                    </h2>
                    {firstAlias && (
                      <p className="mt-0.5 truncate font-editorial text-xs italic text-zinc-300/80">
                        {firstAlias}
                      </p>
                    )}
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5 font-mono text-[11px] tabular-nums text-zinc-300">
                      <span className="text-[#E5C989]">
                        {person.media_counts.total} {person.media_counts.total === 1 ? 'item' : 'items'}
                      </span>
                      {person.media_counts.clips > 0 && (
                        <>
                          <span className="text-zinc-500" aria-hidden="true">
                            ·
                          </span>
                          <span>{person.media_counts.clips} clips</span>
                        </>
                      )}
                      {person.is_followed && (
                        <>
                          <span className="text-zinc-500" aria-hidden="true">
                            ·
                          </span>
                          <span className="font-sans font-medium text-rose-400">Following</span>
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
