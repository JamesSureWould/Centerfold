"""Persistent /config/discover_boards.json store for curated one-click Discover Boards."""

from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.providers.base import DiscoverFilters
from app.providers.config_store import _sanitize_subreddits

_VALID_PROVIDERS = frozenset({"tmdb", "babepedia", "stashdb", "reddit"})
_VALID_GENDERS = frozenset({"any", "female", "male", "non_binary"})
_VALID_TIMEFRAMES = frozenset({"day", "week", "month", "year"})
_VALID_SORTS = frozenset({"trending", "newest", "scene_count", "upvotes"})
_BOARD_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_discover_boards() -> list[dict[str, Any]]:
    """Built-in starter boards demonstrating focused multi-provider & single-provider discovery."""
    now = _utc_now()
    return [
        {
            "id": "rising-actresses",
            "name": "Rising Actresses",
            "description": "Female talent on TMDB aged 24 or under.",
            "providers": ["tmdb"],
            "gender": "female",
            "min_age": None,
            "max_age": 24,
            "min_scenes": None,
            "min_upvotes": None,
            "reddit_timeframe": None,
            "subreddits": [],
            "sort_by": "trending",
            "hide_followed": False,
            "is_preset": True,
            "created_at": now,
            "updated_at": now,
        },
        {
            "id": "stashdb-veterans",
            "name": "StashDB Top Performers",
            "description": "Female StashDB performers with 25+ cataloged scenes.",
            "providers": ["stashdb"],
            "gender": "female",
            "min_age": None,
            "max_age": None,
            "min_scenes": 25,
            "min_upvotes": None,
            "reddit_timeframe": None,
            "subreddits": [],
            "sort_by": "scene_count",
            "hide_followed": False,
            "is_preset": True,
            "created_at": now,
            "updated_at": now,
        },
        {
            "id": "stashdb-newcomers",
            "name": "StashDB Newcomers",
            "description": "Recently added female performers on StashDB aged 25 or under.",
            "providers": ["stashdb"],
            "gender": "female",
            "min_age": None,
            "max_age": 25,
            "min_scenes": 3,
            "min_upvotes": None,
            "reddit_timeframe": None,
            "subreddits": [],
            "sort_by": "newest",
            "hide_followed": False,
            "is_preset": True,
            "created_at": now,
            "updated_at": now,
        },
        {
            "id": "reddit-top-week",
            "name": "Reddit Weekly Highlights",
            "description": "Visual posts from your subreddits with 5+ upvotes over the past week.",
            "providers": ["reddit"],
            "gender": "any",
            "min_age": None,
            "max_age": None,
            "min_scenes": None,
            "min_upvotes": 5,
            "reddit_timeframe": "week",
            "subreddits": [],
            "sort_by": "upvotes",
            "hide_followed": False,
            "is_preset": True,
            "created_at": now,
            "updated_at": now,
        },
    ]


def _slugify_board_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    if not slug or len(slug) < 2:
        return f"board-{uuid.uuid4().hex[:8]}"
    return slug[:48]


