import React, { useRef, useState } from 'react';
import { CheckCircle2, KeyRound, ShieldAlert, Trash2, Upload } from 'lucide-react';
import type { CookiesStatusResponse } from '../types/centerfold';

interface CookiesSettingsViewProps {
  status: CookiesStatusResponse;
  backendConnected: boolean;
  onSaveCookies: (content: string) => Promise<CookiesStatusResponse>;
  onDeleteCookies: () => Promise<CookiesStatusResponse>;
}

export function CookiesSettingsView({
  status,
  backendConnected,
  onSaveCookies,
  onDeleteCookies,
}: CookiesSettingsViewProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [pastedContent, setPastedContent] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmRemove, setConfirmRemove] = useState(false);

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    setNotice(null);
    if (file.size > 2 * 1024 * 1024) {
      setError('File exceeds 2 MB limit.');
      return;
    }
    const text = await file.text();
    setPastedContent(text);
    setNotice(`Loaded ${file.name} (${file.size.toLocaleString()} bytes). Review and click Save to install.`);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pastedContent.trim()) {
      setError('Upload a cookies.txt file or paste Netscape-format cookies first.');
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await onSaveCookies(pastedContent);
      setPastedContent('');
      setNotice(
        `Saved ${updated.cookie_count} cookies across ${updated.domain_count} domain(s) to ${updated.path} (mode 0600).`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to validate or save cookies.txt.');
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await onDeleteCookies();
      setConfirmRemove(false);
      setNotice('Removed /config/cookies.txt.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to remove cookies.txt.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="border-b border-zinc-800/80 pb-5">
        <h2 className="font-editorial text-3xl font-medium text-white">
          Cookies Authentication (cookies.txt)
        </h2>
        <p className="mt-1.5 text-sm text-zinc-400">
          Automatically passed via <span className="font-mono text-zinc-300">--cookies /config/cookies.txt</span> to both gallery-dl and yt-dlp when present. Existing cookie values are never echoed back to the browser.
        </p>
      </div>

      {!backendConnected && (
        <div className="rounded-lg border border-zinc-800 bg-[#121215] px-4 py-3 text-xs text-zinc-400">
          Preview mode: cookie validation runs locally. Start via Docker to persist <span className="font-mono text-zinc-300">/config/cookies.txt</span> on disk with <span className="font-mono">0600</span> permissions.
        </div>
      )}

      {/* Current Status Card */}
      <div className="rounded-xl border border-zinc-800/80 bg-[#121215] p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2 text-sm font-medium text-white">
              <KeyRound className={`h-4 w-4 ${status.exists ? 'text-emerald-400' : 'text-zinc-500'}`} />
              <span>{status.exists ? 'Active cookies.txt installed' : 'No cookies.txt configured'}</span>
            </div>
            <div className="font-mono text-xs text-zinc-400">
              {status.path}
              {status.exists && (
                <>
                  {' '}
                  · {status.cookie_count} cookies · {status.domain_count} domains ·{' '}
                  {(status.size_bytes / 1024).toFixed(1)} KB
                </>
              )}
            </div>
            {status.modified_at && (
              <div className="font-mono text-[11px] text-zinc-500">
                Updated {status.modified_at}
              </div>
            )}
          </div>

          {status.exists && (
            <div>
              {!confirmRemove ? (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setConfirmRemove(true)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 px-3 py-1.5 text-xs text-zinc-400 hover:border-rose-500/40 hover:text-rose-300"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  <span>Remove File</span>
                </button>
              ) : (
                <div className="flex items-center gap-2 text-xs">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDelete()}
                    className="rounded-md bg-rose-600 px-3 py-1 font-medium text-white hover:bg-rose-500"
                  >
                    Confirm Delete
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmRemove(false)}
                    className="rounded-md border border-zinc-800 px-3 py-1 text-zinc-400"
                  >
                    Cancel
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        {status.domains.length > 0 && (
          <div className="mt-4 border-t border-zinc-800/80 pt-3">
            <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
              Authenticated Domains ({status.domain_count})
            </div>
            <div className="mt-1.5 font-mono text-xs leading-relaxed text-zinc-300">
              {status.domains.join(' · ')}
            </div>
          </div>
        )}
      </div>

      {notice && (
        <div className="flex items-start gap-2.5 rounded-lg border border-emerald-500/30 bg-emerald-950/20 px-4 py-3 text-xs text-emerald-200">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
          <span>{notice}</span>
        </div>
      )}

      {error && (
        <div className="flex items-start gap-2.5 rounded-lg border border-rose-500/40 bg-rose-950/25 px-4 py-3 text-xs text-rose-200">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {/* Upload or Paste Form */}
      <form onSubmit={handleSave} className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <label htmlFor="cookies-paste-textarea" className="text-xs font-medium uppercase tracking-wider text-zinc-400">
            Upload or Paste Netscape cookies.txt
          </label>
          <div>
            <input
              ref={fileInputRef}
              type="file"
              accept=".txt,text/plain"
              onChange={(e) => void handleFileChange(e)}
              className="hidden"
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-2 rounded-lg border border-zinc-700 bg-[#121215] px-3.5 py-1.5 text-xs font-medium text-zinc-200 hover:border-zinc-500 hover:text-white"
            >
              <Upload className="h-3.5 w-3.5" />
              <span>Choose cookies.txt File</span>
            </button>
          </div>
        </div>

        <textarea
          id="cookies-paste-textarea"
          rows={10}
          value={pastedContent}
          onChange={(e) => setPastedContent(e.target.value)}
          spellCheck={false}
          placeholder={
            '# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t1893456000\tsessionid\t<value>\n.reddit.com\tTRUE\t/\tTRUE\t1893456000\treddit_session\t<value>'
          }
          className="w-full rounded-xl border border-zinc-800 bg-[#09090B] px-4 py-3 font-mono text-xs leading-relaxed text-zinc-200 placeholder:text-zinc-600 focus:border-zinc-600 focus:outline-none"
        />

        <div className="flex items-center justify-between gap-4">
          <p className="text-xs text-zinc-500">
            Stored strictly in <span className="font-mono">/config/cookies.txt</span> (never inside <span className="font-mono">/media</span>).
          </p>
          <button
            type="submit"
            disabled={busy || !pastedContent.trim()}
            className="inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-xs font-medium text-white hover:bg-rose-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <KeyRound className="h-3.5 w-3.5" />
            <span>{busy ? 'Saving...' : 'Save to /config/cookies.txt'}</span>
          </button>
        </div>
      </form>
    </div>
  );
}
