import { useEffect, useState } from 'react';
import { CheckCircle2, FileCode2, RotateCcw, Save, ShieldAlert } from 'lucide-react';
import type { SourcesYamlValidationResponse } from '../types/centerfold';

interface SourcesYamlEditorViewProps {
  path: string;
  initialContent: string;
  ruleCount: number;
  backendConnected: boolean;
  onValidate: (content: string) => Promise<SourcesYamlValidationResponse>;
  onSave: (content: string) => Promise<SourcesYamlValidationResponse>;
  onReset: () => Promise<string>;
}

export function SourcesYamlEditorView({
  path,
  initialContent,
  ruleCount,
  backendConnected,
  onValidate,
  onSave,
  onReset,
}: SourcesYamlEditorViewProps) {
  const [content, setContent] = useState(initialContent);
  const [validation, setValidation] = useState<SourcesYamlValidationResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);

  useEffect(() => {
    setContent(initialContent);
  }, [initialContent]);

  const isDirty = content !== initialContent;

  const handleValidate = async () => {
    setBusy(true);
    setError(null);
    setSavedNotice(null);
    try {
      const res = await onValidate(content);
      setValidation(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Validation request failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleSave = async () => {
    setBusy(true);
    setError(null);
    setSavedNotice(null);
    try {
      const res = await onSave(content);
      setValidation(res);
      setSavedNotice(`Saved ${res.rule_count} rules to ${path} and hot-reloaded Stage 1 classifier.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save sources.yaml.');
    } finally {
      setBusy(false);
    }
  };

  const handleReset = async () => {
    setBusy(true);
    setError(null);
    setSavedNotice(null);
    try {
      const nextContent = await onReset();
      setContent(nextContent);
      setValidation(null);
      setConfirmReset(false);
      setSavedNotice('Restored bundled starter sources.yaml rules.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reset sources.yaml.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 border-b border-zinc-800/80 pb-5 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="font-editorial text-3xl font-medium text-white">
            Sources Rules (sources.yaml)
          </h2>
          <p className="mt-1.5 text-sm text-zinc-400">
            Edit and validate Stage 1 classification rules directly in the browser. Changes hot-reload into the download staging pipeline immediately.
          </p>
          <div className="mt-2 font-mono text-xs text-zinc-500">
            {path} · {ruleCount} active rule(s){isDirty ? ' · unsaved changes' : ''}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleValidate()}
            className="inline-flex items-center gap-2 rounded-lg border border-zinc-700 bg-[#121215] px-3.5 py-2 text-xs font-medium text-zinc-200 hover:border-zinc-500 hover:text-white disabled:opacity-50"
          >
            <FileCode2 className="h-3.5 w-3.5" />
            <span>Validate YAML</span>
          </button>

          <button
            type="button"
            disabled={busy}
            onClick={() => void handleSave()}
            className="inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-xs font-medium text-white hover:bg-rose-500 disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" />
            <span>Save & Reload</span>
          </button>
        </div>
      </div>

      {!backendConnected && (
        <div className="rounded-lg border border-zinc-800 bg-[#121215] px-4 py-3 text-xs text-zinc-400">
          Preview mode: YAML validation and saves operate locally in memory. Connect via Docker to write directly to <span className="font-mono text-zinc-300">/config/sources.yaml</span>.
        </div>
      )}

      {/* Validation & status banners */}
      {savedNotice && (
        <div className="flex items-start gap-2.5 rounded-lg border border-emerald-500/30 bg-emerald-950/20 px-4 py-3 text-xs text-emerald-200">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
          <span>{savedNotice}</span>
        </div>
      )}

      {error && (
        <div className="flex items-start gap-2.5 rounded-lg border border-rose-500/40 bg-rose-950/25 px-4 py-3 text-xs text-rose-200">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {validation && (
        <div
          className={`rounded-lg border px-4 py-3 text-xs ${
            validation.valid
              ? 'border-emerald-500/30 bg-emerald-950/15 text-emerald-200'
              : 'border-rose-500/40 bg-rose-950/25 text-rose-200'
          }`}
        >
          <div className="font-medium">
            {validation.valid
              ? `Valid YAML — ${validation.rule_count} rule(s) compiled cleanly.`
              : `Validation failed (${validation.errors.length} error(s)):`}
          </div>
          {validation.errors.length > 0 && (
            <ul className="mt-2 list-disc space-y-1 pl-5 font-mono text-[11px]">
              {validation.errors.map((err, idx) => (
                <li key={idx}>{err}</li>
              ))}
            </ul>
          )}
          {validation.warnings.length > 0 && (
            <ul className="mt-2 list-disc space-y-1 pl-5 font-mono text-[11px] text-amber-300">
              {validation.warnings.map((warn, idx) => (
                <li key={idx}>{warn}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Monospace YAML Editor */}
      <div className="overflow-hidden rounded-xl border border-zinc-800 bg-[#09090B]">
        <div className="flex items-center justify-between border-b border-zinc-800/80 bg-[#121215] px-4 py-2 text-[11px] font-mono text-zinc-500">
          <span>sources.yaml</span>
          <span>{content.split('\n').length} lines</span>
        </div>
        <textarea
          value={content}
          onChange={(e) => setContent(e.target.value)}
          spellCheck={false}
          rows={22}
          aria-label="sources.yaml editor"
          className="w-full resize-y bg-[#09090B] px-4 py-3.5 font-mono text-xs leading-6 text-zinc-200 focus:outline-none"
        />
      </div>

      {/* Reset to defaults with inline confirmation */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-zinc-800/80 pt-4">
        <p className="text-xs text-zinc-500">
          Starter rules include Playboy, Sports Illustrated, Vogue, Maxim, Instagram, Twitter/X, Reddit subreddits, and Red Carpet events.
        </p>

        {!confirmReset ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => setConfirmReset(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 px-3 py-1.5 text-xs text-zinc-400 hover:border-zinc-700 hover:text-zinc-200"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            <span>Reset to Defaults</span>
          </button>
        ) : (
          <div className="flex items-center gap-2 text-xs">
            <span className="text-amber-300">Overwrite custom rules?</span>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleReset()}
              className="rounded-md bg-rose-600 px-3 py-1 font-medium text-white hover:bg-rose-500"
            >
              Confirm Reset
            </button>
            <button
              type="button"
              onClick={() => setConfirmReset(false)}
              className="rounded-md border border-zinc-800 px-3 py-1 text-zinc-400 hover:text-zinc-200"
            >
              Cancel
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
