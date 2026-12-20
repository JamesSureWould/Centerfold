import type { HealthResponse, SystemLayoutResponse } from '../types/centerfold';

interface ArchitectureViewProps {
  health: HealthResponse;
  layout: SystemLayoutResponse;
  backendConnected: boolean;
}

const PHASES = [
  {
    num: '01',
    title: 'Core Infrastructure & Identity Schema',
    status: 'Complete',
    detail:
      'Docker multi-stage runtime with PUID/PGID entrypoint, SQLite WAL migrations, normalized aliases & external_ids, strict /media path confinement, MetadataProvider contract, and Stage 1 sources.yaml pipeline.',
  },
  {
    num: '02',
    title: 'Staging Downloader & Background Worker',
    status: 'Next',
    detail:
      'SQLite-backed async worker running gallery-dl and yt-dlp exclusively into /media/_Inbox/<job_id>/ with --write-metadata, SHA-256 deduplication, Stage 1 classification, atomic moves, and live job logs.',
  },
  {
    num: '03',
    title: 'Library Scanner, WebP Cache & Range Streaming',
    status: 'Planned',
    detail:
      'Incremental /media indexer, Pillow WebP thumbnails and looping ffmpeg preview clips cached strictly under /config/cache/, and HTTP 206 Range streaming for smooth video scrubbing.',
  },
  {
    num: '04',
    title: 'Discovery Hub & MetadataProvider Plugins',
    status: 'Planned',
    detail:
      'Concrete plugins implementing MetadataProvider (search, get_profile, get_trending) for external catalog sync, avatar/bio enrichment, and one-click subject creation.',
  },
  {
    num: '05',
    title: 'Stage 2/3 Classifiers & V2 Artists Expansion',
    status: 'Planned',
    detail:
      'Optional LLM metadata parser hook, OCR/watermark detector hook, and V2 booru/illustration creator support under /media/Artists/.',
  },
];

const SCHEMA_TABLES = [
  {
    name: 'people',
    columns: 'id, slug, display_name, sort_name, bio, birthdate, country, avatar_media_id, cover_media_id, is_favorite',
    note: 'First-class subject records with zero hardcoded external provider ID columns.',
  },
  {
    name: 'person_aliases',
    columns: 'id, person_id (FK), alias, alias_normalized, is_primary',
    note: 'Supports stage names, maiden names, and normalized search lookups.',
  },
  {
    name: 'person_external_ids',
    columns: 'id, person_id (FK), provider, external_id, url, metadata_json',
    note: 'Unique on (provider, external_id) for stashdb_id, stash_id, whisparr_id, babepedia_slug, tmdb_id, and socials.',
  },
  {
    name: 'media_items',
    columns: 'id, person_id, source_id, media_type, relative_path, sha256 (UNIQUE), thumb_rel_path, preview_rel_path',
    note: 'SHA-256 deduplicated library index pointing to /media originals and /config/cache derivatives.',
  },
  {
    name: 'jobs & job_logs',
    columns: 'id, job_type, status, payload_json, progress_current, progress_total, error_message',
    note: 'SQLite-backed asynchronous background worker queue with append-only execution logs.',
  },
];

