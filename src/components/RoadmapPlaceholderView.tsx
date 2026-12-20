import { ArrowRight } from 'lucide-react';

interface RoadmapPlaceholderViewProps {
  variant: 'discover' | 'downloads';
  onOpenSettingsTab: (tab: 'scanner' | 'classifier' | 'architecture') => void;
}

export function RoadmapPlaceholderView({ variant, onOpenSettingsTab }: RoadmapPlaceholderViewProps) {
  if (variant === 'downloads') {
    return (
      <div className="space-y-10">
        <section className="border-b border-zinc-800/80 pb-6">
          <h1 className="font-editorial text-3xl font-semibold tracking-tight text-white sm:text-4xl">
            Downloads &amp; Staging Pipeline
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-zinc-400">
            Scheduled for Phase 3. Automated gallery-dl and yt-dlp ingestion will stage exclusively inside{' '}
            <span className="font-mono text-zinc-300">/media/_Inbox/&lt;job_id&gt;/</span> with{' '}
            <span className="font-mono text-zinc-300">--write-metadata</span>, deduplicate via SHA-256, classify
            against <span className="font-mono text-zinc-300">/config/sources.yaml</span>, and atomically move into
            live subject folders.
          </p>
        </section>

        <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
          {[
            {
              step: '01',
              title: 'Isolated Staging',
              desc: 'gallery-dl and yt-dlp run inside /media/_Inbox/<job_id>/ using cookies.txt from /config — never touching live library folders directly.',
            },
            {
              step: '02',
              title: 'Stage 1 Classification',
              desc: 'Sidecar JSON metadata and filenames are evaluated against /config/sources.yaml before generating clean archival names.',
            },
            {
              step: '03',
              title: 'SHA-256 & Atomic Placement',
              desc: 'Duplicate hashes are dropped cleanly; unique files move atomically into /media/People/<Name>/<Source>/ and trigger WebP caching.',
            },
          ].map((item) => (
            <div key={item.step} className="rounded-2xl border border-zinc-800 bg-[#121215] p-6">
              <div className="font-mono text-xs text-zinc-500">{item.step}</div>
              <h2 className="mt-2 font-editorial text-xl font-semibold text-white">{item.title}</h2>
              <p className="mt-2 text-sm leading-relaxed text-zinc-400">{item.desc}</p>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => onOpenSettingsTab('classifier')}
            className="inline-flex items-center gap-2 whitespace-nowrap rounded-lg bg-rose-600 px-4 py-2.5 text-xs font-medium text-white transition-colors hover:bg-rose-500"
          >
            Test Stage 1 Classifier Rules
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => onOpenSettingsTab('scanner')}
            className="inline-flex items-center gap-2 whitespace-nowrap rounded-lg border border-zinc-800 px-4 py-2.5 text-xs font-medium text-zinc-200 transition-colors hover:bg-zinc-900"
          >
            Open Library Scanner
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-10">
      <section className="border-b border-zinc-800/80 pb-6">
        <h1 className="font-editorial text-3xl font-semibold tracking-tight text-white sm:text-4xl">
          Discovery Hub
        </h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-zinc-400">
          Scheduled for Phase 4. All catalog lookups and profile enrichment route through Centerfold&apos;s
          abstract <span className="font-mono text-zinc-300">MetadataProvider</span> plugin contract
          (<span className="font-mono text-zinc-300">search</span>,{' '}
          <span className="font-mono text-zinc-300">get_profile</span>,{' '}
          <span className="font-mono text-zinc-300">get_trending</span>).
        </p>
      </section>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
        {[
          {
            title: 'Multi-Provider Identity Sync',
            desc: 'Link stashdb_id, stash_id, whisparr_id, babepedia_slug, tmdb_id, and social handles via normalized person_external_ids.',
          },
          {
            title: 'Trending & Search Directory',
            desc: 'Browse paginated trending subjects across configured plugins and import full bios and aliases with one click.',
          },
          {
            title: 'Subject-First Archiving',
            desc: 'Imported subjects immediately bind to /media/People/<Name>/ so future downloads route straight to their profile.',
          },
        ].map((card) => (
          <div key={card.title} className="rounded-2xl border border-zinc-800 bg-[#121215] p-6">
            <h2 className="font-editorial text-xl font-semibold text-white">{card.title}</h2>
            <p className="mt-2 text-sm leading-relaxed text-zinc-400">{card.desc}</p>
          </div>
        ))}
      </div>

      <div>
        <button
          type="button"
          onClick={() => onOpenSettingsTab('architecture')}
          className="inline-flex items-center gap-2 whitespace-nowrap rounded-lg border border-zinc-800 px-4 py-2.5 text-xs font-medium text-zinc-200 transition-colors hover:bg-zinc-900"
        >
          Inspect Schema &amp; Provider Registry
          <ArrowRight className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}
