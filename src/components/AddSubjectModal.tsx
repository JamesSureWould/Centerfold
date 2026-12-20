import React, { useState } from 'react';
import { X } from 'lucide-react';

interface AddSubjectModalProps {
  open: boolean;
  onClose: () => void;
  onCreate: (payload: {
    display_name: string;
    country: string | null;
    bio: string;
    aliases: string[];
    external_ids: Array<{ provider: string; external_id: string; url?: string | null }>;
  }) => Promise<void>;
}

export function AddSubjectModal({ open, onClose, onCreate }: AddSubjectModalProps) {
  const [displayName, setDisplayName] = useState('');
  const [country, setCountry] = useState('');
  const [bio, setBio] = useState('');
  const [aliasesRaw, setAliasesRaw] = useState('');
  const [extProvider, setExtProvider] = useState('instagram');
  const [extValue, setExtValue] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!displayName.trim()) {
      setError('Display name is required.');
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      const aliases = aliasesRaw
        .split(',')
        .map((a) => a.trim())
        .filter(Boolean);
      const externalIds = extValue.trim()
        ? [{ provider: extProvider, external_id: extValue.trim(), url: null }]
        : [];

      await onCreate({
        display_name: displayName.trim(),
        country: country.trim() || null,
        bio: bio.trim(),
        aliases,
        external_ids: externalIds,
      });

      setDisplayName('');
      setCountry('');
      setBio('');
      setAliasesRaw('');
      setExtValue('');
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create subject.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label="Add new subject"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-lg rounded-2xl border border-zinc-800 bg-[#121215] p-6 text-zinc-100">
        <div className="flex items-center justify-between border-b border-zinc-800/80 pb-4">
          <h2 className="font-editorial text-xl font-semibold text-white">Add Subject</h2>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-zinc-400 transition-colors hover:bg-zinc-800 hover:text-zinc-100"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-3.5 py-2.5 text-sm text-rose-200">
              {error}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-zinc-400">Display Name</label>
              <input
                type="text"
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="e.g. Pamela Anderson"
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-zinc-400">Country</label>
              <input
                type="text"
                value={country}
                onChange={(e) => setCountry(e.target.value)}
                placeholder="e.g. Canada"
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-zinc-400">Aliases (comma separated)</label>
            <input
              type="text"
              value={aliasesRaw}
              onChange={(e) => setAliasesRaw(e.target.value)}
              placeholder="e.g. Pam Anderson, Pamela Denise Anderson"
              className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
            />
          </div>

          <div className="space-y-1.5">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-zinc-400">Initial External Provider</label>
                <select
                  value={extProvider}
                  onChange={(e) => setExtProvider(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 focus:border-rose-600 focus:outline-none"
                >
                  <option value="instagram">Instagram Handle (instagram)</option>
                  <option value="twitter">X / Twitter Handle (twitter)</option>
                  <option value="tiktok">TikTok Handle (tiktok)</option>
                  <option value="reddit">Reddit User or Sub (reddit)</option>
                  <option value="youtube">YouTube Channel (youtube)</option>
                  <option value="redgifs">RedGifs User (redgifs)</option>
                  <option value="patreon">Patreon Creator (patreon)</option>
                  <option value="tmdb_id">TMDB ID (tmdb_id)</option>
                  <option value="stashdb_id">StashDB ID (stashdb_id)</option>
                  <option value="stash_id">Stash Local ID (stash_id)</option>
                  <option value="whisparr_id">Whisparr ID (whisparr_id)</option>
                  <option value="babepedia_slug">Babepedia Slug (babepedia_slug)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-zinc-400">Handle, URL, or ID</label>
                <input
                  type="text"
                  value={extValue}
                  onChange={(e) => setExtValue(e.target.value)}
                  placeholder="e.g. @username or ID"
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-sm text-zinc-100 placeholder:font-sans placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
                />
              </div>
            </div>
            <p className="text-[11px] text-zinc-500">
              Social handles automatically set up a ready-to-run download source on the subject&apos;s profile.
            </p>
          </div>

          <div>
            <label className="block text-xs font-medium text-zinc-400">Profile Notes</label>
            <textarea
              rows={3}
              value={bio}
              onChange={(e) => setBio(e.target.value)}
              placeholder="Optional biographical or archival notes..."
              className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
            />
          </div>

          <div className="flex items-center justify-end gap-3 border-t border-zinc-800/80 pt-4">
            <button
              type="button"
              onClick={onClose}
              className="whitespace-nowrap rounded-lg px-4 py-2 text-sm font-medium text-zinc-400 transition-colors hover:text-zinc-100"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="whitespace-nowrap rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-rose-500 disabled:opacity-50"
            >
              {submitting ? 'Saving...' : 'Create Subject'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
