import React, { useMemo, useState } from 'react';
import {
  ArrowUpRight,
  Film,
  Plus,
  RefreshCw,
  Search,
  Tag,
  Trash2,
  Users,
  X,
} from 'lucide-react';
import { isModifiedClick, personHref } from '../lib/router';
import type {
  HubTag,
  HubTagCreatePayload,
  MediaItem,
  TagDetailResponse,
  TagsSyncResponse,
  TagSyncSource,
} from '../types/centerfold';

interface TagsViewProps {
  tags: HubTag[];
  loading: boolean;
  stashConfigured: boolean;
  onSyncTags: (sources: TagSyncSource[]) => Promise<TagsSyncResponse>;
  onCreateTag: (payload: HubTagCreatePayload) => Promise<HubTag>;
  onDeleteTag: (tagId: number) => Promise<void>;
  onLoadTagDetail: (slug: string) => Promise<TagDetailResponse>;
  onOpenTagInFeed: (tagName: string) => void;
  onOpenPerson: (personId: number) => void;
  onOpenLightbox: (items: MediaItem[], index: number) => void;
  onOpenIntegrationsSettings: () => void;
}

type TagSourceFilter = 'all' | 'local' | 'stash' | 'sidecar' | 'babepedia' | 'stashdb';
type TagSortBy = 'count' | 'name' | 'stash_scenes';

function formatSourceLabel(source: string): string {
  switch (source) {
    case 'stash':
      return 'Stash';
    case 'sidecar':
      return 'Sidecar';
    case 'babepedia':
      return 'Babepedia';
    case 'stashdb':
      return 'StashDB';
    default:
      return 'Local';
  }
}

