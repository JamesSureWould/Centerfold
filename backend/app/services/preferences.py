"""Thread-safe persistent library preferences store (/config/preferences.json)."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_CLIP_MAX_DURATION_SEC = 60
MIN_CLIP_MAX_DURATION_SEC = 5
MAX_CLIP_MAX_DURATION_SEC = 3600


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def clamp_clip_max_duration(value: Any) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return DEFAULT_CLIP_MAX_DURATION_SEC
    return max(MIN_CLIP_MAX_DURATION_SEC, min(parsed, MAX_CLIP_MAX_DURATION_SEC))


class PreferencesStore:
    """Atomic JSON store for user-adjustable library display/sorting preferences."""

    def __init__(self, path: Path) -> None:
        self.path = path.resolve()
        self._lock = threading.RLock()

    def _defaults(self) -> dict[str, Any]:
        return {
            "clip_max_duration_sec": DEFAULT_CLIP_MAX_DURATION_SEC,
            "updated_at": _utc_now(),
        }

    def get(self) -> dict[str, Any]:
        with self._lock:
            if not self.path.is_file():
                return self._defaults()
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    return self._defaults()
                return {
                    "clip_max_duration_sec": clamp_clip_max_duration(
                        raw.get("clip_max_duration_sec", DEFAULT_CLIP_MAX_DURATION_SEC)
                    ),
                    "updated_at": str(raw.get("updated_at") or _utc_now()),
                }
            except Exception:
                return self._defaults()

    def get_clip_max_duration_sec(self) -> int:
        return int(self.get()["clip_max_duration_sec"])

    def update(self, *, clip_max_duration_sec: int | None = None) -> dict[str, Any]:
        with self._lock:
            current = self.get()
            next_val = (
                clamp_clip_max_duration(clip_max_duration_sec)
                if clip_max_duration_sec is not None
                else int(current["clip_max_duration_sec"])
            )
            payload = {
                "clip_max_duration_sec": next_val,
                "updated_at": _utc_now(),
            }
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, self.path)
            return payload