def _normalize_board_payload(
    raw: dict[str, Any],
    *,
    existing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    name = str(raw.get("name") if "name" in raw else (existing or {}).get("name") or "").strip()
    if not name:
        raise ValueError("Board name cannot be empty.")
    if len(name) > 64:
        raise ValueError("Board name must be 64 characters or fewer.")

    description = str(
        raw.get("description") if "description" in raw else (existing or {}).get("description") or ""
    ).strip()[:240]

    raw_providers = (
        raw.get("providers")
        if "providers" in raw
        else (existing or {}).get("providers") or []
    )
    providers: list[str] = []
    for p in raw_providers or []:
        key = str(p or "").strip().lower()
        if not key:
            continue
        if key not in _VALID_PROVIDERS:
            raise ValueError(f"Unknown provider '{p}'. Allowed: {', '.join(sorted(_VALID_PROVIDERS))}.")
        if key not in providers:
            providers.append(key)

    gender = str(
        raw.get("gender") if "gender" in raw else (existing or {}).get("gender") or "any"
    ).strip().lower()
    if gender not in _VALID_GENDERS:
        raise ValueError(f"Invalid gender filter '{gender}'.")

    def _opt_int(field_name: str, lo: int, hi: int) -> int | None:
        val = raw.get(field_name) if field_name in raw else (existing or {}).get(field_name)
        if val is None or val == "":
            return None
        parsed = int(val)
        if parsed < lo or parsed > hi:
            raise ValueError(f"'{field_name}' must be between {lo} and {hi}.")
        return parsed

    min_age = _opt_int("min_age", 18, 99)
    max_age = _opt_int("max_age", 18, 99)
    if min_age is not None and max_age is not None and min_age > max_age:
        raise ValueError("Minimum age cannot be greater than maximum age.")

    min_scenes = _opt_int("min_scenes", 0, 10000)
    min_upvotes = _opt_int("min_upvotes", 0, 1000000)

    raw_tf = (
        raw.get("reddit_timeframe")
        if "reddit_timeframe" in raw
        else (existing or {}).get("reddit_timeframe")
    )
    reddit_timeframe: str | None = None
    if raw_tf is not None and str(raw_tf).strip():
        tf = str(raw_tf).strip().lower()
        if tf not in _VALID_TIMEFRAMES:
            raise ValueError(f"Invalid reddit_timeframe '{tf}'.")
        reddit_timeframe = tf

    raw_subs = (
        raw.get("subreddits")
        if "subreddits" in raw
        else (existing or {}).get("subreddits") or []
    )
    subreddits = _sanitize_subreddits(list(raw_subs or []))

    raw_sort = raw.get("sort_by") if "sort_by" in raw else (existing or {}).get("sort_by")
    sort_by: str | None = None
    if raw_sort is not None and str(raw_sort).strip():
        s = str(raw_sort).strip().lower()
        if s not in _VALID_SORTS:
            raise ValueError(f"Invalid sort_by '{s}'.")
        sort_by = s

    hide_followed = bool(
        raw.get("hide_followed")
        if "hide_followed" in raw
        else (existing or {}).get("hide_followed", False)
    )

    now = _utc_now()
    return {
        "id": (existing or {}).get("id") or _slugify_board_id(name),
        "name": name,
        "description": description,
        "providers": providers,
        "gender": gender,
        "min_age": min_age,
        "max_age": max_age,
        "min_scenes": min_scenes,
        "min_upvotes": min_upvotes,
        "reddit_timeframe": reddit_timeframe,
        "subreddits": subreddits,
        "sort_by": sort_by,
        "hide_followed": hide_followed,
        "is_preset": bool((existing or {}).get("is_preset", False)),
        "created_at": (existing or {}).get("created_at") or now,
        "updated_at": now,
    }


def board_to_filters(board: dict[str, Any]) -> DiscoverFilters:
    """Convert a persisted Discover Board dictionary into a DiscoverFilters instance."""
    return DiscoverFilters(
        providers=list(board.get("providers") or []) or None,
        gender=board.get("gender") or "any",
        min_age=board.get("min_age"),
        max_age=board.get("max_age"),
        min_scenes=board.get("min_scenes"),
        min_upvotes=board.get("min_upvotes"),
        reddit_timeframe=board.get("reddit_timeframe"),
        subreddits=list(board.get("subreddits") or []) or None,
        sort_by=board.get("sort_by"),
    )


class DiscoverBoardsStore:
    """Atomically persists user-configured and preset Discover Boards in /config/discover_boards.json."""

    def __init__(self, config_path: Path) -> None:
        self.config_path = config_path.resolve()
        self._boards: list[dict[str, Any]] = []
        self.load()

    def load(self) -> list[dict[str, Any]]:
        if self.config_path.is_file():
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    valid: list[dict[str, Any]] = []
                    for item in raw:
                        if isinstance(item, dict) and item.get("id") and item.get("name"):
                            valid.append(item)
                    self._boards = valid
                    return list(self._boards)
            except (OSError, json.JSONDecodeError):
                pass
        self._boards = default_discover_boards()
        return list(self._boards)

    def _persist(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".boards_", dir=str(self.config_path.parent))
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            tmp_path.write_text(json.dumps(self._boards, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp_path, self.config_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    def list_boards(self) -> list[dict[str, Any]]:
        return [dict(b) for b in self._boards]

    def get_board(self, board_id: str) -> dict[str, Any] | None:
        target = (board_id or "").strip().lower()
        for b in self._boards:
            if str(b.get("id") or "").lower() == target:
                return dict(b)
        return None

    def create_board(self, payload: dict[str, Any]) -> dict[str, Any]:
        board = _normalize_board_payload(payload)
        existing_ids = {str(b["id"]).lower() for b in self._boards}
        base_id = board["id"]
        if base_id.lower() in existing_ids or not _BOARD_ID_RE.fullmatch(base_id):
            board["id"] = f"{_slugify_board_id(board['name'])}-{uuid.uuid4().hex[:5]}"
        self._boards.append(board)
        self._persist()
        return dict(board)

    def update_board(self, board_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        target = (board_id or "").strip().lower()
        for idx, existing in enumerate(self._boards):
            if str(existing.get("id") or "").lower() == target:
                updated = _normalize_board_payload(payload, existing=existing)
                self._boards[idx] = updated
                self._persist()
                return dict(updated)
        raise KeyError(f"Discover board '{board_id}' not found.")

    def delete_board(self, board_id: str) -> bool:
        target = (board_id or "").strip().lower()
        before = len(self._boards)
        self._boards = [b for b in self._boards if str(b.get("id") or "").lower() != target]
        if len(self._boards) == before:
            return False
        self._persist()
        return True

    def reset_defaults(self) -> list[dict[str, Any]]:
        self._boards = default_discover_boards()
        self._persist()
        return self.list_boards()
