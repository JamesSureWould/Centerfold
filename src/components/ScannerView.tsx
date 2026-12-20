import { useState } from 'react';
import { Film, RefreshCw, X } from 'lucide-react';
import type { JobRecord, LibrarySection, MediaItem } from '../types/centerfold';

interface ScannerViewProps {
  mediaItems: MediaItem[];
  activeJob: JobRecord | null;
  recentJobs: JobRecord[];
  scanning: boolean;
  backendConnected: boolean;
  onTriggerScan: (options: { prune_missing: boolean; force_thumbnails: boolean }) => Promise<void>;
  onSelectJob: (jobId: string) => Promise<void>;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function ScannerView({
  mediaItems,
  activeJob,
  recentJobs,
  scanning,
  backendConnected,
  onTriggerScan,
  onSelectJob,
}: ScannerViewProps) {
  const [sectionFilter, setSectionFilter] = useState<'all' | LibrarySection>('all');
  const [pruneMissing, setPruneMissing] = useState(true);
  const [forceThumbnails, setForceThumbnails] = useState(false);
  const [hoveredId, setHoveredId] = useState<number | null>(null);
  const [lightboxItem, setLightboxItem] = useState<MediaItem | null>(null);

  const filteredMedia = mediaItems.filter((item) =>
    sectionFilter === 'all' ? true : item.library_section === sectionFilter,
  );

  const progressPct =
    activeJob && activeJob.progress_total > 0
      ? Math.min(100, Math.round((activeJob.progress_current / activeJob.progress_total) * 100))
      : activeJob?.status === 'completed'
        ? 100
        : 0;

  return (
    <div className="space-y-12">
      {/* Header & Manual Scan Trigger */}
      <section className="flex flex-col justify-between gap-6 border-b border-zinc-800/80 pb-8 lg:flex-row lg:items-end">
        <div className="max-w-2xl">
          <h1 className="font-editorial text-3xl font-semibold tracking-tight text-white sm:text-4xl">
            Library Scanner &amp; Cached Index
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-zinc-400">
            Walks <span className="font-mono text-zinc-300">/media/People/</span>,{' '}
            <span className="font-mono text-zinc-300">/media/Artists/</span>, and{' '}
            <span className="font-mono text-zinc-300">/media/_Unsorted/</span> (strictly skipping{' '}
            <span className="font-mono text-zinc-300">/media/_Inbox/</span>), hashing via SHA-256 and writing
            WebP thumbnails and looping hover clips into <span className="font-mono text-zinc-300">/config/cache/</span>.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-zinc-400">
            <input
              type="checkbox"
              checked={pruneMissing}
              onChange={(e) => setPruneMissing(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
            />
            Prune missing files
          </label>
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-zinc-400">
            <input
              type="checkbox"
              checked={forceThumbnails}
              onChange={(e) => setForceThumbnails(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
            />
            Rebuild cache
          </label>
          <button
            type="button"
            disabled={scanning}
            onClick={() => void onTriggerScan({ prune_missing: pruneMissing, force_thumbnails: forceThumbnails })}
            className="inline-flex shrink-0 items-center gap-2 whitespace-nowrap rounded-lg bg-rose-600 px-4 py-2.5 text-xs font-medium text-white transition-colors hover:bg-rose-500 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${scanning ? 'animate-spin' : ''}`} />
            {scanning ? 'Scanning Library...' : 'Scan Library'}
          </button>
        </div>
      </section>

      {/* Active Job Status + Live SQLite Logs */}
      <section className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        <div className="space-y-5 rounded-2xl border border-zinc-800 bg-[#121215] p-6 lg:col-span-5">
          <div className="flex items-baseline justify-between">
            <h2 className="font-editorial text-xl font-semibold text-white">Scan Job State</h2>
            <span className="font-mono text-xs text-zinc-400">
              {activeJob ? activeJob.status : backendConnected ? 'idle' : 'preview'}
            </span>
          </div>

          {activeJob ? (
            <div className="space-y-5">
              <div>
                <div className="flex items-center justify-between text-xs text-zinc-400">
                  <span className="font-mono">{activeJob.id}</span>
                  <span className="font-mono tabular-nums">
                    {activeJob.progress_current} / {activeJob.progress_total} ({progressPct}%)
                  </span>
                </div>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-zinc-800">
                  <div
                    className="h-full bg-rose-600 transition-all duration-200"
                    style={{ width: `${progressPct}%` }}
                  />
                </div>
              </div>

              {activeJob.error_message && (
                <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-3.5 py-2.5 text-xs text-rose-200">
                  {activeJob.error_message}
                </div>
              )}

              <dl className="grid grid-cols-2 gap-4 border-t border-zinc-800/80 pt-4 text-xs sm:grid-cols-3">
                {[
                  { label: 'Inserted', value: activeJob.result.inserted ?? 0 },
                  { label: 'Unchanged', value: activeJob.result.skipped_unchanged ?? 0 },
                  { label: 'Duplicates', value: activeJob.result.duplicates_skipped ?? 0 },
                  { label: 'Subjects Created', value: activeJob.result.people_created ?? 0 },
                  { label: 'Thumbnails', value: activeJob.result.thumbnails_generated ?? 0 },
                  { label: 'Hover Clips', value: activeJob.result.previews_generated ?? 0 },
                ].map((stat) => (
                  <div key={stat.label}>
                    <dt className="text-zinc-500">{stat.label}</dt>
                    <dd className="mt-0.5 font-mono text-base font-medium tabular-nums text-white">
                      {stat.value}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
          ) : (
            <p className="text-sm leading-relaxed text-zinc-400">
              No scan job has run in this session yet. Click <strong className="text-zinc-200">Scan Library</strong>{' '}
              above to index files in <span className="font-mono text-zinc-300">/media</span> and generate cached
              WebP thumbnails.
            </p>
          )}

          {recentJobs.length > 0 && (
            <div className="border-t border-zinc-800/80 pt-4">
              <div className="text-xs font-medium text-zinc-400">Recent Worker Jobs</div>
              <ul className="mt-2 divide-y divide-zinc-800/70">
                {recentJobs.slice(0, 4).map((job) => (
                  <li key={job.id}>
                    <button
                      type="button"
                      onClick={() => void onSelectJob(job.id)}
                      className="flex w-full items-center justify-between py-2 text-left text-xs transition-colors hover:text-white"
                    >
                      <span className="font-mono text-zinc-300">{job.id}</span>
                      <span className="text-zinc-500">{job.status}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {/* Live Job Logs */}
        <div className="flex flex-col rounded-2xl border border-zinc-800 bg-[#121215] p-6 lg:col-span-7">
          <div className="flex items-baseline justify-between">
            <h2 className="font-editorial text-xl font-semibold text-white">Worker Execution Log</h2>
            <span className="font-mono text-xs tabular-nums text-zinc-500">
              {activeJob ? `${activeJob.logs.length} entries` : '0 entries'}
            </span>
          </div>

          <div className="mt-4 flex-1 overflow-y-auto rounded-xl border border-zinc-800 bg-[#09090B] p-4 font-mono text-xs leading-relaxed max-h-72">
            {!activeJob || activeJob.logs.length === 0 ? (
              <div className="text-zinc-500">
                Waiting for scan execution. SQLite job_logs entries stream here during scans.
              </div>
            ) : (
              <ul className="space-y-1.5">
                {activeJob.logs.map((entry) => (
                  <li key={entry.id} className="flex gap-3">
                    <span
                      className={
                        entry.level === 'ERROR'
                          ? 'shrink-0 text-rose-400'
                          : entry.level === 'WARNING'
                            ? 'shrink-0 text-amber-400'
                            : 'shrink-0 text-zinc-500'
                      }
                    >
                      {entry.level}
                    </span>
                    <span className="break-all text-zinc-300">{entry.message}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </section>

      {/* Indexed Media Grid */}
      <section className="space-y-6">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <h2 className="font-editorial text-2xl font-semibold text-white">Indexed Media</h2>
            <p className="mt-1 text-xs text-zinc-400">
              Grid tiles always load cached WebP thumbnails from /config/cache/ and play looping hover previews for
              videos.
            </p>
          </div>

          <div className="flex items-center gap-1 self-start rounded-lg border border-zinc-800/80 bg-[#121215] p-1 sm:self-auto">
            {(
              [
                { id: 'all', label: 'All' },
                { id: 'people', label: 'People' },
                { id: 'artists', label: 'Artists' },
                { id: 'unsorted', label: '_Unsorted' },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setSectionFilter(tab.id)}
                className={`whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                  sectionFilter === tab.id ? 'bg-zinc-800 text-white' : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        {filteredMedia.length === 0 ? (
          <div className="rounded-2xl border border-zinc-800 bg-[#121215] px-8 py-14 text-center">
            <h3 className="font-editorial text-xl font-semibold text-white">No indexed files yet</h3>
            <p className="mx-auto mt-2 max-w-lg text-sm text-zinc-400">
              Place sample photos or clips inside <span className="font-mono text-zinc-300">/media/People/&lt;Name&gt;/&lt;Source&gt;/</span>{' '}
              or <span className="font-mono text-zinc-300">_General/Photos/</span>, then click{' '}
              <strong className="text-zinc-200">Scan Library</strong>.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {filteredMedia.map((item) => {
              const isHoveringVideo = hoveredId === item.id && item.media_type === 'video' && Boolean(item.preview_url);
              const isHoveringGif = hoveredId === item.id && item.media_type === 'gif' && Boolean(item.preview_url);
              const displaySrc = isHoveringGif ? item.preview_url : item.thumb_url;

              return (
                <article
                  key={item.id}
                  onMouseEnter={() => setHoveredId(item.id)}
                  onMouseLeave={() => setHoveredId(null)}
                  onClick={() => setLightboxItem(item)}
                  className="group cursor-pointer overflow-hidden rounded-2xl border border-zinc-800 bg-[#121215] transition-colors hover:border-zinc-700"
                >
                  <div className="relative aspect-[4/3] w-full overflow-hidden bg-[#09090B]">
                    {isHoveringVideo && item.preview_url ? (
                      <video
                        src={item.preview_url}
                        autoPlay
                        muted
                        loop
                        playsInline
                        className="h-full w-full object-cover"
                      />
                    ) : displaySrc ? (
                      <img
                        src={displaySrc}
                        alt={item.filename}
                        referrerPolicy="no-referrer"
                        className="h-full w-full object-cover transition-transform duration-200 group-hover:scale-[1.03]"
                      />
                    ) : (
                      <div className="flex h-full w-full flex-col items-center justify-center p-4 text-center text-zinc-500">
                        <Film className="h-6 w-6" />
                        <span className="mt-2 truncate font-mono text-xs">{item.filename}</span>
                      </div>
                    )}

                    <div
                      className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/80 via-black/15 to-transparent"
                      aria-hidden="true"
                    />
                    <div className="absolute inset-x-0 bottom-0 p-3.5">
                      <div className="truncate text-sm font-medium text-white">{item.filename}</div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-zinc-300">
                        <span>{item.person_name || item.artist_name || '_Unsorted'}</span>
                        {item.source_name && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span>{item.source_name}</span>
                          </>
                        )}
                        <span aria-hidden="true">·</span>
                        <span className="font-mono tabular-nums">
                          {item.width && item.height ? `${item.width}x${item.height}` : item.media_type}
                        </span>
                      </div>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      {/* Fullscreen Lightbox using HTTP 206 Range Stream */}
      {lightboxItem && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/90 p-6 backdrop-blur-xs"
          role="dialog"
          aria-modal="true"
          aria-label={lightboxItem.filename}
          onClick={(e) => {
            if (e.target === e.currentTarget) setLightboxItem(null);
          }}
        >
          <div className="flex max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-zinc-800 bg-[#111114]">
            <div className="flex items-center justify-between border-b border-zinc-800 px-5 py-3.5">
              <div className="min-w-0">
                <div className="truncate text-sm font-medium text-white">{lightboxItem.filename}</div>
                <div className="mt-0.5 flex flex-wrap items-center gap-2 font-mono text-xs text-zinc-400">
                  <span>/media/{lightboxItem.relative_path}</span>
                  <span aria-hidden="true">·</span>
                  <span>{formatBytes(lightboxItem.file_size)}</span>
                  <span aria-hidden="true">·</span>
                  <span>sha256:{lightboxItem.sha256.slice(0, 12)}</span>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setLightboxItem(null)}
                className="ml-4 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-zinc-800 text-zinc-400 hover:text-white"
                aria-label="Close media viewer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex flex-1 items-center justify-center overflow-auto bg-[#09090B] p-4">
              {lightboxItem.media_type === 'video' ? (
                <video
                  src={lightboxItem.stream_url}
                  controls
                  autoPlay
                  className="max-h-[75vh] w-auto rounded-lg"
                />
              ) : (
                <img
                  src={lightboxItem.stream_url}
                  alt={lightboxItem.filename}
                  referrerPolicy="no-referrer"
                  className="max-h-[75vh] w-auto rounded-lg object-contain"
                />
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