export function ArchitectureView({ health, layout, backendConnected }: ArchitectureViewProps) {
  return (
    <div className="space-y-12">
      {/* Header */}
      <div className="border-b border-zinc-800/80 pb-6">
        <h1 className="font-editorial text-3xl font-semibold tracking-tight text-white sm:text-4xl">
          System Architecture &amp; Invariants
        </h1>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-zinc-400">
          {backendConnected
            ? 'Connected to the live FastAPI backend. All SQLite records, directory checks, and Stage 1 rules below reflect the active container state.'
            : 'Running in standalone frontend preview mode. Build and start the Docker container (or local uvicorn server) to bind live /config and /media volumes.'}
        </p>
      </div>

      {/* Volume Separation & Toolchain */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-zinc-800 bg-[#121215] p-6">
          <div className="text-xs font-medium text-zinc-400">Persistent App State</div>
          <div className="mt-1 font-mono text-lg text-white">{layout.directories.config.root}</div>
          <p className="mt-2 text-xs leading-relaxed text-zinc-400">
            Strictly isolated from the media library. Holds SQLite WAL database, cached WebP thumbnails, ffmpeg
            hover previews, cookies.txt, sources.yaml, and logs.
          </p>
          <ul className="mt-4 space-y-1.5 border-t border-zinc-800/80 pt-4 font-mono text-xs text-zinc-300">
            <li>centerfold.db ({health.database.migration ?? 'pending'})</li>
            <li>sources.yaml ({layout.stage1_rule_count} rules)</li>
            <li>cache/thumbnails/</li>
            <li>cache/previews/</li>
            <li>logs/</li>
          </ul>
        </div>

        <div className="rounded-2xl border border-zinc-800 bg-[#121215] p-6">
          <div className="text-xs font-medium text-zinc-400">Curated Media Library</div>
          <div className="mt-1 font-mono text-lg text-white">{layout.directories.media.root}</div>
          <p className="mt-2 text-xs leading-relaxed text-zinc-400">
            Host bind-mounted library preserving PUID/PGID ownership. Downloads stage exclusively into
            _Inbox before classification and atomic placement.
          </p>
          <ul className="mt-4 space-y-1.5 border-t border-zinc-800/80 pt-4 font-mono text-xs text-zinc-300">
            <li>People/&lt;Person&gt;/&lt;Source&gt;/</li>
            <li>People/&lt;Person&gt;/_General/Photos/</li>
            <li>People/&lt;Person&gt;/_General/Clips/</li>
            <li>Artists/</li>
            <li>_Unsorted/ &amp; _Inbox/&lt;job_id&gt;/</li>
          </ul>
        </div>

        <div className="rounded-2xl border border-zinc-800 bg-[#121215] p-6">
          <div className="text-xs font-medium text-zinc-400">Container Runtime &amp; Media Tools</div>
          <div className="mt-1 font-editorial text-xl font-semibold text-white">Single-Container Stack</div>
          <p className="mt-2 text-xs leading-relaxed text-zinc-400">
            Python 3.12 + FastAPI serves both the REST API and compiled React SPA on port 8000 with gosu
            PUID/PGID privilege dropping.
          </p>
          <dl className="mt-4 divide-y divide-zinc-800/80 border-t border-zinc-800/80 pt-2 text-xs">
            {[
              { name: 'gallery-dl', ok: health.tools.gallery_dl },
              { name: 'yt-dlp', ok: health.tools.yt_dlp },
              { name: 'ffmpeg', ok: health.tools.ffmpeg },
              { name: 'Pillow (WebP)', ok: health.tools.pillow },
            ].map((tool) => (
              <div key={tool.name} className="flex items-center justify-between py-2">
                <dt className="font-mono text-zinc-300">{tool.name}</dt>
                <dd className={tool.ok ? 'text-zinc-200' : 'text-rose-400'}>
                  {tool.ok ? 'Installed' : 'Not found'}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      </div>

      {/* Schema Table */}
      <section className="space-y-4">
        <div className="flex items-baseline justify-between">
          <h2 className="font-editorial text-2xl font-semibold text-white">SQLite Migration 001 Schema</h2>
          <span className="font-mono text-xs text-zinc-400">WAL Mode · Foreign Keys Enforced</span>
        </div>

        <div className="overflow-x-auto rounded-2xl border border-zinc-800 bg-[#121215]">
          <table className="w-full min-w-[680px] text-left text-sm">
            <thead>
              <tr className="border-b border-zinc-800 text-xs text-zinc-400">
                <th className="px-5 py-3.5 font-medium">Table</th>
                <th className="px-5 py-3.5 font-medium">Key Columns</th>
                <th className="px-5 py-3.5 font-medium">Architectural Purpose</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/70">
              {SCHEMA_TABLES.map((tbl) => (
                <tr key={tbl.name}>
                  <td className="px-5 py-3.5 font-mono text-xs text-white">{tbl.name}</td>
                  <td className="px-5 py-3.5 font-mono text-xs text-zinc-400">{tbl.columns}</td>
                  <td className="px-5 py-3.5 text-xs leading-relaxed text-zinc-300">{tbl.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Phased Build Roadmap */}
      <section className="space-y-4">
        <h2 className="font-editorial text-2xl font-semibold text-white">Delivery Phases</h2>
        <div className="divide-y divide-zinc-800/80 border-y border-zinc-800/80">
          {PHASES.map((phase) => (
            <div key={phase.num} className="grid grid-cols-1 gap-3 py-5 md:grid-cols-[260px_1fr_100px] md:items-baseline">
              <div className="font-medium text-zinc-100">
                <span className="mr-2 font-mono text-xs tabular-nums text-zinc-500">{phase.num}.</span>
                {phase.title}
              </div>
              <p className="text-sm leading-relaxed text-zinc-400">{phase.detail}</p>
              <div className="font-mono text-xs md:text-right">
                <span className={phase.status === 'Complete' ? 'text-rose-400' : 'text-zinc-500'}>
                  {phase.status}
                </span>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
