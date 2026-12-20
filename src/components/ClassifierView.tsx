import React, { useEffect, useState } from 'react';
import { ArrowRight, Play } from 'lucide-react';
import type {
  ClassifierTestRequest,
  ClassifierTestResponse,
  MediaKind,
  SourceRule,
} from '../types/centerfold';

interface ClassifierViewProps {
  rules: SourceRule[];
  onRunTest: (payload: ClassifierTestRequest) => Promise<ClassifierTestResponse>;
}

const PRESETS: Array<{ label: string; payload: ClassifierTestRequest }> = [
  {
    label: 'Playboy Shoot',
    payload: {
      filename: 'Shoot_12-1999_001.jpg',
      person_name: 'Pamela Anderson',
      source_url: 'https://www.playboy.com/gallery/december-1999',
      title: 'Playboy Shoot 12-1999',
      description: 'Archival studio contact sheet from December 1999.',
      tags: ['playboy', 'editorial'],
      media_kind: null,
    },
  },
  {
    label: 'Vogue Editorial',
    payload: {
      filename: 'milan_fall_portrait_04.jpg',
      person_name: 'Elena Marchetti',
      source_url: 'https://www.vogue.it/moda/gallery/fall-edition',
      title: 'Vogue Italia Autumn Study',
      description: 'Photographed on location in Milan.',
      tags: ['vogue', 'monograph'],
      media_kind: null,
    },
  },
  {
    label: 'Unknown Source Clip',
    payload: {
      filename: 'backstage_rehearsal_09.mp4',
      person_name: 'Claire Delacroix',
      source_url: '',
      title: 'Studio lighting test reel',
      description: 'Unattributed camera roll clip.',
      tags: ['behind-the-scenes'],
      media_kind: null,
    },
  },
  {
    label: 'Unattributed Media',
    payload: {
      filename: 'IMG_8492.webp',
      person_name: '',
      source_url: '',
      title: 'Untitled frame',
      description: '',
      tags: [],
      media_kind: null,
    },
  },
];

