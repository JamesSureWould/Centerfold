import React, { useState } from 'react';
import {
  Check,
  Clock,
  ExternalLink,
  Play,
  Plus,
  RefreshCw,
  SlidersHorizontal,
  Trash2,
  X,
} from 'lucide-react';
import type {
  DownloadSchedule,
  DownloadSchedulePayload,
  DownloadSourceProfile,
  DownloadTool,
  Person,
  PersonDownloadSourcesSyncResponse,
  ScheduleRunResponse,
} from '../types/centerfold';

interface PersonDownloadSourcesSectionProps {
  person: Person;
  schedules: DownloadSchedule[];
  profiles: DownloadSourceProfile[];
  onRunNow: (scheduleId: number) => Promise<ScheduleRunResponse>;
  onUpdate: (
    scheduleId: number,
    payload: Partial<DownloadSchedulePayload>,
  ) => Promise<DownloadSchedule>;
  onCreate: (payload: DownloadSchedulePayload) => Promise<DownloadSchedule>;
  onDelete: (scheduleId: number) => Promise<void>;
  onSyncFromLinks: (personId: number) => Promise<PersonDownloadSourcesSyncResponse>;
  onManageIdentity: (person: Person) => void;
}

const INTERVAL_OPTIONS: Array<{ minutes: number; label: string }> = [
  { minutes: 15, label: 'Every 15 min' },
  { minutes: 60, label: 'Hourly' },
  { minutes: 180, label: 'Every 3 hours' },
  { minutes: 360, label: 'Every 6 hours' },
  { minutes: 720, label: 'Every 12 hours' },
  { minutes: 1440, label: 'Daily' },
  { minutes: 4320, label: 'Every 3 days' },
  { minutes: 10080, label: 'Weekly' },
];

const BACKFILL_PRESETS = [25, 50, 100];

function isSafeHttpUrl(raw: string | undefined | null): boolean {
  if (!raw) return false;
  try {
    const parsed = new URL(raw);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:';
  } catch {
    return false;
  }
}

function formatCadence(minutes: number): string {
  const match = INTERVAL_OPTIONS.find((opt) => opt.minutes === minutes);
  if (match) return match.label;
  if (minutes < 60) return `Every ${minutes}m`;
  if (minutes % 1440 === 0) return `Every ${minutes / 1440}d`;
  if (minutes % 60 === 0) return `Every ${minutes / 60}h`;
  return `Every ${minutes}m`;
}

