import React, { useEffect, useState } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Download,
  ExternalLink,
  Globe,
  Loader2,
  Plus,
  Search,
  Sparkles,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import type {
  SubjectDiscoveryAddPayload,
  SubjectDiscoveryPreviewResponse,
} from '../types/centerfold';

interface AddSubjectModalProps {
  open: boolean;
  initialQuery?: string;
  onClose: () => void;
  onPreviewDiscovery: (
    name: string,
    babepediaSlug?: string | null,
  ) => Promise<SubjectDiscoveryPreviewResponse>;
  onConfirmDiscovery: (payload: SubjectDiscoveryAddPayload) => Promise<void>;
  onCreateManual: (payload: {
    display_name: string;
    country: string | null;
    bio: string;
    aliases: string[];
    external_ids: Array<{ provider: string; external_id: string; url?: string | null }>;
  }) => Promise<void>;
}

function formatSubscribers(count: number): string {
  if (count >= 1_000_000) return `${(count / 1_000_000).toFixed(1)}M`;
  if (count >= 1_000) return `${(count / 1_000).toFixed(count >= 10_000 ? 0 : 1)}k`;
  return String(count);
}

function sanitizeSubInput(raw: string): string {
  return raw
    .trim()
    .replace(/^https?:\/\/(?:www\.|old\.)?reddit\.com\/r\//i, '')
    .replace(/^\/?r\//i, '')
    .replace(/\/.*$/, '')
    .trim();
}

export function AddSubjectModal({
  open,
  initialQuery = '',
  onClose,
  onPreviewDiscovery,
  onConfirmDiscovery,
  onCreateManual,
}: AddSubjectModalProps) {
  const [mode, setMode] = useState<'discover' | 'preview' | 'manual'>('discover');
  const [searchName, setSearchName] = useState('');
  const [searching, setSearching] = useState(false);
  const [switchingSlug, setSwitchingSlug] = useState<string | null>(null);
  const [preview, setPreview] = useState<SubjectDiscoveryPreviewResponse | null>(null);

  // Editable preview fields
  const [displayName, setDisplayName] = useState('');
  const [country, setCountry] = useState('');
  const [birthdate, setBirthdate] = useState('');
  const [bio, setBio] = useState('');
  const [aliasesRaw, setAliasesRaw] = useState('');
  const [pullBabepedia, setPullBabepedia] = useState(true);
  const [babepediaMaxItems, setBabepediaMaxItems] = useState('');
  const [selectedSubreddits, setSelectedSubreddits] = useState<string[]>([]);
  const [customSubreddits, setCustomSubreddits] = useState<string[]>([]);
  const [customSubInput, setCustomSubInput] = useState('');
  const [includeSearchFallback, setIncludeSearchFallback] = useState(false);
  const [selectedSocialUrls, setSelectedSocialUrls] = useState<string[]>([]);
  const [showBioEditor, setShowBioEditor] = useState(false);

  // Manual fallback fields
  const [extProvider, setExtProvider] = useState('instagram');
  const [extValue, setExtValue] = useState('');

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const resetAll = () => {
    setMode('discover');
    setSearchName('');
    setSearching(false);
    setSwitchingSlug(null);
    setPreview(null);
    setDisplayName('');
    setCountry('');
    setBirthdate('');
    setBio('');
    setAliasesRaw('');
    setPullBabepedia(true);
    setBabepediaMaxItems('');
    setSelectedSubreddits([]);
    setCustomSubreddits([]);
    setCustomSubInput('');
    setIncludeSearchFallback(false);
    setSelectedSocialUrls([]);
    setShowBioEditor(false);
    setExtProvider('instagram');
    setExtValue('');
    setSubmitting(false);
    setError(null);
  };

  const applyPreviewData = (data: SubjectDiscoveryPreviewResponse) => {
    setPreview(data);
    const babe = data.babepedia;
    setDisplayName(babe?.display_name || data.resolved_name || data.query);
    setCountry(babe?.country || '');
    setBirthdate(babe?.birthdate || '');
    setBio(babe?.bio || '');
    setAliasesRaw((babe?.aliases || []).join(', '));
    setPullBabepedia(Boolean(babe?.profile_url));
    setSelectedSubreddits(
      data.reddit_subreddits.filter((s) => s.recommended).map((s) => s.name),
    );
    setCustomSubreddits([]);
    setCustomSubInput('');
    setIncludeSearchFallback(Boolean(data.reddit_search_fallback?.recommended));
    setSelectedSocialUrls(data.social_sources.map((s) => s.url));
    setShowBioEditor(false);
    setMode('preview');
  };

  useEffect(() => {
    if (!open) return;
    resetAll();
    if (initialQuery.trim()) {
      const q = initialQuery.trim();
      setSearchName(q);
      setSearching(true);
      onPreviewDiscovery(q)
        .then((res) => applyPreviewData(res))
        .catch((err) => {
          setError(err instanceof Error ? err.message : 'Unable to look up subject.');
        })
        .finally(() => setSearching(false));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialQuery]);

  if (!open) return null;

  const handleClose = () => {
    if (submitting) return;
    onClose();
  };

  const handleRunLookup = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = searchName.trim();
    if (!trimmed) {
      setError('Enter a name to search Babepedia and Reddit.');
      return;
    }
    setSearching(true);
    setError(null);
    try {
      const res = await onPreviewDiscovery(trimmed);
      applyPreviewData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Discovery lookup failed.');
    } finally {
      setSearching(false);
    }
  };

  const handleSwitchBabepediaCandidate = async (slug: string) => {
    if (!preview || slug === preview.babepedia?.slug) return;
    setSwitchingSlug(slug);
    setError(null);
    try {
      const res = await onPreviewDiscovery(searchName.trim() || preview.query, slug);
      applyPreviewData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load that Babepedia profile.');
    } finally {
      setSwitchingSlug(null);
    }
  };

  const toggleSubreddit = (name: string) => {
    setSelectedSubreddits((prev) =>
      prev.includes(name) ? prev.filter((item) => item !== name) : [...prev, name],
    );
  };

  const handleAddCustomSubreddit = () => {
    const cleaned = sanitizeSubInput(customSubInput);
    if (!cleaned || !/^[A-Za-z0-9_]{2,32}$/.test(cleaned)) {
      setError('Subreddit name must be 2–32 letters, numbers, or underscores.');
      return;
    }
    setError(null);
    const alreadyListed =
      preview?.reddit_subreddits.some((s) => s.name.toLowerCase() === cleaned.toLowerCase()) ||
      customSubreddits.some((s) => s.toLowerCase() === cleaned.toLowerCase());
    if (!alreadyListed) {
      setCustomSubreddits((prev) => [...prev, cleaned]);
    }
    setSelectedSubreddits((prev) =>
      prev.some((s) => s.toLowerCase() === cleaned.toLowerCase()) ? prev : [...prev, cleaned],
    );
    setCustomSubInput('');
  };

  const toggleSocialUrl = (url: string) => {
    setSelectedSocialUrls((prev) =>
      prev.includes(url) ? prev.filter((item) => item !== url) : [...prev, url],
    );
  };

  const handleConfirmDiscoverySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = displayName.trim();
    if (!cleanName) {
      setError('Display name is required.');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const aliases = aliasesRaw
        .split(',')
        .map((a) => a.trim())
        .filter(Boolean);
      const parsedMax = babepediaMaxItems.trim() ? parseInt(babepediaMaxItems.trim(), 10) : null;
      const babe = preview?.babepedia;

      await onConfirmDiscovery({
        display_name: cleanName,
        bio: bio.trim(),
        birthdate: birthdate.trim() || null,
        country: country.trim() || null,
        aliases,
        babepedia_slug: babe?.slug ?? null,
        babepedia_profile_url: babe?.profile_url ?? null,
        avatar_url: babe?.avatar_url ?? null,
        pull_babepedia: Boolean(babe?.profile_url) && pullBabepedia,
        babepedia_max_items:
          parsedMax !== null && Number.isFinite(parsedMax) && parsedMax > 0 ? parsedMax : null,
        selected_subreddits: selectedSubreddits,
        include_reddit_search_fallback: includeSearchFallback,
        reddit_search_url: preview?.reddit_search_fallback?.url ?? null,
        selected_social_urls: selectedSocialUrls,
        external_ids: babe?.external_ids ?? [],
      });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to add subject.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleManualSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!displayName.trim()) {
      setError('Display name is required.');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const aliases = aliasesRaw
        .split(',')
        .map((a) => a.trim())
        .filter(Boolean);
      const externalIds = extValue.trim()
        ? [{ provider: extProvider, external_id: extValue.trim(), url: null }]
        : [];
      await onCreateManual({
        display_name: displayName.trim(),
        country: country.trim() || null,
        bio: bio.trim(),
        aliases,
        external_ids: externalIds,
      });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create subject.');
    } finally {
      setSubmitting(false);
    }
  };

  const totalStagedCount =
    selectedSubreddits.length + (includeSearchFallback ? 1 : 0) + selectedSocialUrls.length;
  const hasBabepediaMatch = Boolean(preview?.babepedia?.profile_url);
  const confirmLabel = preview?.existing_person
    ? hasBabepediaMatch && pullBabepedia
      ? 'Enrich & Pull Babepedia'
      : 'Enrich & Stage Sources'
    : hasBabepediaMatch && pullBabepedia
      ? 'Add Subject & Pull Babepedia'
      : 'Add Subject & Stage Sources';

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Add Subject"
      onClick={(e) => {
        if (e.target === e.currentTarget) handleClose();
      }}
    >
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-[#D6B46C]/25 bg-[#0D0D10] text-zinc-100 shadow-2xl shadow-black/70">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-zinc-800/80 bg-[#111115] px-6 py-4">
          <div className="flex items-center gap-3">
            {mode === 'preview' && (
              <button
                type="button"
                onClick={() => {
                  setMode('discover');
                  setError(null);
                }}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-zinc-800 bg-zinc-900/70 text-zinc-300 transition-colors hover:border-[#D6B46C]/40 hover:text-white"
                aria-label="Back to name search"
              >
                <ArrowLeft className="h-4 w-4" />
              </button>
            )}
            <div>
              <h2 className="font-editorial text-xl font-semibold tracking-tight text-white">
                {mode === 'manual'
                  ? 'Add Subject Manually'
                  : mode === 'preview'
                    ? 'Review Discovered Sources'
                    : 'Add Subject'}
              </h2>
              <p className="text-xs text-zinc-400">
                {mode === 'manual'
                  ? 'Create a profile without running Babepedia or Reddit discovery.'
                  : mode === 'preview'
                    ? 'Confirm Babepedia auto-pull and pick Reddit subreddits to stage.'
                    : 'Search Babepedia for her profile & photoset and find matching subreddits.'}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleClose}
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-zinc-400 transition-colors hover:bg-zinc-800 hover:text-zinc-100"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-6 py-5">
          {error && (
            <div className="mb-4 flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-950/40 px-3.5 py-2.5 text-sm text-rose-200">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
              <span>{error}</span>
            </div>
          )}

          {/* STEP 1: DISCOVER SEARCH */}
          {mode === 'discover' && (
            <form onSubmit={handleRunLookup} className="space-y-5">
              <div>
                <label
                  htmlFor="add-subject-lookup-input"
                  className="block text-xs font-medium uppercase tracking-wider text-[#D6B46C]"
                >
                  Subject Name
                </label>
                <div className="mt-2 flex gap-2.5">
                  <div className="relative flex-1">
                    <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
                    <input
                      id="add-subject-lookup-input"
                      type="text"
                      autoFocus
                      value={searchName}
                      onChange={(e) => setSearchName(e.target.value)}
                      placeholder="e.g. Ana de Armas, Sydney Sweeney, Mia Khalifa..."
                      className="w-full rounded-xl border border-zinc-800 bg-[#08080A] py-3 pl-10 pr-4 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-[#D6B46C]/60 focus:outline-none"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={searching || !searchName.trim()}
                    className="inline-flex shrink-0 items-center gap-2 whitespace-nowrap rounded-xl bg-[#E11D48] px-5 py-3 text-sm font-medium text-white transition-colors hover:bg-[#F43F5E] disabled:opacity-50"
                  >
                    {searching ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        Searching...
                      </>
                    ) : (
                      <>
                        <Sparkles className="h-4 w-4" />
                        Discover
                      </>
                    )}
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="rounded-xl border border-zinc-800/80 bg-[#121216] p-3.5">
                  <div className="flex items-center gap-2 text-xs font-semibold text-[#E5C989]">
                    <Download className="h-3.5 w-3.5" />
                    Babepedia Auto-Pull
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">
                    Matches her Babepedia profile, imports her cover portrait into{' '}
                    <span className="text-zinc-200">Gallery</span>, and queues her Babepedia
                    photoset automatically on confirm.
                  </p>
                </div>
                <div className="rounded-xl border border-zinc-800/80 bg-[#121216] p-3.5">
                  <div className="flex items-center gap-2 text-xs font-semibold text-[#E5C989]">
                    <Users className="h-3.5 w-3.5" />
                    Reddit Subreddit Match
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">
                    Finds up to 3 closest active subreddits (plus a search fallback) and stages
                    them on her profile ready to run whenever you want.
                  </p>
                </div>
              </div>

              <div className="flex items-center justify-between border-t border-zinc-800/70 pt-4">
                <button
                  type="button"
                  onClick={() => {
                    setDisplayName(searchName.trim());
                    setMode('manual');
                    setError(null);
                  }}
                  className="text-xs font-medium text-zinc-400 underline-offset-4 transition-colors hover:text-[#E5C989] hover:underline"
                >
                  Skip lookup and enter details manually
                </button>
                <button
                  type="button"
                  onClick={handleClose}
                  className="rounded-lg px-3.5 py-2 text-xs font-medium text-zinc-400 transition-colors hover:text-zinc-100"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          {/* STEP 2: EDITORIAL PREVIEW & SOURCE SELECTION */}
          {mode === 'preview' && preview && (
            <form id="confirm-discovery-form" onSubmit={handleConfirmDiscoverySubmit} className="space-y-5">
              {/* Warnings */}
              {preview.warnings.length > 0 && (
                <div className="rounded-xl border border-amber-500/30 bg-amber-950/25 px-3.5 py-2.5 text-xs text-amber-200/90">
                  {preview.warnings.join(' ')}
                </div>
              )}

              {/* Duplicate / existing person notice */}
              {preview.existing_person && (
                <div className="flex items-center gap-2.5 rounded-xl border border-[#D6B46C]/35 bg-[#D6B46C]/10 px-3.5 py-2.5 text-xs text-[#E5C989]">
                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                  <span>
                    <strong className="font-semibold text-white">
                      {preview.existing_person.display_name}
                    </strong>{' '}
                    is already in your library. Confirming will enrich her profile, pull Babepedia if
                    enabled, and stage any new sources without duplicating her record.
                  </span>
                </div>
              )}

              {/* Alternative Babepedia candidates switcher */}
              {preview.babepedia_candidates.length > 1 && (
                <div>
                  <div className="mb-2 text-[11px] font-medium uppercase tracking-wider text-zinc-400">
                    Babepedia Matches — click to switch
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {preview.babepedia_candidates.slice(0, 5).map((cand) => {
                      const active = cand.slug === preview.babepedia?.slug;
                      const loadingThis = switchingSlug === cand.slug;
                      return (
                        <button
                          key={cand.slug}
                          type="button"
                          disabled={Boolean(switchingSlug)}
                          onClick={() => handleSwitchBabepediaCandidate(cand.slug)}
                          className={`inline-flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs transition-colors ${
                            active
                              ? 'border-[#D6B46C]/70 bg-[#D6B46C]/15 text-[#E5C989]'
                              : 'border-zinc-800 bg-[#121216] text-zinc-300 hover:border-zinc-700 hover:text-white'
                          }`}
                        >
                          {cand.thumbnail_url ? (
                            <img
                              src={cand.thumbnail_url}
                              alt=""
                              className="h-5 w-5 rounded object-cover"
                            />
                          ) : (
                            <span className="inline-flex h-5 w-5 items-center justify-center rounded bg-zinc-800 text-[10px] font-semibold text-zinc-400">
                              {cand.display_name.charAt(0)}
                            </span>
                          )}
                          <span className="max-w-[140px] truncate">{cand.display_name}</span>
                          {loadingThis && <Loader2 className="h-3 w-3 animate-spin" />}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Hero Editorial Profile Preview */}
              <div className="flex flex-col gap-4 rounded-2xl border border-zinc-800/90 bg-[#121216] p-4 sm:flex-row">
                <div className="relative h-36 w-28 shrink-0 overflow-hidden rounded-xl border border-[#D6B46C]/25 bg-[#09090B]">
                  {preview.babepedia?.avatar_url ? (
                    <img
                      src={preview.babepedia.avatar_url}
                      alt={displayName}
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <div className="flex h-full w-full flex-col items-center justify-center bg-gradient-to-b from-zinc-900 to-[#09090B] text-zinc-500">
                      <UserPlus className="h-6 w-6 text-zinc-600" />
                      <span className="mt-1.5 text-[10px] uppercase tracking-wider">No Portrait</span>
                    </div>
                  )}
                </div>

                <div className="min-w-0 flex-1 space-y-3">
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="block text-[11px] font-medium text-zinc-400">
                        Display Name
                      </label>
                      <input
                        type="text"
                        required
                        value={displayName}
                        onChange={(e) => setDisplayName(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-zinc-800 bg-[#08080A] px-3 py-1.5 text-sm font-medium text-white focus:border-[#D6B46C]/60 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-zinc-400">Country</label>
                      <input
                        type="text"
                        value={country}
                        onChange={(e) => setCountry(e.target.value)}
                        placeholder="Optional"
                        className="mt-1 w-full rounded-lg border border-zinc-800 bg-[#08080A] px-3 py-1.5 text-sm text-zinc-200 placeholder:text-zinc-600 focus:border-[#D6B46C]/60 focus:outline-none"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-[11px] font-medium text-zinc-400">
                      Aliases (comma separated)
                    </label>
                    <input
                      type="text"
                      value={aliasesRaw}
                      onChange={(e) => setAliasesRaw(e.target.value)}
                      placeholder="Stage names or alternate spellings"
                      className="mt-1 w-full rounded-lg border border-zinc-800 bg-[#08080A] px-3 py-1.5 text-xs text-zinc-200 placeholder:text-zinc-600 focus:border-[#D6B46C]/60 focus:outline-none"
                    />
                  </div>

                  <div className="flex items-center justify-between">
                    {preview.babepedia?.profile_url ? (
                      <a
                        href={preview.babepedia.profile_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1.5 text-xs text-[#E5C989] hover:underline"
                      >
                        <Globe className="h-3.5 w-3.5" />
                        Babepedia profile matched
                        <ExternalLink className="h-3 w-3 opacity-70" />
                      </a>
                    ) : (
                      <span className="text-xs text-zinc-500">
                        No Babepedia page matched for this name
                      </span>
                    )}

                    <button
                      type="button"
                      onClick={() => setShowBioEditor((v) => !v)}
                      className="text-xs text-zinc-400 transition-colors hover:text-zinc-200"
                    >
                      {showBioEditor ? 'Hide bio' : bio ? 'Edit bio' : 'Add bio'}
                    </button>
                  </div>

                  {showBioEditor && (
                    <textarea
                      rows={3}
                      value={bio}
                      onChange={(e) => setBio(e.target.value)}
                      placeholder="Biographical or archival notes..."
                      className="w-full rounded-lg border border-zinc-800 bg-[#08080A] px-3 py-2 text-xs text-zinc-200 placeholder:text-zinc-600 focus:border-[#D6B46C]/60 focus:outline-none"
                    />
                  )}
                </div>
              </div>

              {/* Section 1: Babepedia Auto-Pull */}
              {preview.babepedia?.profile_url && (
                <div className="rounded-2xl border border-[#D6B46C]/30 bg-[#141310] p-4">
                  <div className="flex items-start justify-between gap-4">
                    <label className="flex cursor-pointer items-start gap-3">
                      <input
                        type="checkbox"
                        checked={pullBabepedia}
                        onChange={(e) => setPullBabepedia(e.target.checked)}
                        className="mt-0.5 h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-[#E11D48]"
                      />
                      <div>
                        <div className="flex items-center gap-2 text-sm font-semibold text-white">
                          <span>Auto-pull Babepedia photoset now</span>
                          <span className="rounded bg-[#D6B46C]/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-[#E5C989]">
                            Immediate
                          </span>
                        </div>
                        <p className="mt-1 text-xs text-zinc-400">
                          Imports her cover portrait into <span className="text-zinc-200">Gallery</span>{' '}
                          right away and starts a background <span className="font-mono text-zinc-300">gallery-dl</span>{' '}
                          download for her Babepedia gallery.
                        </p>
                      </div>
                    </label>

                    {pullBabepedia && (
                      <div className="w-24 shrink-0">
                        <label className="block text-[10px] uppercase tracking-wider text-zinc-400">
                          Max items
                        </label>
                        <input
                          type="number"
                          min={0}
                          max={10000}
                          value={babepediaMaxItems}
                          onChange={(e) => setBabepediaMaxItems(e.target.value)}
                          placeholder="All"
                          className="mt-1 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-2.5 py-1 text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-[#D6B46C]/60 focus:outline-none"
                        />
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Section 2: Discovered Reddit Subreddits */}
              <div className="space-y-2.5">
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[#D6B46C]">
                      Reddit Subreddits (Staged Ready to Run)
                    </h3>
                    <p className="mt-0.5 text-[11px] text-zinc-400">
                      Checked communities are added to her profile&apos;s Download Sources—nothing downloads from Reddit until you run them.
                    </p>
                  </div>
                  <span className="text-xs font-medium text-zinc-400">
                    {selectedSubreddits.length + (includeSearchFallback ? 1 : 0)} selected
                  </span>
                </div>

                {preview.reddit_subreddits.length > 0 ? (
                  <div className="space-y-2">
                    {preview.reddit_subreddits.map((sub) => {
                      const checked = selectedSubreddits.includes(sub.name);
                      return (
                        <label
                          key={sub.name}
                          className={`flex cursor-pointer items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 transition-colors ${
                            checked
                              ? 'border-[#D6B46C]/45 bg-[#161519]'
                              : 'border-zinc-800/80 bg-[#101014] hover:border-zinc-700'
                          }`}
                        >
                          <div className="flex min-w-0 items-center gap-3">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleSubreddit(sub.name)}
                              className="h-4 w-4 shrink-0 rounded border-zinc-700 bg-zinc-900 accent-[#E11D48]"
                            />
                            <div className="min-w-0">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-mono text-sm font-medium text-white">
                                  {sub.prefixed_name}
                                </span>
                                <span className="rounded bg-zinc-800/90 px-1.5 py-0.5 text-[10px] text-zinc-300">
                                  {sub.match_reason}
                                </span>
                                {sub.over18 && (
                                  <span className="rounded bg-rose-950/70 px-1.5 py-0.5 text-[10px] font-medium text-rose-300">
                                    18+
                                  </span>
                                )}
                              </div>
                              {sub.description && (
                                <p className="mt-0.5 truncate text-xs text-zinc-500">
                                  {sub.description}
                                </p>
                              )}
                            </div>
                          </div>
                          <div className="shrink-0 text-right">
                            <div className="text-xs font-medium text-zinc-300">
                              {formatSubscribers(sub.subscribers)}
                            </div>
                            <div className="text-[10px] text-zinc-500">members</div>
                          </div>
                        </label>
                      );
                    })}
                  </div>
                ) : (
                  <div className="rounded-xl border border-dashed border-zinc-800 bg-[#101013] px-4 py-3 text-xs text-zinc-400">
                    No dedicated subreddits closely matched this name. The Reddit search fallback
                    below is pre-selected so you still have a ready-to-run Reddit source.
                  </div>
                )}

                {/* User-added custom subreddits */}
                {customSubreddits.map((sub) => {
                  const checked = selectedSubreddits.includes(sub);
                  return (
                    <label
                      key={`custom-${sub}`}
                      className={`flex cursor-pointer items-center justify-between gap-3 rounded-xl border px-3.5 py-2 transition-colors ${
                        checked
                          ? 'border-[#D6B46C]/45 bg-[#161519]'
                          : 'border-zinc-800/80 bg-[#101014]'
                      }`}
                    >
                      <div className="flex items-center gap-3">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleSubreddit(sub)}
                          className="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-[#E11D48]"
                        />
                        <span className="font-mono text-sm font-medium text-white">r/{sub}</span>
                        <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] text-zinc-300">
                          Custom
                        </span>
                      </div>
                    </label>
                  );
                })}

                {/* Reddit Search Fallback */}
                {preview.reddit_search_fallback && (
                  <label
                    className={`flex cursor-pointer items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 transition-colors ${
                      includeSearchFallback
                        ? 'border-[#D6B46C]/40 bg-[#161519]'
                        : 'border-zinc-800/70 bg-[#0E0E12] hover:border-zinc-700'
                    }`}
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <input
                        type="checkbox"
                        checked={includeSearchFallback}
                        onChange={(e) => setIncludeSearchFallback(e.target.checked)}
                        className="h-4 w-4 shrink-0 rounded border-zinc-700 bg-zinc-900 accent-[#E11D48]"
                      />
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-medium text-zinc-100">
                            {preview.reddit_search_fallback.name}
                          </span>
                          <span className="rounded bg-zinc-800/90 px-1.5 py-0.5 text-[10px] text-zinc-400">
                            Search fallback
                          </span>
                        </div>
                        <p className="truncate font-mono text-[11px] text-zinc-500">
                          {preview.reddit_search_fallback.url}
                        </p>
                      </div>
                    </div>
                  </label>
                )}

                {/* Inline add custom subreddit */}
                <div className="flex gap-2 pt-1">
                  <input
                    type="text"
                    value={customSubInput}
                    onChange={(e) => setCustomSubInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        handleAddCustomSubreddit();
                      }
                    }}
                    placeholder="Add another subreddit (e.g. r/SubredditName)..."
                    className="flex-1 rounded-lg border border-zinc-800 bg-[#08080A] px-3 py-1.5 font-mono text-xs text-zinc-200 placeholder:font-sans placeholder:text-zinc-600 focus:border-[#D6B46C]/60 focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={handleAddCustomSubreddit}
                    disabled={!customSubInput.trim()}
                    className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 bg-[#141418] px-3 py-1.5 text-xs font-medium text-zinc-200 transition-colors hover:border-[#D6B46C]/40 hover:text-white disabled:opacity-40"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Add
                  </button>
                </div>
              </div>

              {/* Section 3: Discovered Social Handles from Babepedia */}
              {preview.social_sources.length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      Linked Socials from Babepedia (Staged)
                    </h3>
                    <span className="text-[11px] text-zinc-500">
                      {selectedSocialUrls.length} of {preview.social_sources.length} selected
                    </span>
                  </div>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {preview.social_sources.map((src) => {
                      const checked = selectedSocialUrls.includes(src.url);
                      return (
                        <label
                          key={src.url}
                          className={`flex cursor-pointer items-center gap-2.5 rounded-xl border px-3 py-2 text-xs transition-colors ${
                            checked
                              ? 'border-[#D6B46C]/40 bg-[#151418] text-zinc-100'
                              : 'border-zinc-800/80 bg-[#101013] text-zinc-400 hover:border-zinc-700'
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleSocialUrl(src.url)}
                            className="h-3.5 w-3.5 shrink-0 rounded border-zinc-700 bg-zinc-900 accent-[#E11D48]"
                          />
                          <div className="min-w-0">
                            <div className="font-medium text-zinc-200">{src.display_name}</div>
                            <div className="truncate font-mono text-[11px] text-zinc-500">
                              {src.handle || src.url}
                            </div>
                          </div>
                        </label>
                      );
                    })}
                  </div>
                </div>
              )}
            </form>
          )}

          {/* MANUAL ENTRY FALLBACK */}
          {mode === 'manual' && (
            <form id="manual-subject-form" onSubmit={handleManualSubmit} className="space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-medium text-zinc-400">Display Name</label>
                  <input
                    type="text"
                    required
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="e.g. Pamela Anderson"
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#08080A] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-[#D6B46C]/60 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-zinc-400">Country</label>
                  <input
                    type="text"
                    value={country}
                    onChange={(e) => setCountry(e.target.value)}
                    placeholder="e.g. Canada"
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#08080A] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-[#D6B46C]/60 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-zinc-400">
                  Aliases (comma separated)
                </label>
                <input
                  type="text"
                  value={aliasesRaw}
                  onChange={(e) => setAliasesRaw(e.target.value)}
                  placeholder="e.g. Pam Anderson, Pamela Denise Anderson"
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#08080A] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-[#D6B46C]/60 focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-medium text-zinc-400">
                    Initial External Provider
                  </label>
                  <select
                    value={extProvider}
                    onChange={(e) => setExtProvider(e.target.value)}
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#08080A] px-3 py-2 text-sm text-zinc-100 focus:border-[#D6B46C]/60 focus:outline-none"
                  >
                    <option value="instagram">Instagram Handle (instagram)</option>
                    <option value="twitter">X / Twitter Handle (twitter)</option>
                    <option value="tiktok">TikTok Handle (tiktok)</option>
                    <option value="reddit">Reddit User or Sub (reddit)</option>
                    <option value="youtube">YouTube Channel (youtube)</option>
                    <option value="redgifs">RedGifs User (redgifs)</option>
                    <option value="patreon">Patreon Creator (patreon)</option>
                    <option value="babepedia_slug">Babepedia Slug (babepedia_slug)</option>
                    <option value="tmdb_id">TMDB ID (tmdb_id)</option>
                    <option value="stashdb_id">StashDB ID (stashdb_id)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-zinc-400">
                    Handle, URL, or ID
                  </label>
                  <input
                    type="text"
                    value={extValue}
                    onChange={(e) => setExtValue(e.target.value)}
                    placeholder="e.g. @username or r/subreddit"
                    className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#08080A] px-3 py-2 font-mono text-sm text-zinc-100 placeholder:font-sans placeholder:text-zinc-600 focus:border-[#D6B46C]/60 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-zinc-400">Profile Notes</label>
                <textarea
                  rows={3}
                  value={bio}
                  onChange={(e) => setBio(e.target.value)}
                  placeholder="Optional biographical or archival notes..."
                  className="mt-1.5 w-full rounded-lg border border-zinc-800 bg-[#08080A] px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-[#D6B46C]/60 focus:outline-none"
                />
              </div>

              <button
                type="button"
                onClick={() => {
                  setSearchName(displayName.trim());
                  setMode('discover');
                  setError(null);
                }}
                className="text-xs font-medium text-[#E5C989] underline-offset-4 hover:underline"
              >
                ← Use Babepedia &amp; Reddit auto-discovery instead
              </button>
            </form>
          )}
        </div>

        {/* Sticky Footer for Preview & Manual Modes */}
        {mode !== 'discover' && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-zinc-800/80 bg-[#111115] px-6 py-4">
            <div className="text-xs text-zinc-400">
              {mode === 'preview' ? (
                <span>
                  {hasBabepediaMatch && pullBabepedia
                    ? '1 Babepedia pull + '
                    : ''}
                  {totalStagedCount} staged source{totalStagedCount === 1 ? '' : 's'}
                </span>
              ) : (
                <span>Saved locally under /data/People/</span>
              )}
            </div>
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={handleClose}
                className="whitespace-nowrap rounded-lg px-4 py-2 text-sm font-medium text-zinc-400 transition-colors hover:text-zinc-100"
              >
                Cancel
              </button>
              <button
                type="submit"
                form={mode === 'preview' ? 'confirm-discovery-form' : 'manual-subject-form'}
                disabled={submitting}
                className="inline-flex items-center gap-2 whitespace-nowrap rounded-xl bg-[#E11D48] px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-[#F43F5E] disabled:opacity-50"
              >
                {submitting ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Saving...
                  </>
                ) : (
                  <>
                    <Check className="h-4 w-4" />
                    {mode === 'preview' ? confirmLabel : 'Create Subject'}
                  </>
                )}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
