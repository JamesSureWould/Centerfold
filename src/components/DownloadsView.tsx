import { useMemo, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Download,
  KeyRound,
  Plus,
  RefreshCw,
  RotateCcw,
  Terminal,
  XCircle,
} from 'lucide-react';
import {
  downloadsTabHref,
  isModifiedClick,
  settingsTabHref,
  type DownloadsSubTab,
} from '../lib/router';
import { DownloadProfilesView } from './DownloadProfilesView';
import { SchedulerView } from './SchedulerView';
import type {
  DownloadSchedule,
  DownloadSchedulePayload,
  DownloadSourceProfile,
  DownloadSourceProfilePayload,
  JobRecord,
  Person,
  ScheduleRunResponse,
} from '../types/centerfold';

type QueueStatusFilter = 'all' | 'queued' | 'running' | 'completed' | 'failed';
export type { DownloadsSubTab };

interface DownloadsViewProps {
  jobs: JobRecord[];
  expandedJobLogs: Record<string, JobRecord>;
  loading: boolean;
  cookiesConfigured: boolean;
  people: Person[];
  profiles: DownloadSourceProfile[];
  schedules: DownloadSchedule[];
  activeTab?: DownloadsSubTab;
  onTabChange?: (tab: DownloadsSubTab) => void;
  onOpenAddModal: () => void;
  onRefresh: () => void;
  onExpandJob: (jobId: string) => Promise<void>;
  onRetryJob: (jobId: string) => Promise<void>;
  onCancelJob: (jobId: string) => Promise<void>;
  onOpenCookiesSettings: () => void;
  onOpenSourcesSettings: () => void;
  onCreateProfile: (payload: DownloadSourceProfilePayload) => Promise<DownloadSourceProfile>;
  onUpdateProfile: (
    slug: string,
    payload: DownloadSourceProfilePayload,
  ) => Promise<DownloadSourceProfile>;
  onDeleteProfile: (slug: string) => Promise<void>;
  onResetProfiles: () => Promise<void>;
  onCreateSchedule: (payload: DownloadSchedulePayload) => Promise<DownloadSchedule>;
  onUpdateSchedule: (
    scheduleId: number,
    payload: Partial<DownloadSchedulePayload>,
  ) => Promise<DownloadSchedule>;
  onDeleteSchedule: (scheduleId: number) => Promise<void>;
  onRunScheduleNow: (scheduleId: number) => Promise<ScheduleRunResponse>;
}