function formatTimestamp(iso: string | null): string {
  if (!iso) return 'Never';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function deriveSourceSlugFromUrl(
  rawUrl: string,
  profiles: DownloadSourceProfile[],
): { slug: string | null; label: string } {
  try {
    const host = new URL(rawUrl).hostname.toLowerCase().replace(/^(www\.|m\.|mobile\.)/, '');
    for (const prof of profiles) {
      if (prof.slug === 'default') continue;
      if (prof.domains.some((d) => host === d || host.endsWith(`.${d}`))) {
        return { slug: prof.slug, label: prof.display_name };
      }
    }
    const parts = host.split('.');
    const base = parts.length >= 2 ? parts[parts.length - 2] : host;
    return {
      slug: base.replace(/[^a-z0-9_-]+/g, '-') || null,
      label: base.charAt(0).toUpperCase() + base.slice(1),
    };
  } catch {
    return { slug: null, label: 'Custom URL' };
  }
}

export function PersonDownloadSourcesSection({
  person,
  schedules,
  profiles,
  onRunNow,
  onUpdate,
  onCreate,
  onDelete,
  onSyncFromLinks,
  onManageIdentity,
}: PersonDownloadSourcesSectionProps) {
  const [syncing, setSyncing] = useState(false);
  const [banner, setBanner] = useState<{ tone: 'info' | 'error'; text: string } | null>(null);
  const [runningId, setRunningId] = useState<number | null>(null);
  const [runFeedback, setRunFeedback] = useState<Record<number, string>>({});
  const [editingId, setEditingId] = useState<number | null>(null);
  const [savingId, setSavingId] = useState<number | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);

  // Inline edit state for the expanded card
  const [editEnabled, setEditEnabled] = useState(false);
  const [editInterval, setEditInterval] = useState(60);
  const [editMaxItems, setEditMaxItems] = useState('');
  const [editTool, setEditTool] = useState<DownloadTool>('auto');
  const [editUrl, setEditUrl] = useState('');

  // Quick add URL form
  const [addOpen, setAddOpen] = useState(false);
  const [newUrl, setNewUrl] = useState('');
  const [newAutoRun, setNewAutoRun] = useState(false);
  const [newInterval, setNewInterval] = useState(60);
  const [newMaxItems, setNewMaxItems] = useState('25');
  const [creating, setCreating] = useState(false);

  const openEditor = (sched: DownloadSchedule) => {
    if (editingId === sched.id) {
      setEditingId(null);
      return;
    }
    setEditingId(sched.id);
    setConfirmDeleteId(null);
    setEditEnabled(sched.enabled);
    setEditInterval(sched.interval_minutes);
    setEditMaxItems(sched.max_items_override != null ? String(sched.max_items_override) : '');
    setEditTool(sched.tool);
    setEditUrl(sched.urls[0] ?? '');
  };

  const handleSync = async () => {
    setSyncing(true);
    setBanner(null);
    try {
      const res = await onSyncFromLinks(person.id);
      if (res.created_count > 0) {
        setBanner({
          tone: 'info',
          text: `Detected ${res.created_count} new download ${res.created_count === 1 ? 'source' : 'sources'} from ${person.display_name}'s linked handles.`,
        });
      } else {
        setBanner({
          tone: 'info',
          text: 'All linked social handles and downloadable URLs already have tasks set up.',
        });
      }
    } catch (err) {
      setBanner({
        tone: 'error',
        text: err instanceof Error ? err.message : 'Unable to scan links.',
      });
    } finally {
      setSyncing(false);
    }
  };

  const handleRun = async (sched: DownloadSchedule) => {
    setRunningId(sched.id);
    setBanner(null);
    try {
      const res = await onRunNow(sched.id);
      setRunFeedback((prev) => ({
        ...prev,
        [sched.id]: res.message || `Queued ${res.queued_jobs.length} job(s).`,
      }));
    } catch (err) {
      setBanner({
        tone: 'error',
        text: err instanceof Error ? err.message : 'Unable to start download task.',
      });
    } finally {
      setRunningId(null);
    }
  };

  const handleSaveEdit = async (sched: DownloadSchedule) => {
    const trimmedUrl = editUrl.trim();
    if (trimmedUrl && !isSafeHttpUrl(trimmedUrl)) {
      setBanner({ tone: 'error', text: 'Download URL must start with http:// or https://.' });
      return;
    }
    const parsedMax = editMaxItems.trim() ? Number.parseInt(editMaxItems.trim(), 10) : null;
    if (parsedMax !== null && (Number.isNaN(parsedMax) || parsedMax < 1 || parsedMax > 10000)) {
      setBanner({ tone: 'error', text: 'Posts per run must be between 1 and 10,000.' });
      return;
    }

    setSavingId(sched.id);
    setBanner(null);
    try {
      await onUpdate(sched.id, {
        enabled: editEnabled,
        interval_minutes: editInterval,
        max_items_override: parsedMax,
        tool: editTool,
        urls: trimmedUrl ? [trimmedUrl] : sched.urls,
      });
      setEditingId(null);
    } catch (err) {
      setBanner({
        tone: 'error',
        text: err instanceof Error ? err.message : 'Unable to save download source settings.',
      });
    } finally {
      setSavingId(null);
    }
  };

  const handleQuickToggleAuto = async (sched: DownloadSchedule) => {
    setSavingId(sched.id);
    setBanner(null);
    try {
      await onUpdate(sched.id, { enabled: !sched.enabled });
    } catch (err) {
      setBanner({
        tone: 'error',
        text: err instanceof Error ? err.message : 'Unable to update schedule toggle.',
      });
    } finally {
      setSavingId(null);
    }
  };

  const handleCreateCustom = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = newUrl.trim();
    if (!isSafeHttpUrl(trimmed)) {
      setBanner({ tone: 'error', text: 'Enter a valid http:// or https:// profile or gallery URL.' });
      return;
    }
    const parsedMax = newMaxItems.trim() ? Number.parseInt(newMaxItems.trim(), 10) : null;
    if (parsedMax !== null && (Number.isNaN(parsedMax) || parsedMax < 1 || parsedMax > 10000)) {
      setBanner({ tone: 'error', text: 'Posts per run must be between 1 and 10,000.' });
      return;
    }

    const derived = deriveSourceSlugFromUrl(trimmed, profiles);
    const matchingProfile = profiles.find((p) => p.slug === derived.slug);

    setCreating(true);
    setBanner(null);
    try {
      await onCreate({
        name: `${person.display_name} — ${derived.label}`.slice(0, 120),
        scope_type: 'person',
        person_id: person.id,
        source_slug: derived.slug,
        urls: [trimmed],
        tool: matchingProfile?.preferred_tool ?? 'auto',
        interval_minutes: newInterval,
        max_items_override: parsedMax,
        enabled: newAutoRun,
      });
      setNewUrl('');
      setAddOpen(false);
    } catch (err) {
      setBanner({
        tone: 'error',
        text: err instanceof Error ? err.message : 'Unable to add download source.',
      });
    } finally {
      setCreating(false);
    }
  };

  return (
    <section className="space-y-5" aria-label="Download sources">
      {/* Header Row */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="text-base font-semibold text-white">Download Sources</h2>
          <p className="mt-1 text-sm text-zinc-400">
            Auto-populated from linked social handles and URLs. Hit Run Now to pull immediately or
            configure recurring hourly backfill.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={syncing}
            onClick={() => void handleSync()}
            className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-800 bg-[#121215] px-3.5 py-2 text-xs font-medium text-zinc-200 transition-colors hover:border-zinc-700 hover:text-white disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
            {syncing ? 'Scanning...' : 'Detect from Links'}
          </button>

          <button
            type="button"
            onClick={() => {
              setAddOpen((prev) => !prev);
              setBanner(null);
            }}
            className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-700 bg-zinc-900 px-3.5 py-2 text-xs font-medium text-zinc-100 transition-colors hover:border-zinc-600 hover:bg-zinc-800"
          >
            {addOpen ? <X className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
            {addOpen ? 'Cancel' : 'Add Source URL'}
          </button>
        </div>
      </div>

      {banner && (
        <div
          className={`flex items-center justify-between gap-3 rounded-lg border px-4 py-2.5 text-xs ${
            banner.tone === 'error'
              ? 'border-rose-500/40 bg-rose-950/35 text-rose-200'
              : 'border-zinc-800 bg-[#121215] text-zinc-300'
          }`}
        >
          <span>{banner.text}</span>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="shrink-0 text-zinc-500 hover:text-zinc-200"
            aria-label="Dismiss message"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Inline Add Custom Source URL Form */}
      {addOpen && (
        <form
          onSubmit={handleCreateCustom}
          className="space-y-4 rounded-xl border border-zinc-800 bg-[#121215] p-5"
        >
          <div className="grid grid-cols-1 gap-4 md:grid-cols-12">
            <div className="md:col-span-6">
              <label className="block text-xs font-medium text-zinc-400">
                Profile or Gallery URL
              </label>
              <input
                type="url"
                required
                value={newUrl}
                onChange={(e) => setNewUrl(e.target.value)}
                placeholder="https://www.instagram.com/username/"
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:font-sans placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
              />
            </div>

            <div className="md:col-span-3">
              <label className="block text-xs font-medium text-zinc-400">Check Cadence</label>
              <select
                value={newInterval}
                onChange={(e) => setNewInterval(Number(e.target.value))}
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-xs text-zinc-100 focus:border-rose-600 focus:outline-none"
              >
                {INTERVAL_OPTIONS.map((opt) => (
                  <option key={opt.minutes} value={opt.minutes}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="md:col-span-3">
              <label className="block text-xs font-medium text-zinc-400">
                Backfill / Posts per run
              </label>
              <input
                type="number"
                min={1}
                max={10000}
                value={newMaxItems}
                onChange={(e) => setNewMaxItems(e.target.value)}
                placeholder="Source default"
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs tabular-nums text-zinc-100 placeholder:font-sans placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-zinc-800/80 pt-3">
            <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-zinc-300">
              <input
                type="checkbox"
                checked={newAutoRun}
                onChange={(e) => setNewAutoRun(e.target.checked)}
                className="h-4 w-4 rounded border-zinc-700 bg-[#09090B] accent-rose-600"
              />
              Enable automatic recurring checks immediately
            </label>

            <button
              type="submit"
              disabled={creating || !newUrl.trim()}
              className="whitespace-nowrap rounded-lg bg-rose-600 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-rose-500 disabled:opacity-50"
            >
              {creating ? 'Adding...' : 'Save Download Source'}
            </button>
          </div>
        </form>
      )}

      {/* List of Per-Person Download Tasks */}
      {schedules.length === 0 ? (
        <div className="rounded-xl border border-zinc-800/80 bg-[#121215] px-6 py-12 text-center">
          <p className="text-sm font-medium text-zinc-200">
            No download sources configured for {person.display_name} yet
          </p>
          <p className="mx-auto mt-1.5 max-w-lg text-xs leading-relaxed text-zinc-500">
            Add an Instagram, X/Twitter, TikTok, Reddit, or YouTube handle in Aliases &amp; IDs —
            Centerfold will automatically populate a ready-to-run download task here.
          </p>
          <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
            <button
              type="button"
              onClick={() => void handleSync()}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-700 bg-zinc-900 px-4 py-2 text-xs font-medium text-zinc-100 transition-colors hover:bg-zinc-800"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? 'animate-spin' : ''}`} />
              Detect from Links
            </button>
            <button
              type="button"
              onClick={() => onManageIdentity(person)}
              className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg bg-rose-600 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-rose-500"
            >
              Add Social Handle
            </button>
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          {schedules.map((sched) => {
            const primaryUrl = sched.urls[0] ?? null;
            const profile =
              profiles.find((p) => p.slug === sched.source_slug) ??
              profiles.find((p) => p.slug === 'default');
            const effectiveCap = sched.max_items_override ?? profile?.max_items ?? null;
            const isEditing = editingId === sched.id;
            const isRunning = runningId === sched.id;
            const isSaving = savingId === sched.id;
            const feedback = runFeedback[sched.id];

            return (
              <div
                key={sched.id}
                className="rounded-xl border border-zinc-800/90 bg-[#121215] p-5 transition-colors hover:border-zinc-700/80"
              >
                <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
                  <div className="min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                      <h3 className="text-sm font-semibold text-white">{sched.name}</h3>
                      <span aria-hidden="true" className="text-zinc-700">
                        ·
                      </span>
                      <span
                        className={`text-xs font-medium ${
                          sched.enabled ? 'text-emerald-400' : 'text-zinc-400'
                        }`}
                      >
                        {sched.enabled
                          ? `Auto · ${formatCadence(sched.interval_minutes)}`
                          : 'Manual ready'}
                      </span>
                      <span aria-hidden="true" className="text-zinc-700">
                        ·
                      </span>
                      <span className="font-mono text-xs tabular-nums text-zinc-400">
                        {sched.max_items_override != null
                          ? `Backfill ${sched.max_items_override} / run`
                          : effectiveCap != null
                            ? `Default ${effectiveCap} / run`
                            : 'Unlimited'}
                      </span>
                    </div>

                    {primaryUrl && (
                      <div className="flex items-center gap-2 text-xs text-zinc-400">
                        {isSafeHttpUrl(primaryUrl) ? (
                          <a
                            href={primaryUrl}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex max-w-full items-center gap-1 font-mono text-zinc-400 transition-colors hover:text-zinc-100"
                          >
                            <span className="truncate">{primaryUrl}</span>
                            <ExternalLink className="h-3 w-3 shrink-0" />
                          </a>
                        ) : (
                          <span className="truncate font-mono text-zinc-500">{primaryUrl}</span>
                        )}
                      </div>
                    )}

                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-zinc-500">
                      <span className="font-mono">{sched.tool}</span>
                      {profile?.use_archive !== false && (
                        <>
                          <span aria-hidden="true">·</span>
                          <span>Incremental archive (skips existing)</span>
                        </>
                      )}
                      {sched.last_run_at && (
                        <>
                          <span aria-hidden="true">·</span>
                          <span className="tabular-nums">
                            Last run {formatTimestamp(sched.last_run_at)}
                          </span>
                        </>
                      )}
                      {sched.enabled && sched.next_run_at && (
                        <>
                          <span aria-hidden="true">·</span>
                          <span className="inline-flex items-center gap-1 tabular-nums text-zinc-400">
                            <Clock className="h-3 w-3" />
                            Next {formatTimestamp(sched.next_run_at)}
                          </span>
                        </>
                      )}
                    </div>

                    {feedback && (
                      <div className="inline-flex items-center gap-1.5 pt-0.5 text-xs text-emerald-400">
                        <Check className="h-3.5 w-3.5" />
                        <span>{feedback}</span>
                      </div>
                    )}

                    {sched.last_error && (
                      <p className="pt-0.5 text-xs text-rose-400">{sched.last_error}</p>
                    )}
                  </div>

                  {/* Primary Action Bar */}
                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={isRunning}
                      onClick={() => void handleRun(sched)}
                      className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg bg-rose-600 px-3.5 py-2 text-xs font-medium text-white transition-colors hover:bg-rose-500 disabled:opacity-50"
                    >
                      <Play className="h-3.5 w-3.5 fill-current" />
                      {isRunning ? 'Starting...' : 'Run Now'}
                    </button>

                    <button
                      type="button"
                      disabled={isSaving}
                      onClick={() => void handleQuickToggleAuto(sched)}
                      className={`whitespace-nowrap rounded-lg border px-3 py-2 text-xs font-medium transition-colors disabled:opacity-50 ${
                        sched.enabled
                          ? 'border-emerald-500/40 bg-emerald-950/30 text-emerald-300 hover:border-emerald-500/70'
                          : 'border-zinc-800 bg-[#09090B] text-zinc-300 hover:border-zinc-700 hover:text-white'
                      }`}
                    >
                      {sched.enabled ? 'Auto: On' : 'Auto: Off'}
                    </button>

                    <button
                      type="button"
                      onClick={() => openEditor(sched)}
                      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border px-3 py-2 text-xs font-medium transition-colors ${
                        isEditing
                          ? 'border-zinc-600 bg-zinc-800 text-white'
                          : 'border-zinc-800 bg-[#09090B] text-zinc-400 hover:border-zinc-700 hover:text-zinc-100'
                      }`}
                    >
                      <SlidersHorizontal className="h-3.5 w-3.5" />
                      Configure
                    </button>
                  </div>
                </div>

                {/* Inline Configuration Drawer for Backfill & Cadence */}
                {isEditing && (
                  <div className="mt-4 space-y-4 border-t border-zinc-800/80 pt-4">
                    <div className="grid grid-cols-1 gap-4 md:grid-cols-12">
                      <div className="md:col-span-5">
                        <label className="block text-xs font-medium text-zinc-400">
                          Target URL
                        </label>
                        <input
                          type="url"
                          value={editUrl}
                          onChange={(e) => setEditUrl(e.target.value)}
                          className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 focus:border-rose-600 focus:outline-none"
                        />
                      </div>

                      <div className="md:col-span-3">
                        <label className="block text-xs font-medium text-zinc-400">
                          Auto-run Cadence
                        </label>
                        <select
                          value={editInterval}
                          onChange={(e) => setEditInterval(Number(e.target.value))}
                          className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-xs text-zinc-100 focus:border-rose-600 focus:outline-none"
                        >
                          {INTERVAL_OPTIONS.map((opt) => (
                            <option key={opt.minutes} value={opt.minutes}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div className="md:col-span-2">
                        <label className="block text-xs font-medium text-zinc-400">
                          Backfill / Run
                        </label>
                        <input
                          type="number"
                          min={1}
                          max={10000}
                          value={editMaxItems}
                          onChange={(e) => setEditMaxItems(e.target.value)}
                          placeholder={profile?.max_items ? String(profile.max_items) : 'All'}
                          className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs tabular-nums text-zinc-100 placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
                        />
                      </div>

                      <div className="md:col-span-2">
                        <label className="block text-xs font-medium text-zinc-400">Tool</label>
                        <select
                          value={editTool}
                          onChange={(e) => setEditTool(e.target.value as DownloadTool)}
                          className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-xs text-zinc-100 focus:border-rose-600 focus:outline-none"
                        >
                          <option value="auto">Auto</option>
                          <option value="gallery-dl">gallery-dl</option>
                          <option value="yt-dlp">yt-dlp</option>
                        </select>
                      </div>
                    </div>

                    {/* Quick Presets + Auto Toggle */}
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                      <div className="flex flex-wrap items-center gap-3">
                        <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-zinc-200">
                          <input
                            type="checkbox"
                            checked={editEnabled}
                            onChange={(e) => setEditEnabled(e.target.checked)}
                            className="h-4 w-4 rounded border-zinc-700 bg-[#09090B] accent-rose-600"
                          />
                          Run automatically on schedule
                        </label>

                        <span aria-hidden="true" className="hidden text-zinc-700 sm:inline">
                          ·
                        </span>

                        <div className="flex items-center gap-1.5 text-xs text-zinc-500">
                          <span>Backfill presets:</span>
                          {BACKFILL_PRESETS.map((n) => (
                            <button
                              key={n}
                              type="button"
                              onClick={() => setEditMaxItems(String(n))}
                              className={`rounded-md border px-2 py-0.5 font-mono text-[11px] tabular-nums transition-colors ${
                                editMaxItems === String(n)
                                  ? 'border-rose-500/60 bg-rose-950/40 text-rose-200'
                                  : 'border-zinc-800 bg-[#09090B] text-zinc-400 hover:border-zinc-700 hover:text-zinc-200'
                              }`}
                            >
                              {n}
                            </button>
                          ))}
                          <button
                            type="button"
                            onClick={() => setEditMaxItems('')}
                            className={`rounded-md border px-2 py-0.5 text-[11px] transition-colors ${
                              editMaxItems === ''
                                ? 'border-zinc-600 bg-zinc-800 text-zinc-100'
                                : 'border-zinc-800 bg-[#09090B] text-zinc-400 hover:border-zinc-700 hover:text-zinc-200'
                            }`}
                          >
                            Default
                          </button>
                        </div>
                      </div>

                      <div className="flex items-center gap-2">
                        {confirmDeleteId === sched.id ? (
                          <>
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(null)}
                              className="whitespace-nowrap rounded-lg px-2.5 py-1.5 text-xs text-zinc-400 hover:text-zinc-200"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setConfirmDeleteId(null);
                                setEditingId(null);
                                void onDelete(sched.id);
                              }}
                              className="whitespace-nowrap rounded-lg border border-rose-500/50 bg-rose-950/60 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-900/60"
                            >
                              Confirm Remove
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(sched.id)}
                            className="inline-flex items-center gap-1 whitespace-nowrap rounded-lg border border-zinc-800 px-2.5 py-1.5 text-xs text-zinc-400 transition-colors hover:border-rose-900/60 hover:text-rose-400"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                            Remove
                          </button>
                        )}

                        <button
                          type="button"
                          disabled={isSaving}
                          onClick={() => void handleSaveEdit(sched)}
                          className="whitespace-nowrap rounded-lg bg-rose-600 px-4 py-1.5 text-xs font-medium text-white transition-colors hover:bg-rose-500 disabled:opacity-50"
                        >
                          {isSaving ? 'Saving...' : 'Save'}
                        </button>
                      </div>
                    </div>

                    <p className="text-[11px] text-zinc-500">
                      With incremental archives enabled on the source profile, already-downloaded
                      posts are skipped automatically so each scheduled run pulls up to your
                      backfill limit of missing posts.
                    </p>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
