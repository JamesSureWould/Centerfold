import React, { useState } from 'react';
import { Pencil, Plus, RotateCcw, SlidersHorizontal, Trash2, X } from 'lucide-react';
import type {
  DownloadMediaFilter,
  DownloadSourceProfile,
  DownloadSourceProfilePayload,
  DownloadTool,
} from '../types/centerfold';

interface DownloadProfilesViewProps {
  profiles: DownloadSourceProfile[];
  loading: boolean;
  onCreateProfile: (payload: DownloadSourceProfilePayload) => Promise<DownloadSourceProfile>;
  onUpdateProfile: (
    slug: string,
    payload: DownloadSourceProfilePayload,
  ) => Promise<DownloadSourceProfile>;
  onDeleteProfile: (slug: string) => Promise<void>;
  onResetProfiles: () => Promise<void>;
}

interface ProfileFormState {
  slug: string;
  display_name: string;
  domainsText: string;
  enabled: boolean;
  preferred_tool: DownloadTool;
  max_items: string;
  sleep_request_sec: string;
  media_filter: DownloadMediaFilter;
  use_archive: boolean;
  max_filesize_mb: string;
  notes: string;
}

const EMPTY_FORM: ProfileFormState = {
  slug: '',
  display_name: '',
  domainsText: '',
  enabled: true,
  preferred_tool: 'auto',
  max_items: '100',
  sleep_request_sec: '1.5',
  media_filter: 'all',
  use_archive: true,
  max_filesize_mb: '',
  notes: '',
};

function profileToForm(p: DownloadSourceProfile): ProfileFormState {
  return {
    slug: p.slug,
    display_name: p.display_name,
    domainsText: p.domains.join(', '),
    enabled: p.enabled,
    preferred_tool: p.preferred_tool,
    max_items: p.max_items != null ? String(p.max_items) : '',
    sleep_request_sec: String(p.sleep_request_sec),
    media_filter: p.media_filter,
    use_archive: p.use_archive,
    max_filesize_mb: p.max_filesize_mb != null ? String(p.max_filesize_mb) : '',
    notes: p.notes,
  };
}