export function TagsView({
  tags,
  loading,
  stashConfigured,
  onSyncTags,
  onCreateTag,
  onDeleteTag,
  onLoadTagDetail,
  onOpenTagInFeed,
  onOpenPerson,
  onOpenLightbox,
  onOpenIntegrationsSettings,
}: TagsViewProps) {
  const [sourceFilter, setSourceFilter] = useState<TagSourceFilter>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [sortBy, setSortBy] = useState<TagSortBy>('count');
  const [syncing, setSyncing] = useState(false);
  const [syncSummary, setSyncSummary] = useState<TagsSyncResponse | null>(null);
  const [syncError, setSyncError] = useState<string | null>(null);

  const [selectedSlug, setSelectedSlug] = useState<string | null>(null);
  const [detail, setDetail] = useState<TagDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [newName, setNewName] = useState('');
  const [newCategory, setNewCategory] = useState('');
  const [newAliases, setNewAliases] = useState('');
  const [newDescription, setNewDescription] = useState('');
  const [createError, setCreateError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const sourceCounts = useMemo(() => {
    const counts: Record<TagSourceFilter, number> = {
      all: tags.length,
      local: 0,
      stash: 0,
      sidecar: 0,
      babepedia: 0,
      stashdb: 0,
    };
    for (const t of tags) {
      const key = (t.source || 'local') as TagSourceFilter;
      if (key in counts) counts[key] += 1;
      else counts.local += 1;
    }
    return counts;
  }, [tags]);

  const filteredTags = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const list = tags.filter((t) => {
      if (sourceFilter !== 'all' && t.source !== sourceFilter) return false;
      if (!q) return true;
      return (
        t.name.toLowerCase().includes(q) ||
        t.description.toLowerCase().includes(q) ||
        (t.category ?? '').toLowerCase().includes(q) ||
        t.aliases.some((a) => a.toLowerCase().includes(q))
      );
    });

    return [...list].sort((a, b) => {
      if (sortBy === 'name') return a.name.localeCompare(b.name);
      if (sortBy === 'stash_scenes') {
        return (
          b.external_scene_count - a.external_scene_count ||
          b.local_media_count - a.local_media_count ||
          a.name.localeCompare(b.name)
        );
      }
      const scoreA = a.local_media_count * 3 + a.local_people_count * 2 + a.external_scene_count;
      const scoreB = b.local_media_count * 3 + b.local_people_count * 2 + b.external_scene_count;
      return scoreB - scoreA || a.name.localeCompare(b.name);
    });
  }, [tags, sourceFilter, searchQuery, sortBy]);

  const handleSync = async (sources: TagSyncSource[]) => {
    setSyncing(true);
    setSyncError(null);
    try {
      const res = await onSyncTags(sources);
      setSyncSummary(res);
      if (selectedSlug) {
        const refreshed = await onLoadTagDetail(selectedSlug).catch(() => null);
        if (refreshed) setDetail(refreshed);
      }
    } catch (err) {
      setSyncError(err instanceof Error ? err.message : 'Unable to sync tags.');
    } finally {
      setSyncing(false);
    }
  };

  const handleSelectTag = async (tag: HubTag) => {
    setSelectedSlug(tag.slug);
    setConfirmDeleteId(null);
    setDetailLoading(true);
    try {
      const loaded = await onLoadTagDetail(tag.slug);
      setDetail(loaded);
    } catch {
      setDetail(null);
    } finally {
      setDetailLoading(false);
    }
  };

  const handleDelete = async (tagId: number) => {
    await onDeleteTag(tagId);
    setConfirmDeleteId(null);
    if (detail?.tag.id === tagId) {
      setSelectedSlug(null);
      setDetail(null);
    }
  };

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreateError(null);
    const cleanName = newName.trim();
    if (!cleanName) {
      setCreateError('Tag name is required.');
      return;
    }

    const aliases = newAliases
      .split(',')
      .map((a) => a.trim())
      .filter(Boolean);

    setCreating(true);
    try {
      const created = await onCreateTag({
        name: cleanName,
        category: newCategory.trim() || null,
        aliases,
        description: newDescription.trim(),
      });
      setNewName('');
      setNewCategory('');
      setNewAliases('');
      setNewDescription('');
      setCreateOpen(false);
      await handleSelectTag(created);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : 'Unable to create tag.');
    } finally {
      setCreating(false);
    }
  };

  return (
    <section className="space-y-8">
      {/* Editorial Header */}
      <header className="space-y-4">
        <div className="flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-[#D6B46C]">
              Index &amp; Taxonomy
            </p>
            <h1 className="font-editorial mt-1 text-3xl font-semibold tracking-tight text-white sm:text-4xl">
              Tags
            </h1>
            <p className="mt-1.5 text-sm text-zinc-400">
              Unified taxonomy pulling from{' '}
              <button
                type="button"
                onClick={onOpenIntegrationsSettings}
                className="text-zinc-200 underline decoration-[#D6B46C]/50 underline-offset-4 hover:text-[#E5C989]"
              >
                Stash
              </button>
              , gallery-dl/yt-dlp sidecars, subject metadata profiles, StashDB, and local media tags.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={syncing}
              onClick={() => void handleSync(['stash'])}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-[#111114] px-3 py-2 text-xs font-medium text-zinc-300 transition-colors hover:border-[#D6B46C]/50 hover:text-white disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
              <span>Sync Stash</span>
            </button>

            <button
              type="button"
              disabled={syncing}
              onClick={() => void handleSync(['sidecar'])}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-[#111114] px-3 py-2 text-xs font-medium text-zinc-300 transition-colors hover:border-[#D6B46C]/50 hover:text-white disabled:opacity-50"
            >
              <span>Extract Sidecars</span>
            </button>

            <button
              type="button"
              disabled={syncing}
              onClick={() => void handleSync(['all'])}
              className="inline-flex items-center gap-2 rounded-lg bg-[#E11D48] px-4 py-2 text-xs font-medium text-white shadow-md shadow-rose-950/35 transition-colors hover:bg-[#F43F5E] disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
              <span>{syncing ? 'Syncing...' : 'Sync All Sources'}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setCreateError(null);
                setCreateOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-[#17171D] px-3 py-2 text-xs font-medium text-zinc-200 transition-colors hover:border-[#D6B46C]/60 hover:text-white"
            >
              <Plus className="h-3.5 w-3.5 text-[#D6B46C]" />
              <span>New Tag</span>
            </button>
          </div>
        </div>
        <div className="cf-gold-rule" />
      </header>

      {/* Sync summary / warnings */}
      {syncError && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 px-4 py-2.5 text-xs text-rose-200">
          {syncError}
        </div>
      )}

      {syncSummary && (
        <div className="rounded-xl border border-zinc-800/80 bg-[#121215] px-5 py-3.5 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-mono tabular-nums text-zinc-200">
              Sync complete · {syncSummary.total_imported} imported · {syncSummary.total_updated}{' '}
              updated · {syncSummary.total_links_added} links added
            </span>
            <button
              type="button"
              onClick={() => setSyncSummary(null)}
              className="text-zinc-500 hover:text-zinc-300"
            >
              Dismiss
            </button>
          </div>
          <div className="space-y-1 text-xs text-zinc-400">
            {syncSummary.results.map((r) => (
              <div key={r.source} className="flex flex-wrap items-center gap-2">
                <span className={`font-mono uppercase ${r.ok ? 'text-emerald-400' : 'text-amber-300'}`}>
                  {r.source}
                </span>
                <span className="text-zinc-700">·</span>
                <span>{r.message}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {!stashConfigured && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-zinc-800/70 bg-[#121215]/70 px-4 py-2.5 text-xs text-zinc-400">
          <span>
            Connect Stash in Settings to import your full Stash tag catalog and automatically link performer tags.
          </span>
          <button
            type="button"
            onClick={onOpenIntegrationsSettings}
            className="font-medium text-zinc-200 underline decoration-zinc-700 underline-offset-4 hover:decoration-rose-500"
          >
            Configure Stash
          </button>
        </div>
      )}

      {/* Source filter tabs + Search & Sort */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-1 rounded-lg border border-zinc-800/80 bg-[#121215] p-1">
          {(
            [
              { id: 'all', label: `All (${sourceCounts.all})` },
              { id: 'local', label: `Local (${sourceCounts.local})` },
              { id: 'stash', label: `Stash (${sourceCounts.stash})` },
              { id: 'sidecar', label: `Sidecars (${sourceCounts.sidecar})` },
              { id: 'babepedia', label: `Babepedia (${sourceCounts.babepedia})` },
              { id: 'stashdb', label: `StashDB (${sourceCounts.stashdb})` },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setSourceFilter(tab.id)}
              className={`whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                sourceFilter === tab.id
                  ? 'bg-zinc-800 text-white'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative flex-1 sm:w-64 sm:flex-none">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-500" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter tags or aliases..."
              className="w-full rounded-lg border border-zinc-800 bg-[#121215] py-2 pl-9 pr-3 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-zinc-600 focus:outline-none"
            />
          </div>

          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as TagSortBy)}
            className="rounded-lg border border-zinc-800 bg-[#121215] px-3 py-2 text-xs text-zinc-200 focus:border-zinc-600 focus:outline-none"
          >
            <option value="count">Most Used</option>
            <option value="stash_scenes">Stash Scenes</option>
            <option value="name">Alphabetical</option>
          </select>
        </div>
      </div>

      {/* Master-detail layout */}
      <div className={`grid grid-cols-1 gap-6 ${selectedSlug ? 'xl:grid-cols-12' : ''}`}>
        <div className={selectedSlug ? 'xl:col-span-7' : ''}>
          {loading && tags.length === 0 ? (
            <div className="rounded-xl border border-zinc-800/80 bg-[#121215] px-6 py-16 text-center text-sm text-zinc-500">
              Loading tag index...
            </div>
          ) : filteredTags.length === 0 ? (
            <div className="rounded-xl border border-dashed border-zinc-800 bg-[#121215]/50 px-8 py-16 text-center">
              <Tag className="mx-auto h-7 w-7 text-zinc-600" />
              <h2 className="mt-4 font-editorial text-2xl font-medium text-zinc-200">
                No tags match this view
              </h2>
              <p className="mx-auto mt-2 max-w-md text-sm text-zinc-500">
                Sync from Stash, extract sidecar hashtags from your downloaded media, or create a tag manually.
              </p>
              <button
                type="button"
                disabled={syncing}
                onClick={() => void handleSync(['all'])}
                className="mt-6 inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white hover:bg-rose-500"
              >
                <RefreshCw className="h-4 w-4" />
                <span>Sync All Sources</span>
              </button>
            </div>
          ) : (
            <div
              className={`grid grid-cols-1 gap-3.5 ${
                selectedSlug ? 'sm:grid-cols-2' : 'sm:grid-cols-2 lg:grid-cols-3'
              }`}
            >
              {filteredTags.map((tag) => {
                const isSelected = selectedSlug === tag.slug;
                return (
                  <button
                    key={tag.id}
                    type="button"
                    onClick={() => void handleSelectTag(tag)}
                    className={`flex flex-col justify-between rounded-xl border p-4 text-left transition-colors ${
                      isSelected
                        ? 'border-zinc-500 bg-zinc-900/90'
                        : 'border-zinc-800/80 bg-[#121215] hover:border-zinc-700'
                    }`}
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-baseline justify-between gap-2">
                        <span className="truncate text-sm font-medium text-white">
                          {tag.name}
                        </span>
                        <span className="shrink-0 font-mono text-[11px] text-zinc-500">
                          {formatSourceLabel(tag.source)}
                        </span>
                      </div>

                      {(tag.category || tag.aliases.length > 0) && (
                        <div className="truncate text-xs text-zinc-500">
                          {tag.category ? `${tag.category}` : ''}
                          {tag.category && tag.aliases.length > 0 ? ' · ' : ''}
                          {tag.aliases.length > 0 ? `aka ${tag.aliases.slice(0, 3).join(', ')}` : ''}
                        </div>
                      )}

                      {tag.description && (
                        <p className="line-clamp-2 text-xs leading-relaxed text-zinc-400">
                          {tag.description}
                        </p>
                      )}
                    </div>

                    <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-0.5 border-t border-zinc-800/70 pt-2.5 font-mono text-[11px] tabular-nums text-zinc-400">
                      <span>{tag.local_media_count} files</span>
                      <span className="text-zinc-700">·</span>
                      <span>{tag.local_people_count} subjects</span>
                      {tag.external_scene_count > 0 && (
                        <>
                          <span className="text-zinc-700">·</span>
                          <span className="text-zinc-300">
                            {tag.external_scene_count} Stash scenes
                          </span>
                        </>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Selected Tag Detail Panel */}
        {selectedSlug && (
          <aside className="xl:col-span-5">
            <div className="sticky top-6 rounded-xl border border-zinc-800 bg-[#121215] p-5 space-y-5">
              {detailLoading || !detail ? (
                <div className="py-12 text-center text-xs text-zinc-500">
                  Loading tag details...
                </div>
              ) : (
                <>
                  <div className="flex items-start justify-between gap-3 border-b border-zinc-800/80 pb-4">
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-x-2 text-xs font-mono text-zinc-500">
                        <span>{formatSourceLabel(detail.tag.source)}</span>
                        {detail.tag.category && (
                          <>
                            <span className="text-zinc-700">·</span>
                            <span>{detail.tag.category}</span>
                          </>
                        )}
                      </div>
                      <h2 className="font-editorial text-2xl font-medium text-white">
                        {detail.tag.name}
                      </h2>
                      {detail.tag.aliases.length > 0 && (
                        <div className="text-xs text-zinc-500">
                          Aliases: {detail.tag.aliases.join(', ')}
                        </div>
                      )}
                      {detail.tag.description && (
                        <p className="pt-1 text-xs leading-relaxed text-zinc-400">
                          {detail.tag.description}
                        </p>
                      )}
                    </div>

                    <button
                      type="button"
                      onClick={() => {
                        setSelectedSlug(null);
                        setDetail(null);
                      }}
                      className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-zinc-800 text-zinc-400 hover:bg-zinc-900 hover:text-white"
                      aria-label="Close tag details"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>

                  {/* Quick stats + actions */}
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="font-mono text-xs tabular-nums text-zinc-400">
                      {detail.media_total} local files · {detail.people.length} subjects
                      {detail.tag.external_scene_count > 0
                        ? ` · ${detail.tag.external_scene_count} Stash scenes`
                        : ''}
                    </div>

                    <div className="flex items-center gap-2">
                      {detail.media_total > 0 && (
                        <button
                          type="button"
                          onClick={() => onOpenTagInFeed(detail.tag.name)}
                          className="inline-flex items-center gap-1 rounded-md border border-zinc-700 px-2.5 py-1 text-xs font-medium text-zinc-200 hover:border-zinc-500 hover:text-white"
                        >
                          <span>Open in Feed</span>
                          <ArrowUpRight className="h-3.5 w-3.5" />
                        </button>
                      )}

                      {confirmDeleteId === detail.tag.id ? (
                        <div className="flex items-center gap-1.5 rounded-md border border-rose-500/40 bg-rose-950/30 px-2 py-1 text-xs">
                          <button
                            type="button"
                            onClick={() => void handleDelete(detail.tag.id)}
                            className="font-medium text-rose-300 hover:text-rose-200"
                          >
                            Delete
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(null)}
                            className="text-zinc-400 hover:text-zinc-200"
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(detail.tag.id)}
                          className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-zinc-800 text-zinc-500 hover:border-rose-500/40 hover:text-rose-300"
                          aria-label={`Delete tag ${detail.tag.name}`}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Linked People */}
                  <div className="space-y-2.5">
                    <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-zinc-400">
                      <Users className="h-3.5 w-3.5 text-zinc-500" />
                      <span>Linked Subjects ({detail.people.length})</span>
                    </div>

                    {detail.people.length === 0 ? (
                      <div className="text-xs text-zinc-500">
                        No library subjects linked to this tag yet.
                      </div>
                    ) : (
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        {detail.people.map((person) => (
                          <a
                            key={person.id}
                            href={personHref(person.id)}
                            onClick={(e) => {
                              if (isModifiedClick(e)) return;
                              e.preventDefault();
                              onOpenPerson(person.id);
                            }}
                            className="flex items-center gap-3 rounded-lg border border-zinc-800/80 bg-[#09090B] p-2 text-left transition-colors hover:border-zinc-700"
                          >
                            <div className="h-10 w-8 shrink-0 overflow-hidden rounded bg-zinc-900">
                              {person.avatar_thumb_url || person.preview_portrait_url ? (
                                <img
                                  src={person.avatar_thumb_url || person.preview_portrait_url}
                                  alt={person.display_name}
                                  className="h-full w-full object-cover"
                                />
                              ) : (
                                <div className="flex h-full w-full items-center justify-center font-editorial text-xs text-zinc-600">
                                  {person.display_name.slice(0, 1)}
                                </div>
                              )}
                            </div>
                            <div className="min-w-0">
                              <div className="truncate text-xs font-medium text-zinc-100">
                                {person.display_name}
                              </div>
                              <div className="font-mono text-[11px] tabular-nums text-zinc-500">
                                {person.media_counts.total} files
                              </div>
                            </div>
                          </a>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Tagged Local Media */}
                  <div className="space-y-2.5">
                    <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-zinc-400">
                      <Film className="h-3.5 w-3.5 text-zinc-500" />
                      <span>Local Media ({detail.media_total})</span>
                    </div>

                    {detail.media.length === 0 ? (
                      <div className="text-xs text-zinc-500">
                        No local media files carry this tag yet.
                      </div>
                    ) : (
                      <div className="grid grid-cols-3 gap-2">
                        {detail.media.slice(0, 12).map((item, idx) => (
                          <button
                            key={item.id}
                            type="button"
                            onClick={() => onOpenLightbox(detail.media, idx)}
                            className="group relative aspect-[3/4] overflow-hidden rounded-lg bg-zinc-900"
                          >
                            <img
                              src={item.thumb_url || item.stream_url}
                              alt={item.filename}
                              loading="lazy"
                              className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.03]"
                            />
                            <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/80 to-transparent px-2 py-1.5 opacity-0 transition-opacity group-hover:opacity-100">
                              <div className="truncate text-[10px] text-zinc-200">
                                {item.person_name || item.filename}
                              </div>
                            </div>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </>
              )}
            </div>
          </aside>
        )}
      </div>

      {/* Create Local Tag Modal */}
      {createOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 px-4 py-6 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="create-tag-modal-title"
        >
          <div className="w-full max-w-md overflow-hidden rounded-xl border border-zinc-800 bg-[#121215] shadow-2xl">
            <div className="flex items-center justify-between border-b border-zinc-800 px-6 py-4">
              <h3
                id="create-tag-modal-title"
                className="font-editorial text-2xl font-medium text-white"
              >
                New Tag
              </h3>
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-zinc-800 text-zinc-400 hover:bg-zinc-900 hover:text-white"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleCreateSubmit} className="space-y-4 px-6 py-5">
              <div>
                <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                  Tag Name
                </label>
                <input
                  type="text"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  placeholder="e.g. Medium Format"
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                    Category (Optional)
                  </label>
                  <input
                    type="text"
                    value={newCategory}
                    onChange={(e) => setNewCategory(e.target.value)}
                    placeholder="e.g. Style"
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                  />
                </div>

                <div>
                  <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                    Aliases (comma-separated)
                  </label>
                  <input
                    type="text"
                    value={newAliases}
                    onChange={(e) => setNewAliases(e.target.value)}
                    placeholder="120mm, Hasselblad"
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                  Description (Optional)
                </label>
                <textarea
                  rows={2}
                  value={newDescription}
                  onChange={(e) => setNewDescription(e.target.value)}
                  placeholder="Short description for this tag..."
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                />
              </div>

              {createError && (
                <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 px-3.5 py-2 text-xs text-rose-200">
                  {createError}
                </div>
              )}

              <div className="flex items-center justify-end gap-3 border-t border-zinc-800 pt-4">
                <button
                  type="button"
                  onClick={() => setCreateOpen(false)}
                  className="rounded-lg border border-zinc-800 px-4 py-2 text-sm text-zinc-300 hover:bg-zinc-900"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creating}
                  className="rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white hover:bg-rose-500 disabled:opacity-50"
                >
                  {creating ? 'Creating...' : 'Create Tag'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </section>
  );
}