function formatTimestamp(iso: string | null): string {
  if (!iso) return '—';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function getStatusAccent(status: JobRecord['status']): string {
  switch (status) {
    case 'completed':
      return 'text-emerald-400';
    case 'running':
      return 'text-amber-300';
    case 'queued':
      return 'text-zinc-300';
    case 'failed':
      return 'text-rose-400';
    case 'cancelled':
      return 'text-zinc-500';
    default:
      return 'text-zinc-400';
  }
}

export function DownloadsView({
  jobs,
  expandedJobLogs,
  loading,
  cookiesConfigured,
  people,
  profiles,
  schedules,
  activeTab: controlledTab,
  onTabChange,
  onOpenAddModal,
  onRefresh,
  onExpandJob,
  onRetryJob,
  onCancelJob,
  onOpenCookiesSettings,
  onOpenSourcesSettings,
  onCreateProfile,
  onUpdateProfile,
  onDeleteProfile,
  onResetProfiles,
  onCreateSchedule,
  onUpdateSchedule,
  onDeleteSchedule,
  onRunScheduleNow,
}: DownloadsViewProps) {
  const [localTab, setLocalTab] = useState<DownloadsSubTab>('queue');
  const activeTab = controlledTab ?? localTab;
  const setActiveTab = (next: DownloadsSubTab) => {
    setLocalTab(next);
    onTabChange?.(next);
  };
  const [statusFilter, setStatusFilter] = useState<QueueStatusFilter>('all');
  const [openLogIds, setOpenLogIds] = useState<Record<string, boolean>>({});
  const [busyJobId, setBusyJobId] = useState<string | null>(null);

  const counts = useMemo(() => {
    const c = { all: jobs.length, queued: 0, running: 0, completed: 0, failed: 0 };
    for (const job of jobs) {
      if (job.status === 'queued') c.queued += 1;
      else if (job.status === 'running') c.running += 1;
      else if (job.status === 'completed') c.completed += 1;
      else if (job.status === 'failed' || job.status === 'cancelled') c.failed += 1;
    }
    return c;
  }, [jobs]);

  const activeScheduleCount = useMemo(
    () => schedules.filter((s) => s.enabled).length,
    [schedules],
  );

  const filteredJobs = useMemo(() => {
    if (statusFilter === 'all') return jobs;
    if (statusFilter === 'failed') {
      return jobs.filter((j) => j.status === 'failed' || j.status === 'cancelled');
    }
    return jobs.filter((j) => j.status === statusFilter);
  }, [jobs, statusFilter]);

  const handleToggleLogs = async (jobId: string) => {
    const nextOpen = !openLogIds[jobId];
    setOpenLogIds((prev) => ({ ...prev, [jobId]: nextOpen }));
    if (nextOpen) {
      await onExpandJob(jobId);
    }
  };

  const handleRetry = async (jobId: string) => {
    setBusyJobId(jobId);
    try {
      await onRetryJob(jobId);
    } finally {
      setBusyJobId(null);
    }
  };

  const handleCancel = async (jobId: string) => {
    setBusyJobId(jobId);
    try {
      await onCancelJob(jobId);
    } finally {
      setBusyJobId(null);
    }
  };

  return (
    <section className="space-y-8">
      {/* Editorial Header */}
      <header className="space-y-4">
        <div className="flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-[#D6B46C]">
              Staging &amp; Automation
            </p>
            <h1 className="font-editorial mt-1 text-3xl font-semibold tracking-tight text-white sm:text-4xl">
              Downloads
            </h1>
            <p className="mt-1.5 text-sm text-zinc-400">
              SQLite-backed staging queue routing URLs through gallery-dl and yt-dlp into{' '}
              <span className="font-mono text-zinc-300">/data/_Inbox/</span>, deduplicating by SHA-256, and auto-sorting via{' '}
              <a
                href={settingsTabHref('sources_yaml')}
                onClick={(e) => {
                  if (isModifiedClick(e)) return;
                  e.preventDefault();
                  onOpenSourcesSettings();
                }}
                className="font-mono text-zinc-200 underline decoration-[#D6B46C]/50 underline-offset-4 hover:text-[#E5C989]"
              >
                sources.yaml
              </a>
              .
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <a
              href={settingsTabHref('cookies')}
              onClick={(e) => {
                if (isModifiedClick(e)) return;
                e.preventDefault();
                onOpenCookiesSettings();
              }}
              className="inline-flex items-center gap-2 rounded-lg border border-zinc-800 bg-[#111114] px-3.5 py-2 text-xs font-medium text-zinc-300 transition-colors hover:border-[#D6B46C]/50 hover:text-white"
            >
              <KeyRound className="h-3.5 w-3.5 text-[#D6B46C]" />
              <span>{cookiesConfigured ? 'cookies.txt active' : 'Configure cookies.txt'}</span>
            </a>

            <button
              type="button"
              onClick={onRefresh}
              disabled={loading}
              className="inline-flex items-center gap-2 rounded-lg border border-zinc-800 bg-[#111114] px-3.5 py-2 text-xs font-medium text-zinc-300 transition-colors hover:border-[#D6B46C]/50 hover:text-white disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              <span>Refresh</span>
            </button>

            <button
              type="button"
              onClick={onOpenAddModal}
              className="inline-flex items-center gap-2 rounded-lg bg-[#E11D48] px-4 py-2 text-sm font-medium text-white shadow-md shadow-rose-950/35 transition-colors hover:bg-[#F43F5E]"
            >
              <Plus className="h-4 w-4" />
              <span>Add Download</span>
            </button>
          </div>
        </div>
        <div className="cf-gold-rule" />
      </header>

      {/* Primary Downloads Sub-Navigation */}
      <div className="flex w-fit flex-wrap items-center gap-1 rounded-lg border border-zinc-800/80 bg-[#111114] p-1">
        {(
          [
            { id: 'queue', label: `Queue (${counts.all})` },
            { id: 'scheduler', label: `Scheduler (${activeScheduleCount} active)` },
            { id: 'profiles', label: `Source Settings (${profiles.length})` },
          ] as const
        ).map((tab) => (
          <a
            key={tab.id}
            href={downloadsTabHref(tab.id)}
            onClick={(e) => {
              if (isModifiedClick(e)) return;
              e.preventDefault();
              setActiveTab(tab.id);
            }}
            aria-current={activeTab === tab.id ? 'page' : undefined}
            className={`whitespace-nowrap rounded-md px-4 py-1.5 text-xs font-medium transition-colors ${
              activeTab === tab.id
                ? 'bg-[#D6B46C]/15 text-[#E5C989] ring-1 ring-inset ring-[#D6B46C]/35'
                : 'text-zinc-400 hover:text-zinc-200'
            }`}
          >
            {tab.label}
          </a>
        ))}
      </div>

      {activeTab === 'scheduler' && (
        <SchedulerView
          schedules={schedules}
          people={people}
          profiles={profiles}
          loading={loading}
          onCreateSchedule={onCreateSchedule}
          onUpdateSchedule={onUpdateSchedule}
          onDeleteSchedule={onDeleteSchedule}
          onRunNow={onRunScheduleNow}
        />
      )}

      {activeTab === 'profiles' && (
        <DownloadProfilesView
          profiles={profiles}
          loading={loading}
          onCreateProfile={onCreateProfile}
          onUpdateProfile={onUpdateProfile}
          onDeleteProfile={onDeleteProfile}
          onResetProfiles={onResetProfiles}
        />
      )}

      {activeTab === 'queue' && (
        <>
          {/* Filter Bar & Queue Summary */}
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex flex-wrap items-center gap-1 rounded-lg border border-zinc-800/80 bg-[#121215] p-1">
              {(
                [
                  { id: 'all', label: `All (${counts.all})` },
                  { id: 'queued', label: `Queued (${counts.queued})` },
                  { id: 'running', label: `Running (${counts.running})` },
                  { id: 'completed', label: `Completed (${counts.completed})` },
                  { id: 'failed', label: `Failed (${counts.failed})` },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setStatusFilter(tab.id)}
                  className={`whitespace-nowrap rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors ${
                    statusFilter === tab.id
                      ? 'bg-zinc-800 text-white'
                      : 'text-zinc-400 hover:text-zinc-200'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="font-mono text-xs tabular-nums text-zinc-500">
              {counts.running > 0 || counts.queued > 0
                ? `${counts.running} running · ${counts.queued} queued`
                : 'Worker idle · ready for URLs'}
            </div>
          </div>

          {/* Queue List */}
          {filteredJobs.length === 0 ? (
            <div className="rounded-xl border border-dashed border-zinc-800 bg-[#121215]/50 px-8 py-16 text-center">
              <Download className="mx-auto h-7 w-7 text-zinc-600" />
              <h2 className="mt-4 font-editorial text-2xl font-medium text-zinc-200">
                No download jobs in this view
              </h2>
              <p className="mx-auto mt-2 max-w-md text-sm text-zinc-500">
                Paste one or more gallery or video URLs to fetch metadata sidecars, skip SHA-256 duplicates, and place media directly into your subject folders.
              </p>
              <button
                type="button"
                onClick={onOpenAddModal}
                className="mt-6 inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white hover:bg-rose-500"
              >
                <Plus className="h-4 w-4" />
                <span>Add Download</span>
              </button>
            </div>
          ) : (
            <div className="space-y-4">
              {filteredJobs.map((job) => {
                const payload = job.payload || {};
                const result = job.result || {};
                const url = typeof payload.url === 'string' ? payload.url : '—';
                const resolvedTool =
                  (typeof result.tool === 'string' && result.tool) ||
                  (typeof payload.resolved_tool === 'string' && payload.resolved_tool) ||
                  (typeof payload.requested_tool === 'string' && payload.requested_tool) ||
                  'auto';
                const personLabel =
                  typeof payload.person_name === 'string' && payload.person_name
                    ? payload.person_name
                    : payload.person_id
                      ? `Subject #${payload.person_id}`
                      : 'Auto-infer / _Unsorted';
                const sourceOverride =
                  typeof payload.source_override === 'string' && payload.source_override
                    ? payload.source_override
                    : null;
                const profileSlug =
                  (typeof result.profile_slug === 'string' && result.profile_slug) ||
                  (typeof payload.profile_slug === 'string' && payload.profile_slug) ||
                  null;
                const maxItemsApplied =
                  typeof result.max_items_applied === 'number'
                    ? result.max_items_applied
                    : typeof job.max_items === 'number'
                      ? job.max_items
                      : typeof payload.max_items_override === 'number'
                        ? payload.max_items_override
                        : null;

                const imported = typeof result.imported === 'number' ? result.imported : 0;
                const duplicates =
                  typeof result.duplicates_skipped === 'number' ? result.duplicates_skipped : 0;
                const errors = typeof result.errors === 'number' ? result.errors : 0;
                const staged = typeof result.staged_files === 'number' ? result.staged_files : 0;

                const isExpanded = Boolean(openLogIds[job.id]);
                const hydrated = expandedJobLogs[job.id] ?? job;
                const logs = hydrated.logs || [];
                const pct =
                  job.progress_total > 0
                    ? Math.min(100, Math.round((job.progress_current / job.progress_total) * 100))
                    : job.status === 'completed'
                      ? 100
                      : 0;

                return (
                  <article
                    key={job.id}
                    className="overflow-hidden rounded-xl border border-zinc-800/80 bg-[#121215]"
                  >
                    <div className="space-y-3 px-5 py-4">
                      {/* Top metadata line */}
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
                          <span className={`font-mono font-semibold uppercase tracking-wider ${getStatusAccent(job.status)}`}>
                            {job.status}
                          </span>
                          <span className="text-zinc-700">·</span>
                          <span className="font-mono text-zinc-300">{resolvedTool}</span>
                          {job.target_domain && (
                            <>
                              <span className="text-zinc-700">·</span>
                              <span className="font-mono text-zinc-400">{job.target_domain}</span>
                            </>
                          )}
                          {profileSlug && (
                            <>
                              <span className="text-zinc-700">·</span>
                              <span className="font-mono text-zinc-400">profile:{profileSlug}</span>
                            </>
                          )}
                          {maxItemsApplied != null && (
                            <>
                              <span className="text-zinc-700">·</span>
                              <span className="font-mono tabular-nums text-zinc-400">
                                max {maxItemsApplied}
                              </span>
                            </>
                          )}
                          <span className="text-zinc-700">·</span>
                          <span className="font-mono text-zinc-500">
                            Attempt {job.attempt_count ?? 0}/{job.max_attempts ?? 3}
                          </span>
                          <span className="text-zinc-700">·</span>
                          <span className="font-mono text-zinc-500">{formatTimestamp(job.created_at)}</span>
                        </div>

                        <div className="flex items-center gap-2">
                          {(job.status === 'failed' || job.status === 'cancelled') && (
                            <button
                              type="button"
                              disabled={busyJobId === job.id}
                              onClick={() => void handleRetry(job.id)}
                              className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 px-2.5 py-1 text-xs font-medium text-zinc-200 hover:border-zinc-500 hover:text-white disabled:opacity-50"
                            >
                              <RotateCcw className="h-3.5 w-3.5" />
                              <span>Retry</span>
                            </button>
                          )}
                          {(job.status === 'queued' || job.status === 'running') && (
                            <button
                              type="button"
                              disabled={busyJobId === job.id}
                              onClick={() => void handleCancel(job.id)}
                              className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-50 ${
                                job.status === 'running'
                                  ? 'border-rose-500/40 bg-rose-950/30 text-rose-300 hover:border-rose-400 hover:bg-rose-950/50 hover:text-rose-200'
                                  : 'border-zinc-800 text-zinc-400 hover:border-rose-500/40 hover:text-rose-300'
                              }`}
                            >
                              <XCircle className="h-3.5 w-3.5" />
                              <span>{busyJobId === job.id ? 'Cancelling…' : 'Cancel'}</span>
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => void handleToggleLogs(job.id)}
                            className="inline-flex items-center gap-1.5 rounded-md border border-zinc-800 px-2.5 py-1 text-xs text-zinc-300 hover:border-zinc-700 hover:text-white"
                          >
                            <Terminal className="h-3.5 w-3.5 text-zinc-500" />
                            <span>Logs</span>
                            {isExpanded ? (
                              <ChevronDown className="h-3.5 w-3.5 text-zinc-500" />
                            ) : (
                              <ChevronRight className="h-3.5 w-3.5 text-zinc-500" />
                            )}
                          </button>
                        </div>
                      </div>

                      {/* URL & assignment */}
                      <div className="space-y-1">
                        <div className="truncate font-mono text-sm text-zinc-100" title={url}>
                          {url}
                        </div>
                        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-zinc-400">
                          <span>Target: {personLabel}</span>
                          <span className="text-zinc-700">/</span>
                          <span>
                            Source: {sourceOverride ? `${sourceOverride} (override)` : 'Stage 1 auto-classify'}
                          </span>
                          <span className="text-zinc-700">/</span>
                          <span className="font-mono text-zinc-500">{job.id}</span>
                        </div>
                      </div>

                      {/* Progress & counters */}
                      {(job.status === 'running' || job.status === 'completed' || staged > 0) && (
                        <div className="space-y-2 pt-1">
                          {job.status === 'running' && (
                            <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-900">
                              <div
                                className="h-full bg-rose-600 transition-all duration-300"
                                style={{ width: `${Math.max(pct, 8)}%` }}
                              />
                            </div>
                          )}
                          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-xs tabular-nums">
                            <span className="text-emerald-400">{imported} imported</span>
                            <span className="text-amber-300">{duplicates} duplicates skipped</span>
                            <span className={errors > 0 ? 'text-rose-400' : 'text-zinc-500'}>
                              {errors} errors
                            </span>
                            {staged > 0 && <span className="text-zinc-500">{staged} staged</span>}
                          </div>
                        </div>
                      )}

                      {/* Retry schedule or error message */}
                      {job.next_retry_at && job.status === 'queued' && (
                        <div className="text-xs text-amber-300">
                          Scheduled automatic retry after {formatTimestamp(job.next_retry_at)}
                        </div>
                      )}
                      {job.error_message && (
                        <div className="rounded-lg border border-rose-500/30 bg-rose-950/20 px-3 py-2 font-mono text-xs text-rose-200">
                          {job.error_message}
                        </div>
                      )}
                    </div>

                    {/* Expandable stdout/stderr logs */}
                    {isExpanded && (
                      <div className="border-t border-zinc-800/80 bg-[#09090B] px-5 py-4">
                        <div className="mb-2 flex items-center justify-between text-[11px] uppercase tracking-wider text-zinc-500">
                          <span>Execution Logs (stdout / stderr)</span>
                          <span className="font-mono tabular-nums">{logs.length} line(s)</span>
                        </div>
                        {logs.length === 0 ? (
                          <div className="font-mono text-xs text-zinc-600">
                            No log lines recorded yet.
                          </div>
                        ) : (
                          <div className="max-h-72 space-y-1 overflow-y-auto font-mono text-xs leading-relaxed">
                            {logs.map((entry) => (
                              <div key={entry.id} className="flex gap-3">
                                <span className="shrink-0 text-zinc-600">
                                  {formatTimestamp(entry.created_at)}
                                </span>
                                <span
                                  className={`shrink-0 w-14 ${
                                    entry.level === 'ERROR'
                                      ? 'text-rose-400'
                                      : entry.level === 'WARNING'
                                        ? 'text-amber-300'
                                        : 'text-zinc-500'
                                  }`}
                                >
                                  {entry.level}
                                </span>
                                <span className="break-all text-zinc-300">{entry.message}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </>
      )}
    </section>
  );
}