export function DownloadProfilesView({
  profiles,
  loading,
  onCreateProfile,
  onUpdateProfile,
  onDeleteProfile,
  onResetProfiles,
}: DownloadProfilesViewProps) {
  const [editingSlug, setEditingSlug] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [form, setForm] = useState<ProfileFormState>(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [confirmDeleteSlug, setConfirmDeleteSlug] = useState<string | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);
  const [busySlug, setBusySlug] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const openCreateModal = () => {
    setEditingSlug(null);
    setForm(EMPTY_FORM);
    setFormError(null);
    setModalOpen(true);
  };

  const openEditModal = (profile: DownloadSourceProfile) => {
    setEditingSlug(profile.slug);
    setForm(profileToForm(profile));
    setFormError(null);
    setModalOpen(true);
  };

  const handleToggleEnabled = async (profile: DownloadSourceProfile) => {
    setBusySlug(profile.slug);
    setBanner(null);
    try {
      await onUpdateProfile(profile.slug, {
        slug: profile.slug,
        display_name: profile.display_name,
        domains: profile.domains,
        enabled: !profile.enabled,
        preferred_tool: profile.preferred_tool,
        max_items: profile.max_items,
        sleep_request_sec: profile.sleep_request_sec,
        media_filter: profile.media_filter,
        use_archive: profile.use_archive,
        max_filesize_mb: profile.max_filesize_mb,
        notes: profile.notes,
      });
    } finally {
      setBusySlug(null);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    const displayName = form.display_name.trim();
    if (!displayName) {
      setFormError('Source display name is required.');
      return;
    }

    const domains = form.domainsText
      .split(/[\n,]+/)
      .map((d) => d.trim().toLowerCase())
      .filter(Boolean);

    if (editingSlug !== 'default' && domains.length === 0) {
      setFormError('Specify at least one domain (e.g. instagram.com).');
      return;
    }

    const maxItemsNum = form.max_items.trim() ? Number(form.max_items.trim()) : null;
    if (maxItemsNum !== null && (!Number.isInteger(maxItemsNum) || maxItemsNum < 1 || maxItemsNum > 10000)) {
      setFormError('Max items per run must be a whole number between 1 and 10,000.');
      return;
    }

    const sleepNum = form.sleep_request_sec.trim() ? Number(form.sleep_request_sec.trim()) : 0;
    if (Number.isNaN(sleepNum) || sleepNum < 0 || sleepNum > 30) {
      setFormError('Request pacing must be between 0 and 30 seconds.');
      return;
    }

    const maxSizeNum = form.max_filesize_mb.trim() ? Number(form.max_filesize_mb.trim()) : null;
    if (maxSizeNum !== null && (!Number.isInteger(maxSizeNum) || maxSizeNum < 1 || maxSizeNum > 50000)) {
      setFormError('Max file size must be a whole number between 1 and 50,000 MB.');
      return;
    }

    const payload: DownloadSourceProfilePayload = {
      slug: editingSlug ?? (form.slug.trim() || null),
      display_name: displayName,
      domains: editingSlug === 'default' ? [] : domains,
      enabled: form.enabled,
      preferred_tool: form.preferred_tool,
      max_items: maxItemsNum,
      sleep_request_sec: sleepNum,
      media_filter: form.media_filter,
      use_archive: form.use_archive,
      max_filesize_mb: maxSizeNum,
      notes: form.notes.trim(),
    };

    setSaving(true);
    try {
      if (editingSlug) {
        await onUpdateProfile(editingSlug, payload);
        setBanner(`Saved download settings for ${displayName}.`);
      } else {
        await onCreateProfile(payload);
        setBanner(`Added download profile for ${displayName}.`);
      }
      setModalOpen(false);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to save source profile.');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (slug: string) => {
    setBusySlug(slug);
    setBanner(null);
    try {
      await onDeleteProfile(slug);
      setConfirmDeleteSlug(null);
      setBanner(`Deleted source profile '${slug}'.`);
    } finally {
      setBusySlug(null);
    }
  };

  const handleReset = async () => {
    setSaving(true);
    setBanner(null);
    try {
      await onResetProfiles();
      setConfirmReset(false);
      setBanner('Restored starter per-source download profiles.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header strip */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="font-editorial text-2xl font-medium text-white">
            Per-Source Download Settings
          </h2>
          <p className="mt-1.5 text-sm text-zinc-400">
            Control item caps per run (e.g. 100 Instagram photos at a time), request pacing, incremental archives, and downloader preferences for each host.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {confirmReset ? (
            <div className="flex items-center gap-2 rounded-lg border border-zinc-800 bg-[#121215] px-3 py-1.5 text-xs">
              <span className="text-zinc-300">Reset all profiles?</span>
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleReset()}
                className="font-medium text-rose-400 hover:text-rose-300"
              >
                Confirm
              </button>
              <button
                type="button"
                onClick={() => setConfirmReset(false)}
                className="text-zinc-500 hover:text-zinc-300"
              >
                Cancel
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setConfirmReset(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-[#121215] px-3.5 py-2 text-xs font-medium text-zinc-300 transition-colors hover:border-zinc-700 hover:text-white"
            >
              <RotateCcw className="h-3.5 w-3.5 text-zinc-400" />
              <span>Reset Defaults</span>
            </button>
          )}

          <button
            type="button"
            onClick={openCreateModal}
            className="inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-rose-500"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Add Source</span>
          </button>
        </div>
      </div>

      {banner && (
        <div className="rounded-lg border border-zinc-800 bg-[#121215] px-4 py-2.5 text-xs text-zinc-200">
          {banner}
        </div>
      )}

      {/* Source Profiles Grid */}
      {loading && profiles.length === 0 ? (
        <div className="rounded-xl border border-zinc-800/80 bg-[#121215] px-6 py-12 text-center text-sm text-zinc-500">
          Loading source download settings...
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {profiles.map((profile) => {
            const isDefault = profile.slug === 'default';
            const isBusy = busySlug === profile.slug;
            return (
              <article
                key={profile.slug}
                className={`flex flex-col justify-between rounded-xl border bg-[#121215] p-5 transition-colors ${
                  profile.enabled
                    ? 'border-zinc-800/80 hover:border-zinc-700'
                    : 'border-zinc-800/50 opacity-70'
                }`}
              >
                <div className="space-y-3">
                  {/* Top row */}
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
                        <h3 className="text-base font-medium text-white">
                          {profile.display_name}
                        </h3>
                        <span className="font-mono text-xs text-zinc-500">
                          {profile.slug}
                        </span>
                        {!profile.enabled && (
                          <span className="font-mono text-[11px] uppercase tracking-wider text-zinc-500">
                            · Disabled
                          </span>
                        )}
                      </div>

                      <div className="mt-1 font-mono text-xs text-zinc-400">
                        {isDefault
                          ? 'Fallback for unmatched domains'
                          : profile.domains.length > 0
                            ? profile.domains.join(', ')
                            : 'No domains configured'}
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center gap-1.5">
                      {!isDefault && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleToggleEnabled(profile)}
                          className={`rounded-md border px-2.5 py-1 text-xs font-medium transition-colors ${
                            profile.enabled
                              ? 'border-zinc-700 text-zinc-200 hover:border-zinc-500'
                              : 'border-zinc-800 text-zinc-500 hover:text-zinc-300'
                          }`}
                        >
                          {profile.enabled ? 'Active' : 'Off'}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => openEditModal(profile)}
                        className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-zinc-800 text-zinc-400 hover:border-zinc-700 hover:text-white"
                        aria-label={`Edit ${profile.display_name}`}
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      {!isDefault && (
                        confirmDeleteSlug === profile.slug ? (
                          <div className="flex items-center gap-1.5 rounded-md border border-rose-500/40 bg-rose-950/30 px-2 py-1 text-[11px]">
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleDelete(profile.slug)}
                              className="font-medium text-rose-300 hover:text-rose-200"
                            >
                              Remove
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteSlug(null)}
                              className="text-zinc-400 hover:text-zinc-200"
                            >
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteSlug(profile.slug)}
                            className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-zinc-800 text-zinc-500 hover:border-rose-500/40 hover:text-rose-300"
                            aria-label={`Delete ${profile.display_name}`}
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        )
                      )}
                    </div>
                  </div>

                  {/* Quiet tabular policy summary (zero static pills) */}
                  <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 border-t border-zinc-800/70 pt-3 font-mono text-xs tabular-nums text-zinc-300">
                    <span className={profile.max_items ? 'text-white' : 'text-zinc-400'}>
                      {profile.max_items ? `Max ${profile.max_items} items/run` : 'Unlimited items'}
                    </span>
                    <span className="text-zinc-700">·</span>
                    <span className="text-zinc-400">{profile.sleep_request_sec}s delay</span>
                    <span className="text-zinc-700">·</span>
                    <span className="text-zinc-400">{profile.preferred_tool}</span>
                    <span className="text-zinc-700">·</span>
                    <span className="text-zinc-400">{profile.media_filter}</span>
                    <span className="text-zinc-700">·</span>
                    <span className={profile.use_archive ? 'text-emerald-400' : 'text-zinc-500'}>
                      {profile.use_archive ? 'Incremental archive' : 'No archive'}
                    </span>
                    {profile.max_filesize_mb != null && (
                      <>
                        <span className="text-zinc-700">·</span>
                        <span className="text-zinc-400">Cap {profile.max_filesize_mb} MB</span>
                      </>
                    )}
                  </div>

                  {profile.notes && (
                    <p className="text-xs leading-relaxed text-zinc-500">{profile.notes}</p>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Create / Edit Modal */}
      {modalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 px-4 py-6 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="source-profile-modal-title"
        >
          <div className="flex max-h-[92vh] w-full max-w-xl flex-col overflow-hidden rounded-xl border border-zinc-800 bg-[#121215] shadow-2xl">
            <div className="flex items-center justify-between border-b border-zinc-800 px-6 py-4">
              <div className="flex items-center gap-2.5">
                <SlidersHorizontal className="h-4 w-4 text-rose-500" />
                <h3
                  id="source-profile-modal-title"
                  className="font-editorial text-2xl font-medium text-white"
                >
                  {editingSlug ? `Edit ${form.display_name}` : 'New Source Profile'}
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-zinc-800 text-zinc-400 hover:bg-zinc-900 hover:text-white"
                aria-label="Close modal"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleSubmit} className="flex-1 space-y-4 overflow-y-auto px-6 py-5">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                    Display Name
                  </label>
                  <input
                    type="text"
                    value={form.display_name}
                    onChange={(e) => setForm((f) => ({ ...f, display_name: e.target.value }))}
                    placeholder="e.g. Instagram"
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                  />
                </div>

                <div>
                  <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                    Preferred Tool
                  </label>
                  <select
                    value={form.preferred_tool}
                    onChange={(e) =>
                      setForm((f) => ({ ...f, preferred_tool: e.target.value as DownloadTool }))
                    }
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 focus:border-zinc-600 focus:outline-none"
                  >
                    <option value="auto">Auto-detect</option>
                    <option value="gallery-dl">gallery-dl</option>
                    <option value="yt-dlp">yt-dlp</option>
                  </select>
                </div>
              </div>

              {editingSlug !== 'default' && (
                <div>
                  <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                    Matched Domains (comma-separated)
                  </label>
                  <input
                    type="text"
                    value={form.domainsText}
                    onChange={(e) => setForm((f) => ({ ...f, domainsText: e.target.value }))}
                    placeholder="instagram.com, instagr.am"
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                  />
                </div>
              )}

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                <div>
                  <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                    Max Items / Run
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={10000}
                    value={form.max_items}
                    onChange={(e) => setForm((f) => ({ ...f, max_items: e.target.value }))}
                    placeholder="Unlimited"
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                  />
                </div>

                <div>
                  <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                    Request Delay (s)
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={30}
                    step={0.5}
                    value={form.sleep_request_sec}
                    onChange={(e) => setForm((f) => ({ ...f, sleep_request_sec: e.target.value }))}
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 focus:border-zinc-600 focus:outline-none"
                  />
                </div>

                <div>
                  <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                    Max File Size (MB)
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={50000}
                    value={form.max_filesize_mb}
                    onChange={(e) => setForm((f) => ({ ...f, max_filesize_mb: e.target.value }))}
                    placeholder="No cap"
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                    Media Filter
                  </label>
                  <select
                    value={form.media_filter}
                    onChange={(e) =>
                      setForm((f) => ({
                        ...f,
                        media_filter: e.target.value as DownloadMediaFilter,
                      }))
                    }
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 focus:border-zinc-600 focus:outline-none"
                  >
                    <option value="all">Photos & Videos</option>
                    <option value="images">Images only</option>
                    <option value="videos">Videos only</option>
                  </select>
                </div>

                <div className="flex flex-col justify-end gap-2 pb-1">
                  <label className="inline-flex cursor-pointer items-center gap-2.5 text-xs text-zinc-300">
                    <input
                      type="checkbox"
                      checked={form.use_archive}
                      onChange={(e) => setForm((f) => ({ ...f, use_archive: e.target.checked }))}
                      className="h-4 w-4 rounded border-zinc-700 bg-[#09090B] accent-rose-600"
                    />
                    <span>Track incremental archive (skip prior URLs)</span>
                  </label>

                  {editingSlug !== 'default' && (
                    <label className="inline-flex cursor-pointer items-center gap-2.5 text-xs text-zinc-300">
                      <input
                        type="checkbox"
                        checked={form.enabled}
                        onChange={(e) => setForm((f) => ({ ...f, enabled: e.target.checked }))}
                        className="h-4 w-4 rounded border-zinc-700 bg-[#09090B] accent-rose-600"
                      />
                      <span>Enable this source profile</span>
                    </label>
                  )}
                </div>
              </div>

              <div>
                <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                  Notes (Optional)
                </label>
                <input
                  type="text"
                  value={form.notes}
                  onChange={(e) => setForm((f) => ({ ...f, notes: e.target.value }))}
                  placeholder="Short reminder about rate limits or batch strategy"
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                />
              </div>

              {formError && (
                <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 px-3.5 py-2.5 text-xs text-rose-200">
                  {formError}
                </div>
              )}

              <div className="flex items-center justify-end gap-3 border-t border-zinc-800 pt-4">
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  className="rounded-lg border border-zinc-800 px-4 py-2 text-sm text-zinc-300 hover:bg-zinc-900"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white hover:bg-rose-500 disabled:opacity-50"
                >
                  {saving ? 'Saving...' : editingSlug ? 'Save Profile' : 'Create Profile'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
