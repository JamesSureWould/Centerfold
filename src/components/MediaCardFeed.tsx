import { useState } from 'react';
import { ExternalLink, Film, Heart, Maximize2, Play } from 'lucide-react';
import { isModifiedClick, personHref } from '../lib/router';
import type { MediaItem, StashScene } from '../types/centerfold';

interface MediaCardFeedProps {
  items: MediaItem[];
  stashScenes?: StashScene[];
  onOpenLightbox: (index: number) => void;
  onOpenStashScene?: (scene: StashScene) => void;
  onToggleFavorite: (item: MediaItem) => Promise<void>;
  onSelectPerson?: (personId: number) => void;
  onSelectTag?: (tag: string) => void;
  emptyTitle?: string;
  emptyMessage?: string;
}

function formatDuration(sec: number | null | undefined): string | null {
  if (sec === null || sec === undefined || sec <= 0) return null;
  const total = Math.round(sec);
  const hours = Math.floor(total / 3600);
  const mins = Math.floor((total % 3600) / 60);
  const rem = total % 60;
  if (hours > 0) {
    return `${hours}:${mins.toString().padStart(2, '0')}:${rem.toString().padStart(2, '0')}`;
  }
  return `${mins}:${rem.toString().padStart(2, '0')}`;
}

function formatQualityTag(width: number | null | undefined, height: number | null | undefined): string | null {
  if (!width || !height) return null;
  const maxDim = Math.max(width, height);
  if (maxDim >= 3800) return '4K';
  if (maxDim >= 1900) return 'HD';
  return null;
}

