import { useEffect, useState, type FormEvent } from 'react';
import {
  AlertCircle,
  Check,
  KeyRound,
  Plus,
  Save,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import type {
  ProvidersConfigResponse,
  ProvidersConfigUpdatePayload,
} from '../types/centerfold';

interface ProvidersSettingsViewProps {
  config: ProvidersConfigResponse;
  backendConnected: boolean;
  onSaveConfig: (payload: ProvidersConfigUpdatePayload) => Promise<ProvidersConfigResponse>;
}

const SUGGESTED_SUBREDDITS = [
  'gentlemanboners',
  'OldSchoolCool',
  'celebs',
  'portraits',
  'HumanPorn',
  'ladyladyboners',
];

export function ProvidersSettingsView({
  config,
  backendConnected,
  onSaveConfig,
}: ProvidersSettingsViewProps) {
  // TMDB local form state
  const [tmdbEnabled, setTmdbEnabled] = useState(config.tmdb.enabled);
  const [tmdbKeyInput, setTmdbKeyInput] = useState('');
  const [tmdbClearKey, setTmdbClearKey] = useState(false);
  const [tmdbIncludeAdult, setTmdbIncludeAdult] = useState(config.tmdb.include_adult);

  // StashDB local form state
  const [stashEnabled, setStashEnabled] = useState(config.stashdb.enabled);
  const [stashKeyInput, setStashKeyInput] = useState('');
  const [stashClearKey, setStashClearKey] = useState(false);
  const [stashEndpoint, setStashEndpoint] = useState(config.stashdb.endpoint);

  // Reddit Visual Feed local form state
  const [redditEnabled, setRedditEnabled] = useState(config.reddit.enabled);
  const [subreddits, setSubreddits] = useState<string[]>(config.reddit.subreddits);
  const [newSubInput, setNewSubInput] = useState('');
  const [timeframe, setTimeframe] = useState<'day' | 'week' | 'month' | 'year'>(
    config.reddit.timeframe,
  );
  const [postsPerSub, setPostsPerSub] = useState(config.reddit.posts_per_subreddit);

  // Babepedia local form state
  const [babepediaEnabled, setBabepediaEnabled] = useState(config.babepedia?.enabled ?? true);
  const [babepediaRateLimit, setBabepediaRateLimit] = useState(
    config.babepedia?.rate_limit_sec ?? 1.5,
  );
  const [babepediaCacheTtl, setBabepediaCacheTtl] = useState(
    config.babepedia?.cache_ttl_hours ?? 24,
  );

  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    setTmdbEnabled(config.tmdb.enabled);
    setTmdbIncludeAdult(config.tmdb.include_adult);
    setStashEnabled(config.stashdb.enabled);
    setStashEndpoint(config.stashdb.endpoint);
    setRedditEnabled(config.reddit.enabled);
    setSubreddits(config.reddit.subreddits);
    setTimeframe(config.reddit.timeframe);
    setPostsPerSub(config.reddit.posts_per_subreddit);
    setBabepediaEnabled(config.babepedia?.enabled ?? true);
    setBabepediaRateLimit(config.babepedia?.rate_limit_sec ?? 1.5);
    setBabepediaCacheTtl(config.babepedia?.cache_ttl_hours ?? 24);
  }, [config]);

  const handleAddSubreddit = () => {
    const cleaned = newSubInput.trim().replace(/^r\//i, '').replace(/^\/+|\/+$/g, '');
    if (!cleaned) return;
    if (!/^[A-Za-z0-9_]{2,32}$/.test(cleaned)) {
      setErrorMsg('Subreddit names must be 2–32 letters, numbers, or underscores without spaces.');
      return;
    }
    setErrorMsg(null);
    if (!subreddits.some((s) => s.toLowerCase() === cleaned.toLowerCase())) {
      setSubreddits((prev) => [...prev, cleaned]);
    }
    setNewSubInput('');
  };

  const handleRemoveSubreddit = (name: string) => {
    setSubreddits((prev) => prev.filter((s) => s !== name));
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setErrorMsg(null);
    setSavedNotice(null);

    const payload: ProvidersConfigUpdatePayload = {
      tmdb: {
        enabled: tmdbEnabled,
        include_adult: tmdbIncludeAdult,
        ...(tmdbClearKey
          ? { clear_api_key: true }
          : tmdbKeyInput.trim()
            ? { api_key: tmdbKeyInput.trim() }
            : {}),
      },
      stashdb: {
        enabled: stashEnabled,
        endpoint: stashEndpoint.trim() || 'https://stashdb.org/graphql',
        ...(stashClearKey
          ? { clear_api_key: true }
          : stashKeyInput.trim()
            ? { api_key: stashKeyInput.trim() }
            : {}),
      },
      reddit: {
        enabled: redditEnabled,
        subreddits,
        timeframe,
        posts_per_subreddit: postsPerSub,
      },
      babepedia: {
        enabled: babepediaEnabled,
        rate_limit_sec: babepediaRateLimit,
        cache_ttl_hours: babepediaCacheTtl,
      },
    };

    try {
      await onSaveConfig(payload);
      setTmdbKeyInput('');
      setTmdbClearKey(false);
      setStashKeyInput('');
      setStashClearKey(false);
      setSavedNotice(
        backendConnected
          ? `Saved provider settings atomically to ${config.path} (permissions 0600).`
          : 'Saved provider settings in preview workspace.',
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save provider configuration.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-8">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="font-editorial text-2xl font-semibold text-white">
            Discovery &amp; Metadata Providers
          </h2>
          <p className="mt-1 text-sm text-zinc-400">
            Configure API keys, toggle providers on or off, and choose subreddits for the Discover
            tab. Keys are stored exclusively inside <span className="font-mono text-zinc-300">{config.path}</span>{' '}
            and never echoed back in full.
          </p>
        </div>

        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center justify-center gap-2 rounded-lg bg-rose-600 px-5 py-2.5 text-xs font-medium text-white transition-colors hover:bg-rose-500 disabled:opacity-50"
        >
          <Save className="h-3.5 w-3.5" />
          {saving ? 'Saving...' : 'Save Provider Settings'}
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
        {/* TMDB Provider Card */}
        <section className="flex flex-col justify-between rounded-xl border border-zinc-800/80 bg-[#121215] p-6">
          <div className="space-y-5">
            <div className="flex items-start justify-between gap-4">
              <div>
                <h3 className="text-base font-semibold text-white">TMDB — Celebs &amp; Models</h3>
                <p className="mt-1 text-xs text-zinc-400">
                  Official REST API for trending people, multi-alias search, bios, portraits, and
                  linked Instagram / X handles.
                </p>
              </div>
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-zinc-300">
                <input
                  type="checkbox"
                  checked={tmdbEnabled}
                  onChange={(e) => setTmdbEnabled(e.target.checked)}
                  className="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
                />
                Enabled
              </label>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs">
                <label htmlFor="tmdb-api-key" className="font-medium text-zinc-300">
                  TMDB API Key (v3) or Read Access Token (v4)
                </label>
                {config.tmdb.has_api_key && !tmdbClearKey ? (
                  <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-emerald-400">
                    <ShieldCheck className="h-3.5 w-3.5" />
                    Stored ({config.tmdb.api_key_hint})
                  </span>
                ) : (
                  <span className="font-mono text-[11px] text-zinc-500">Not configured</span>
                )}
              </div>

              <div className="flex gap-2">
                <div className="relative flex-1">
                  <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-500" />
                  <input
                    id="tmdb-api-key"
                    type="password"
                    autoComplete="off"
                    value={tmdbKeyInput}
                    onChange={(e) => {
                      setTmdbKeyInput(e.target.value);
                      if (tmdbClearKey) setTmdbClearKey(false);
                    }}
                    placeholder={
                      config.tmdb.has_api_key && !tmdbClearKey
                        ? 'Leave blank to keep stored key, or enter new key...'
                        : 'Paste your TMDB API key...'
                    }
                    className="w-full rounded-lg border border-zinc-800 bg-[#09090B] py-2 pl-9 pr-3 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                  />
                </div>
                {config.tmdb.has_api_key && !tmdbClearKey && (
                  <button
                    type="button"
                    onClick={() => {
                      setTmdbClearKey(true);
                      setTmdbKeyInput('');
                    }}
                    title="Clear stored TMDB API key"
                    className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 px-3 py-2 text-xs text-zinc-400 hover:border-rose-500/50 hover:text-rose-300"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Clear
                  </button>
                )}
              </div>
            </div>

            <label className="flex cursor-pointer items-center gap-2.5 text-xs text-zinc-300">
              <input
                type="checkbox"
                checked={tmdbIncludeAdult}
                onChange={(e) => setTmdbIncludeAdult(e.target.checked)}
                className="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
              />
              Include adult results in TMDB person search
            </label>
          </div>
        </section>

        {/* StashDB Provider Card */}
        <section className="flex flex-col justify-between rounded-xl border border-zinc-800/80 bg-[#121215] p-6">
          <div className="space-y-5">
            <div className="flex items-start justify-between gap-4">
              <div>
                <h3 className="text-base font-semibold text-white">StashDB — Adult GraphQL</h3>
                <p className="mt-1 text-xs text-zinc-400">
                  GraphQL performer search, aliases, high-resolution portrait selection, and
                  recent/trending performers.
                </p>
              </div>
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-zinc-300">
                <input
                  type="checkbox"
                  checked={stashEnabled}
                  onChange={(e) => setStashEnabled(e.target.checked)}
                  className="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
                />
                Enabled
              </label>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs">
                <label htmlFor="stashdb-api-key" className="font-medium text-zinc-300">
                  StashDB API Key
                </label>
                {config.stashdb.has_api_key && !stashClearKey ? (
                  <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-emerald-400">
                    <ShieldCheck className="h-3.5 w-3.5" />
                    Stored ({config.stashdb.api_key_hint})
                  </span>
                ) : (
                  <span className="font-mono text-[11px] text-zinc-500">Not configured</span>
                )}
              </div>

              <div className="flex gap-2">
                <div className="relative flex-1">
                  <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-500" />
                  <input
                    id="stashdb-api-key"
                    type="password"
                    autoComplete="off"
                    value={stashKeyInput}
                    onChange={(e) => {
                      setStashKeyInput(e.target.value);
                      if (stashClearKey) setStashClearKey(false);
                    }}
                    placeholder={
                      config.stashdb.has_api_key && !stashClearKey
                        ? 'Leave blank to keep stored key, or enter new key...'
                        : 'Paste your StashDB API key...'
                    }
                    className="w-full rounded-lg border border-zinc-800 bg-[#09090B] py-2 pl-9 pr-3 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                  />
                </div>
                {config.stashdb.has_api_key && !stashClearKey && (
                  <button
                    type="button"
                    onClick={() => {
                      setStashClearKey(true);
                      setStashKeyInput('');
                    }}
                    title="Clear stored StashDB API key"
                    className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 px-3 py-2 text-xs text-zinc-400 hover:border-rose-500/50 hover:text-rose-300"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Clear
                  </button>
                )}
              </div>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="stashdb-endpoint" className="block text-xs font-medium text-zinc-300">
                GraphQL Endpoint
              </label>
              <input
                id="stashdb-endpoint"
                type="url"
                value={stashEndpoint}
                onChange={(e) => setStashEndpoint(e.target.value)}
                placeholder="https://stashdb.org/graphql"
                className="w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 focus:border-rose-500/70 focus:outline-none"
              />
            </div>
          </div>
        </section>
      </div>

      {/* Babepedia Provider Card */}
      <section className="rounded-xl border border-zinc-800/80 bg-[#121215] p-6 space-y-5">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h3 className="text-base font-semibold text-white">Babepedia — Models &amp; Glamour</h3>
            <p className="mt-1 text-xs text-zinc-400">
              Bridges mainstream models, glamour models, and adult performers via polite HTML
              fetching with local caching in{' '}
              <span className="font-mono text-zinc-300">/config/cache/providers/babepedia/</span>.
              No API key required.
            </p>
          </div>
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-zinc-300">
            <input
              type="checkbox"
              checked={babepediaEnabled}
              onChange={(e) => setBabepediaEnabled(e.target.checked)}
              className="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
            />
            Enabled
          </label>
        </div>

        <div className="grid grid-cols-1 gap-4 border-t border-zinc-800/70 pt-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label htmlFor="babepedia-rate-limit" className="block text-xs font-medium text-zinc-300">
              Polite Request Delay ({babepediaRateLimit.toFixed(1)}s between live requests)
            </label>
            <input
              id="babepedia-rate-limit"
              type="range"
              min={0.5}
              max={5.0}
              step={0.5}
              value={babepediaRateLimit}
              onChange={(e) => setBabepediaRateLimit(Number(e.target.value))}
              className="mt-2 w-full accent-rose-600"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="babepedia-cache-ttl" className="block text-xs font-medium text-zinc-300">
              Local HTML Cache TTL ({babepediaCacheTtl} hours)
            </label>
            <input
              id="babepedia-cache-ttl"
              type="range"
              min={1}
              max={168}
              step={1}
              value={babepediaCacheTtl}
              onChange={(e) => setBabepediaCacheTtl(Number(e.target.value))}
              className="mt-2 w-full accent-rose-600"
            />
          </div>
        </div>
      </section>

      {/* Reddit Visual Feed Card */}
      <section className="rounded-xl border border-zinc-800/80 bg-[#121215] p-6 space-y-5">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h3 className="text-base font-semibold text-white">Reddit Visual Discovery Feed</h3>
            <p className="mt-1 text-xs text-zinc-400">
              Pulls top visual posts from your chosen subreddits, extracts candidate names from post
              titles, and resolves them against enabled TMDB, Babepedia, or StashDB providers.
            </p>
          </div>
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-zinc-300">
            <input
              type="checkbox"
              checked={redditEnabled}
              onChange={(e) => setRedditEnabled(e.target.checked)}
              className="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
            />
            Enabled
          </label>
        </div>

        {/* Subreddit Tag Manager */}
        <div className="space-y-3">
          <label htmlFor="add-subreddit" className="block text-xs font-medium text-zinc-300">
            Discovery Subreddits ({subreddits.length})
          </label>

          <div className="flex flex-wrap gap-2">
            {subreddits.map((sub) => (
              <span
                key={sub}
                className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700/80 bg-[#09090B] px-3 py-1 font-mono text-xs text-zinc-200"
              >
                <span>r/{sub}</span>
                <button
                  type="button"
                  onClick={() => handleRemoveSubreddit(sub)}
                  aria-label={`Remove r/${sub}`}
                  className="text-zinc-500 hover:text-rose-400"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </span>
            ))}
            {subreddits.length === 0 && (
              <span className="text-xs text-zinc-500">No subreddits configured yet.</span>
            )}
          </div>

          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              id="add-subreddit"
              type="text"
              value={newSubInput}
              onChange={(e) => setNewSubInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  handleAddSubreddit();
                }
              }}
              placeholder="Add subreddit (e.g. OldSchoolCool or portraits)..."
              className="flex-1 rounded-lg border border-zinc-800 bg-[#09090B] px-3.5 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
            />
            <button
              type="button"
              onClick={handleAddSubreddit}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-4 py-2 text-xs font-medium text-zinc-200 hover:bg-zinc-800"
            >
              <Plus className="h-3.5 w-3.5" />
              Add Subreddit
            </button>
          </div>

          {/* Quick Add Presets */}
          <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-zinc-500">
            <span>Presets:</span>
            {SUGGESTED_SUBREDDITS.filter(
              (s) => !subreddits.some((cur) => cur.toLowerCase() === s.toLowerCase()),
            ).map((preset) => (
              <button
                key={preset}
                type="button"
                onClick={() => setSubreddits((prev) => [...prev, preset])}
                className="rounded border border-zinc-800 bg-[#09090B] px-2 py-0.5 font-mono text-zinc-400 hover:border-zinc-700 hover:text-zinc-200"
              >
                + r/{preset}
              </button>
            ))}
          </div>
        </div>

        {/* Timeframe & Posts per Subreddit */}
        <div className="grid grid-cols-1 gap-4 border-t border-zinc-800/70 pt-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label htmlFor="reddit-timeframe" className="block text-xs font-medium text-zinc-300">
              Top Posts Timeframe
            </label>
            <select
              id="reddit-timeframe"
              value={timeframe}
              onChange={(e) =>
                setTimeframe(e.target.value as 'day' | 'week' | 'month' | 'year')
              }
              className="w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-xs text-zinc-200 focus:border-rose-500/70 focus:outline-none"
            >
              <option value="day">Past 24 Hours</option>
              <option value="week">Past Week (Recommended)</option>
              <option value="month">Past Month</option>
              <option value="year">Past Year</option>
            </select>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="reddit-posts-limit" className="block text-xs font-medium text-zinc-300">
              Posts per Subreddit ({postsPerSub})
            </label>
            <input
              id="reddit-posts-limit"
              type="range"
              min={2}
              max={25}
              value={postsPerSub}
              onChange={(e) => setPostsPerSub(Number(e.target.value))}
              className="mt-2 w-full accent-rose-600"
            />
          </div>
        </div>
      </section>
    </form>
  );
}
