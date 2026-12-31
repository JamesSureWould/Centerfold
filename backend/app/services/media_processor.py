"""Media inspection (Pillow / ffprobe) and /config/cache/ WebP thumbnail & hover preview generator."""

from __future__ import annotations

import json
import logging
import re
import shutil
import struct
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.storage import MediaKind, StorageManager, safe_resolve

logger = logging.getLogger("centerfold.media_processor")

try:
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover - allows stdlib-only test runs outside Docker
    Image = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]

_EXIF_DATE_RE = re.compile(r"^(\d{4}):(\d{2}):(\d{2})[ T](\d{2}):(\d{2}):(\d{2})")


def normalize_original_date(raw: Any) -> str | None:
    """Normalize EXIF, ISO-8601, YYYYMMDD, or Unix epoch timestamps into ISO-8601 UTC."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        if val > 1e12:
            val /= 1000.0
        if 94668480 <= val <= 4102444800:  # 1973..2100
            try:
                return datetime.fromtimestamp(val, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            except (OSError, OverflowError, ValueError):
                return None
        return None

    text = str(raw).strip()
    if not text:
        return None

    exif_match = _EXIF_DATE_RE.match(text)
    if exif_match:
        y, mo, d, h, mi, s = exif_match.groups()
        if y != "0000":
            return f"{y}-{mo}-{d}T{h}:{mi}:{s}Z"
        return None

    if re.fullmatch(r"\d{8}", text):
        return f"{text[0:4]}-{text[4:6]}-{text[6:8]}T00:00:00Z"

    if re.fullmatch(r"\d{10,13}(?:\.\d+)?", text):
        try:
            return normalize_original_date(float(text))
        except ValueError:
            return None

    try:
        iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


@dataclass(slots=True)
class MediaProbeResult:
    width: int | None = None
    height: int | None = None
    duration_sec: float | None = None
    fps: float | None = None
    is_animated: bool = False
    captured_date: str | None = None
    phash: str | None = None


@dataclass(slots=True)
class CacheGenerationResult:
    thumb_rel_path: str | None = None
    preview_rel_path: str | None = None


def phash_hamming_distance(hash_a: str | None, hash_b: str | None) -> int:
    """Compute bitwise Hamming distance between two 16-char hex 64-bit perceptual hashes."""
    if not hash_a or not hash_b:
        return 64
    try:
        return (int(hash_a.strip(), 16) ^ int(hash_b.strip(), 16)).bit_count()
    except ValueError:
        return 64


def media_quality_score(
    width: int | None,
    height: int | None,
    file_size: int | None,
) -> tuple[int, int]:
    """
    Rank media file quality deterministically:
      1. Pixel count (width * height) — higher resolution always wins
      2. File size in bytes — tie-breaker favoring higher bitrate / less lossy compression
    """
    w = int(width) if width and int(width) > 0 else 0
    h = int(height) if height and int(height) > 0 else 0
    size = int(file_size) if file_size and int(file_size) > 0 else 0
    return (w * h, size)


def _compute_pil_dhash(img: Any) -> str | None:
    """Compute a 64-bit difference hash (9x8 grayscale horizontal gradient) using Pillow."""
    if Image is None:
        return None
    try:
        gray = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        pixels = list(gray.getdata())
        if len(pixels) != 72:
            return None
        bits = 0
        for row in range(8):
            offset = row * 9
            for col in range(8):
                bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
        return f"{bits:016x}"
    except Exception:
        return None


def _probe_image_dimensions_stdlib(file_path: Path) -> tuple[int | None, int | None]:
    """Minimal pure-Python PNG/GIF/JPEG SOF header parser used only when Pillow is unavailable."""
    try:
        with file_path.open("rb") as fh:
            head = fh.read(32)
            if len(head) >= 24 and head[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", head[16:24])
                return (int(w), int(h)) if w > 0 and h > 0 else (None, None)
            if len(head) >= 10 and head[:6] in (b"GIF87a", b"GIF89a"):
                w, h = struct.unpack("<HH", head[6:10])
                return (int(w), int(h)) if w > 0 and h > 0 else (None, None)
            if len(head) >= 2 and head[:2] == b"\xff\xd8":
                fh.seek(2)
                while True:
                    marker_prefix = fh.read(1)
                    if not marker_prefix:
                        break
                    if marker_prefix != b"\xff":
                        continue
                    marker = fh.read(1)
                    while marker == b"\xff":
                        marker = fh.read(1)
                    if not marker:
                        break
                    m = marker[0]
                    if m in (0xD8, 0xD9, 0x01) or (0xD0 <= m <= 0xD7):
                        continue
                    seg_len_bytes = fh.read(2)
                    if len(seg_len_bytes) < 2:
                        break
                    seg_len = struct.unpack(">H", seg_len_bytes)[0]
                    if seg_len < 2:
                        break
                    if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                        sof = fh.read(5)
                        if len(sof) == 5:
                            h, w = struct.unpack(">HH", sof[1:5])
                            return (int(w), int(h)) if w > 0 and h > 0 else (None, None)
                        break
                    fh.seek(seg_len - 2, 1)
    except OSError:
        return None, None
    return None, None


def _parse_rate(rate_str: str | None) -> float | None:
    if not rate_str or rate_str in {"0/0", "N/A"}:
        return None
    if "/" in rate_str:
        num_str, den_str = rate_str.split("/", 1)
        try:
            num = float(num_str)
            den = float(den_str)
            return round(num / den, 3) if den > 0 else None
        except ValueError:
            return None
    try:
        return round(float(rate_str), 3)
    except ValueError:
        return None


class MediaProcessor:
    """Extracts media dimensions/duration and writes cached WebP thumbnails & hover clips to /config/cache/."""

    def __init__(
        self,
        storage: StorageManager,
        *,
        thumbnail_max_dim: int = 640,
        preview_max_width: int = 480,
        preview_duration_sec: int = 4,
    ) -> None:
        self.storage = storage
        self.thumbnail_max_dim = thumbnail_max_dim
        self.preview_max_width = preview_max_width
        self.preview_duration_sec = preview_duration_sec
        self.ffmpeg_bin = shutil.which("ffmpeg")
        self.ffprobe_bin = shutil.which("ffprobe")

    def probe(self, file_path: Path, media_kind: MediaKind) -> MediaProbeResult:
        """Inspect dimensions, duration, and frame rate using Pillow (images/GIFs) or ffprobe (videos)."""
        if media_kind in {"image", "gif"}:
            return self._probe_image(file_path)
        return self._probe_video(file_path)

    def _probe_image(self, file_path: Path) -> MediaProbeResult:
        if Image is None:
            w, h = _probe_image_dimensions_stdlib(file_path)
            return MediaProbeResult(width=w, height=h)
        try:
            with Image.open(file_path) as img:
                is_animated = bool(getattr(img, "is_animated", False))
                n_frames = int(getattr(img, "n_frames", 1))
                duration_sec: float | None = None
                if is_animated and n_frames > 1:
                    frame_ms = float(img.info.get("duration", 100) or 100)
                    duration_sec = round((frame_ms * n_frames) / 1000.0, 2)

                captured_date: str | None = None
                try:
                    exif = img.getexif()
                    if exif:
                        for tag_id in (36867, 36868, 306):
                            val = exif.get(tag_id)
                            parsed_dt = normalize_original_date(val)
                            if parsed_dt:
                                captured_date = parsed_dt
                                break
                except Exception:
                    pass

                transposed = ImageOps.exif_transpose(img) if ImageOps is not None and not is_animated else img
                width, height = transposed.size
                phash = _compute_pil_dhash(transposed) if not is_animated else None
                return MediaProbeResult(
                    width=int(width),
                    height=int(height),
                    duration_sec=duration_sec,
                    fps=None,
                    is_animated=is_animated,
                    captured_date=captured_date,
                    phash=phash,
                )
        except Exception as exc:
            logger.warning("Pillow probe failed for %s: %s", file_path.name, exc)
            return MediaProbeResult()

    def _probe_video(self, file_path: Path) -> MediaProbeResult:
        if not self.ffprobe_bin:
            return MediaProbeResult()
        cmd = [
            self.ffprobe_bin,
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            str(file_path),
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return MediaProbeResult()
            payload: dict[str, Any] = json.loads(proc.stdout)
        except Exception as exc:
            logger.warning("ffprobe failed for %s: %s", file_path.name, exc)
            return MediaProbeResult()

        streams = payload.get("streams") or []
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        fmt = payload.get("format") or {}

        width = int(video_stream["width"]) if video_stream and video_stream.get("width") else None
        height = int(video_stream["height"]) if video_stream and video_stream.get("height") else None
        fps = _parse_rate(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate")) if video_stream else None

        raw_dur = fmt.get("duration") or (video_stream.get("duration") if video_stream else None)
        duration_sec: float | None = None
        if raw_dur is not None:
            try:
                duration_sec = round(float(raw_dur), 2)
            except (TypeError, ValueError):
                duration_sec = None

        fmt_tags = fmt.get("tags") or {}
        stream_tags = (video_stream.get("tags") or {}) if video_stream else {}
        captured_date = normalize_original_date(
            fmt_tags.get("creation_time")
            or fmt_tags.get("date")
            or stream_tags.get("creation_time")
        )

        return MediaProbeResult(
            width=width,
            height=height,
            duration_sec=duration_sec,
            fps=fps,
            is_animated=True,
            captured_date=captured_date,
        )

    def ensure_derivatives(
        self,
        *,
        file_path: Path,
        sha256: str,
        media_kind: MediaKind,
        probe: MediaProbeResult,
        force: bool = False,
    ) -> CacheGenerationResult:
        """
        Generate cached WebP thumbnail and (for videos/GIFs) short looping hover preview
        strictly inside /config/cache/. Never writes derivatives into /media.
        """
        shard = sha256[:2]
        thumb_rel = f"thumbnails/{shard}/{sha256}.webp"
        thumb_abs = safe_resolve(self.storage.cache_dir, thumb_rel)
        thumb_abs.parent.mkdir(parents=True, exist_ok=True)

        preview_rel: str | None = None

        if media_kind == "image":
            if force or not thumb_abs.is_file():
                self._generate_image_webp_thumb(file_path, thumb_abs)
            return CacheGenerationResult(
                thumb_rel_path=thumb_rel if thumb_abs.is_file() else None,
                preview_rel_path=None,
            )

        if media_kind == "gif":
            preview_rel = f"previews/{shard}/{sha256}.webp"
            preview_abs = safe_resolve(self.storage.cache_dir, preview_rel)
            preview_abs.parent.mkdir(parents=True, exist_ok=True)
            if force or not thumb_abs.is_file():
                self._generate_image_webp_thumb(file_path, thumb_abs)
            if force or not preview_abs.is_file():
                self._generate_gif_webp_preview(file_path, preview_abs)
            return CacheGenerationResult(
                thumb_rel_path=thumb_rel if thumb_abs.is_file() else None,
                preview_rel_path=preview_rel if preview_abs.is_file() else None,
            )

        # Video: WebP poster thumbnail + short looping muted MP4 hover preview
        preview_rel = f"previews/{shard}/{sha256}.mp4"
        preview_abs = safe_resolve(self.storage.cache_dir, preview_rel)
        preview_abs.parent.mkdir(parents=True, exist_ok=True)

        if force or not thumb_abs.is_file():
            self._generate_video_webp_thumb(file_path, thumb_abs, probe.duration_sec)
        if force or not preview_abs.is_file():
            self._generate_video_hover_preview(file_path, preview_abs, probe.duration_sec)

        return CacheGenerationResult(
            thumb_rel_path=thumb_rel if thumb_abs.is_file() else None,
            preview_rel_path=preview_rel if preview_abs.is_file() else None,
        )

    def _generate_image_webp_thumb(self, src_path: Path, dst_path: Path) -> bool:
        if Image is not None:
            try:
                with Image.open(src_path) as img:
                    if getattr(img, "is_animated", False):
                        img.seek(0)
                    frame = ImageOps.exif_transpose(img) if ImageOps is not None else img
                    if frame.mode not in ("RGB", "RGBA"):
                        frame = frame.convert("RGBA" if "A" in frame.getbands() else "RGB")
                    frame.thumbnail((self.thumbnail_max_dim, self.thumbnail_max_dim), Image.Resampling.LANCZOS)
                    frame.save(dst_path, format="WEBP", quality=82, method=4)
                return True
            except Exception as exc:
                logger.warning("Pillow thumbnail generation failed for %s: %s", src_path.name, exc)

        # Fallback to ffmpeg if Pillow is unavailable or failed on exotic codec
        if self.ffmpeg_bin:
            return self._run_ffmpeg([
                self.ffmpeg_bin,
                "-y",
                "-i", str(src_path),
                "-frames:v", "1",
                "-vf", f"scale='min({self.thumbnail_max_dim},iw)':-2:force_original_aspect_ratio=decrease",
                "-c:v", "libwebp",
                "-quality", "82",
                str(dst_path),
            ])
        return False

    def _generate_gif_webp_preview(self, src_path: Path, dst_path: Path) -> bool:
        if self.ffmpeg_bin:
            ok = self._run_ffmpeg([
                self.ffmpeg_bin,
                "-y",
                "-t", str(self.preview_duration_sec),
                "-i", str(src_path),
                "-vf", f"fps=15,scale='min({self.preview_max_width},iw)':-2:flags=lanczos",
                "-c:v", "libwebp",
                "-lossless", "0",
                "-q:v", "70",
                "-loop", "0",
                "-an",
                str(dst_path),
            ])
            if ok and dst_path.is_file():
                return True

        if Image is not None:
            try:
                with Image.open(src_path) as img:
                    frames = []
                    durations = []
                    total_ms = 0
                    max_ms = self.preview_duration_sec * 1000
                    for idx in range(getattr(img, "n_frames", 1)):
                        img.seek(idx)
                        frame = img.convert("RGBA")
                        frame.thumbnail((self.preview_max_width, self.preview_max_width), Image.Resampling.LANCZOS)
                        frames.append(frame)
                        dur = int(img.info.get("duration", 80) or 80)
                        durations.append(dur)
                        total_ms += dur
                        if total_ms >= max_ms:
                            break
                    if frames:
                        frames[0].save(
                            dst_path,
                            format="WEBP",
                            save_all=True,
                            append_images=frames[1:],
                            duration=durations,
                            loop=0,
                            quality=75,
                        )
                        return True
            except Exception as exc:
                logger.warning("Animated WebP preview failed for %s: %s", src_path.name, exc)
        return False

    def _generate_video_webp_thumb(
        self, src_path: Path, dst_path: Path, duration_sec: float | None
    ) -> bool:
        if not self.ffmpeg_bin:
            return False
        seek = 0.0
        if duration_sec and duration_sec > 1.0:
            seek = round(min(2.0, duration_sec * 0.15), 2)

        ok = self._run_ffmpeg([
            self.ffmpeg_bin,
            "-y",
            "-ss", f"{seek:.2f}",
            "-i", str(src_path),
            "-frames:v", "1",
            "-vf", f"scale='min({self.thumbnail_max_dim},iw)':-2",
            "-c:v", "libwebp",
            "-quality", "82",
            str(dst_path),
        ])
        if ok and dst_path.is_file() and dst_path.stat().st_size > 0:
            return True

        # Retry from frame 0 for ultra-short or keyframe-sparse clips
        return self._run_ffmpeg([
            self.ffmpeg_bin,
            "-y",
            "-i", str(src_path),
            "-frames:v", "1",
            "-vf", f"scale='min({self.thumbnail_max_dim},iw)':-2",
            "-c:v", "libwebp",
            "-quality", "82",
            str(dst_path),
        ])

    def _generate_video_hover_preview(
        self, src_path: Path, dst_path: Path, duration_sec: float | None
    ) -> bool:
        if not self.ffmpeg_bin:
            return False
        seek = 0.0
        if duration_sec and duration_sec > self.preview_duration_sec + 1.0:
            seek = round(min(duration_sec * 0.15, max(0.0, duration_sec - self.preview_duration_sec)), 2)

        return self._run_ffmpeg([
            self.ffmpeg_bin,
            "-y",
            "-ss", f"{seek:.2f}",
            "-t", str(self.preview_duration_sec),
            "-i", str(src_path),
            "-vf", f"fps=15,scale='min({self.preview_max_width},iw)':-2:force_original_aspect_ratio=decrease",
            "-an",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "28",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(dst_path),
        ], timeout=90)

    @staticmethod
    def _run_ffmpeg(cmd: list[str], timeout: int = 45) -> bool:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            return proc.returncode == 0
        except Exception as exc:
            logger.warning("ffmpeg invocation error: %s", exc)
            return False
