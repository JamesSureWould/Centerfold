import React, { useState } from 'react';
import { ExternalLink, Heart, Plus, Trash2, X } from 'lucide-react';
import type { Person } from '../types/centerfold';

const EXTERNAL_PROVIDERS = [
  { value: 'instagram', label: 'Instagram' },
  { value: 'twitter', label: 'X / Twitter' },
  { value: 'tiktok', label: 'TikTok' },
  { value: 'reddit', label: 'Reddit' },
  { value: 'youtube', label: 'YouTube' },
  { value: 'redgifs', label: 'RedGifs' },
  { value: 'patreon', label: 'Patreon' },
  { value: 'onlyfans', label: 'OnlyFans' },
  { value: 'bluesky', label: 'Bluesky' },
  { value: 'threads', label: 'Threads' },
  { value: 'stashdb_id', label: 'StashDB ID' },
  { value: 'stash_id', label: 'Stash Local ID' },
  { value: 'whisparr_id', label: 'Whisparr ID' },
  { value: 'babepedia_slug', label: 'Babepedia Slug' },
  { value: 'tmdb_id', label: 'TMDB ID' },
];

function isSafeExternalUrl(url: string | null): boolean {
  if (!url) return false;
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:';
  } catch {
    return false;
  }
}

interface SubjectDrawerProps {
  person: Person | null;
  onClose: () => void;
  onToggleFavorite: (person: Person) => Promise<void>;
  onDeletePerson: (personId: number) => Promise<void>;
  onAddAlias: (personId: number, alias: string) => Promise<void>;
  onDeleteAlias: (personId: number, aliasId: number) => Promise<void>;
  onAddExternalId: (
    personId: number,
    payload: { provider: string; external_id: string; url?: string | null },
  ) => Promise<void>;
  onDeleteExternalId: (personId: number, externalIdRowId: number) => Promise<void>;
}

