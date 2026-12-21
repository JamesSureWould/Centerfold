import { useEffect, useState } from 'react';
import { Check, Clock, Save } from 'lucide-react';

interface LibraryPreferencesViewProps {
  clipMaxDurationSec: number;
  backendConnected: boolean;
  onSaveClipMaxDuration: (sec: number) => Promise<void> | void;
}

const PRESETS: Array<{ sec: number; label: string }> = [
  { sec: 15, label: '15s' },
  { sec: 30, label: '30s' },
  { sec: 60, label: '60s' },
  { sec: 120, label: '2m' },
  { sec: 180, label: '3m' },
  { sec: 300, label: '5m' },
  { sec: 600, label: '10m' },
];

function formatDurationLabel(sec: number): string {
  if (sec < 60) return `${sec} seconds`;
  if (sec % 60 === 0) {
    const mins = sec / 60;
    return mins === 1 ? '1 minute (60s)' : `${mins} minutes (${sec}s)`;
  }
  const mins = Math.floor(sec / 60);
  const rem = sec % 60;
  return `${mins}m ${rem}s (${sec}s)`;
}

export function LibraryPreferencesView({
  clipMaxDurationSec,
  backendConnected,
  onSaveClipMaxDuration,
}: LibraryPreferencesViewProps) {
  const [draftSec, setDraftSec] = useState<string>(String(clipMaxDurationSec));
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setDraftSec(String(clipMaxDurationSec));
  }, [clipMaxDurationSec]);

  const parsedDraft = Number.parseInt(draftSec, 10);
  const effectivePreview =
    Number.isFinite(parsedDraft) && parsedDraft >= 5 && parsedDraft <= 3600
      ? parsedDraft
      : clipMaxDurationSec;

  const handleSave = async (nextSec?: number) => {
    setError(null);
    setSavedNotice(null);
    const target = nextSec ?? Number.parseInt(draftSec, 10);
    if (!Number.isFinite(target) || target < 5 || target > 3600) {
      setError('Enter a duration between 5 and 3600 seconds.');
      return;
    }
    setDraftSec(String(target));
    setSaving(true);
    try {
      await onSaveClipMaxDuration(target);
      setSavedNotice(
        backendConnected
          ? `Saved clip threshold (${formatDurationLabel(target)}) to /config/preferences.json.`
          : `Updated clip threshold to ${formatDurationLabel(target)}.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save preference.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-8">
      <section className="border-b border-zinc-800/80 pb-6">
        <h1 className="font-editorial text-3xl font-semibold tracking-tight text-white sm:text-4xl">
          Library Preferences
        </h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-zinc-400">
          Control how Centerfold classifies media into Photos, Clips, and Videos across the global
          feed and subject profiles. Stored persistently in{' '}
          <span className="font-mono text-zinc-300">/config/preferences.json</span>.
        </p>
      </section>

      <section className="max-w-3xl rounded-2xl border border-zinc-800 bg-[#121215] p-6 sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-zinc-800/80 pb-5">
          <div>
            <div className="flex items-center gap-2">
              <Clock className="h-4 w-4 text-rose-500" />
              <h2 className="font-editorial text-xl font-semibold text-white">
                Maximum Clip Length
              </h2>
            </div>
            <p className="mt-1.5 max-w-xl text-xs leading-relaxed text-zinc-400">
              GIFs and videos shorter than this threshold are categorized as{' '}
              <span className="text-zinc-200">Clips</span>. Local videos and matched Stash scenes
              equal to or longer than this threshold appear under{' '}
              <span className="text-zinc-200">Videos</span>.
            </p>
          </div>
          <span className="font-mono text-sm font-medium tabular-nums text-rose-400">
            &lt; {formatDurationLabel(effectivePreview)}
          </span>
        </div>

        <div className="mt-6 space-y-6">
          <div>
            <span className="text-xs font-medium text-zinc-400">Quick Presets</span>
            <div className="mt-2.5 flex flex-wrap gap-2">
              {PRESETS.map((preset) => {
                const active = effectivePreview === preset.sec;
                return (
                  <button
                    key={preset.sec}
                    type="button"
                    onClick={() => void handleSave(preset.sec)}
                    className={`rounded-lg border px-3.5 py-2 font-mono text-xs tabular-nums transition-colors ${
                      active
                        ? 'border-rose-600 bg-rose-600 text-white'
                        : 'border-zinc-800 bg-[#09090B] text-zinc-300 hover:border-zinc-700 hover:text-white'
                    }`}
                  >
                    {preset.label}
                  </button>
                );
              })}
            </div>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleSave();
            }}
            className="flex flex-col gap-3 sm:flex-row sm:items-end"
          >
            <div className="flex-1">
              <label
                htmlFor="settings-clip-max-duration"
                className="text-xs font-medium text-zinc-400"
              >
                Custom Threshold (seconds)
              </label>
              <div className="mt-2 flex items-center gap-2">
                <input
                  id="settings-clip-max-duration"
                  type="number"
                  min={5}
                  max={3600}
                  step={5}
                  value={draftSec}
                  onChange={(e) => {
                    setDraftSec(e.target.value);
                    setSavedNotice(null);
                  }}
                  className="w-40 rounded-lg border border-zinc-800 bg-[#09090B] px-3.5 py-2 font-mono text-sm tabular-nums text-zinc-100 focus:border-rose-600 focus:outline-none"
                />
                <span className="text-xs text-zinc-500">seconds (5 – 3600)</span>
              </div>
            </div>

            <button
              type="submit"
              disabled={saving}
              className="inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-lg bg-rose-600 px-4 py-2.5 text-xs font-medium text-white transition-colors hover:bg-rose-500 disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" />
              {saving ? 'Saving...' : 'Save Clip Length'}
            </button>
          </form>

          <div className="grid grid-cols-1 gap-3 border-t border-zinc-800/80 pt-5 text-xs text-zinc-400 sm:grid-cols-3">
            <div>
              <div className="font-medium text-zinc-200">Photos</div>
              <p className="mt-1">Static images (JPG, PNG, WebP, AVIF, etc.)</p>
            </div>
            <div>
              <div className="font-medium text-zinc-200">Clips</div>
              <p className="mt-1">
                GIFs and short-form videos under{' '}
                <span className="font-mono tabular-nums text-zinc-300">{effectivePreview}s</span>
              </p>
            </div>
            <div>
              <div className="font-medium text-zinc-200">Videos</div>
              <p className="mt-1">
                Videos and Stash scenes{' '}
                <span className="font-mono tabular-nums text-zinc-300">≥ {effectivePreview}s</span>
              </p>
            </div>
          </div>

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 px-3.5 py-2.5 text-xs text-rose-200">
              {error}
            </div>
          )}

          {savedNotice && (
            <div className="flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-950/25 px-3.5 py-2.5 text-xs text-emerald-200">
              <Check className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
              <span>{savedNotice}</span>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
