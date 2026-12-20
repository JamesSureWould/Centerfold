import { useEffect, useState, type FormEvent } from 'react';
import { Layers, Loader2, Save, X } from 'lucide-react';
import type {
  DiscoverBoard,
  DiscoverBoardPayload,
  DiscoverFilterState,
  DiscoverGenderFilter,
  DiscoverProviderKey,
  DiscoverSort,
  RedditTimeframe,
} from '../types/centerfold';

interface DiscoverBoardModalProps {
  open: boolean;
  editingBoard: DiscoverBoard | null;
  seedFilters?: DiscoverFilterState;
  seedHideFollowed?: boolean;
  onClose: () => void;
  onSave: (payload: DiscoverBoardPayload, existingBoardId?: string) => Promise<void>;
}

const PROVIDER_OPTIONS: Array<{ key: DiscoverProviderKey; label: string }> = [
  { key: 'tmdb', label: 'TMDB (Celebs & Actresses)' },
  { key: 'babepedia', label: 'Babepedia (Models)' },
  { key: 'stashdb', label: 'StashDB (Adult)' },
  { key: 'reddit', label: 'Reddit Visual Feed' },
];

export function DiscoverBoardModal({
  open,
  editingBoard,
  seedFilters,
  seedHideFollowed = false,
  onClose,
  onSave,
}: DiscoverBoardModalProps) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [providers, setProviders] = useState<DiscoverProviderKey[]>([]);
  const [gender, setGender] = useState<DiscoverGenderFilter>('any');
  const [minAge, setMinAge] = useState('');
  const [maxAge, setMaxAge] = useState('');
  const [minScenes, setMinScenes] = useState('');
  const [minUpvotes, setMinUpvotes] = useState('');
  const [redditTimeframe, setRedditTimeframe] = useState<RedditTimeframe | ''>('');
  const [subredditsText, setSubredditsText] = useState('');
  const [sortBy, setSortBy] = useState<DiscoverSort | ''>('');
  const [hideFollowed, setHideFollowed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (editingBoard) {
      setName(editingBoard.name);
      setDescription(editingBoard.description || '');
      setProviders(editingBoard.providers || []);
      setGender(editingBoard.gender || 'any');
      setMinAge(editingBoard.min_age != null ? String(editingBoard.min_age) : '');
      setMaxAge(editingBoard.max_age != null ? String(editingBoard.max_age) : '');
      setMinScenes(editingBoard.min_scenes != null ? String(editingBoard.min_scenes) : '');
      setMinUpvotes(editingBoard.min_upvotes != null ? String(editingBoard.min_upvotes) : '');
      setRedditTimeframe(editingBoard.reddit_timeframe ?? '');
      setSubredditsText((editingBoard.subreddits || []).join(', '));
      setSortBy(editingBoard.sort_by ?? '');
      setHideFollowed(Boolean(editingBoard.hide_followed));
    } else {
      setName('');
      setDescription('');
      setProviders(seedFilters?.providers ?? []);
      setGender(seedFilters?.gender ?? 'any');
      setMinAge(seedFilters?.min_age != null ? String(seedFilters.min_age) : '');
      setMaxAge(seedFilters?.max_age != null ? String(seedFilters.max_age) : '');
      setMinScenes(seedFilters?.min_scenes != null ? String(seedFilters.min_scenes) : '');
      setMinUpvotes(seedFilters?.min_upvotes != null ? String(seedFilters.min_upvotes) : '');
      setRedditTimeframe(seedFilters?.reddit_timeframe ?? '');
      setSubredditsText((seedFilters?.subreddits ?? []).join(', '));
      setSortBy(seedFilters?.sort_by ?? '');
      setHideFollowed(seedHideFollowed);
    }
  }, [open, editingBoard, seedFilters, seedHideFollowed]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const toggleProvider = (key: DiscoverProviderKey) => {
    setProviders((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]));
  };

  const parseOptInt = (val: string): number | null => {
    const trimmed = val.trim();
    if (!trimmed) return null;
    const num = Number.parseInt(trimmed, 10);
    return Number.isFinite(num) ? num : null;
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmedName = name.trim();
    if (!trimmedName) {
      setError('Enter a name for this board.');
      return;
    }
    const parsedMinAge = parseOptInt(minAge);
    const parsedMaxAge = parseOptInt(maxAge);
    if (parsedMinAge != null && parsedMaxAge != null && parsedMinAge > parsedMaxAge) {
      setError('Minimum age cannot be greater than maximum age.');
      return;
    }

    const parsedSubs = subredditsText
      .split(/[,\s]+/)
      .map((s) => s.trim().replace(/^r\//i, ''))
      .filter(Boolean);

    const payload: DiscoverBoardPayload = {
      name: trimmedName,
      description: description.trim(),
      providers,
      gender,
      min_age: parsedMinAge,
      max_age: parsedMaxAge,
      min_scenes: parseOptInt(minScenes),
      min_upvotes: parseOptInt(minUpvotes),
      reddit_timeframe: redditTimeframe || null,
      subreddits: parsedSubs,
      sort_by: sortBy || null,
      hide_followed: hideFollowed,
    };

    setSaving(true);
    setError(null);
    try {
      await onSave(payload, editingBoard?.id);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save Discover board.');
    } finally {
      setSaving(false);
    }
  };

  const showStashOptions = providers.length === 0 || providers.includes('stashdb');
  const showRedditOptions = providers.length === 0 || providers.includes('reddit');

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-zinc-800 bg-[#121215] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-zinc-800/80 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <Layers className="h-4 w-4 text-rose-500" />
            <h2 className="font-editorial text-xl font-semibold text-white">
              {editingBoard ? 'Edit Discover Board' : 'Create Discover Board'}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close board editor"
            className="rounded-lg p-1.5 text-zinc-400 hover:bg-zinc-800 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-5 overflow-y-auto px-6 py-5">
          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 px-3.5 py-2.5 text-xs text-rose-200">
              {error}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-zinc-300">Board Name</label>
              <input
                type="text"
                required
                maxLength={64}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Young Actresses (TMDB)"
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-zinc-300">Sort Order</label>
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as DiscoverSort | '')}
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 focus:border-rose-500/70 focus:outline-none"
              >
                <option value="">Provider Default (Trending)</option>
                <option value="trending">Trending</option>
                <option value="newest">Newest Added</option>
                <option value="scene_count">Most Scenes (StashDB)</option>
                <option value="upvotes">Highest Upvotes (Reddit)</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-zinc-300">Description (optional)</label>
            <input
              type="text"
              maxLength={240}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Short summary of what this board focuses on..."
              className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
            />
          </div>

          {/* Providers scope */}
          <div>
            <div className="flex items-baseline justify-between">
              <label className="text-xs font-medium text-zinc-300">Focus Providers</label>
              <span className="text-[11px] text-zinc-500">
                Leave unchecked to query all enabled providers
              </span>
            </div>
            <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
              {PROVIDER_OPTIONS.map((opt) => {
                const checked = providers.includes(opt.key);
                return (
                  <label
                    key={opt.key}
                    className={`flex cursor-pointer items-center gap-2.5 rounded-lg border px-3 py-2 text-xs transition-colors ${
                      checked
                        ? 'border-rose-500/60 bg-rose-950/20 text-white'
                        : 'border-zinc-800 bg-[#09090B] text-zinc-400 hover:border-zinc-700 hover:text-zinc-200'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleProvider(opt.key)}
                      className="h-3.5 w-3.5 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
                    />
                    <span>{opt.label}</span>
                  </label>
                );
              })}
            </div>
          </div>

          {/* Demographics: Gender & Age */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label className="block text-xs font-medium text-zinc-300">Gender</label>
              <select
                value={gender}
                onChange={(e) => setGender(e.target.value as DiscoverGenderFilter)}
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 focus:border-rose-500/70 focus:outline-none"
              >
                <option value="any">Any</option>
                <option value="female">Female only</option>
                <option value="male">Male only</option>
                <option value="non_binary">Non-binary</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-medium text-zinc-300">Min Age</label>
              <input
                type="number"
                min={18}
                max={99}
                value={minAge}
                onChange={(e) => setMinAge(e.target.value)}
                placeholder="18"
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-zinc-300">Max Age</label>
              <input
                type="number"
                min={18}
                max={99}
                value={maxAge}
                onChange={(e) => setMaxAge(e.target.value)}
                placeholder="e.g. 22"
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
              />
            </div>
          </div>

          {/* Provider-specific restrictions */}
          <div className="grid grid-cols-1 gap-4 border-t border-zinc-800/80 pt-4 sm:grid-cols-3">
            {showStashOptions && (
              <div>
                <label className="block text-xs font-medium text-zinc-300">
                  Min StashDB Scenes
                </label>
                <input
                  type="number"
                  min={0}
                  max={10000}
                  value={minScenes}
                  onChange={(e) => setMinScenes(e.target.value)}
                  placeholder="e.g. 20"
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                />
              </div>
            )}

            {showRedditOptions && (
              <>
                <div>
                  <label className="block text-xs font-medium text-zinc-300">
                    Min Reddit Upvotes
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={1000000}
                    value={minUpvotes}
                    onChange={(e) => setMinUpvotes(e.target.value)}
                    placeholder="e.g. 5"
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-zinc-300">
                    Reddit Timeframe
                  </label>
                  <select
                    value={redditTimeframe}
                    onChange={(e) => setRedditTimeframe(e.target.value as RedditTimeframe | '')}
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-sm text-zinc-100 focus:border-rose-500/70 focus:outline-none"
                  >
                    <option value="">Default from Settings</option>
                    <option value="day">Past 24 hours</option>
                    <option value="week">Past week</option>
                    <option value="month">Past month</option>
                    <option value="year">Past year</option>
                  </select>
                </div>
              </>
            )}
          </div>

          {showRedditOptions && (
            <div>
              <label className="block text-xs font-medium text-zinc-300">
                Subreddit Override (optional, comma-separated)
              </label>
              <input
                type="text"
                value={subredditsText}
                onChange={(e) => setSubredditsText(e.target.value)}
                placeholder="Leave blank to use Settings subreddits, or enter e.g. celebs, portraits"
                className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 font-mono text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-500/70 focus:outline-none"
              />
            </div>
          )}

          <label className="flex cursor-pointer items-center gap-2.5 text-xs text-zinc-300">
            <input
              type="checkbox"
              checked={hideFollowed}
              onChange={(e) => setHideFollowed(e.target.checked)}
              className="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
            />
            <span>Hide people already followed in my library when viewing this board</span>
          </label>

          <div className="flex items-center justify-end gap-2.5 border-t border-zinc-800/80 pt-4">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-zinc-800 bg-zinc-900 px-4 py-2 text-xs font-medium text-zinc-300 hover:bg-zinc-800 hover:text-white"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-2 rounded-lg bg-rose-600 px-4 py-2 text-xs font-medium text-white hover:bg-rose-500 disabled:opacity-50"
            >
              {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
              {editingBoard ? 'Update Board' : 'Save Board'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
