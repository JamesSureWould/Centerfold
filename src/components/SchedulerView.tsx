import React, { useMemo, useState } from 'react';
import {
  CalendarClock,
  Pause,
  Pencil,
  Play,
  Plus,
  Trash2,
  X,
} from 'lucide-react';
import type {
  DownloadSchedule,
  DownloadSchedulePayload,
  DownloadScheduleScope,
  DownloadSourceProfile,
  DownloadTool,
  Person,
  ScheduleRunResponse,
} from '../types/centerfold';

interface SchedulerViewProps {
  schedules: DownloadSchedule[];
  people: Person[];
  profiles: DownloadSourceProfile[];
  loading: boolean;
  onCreateSchedule: (payload: DownloadSchedulePayload) => Promise<DownloadSchedule>;
  onUpdateSchedule: (
    scheduleId: number,
    payload: Partial<DownloadSchedulePayload>,
  ) => Promise<DownloadSchedule>;
  onDeleteSchedule: (scheduleId: number) => Promise<void>;
  onRunNow: (scheduleId: number) => Promise<ScheduleRunResponse>;
}

const INTERVAL_PRESETS = [
  { label: 'Hourly', minutes: 60 },
  { label: 'Every 6h', minutes: 360 },
  { label: 'Every 12h', minutes: 720 },
  { label: 'Daily', minutes: 1440 },
  { label: 'Every 3d', minutes: 4320 },
  { label: 'Weekly', minutes: 10080 },
];

function formatInterval(minutes: number): string {
  if (minutes < 60) return `Every ${minutes}m`;
  if (minutes % 10080 === 0) {
    const w = minutes / 10080;
    return w === 1 ? 'Weekly' : `Every ${w} weeks`;
  }
  if (minutes % 1440 === 0) {
    const d = minutes / 1440;
    return d === 1 ? 'Daily' : `Every ${d} days`;
  }
  if (minutes % 60 === 0) {
    const h = minutes / 60;
    return h === 1 ? 'Hourly' : `Every ${h}h`;
  }
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return `Every ${h}h ${m}m`;
}

