import { useEffect, useState, type FormEvent } from 'react';
import {
  AlertCircle,
  Check,
  Film,
  KeyRound,
  Loader2,
  Plug,
  Radar,
  Save,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import type {
  IntegrationsConfigResponse,
  IntegrationsConfigUpdatePayload,
  IntegrationTestRequest,
  IntegrationTestResponse,
} from '../types/centerfold';

interface IntegrationsSettingsViewProps {
  config: IntegrationsConfigResponse;
  backendConnected: boolean;
  onSaveConfig: (payload: IntegrationsConfigUpdatePayload) => Promise<IntegrationsConfigResponse>;
  onTestStash: (payload?: IntegrationTestRequest) => Promise<IntegrationTestResponse>;
  onTestWhisparr: (payload?: IntegrationTestRequest) => Promise<IntegrationTestResponse>;
}

export function IntegrationsSettingsView({
  config,
  backendConnected,
  onSaveConfig,
  onTestStash,
  onTestWhisparr,
}: IntegrationsSettingsViewProps) {
  // Stash form state
  const [stashEnabled, setStashEnabled] = useState(config.stash.enabled);
  const [stashUrl, setStashUrl] = useState(config.stash.url);
  const [stashKeyInput, setStashKeyInput] = useState('');
  const [stashClearKey, setStashClearKey] = useState(false);
  const [testingStash, setTestingStash] = useState(false);
  const [stashTestResult, setStashTestResult] = useState<IntegrationTestResponse | null>(null);

  // Whisparr form state
  const [whisparrEnabled, setWhisparrEnabled] = useState(config.whisparr.enabled);
  const [whisparrUrl, setWhisparrUrl] = useState(config.whisparr.url);
  const [whisparrKeyInput, setWhisparrKeyInput] = useState('');
  const [whisparrClearKey, setWhisparrClearKey] = useState(false);
  const [whisparrRootFolder, setWhisparrRootFolder] = useState(config.whisparr.root_folder_path);
  const [whisparrQualityId, setWhisparrQualityId] = useState<string>(
    config.whisparr.quality_profile_id ? String(config.whisparr.quality_profile_id) : '',
  );
  const [testingWhisparr, setTestingWhisparr] = useState(false);
  const [whisparrTestResult, setWhisparrTestResult] = useState<IntegrationTestResponse | null>(null);

  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    setStashEnabled(config.stash.enabled);
    setStashUrl(config.stash.url);
    setWhisparrEnabled(config.whisparr.enabled);
    setWhisparrUrl(config.whisparr.url);
    setWhisparrRootFolder(config.whisparr.root_folder_path);
    setWhisparrQualityId(
      config.whisparr.quality_profile_id ? String(config.whisparr.quality_profile_id) : '',
    );
  }, [config]);

  const handleTestStash = async () => {
    setTestingStash(true);
    setStashTestResult(null);
    try {
      const res = await onTestStash({
        url: stashUrl.trim() || undefined,
        api_key: stashKeyInput.trim() || undefined,
      });
      setStashTestResult(res);
    } catch (err) {
      setStashTestResult({
        integration_key: 'stash',
        ok: false,
        message: err instanceof Error ? err.message : 'Stash connection test failed.',
        version: null,
        latency_ms: null,
        details: {},
      });
    } finally {
      setTestingStash(false);
    }
  };

  const handleTestWhisparr = async () => {
    setTestingWhisparr(true);
    setWhisparrTestResult(null);
    try {
      const res = await onTestWhisparr({
        url: whisparrUrl.trim() || undefined,
        api_key: whisparrKeyInput.trim() || undefined,
      });
      setWhisparrTestResult(res);
      const folders = Array.isArray(res.details?.root_folders)
        ? (res.details.root_folders as string[])
        : [];
      const profiles = Array.isArray(res.details?.quality_profiles)
        ? (res.details.quality_profiles as Array<{ id: number; name: string }>)
        : [];
      if (!whisparrRootFolder && folders.length > 0) {
        setWhisparrRootFolder(folders[0]);
      }
      if (!whisparrQualityId && profiles.length > 0) {
        setWhisparrQualityId(String(profiles[0].id));
      }
    } catch (err) {
      setWhisparrTestResult({
        integration_key: 'whisparr',
        ok: false,
        message: err instanceof Error ? err.message : 'Whisparr connection test failed.',
        version: null,
        latency_ms: null,
        details: {},
      });
    } finally {
      setTestingWhisparr(false);
    }
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setErrorMsg(null);
    setSavedNotice(null);

    const parsedQualityId = whisparrQualityId.trim() ? Number(whisparrQualityId.trim()) : null;
    if (parsedQualityId !== null && (!Number.isInteger(parsedQualityId) || parsedQualityId < 1)) {
      setErrorMsg('Whisparr Quality Profile ID must be a positive integer.');
      setSaving(false);
      return;
    }

    const payload: IntegrationsConfigUpdatePayload = {
      stash: {
        enabled: stashEnabled,
        url: stashUrl.trim(),
        ...(stashClearKey
          ? { clear_api_key: true }
          : stashKeyInput.trim()
            ? { api_key: stashKeyInput.trim() }
            : {}),
      },
      whisparr: {
        enabled: whisparrEnabled,
        url: whisparrUrl.trim(),
        root_folder_path: whisparrRootFolder.trim(),
        quality_profile_id: parsedQualityId,
        ...(whisparrClearKey
          ? { clear_api_key: true }
          : whisparrKeyInput.trim()
            ? { api_key: whisparrKeyInput.trim() }
            : {}),
      },
    };

    try {
      await onSaveConfig(payload);
      setStashKeyInput('');
      setStashClearKey(false);
      setWhisparrKeyInput('');
      setWhisparrClearKey(false);
      setSavedNotice(
        backendConnected
          ? `Saved external integration credentials atomically to ${config.path} (permissions 0600).`
          : 'Saved external integration settings in preview workspace.',
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save integration settings.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-8">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="font-editorial text-2xl font-semibold text-white">
            External Companion Integrations
          </h2>
          <p className="mt-1 text-sm text-zinc-400">
            Connect self-hosted Stash and Whisparr instances to stream local scenes without
            duplicating files and manage performer monitoring directly from Person Profiles. Keys
            stay on the server inside <span className="font-mono text-zinc-300">{config.path}</span>.
          </p>
        </div>

        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-rose-600 px-5 py-2.5 text-xs font-medium text-white transition-colors hover:bg-rose-500 disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5" />
          {saving ? 'Saving...' : 'Save Integration Settings'}
        </button>
      </div>

      {savedNotice && (
        <div className="flex items-center gap-2.5 rounded-xl border border-emerald-500/30 bg-emerald-950/25 px-4 py-3 text-xs text-emerald-200">
          <Check className="h-4 w-4 shrink-0 text-emerald-400" />
          <span>{savedNotice}</span>
        </div>
      )}

      {errorMsg && (
        <div className="flex items-center gap-2.5 rounded-xl border border-rose-500/35 bg-rose-950/30 px-4 py-3 text-xs text-rose-200">
          <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{errorMsg}</span>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Stash GraphQL Integration Card */}
        <section className="flex flex-col justify-between rounded-xl border border-zinc-800/80 bg-[#121215] p-6 space-y-6">
          <div className="space-y-5">
            <div className="flex items-start justify-between gap-4">
              <div className="flex items-start gap-3">
                <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-zinc-800 bg-[#09090B] text-rose-400">
                  <Film className="h-4 w-4" />
                </div>
                <div>
                  <h3 className="text-base font-semibold text-white">Stash — GraphQL (/graphql)</h3>
                  <p className="mt-1 text-xs text-zinc-400">
                    Matches subjects via <span className="font-mono text-zinc-300">stash_id</span>,{' '}
                    <span className="font-mono text-zinc-300">stashdb_id</span>, or aliases and adds
                    a <strong className="font-medium text-zinc-200">Local Scenes (Stash)</strong>{' '}
                    tab to Person Profiles with zero file duplication.
                  </p>
                </div>
              </div>
              <label className="inline-flex shrink-0 cursor-pointer items-center gap-2 text-xs font-medium text-zinc-300">
                <input
                  type="checkbox"
                  checked={stashEnabled}
                  onChange={(e) => setStashEnabled(e.target.checked)}
                  className="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
                />
                Enabled
              </label>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="stash-url" className="block text-xs font-medium text-zinc-300">
                Stash Server URL
              </label>
              <input
                id="stash-url"
                type="url"
                value={stashUrl}
                onChange={(e) => setStashUrl(e.target.value)}
                placeholder="http://stash:9999 or http://192.168.1.50:9999"
                className="w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3.5 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
              />
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs">
                <label htmlFor="stash-api-key" className="font-medium text-zinc-300">
                  Stash API Key (Optional if auth disabled)
                </label>
                {config.stash.has_api_key && !stashClearKey ? (
                  <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-emerald-400">
                    <ShieldCheck className="h-3.5 w-3.5" />
                    Stored ({config.stash.api_key_hint})
                  </span>
                ) : (
                  <span className="font-mono text-[11px] text-zinc-500">Not set</span>
                )}
              </div>

              <div className="flex gap-2">
                <div className="relative flex-1">
                  <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-500" />
                  <input
                    id="stash-api-key"
                    type="password"
                    autoComplete="off"
                    value={stashKeyInput}
                    onChange={(e) => {
                      setStashKeyInput(e.target.value);
                      if (stashClearKey) setStashClearKey(false);
                    }}
                    placeholder={
                      config.stash.has_api_key && !stashClearKey
                        ? 'Leave blank to keep stored key, or enter new key...'
                        : 'Paste Stash ApiKey from Settings -> Security...'
                    }
                    className="w-full rounded-lg border border-zinc-800 bg-[#09090B] py-2 pl-9 pr-3 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                  />
                </div>
                {config.stash.has_api_key && !stashClearKey && (
                  <button
                    type="button"
                    onClick={() => {
                      setStashClearKey(true);
                      setStashKeyInput('');
                    }}
                    className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 px-3 py-2 text-xs text-zinc-400 hover:border-rose-500/50 hover:text-rose-300"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Clear
                  </button>
                )}
              </div>
            </div>
          </div>

          <div className="space-y-3 border-t border-zinc-800/70 pt-4">
            <div className="flex items-center justify-between gap-3">
              <span className="font-mono text-[11px] text-zinc-500">POST /graphql</span>
              <button
                type="button"
                disabled={testingStash || !stashUrl.trim()}
                onClick={() => void handleTestStash()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-3.5 py-2 text-xs font-medium text-zinc-100 transition-colors hover:border-zinc-600 hover:bg-zinc-800 disabled:opacity-40"
              >
                {testingStash ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Plug className="h-3.5 w-3.5 text-rose-400" />
                )}
                Test Connection
              </button>
            </div>

            {stashTestResult && (
              <div
                className={`rounded-lg border px-3.5 py-2.5 text-xs ${
                  stashTestResult.ok
                    ? 'border-emerald-500/30 bg-emerald-950/25 text-emerald-200'
                    : 'border-rose-500/35 bg-rose-950/25 text-rose-200'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{stashTestResult.message}</span>
                  {stashTestResult.latency_ms !== null && (
                    <span className="font-mono text-[11px] opacity-80">
                      {stashTestResult.latency_ms}ms
                    </span>
                  )}
                </div>
              </div>
            )}
          </div>
        </section>

        {/* Whisparr v3 REST Integration Card */}
        <section className="flex flex-col justify-between rounded-xl border border-zinc-800/80 bg-[#121215] p-6 space-y-6">
          <div className="space-y-5">
            <div className="flex items-start justify-between gap-4">
              <div className="flex items-start gap-3">
                <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-zinc-800 bg-[#09090B] text-sky-400">
                  <Radar className="h-4 w-4" />
                </div>
                <div>
                  <h3 className="text-base font-semibold text-white">
                    Whisparr — REST API (/api/v3/)
                  </h3>
                  <p className="mt-1 text-xs text-zinc-400">
                    Shows monitoring status on Person Profiles with one-click{' '}
                    <strong className="font-medium text-zinc-200">Add &amp; Monitor</strong> and{' '}
                    <strong className="font-medium text-zinc-200">Missing Scene Search</strong>{' '}
                    actions.
                  </p>
                </div>
              </div>
              <label className="inline-flex shrink-0 cursor-pointer items-center gap-2 text-xs font-medium text-zinc-300">
                <input
                  type="checkbox"
                  checked={whisparrEnabled}
                  onChange={(e) => setWhisparrEnabled(e.target.checked)}
                  className="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
                />
                Enabled
              </label>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="whisparr-url" className="block text-xs font-medium text-zinc-300">
                Whisparr Server URL
              </label>
              <input
                id="whisparr-url"
                type="url"
                value={whisparrUrl}
                onChange={(e) => setWhisparrUrl(e.target.value)}
                placeholder="http://whisparr:6969 or http://192.168.1.50:6969"
                className="w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3.5 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
              />
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs">
                <label htmlFor="whisparr-api-key" className="font-medium text-zinc-300">
                  Whisparr API Key
                </label>
                {config.whisparr.has_api_key && !whisparrClearKey ? (
                  <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-emerald-400">
                    <ShieldCheck className="h-3.5 w-3.5" />
                    Stored ({config.whisparr.api_key_hint})
                  </span>
                ) : (
                  <span className="font-mono text-[11px] text-zinc-500">Required</span>
                )}
              </div>

              <div className="flex gap-2">
                <div className="relative flex-1">
                  <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-500" />
                  <input
                    id="whisparr-api-key"
                    type="password"
                    autoComplete="off"
                    value={whisparrKeyInput}
                    onChange={(e) => {
                      setWhisparrKeyInput(e.target.value);
                      if (whisparrClearKey) setWhisparrClearKey(false);
                    }}
                    placeholder={
                      config.whisparr.has_api_key && !whisparrClearKey
                        ? 'Leave blank to keep stored key, or enter new key...'
                        : 'Paste Whisparr API key from Settings -> General...'
                    }
                    className="w-full rounded-lg border border-zinc-800 bg-[#09090B] py-2 pl-9 pr-3 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                  />
                </div>
                {config.whisparr.has_api_key && !whisparrClearKey && (
                  <button
                    type="button"
                    onClick={() => {
                      setWhisparrClearKey(true);
                      setWhisparrKeyInput('');
                    }}
                    className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 px-3 py-2 text-xs text-zinc-400 hover:border-rose-500/50 hover:text-rose-300"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Clear
                  </button>
                )}
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <label htmlFor="whisparr-root-folder" className="block text-[11px] font-medium text-zinc-400">
                  Default Root Folder (Optional)
                </label>
                <input
                  id="whisparr-root-folder"
                  type="text"
                  value={whisparrRootFolder}
                  onChange={(e) => setWhisparrRootFolder(e.target.value)}
                  placeholder="Auto-detect first root folder"
                  className="w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-1.5 font-mono text-xs text-zinc-200 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="whisparr-quality-id" className="block text-[11px] font-medium text-zinc-400">
                  Quality Profile ID (Optional)
                </label>
                <input
                  id="whisparr-quality-id"
                  type="text"
                  inputMode="numeric"
                  value={whisparrQualityId}
                  onChange={(e) => setWhisparrQualityId(e.target.value)}
                  placeholder="Auto-detect first profile"
                  className="w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-1.5 font-mono text-xs text-zinc-200 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                />
              </div>
            </div>
          </div>

          <div className="space-y-3 border-t border-zinc-800/70 pt-4">
            <div className="flex items-center justify-between gap-3">
              <span className="font-mono text-[11px] text-zinc-500">GET /api/v3/system/status</span>
              <button
                type="button"
                disabled={testingWhisparr || !whisparrUrl.trim()}
                onClick={() => void handleTestWhisparr()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-3.5 py-2 text-xs font-medium text-zinc-100 transition-colors hover:border-zinc-600 hover:bg-zinc-800 disabled:opacity-40"
              >
                {testingWhisparr ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Plug className="h-3.5 w-3.5 text-sky-400" />
                )}
                Test Connection
              </button>
            </div>

            {whisparrTestResult && (
              <div
                className={`rounded-lg border px-3.5 py-2.5 text-xs ${
                  whisparrTestResult.ok
                    ? 'border-emerald-500/30 bg-emerald-950/25 text-emerald-200'
                    : 'border-rose-500/35 bg-rose-950/25 text-rose-200'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{whisparrTestResult.message}</span>
                  {whisparrTestResult.latency_ms !== null && (
                    <span className="font-mono text-[11px] opacity-80">
                      {whisparrTestResult.latency_ms}ms
                    </span>
                  )}
                </div>
              </div>
            )}
          </div>
        </section>
      </div>
    </form>
  );
}