export function ClassifierView({ rules, onRunTest }: ClassifierViewProps) {
  const [filename, setFilename] = useState(PRESETS[0].payload.filename);
  const [personName, setPersonName] = useState(PRESETS[0].payload.person_name ?? '');
  const [sourceUrl, setSourceUrl] = useState(PRESETS[0].payload.source_url ?? '');
  const [title, setTitle] = useState(PRESETS[0].payload.title ?? '');
  const [tagsRaw, setTagsRaw] = useState(PRESETS[0].payload.tags.join(', '));
  const [mediaKind, setMediaKind] = useState<'' | MediaKind>('');
  const [result, setResult] = useState<ClassifierTestResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const executeTest = async (req: ClassifierTestRequest) => {
    setRunning(true);
    setError(null);
    try {
      const output = await onRunTest(req);
      setResult(output);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Classification failed.');
    } finally {
      setRunning(false);
    }
  };

  useEffect(() => {
    void executeTest(PRESETS[0].payload);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const applyPreset = (preset: ClassifierTestRequest) => {
    setFilename(preset.filename);
    setPersonName(preset.person_name ?? '');
    setSourceUrl(preset.source_url ?? '');
    setTitle(preset.title ?? '');
    setTagsRaw(preset.tags.join(', '));
    setMediaKind(preset.media_kind ?? '');
    void executeTest(preset);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void executeTest({
      filename: filename.trim() || 'sample.jpg',
      person_name: personName.trim() || null,
      source_url: sourceUrl.trim() || null,
      title: title.trim() || null,
      description: null,
      tags: tagsRaw
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean),
      media_kind: mediaKind || null,
    });
  };

  return (
    <div className="space-y-12">
      {/* Intro */}
      <div className="flex flex-col justify-between gap-4 border-b border-zinc-800/80 pb-6 md:flex-row md:items-end">
        <div>
          <h1 className="font-editorial text-3xl font-semibold tracking-tight text-white sm:text-4xl">
            Stage 1 Classification Pipeline
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-zinc-400">
            Dry-run staged <span className="font-mono text-zinc-300">/media/_Inbox/&lt;job_id&gt;/</span> sidecar
            metadata against <span className="font-mono text-zinc-300">/config/sources.yaml</span> to verify
            deterministic source attribution and final archive routing.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1 rounded-lg bg-zinc-900 p-1">
          {PRESETS.map((preset) => (
            <button
              key={preset.label}
              type="button"
              onClick={() => applyPreset(preset.payload)}
              className="whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium text-zinc-300 transition-colors hover:bg-zinc-800 hover:text-white"
            >
              {preset.label}
            </button>
          ))}
        </div>
      </div>

      {/* Split Sandbox */}
      <div className="grid grid-cols-1 items-stretch gap-8 lg:grid-cols-12">
        <form
          onSubmit={handleSubmit}
          className="flex flex-col justify-between space-y-5 rounded-2xl border border-zinc-800 bg-[#121215] p-6 lg:col-span-5"
        >
          <div className="space-y-4">
            <h2 className="font-editorial text-xl font-semibold text-white">Staged File Metadata</h2>

            <div>
              <label className="block text-xs font-medium text-zinc-400">Original Filename</label>
              <input
                type="text"
                required
                value={filename}
                onChange={(e) => setFilename(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-sm text-zinc-100 focus:border-rose-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-zinc-400">
                Identified Person (leave blank for _Unsorted)
              </label>
              <input
                type="text"
                value={personName}
                onChange={(e) => setPersonName(e.target.value)}
                placeholder="e.g. Pamela Anderson"
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-zinc-400">Source URL (--write-metadata)</label>
              <input
                type="text"
                value={sourceUrl}
                onChange={(e) => setSourceUrl(e.target.value)}
                placeholder="https://..."
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:font-sans placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-zinc-400">Gallery / Video Title</label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Optional sidecar title"
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-zinc-400">Tags (comma separated)</label>
                <input
                  type="text"
                  value={tagsRaw}
                  onChange={(e) => setTagsRaw(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 focus:border-rose-600 focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-zinc-400">Media Kind</label>
                <select
                  value={mediaKind}
                  onChange={(e) => setMediaKind(e.target.value as '' | MediaKind)}
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 focus:border-rose-600 focus:outline-none"
                >
                  <option value="">Auto-detect from extension</option>
                  <option value="image">Image (Photos)</option>
                  <option value="video">Video (Clips)</option>
                  <option value="gif">GIF (Clips)</option>
                </select>
              </div>
            </div>
          </div>

          <button
            type="submit"
            disabled={running}
            className="inline-flex w-full items-center justify-center gap-2 whitespace-nowrap rounded-lg bg-rose-600 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-rose-500 disabled:opacity-50"
          >
            <Play className="h-4 w-4" />
            {running ? 'Evaluating Rules...' : 'Run Classifier'}
          </button>
        </form>

        {/* Resolution Panel */}
        <div className="flex flex-col justify-between space-y-6 rounded-2xl border border-zinc-800 bg-[#121215] p-6 lg:col-span-7">
          <div className="space-y-6">
            <div className="flex items-baseline justify-between">
              <h2 className="font-editorial text-xl font-semibold text-white">Atomic Placement Preview</h2>
              {result && (
                <span className="font-mono text-xs tabular-nums text-zinc-400">
                  Confidence {Math.round(result.confidence * 100)}%
                </span>
              )}
            </div>

            {error && (
              <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
                {error}
              </div>
            )}

            {result && (
              <div className="space-y-6">
                {/* Target Path */}
                <div className="rounded-xl border border-zinc-800 bg-[#09090B] p-4">
                  <div className="text-xs text-zinc-500">Resolved Atomic Target</div>
                  <div className="mt-2 break-all font-mono text-sm text-white">
                    {result.destination_absolute_path}
                  </div>
                  <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-zinc-400">
                    <span>Source: {result.source_name ?? 'Unattributed (_General / _Unsorted)'}</span>
                    <span aria-hidden="true">·</span>
                    <span>Kind: {result.media_kind}</span>
                    <span aria-hidden="true">·</span>
                    <span>Stage: {result.stage}</span>
                  </div>
                </div>

                {/* Attribution Details */}
                <dl className="grid grid-cols-1 gap-4 border-y border-zinc-800/80 py-5 sm:grid-cols-2">
                  <div>
                    <dt className="text-xs text-zinc-500">Clean Archive Filename</dt>
                    <dd className="mt-1 break-all font-mono text-sm text-zinc-100">{result.clean_filename}</dd>
                  </div>
                  <div>
                    <dt className="text-xs text-zinc-500">Match Explanation</dt>
                    <dd className="mt-1 text-sm text-zinc-300">{result.matched_reason}</dd>
                  </div>
                </dl>
              </div>
            )}
          </div>

          {/* 3-Stage Extensible Pipeline Map */}
          <div className="space-y-3 pt-2">
            <div className="text-xs font-medium text-zinc-400">Extensible Classification Chain</div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-xl border border-rose-600/50 bg-[#0B0B0E] p-3.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-white">01. Rules Engine</span>
                  <span className="font-mono text-rose-400">Active</span>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">
                  Deterministic domains, regex, and keywords from <span className="font-mono">sources.yaml</span>.
                </p>
              </div>

              <div className="rounded-xl border border-zinc-800 bg-[#0B0B0E] p-3.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-zinc-200">02. LLM Parser</span>
                  <span className="font-mono text-zinc-500">Hook Ready</span>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-zinc-500">
                  <span className="font-mono">Stage2LLMClassifierHook</span> resolves ambiguous captions.
                </p>
              </div>

              <div className="rounded-xl border border-zinc-800 bg-[#0B0B0E] p-3.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-zinc-200">03. OCR &amp; Watermark</span>
                  <span className="font-mono text-zinc-500">Hook Ready</span>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-zinc-500">
                  <span className="font-mono">Stage3OCRWatermarkHook</span> inspects frames for logos.
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Active sources.yaml Table */}
      <section className="space-y-4">
        <div className="flex items-baseline justify-between">
          <h2 className="font-editorial text-2xl font-semibold text-white">
            Active <span className="font-mono text-lg text-zinc-300">sources.yaml</span> Rules
          </h2>
          <span className="font-mono text-xs tabular-nums text-zinc-400">{rules.length} rules loaded</span>
        </div>

        <div className="overflow-x-auto rounded-2xl border border-zinc-800 bg-[#121215]">
          <table className="w-full min-w-[680px] text-left text-sm">
            <thead>
              <tr className="border-b border-zinc-800 text-xs text-zinc-400">
                <th className="px-5 py-3.5 font-medium">Priority</th>
                <th className="px-5 py-3.5 font-medium">Source Name</th>
                <th className="px-5 py-3.5 font-medium">Category</th>
                <th className="px-5 py-3.5 font-medium">Domains</th>
                <th className="px-5 py-3.5 font-medium">Keywords</th>
                <th className="px-5 py-3.5 font-medium">Target Folder</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/70">
              {rules.map((rule) => (
                <tr key={rule.slug} className="transition-colors hover:bg-zinc-900/50">
                  <td className="px-5 py-3.5 font-mono text-xs tabular-nums text-zinc-400">
                    {rule.priority}
                  </td>
                  <td className="px-5 py-3.5 font-medium text-zinc-100">{rule.name}</td>
                  <td className="px-5 py-3.5 text-xs text-zinc-400">{rule.category}</td>
                  <td className="px-5 py-3.5 font-mono text-xs text-zinc-300">
                    {rule.domains.join(', ') || '—'}
                  </td>
                  <td className="px-5 py-3.5 text-xs text-zinc-400">
                    {rule.keywords.slice(0, 3).join(' · ')}
                  </td>
                  <td className="px-5 py-3.5 font-mono text-xs text-zinc-300">
                    <span className="inline-flex items-center gap-1">
                      <ArrowRight className="h-3 w-3 text-zinc-600" />
                      People/&lt;Name&gt;/{rule.name}/
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