export function SubjectDrawer({
  person,
  onClose,
  onToggleFavorite,
  onDeletePerson,
  onAddAlias,
  onDeleteAlias,
  onAddExternalId,
  onDeleteExternalId,
}: SubjectDrawerProps) {
  const [aliasInput, setAliasInput] = useState('');
  const [extProvider, setExtProvider] = useState('stashdb_id');
  const [extIdInput, setExtIdInput] = useState('');
  const [extUrlInput, setExtUrlInput] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [imgError, setImgError] = useState(false);

  if (!person) return null;

  const handleAliasSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!aliasInput.trim()) return;
    setError(null);
    setBusy(true);
    try {
      await onAddAlias(person.id, aliasInput.trim());
      setAliasInput('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to add alias.');
    } finally {
      setBusy(false);
    }
  };

  const handleExternalIdSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!extIdInput.trim()) return;
    setError(null);
    setBusy(true);
    try {
      await onAddExternalId(person.id, {
        provider: extProvider,
        external_id: extIdInput.trim(),
        url: extUrlInput.trim() || null,
      });
      setExtIdInput('');
      setExtUrlInput('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to link external ID.');
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async () => {
    setBusy(true);
    try {
      await onDeletePerson(person.id);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete subject.');
    } finally {
      setBusy(false);
    }
  };

  const safeFolder = person.display_name.replace(/[<>:"/\\|?*]/g, ' ').trim() || 'Unknown';

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label={`${person.display_name} profile`}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="flex h-full w-full max-w-xl flex-col overflow-y-auto border-l border-zinc-800 bg-[#111114] text-zinc-100">
        {/* Drawer Header */}
        <div className="flex items-start justify-between gap-4 border-b border-zinc-800/80 px-6 py-5">
          <div className="min-w-0">
            <h2 className="font-editorial truncate text-2xl font-semibold tracking-tight text-white">
              {person.display_name}
            </h2>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-zinc-400">
              <span>{person.country || 'Origin unspecified'}</span>
              <span aria-hidden="true">·</span>
              <span className="font-mono tabular-nums">{person.slug}</span>
              {person.birthdate && (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="font-mono tabular-nums">{person.birthdate}</span>
                </>
              )}
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={() => void onToggleFavorite(person)}
              className={`inline-flex h-9 w-9 items-center justify-center rounded-lg border transition-colors ${
                person.is_favorite
                  ? 'border-rose-600/60 bg-rose-600/15 text-rose-400'
                  : 'border-zinc-800 text-zinc-400 hover:border-zinc-700 hover:text-zinc-200'
              }`}
              aria-label={person.is_favorite ? 'Remove from favorites' : 'Add to favorites'}
            >
              <Heart className={`h-4 w-4 ${person.is_favorite ? 'fill-current' : ''}`} />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-800 text-zinc-400 transition-colors hover:border-zinc-700 hover:text-zinc-100"
              aria-label="Close profile drawer"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="space-y-8 p-6">
          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
              {error}
            </div>
          )}

          {/* Portrait + Bio */}
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-[140px_1fr]">
            <div className="aspect-[3/4] overflow-hidden rounded-xl border border-zinc-800 bg-zinc-900">
              {(person.avatar_thumb_url || person.preview_portrait_url) && !imgError ? (
                <img
                  src={person.avatar_thumb_url || person.preview_portrait_url}
                  alt={person.display_name}
                  referrerPolicy="no-referrer"
                  onError={() => setImgError(true)}
                  className="h-full w-full object-cover"
                />
              ) : (
                <div className="flex h-full w-full flex-col items-center justify-center bg-gradient-to-b from-zinc-900 to-zinc-950 p-3 text-center">
                  <span className="font-editorial text-3xl text-zinc-500">
                    {person.display_name.charAt(0)}
                  </span>
                  <span className="mt-1 text-xs text-zinc-500">No cover cached</span>
                </div>
              )}
            </div>

            <div className="flex flex-col justify-between gap-4">
              <div>
                <h3 className="text-sm font-medium text-zinc-200">Profile Notes</h3>
                <p className="mt-2 text-sm leading-relaxed text-zinc-400">
                  {person.bio || 'No biographical notes recorded yet. Phase 4 metadata providers will populate this via MetadataProvider.get_profile().'}
                </p>
              </div>
              <div className="flex items-center gap-4 border-t border-zinc-800/80 pt-3 text-xs text-zinc-400">
                <span>
                  <strong className="font-mono tabular-nums text-zinc-200">{person.media_counts.photos}</strong> Photos
                </span>
                <span aria-hidden="true">·</span>
                <span>
                  <strong className="font-mono tabular-nums text-zinc-200">{person.media_counts.clips}</strong> Clips
                </span>
                <span aria-hidden="true">·</span>
                <span>
                  <strong className="font-mono tabular-nums text-zinc-200">{person.external_ids.length}</strong> External IDs
                </span>
              </div>
            </div>
          </div>

          {/* Strict /data Paths */}
          <section className="space-y-3 border-t border-zinc-800/80 pt-6">
            <h3 className="text-sm font-semibold text-zinc-100">Strict Library Paths</h3>
            <div className="space-y-2 rounded-xl border border-zinc-800 bg-[#0B0B0E] p-4 font-mono text-xs">
              <div className="flex flex-col gap-0.5">
                <span className="text-zinc-500">Matched Source</span>
                <span className="break-all text-zinc-200">/data/People/{safeFolder}/&lt;Source Name&gt;/</span>
              </div>
              <div className="flex flex-col gap-0.5 pt-1">
                <span className="text-zinc-500">Unknown Source Photos</span>
                <span className="break-all text-zinc-300">/data/People/{safeFolder}/_General/Photos/</span>
              </div>
              <div className="flex flex-col gap-0.5 pt-1">
                <span className="text-zinc-500">Unknown Source Videos &amp; GIFs</span>
                <span className="break-all text-zinc-300">/data/People/{safeFolder}/_General/Clips/</span>
              </div>
            </div>
          </section>

          {/* Aliases Table */}
          <section className="space-y-3 border-t border-zinc-800/80 pt-6">
            <div className="flex items-baseline justify-between">
              <h3 className="text-sm font-semibold text-zinc-100">Aliases</h3>
              <span className="font-mono text-xs tabular-nums text-zinc-500">
                person_aliases ({person.aliases.length})
              </span>
            </div>

            {person.aliases.length === 0 ? (
              <p className="text-sm text-zinc-500">No alternate names recorded.</p>
            ) : (
              <ul className="divide-y divide-zinc-800/70 border-y border-zinc-800/70">
                {person.aliases.map((item) => (
                  <li key={item.id} className="flex items-center justify-between py-2.5 text-sm">
                    <span className="text-zinc-200">{item.alias}</span>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void onDeleteAlias(person.id, item.id)}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-md text-zinc-500 transition-colors hover:bg-zinc-800 hover:text-rose-400"
                      aria-label={`Remove alias ${item.alias}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}

            <form onSubmit={handleAliasSubmit} className="flex gap-2 pt-1">
              <input
                type="text"
                value={aliasInput}
                onChange={(e) => setAliasInput(e.target.value)}
                placeholder="Add stage name or alias"
                className="min-w-0 flex-1 rounded-lg border border-zinc-800 bg-[#0B0B0E] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
              />
              <button
                type="submit"
                disabled={busy || !aliasInput.trim()}
                className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-700 bg-zinc-900 px-3.5 py-2 text-xs font-medium text-zinc-100 transition-colors hover:bg-zinc-800 disabled:opacity-40"
              >
                <Plus className="h-3.5 w-3.5" />
                Add Alias
              </button>
            </form>
          </section>

          {/* External IDs Table */}
          <section className="space-y-3 border-t border-zinc-800/80 pt-6">
            <div className="flex items-baseline justify-between">
              <h3 className="text-sm font-semibold text-zinc-100">External Identities</h3>
              <span className="font-mono text-xs tabular-nums text-zinc-500">
                person_external_ids ({person.external_ids.length})
              </span>
            </div>

            {person.external_ids.length === 0 ? (
              <p className="text-sm text-zinc-500">
                No external provider IDs linked yet. Link StashDB, TMDB, Whisparr, Babepedia, or social handles below.
              </p>
            ) : (
              <ul className="divide-y divide-zinc-800/70 border-y border-zinc-800/70">
                {person.external_ids.map((ext) => (
                  <li key={ext.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs text-zinc-400">{ext.provider}</span>
                        <span aria-hidden="true" className="text-zinc-600">/</span>
                        <span className="truncate font-mono text-xs text-zinc-100">{ext.external_id}</span>
                      </div>
                      {isSafeExternalUrl(ext.url) && (
                        <a
                          href={ext.url ?? undefined}
                          target="_blank"
                          rel="noreferrer"
                          className="mt-0.5 inline-flex items-center gap-1 text-xs text-zinc-500 hover:text-rose-400"
                        >
                          <span className="truncate">{ext.url}</span>
                          <ExternalLink className="h-3 w-3 shrink-0" />
                        </a>
                      )}
                    </div>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void onDeleteExternalId(person.id, ext.id)}
                      className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-zinc-500 transition-colors hover:bg-zinc-800 hover:text-rose-400"
                      aria-label={`Remove ${ext.provider}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            )}

            <form onSubmit={handleExternalIdSubmit} className="space-y-2 pt-1">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <select
                  value={extProvider}
                  onChange={(e) => setExtProvider(e.target.value)}
                  className="rounded-lg border border-zinc-800 bg-[#0B0B0E] px-3 py-2 text-sm text-zinc-100 focus:border-rose-600 focus:outline-none"
                >
                  {EXTERNAL_PROVIDERS.map((p) => (
                    <option key={p.value} value={p.value}>
                      {p.label} ({p.value})
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  value={extIdInput}
                  onChange={(e) => setExtIdInput(e.target.value)}
                  placeholder="External ID or handle"
                  className="rounded-lg border border-zinc-800 bg-[#0B0B0E] px-3 py-2 font-mono text-sm text-zinc-100 placeholder:font-sans placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
                />
              </div>
              <div className="flex gap-2">
                <input
                  type="url"
                  value={extUrlInput}
                  onChange={(e) => setExtUrlInput(e.target.value)}
                  placeholder="Optional profile URL (https://...)"
                  className="min-w-0 flex-1 rounded-lg border border-zinc-800 bg-[#0B0B0E] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={busy || !extIdInput.trim()}
                  className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-700 bg-zinc-900 px-3.5 py-2 text-xs font-medium text-zinc-100 transition-colors hover:bg-zinc-800 disabled:opacity-40"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Link ID
                </button>
              </div>
            </form>
          </section>

          {/* Danger Zone */}
          <section className="flex items-center justify-between border-t border-zinc-800/80 pt-6">
            <div className="text-xs text-zinc-500">
              Removing a subject cascades aliases and external IDs without deleting files on disk.
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleDelete()}
              className="ml-4 inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-rose-900/60 px-3.5 py-2 text-xs font-medium text-rose-400 transition-colors hover:bg-rose-950/60"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Delete Subject
            </button>
          </section>
        </div>
      </div>
    </div>
  );
}
