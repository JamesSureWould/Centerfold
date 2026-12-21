import { useState } from 'react';
import { Film, Heart, Play } from 'lucide-react';
import { isModifiedClick, personHref } from '../lib/router';
import type { MediaItem, StashScene } from '../types/centerfold';

interface MasonryGridProps {
  items: MediaItem[];
  stashScenes?: StashScene[];
  onOpenLightbox: (index: number) => void;
  onOpenStashScene?: (scene: StashScene) => void;
  onToggleFavorite: (item: MediaItem) => Promise<void>;
  onSelectPerson?: (personId: number) => void;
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

export function MasonryGrid({
  items,
  stashScenes = [],
  onOpenLightbox,
  onOpenStashScene,
  onToggleFavorite,
  onSelectPerson,
  emptyTitle = 'No media in this view',
  emptyMessage = 'Adjust your filters or run a library scan in Settings to index local files.',
}: MasonryGridProps) {
  const [hoveredId, setHoveredId] = useState<number | null>(null);
  const [brokenIds, setBrokenIds] = useState<Record<number, boolean>>({});
  const [brokenSceneIds, setBrokenSceneIds] = useState<Record<string, boolean>>({});

  if (items.length === 0 && stashScenes.length === 0) {
    return (
      <div className="rounded-2xl border border-zinc-800 bg-[#121215] px-8 py-16 text-center">
        <h3 className="font-editorial text-2xl font-semibold text-white">{emptyTitle}</h3>
        <p className="mx-auto mt-2 max-w-md text-sm text-zinc-400">{emptyMessage}</p>
      </div>
    );
  }

  return (
    <div className="columns-1 gap-5 space-y-5 sm:columns-2 lg:columns-3 xl:columns-4">
      {items.map((item, idx) => {
        const isPlayable = item.media_type === 'video' || item.media_type === 'gif';
        const isHoveringVideo =
          hoveredId === item.id && item.media_type === 'video' && Boolean(item.preview_url);
        const isHoveringGif =
          hoveredId === item.id && item.media_type === 'gif' && Boolean(item.preview_url);
        const imgSrc = isHoveringGif ? item.preview_url : item.thumb_url;
        const durationLabel = formatDuration(item.duration_sec);

        const aspectRatioStyle =
          item.width && item.height
            ? { aspectRatio: `${item.width} / ${item.height}` }
            : { aspectRatio: '3 / 4' };

        return (
          <article
            key={`media-${item.id}`}
            onMouseEnter={() => setHoveredId(item.id)}
            onMouseLeave={() => setHoveredId(null)}
            onClick={() => onOpenLightbox(idx)}
            className="group relative mb-5 break-inside-avoid cursor-pointer overflow-hidden rounded-2xl border border-zinc-800/90 bg-[#121215] transition-colors hover:border-zinc-700"
          >
            <div className="relative w-full overflow-hidden bg-[#09090B]" style={aspectRatioStyle}>
              {isHoveringVideo && item.preview_url ? (
                <video
                  src={item.preview_url}
                  autoPlay
                  muted
                  loop
                  playsInline
                  className="h-full w-full object-cover"
                />
              ) : imgSrc && !brokenIds[item.id] ? (
                <img
                  src={imgSrc}
                  alt={item.filename}
                  loading="lazy"
                  referrerPolicy="no-referrer"
                  onError={() => setBrokenIds((prev) => ({ ...prev, [item.id]: true }))}
                  className="h-full w-full object-cover transition-transform duration-200 ease-out group-hover:scale-[1.02]"
                />
              ) : (
                <div className="flex h-full w-full flex-col items-center justify-center p-6 text-center text-zinc-500">
                  <Film className="h-6 w-6" />
                  <span className="mt-2 max-w-full truncate font-mono text-xs">{item.filename}</span>
                </div>
              )}

              {/* Measured Scrim */}
              <div
                className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/85 via-black/15 to-transparent opacity-90 transition-opacity group-hover:opacity-100"
                aria-hidden="true"
              />

              {/* Clip / Video Duration Affordance */}
              {isPlayable && (
                <div className="pointer-events-none absolute top-3 left-3 inline-flex items-center gap-1 rounded-md bg-black/70 px-2 py-1 font-mono text-[11px] tabular-nums text-zinc-100 backdrop-blur-xs">
                  <Play className="h-3 w-3 fill-current" />
                  <span>{durationLabel || item.media_type.toUpperCase()}</span>
                </div>
              )}

              {/* Quick Favorite Toggle */}
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  void onToggleFavorite(item);
                }}
                className={`absolute top-3 right-3 inline-flex h-9 w-9 items-center justify-center rounded-full bg-black/65 backdrop-blur-xs transition-all ${
                  item.is_favorite
                    ? 'text-rose-500 opacity-100'
                    : 'text-zinc-200 opacity-0 hover:text-white group-hover:opacity-100 focus-visible:opacity-100'
                }`}
                aria-label={item.is_favorite ? `Unfavorite ${item.filename}` : `Favorite ${item.filename}`}
              >
                <Heart className={`h-4 w-4 ${item.is_favorite ? 'fill-current' : ''}`} />
              </button>

              {/* Clean Unboxed Metadata Footer */}
              <div className="absolute inset-x-0 bottom-0 p-4">
                <div className="flex items-center justify-between gap-2">
                  {item.person_id && item.person_name && onSelectPerson ? (
                    <a
                      href={personHref(item.person_id)}
                      onClick={(e) => {
                        e.stopPropagation();
                        if (isModifiedClick(e)) return;
                        e.preventDefault();
                        onSelectPerson(item.person_id!);
                      }}
                      className="truncate text-left text-sm font-medium text-white hover:underline"
                    >
                      {item.person_name}
                    </a>
                  ) : (
                    <span className="truncate text-sm font-medium text-white">
                      {item.person_name || item.artist_name || item.filename}
                    </span>
                  )}
                </div>

                <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-zinc-300">
                  <span>{item.source_name || (item.library_section === 'artists' ? 'Artists' : '_Unsorted')}</span>
                  {item.tags.length > 0 && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="truncate text-zinc-400">
                        {item.tags.slice(0, 2).map((t) => `#${t}`).join(' ')}
                      </span>
                    </>
                  )}
                </div>
              </div>
            </div>
          </article>
        );
      })}

      {/* Unified Stash Scenes in the Same Feed */}
      {stashScenes.map((scene) => {
        const durationLabel = formatDuration(scene.duration_sec);
        const aspectRatioStyle =
          scene.width && scene.height
            ? { aspectRatio: `${scene.width} / ${scene.height}` }
            : { aspectRatio: '16 / 9' };

        return (
          <article
            key={`stash-${scene.id}`}
            role="button"
            tabIndex={0}
            onClick={() => onOpenStashScene?.(scene)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                onOpenStashScene?.(scene);
              }
            }}
            className="group relative mb-5 break-inside-avoid cursor-pointer overflow-hidden rounded-2xl border border-zinc-800/90 bg-[#121215] transition-colors hover:border-zinc-700 focus-visible:border-rose-500 focus-visible:outline-none"
          >
            <div className="relative w-full overflow-hidden bg-[#09090B]" style={aspectRatioStyle}>
              {scene.screenshot_url && !brokenSceneIds[scene.id] ? (
                <img
                  src={scene.screenshot_url}
                  alt={scene.title}
                  loading="lazy"
                  referrerPolicy="no-referrer"
                  onError={() => setBrokenSceneIds((prev) => ({ ...prev, [scene.id]: true }))}
                  className="h-full w-full object-cover transition-transform duration-200 ease-out group-hover:scale-[1.02]"
                />
              ) : (
                <div className="flex h-full w-full flex-col items-center justify-center p-6 text-center text-zinc-500">
                  <Film className="h-6 w-6" />
                  <span className="mt-2 max-w-full truncate font-mono text-xs">{scene.title}</span>
                </div>
              )}

              {/* Measured Scrim */}
              <div
                className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/90 via-black/20 to-transparent opacity-90 transition-opacity group-hover:opacity-100"
                aria-hidden="true"
              />

              {/* Centered Play Affordance on Hover */}
              <div className="pointer-events-none absolute inset-0 flex items-center justify-center opacity-0 transition-opacity group-hover:opacity-100">
                <span className="inline-flex h-11 w-11 items-center justify-center rounded-full bg-rose-600/90 text-white shadow-lg">
                  <Play className="ml-0.5 h-5 w-5 fill-current" />
                </span>
              </div>

              {/* Duration & Resolution Overlay */}
              <div className="pointer-events-none absolute top-3 left-3 inline-flex items-center gap-1.5 rounded-md bg-black/75 px-2 py-1 font-mono text-[11px] tabular-nums text-zinc-100 backdrop-blur-xs">
                <Play className="h-3 w-3 fill-current text-rose-400" />
                <span>{durationLabel || 'VIDEO'}</span>
                {scene.resolution && (
                  <>
                    <span className="text-zinc-500" aria-hidden="true">
                      ·
                    </span>
                    <span className="text-zinc-300">{scene.resolution}</span>
                  </>
                )}
              </div>

              {/* Clean Unboxed Metadata Footer */}
              <div className="absolute inset-x-0 bottom-0 p-4">
                <p className="line-clamp-2 text-sm font-medium text-white">{scene.title}</p>
                <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-zinc-300">
                  <span className="text-rose-300">Stash</span>
                  {scene.studio_name && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="truncate">{scene.studio_name}</span>
                    </>
                  )}
                  {scene.date && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="font-mono text-[11px] tabular-nums text-zinc-400">
                        {scene.date}
                      </span>
                    </>
                  )}
                </div>
              </div>
            </div>
          </article>
        );
      })}
    </div>
  );
}