function formatDateTime(iso: string | null): string {
  if (!iso) return '—';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

interface ScheduleFormState {
  name: string;
  scope_type: DownloadScheduleScope;
  person_id: string;
  source_slug: string;
  urlsText: string;
  tool: DownloadTool;
  interval_minutes: number;
  max_items_override: string;
  enabled: boolean;
}

const EMPTY_FORM: ScheduleFormState = {
  name: '',
  scope_type: 'source',
  person_id: '',
  source_slug: 'instagram',
  urlsText: '',
  tool: 'auto',
  interval_minutes: 1440,
  max_items_override: '',
  enabled: true,
};

function scheduleToForm(s: DownloadSchedule): ScheduleFormState {
  return {
    name: s.name,
    scope_type: s.scope_type,
    person_id: s.person_id != null ? String(s.person_id) : '',
    source_slug: s.source_slug ?? '',
    urlsText: s.urls.join('\n'),
    tool: s.tool,
    interval_minutes: s.interval_minutes,
    max_items_override: s.max_items_override != null ? String(s.max_items_override) : '',
    enabled: s.enabled,
  };
}

export function SchedulerView({
  schedules,
  people,
  profiles,
  loading,
  onCreateSchedule,
  onUpdateSchedule,
  onDeleteSchedule,
  onRunNow,
}: SchedulerViewProps) {
  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState<ScheduleFormState>(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const selectableSources = useMemo(
    () => profiles.filter((p) => p.slug !== 'default'),
    [profiles],
  );

  const activeCount = useMemo(
    () => schedules.filter((s) => s.enabled).length,
    [schedules],
  );

  const openCreateModal = () => {
    setEditingId(null);
    setForm({
      ...EMPTY_FORM,
      source_slug: selectableSources[0]?.slug ?? 'instagram',
    });
    setFormError(null);
    setModalOpen(true);
  };

  const openEditModal = (schedule: DownloadSchedule) => {
    setEditingId(schedule.id);
    setForm(scheduleToForm(schedule));
    setFormError(null);
    setModalOpen(true);
  };

  const handleToggleEnabled = async (schedule: DownloadSchedule) => {
    setBusyId(schedule.id);
    setBanner(null);
    try {
      await onUpdateSchedule(schedule.id, { enabled: !schedule.enabled });
    } finally {
      setBusyId(null);
    }
  };

  const handleRunNow = async (schedule: DownloadSchedule) => {
    setBusyId(schedule.id);
    setBanner(null);
    try {
      const res = await onRunNow(schedule.id);
      setBanner(res.message);
    } catch (err) {
      setBanner(err instanceof Error ? err.message : 'Unable to execute schedule.');
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (scheduleId: number) => {
    setBusyId(scheduleId);
    setBanner(null);
    try {
      await onDeleteSchedule(scheduleId);
      setConfirmDeleteId(null);
      setBanner('Deleted download schedule.');
    } finally {
      setBusyId(null);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    const name = form.name.trim();
    if (!name) {
      setFormError('Schedule name is required.');
      return;
    }

    const urls = form.urlsText
      .split(/\r?\n/)
      .map((u) => u.trim())
      .filter(Boolean);

    if (form.scope_type === 'person' && !form.person_id) {
      setFormError('Select a subject for a Per-Person schedule.');
      return;
    }
    if (form.scope_type === 'source' && !form.source_slug) {
      setFormError('Select a source profile for a Per-Source schedule.');
      return;
    }
    if (form.scope_type === 'url' && urls.length === 0) {
      setFormError('Enter at least one http:// or https:// URL.');
      return;
    }

    for (const raw of urls) {
      try {
        const parsed = new URL(raw);
        if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
          setFormError(`Unsupported URL protocol: ${raw}`);
          return;
        }
      } catch {
        setFormError(`Invalid URL: ${raw}`);
        return;
      }
    }

    const interval = Number(form.interval_minutes);
    if (!Number.isInteger(interval) || interval < 15 || interval > 43200) {
      setFormError('Interval must be between 15 minutes and 30 days (43,200 minutes).');
      return;
    }

    const capOverride = form.max_items_override.trim()
      ? Number(form.max_items_override.trim())
      : null;
    if (capOverride !== null && (!Number.isInteger(capOverride) || capOverride < 1 || capOverride > 10000)) {
      setFormError('Max items override must be a whole number between 1 and 10,000.');
      return;
    }

    const payload: DownloadSchedulePayload = {
      name,
      scope_type: form.scope_type,
      person_id: form.person_id ? Number(form.person_id) : null,
      source_slug: form.source_slug || null,
      urls,
      tool: form.tool,
      interval_minutes: interval,
      max_items_override: capOverride,
      enabled: form.enabled,
    };

    setSaving(true);
    try {
      if (editingId != null) {
        await onUpdateSchedule(editingId, payload);
        setBanner(`Updated schedule '${name}'.`);
      } else {
        await onCreateSchedule(payload);
        setBanner(`Created schedule '${name}'.`);
      }
      setModalOpen(false);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to save schedule.');
    } finally {
      setSaving(false);
    }
  };

  const describeScope = (schedule: DownloadSchedule): string => {
    const sourceLabel =
      profiles.find((p) => p.slug === schedule.source_slug)?.display_name ??
      schedule.source_slug;
    if (schedule.scope_type === 'person') {
      const target = schedule.person_name || `Subject #${schedule.person_id ?? '?'}`;
      return sourceLabel ? `Person · ${target} (${sourceLabel})` : `Person · ${target}`;
    }
    if (schedule.scope_type === 'source') {
      return `Source · All followed (${sourceLabel ?? 'Any'})`;
    }
    return `URLs · ${schedule.urls.length} link${schedule.urls.length === 1 ? '' : 's'}`;
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="font-editorial text-2xl font-medium text-white">
            Download Scheduler
          </h2>
          <p className="mt-1.5 text-sm text-zinc-400">
            Automate recurring checks per person, across all followed profiles for a source, or for specific feed URLs.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <span className="font-mono text-xs tabular-nums text-zinc-500">
            {activeCount} active · {schedules.length - activeCount} paused
          </span>
          <button
            type="button"
            onClick={openCreateModal}
            className="inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-rose-500"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>New Schedule</span>
          </button>
        </div>
      </div>

      {banner && (
        <div className="rounded-lg border border-zinc-800 bg-[#121215] px-4 py-2.5 text-xs text-zinc-200">
          {banner}
        </div>
      )}

      {/* Schedules list */}
      {loading && schedules.length === 0 ? (
        <div className="rounded-xl border border-zinc-800/80 bg-[#121215] px-6 py-12 text-center text-sm text-zinc-500">
          Loading download schedules...
        </div>
      ) : schedules.length === 0 ? (
        <div className="rounded-xl border border-dashed border-zinc-800 bg-[#121215]/50 px-8 py-16 text-center">
          <CalendarClock className="mx-auto h-7 w-7 text-zinc-600" />
          <h3 className="mt-4 font-editorial text-2xl font-medium text-zinc-200">
            No schedules configured yet
          </h3>
          <p className="mx-auto mt-2 max-w-md text-sm text-zinc-500">
            Create a recurring check for a specific subject, an entire source like Instagram, or custom gallery URLs.
          </p>
          <button
            type="button"
            onClick={openCreateModal}
            className="mt-6 inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white hover:bg-rose-500"
          >
            <Plus className="h-4 w-4" />
            <span>New Schedule</span>
          </button>
        </div>
      ) : (
        <div className="space-y-3">
          {schedules.map((schedule) => {
            const isBusy = busyId === schedule.id;
            return (
              <article
                key={schedule.id}
                className={`rounded-xl border bg-[#121215] px-5 py-4 transition-colors ${
                  schedule.enabled
                    ? 'border-zinc-800/80 hover:border-zinc-700'
                    : 'border-zinc-800/50 opacity-75'
                }`}
              >
                <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
                  <div className="min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
                      <span
                        className={`font-mono font-semibold uppercase tracking-wider ${
                          schedule.enabled ? 'text-emerald-400' : 'text-zinc-500'
                        }`}
                      >
                        {schedule.enabled ? 'Active' : 'Paused'}
                      </span>
                      <span className="text-zinc-700">·</span>
                      <span className="font-mono text-zinc-300">
                        {formatInterval(schedule.interval_minutes)}
                      </span>
                      <span className="text-zinc-700">·</span>
                      <span className="text-zinc-400">{describeScope(schedule)}</span>
                      {schedule.max_items_override != null && (
                        <>
                          <span className="text-zinc-700">·</span>
                          <span className="font-mono tabular-nums text-zinc-300">
                            Cap {schedule.max_items_override} items
                          </span>
                        </>
                      )}
                    </div>

                    <h3 className="text-base font-medium text-white">{schedule.name}</h3>

                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-xs tabular-nums text-zinc-500">
                      <span>Next: {schedule.enabled ? formatDateTime(schedule.next_run_at) : 'Paused'}</span>
                      <span className="text-zinc-700">·</span>
                      <span>Last: {formatDateTime(schedule.last_run_at)}</span>
                      {schedule.last_status && (
                        <>
                          <span className="text-zinc-700">·</span>
                          <span className="text-zinc-400">
                            {schedule.last_status}
                            {schedule.last_job_ids.length > 0
                              ? ` (${schedule.last_job_ids.length} job${schedule.last_job_ids.length === 1 ? '' : 's'})`
                              : ''}
                          </span>
                        </>
                      )}
                    </div>

                    {schedule.last_error && (
                      <div className="text-xs text-amber-300">{schedule.last_error}</div>
                    )}
                  </div>

                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => void handleRunNow(schedule)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 px-3 py-1.5 text-xs font-medium text-zinc-100 transition-colors hover:border-zinc-500 hover:bg-zinc-900 disabled:opacity-50"
                    >
                      <Play className="h-3.5 w-3.5 text-rose-500" />
                      <span>Run Now</span>
                    </button>

                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => void handleToggleEnabled(schedule)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 px-3 py-1.5 text-xs text-zinc-300 transition-colors hover:border-zinc-700 hover:text-white disabled:opacity-50"
                    >
                      {schedule.enabled ? (
                        <>
                          <Pause className="h-3.5 w-3.5 text-zinc-400" />
                          <span>Pause</span>
                        </>
                      ) : (
                        <>
                          <Play className="h-3.5 w-3.5 text-emerald-400" />
                          <span>Resume</span>
                        </>
                      )}
                    </button>

                    <button
                      type="button"
                      onClick={() => openEditModal(schedule)}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-zinc-800 text-zinc-400 hover:border-zinc-700 hover:text-white"
                      aria-label={`Edit ${schedule.name}`}
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </button>

                    {confirmDeleteId === schedule.id ? (
                      <div className="flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-950/30 px-2.5 py-1.5 text-xs">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleDelete(schedule.id)}
                          className="font-medium text-rose-300 hover:text-rose-200"
                        >
                          Remove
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
                        onClick={() => setConfirmDeleteId(schedule.id)}
                        className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-zinc-800 text-zinc-500 hover:border-rose-500/40 hover:text-rose-300"
                        aria-label={`Delete ${schedule.name}`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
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
          aria-labelledby="schedule-modal-title"
        >
          <div className="flex max-h-[92vh] w-full max-w-xl flex-col overflow-hidden rounded-xl border border-zinc-800 bg-[#121215] shadow-2xl">
            <div className="flex items-center justify-between border-b border-zinc-800 px-6 py-4">
              <div className="flex items-center gap-2.5">
                <CalendarClock className="h-4 w-4 text-rose-500" />
                <h3
                  id="schedule-modal-title"
                  className="font-editorial text-2xl font-medium text-white"
                >
                  {editingId != null ? 'Edit Schedule' : 'New Download Schedule'}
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

            <form onSubmit={handleSubmit} className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
              <div>
                <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                  Schedule Name
                </label>
                <input
                  type="text"
                  value={form.name}
                  onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
                  placeholder="e.g. Daily Instagram Check"
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                />
              </div>

              {/* Scope Selector */}
              <div>
                <div className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                  Target Scope
                </div>
                <div className="mt-1.5 grid grid-cols-3 gap-1 rounded-lg border border-zinc-800 bg-[#09090B] p-1">
                  {(
                    [
                      { id: 'source', label: 'Per Source' },
                      { id: 'person', label: 'Per Person' },
                      { id: 'url', label: 'Custom URLs' },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() =>
                        setForm((f) => ({
                          ...f,
                          scope_type: opt.id,
                          source_slug:
                            opt.id === 'source' && !f.source_slug
                              ? selectableSources[0]?.slug ?? 'instagram'
                              : f.source_slug,
                        }))
                      }
                      className={`rounded-md py-2 text-xs font-medium transition-colors ${
                        form.scope_type === opt.id
                          ? 'bg-zinc-800 text-white'
                          : 'text-zinc-400 hover:text-zinc-200'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Dynamic Scope Inputs */}
              {form.scope_type === 'source' && (
                <div>
                  <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                    Source Profile
                  </label>
                  <select
                    value={form.source_slug}
                    onChange={(e) => setForm((f) => ({ ...f, source_slug: e.target.value }))}
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 focus:border-zinc-600 focus:outline-none"
                  >
                    {selectableSources.map((src) => (
                      <option key={src.slug} value={src.slug}>
                        {src.display_name} ({src.max_items ? `cap ${src.max_items}` : 'unlimited'})
                      </option>
                    ))}
                  </select>
                  <p className="mt-1.5 text-xs text-zinc-500">
                    Automatically checks every followed subject who has a linked URL matching this source.
                  </p>
                </div>
              )}

              {form.scope_type === 'person' && (
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div>
                    <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                      Subject
                    </label>
                    <select
                      value={form.person_id}
                      onChange={(e) => setForm((f) => ({ ...f, person_id: e.target.value }))}
                      className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 focus:border-zinc-600 focus:outline-none"
                    >
                      <option value="">Select a person...</option>
                      {people.map((p) => (
                        <option key={p.id} value={String(p.id)}>
                          {p.display_name}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                      Filter by Source (Optional)
                    </label>
                    <select
                      value={form.source_slug}
                      onChange={(e) => setForm((f) => ({ ...f, source_slug: e.target.value }))}
                      className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 focus:border-zinc-600 focus:outline-none"
                    >
                      <option value="">All linked social/source URLs</option>
                      {selectableSources.map((src) => (
                        <option key={src.slug} value={src.slug}>
                          Only {src.display_name}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
              )}

              {(form.scope_type === 'url' || form.scope_type === 'person') && (
                <div>
                  <label className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                    {form.scope_type === 'url'
                      ? 'Target URLs (one per line)'
                      : 'Extra URLs (Optional — overrides linked profile URLs if provided)'}
                  </label>
                  <textarea
                    rows={3}
                    value={form.urlsText}
                    onChange={(e) => setForm((f) => ({ ...f, urlsText: e.target.value }))}
                    placeholder="https://www.instagram.com/handle/"
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                  />
                </div>
              )}

              {/* Frequency presets + custom minutes */}
              <div className="space-y-2.5">
                <div className="text-xs font-medium uppercase tracking-wider text-zinc-400">
                  Check Frequency
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {INTERVAL_PRESETS.map((preset) => (
                    <button
                      key={preset.minutes}
                      type="button"
                      onClick={() =>
                        setForm((f) => ({ ...f, interval_minutes: preset.minutes }))
                      }
                      className={`rounded-md border px-3 py-1.5 text-xs font-medium transition-colors ${
                        form.interval_minutes === preset.minutes
                          ? 'border-zinc-600 bg-zinc-800 text-white'
                          : 'border-zinc-800 bg-[#09090B] text-zinc-400 hover:text-zinc-200'
                      }`}
                    >
                      {preset.label}
                    </button>
                  ))}
                </div>

                <div className="grid grid-cols-1 gap-4 pt-1 sm:grid-cols-3">
                  <div>
                    <label className="text-[11px] uppercase tracking-wider text-zinc-500">
                      Interval (minutes)
                    </label>
                    <input
                      type="number"
                      min={15}
                      max={43200}
                      value={form.interval_minutes}
                      onChange={(e) =>
                        setForm((f) => ({ ...f, interval_minutes: Number(e.target.value) || 60 }))
                      }
                      className="mt-1 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 focus:border-zinc-600 focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="text-[11px] uppercase tracking-wider text-zinc-500">
                      Max Items Override
                    </label>
                    <input
                      type="number"
                      min={1}
                      max={10000}
                      value={form.max_items_override}
                      onChange={(e) =>
                        setForm((f) => ({ ...f, max_items_override: e.target.value }))
                      }
                      placeholder="Source default"
                      className="mt-1 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                    />
                  </div>

                  <div>
                    <label className="text-[11px] uppercase tracking-wider text-zinc-500">
                      Tool Override
                    </label>
                    <select
                      value={form.tool}
                      onChange={(e) =>
                        setForm((f) => ({ ...f, tool: e.target.value as DownloadTool }))
                      }
                      className="mt-1 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 focus:border-zinc-600 focus:outline-none"
                    >
                      <option value="auto">Auto</option>
                      <option value="gallery-dl">gallery-dl</option>
                      <option value="yt-dlp">yt-dlp</option>
                    </select>
                  </div>
                </div>
              </div>

              <label className="inline-flex cursor-pointer items-center gap-2.5 text-xs text-zinc-300">
                <input
                  type="checkbox"
                  checked={form.enabled}
                  onChange={(e) => setForm((f) => ({ ...f, enabled: e.target.checked }))}
                  className="h-4 w-4 rounded border-zinc-700 bg-[#09090B] accent-rose-600"
                />
                <span>Start schedule active immediately</span>
              </label>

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
                  {saving ? 'Saving...' : editingId != null ? 'Save Schedule' : 'Create Schedule'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
