import React, { useMemo, useState } from 'react';
import { Download, Plus, X } from 'lucide-react';
import type { DownloadBatchPayload, DownloadTool, Person, SourceRule } from '../types/centerfold';

interface AddDownloadModalProps {
  open: boolean;
  people: Person[];
  sourceRules: SourceRule[];
  cookiesConfigured: boolean;
  onClose: () => void;
  onSubmit: (payload: DownloadBatchPayload) => Promise<void>;
}

const GALLERY_HOSTS = ['redgifs.com'];

const VIDEO_HOSTS = [
  'youtube.com',
  'youtu.be',
  'vimeo.com',
  'tiktok.com',
  'v.redd.it',
  'twitch.tv',
  'clips.twitch.tv',
  'dailymotion.com',
  'streamable.com',
  'rumble.com',
];

function hostMatches(host: string, domains: string[]): boolean {
  return domains.some((d) => host === d || host.endsWith(`.${d}`));
}

function predictTool(url: string, preferred: DownloadTool): 'gallery-dl' | 'yt-dlp' {
  if (preferred !== 'auto') return preferred;
  try {
    const parsed = new URL(url);
    const host = parsed.hostname.toLowerCase();
    if (hostMatches(host, GALLERY_HOSTS)) {
      return 'gallery-dl';
    }
    if (hostMatches(host, VIDEO_HOSTS)) {
      return 'yt-dlp';
    }
    if (/\/(?:reel|reels|shorts|video|watch)\b|\.(?:mp4|webm|m3u8|mov)$/i.test(parsed.pathname)) {
      return 'yt-dlp';
    }
  } catch {
    // fallback
  }
  return 'gallery-dl';
}

