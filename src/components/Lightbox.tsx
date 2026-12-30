import React, { useEffect, useRef, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FolderInput,
  Heart,
  Info,
  Pause,
  Play,
  Plus,
  Trash2,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react';
import { isModifiedClick, personHref } from '../lib/router';
import type { MediaItem, MediaReassignPayload, Person } from '../types/centerfold';

interface LightboxProps {
  items: MediaItem[];
  currentIndex: number | null;
  people: Person[];
  onClose: () => void;
  onNavigate: (nextIndex: number) => void;
  onToggleFavorite: (item: MediaItem) => Promise<void>;
  onAddTag: (mediaId: number, tag: string) => Promise<void>;
  onRemoveTag: (mediaId: number, tag: string) => Promise<void>;
  onReassign: (mediaId: number, payload: MediaReassignPayload) => Promise<void>;
  onDelete: (mediaId: number) => Promise<void>;
  onOpenPerson?: (personId: number) => void;
}

function isSafeHttpUrl(url: string | null): boolean {
  if (!url) return false;
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:';
  } catch {
    return false;
  }
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function Lightbox({
  items,
  currentIndex,
  people,
  onClose,
  onNavigate,
  onToggleFavorite,
  onAddTag,
  onRemoveTag,
  onReassign,
  onDelete,
  onOpenPerson,
}: LightboxProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(true);
  const [muted, setMuted] = useState(false);
  const [paused, setPaused] = useState(false);

  const [tagInput, setTagInput] = useState('');
  const [targetPersonId, setTargetPersonId] = useState<string>('');
  const [newPersonName, setNewPersonName] = useState('');
  const [targetSource, setTargetSource] = useState('');
  const [moveToUnsorted, setMoveToUnsorted] = useState(false);

  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const item = currentIndex !== null ? items[currentIndex] ?? null : null;

  // Sync reassign fields whenever active media item changes
  useEffect(() => {
    if (!item) return;
    setTargetPersonId(item.person_id ? String(item.person_id) : '');
    setNewPersonName('');
    setTargetSource(item.source_name || 'Gallery');
    setMoveToUnsorted(item.library_section === 'unsorted');
    setConfirmDelete(false);
    setFeedback(null);
    setError(null);
    setPaused(false);
  }, [item?.id, item?.person_id, item?.source_name, item?.library_section]);

  // Keyboard shortcuts: Left/Right navigate, F favorite, M mute, Space play/pause, Esc close
  useEffect(() => {
    if (currentIndex === null || !item) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isEditing =
        target !== null &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable);

      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
        return;
      }

      if (isEditing) return;

      if (e.key === 'ArrowLeft') {
        e.preventDefault();
        if (currentIndex > 0) onNavigate(currentIndex - 1);
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        if (currentIndex < items.length - 1) onNavigate(currentIndex + 1);
      } else if (e.key === 'f' || e.key === 'F') {
        e.preventDefault();
        void onToggleFavorite(item);
      } else if (e.key === 'm' || e.key === 'M') {
        if (item.media_type === 'video' && videoRef.current) {
          e.preventDefault();
          const nextMuted = !videoRef.current.muted;
          videoRef.current.muted = nextMuted;
          setMuted(nextMuted);
        }
      } else if (e.code === 'Space' || e.key === ' ') {
        if (item.media_type === 'video' && videoRef.current) {
          e.preventDefault();
          if (videoRef.current.paused) {
            void videoRef.current.play();
            setPaused(false);
          } else {
            videoRef.current.pause();
            setPaused(true);
          }
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [currentIndex, item, items.length, onClose, onNavigate, onToggleFavorite]);

  if (currentIndex === null || !item) return null;

  const hasPrev = currentIndex > 0;
  const hasNext = currentIndex < items.length - 1;

  const togglePlayPause = () => {
    const vid = videoRef.current;
    if (!vid) return;
    if (vid.paused) {
      void vid.play();
      setPaused(false);
    } else {
      vid.pause();
      setPaused(true);
    }
  };

  const toggleMute = () => {
    const vid = videoRef.current;
    if (!vid) return;
    vid.muted = !vid.muted;
    setMuted(vid.muted);
  };

  const handleAddTag = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tagInput.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await onAddTag(item.id, tagInput.trim());
      setTagInput('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to add tag.');
    } finally {
      setBusy(false);
    }
  };

  const handleReassignSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const payload: MediaReassignPayload = moveToUnsorted
        ? { move_to_unsorted: true }
        : {
            person_id: targetPersonId && targetPersonId !== '__new__' ? Number(targetPersonId) : null,
            person_name: targetPersonId === '__new__' ? newPersonName.trim() : null,
            source_name: targetSource.trim() || 'Gallery',
            move_to_unsorted: false,
          };
      if (!payload.move_to_unsorted && !payload.person_id && !payload.person_name) {
        setError('Select a Person, enter a new name, or choose _Unsorted.');
        setBusy(false);
        return;
      }
      await onReassign(item.id, payload);
      setFeedback('File moved and database updated.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reassign media.');
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteConfirmed = async () => {
    setBusy(true);
    setError(null);
    try {
      await onDelete(item.id);
      if (items.length <= 1) {
        onClose();
      } else if (currentIndex >= items.length - 1) {
        onNavigate(currentIndex - 1);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete media.');
    } finally {
      setBusy(false);
      setConfirmDelete(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex flex-col bg-[#050507]/97 backdrop-blur-md"
      role="dialog"
      aria-modal="true"
      aria-label={`Viewing ${item.filename}`}
    >
      {/* Top Bar */}
      <div className="flex items-center justify-between gap-4 border-b border-zinc-800/80 bg-[#0A0A0E]/90 px-5 py-3">
        <div className="flex min-w-0 items-center gap-3">
          <span className="font-mono text-xs tabular-nums text-[#E5C989]">
            {currentIndex + 1} / {items.length}
          </span>
          <span aria-hidden="true" className="text-zinc-700">/</span>
          <span className="truncate text-sm font-medium text-zinc-100">{item.filename}</span>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {item.media_type === 'video' && (
            <>
              <button
                type="button"
                onClick={togglePlayPause}
                className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-800 bg-[#111114] text-zinc-300 transition-colors hover:border-[#D6B46C]/50 hover:text-white"
                aria-label={paused ? 'Play video (Space)' : 'Pause video (Space)'}
                title="Play / Pause (Space)"
              >
                {paused ? <Play className="h-4 w-4" /> : <Pause className="h-4 w-4" />}
              </button>
              <button
                type="button"
                onClick={toggleMute}
                className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-800 bg-[#111114] text-zinc-300 transition-colors hover:border-[#D6B46C]/50 hover:text-white"
                aria-label={muted ? 'Unmute video (M)' : 'Mute video (M)'}
                title="Mute / Unmute (M)"
              >
                {muted ? <VolumeX className="h-4 w-4" /> : <Volume2 className="h-4 w-4" />}
              </button>
            </>
          )}

          <button
            type="button"
            onClick={() => void onToggleFavorite(item)}
            className={`inline-flex h-9 w-9 items-center justify-center rounded-lg border transition-colors ${
              item.is_favorite
                ? 'border-[#E11D48]/60 bg-[#E11D48]/15 text-rose-400'
                : 'border-zinc-800 bg-[#111114] text-zinc-300 hover:border-[#D6B46C]/50 hover:text-white'
            }`}
            aria-label="Toggle favorite (F)"
            title="Favorite (F)"
          >
            <Heart className={`h-4 w-4 ${item.is_favorite ? 'fill-current' : ''}`} />
          </button>

          <button
            type="button"
            onClick={() => setDrawerOpen((prev) => !prev)}
            className={`inline-flex h-9 items-center gap-1.5 whitespace-nowrap rounded-lg border px-3 text-xs font-medium transition-colors ${
              drawerOpen
                ? 'border-[#D6B46C]/55 bg-[#D6B46C]/15 text-[#E5C989]'
                : 'border-zinc-800 bg-[#111114] text-zinc-300 hover:border-[#D6B46C]/45 hover:text-white'
            }`}
            aria-label="Toggle metadata drawer"
          >
            <Info className="h-3.5 w-3.5" />
            Details
          </button>

          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-800 bg-[#111114] text-zinc-300 transition-colors hover:border-[#D6B46C]/50 hover:text-white"
            aria-label="Close lightbox (Esc)"
            title="Close (Esc)"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Main Stage + Optional Metadata Drawer */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* Media Viewport */}
        <div className="relative flex min-w-0 flex-1 items-center justify-center p-4 sm:p-8">
          {hasPrev && (
            <button
              type="button"
              onClick={() => onNavigate(currentIndex - 1)}
              className="absolute top-1/2 left-4 z-10 inline-flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full border border-zinc-800 bg-[#08080A]/80 text-zinc-200 backdrop-blur-md transition-colors hover:border-[#D6B46C]/60 hover:text-white"
              aria-label="Previous item (Left Arrow)"
            >
              <ChevronLeft className="h-5 w-5" />
            </button>
          )}

          {item.media_type === 'video' ? (
            <video
              key={item.id}
              ref={videoRef}
              src={item.stream_url}
              controls
              autoPlay
              muted={muted}
              onPlay={() => setPaused(false)}
              onPause={() => setPaused(true)}
              className="max-h-full max-w-full rounded-xl object-contain shadow-2xl shadow-black/80"
            />
          ) : (
            <img
              key={item.id}
              src={item.stream_url}
              alt={item.filename}
              referrerPolicy="no-referrer"
              className="max-h-full max-w-full rounded-xl object-contain shadow-2xl shadow-black/80"
            />
          )}

          {hasNext && (
            <button
              type="button"
              onClick={() => onNavigate(currentIndex + 1)}
              className="absolute top-1/2 right-4 z-10 inline-flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full border border-zinc-800 bg-[#08080A]/80 text-zinc-200 backdrop-blur-md transition-colors hover:border-[#D6B46C]/60 hover:text-white"
              aria-label="Next item (Right Arrow)"
            >
              <ChevronRight className="h-5 w-5" />
            </button>
          )}
        </div>

        {/* Metadata & Triage Drawer */}
        {drawerOpen && (
          <aside className="flex w-full max-w-sm shrink-0 flex-col justify-between overflow-y-auto border-l border-zinc-800/90 bg-[#0D0D11] p-6">
            <div className="space-y-6">
              {error && (
                <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-3.5 py-2.5 text-xs text-rose-200">
                  {error}
                </div>
              )}
              {feedback && (
                <div className="rounded-lg border border-zinc-700 bg-zinc-900 px-3.5 py-2.5 text-xs text-zinc-200">
                  {feedback}
                </div>
              )}

              {/* Attribution Summary */}
              <div className="space-y-2 border-b border-zinc-800/80 pb-5">
                <div className="text-xs text-zinc-500">Subject &amp; Source</div>
                <div className="flex items-baseline justify-between gap-2">
                  {item.person_id && item.person_name && onOpenPerson ? (
                    <a
                      href={personHref(item.person_id)}
                      onClick={(e) => {
                        if (isModifiedClick(e)) return;
                        e.preventDefault();
                        onClose();
                        onOpenPerson(item.person_id!);
                      }}
                      className="font-editorial text-xl font-semibold text-white hover:text-rose-400"
                    >
                      {item.person_name}
                    </a>
                  ) : (
                    <span className="font-editorial text-xl font-semibold text-white">
                      {item.person_name || item.artist_name || 'Unattributed'}
                    </span>
                  )}
                  <span className="text-xs text-zinc-400">{item.source_name || item.library_section}</span>
                </div>
              </div>

              {/* File Metadata */}
              <dl className="space-y-3 border-b border-zinc-800/80 pb-5 text-xs">
                <div>
                  <dt className="text-zinc-500">File Path</dt>
                  <dd className="mt-1 break-all font-mono text-zinc-200">/data/{item.relative_path}</dd>
                </div>

                <div>
                  <dt className="text-zinc-500">Source URL</dt>
                  <dd className="mt-1">
                    {isSafeHttpUrl(item.source_url) ? (
                      <a
                        href={item.source_url ?? undefined}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex max-w-full items-center gap-1 break-all text-rose-400 hover:underline"
                      >
                        <span className="truncate">{item.source_url}</span>
                        <ExternalLink className="h-3 w-3 shrink-0" />
                      </a>
                    ) : (
                      <span className="text-zinc-500">No external source URL recorded</span>
                    )}
                  </dd>
                </div>

                <div className="grid grid-cols-2 gap-3 pt-1">
                  <div>
                    <dt className="text-zinc-500">Dimensions</dt>
                    <dd className="mt-0.5 font-mono tabular-nums text-zinc-200">
                      {item.width && item.height ? `${item.width} × ${item.height}` : '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-zinc-500">File Size</dt>
                    <dd className="mt-0.5 font-mono tabular-nums text-zinc-200">
                      {formatBytes(item.file_size)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-zinc-500">Type</dt>
                    <dd className="mt-0.5 font-mono text-zinc-200">{item.mime_type}</dd>
                  </div>
                  <div>
                    <dt className="text-zinc-500">SHA-256</dt>
                    <dd className="mt-0.5 font-mono text-zinc-300">{item.sha256.slice(0, 12)}</dd>
                  </div>
                </div>
              </dl>

              {/* Tags */}
              <section className="space-y-3 border-b border-zinc-800/80 pb-5">
                <div className="flex items-baseline justify-between">
                  <h3 className="text-xs font-semibold text-zinc-200">Tags</h3>
                  <span className="font-mono text-xs tabular-nums text-zinc-500">{item.tags.length}</span>
                </div>

                {item.tags.length === 0 ? (
                  <p className="text-xs text-zinc-500">No tags assigned.</p>
                ) : (
                  <div className="flex flex-wrap gap-x-3 gap-y-1.5 text-xs">
                    {item.tags.map((tag) => (
                      <span key={tag} className="inline-flex items-center gap-1 text-zinc-200">
                        <span className="text-zinc-500">#</span>
                        <span>{tag}</span>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void onRemoveTag(item.id, tag)}
                          className="ml-0.5 text-zinc-500 hover:text-rose-400"
                          aria-label={`Remove tag ${tag}`}
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </span>
                    ))}
                  </div>
                )}

                <form onSubmit={handleAddTag} className="flex gap-2">
                  <input
                    type="text"
                    value={tagInput}
                    onChange={(e) => setTagInput(e.target.value)}
                    placeholder="Add tag..."
                    className="min-w-0 flex-1 rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-1.5 text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
                  />
                  <button
                    type="submit"
                    disabled={busy || !tagInput.trim()}
                    className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-100 hover:bg-zinc-800 disabled:opacity-40"
                  >
                    <Plus className="h-3 w-3" />
                    Add
                  </button>
                </form>
              </section>

              {/* Reassign Person / Source (Physical Move) */}
              <form onSubmit={handleReassignSubmit} className="space-y-3 border-b border-zinc-800/80 pb-5">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-zinc-200">
                  <FolderInput className="h-3.5 w-3.5 text-zinc-400" />
                  <span>Reassign &amp; Move File</span>
                </div>

                <label className="flex cursor-pointer items-center gap-2 text-xs text-zinc-400">
                  <input
                    type="checkbox"
                    checked={moveToUnsorted}
                    onChange={(e) => setMoveToUnsorted(e.target.checked)}
                    className="h-3.5 w-3.5 rounded border-zinc-700 bg-zinc-900 accent-rose-600"
                  />
                  Move to /data/_Unsorted/
                </label>

                {!moveToUnsorted && (
                  <>
                    <div>
                      <label className="block text-[11px] text-zinc-500">Target Subject</label>
                      <select
                        value={targetPersonId}
                        onChange={(e) => setTargetPersonId(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-xs text-zinc-100 focus:border-rose-600 focus:outline-none"
                      >
                        <option value="">Select subject...</option>
                        {people.map((p) => (
                          <option key={p.id} value={String(p.id)}>
                            {p.display_name}
                          </option>
                        ))}
                        <option value="__new__">+ Create new subject...</option>
                      </select>
                    </div>

                    {targetPersonId === '__new__' && (
                      <input
                        type="text"
                        value={newPersonName}
                        onChange={(e) => setNewPersonName(e.target.value)}
                        placeholder="New person full name"
                        className="w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
                      />
                    )}

                    <div>
                      <label className="block text-[11px] text-zinc-500">Source Folder</label>
                      <input
                        type="text"
                        value={targetSource}
                        onChange={(e) => setTargetSource(e.target.value)}
                        placeholder="e.g. Playboy, Vogue, or Gallery"
                        className="mt-1 w-full rounded-lg border border-zinc-800 bg-[#09090B] px-3 py-2 text-xs text-zinc-100 placeholder:text-zinc-600 focus:border-rose-600 focus:outline-none"
                      />
                    </div>
                  </>
                )}

                <button
                  type="submit"
                  disabled={busy}
                  className="w-full whitespace-nowrap rounded-lg bg-zinc-100 px-3 py-2 text-xs font-semibold text-zinc-950 transition-colors hover:bg-white disabled:opacity-50"
                >
                  {busy ? 'Moving...' : 'Move & Reassign'}
                </button>
              </form>

              {/* Delete Action */}
              <div className="space-y-2">
                {!confirmDelete ? (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setConfirmDelete(true)}
                    className="inline-flex w-full items-center justify-center gap-1.5 whitespace-nowrap rounded-lg border border-rose-900/60 px-3 py-2 text-xs font-medium text-rose-400 transition-colors hover:bg-rose-950/60"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Delete Media File
                  </button>
                ) : (
                  <div className="space-y-2 rounded-xl border border-rose-500/40 bg-rose-950/30 p-3">
                    <p className="text-xs text-rose-200">
                      Permanently delete this file from /media and remove its database record?
                    </p>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => setConfirmDelete(false)}
                        className="flex-1 rounded-lg border border-zinc-700 py-1.5 text-xs text-zinc-300 hover:bg-zinc-800"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleDeleteConfirmed()}
                        className="flex-1 rounded-lg bg-rose-600 py-1.5 text-xs font-medium text-white hover:bg-rose-500"
                      >
                        Confirm Delete
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Quiet Shortcut Reference */}
            <div className="mt-6 border-t border-zinc-800/80 pt-4 text-[11px] leading-relaxed text-zinc-500">
              Shortcuts: <span className="font-mono text-zinc-400">← / →</span> Navigate ·{' '}
              <span className="font-mono text-zinc-400">F</span> Favorite ·{' '}
              <span className="font-mono text-zinc-400">M</span> Mute ·{' '}
              <span className="font-mono text-zinc-400">Space</span> Play/Pause ·{' '}
              <span className="font-mono text-zinc-400">Esc</span> Close
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}