function formatShortDate(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso.slice(0, 10);
  return parsed.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

export function MediaCardFeed({
  items,
  stashScenes = [],
  onOpenLightbox,
  onOpenStashScene,
  onToggleFavorite,
  onSelectPerson,
  onSelectTag,
  emptyTitle = 'No media in this view',
  emptyMessage = 'Adjust your filters or run a library scan in Settings to index local files.',
}: MediaCardFeedProps) {
  const [fallbackToThumb, setFallbackToThumb] = useState<Record<number, boolean>>({});
  const [brokenIds, setBrokenIds] = useState<Record<number, boolean>>({});
  const [brokenSceneIds, setBrokenSceneIds] = useState<Record<string, boolean>>({});

  if (items.length === 0 && stashScenes.length === 0) {
    return (
      <div className="mx-auto max-w-3xl rounded-xl border border-zinc-800/90 bg-[#111114] px-8 py-16 text-center">
        <h3 className="font-editorial text-2xl font-semibold text-white">{emptyTitle}</h3>
        <p className="mx-auto mt-2 max-w-md text-sm text-zinc-400">{emptyMessage}</p>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      {items.map((item, idx) => {
        const subjectLabel = item.person_name || item.artist_name || 'Unsorted';
        const sourceLabel =
          item.source_name || (item.library_section === 'artists' ? 'Artists' : '_Unsorted');
        const dateLabel = formatShortDate(item.captured_date || item.created_at);
        const durationLabel = formatDuration(item.duration_sec);
        const qualityLabel = formatQualityTag(item.width, item.height);
        const isVideo = item.media_type === 'video';
        const isGif = item.media_type === 'gif';
        const primaryImageSrc = fallbackToThumb[item.id]
          ? item.thumb_url
          : isGif
            ? item.preview_url || item.stream_url || item.thumb_url
            : item.stream_url || item.thumb_url;

        return (
          <article
            key={`feed-media-${item.id}`}
            className="overflow-hidden rounded-xl border border-zinc-800/85 bg-[#111114] transition-colors duration-200 hover:border-[#D6B46C]/35"
          >
            {/* Reddit-Style Post Header */}
            <header className="flex items-center justify-between gap-3 border-b border-zinc-800/60 px-4 py-3 sm:px-5">
              <div className="flex min-w-0 items-center gap-3">
                <div
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-[#D6B46C]/30 bg-[#18181E] font-editorial text-sm font-semibold text-[#E5C989]"
                  aria-hidden="true"
                >
                  {subjectLabel.charAt(0).toUpperCase()}
                </div>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5 text-sm">
                    {item.person_id && item.person_name && onSelectPerson ? (
                      <a
                        href={personHref(item.person_id)}
                        onClick={(e) => {
                          if (isModifiedClick(e)) return;
                          e.preventDefault();
                          onSelectPerson(item.person_id!);
                        }}
                        className="truncate font-semibold text-white transition-colors hover:text-[#E5C989]"
                      >
                        {item.person_name}
                      </a>
                    ) : (
                      <span className="truncate font-semibold text-zinc-100">{subjectLabel}</span>
                    )}
                    <span className="text-zinc-600" aria-hidden="true">
                      ·
                    </span>
                    <span className="text-xs font-medium text-[#D6B46C]">{sourceLabel}</span>
                    {dateLabel && (
                      <>
                        <span className="text-zinc-600" aria-hidden="true">
                          ·
                        </span>
                        <span className="font-mono text-[11px] tabular-nums text-zinc-400">
                          {dateLabel}
                        </span>
                      </>
                    )}
                  </div>
                </div>
              </div>

              <div className="flex shrink-0 items-center gap-2 font-mono text-[11px] tabular-nums text-zinc-400">
                {qualityLabel && (
                  <span className="font-semibold text-[#D6B46C]">{qualityLabel}</span>
                )}
                {durationLabel && <span>{durationLabel}</span>}
                {item.width && item.height && !durationLabel && (
                  <span className="hidden sm:inline">
                    {item.width}×{item.height}
                  </span>
                )}
              </div>
            </header>

            {/* Full-Width Uncropped Media Stage */}
            <div className="relative flex w-full items-center justify-center bg-[#050507]">
              {isVideo ? (
                <div className="relative w-full">
                  <video
                    src={item.stream_url || item.preview_url || undefined}
                    poster={item.thumb_url || undefined}
                    controls
                    loop
                    playsInline
                    preload="metadata"
                    className="mx-auto max-h-[75vh] w-full bg-black object-contain"
                  />
                </div>
              ) : primaryImageSrc && !brokenIds[item.id] ? (
                <button
                  type="button"
                  onClick={() => onOpenLightbox(idx)}
                  className="group relative block w-full cursor-zoom-in focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#D6B46C]"
                  aria-label={`Inspect ${item.filename} in Lightbox`}
                >
                  <img
                    src={primaryImageSrc}
                    alt={item.filename}
                    loading="lazy"
                    referrerPolicy="no-referrer"
                    onError={() => {
                      if (!fallbackToThumb[item.id] && item.thumb_url && primaryImageSrc !== item.thumb_url) {
                        setFallbackToThumb((prev) => ({ ...prev, [item.id]: true }));
                      } else {
                        setBrokenIds((prev) => ({ ...prev, [item.id]: true }));
                      }
                    }}
                    className="mx-auto max-h-[76vh] w-full object-contain transition-opacity duration-200 group-hover:opacity-95"
                  />
                </button>
              ) : (
                <div className="flex min-h-[260px] w-full flex-col items-center justify-center p-8 text-center text-zinc-500">
                  <Film className="h-7 w-7 text-zinc-600" />
                  <span className="mt-2 max-w-full truncate font-mono text-xs">{item.filename}</span>
                </div>
              )}
            </div>

            {/* Editorial Caption & Action Footer */}
            <footer className="flex flex-col gap-3 border-t border-zinc-800/60 px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-5">
              <div className="min-w-0 space-y-1">
                <p className="truncate text-sm font-medium text-zinc-100">{item.filename}</p>
                {item.tags.length > 0 && (
                  <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-zinc-400">
                    {item.tags.slice(0, 6).map((tag) =>
                      onSelectTag ? (
                        <button
                          key={tag}
                          type="button"
                          onClick={() => onSelectTag(tag)}
                          className="transition-colors hover:text-[#E5C989]"
                        >
                          #{tag}
                        </button>
                      ) : (
                        <span key={tag}>#{tag}</span>
                      ),
                    )}
                  </div>
                )}
              </div>

              <div className="flex shrink-0 items-center gap-2">
                <button
                  type="button"
                  onClick={() => void onToggleFavorite(item)}
                  className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                    item.is_favorite
                      ? 'border-rose-500/50 bg-rose-600/15 text-rose-300'
                      : 'border-zinc-800 bg-[#17171D] text-zinc-300 hover:border-[#D6B46C]/40 hover:text-white'
                  }`}
                >
                  <Heart className={`h-3.5 w-3.5 ${item.is_favorite ? 'fill-current text-rose-500' : ''}`} />
                  {item.is_favorite ? 'Favorited' : 'Favorite'}
                </button>

                <button
                  type="button"
                  onClick={() => onOpenLightbox(idx)}
                  className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-800 bg-[#17171D] px-3 py-1.5 text-xs font-medium text-zinc-200 transition-colors hover:border-[#D6B46C]/40 hover:text-white"
                >
                  <Maximize2 className="h-3.5 w-3.5 text-[#D6B46C]" />
                  Inspect
                </button>
              </div>
            </footer>
          </article>
        );
      })}

      {/* Unified Stash Scenes in Card Feed Mode */}
      {stashScenes.map((scene) => {
        const durationLabel = formatDuration(scene.duration_sec);
        return (
          <article
            key={`feed-stash-${scene.id}`}
            className="overflow-hidden rounded-xl border border-zinc-800/85 bg-[#111114] transition-colors duration-200 hover:border-[#D6B46C]/40"
          >
            <header className="flex items-center justify-between gap-3 border-b border-zinc-800/60 px-4 py-3 sm:px-5">
              <div className="flex min-w-0 items-center gap-2 text-xs text-zinc-300">
                <Film className="h-4 w-4 shrink-0 text-rose-500" />
                <span className="font-semibold text-rose-300">Stash Scene</span>
                {scene.studio_name && (
                  <>
                    <span className="text-zinc-600" aria-hidden="true">
                      ·
                    </span>
                    <span className="truncate text-[#D6B46C]">{scene.studio_name}</span>
                  </>
                )}
                {scene.date && (
                  <>
                    <span className="text-zinc-600" aria-hidden="true">
                      ·
                    </span>
                    <span className="font-mono text-[11px] tabular-nums text-zinc-400">
                      {scene.date}
                    </span>
                  </>
                )}
              </div>

              <div className="flex shrink-0 items-center gap-2 font-mono text-[11px] tabular-nums text-zinc-300">
                {scene.resolution && (
                  <span className="font-semibold text-[#D6B46C]">{scene.resolution}</span>
                )}
                {durationLabel && <span>{durationLabel}</span>}
              </div>
            </header>

            <button
              type="button"
              onClick={() => onOpenStashScene?.(scene)}
              className="group relative block aspect-video w-full overflow-hidden bg-[#050507] text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#D6B46C]"
            >
              {scene.screenshot_url && !brokenSceneIds[scene.id] ? (
                <img
                  src={scene.screenshot_url}
                  alt={scene.title}
                  loading="lazy"
                  referrerPolicy="no-referrer"
                  onError={() => setBrokenSceneIds((prev) => ({ ...prev, [scene.id]: true }))}
                  className="h-full w-full object-cover transition-transform duration-300 ease-out group-hover:scale-[1.02]"
                />
              ) : (
                <div className="flex h-full w-full flex-col items-center justify-center p-8 text-center text-zinc-500">
                  <Film className="h-8 w-8 text-zinc-600" />
                  <span className="mt-2 max-w-full truncate font-mono text-xs">{scene.title}</span>
                </div>
              )}

              <div
                className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/75 via-black/15 to-transparent"
                aria-hidden="true"
              />

              <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
                <span className="inline-flex h-14 w-14 items-center justify-center rounded-full border border-white/20 bg-rose-600/90 text-white shadow-2xl transition-transform duration-200 group-hover:scale-105">
                  <Play className="ml-0.5 h-6 w-6 fill-current" />
                </span>
              </div>

              {durationLabel && (
                <span className="pointer-events-none absolute right-3 bottom-3 rounded bg-black/80 px-2 py-0.5 font-mono text-xs font-medium tabular-nums text-white">
                  {durationLabel}
                </span>
              )}
            </button>

            <footer className="flex flex-col gap-3 border-t border-zinc-800/60 px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-5">
              <div className="min-w-0">
                <h3 className="font-editorial truncate text-lg font-semibold text-white">
                  {scene.title}
                </h3>
                {scene.tags && scene.tags.length > 0 && (
                  <p className="mt-0.5 truncate text-xs text-zinc-400">
                    {scene.tags.slice(0, 5).map((t) => `#${t}`).join('  ')}
                  </p>
                )}
              </div>

              <div className="flex shrink-0 items-center gap-2">
                <button
                  type="button"
                  onClick={() => onOpenStashScene?.(scene)}
                  className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg bg-rose-600 px-3.5 py-1.5 text-xs font-medium text-white transition-colors hover:bg-rose-500"
                >
                  <Play className="h-3.5 w-3.5 fill-current" />
                  Play Scene
                </button>
                {scene.stash_url && (
                  <a
                    href={scene.stash_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 whitespace-nowrap rounded-lg border border-zinc-800 bg-[#17171D] px-3 py-1.5 text-xs text-zinc-300 transition-colors hover:border-[#D6B46C]/40 hover:text-white"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                    Stash
                  </a>
                )}
              </div>
            </footer>
          </article>
        );
      })}
    </div>
  );
}