export function AddDownloadModal({
  open,
  people,
  sourceRules,
  cookiesConfigured,
  onClose,
  onSubmit,
}: AddDownloadModalProps) {
  const [urlsText, setUrlsText] = useState('');
  const [personChoice, setPersonChoice] = useState<string>('');
  const [newPersonName, setNewPersonName] = useState('');
  const [sourceOverride, setSourceOverride] = useState('');
  const [tool, setTool] = useState<DownloadTool>('auto');
  const [maxItemsInput, setMaxItemsInput] = useState<string>('50');
  const [maxAttempts, setMaxAttempts] = useState<number>(3);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const parsedUrls = useMemo(() => {
    const rawLines = urlsText
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
    const unique = Array.from(new Set(rawLines));
    return unique.map((raw) => {
      try {
        const parsed = new URL(raw);
        const schemeOk = parsed.protocol === 'http:' || parsed.protocol === 'https:';
        if (!schemeOk) {
          return {
            raw,
            valid: false,
            host: '',
            tool: null,
            reason: 'must start with http:// or https://',
          };
        }
        const host = parsed.hostname.toLowerCase();
        const isBareHomepage = !parsed.pathname.replace(/^\/+|\/+$/g, '') && !parsed.search;
        if (isBareHomepage) {
          return {
            raw,
            valid: false,
            host,
            tool: null,
            reason: 'bare homepage URL — paste a specific profile, search, gallery, or post URL',
          };
        }
        return {
          raw,
          valid: true,
          host,
          tool: predictTool(raw, tool),
          reason: null,
        };
      } catch {
        return { raw, valid: false, host: '', tool: null, reason: 'invalid URL' };
      }
    });
  }, [urlsText, tool]);

  if (!open) return null;

  const validUrls = parsedUrls.filter((u) => u.valid);
  const invalidUrls = parsedUrls.filter((u) => !u.valid);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (validUrls.length === 0) {
      if (invalidUrls.length > 0 && invalidUrls[0].reason) {
        setError(`Invalid URL: ${invalidUrls[0].reason}.`);
      } else {
        setError('Paste at least one valid http:// or https:// URL.');
      }
      return;
    }
    if (invalidUrls.length > 0) {
      setError(
        `Fix or remove ${invalidUrls.length} invalid URL line(s) (${invalidUrls[0].reason ?? 'invalid URL'}).`,
      );
      return;
    }
    if (personChoice === '__new__' && !newPersonName.trim()) {
      setError('Enter a name for the new subject or switch to Auto-infer.');
      return;
    }

    const trimmedMax = maxItemsInput.trim();
    let parsedMaxItems = 0;
    if (trimmedMax !== '') {
      const numeric = Number.parseInt(trimmedMax, 10);
      if (!Number.isFinite(numeric) || numeric < 0 || numeric > 10000) {
        setError('Max items must be between 0 (unlimited) and 10000.');
        return;
      }
      parsedMaxItems = numeric;
    }

    setSubmitting(true);
    try {
      const payload: DownloadBatchPayload = {
        urls: validUrls.map((u) => u.raw),
        person_id:
          personChoice && personChoice !== '__new__' ? Number(personChoice) : null,
        person_name: personChoice === '__new__' ? newPersonName.trim() : null,
        source_override: sourceOverride.trim() || null,
        tool,
        max_attempts: maxAttempts,
        max_items: parsedMaxItems,
      };
      await onSubmit(payload);
      setUrlsText('');
      setPersonChoice('');
      setNewPersonName('');
      setSourceOverride('');
      setTool('auto');
      setMaxItemsInput('50');
      setMaxAttempts(3);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to enqueue downloads.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 px-4 py-6 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="add-download-heading"
    >
      <div className="flex max-h-[92vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-zinc-800 bg-[#121215] shadow-2xl">
        <div className="flex items-center justify-between border-b border-zinc-800 px-6 py-4">
          <div>
            <h2 id="add-download-heading" className="font-editorial text-2xl font-medium text-white">
              Add Download
            </h2>
            <p className="mt-0.5 text-xs text-zinc-400">
              Downloads stage into <span className="font-mono text-zinc-300">/data/_Inbox/&lt;job_id&gt;/</span> with metadata sidecars enabled.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-800 text-zinc-400 hover:bg-zinc-900 hover:text-zinc-100"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {/* URLs input */}
          <div>
            <div className="flex items-center justify-between">
              <label htmlFor="download-urls-textarea" className="text-xs font-medium text-zinc-400">
                Source URLs (one per line)
              </label>
              <span className="font-mono text-xs tabular-nums text-zinc-500">
                {validUrls.length} valid{invalidUrls.length > 0 ? ` · ${invalidUrls.length} invalid` : ''}
              </span>
            </div>
            <textarea
              id="download-urls-textarea"
              rows={5}
              value={urlsText}
              onChange={(e) => setUrlsText(e.target.value)}
              placeholder={
                'https://www.instagram.com/p/...\nhttps://www.redgifs.com/users/...\nhttps://www.reddit.com/r/OldSchoolCool/comments/...\nhttps://www.youtube.com/watch?v=...'
              }
              className="mt-2 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3.5 py-3 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
            />
          </div>

          {/* Live tool routing preview */}
          {parsedUrls.length > 0 && (
            <div className="rounded-lg border border-zinc-800/80 bg-[#09090B] px-3.5 py-2.5">
              <div className="text-[11px] font-medium text-zinc-500">
                Predicted Tool Routing
              </div>
              <div className="mt-2 max-h-28 space-y-1.5 overflow-y-auto">
                {parsedUrls.map((entry) => (
                  <div key={entry.raw} className="flex items-center justify-between gap-3 text-xs">
                    <span className={`truncate font-mono ${entry.valid ? 'text-zinc-300' : 'text-rose-400'}`}>
                      {entry.raw}
                    </span>
                    <span
                      className={`shrink-0 font-mono text-[11px] ${
                        entry.valid ? 'text-zinc-500' : 'text-rose-400'
                      }`}
                    >
                      {entry.valid ? entry.tool : entry.reason}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Person assignment + Source override */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="download-person-select" className="text-xs font-medium text-zinc-400">
                Assign to Subject (Optional)
              </label>
              <select
                id="download-person-select"
                value={personChoice}
                onChange={(e) => setPersonChoice(e.target.value)}
                className="mt-2 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2.5 text-sm text-zinc-100 focus:border-zinc-600 focus:outline-none"
              >
                <option value="">Auto-infer from metadata / _Unsorted</option>
                {people.map((p) => (
                  <option key={p.id} value={String(p.id)}>
                    {p.display_name}
                  </option>
                ))}
                <option value="__new__">+ Create new subject...</option>
              </select>

              {personChoice === '__new__' && (
                <input
                  type="text"
                  value={newPersonName}
                  onChange={(e) => setNewPersonName(e.target.value)}
                  placeholder="New subject display name"
                  className="mt-2 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
                />
              )}
            </div>

            <div>
              <label htmlFor="download-source-override" className="text-xs font-medium text-zinc-400">
                Source Override (Optional)
              </label>
              <input
                id="download-source-override"
                type="text"
                list="centerfold-source-suggestions"
                value={sourceOverride}
                onChange={(e) => setSourceOverride(e.target.value)}
                placeholder="Auto-classify via sources.yaml"
                className="mt-2 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2.5 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
              />
              <datalist id="centerfold-source-suggestions">
                <option value="_General" />
                {sourceRules.map((r) => (
                  <option key={r.slug} value={r.name} />
                ))}
              </datalist>
            </div>
          </div>

          {/* Tool override, Max items & retries */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label htmlFor="download-tool-select" className="text-xs font-medium text-zinc-400">
                Downloader Tool
              </label>
              <select
                id="download-tool-select"
                value={tool}
                onChange={(e) => setTool(e.target.value as DownloadTool)}
                className="mt-2 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2.5 font-mono text-xs text-zinc-100 focus:border-zinc-600 focus:outline-none"
              >
                <option value="auto">Auto-detect (gallery-dl / yt-dlp)</option>
                <option value="gallery-dl">Force gallery-dl</option>
                <option value="yt-dlp">Force yt-dlp</option>
              </select>
            </div>

            <div>
              <label htmlFor="download-max-items-input" className="text-xs font-medium text-zinc-400">
                Max Items
              </label>
              <input
                id="download-max-items-input"
                type="number"
                min={0}
                max={10000}
                step={1}
                value={maxItemsInput}
                onChange={(e) => setMaxItemsInput(e.target.value)}
                placeholder="Unlimited"
                className="mt-2 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2.5 font-mono text-xs tabular-nums text-zinc-100 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
              />
              <p className="mt-1 text-[11px] text-zinc-500">
                Leave blank or 0 for unlimited.
              </p>
            </div>

            <div>
              <label htmlFor="download-retries-select" className="text-xs font-medium text-zinc-400">
                Max Retry Attempts
              </label>
              <select
                id="download-retries-select"
                value={maxAttempts}
                onChange={(e) => setMaxAttempts(Number(e.target.value))}
                className="mt-2 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2.5 font-mono text-xs text-zinc-100 focus:border-zinc-600 focus:outline-none"
              >
                {[1, 2, 3, 4, 5].map((n) => (
                  <option key={n} value={n}>
                    {n} {n === 1 ? 'attempt (no retry)' : 'attempts'}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="text-xs text-zinc-500">
            Cookies status:{' '}
            <span className={cookiesConfigured ? 'text-zinc-200' : 'text-zinc-500'}>
              {cookiesConfigured
                ? '/config/cookies.txt active (passed automatically via --cookies)'
                : 'Not configured (public downloads only — upload cookies.txt in Settings)'}
            </span>
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 px-3.5 py-2.5 text-xs text-rose-200">
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-3 border-t border-zinc-800 pt-4">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-zinc-800 px-4 py-2 text-sm text-zinc-300 hover:bg-zinc-900"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || validUrls.length === 0 || invalidUrls.length > 0}
              className="inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-rose-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? (
                <span>Queueing...</span>
              ) : (
                <>
                  {validUrls.length > 1 ? <Plus className="h-4 w-4" /> : <Download className="h-4 w-4" />}
                  <span>
                    Queue {validUrls.length > 1 ? `${validUrls.length} Downloads` : 'Download'}
                  </span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
