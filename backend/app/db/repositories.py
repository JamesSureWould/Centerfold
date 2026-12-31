"""Parameterized SQLite repositories for people, sources, media items, tags, file reassignment, and jobs."""

from __future__ import annotations

import json
import math
import random
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.db.database import Database
from app.storage import PathConfinementError, StorageManager, safe_resolve

_NON_SLUG_CHARS = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    slug = _NON_SLUG_CHARS.sub("-", value.strip().lower()).strip("-")
    return slug or "item"


def normalize_alias(value: str) -> str:
    return " ".join(value.strip().lower().split())


def normalize_tag(value: str) -> str:
    cleaned = " ".join(value.strip().lower().split())
    return cleaned[:64]


class DuplicateEntityError(ValueError):
    """Raised when an insert violates a uniqueness constraint."""


class EntityNotFoundError(LookupError):
    """Raised when a requested record does not exist."""


class PeopleRepository:
    """Data access layer for first-class People, Aliases, External IDs, and Profiles."""

    _SORT_COLUMNS = {
        "name": "LOWER(p.sort_name)",
        "media_count": "COALESCE(mc.total_media, 0)",
        "updated_at": "p.updated_at",
    }

    def __init__(self, db: Database) -> None:
        self.db = db

    def _hydrate_person(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row,
        *,
        clip_max_duration_sec: int = 60,
    ) -> dict[str, Any]:
        person_id = int(row["id"])
        aliases = [
            {
                "id": int(a["id"]),
                "alias": a["alias"],
                "is_primary": bool(a["is_primary"]),
                "created_at": a["created_at"],
            }
            for a in conn.execute(
                """
                SELECT id, alias, is_primary, created_at
                FROM person_aliases
                WHERE person_id = ?
                ORDER BY is_primary DESC, alias ASC
                """,
                (person_id,),
            ).fetchall()
        ]
        external_ids = [
            {
                "id": int(e["id"]),
                "provider": e["provider"],
                "external_id": e["external_id"],
                "url": e["url"],
                "metadata": json.loads(e["metadata_json"] or "{}"),
                "created_at": e["created_at"],
                "updated_at": e["updated_at"],
            }
            for e in conn.execute(
                """
                SELECT id, provider, external_id, url, metadata_json, created_at, updated_at
                FROM person_external_ids
                WHERE person_id = ?
                ORDER BY provider ASC, external_id ASC
                """,
                (person_id,),
            ).fetchall()
        ]
        counts = conn.execute(
            """
            SELECT
                COUNT(*) AS total_media,
                SUM(CASE WHEN media_type = 'image' THEN 1 ELSE 0 END) AS photo_count,
                SUM(
                    CASE
                        WHEN media_type = 'gif'
                          OR (media_type = 'video' AND (duration_sec IS NULL OR duration_sec < ?))
                        THEN 1 ELSE 0
                    END
                ) AS clip_count,
                SUM(
                    CASE
                        WHEN media_type = 'video' AND duration_sec IS NOT NULL AND duration_sec >= ?
                        THEN 1 ELSE 0
                    END
                ) AS video_count
            FROM media_items
            WHERE person_id = ?
            """,
            (clip_max_duration_sec, clip_max_duration_sec, person_id),
        ).fetchone()

        avatar_thumb: str | None = None
        if row["avatar_media_id"] is not None:
            media_row = conn.execute(
                "SELECT thumb_rel_path FROM media_items WHERE id = ?",
                (int(row["avatar_media_id"]),),
            ).fetchone()
            if media_row and media_row["thumb_rel_path"]:
                avatar_thumb = f"/api/v1/cache/{media_row['thumb_rel_path']}"

        is_followed = bool(row["is_followed"]) if "is_followed" in row.keys() else False

        return {
            "id": person_id,
            "slug": row["slug"],
            "display_name": row["display_name"],
            "sort_name": row["sort_name"],
            "bio": row["bio"],
            "birthdate": row["birthdate"],
            "country": row["country"],
            "avatar_media_id": row["avatar_media_id"],
            "cover_media_id": row["cover_media_id"],
            "avatar_thumb_url": avatar_thumb,
            "is_favorite": bool(row["is_favorite"]),
            "is_followed": is_followed,
            "aliases": aliases,
            "external_ids": external_ids,
            "media_counts": {
                "total": int(counts["total_media"] or 0),
                "photos": int(counts["photo_count"] or 0),
                "clips": int(counts["clip_count"] or 0),
                "videos": int(counts["video_count"] or 0),
            },
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_people_paginated(
        self,
        *,
        search: str | None = None,
        followed_only: bool = False,
        favorites_only: bool = False,
        sort_by: str = "name",
        sort_dir: str = "asc",
        page: int = 1,
        page_size: int = 24,
        clip_max_duration_sec: int = 60,
    ) -> dict[str, Any]:
        safe_page = max(1, page)
        safe_page_size = max(1, min(page_size, 200))
        offset = (safe_page - 1) * safe_page_size

        sort_expr = self._SORT_COLUMNS.get(sort_by, self._SORT_COLUMNS["name"])
        direction = "DESC" if sort_dir.lower() == "desc" else "ASC"

        with self.db.transaction() as conn:
            clauses: list[str] = []
            params: list[Any] = []

            if followed_only:
                clauses.append("p.is_followed = 1")
            if favorites_only:
                clauses.append("p.is_favorite = 1")

            if search and search.strip():
                term = f"%{search.strip().lower()}%"
                clauses.append(
                    """
                    (
                        LOWER(p.display_name) LIKE ?
                        OR EXISTS (
                            SELECT 1 FROM person_aliases a
                            WHERE a.person_id = p.id AND a.alias_normalized LIKE ?
                        )
                        OR EXISTS (
                            SELECT 1 FROM person_external_ids e
                            WHERE e.person_id = p.id AND LOWER(e.external_id) LIKE ?
                        )
                    )
                    """
                )
                params.extend([term, term, term])

            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            total_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM people p {where_sql}",
                params,
            ).fetchone()
            total = int(total_row["cnt"] or 0)

            rows = conn.execute(
                f"""
                SELECT p.*
                FROM people p
                LEFT JOIN (
                    SELECT person_id, COUNT(*) AS total_media
                    FROM media_items
                    WHERE person_id IS NOT NULL
                    GROUP BY person_id
                ) mc ON mc.person_id = p.id
                {where_sql}
                ORDER BY {sort_expr} {direction}, LOWER(p.sort_name) ASC
                LIMIT ? OFFSET ?
                """,
                [*params, safe_page_size, offset],
            ).fetchall()

            items = [
                self._hydrate_person(conn, row, clip_max_duration_sec=clip_max_duration_sec)
                for row in rows
            ]
            total_pages = max(1, math.ceil(total / safe_page_size)) if total > 0 else 1
            return {
                "items": items,
                "total": total,
                "page": safe_page,
                "page_size": safe_page_size,
                "total_pages": total_pages,
            }

    def list_people(self, search: str | None = None, favorites_only: bool = False) -> list[dict[str, Any]]:
        result = self.list_people_paginated(
            search=search,
            favorites_only=favorites_only,
            page=1,
            page_size=200,
        )
        return result["items"]

    def get_person(self, person_id: int, *, clip_max_duration_sec: int = 60) -> dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
            if row is None:
                raise EntityNotFoundError(f"Person {person_id} not found.")
            return self._hydrate_person(conn, row, clip_max_duration_sec=clip_max_duration_sec)

    def get_person_sources(self, person_id: int) -> list[dict[str, Any]]:
        """Return available Source folders and exact media counts for a Person."""
        with self.db.transaction() as conn:
            if not conn.execute("SELECT 1 FROM people WHERE id = ?", (person_id,)).fetchone():
                raise EntityNotFoundError(f"Person {person_id} not found.")
            rows = conn.execute(
                """
                SELECT
                    COALESCE(s.name, 'Gallery') AS name,
                    COALESCE(s.slug, 'gallery') AS slug,
                    COUNT(*) AS count
                FROM media_items m
                LEFT JOIN sources s ON s.id = m.source_id
                WHERE m.person_id = ?
                GROUP BY COALESCE(s.name, 'Gallery'), COALESCE(s.slug, 'gallery')
                ORDER BY
                    CASE WHEN COALESCE(s.name, 'Gallery') = 'Gallery' THEN 1 ELSE 0 END ASC,
                    count DESC,
                    name ASC
                """,
                (person_id,),
            ).fetchall()
            return [
                {"name": str(r["name"]), "slug": str(r["slug"]), "count": int(r["count"])}
                for r in rows
            ]

    def get_or_create_by_name(self, display_name: str) -> tuple[int, bool]:
        """Resolve an existing Person by display_name (case-insensitive) or alias, or create one."""
        clean_name = display_name.strip()
        norm = normalize_alias(clean_name)
        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT id FROM people WHERE LOWER(display_name) = ? LIMIT 1",
                (clean_name.lower(),),
            ).fetchone()
            if existing is not None:
                return int(existing["id"]), False

            alias_match = conn.execute(
                "SELECT person_id FROM person_aliases WHERE alias_normalized = ? LIMIT 1",
                (norm,),
            ).fetchone()
            if alias_match is not None:
                return int(alias_match["person_id"]), False

            base_slug = slugify(clean_name)
            slug = base_slug
            suffix = 2
            while conn.execute("SELECT 1 FROM people WHERE slug = ?", (slug,)).fetchone():
                slug = f"{base_slug}-{suffix}"
                suffix += 1

            cur = conn.execute(
                """
                INSERT INTO people (slug, display_name, sort_name)
                VALUES (?, ?, ?)
                """,
                (slug, clean_name, clean_name),
            )
            return int(cur.lastrowid), True

    def set_avatar_if_missing(self, person_id: int, media_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE people
                SET avatar_media_id = COALESCE(avatar_media_id, ?),
                    cover_media_id = COALESCE(cover_media_id, ?)
                WHERE id = ?
                """,
                (media_id, media_id, person_id),
            )

    def create_person(
        self,
        *,
        display_name: str,
        sort_name: str | None = None,
        bio: str = "",
        birthdate: str | None = None,
        country: str | None = None,
        is_favorite: bool = False,
        is_followed: bool = False,
        aliases: list[str] | None = None,
        external_ids: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        clean_name = display_name.strip()
        base_slug = slugify(clean_name)
        clean_sort = (sort_name or clean_name).strip()

        with self.db.transaction() as conn:
            slug = base_slug
            suffix = 2
            while conn.execute("SELECT 1 FROM people WHERE slug = ?", (slug,)).fetchone():
                slug = f"{base_slug}-{suffix}"
                suffix += 1

            cursor = conn.execute(
                """
                INSERT INTO people (slug, display_name, sort_name, bio, birthdate, country, is_favorite, is_followed)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    slug,
                    clean_name,
                    clean_sort,
                    bio.strip(),
                    birthdate,
                    country,
                    1 if is_favorite else 0,
                    1 if is_followed else 0,
                ),
            )
            person_id = int(cursor.lastrowid)

            for alias_text in aliases or []:
                norm = normalize_alias(alias_text)
                if not norm:
                    continue
                conn.execute(
                    """
                    INSERT OR IGNORE INTO person_aliases (person_id, alias, alias_normalized, is_primary)
                    VALUES (?, ?, ?, 0)
                    """,
                    (person_id, alias_text.strip(), norm),
                )

            for ext in external_ids or []:
                provider = str(ext["provider"]).strip().lower()
                ext_id = str(ext["external_id"]).strip()
                url = ext.get("url")
                meta_json = json.dumps(ext.get("metadata") or {})
                try:
                    conn.execute(
                        """
                        INSERT INTO person_external_ids (person_id, provider, external_id, url, metadata_json)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (person_id, provider, ext_id, url, meta_json),
                    )
                except sqlite3.IntegrityError as exc:
                    raise DuplicateEntityError(
                        f"External ID '{provider}:{ext_id}' is already linked to another subject."
                    ) from exc

            row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
            assert row is not None
            return self._hydrate_person(conn, row)

    def update_person(self, person_id: int, updates: dict[str, Any]) -> dict[str, Any]:
        allowed = {"display_name", "sort_name", "bio", "birthdate", "country", "is_favorite", "is_followed"}
        filtered = {k: v for k, v in updates.items() if k in allowed}
        if not filtered:
            return self.get_person(person_id)

        if "is_favorite" in filtered:
            filtered["is_favorite"] = 1 if filtered["is_favorite"] else 0
        if "is_followed" in filtered:
            filtered["is_followed"] = 1 if filtered["is_followed"] else 0

        set_clause = ", ".join(f"{col} = ?" for col in filtered)
        values = list(filtered.values()) + [person_id]

        with self.db.transaction() as conn:
            cur = conn.execute(f"UPDATE people SET {set_clause} WHERE id = ?", values)
            if cur.rowcount == 0:
                raise EntityNotFoundError(f"Person {person_id} not found.")
            row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
            assert row is not None
            return self._hydrate_person(conn, row)

    def delete_person(self, person_id: int) -> None:
        with self.db.transaction() as conn:
            cur = conn.execute("DELETE FROM people WHERE id = ?", (person_id,))
            if cur.rowcount == 0:
                raise EntityNotFoundError(f"Person {person_id} not found.")

    def add_alias(self, person_id: int, alias: str, is_primary: bool = False) -> dict[str, Any]:
        norm = normalize_alias(alias)
        if not norm:
            raise ValueError("Alias cannot be empty.")
        with self.db.transaction() as conn:
            if not conn.execute("SELECT 1 FROM people WHERE id = ?", (person_id,)).fetchone():
                raise EntityNotFoundError(f"Person {person_id} not found.")
            try:
                conn.execute(
                    """
                    INSERT INTO person_aliases (person_id, alias, alias_normalized, is_primary)
                    VALUES (?, ?, ?, ?)
                    """,
                    (person_id, alias.strip(), norm, 1 if is_primary else 0),
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateEntityError(f"Alias '{alias.strip()}' already exists for this subject.") from exc
            row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
            assert row is not None
            return self._hydrate_person(conn, row)

    def delete_alias(self, person_id: int, alias_id: int) -> dict[str, Any]:
        with self.db.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM person_aliases WHERE id = ? AND person_id = ?",
                (alias_id, person_id),
            )
            if cur.rowcount == 0:
                raise EntityNotFoundError(f"Alias {alias_id} not found for person {person_id}.")
            row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
            assert row is not None
            return self._hydrate_person(conn, row)

    def add_external_id(
        self,
        person_id: int,
        *,
        provider: str,
        external_id: str,
        url: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_provider = provider.strip().lower()
        clean_ext = external_id.strip()
        if not clean_provider or not clean_ext:
            raise ValueError("Provider and external_id must be non-empty.")
        with self.db.transaction() as conn:
            if not conn.execute("SELECT 1 FROM people WHERE id = ?", (person_id,)).fetchone():
                raise EntityNotFoundError(f"Person {person_id} not found.")
            try:
                conn.execute(
                    """
                    INSERT INTO person_external_ids (person_id, provider, external_id, url, metadata_json)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (person_id, clean_provider, clean_ext, url, json.dumps(metadata or {})),
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateEntityError(
                    f"External ID '{clean_provider}:{clean_ext}' is already assigned."
                ) from exc
            row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
            assert row is not None
            return self._hydrate_person(conn, row)

    def delete_external_id(self, person_id: int, external_id_row_id: int) -> dict[str, Any]:
        with self.db.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM person_external_ids WHERE id = ? AND person_id = ?",
                (external_id_row_id, person_id),
            )
            if cur.rowcount == 0:
                raise EntityNotFoundError(
                    f"External ID {external_id_row_id} not found for person {person_id}."
                )
            row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
            assert row is not None
            return self._hydrate_person(conn, row)

    def system_counts(self) -> dict[str, int]:
        with self.db.transaction() as conn:
            tables = [
                "people",
                "person_aliases",
                "person_external_ids",
                "sources",
                "media_items",
                "tags",
                "jobs",
            ]
            counts: dict[str, int] = {}
            for table in tables:
                row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {table}").fetchone()
                counts[table] = int(row["cnt"] or 0)
            return counts

    def match_person_from_hints(
        self,
        *,
        text_hints: list[str] | None = None,
        social_handles: list[str] | None = None,
    ) -> tuple[int, str] | None:
        """
        Infer an existing Person from downloaded sidecar metadata or filenames.
        Checks social external_ids first (highest precision), then display_name and aliases.
        Returns (person_id, display_name) or None when unattributed.
        """
        cleaned_handles = [
            h.strip().lstrip("@").lower()
            for h in (social_handles or [])
            if h and h.strip().lstrip("@")
        ]
        haystack = " ".join(part for part in (text_hints or []) if part).lower()

        with self.db.transaction() as conn:
            if cleaned_handles:
                placeholders = ",".join("?" for _ in cleaned_handles)
                row = conn.execute(
                    f"""
                    SELECT p.id, p.display_name
                    FROM person_external_ids e
                    JOIN people p ON p.id = e.person_id
                    WHERE LOWER(LTRIM(e.external_id, '@')) IN ({placeholders})
                    LIMIT 1
                    """,
                    cleaned_handles,
                ).fetchone()
                if row is not None:
                    return int(row["id"]), str(row["display_name"])

            if not haystack.strip():
                return None

            candidates: list[tuple[str, int, str]] = []
            people_rows = conn.execute("SELECT id, display_name FROM people").fetchall()
            for prow in people_rows:
                name = str(prow["display_name"]).strip()
                if len(name) >= 3:
                    candidates.append((name.lower(), int(prow["id"]), name))

            alias_rows = conn.execute(
                """
                SELECT a.alias_normalized, p.id, p.display_name
                FROM person_aliases a
                JOIN people p ON p.id = a.person_id
                """
            ).fetchall()
            for arow in alias_rows:
                alias_norm = str(arow["alias_normalized"]).strip()
                if len(alias_norm) >= 3:
                    candidates.append((alias_norm, int(arow["id"]), str(arow["display_name"])))

        # Match longest full name / alias first with word boundaries to avoid false positives
        candidates.sort(key=lambda c: len(c[0]), reverse=True)
        normalized_haystack = re.sub(r"[_\-\./]+", " ", haystack)
        for token, person_id, display_name in candidates:
            pattern = re.compile(rf"(?<!\w){re.escape(token)}(?!\w)")
            if pattern.search(normalized_haystack):
                return person_id, display_name

        return None


class MediaRepository:
    """Data access layer for sources, SHA-256 deduplicated media_items, tags, and physical reassignment."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def get_or_create_source(self, name: str, category: str = "publication") -> int:
        clean_name = name.strip()
        if clean_name.lower() in ("_general", "gallery"):
            clean_name = "Gallery"
            slug = "gallery"
            effective_category = "general"
        else:
            slug = slugify(clean_name)
            effective_category = category

        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT id FROM sources WHERE LOWER(name) = ? OR slug = ? LIMIT 1",
                (clean_name.lower(), slug),
            ).fetchone()
            if existing is not None:
                return int(existing["id"])

            cur = conn.execute(
                "INSERT INTO sources (slug, name, category) VALUES (?, ?, ?)",
                (slug, clean_name, effective_category),
            )
            return int(cur.lastrowid)

    def get_by_relative_path(self, relative_path: str) -> dict[str, Any] | None:
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM media_items WHERE relative_path = ?",
                (relative_path,),
            ).fetchone()
            return dict(row) if row else None

    def get_by_sha256(self, sha256: str) -> dict[str, Any] | None:
        with self.db.transaction() as conn:
            row = conn.execute(
                """
                SELECT m.*, p.display_name AS person_name, s.name AS source_name
                FROM media_items m
                LEFT JOIN people p ON p.id = m.person_id
                LEFT JOIN sources s ON s.id = m.source_id
                WHERE m.sha256 = ?
                """,
                (sha256,),
            ).fetchone()
            return dict(row) if row else None

    def find_visual_duplicate(
        self,
        *,
        person_id: int | None,
        phash: str | None,
        width: int | None = None,
        height: int | None = None,
        max_hamming: int = 5,
    ) -> dict[str, Any] | None:
        """
        Find a visually matching image for the same person using 64-bit dHash Hamming distance
        and aspect-ratio compatibility so re-encoded / different-resolution copies match safely.
        """
        from app.services.media_processor import media_quality_score, phash_hamming_distance

        if person_id is None or not phash or len(phash.strip()) != 16:
            return None
        clean_hash = phash.strip().lower()
        target_ar = (float(width) / float(height)) if (width and height and width > 0 and height > 0) else None

        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT m.*, p.display_name AS person_name, s.name AS source_name
                FROM media_items m
                LEFT JOIN people p ON p.id = m.person_id
                LEFT JOIN sources s ON s.id = m.source_id
                WHERE m.person_id = ?
                  AND m.media_type = 'image'
                  AND m.phash IS NOT NULL
                """,
                (person_id,),
            ).fetchall()

        best_row: dict[str, Any] | None = None
        best_rank: tuple[int, int, int] | None = None
        for row in rows:
            dist = phash_hamming_distance(clean_hash, str(row["phash"]))
            if dist > max_hamming:
                continue
            if target_ar is not None and row["width"] and row["height"]:
                cand_ar = float(row["width"]) / float(row["height"])
                if abs(target_ar - cand_ar) / max(target_ar, cand_ar) > 0.08:
                    continue
            q_px, q_sz = media_quality_score(row["width"], row["height"], row["file_size"])
            rank = (dist, -q_px, -q_sz)
            if best_rank is None or rank < best_rank:
                best_rank = rank
                best_row = dict(row)
        return best_row

    def update_media_origin_metadata(
        self,
        media_id: int,
        *,
        captured_date: str | None = None,
        source_url: str | None = None,
        metadata_json: str | None = None,
        phash: str | None = None,
    ) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE media_items
                SET captured_date = COALESCE(?, captured_date),
                    source_url = COALESCE(?, source_url),
                    metadata_json = COALESCE(?, metadata_json),
                    phash = COALESCE(?, phash)
                WHERE id = ?
                """,
                (captured_date, source_url, metadata_json, phash, media_id),
            )

    def replace_media_file_in_place(
        self,
        media_id: int,
        *,
        storage: StorageManager,
        library_section: str,
        person_id: int | None,
        source_id: int | None,
        media_type: str,
        relative_path: str,
        filename: str,
        sha256: str,
        file_size: int,
        file_mtime: float,
        mime_type: str,
        width: int | None,
        height: int | None,
        duration_sec: float | None,
        fps: float | None,
        captured_date: str | None,
        phash: str | None,
        thumb_rel_path: str | None,
        preview_rel_path: str | None,
        classification_stage: str,
        classification_confidence: float,
        source_url: str | None,
        metadata_json: str,
    ) -> dict[str, Any]:
        """
        Replace an existing media record's underlying file with a higher-quality duplicate
        while preserving media_id, favorites, tags, and avatar references, then remove the old file/cache.
        """
        with self.db.transaction() as conn:
            old_row = conn.execute("SELECT * FROM media_items WHERE id = ?", (media_id,)).fetchone()
            if old_row is None:
                raise EntityNotFoundError(f"Media item {media_id} not found.")
            old_rel = str(old_row["relative_path"])
            old_thumb = old_row["thumb_rel_path"]
            old_preview = old_row["preview_rel_path"]

            conn.execute(
                """
                UPDATE media_items
                SET library_section = ?,
                    person_id = ?,
                    source_id = ?,
                    media_type = ?,
                    relative_path = ?,
                    filename = ?,
                    sha256 = ?,
                    file_size = ?,
                    file_mtime = ?,
                    mime_type = ?,
                    width = ?,
                    height = ?,
                    duration_sec = ?,
                    fps = ?,
                    captured_date = ?,
                    phash = COALESCE(?, phash),
                    thumb_rel_path = ?,
                    preview_rel_path = ?,
                    classification_stage = ?,
                    classification_confidence = ?,
                    source_url = COALESCE(?, source_url),
                    metadata_json = ?
                WHERE id = ?
                """,
                (
                    library_section,
                    person_id,
                    source_id,
                    media_type,
                    relative_path,
                    filename,
                    sha256,
                    file_size,
                    file_mtime,
                    mime_type,
                    width,
                    height,
                    duration_sec,
                    fps,
                    captured_date,
                    phash,
                    thumb_rel_path,
                    preview_rel_path,
                    classification_stage,
                    classification_confidence,
                    source_url,
                    metadata_json,
                    media_id,
                ),
            )

        # Clean up replaced lower-quality file and stale cache derivatives after DB commit
        if old_rel and old_rel != relative_path:
            try:
                old_abs = safe_resolve(storage.media_dir, old_rel)
                if old_abs.is_file():
                    old_abs.unlink(missing_ok=True)
                    self._prune_empty_parents(old_abs.parent, storage)
            except PathConfinementError:
                pass
        if old_thumb and old_thumb != thumb_rel_path:
            try:
                safe_resolve(storage.cache_dir, str(old_thumb)).unlink(missing_ok=True)
            except PathConfinementError:
                pass
        if old_preview and old_preview != preview_rel_path:
            try:
                safe_resolve(storage.cache_dir, str(old_preview)).unlink(missing_ok=True)
            except PathConfinementError:
                pass

        return self.get_by_id(media_id)

    def get_by_id(self, media_id: int) -> dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                """
                SELECT m.*, p.display_name AS person_name, s.name AS source_name
                FROM media_items m
                LEFT JOIN people p ON p.id = m.person_id
                LEFT JOIN sources s ON s.id = m.source_id
                WHERE m.id = ?
                """,
                (media_id,),
            ).fetchone()
            if row is None:
                raise EntityNotFoundError(f"Media item {media_id} not found.")
            tags = self._fetch_tags_map(conn, [media_id]).get(media_id, [])
            return self._serialize_media_row(row, tags)

    def upsert_scanned_media(
        self,
        *,
        library_section: str,
        person_id: int | None,
        artist_name: str | None,
        source_id: int | None,
        media_type: str,
        relative_path: str,
        filename: str,
        sha256: str,
        file_size: int,
        file_mtime: float,
        mime_type: str,
        width: int | None,
        height: int | None,
        duration_sec: float | None,
        fps: float | None,
        thumb_rel_path: str | None,
        preview_rel_path: str | None,
        classification_stage: str = "scan",
        classification_confidence: float = 1.0,
        captured_date: str | None = None,
        phash: str | None = None,
        source_url: str | None = None,
        metadata_json: str | None = None,
    ) -> tuple[int, str]:
        meta_payload = metadata_json if metadata_json is not None else "{}"
        clean_captured = captured_date.strip() if isinstance(captured_date, str) and captured_date.strip() else None
        clean_phash = phash.strip().lower() if isinstance(phash, str) and len(phash.strip()) == 16 else None
        with self.db.transaction() as conn:
            by_path = conn.execute(
                "SELECT id, sha256 FROM media_items WHERE relative_path = ?",
                (relative_path,),
            ).fetchone()
            if by_path is not None:
                media_id = int(by_path["id"])
                conn.execute(
                    """
                    UPDATE media_items
                    SET library_section = ?, person_id = ?, artist_name = ?, source_id = ?,
                        media_type = ?, filename = ?, sha256 = ?, file_size = ?, file_mtime = ?,
                        mime_type = ?, width = ?, height = ?, duration_sec = ?, fps = ?,
                        captured_date = COALESCE(?, captured_date),
                        phash = COALESCE(?, phash),
                        thumb_rel_path = ?, preview_rel_path = ?, classification_stage = ?,
                        classification_confidence = ?,
                        source_url = COALESCE(?, source_url),
                        metadata_json = CASE WHEN ? != '{}' THEN ? ELSE metadata_json END
                    WHERE id = ?
                    """,
                    (
                        library_section, person_id, artist_name, source_id,
                        media_type, filename, sha256, file_size, file_mtime,
                        mime_type, width, height, duration_sec, fps,
                        clean_captured,
                        clean_phash,
                        thumb_rel_path, preview_rel_path, classification_stage,
                        classification_confidence,
                        source_url,
                        meta_payload, meta_payload,
                        media_id,
                    ),
                )
                return media_id, "updated"

            by_sha = conn.execute(
                "SELECT id FROM media_items WHERE sha256 = ?",
                (sha256,),
            ).fetchone()
            if by_sha is not None:
                media_id = int(by_sha["id"])
                conn.execute(
                    """
                    UPDATE media_items
                    SET library_section = ?, person_id = ?, artist_name = ?, source_id = ?,
                        media_type = ?, relative_path = ?, filename = ?, file_size = ?,
                        file_mtime = ?, mime_type = ?, width = ?, height = ?,
                        duration_sec = ?, fps = ?,
                        captured_date = COALESCE(?, captured_date),
                        phash = COALESCE(?, phash),
                        thumb_rel_path = ?, preview_rel_path = ?,
                        source_url = COALESCE(?, source_url)
                    WHERE id = ?
                    """,
                    (
                        library_section, person_id, artist_name, source_id,
                        media_type, relative_path, filename, file_size,
                        file_mtime, mime_type, width, height,
                        duration_sec, fps,
                        clean_captured,
                        clean_phash,
                        thumb_rel_path, preview_rel_path,
                        source_url,
                        media_id,
                    ),
                )
                return media_id, "moved"

            cur = conn.execute(
                """
                INSERT INTO media_items (
                    library_section, person_id, artist_name, source_id, media_type,
                    relative_path, filename, sha256, file_size, file_mtime, mime_type,
                    width, height, duration_sec, fps, captured_date, phash, source_url, metadata_json,
                    thumb_rel_path, preview_rel_path, classification_stage,
                    classification_confidence
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    library_section, person_id, artist_name, source_id, media_type,
                    relative_path, filename, sha256, file_size, file_mtime, mime_type,
                    width, height, duration_sec, fps, clean_captured, clean_phash, source_url, meta_payload,
                    thumb_rel_path, preview_rel_path, classification_stage,
                    classification_confidence,
                ),
            )
            return int(cur.lastrowid), "inserted"

    def prune_missing_paths(self, seen_relative_paths: set[str]) -> int:
        with self.db.transaction() as conn:
            rows = conn.execute("SELECT id, relative_path FROM media_items").fetchall()
            to_delete = [int(r["id"]) for r in rows if r["relative_path"] not in seen_relative_paths]
            if not to_delete:
                return 0
            placeholders = ",".join("?" for _ in to_delete)
            conn.execute(f"DELETE FROM media_items WHERE id IN ({placeholders})", to_delete)
            return len(to_delete)

    def list_media_paginated(
        self,
        *,
        person_id: int | None = None,
        library_section: str | None = None,
        source_name: str | None = None,
        media_type: str | None = None,
        clip_max_duration_sec: int = 60,
        favorites_only: bool = False,
        tag: str | None = None,
        search: str | None = None,
        sort_by: str = "date_added",
        sort_dir: str = "desc",
        shuffle: bool = False,
        seed: int | None = None,
        page: int = 1,
        page_size: int = 48,
    ) -> dict[str, Any]:
        safe_page = max(1, page)
        safe_page_size = max(1, min(page_size, 200))
        safe_clip_limit = max(5, min(int(clip_max_duration_sec), 3600))
        offset = (safe_page - 1) * safe_page_size

        clauses: list[str] = []
        params: list[Any] = []

        if person_id is not None:
            clauses.append("m.person_id = ?")
            params.append(person_id)
        if library_section:
            clauses.append("m.library_section = ?")
            params.append(library_section)
        if source_name and source_name.strip().lower() != "all":
            clean_source = source_name.strip().lower()
            if clean_source in ("_general", "gallery"):
                clauses.append("(LOWER(COALESCE(s.name, 'gallery')) IN ('gallery', '_general'))")
            else:
                clauses.append("LOWER(s.name) = ?")
                params.append(clean_source)
        if media_type and media_type.strip().lower() != "all":
            mt = media_type.strip().lower()
            if mt == "photos":
                clauses.append("m.media_type = 'image'")
            elif mt == "clips":
                clauses.append(
                    "(m.media_type = 'gif' OR (m.media_type = 'video' AND (m.duration_sec IS NULL OR m.duration_sec < ?)))"
                )
                params.append(safe_clip_limit)
            elif mt == "videos":
                clauses.append(
                    "(m.media_type = 'video' AND m.duration_sec IS NOT NULL AND m.duration_sec >= ?)"
                )
                params.append(safe_clip_limit)
            elif mt in {"image", "video", "gif"}:
                clauses.append("m.media_type = ?")
                params.append(mt)
        if favorites_only:
            clauses.append("m.is_favorite = 1")
        if tag and tag.strip():
            norm_tag = normalize_tag(tag)
            clauses.append(
                """
                EXISTS (
                    SELECT 1 FROM media_tags mt
                    JOIN tags t ON t.id = mt.tag_id
                    WHERE mt.media_id = m.id AND (t.name = ? OR t.slug = ?)
                )
                """
            )
            params.extend([norm_tag, slugify(norm_tag)])
        if search and search.strip():
            term = f"%{search.strip().lower()}%"
            clauses.append(
                """
                (
                    LOWER(m.filename) LIKE ?
                    OR LOWER(COALESCE(p.display_name, '')) LIKE ?
                    OR LOWER(COALESCE(s.name, '')) LIKE ?
                    OR LOWER(COALESCE(m.artist_name, '')) LIKE ?
                )
                """
            )
            params.extend([term, term, term, term])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        normalized_sort = (sort_by or "date_added").strip().lower()
        use_random = bool(shuffle) or normalized_sort == "random"
        dir_sql = "ASC" if (sort_dir or "desc").strip().lower() == "asc" else "DESC"
        active_seed = (seed if seed is not None else random.randint(1, 2_000_000_000)) if use_random else None

        with self.db.transaction() as conn:
            total_row = conn.execute(
                f"""
                SELECT COUNT(*) AS cnt
                FROM media_items m
                LEFT JOIN people p ON p.id = m.person_id
                LEFT JOIN sources s ON s.id = m.source_id
                {where_sql}
                """,
                params,
            ).fetchone()
            total = int(total_row["cnt"] or 0)

            if use_random and active_seed is not None:
                order_sql = "ORDER BY (((m.id * 1103515245) + ?) & 2147483647) ASC"
                query_params = [*params, active_seed, safe_page_size, offset]
            elif normalized_sort == "original_date":
                order_sql = (
                    "ORDER BY COALESCE("
                    "NULLIF(m.captured_date, ''), "
                    "CASE WHEN m.file_mtime > 0 THEN strftime('%Y-%m-%dT%H:%M:%fZ', m.file_mtime, 'unixepoch') ELSE NULL END, "
                    f"m.created_at) {dir_sql}, m.id {dir_sql}"
                )
                query_params = [*params, safe_page_size, offset]
            else:
                order_sql = f"ORDER BY m.created_at {dir_sql}, m.id {dir_sql}"
                query_params = [*params, safe_page_size, offset]

            rows = conn.execute(
                f"""
                SELECT m.*, p.display_name AS person_name, s.name AS source_name
                FROM media_items m
                LEFT JOIN people p ON p.id = m.person_id
                LEFT JOIN sources s ON s.id = m.source_id
                {where_sql}
                {order_sql}
                LIMIT ? OFFSET ?
                """,
                query_params,
            ).fetchall()

            ids = [int(r["id"]) for r in rows]
            tags_map = self._fetch_tags_map(conn, ids)
            items = [self._serialize_media_row(row, tags_map.get(int(row["id"]), [])) for row in rows]
            total_pages = max(1, math.ceil(total / safe_page_size)) if total > 0 else 1

            return {
                "items": items,
                "total": total,
                "page": safe_page,
                "page_size": safe_page_size,
                "total_pages": total_pages,
                "shuffle_seed": active_seed,
            }

    def list_media(
        self,
        *,
        person_id: int | None = None,
        library_section: str | None = None,
        source_name: str | None = None,
        media_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        page = (offset // max(1, limit)) + 1
        result = self.list_media_paginated(
            person_id=person_id,
            library_section=library_section,
            source_name=source_name,
            media_type=media_type,
            page=page,
            page_size=limit,
        )
        return result["items"]

    def toggle_favorite(self, media_id: int, is_favorite: bool | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT is_favorite FROM media_items WHERE id = ?", (media_id,)).fetchone()
            if row is None:
                raise EntityNotFoundError(f"Media item {media_id} not found.")
            next_val = (1 if is_favorite else 0) if is_favorite is not None else (0 if row["is_favorite"] else 1)
            conn.execute("UPDATE media_items SET is_favorite = ? WHERE id = ?", (next_val, media_id))
        return self.get_by_id(media_id)

    def add_tag(self, media_id: int, tag_name: str) -> dict[str, Any]:
        clean = normalize_tag(tag_name)
        if not clean:
            raise ValueError("Tag cannot be empty.")
        tag_slug = slugify(clean)
        with self.db.transaction() as conn:
            if not conn.execute("SELECT 1 FROM media_items WHERE id = ?", (media_id,)).fetchone():
                raise EntityNotFoundError(f"Media item {media_id} not found.")
            existing = conn.execute(
                "SELECT id FROM tags WHERE name = ? OR slug = ? LIMIT 1",
                (clean, tag_slug),
            ).fetchone()
            if existing is None:
                cur = conn.execute("INSERT INTO tags (name, slug) VALUES (?, ?)", (clean, tag_slug))
                tag_id = int(cur.lastrowid)
            else:
                tag_id = int(existing["id"])
            conn.execute(
                "INSERT OR IGNORE INTO media_tags (media_id, tag_id) VALUES (?, ?)",
                (media_id, tag_id),
            )
        return self.get_by_id(media_id)

    def remove_tag(self, media_id: int, tag_name: str) -> dict[str, Any]:
        clean = normalize_tag(tag_name)
        tag_slug = slugify(clean)
        with self.db.transaction() as conn:
            if not conn.execute("SELECT 1 FROM media_items WHERE id = ?", (media_id,)).fetchone():
                raise EntityNotFoundError(f"Media item {media_id} not found.")
            tag_row = conn.execute(
                "SELECT id FROM tags WHERE name = ? OR slug = ? LIMIT 1",
                (clean, tag_slug),
            ).fetchone()
            if tag_row is not None:
                conn.execute(
                    "DELETE FROM media_tags WHERE media_id = ? AND tag_id = ?",
                    (media_id, int(tag_row["id"])),
                )
        return self.get_by_id(media_id)

    def list_tags(self) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT t.id, t.name, t.slug, COUNT(mt.media_id) AS count
                FROM tags t
                JOIN media_tags mt ON mt.tag_id = t.id
                GROUP BY t.id, t.name, t.slug
                ORDER BY count DESC, t.name ASC
                """
            ).fetchall()
            return [
                {"id": int(r["id"]), "name": str(r["name"]), "slug": str(r["slug"]), "count": int(r["count"])}
                for r in rows
            ]

    def reassign_media(
        self,
        media_id: int,
        *,
        storage: StorageManager,
        people_repo: PeopleRepository,
        person_id: int | None = None,
        person_name: str | None = None,
        source_name: str | None = None,
        move_to_unsorted: bool = False,
    ) -> dict[str, Any]:
        """
        Reassign a media item to a Person/Source (or _Unsorted), physically moving the file
        into /media/People/<Name>/<Source>/ (or Gallery/Photos|Clips) and updating SQLite atomically.
        """
        current = self.get_by_id(media_id)
        src_abs = safe_resolve(storage.media_dir, current["relative_path"])
        if not src_abs.is_file():
            raise FileNotFoundError(f"Media file not found on disk: {current['relative_path']}")

        target_person_id: int | None = None
        target_person_name: str | None = None
        target_source_id: int | None = None
        target_section: str = "unsorted"

        if not move_to_unsorted:
            if person_id is not None:
                person_obj = people_repo.get_person(person_id)
                target_person_id = int(person_obj["id"])
                target_person_name = str(person_obj["display_name"])
            elif person_name and person_name.strip():
                target_person_id, _ = people_repo.get_or_create_by_name(person_name.strip())
                target_person_name = people_repo.get_person(target_person_id)["display_name"]

        effective_source_for_path: str | None = None
        if target_person_id is not None and target_person_name:
            target_section = "people"
            cleaned_source = (source_name or "").strip()
            if not cleaned_source or cleaned_source.lower() in ("_general", "gallery"):
                effective_source_for_path = None
                target_source_id = self.get_or_create_source("Gallery")
            else:
                effective_source_for_path = cleaned_source
                target_source_id = self.get_or_create_source(cleaned_source)

        dst_abs = storage.resolve_destination_path(
            person_name=target_person_name,
            source_name=effective_source_for_path,
            filename=current["filename"],
            media_kind=current["media_type"],
        )

        moved_abs = src_abs
        did_move = False
        if dst_abs.resolve() != src_abs.resolve():
            moved_abs = storage.atomic_move(src_abs, dst_abs, allow_rename_on_collision=True)
            did_move = True

        new_rel_path = storage.relative_media_path(moved_abs)
        new_filename = moved_abs.name
        new_mtime = float(moved_abs.stat().st_mtime)

        try:
            with self.db.transaction() as conn:
                conn.execute(
                    """
                    UPDATE media_items
                    SET library_section = ?,
                        person_id = ?,
                        artist_name = NULL,
                        source_id = ?,
                        relative_path = ?,
                        filename = ?,
                        file_mtime = ?
                    WHERE id = ?
                    """,
                    (
                        target_section,
                        target_person_id,
                        target_source_id,
                        new_rel_path,
                        new_filename,
                        new_mtime,
                        media_id,
                    ),
                )
        except Exception:
            # Roll back filesystem move if database commit fails
            if did_move and moved_abs.is_file() and not src_abs.exists():
                storage.atomic_move(moved_abs, src_abs, allow_rename_on_collision=False)
            raise

        if target_person_id is not None:
            people_repo.set_avatar_if_missing(target_person_id, media_id)

        if did_move:
            self._prune_empty_parents(src_abs.parent, storage)

        return self.get_by_id(media_id)

    def delete_media(
        self,
        media_id: int,
        *,
        storage: StorageManager,
        delete_file: bool = True,
    ) -> dict[str, Any]:
        """Delete a media item from SQLite and remove its /media file and /config/cache derivatives."""
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM media_items WHERE id = ?", (media_id,)).fetchone()
            if row is None:
                raise EntityNotFoundError(f"Media item {media_id} not found.")
            rel_path = str(row["relative_path"])
            thumb_rel = row["thumb_rel_path"]
            preview_rel = row["preview_rel_path"]

            conn.execute(
                "UPDATE people SET avatar_media_id = NULL WHERE avatar_media_id = ?",
                (media_id,),
            )
            conn.execute(
                "UPDATE people SET cover_media_id = NULL WHERE cover_media_id = ?",
                (media_id,),
            )
            conn.execute("DELETE FROM media_items WHERE id = ?", (media_id,))

        file_deleted = False
        if delete_file:
            try:
                file_abs = safe_resolve(storage.media_dir, rel_path)
                if file_abs.is_file():
                    file_abs.unlink()
                    file_deleted = True
                    self._prune_empty_parents(file_abs.parent, storage)
            except PathConfinementError:
                pass

        for cache_rel in (thumb_rel, preview_rel):
            if cache_rel:
                try:
                    cache_abs = safe_resolve(storage.cache_dir, str(cache_rel))
                    cache_abs.unlink(missing_ok=True)
                except PathConfinementError:
                    pass

        return {"deleted_id": media_id, "relative_path": rel_path, "file_deleted": file_deleted}

    @staticmethod
    def _prune_empty_parents(start_dir: Path, storage: StorageManager) -> None:
        """Remove empty subfolders below /media/People or /media/Artists without touching root scaffolds."""
        protected = {
            storage.media_dir.resolve(),
            storage.people_dir.resolve(),
            storage.artists_dir.resolve(),
            storage.unsorted_dir.resolve(),
            storage.inbox_dir.resolve(),
        }
        current = start_dir.resolve()
        while current not in protected and current.is_relative_to(storage.media_dir):
            try:
                current.rmdir()
            except OSError:
                break
            current = current.parent

    @staticmethod
    def _fetch_tags_map(conn: sqlite3.Connection, media_ids: list[int]) -> dict[int, list[str]]:
        if not media_ids:
            return {}
        placeholders = ",".join("?" for _ in media_ids)
        rows = conn.execute(
            f"""
            SELECT mt.media_id, t.name
            FROM media_tags mt
            JOIN tags t ON t.id = mt.tag_id
            WHERE mt.media_id IN ({placeholders})
            ORDER BY t.name ASC
            """,
            media_ids,
        ).fetchall()
        result: dict[int, list[str]] = {}
        for row in rows:
            result.setdefault(int(row["media_id"]), []).append(str(row["name"]))
        return result

    @staticmethod
    def _serialize_media_row(row: sqlite3.Row, tags: list[str]) -> dict[str, Any]:
        thumb_rel = row["thumb_rel_path"]
        preview_rel = row["preview_rel_path"]
        media_id = int(row["id"])
        return {
            "id": media_id,
            "library_section": row["library_section"],
            "person_id": row["person_id"],
            "person_name": row["person_name"],
            "artist_name": row["artist_name"],
            "source_id": row["source_id"],
            "source_name": row["source_name"],
            "media_type": row["media_type"],
            "relative_path": row["relative_path"],
            "filename": row["filename"],
            "sha256": row["sha256"],
            "file_size": int(row["file_size"]),
            "mime_type": row["mime_type"],
            "width": row["width"],
            "height": row["height"],
            "duration_sec": row["duration_sec"],
            "fps": row["fps"],
            "captured_date": row["captured_date"],
            "file_mtime": float(row["file_mtime"] or 0),
            "source_url": row["source_url"],
            "tags": tags,
            "thumb_url": f"/api/v1/cache/{thumb_rel}" if thumb_rel else None,
            "preview_url": f"/api/v1/cache/{preview_rel}" if preview_rel else None,
            "stream_url": f"/api/v1/media/{media_id}/stream",
            "is_favorite": bool(row["is_favorite"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }


class JobRepository:
    """SQLite-backed job queue and append-only live execution logs."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def create_job(
        self,
        job_type: str,
        payload: dict[str, Any] | None = None,
        *,
        max_attempts: int = 3,
        target_domain: str | None = None,
        max_items: int | None = None,
    ) -> dict[str, Any]:
        job_id = f"{job_type}-{uuid.uuid4().hex[:12]}"
        safe_max = max(1, min(int(max_attempts), 10))
        safe_max_items = (
            max(1, min(int(max_items), 10000))
            if max_items is not None and int(max_items) > 0
            else None
        )
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO jobs (id, job_type, status, payload_json, max_attempts, target_domain, max_items)
                VALUES (?, ?, 'queued', ?, ?, ?, ?)
                """,
                (job_id, job_type, json.dumps(payload or {}), safe_max, target_domain, safe_max_items),
            )
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            assert row is not None
            return self._serialize_job(conn, row, include_logs=True)

    def mark_running(self, job_id: str, total: int = 0, *, increment_attempt: bool = False) -> None:
        with self.db.transaction() as conn:
            if increment_attempt:
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'running',
                        attempt_count = attempt_count + 1,
                        progress_total = ?,
                        next_retry_at = NULL,
                        error_message = NULL,
                        started_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE id = ? AND status != 'cancelled'
                    """,
                    (total, job_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'running',
                        progress_total = ?,
                        next_retry_at = NULL,
                        started_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE id = ? AND status != 'cancelled'
                    """,
                    (total, job_id),
                )

    def update_progress(self, job_id: str, current: int, total: int | None = None) -> None:
        with self.db.transaction() as conn:
            if total is None:
                conn.execute("UPDATE jobs SET progress_current = ? WHERE id = ?", (current, job_id))
            else:
                conn.execute(
                    "UPDATE jobs SET progress_current = ?, progress_total = ? WHERE id = ?",
                    (current, total, job_id),
                )

    def update_result(self, job_id: str, result: dict[str, Any]) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE jobs SET result_json = ? WHERE id = ?",
                (json.dumps(result), job_id),
            )

    def schedule_retry(
        self,
        job_id: str,
        *,
        error_message: str,
        delay_seconds: float,
    ) -> dict[str, Any]:
        retry_at = (
            datetime.now(timezone.utc) + timedelta(seconds=max(0.0, delay_seconds))
        ).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'queued',
                    error_message = ?,
                    next_retry_at = ?,
                    finished_at = NULL
                WHERE id = ? AND status != 'cancelled'
                """,
                (error_message[:2000], retry_at, job_id),
            )
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            assert row is not None
            return self._serialize_job(conn, row, include_logs=False)

    def requeue_job(self, job_id: str) -> dict[str, Any]:
        """Reset a failed or cancelled job back to queued so the worker retries it."""
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise EntityNotFoundError(f"Job '{job_id}' not found.")
            if row["status"] in ("queued", "running"):
                return self._serialize_job(conn, row, include_logs=True)
            conn.execute(
                """
                UPDATE jobs
                SET status = 'queued',
                    attempt_count = 0,
                    progress_current = 0,
                    progress_total = 0,
                    error_message = NULL,
                    next_retry_at = NULL,
                    started_at = NULL,
                    finished_at = NULL
                WHERE id = ?
                """,
                (job_id,),
            )
            conn.execute(
                "INSERT INTO job_logs (job_id, level, message) VALUES (?, 'INFO', ?)",
                (job_id, "Job manually requeued by user."),
            )
            updated = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            assert updated is not None
            return self._serialize_job(conn, updated, include_logs=True)

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        """Cancel a queued or currently running job."""
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise EntityNotFoundError(f"Job '{job_id}' not found.")
            prev_status = str(row["status"])
            if prev_status in ("queued", "running"):
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'cancelled',
                        next_retry_at = NULL,
                        finished_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                    WHERE id = ?
                    """,
                    (job_id,),
                )
                msg = (
                    "Job cancelled while running."
                    if prev_status == "running"
                    else "Job cancelled while queued."
                )
                conn.execute(
                    "INSERT INTO job_logs (job_id, level, message) VALUES (?, 'WARNING', ?)",
                    (job_id, msg),
                )
            updated = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            assert updated is not None
            return self._serialize_job(conn, updated, include_logs=True)

    def mark_completed(self, job_id: str, result: dict[str, Any]) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'completed',
                    result_json = ?,
                    next_retry_at = NULL,
                    error_message = NULL,
                    finished_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE id = ? AND status != 'cancelled'
                """,
                (json.dumps(result), job_id),
            )

    def mark_failed(self, job_id: str, error_message: str) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'failed',
                    error_message = ?,
                    next_retry_at = NULL,
                    finished_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE id = ? AND status != 'cancelled'
                """,
                (error_message[:2000], job_id),
            )

    def append_log(self, job_id: str, message: str, level: str = "INFO") -> None:
        safe_level = level if level in {"DEBUG", "INFO", "WARNING", "ERROR"} else "INFO"
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO job_logs (job_id, level, message) VALUES (?, ?, ?)",
                (job_id, safe_level, message[:2000]),
            )

    def get_job(self, job_id: str, include_logs: bool = True) -> dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise EntityNotFoundError(f"Job '{job_id}' not found.")
            return self._serialize_job(conn, row, include_logs=include_logs)

    def list_jobs(
        self,
        limit: int = 25,
        *,
        job_type: str | None = None,
        status: str | None = None,
        include_logs: bool = False,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if job_type:
            clauses.append("job_type = ?")
            params.append(job_type)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 200)))

        with self.db.transaction() as conn:
            rows = conn.execute(
                f"SELECT * FROM jobs {where_sql} ORDER BY created_at DESC LIMIT ?",
                params,
            ).fetchall()
            return [self._serialize_job(conn, row, include_logs=include_logs) for row in rows]

    def claim_next_ready_job(self) -> dict[str, Any] | None:
        """Fetch the oldest queued job whose next_retry_at is null or due now."""
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        with self.db.transaction() as conn:
            row = conn.execute(
                """
                SELECT * FROM jobs
                WHERE status = 'queued'
                  AND (next_retry_at IS NULL OR next_retry_at <= ?)
                ORDER BY created_at ASC
                LIMIT 1
                """,
                (now_iso,),
            ).fetchone()
            if row is None:
                return None
            return self._serialize_job(conn, row, include_logs=False)

    def recover_stale_running_jobs(self) -> int:
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                UPDATE jobs
                SET status = 'failed',
                    error_message = 'Interrupted by server restart',
                    next_retry_at = NULL,
                    finished_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                WHERE status = 'running'
                """
            )
            return cur.rowcount

    @staticmethod
    def _serialize_job(
        conn: sqlite3.Connection, row: sqlite3.Row, *, include_logs: bool
    ) -> dict[str, Any]:
        job_id = str(row["id"])
        logs: list[dict[str, Any]] = []
        if include_logs:
            log_rows = conn.execute(
                """
                SELECT id, level, message, created_at
                FROM job_logs
                WHERE job_id = ?
                ORDER BY id ASC
                LIMIT 500
                """,
                (job_id,),
            ).fetchall()
            logs = [
                {
                    "id": int(lr["id"]),
                    "level": lr["level"],
                    "message": lr["message"],
                    "created_at": lr["created_at"],
                }
                for lr in log_rows
            ]

        row_keys = set(row.keys())
        return {
            "id": job_id,
            "job_type": row["job_type"],
            "status": row["status"],
            "payload": json.loads(row["payload_json"] or "{}"),
            "result": json.loads(row["result_json"] or "{}"),
            "progress_current": int(row["progress_current"]),
            "progress_total": int(row["progress_total"]),
            "attempt_count": int(row["attempt_count"]) if "attempt_count" in row_keys else 0,
            "max_attempts": int(row["max_attempts"]) if "max_attempts" in row_keys else 3,
            "max_items": int(row["max_items"]) if ("max_items" in row_keys and row["max_items"] is not None) else None,
            "next_retry_at": row["next_retry_at"] if "next_retry_at" in row_keys else None,
            "target_domain": row["target_domain"] if "target_domain" in row_keys else None,
            "error_message": row["error_message"],
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "logs": logs,
        }


class ScheduleRepository:
    """Parameterized SQLite repository for recurring per-person, per-source, or URL download schedules."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    @staticmethod
    def _future_iso(minutes: int) -> str:
        dt = datetime.now(timezone.utc) + timedelta(minutes=max(15, int(minutes)))
        return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    @staticmethod
    def _serialize(row: sqlite3.Row) -> dict[str, Any]:
        row_keys = set(row.keys())
        return {
            "id": int(row["id"]),
            "name": str(row["name"]),
            "scope_type": str(row["scope_type"]),
            "person_id": int(row["person_id"]) if row["person_id"] is not None else None,
            "person_name": str(row["person_name"]) if "person_name" in row_keys and row["person_name"] else None,
            "source_slug": str(row["source_slug"]) if row["source_slug"] else None,
            "urls": json.loads(row["urls_json"] or "[]"),
            "tool": str(row["tool"] or "auto"),
            "interval_minutes": int(row["interval_minutes"]),
            "max_items_override": int(row["max_items_override"]) if row["max_items_override"] is not None else None,
            "enabled": bool(row["enabled"]),
            "last_run_at": row["last_run_at"],
            "next_run_at": row["next_run_at"],
            "last_status": row["last_status"],
            "last_job_ids": json.loads(row["last_job_ids_json"] or "[]"),
            "last_error": row["last_error"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_schedules(self, *, person_id: int | None = None) -> list[dict[str, Any]]:
        with self.db.transaction() as conn:
            if person_id is not None:
                rows = conn.execute(
                    """
                    SELECT s.*, p.display_name AS person_name
                    FROM download_schedules s
                    LEFT JOIN people p ON p.id = s.person_id
                    WHERE s.person_id = ?
                    ORDER BY s.enabled DESC, s.id DESC
                    """,
                    (person_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT s.*, p.display_name AS person_name
                    FROM download_schedules s
                    LEFT JOIN people p ON p.id = s.person_id
                    ORDER BY s.enabled DESC, s.id DESC
                    """
                ).fetchall()
            return [self._serialize(r) for r in rows]

    def get_schedule(self, schedule_id: int) -> dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute(
                """
                SELECT s.*, p.display_name AS person_name
                FROM download_schedules s
                LEFT JOIN people p ON p.id = s.person_id
                WHERE s.id = ?
                """,
                (schedule_id,),
            ).fetchone()
            if row is None:
                raise EntityNotFoundError(f"Download schedule {schedule_id} not found.")
            return self._serialize(row)

    def create_schedule(
        self,
        *,
        name: str,
        scope_type: str,
        person_id: int | None = None,
        source_slug: str | None = None,
        urls: list[str] | None = None,
        tool: str = "auto",
        interval_minutes: int = 1440,
        max_items_override: int | None = None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Schedule name cannot be empty.")
        if scope_type not in ("person", "source", "url"):
            raise ValueError("scope_type must be 'person', 'source', or 'url'.")
        if tool not in ("auto", "gallery-dl", "yt-dlp"):
            raise ValueError("tool must be 'auto', 'gallery-dl', or 'yt-dlp'.")
        safe_interval = max(15, min(int(interval_minutes), 43200))
        safe_max = max(1, min(int(max_items_override), 10000)) if max_items_override is not None else None
        clean_source = source_slug.strip().lower() if source_slug and source_slug.strip() else None
        clean_urls = [u.strip() for u in (urls or []) if u and u.strip()]

        if scope_type == "person" and person_id is None:
            raise ValueError("person_id is required for a person-scoped schedule.")
        if scope_type == "source" and not clean_source:
            raise ValueError("source_slug is required for a source-scoped schedule.")
        if scope_type == "url" and not clean_urls:
            raise ValueError("At least one URL is required for a URL-scoped schedule.")

        now = self._now_iso()
        next_run = self._future_iso(safe_interval) if enabled else None

        with self.db.transaction() as conn:
            if person_id is not None:
                exists = conn.execute("SELECT 1 FROM people WHERE id = ?", (person_id,)).fetchone()
                if exists is None:
                    raise EntityNotFoundError(f"Person {person_id} not found.")
            cur = conn.execute(
                """
                INSERT INTO download_schedules (
                    name, scope_type, person_id, source_slug, urls_json,
                    tool, interval_minutes, max_items_override, enabled,
                    next_run_at, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_name[:120],
                    scope_type,
                    person_id,
                    clean_source,
                    json.dumps(clean_urls),
                    tool,
                    safe_interval,
                    safe_max,
                    1 if enabled else 0,
                    next_run,
                    now,
                    now,
                ),
            )
            schedule_id = int(cur.lastrowid)
        return self.get_schedule(schedule_id)

    def update_schedule(self, schedule_id: int, updates: dict[str, Any]) -> dict[str, Any]:
        current = self.get_schedule(schedule_id)
        name = str(updates.get("name", current["name"])).strip()
        if not name:
            raise ValueError("Schedule name cannot be empty.")
        scope_type = str(updates.get("scope_type", current["scope_type"]))
        if scope_type not in ("person", "source", "url"):
            raise ValueError("scope_type must be 'person', 'source', or 'url'.")
        person_id = updates["person_id"] if "person_id" in updates else current["person_id"]
        raw_src = updates["source_slug"] if "source_slug" in updates else current["source_slug"]
        source_slug = str(raw_src).strip().lower() if raw_src and str(raw_src).strip() else None
        raw_urls = updates["urls"] if "urls" in updates else current["urls"]
        urls = [str(u).strip() for u in (raw_urls or []) if str(u).strip()]
        tool = str(updates.get("tool", current["tool"]))
        if tool not in ("auto", "gallery-dl", "yt-dlp"):
            raise ValueError("tool must be 'auto', 'gallery-dl', or 'yt-dlp'.")
        interval_minutes = max(15, min(int(updates.get("interval_minutes", current["interval_minutes"])), 43200))
        raw_max = updates["max_items_override"] if "max_items_override" in updates else current["max_items_override"]
        max_items_override = max(1, min(int(raw_max), 10000)) if raw_max is not None else None
        enabled = bool(updates["enabled"]) if "enabled" in updates else bool(current["enabled"])

        if scope_type == "person" and person_id is None:
            raise ValueError("person_id is required for a person-scoped schedule.")
        if scope_type == "source" and not source_slug:
            raise ValueError("source_slug is required for a source-scoped schedule.")
        if scope_type == "url" and not urls:
            raise ValueError("At least one URL is required for a URL-scoped schedule.")

        next_run = current["next_run_at"]
        if not enabled:
            next_run = None
        elif next_run is None or "interval_minutes" in updates or (not current["enabled"] and enabled):
            next_run = self._future_iso(interval_minutes)

        now = self._now_iso()
        with self.db.transaction() as conn:
            if person_id is not None:
                if not conn.execute("SELECT 1 FROM people WHERE id = ?", (person_id,)).fetchone():
                    raise EntityNotFoundError(f"Person {person_id} not found.")
            conn.execute(
                """
                UPDATE download_schedules
                SET name = ?, scope_type = ?, person_id = ?, source_slug = ?,
                    urls_json = ?, tool = ?, interval_minutes = ?,
                    max_items_override = ?, enabled = ?, next_run_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    name[:120],
                    scope_type,
                    person_id,
                    source_slug,
                    json.dumps(urls),
                    tool,
                    interval_minutes,
                    max_items_override,
                    1 if enabled else 0,
                    next_run,
                    now,
                    schedule_id,
                ),
            )
        return self.get_schedule(schedule_id)

    def delete_schedule(self, schedule_id: int) -> None:
        with self.db.transaction() as conn:
            cur = conn.execute("DELETE FROM download_schedules WHERE id = ?", (schedule_id,))
            if cur.rowcount == 0:
                raise EntityNotFoundError(f"Download schedule {schedule_id} not found.")

    def list_due_schedules(self, *, now_iso: str | None = None) -> list[dict[str, Any]]:
        cutoff = now_iso or self._now_iso()
        with self.db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT s.*, p.display_name AS person_name
                FROM download_schedules s
                LEFT JOIN people p ON p.id = s.person_id
                WHERE s.enabled = 1
                  AND (s.next_run_at IS NULL OR s.next_run_at <= ?)
                ORDER BY s.next_run_at ASC, s.id ASC
                """,
                (cutoff,),
            ).fetchall()
            return [self._serialize(r) for r in rows]

    def record_run(
        self,
        schedule_id: int,
        *,
        status: str,
        job_ids: list[str] | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        current = self.get_schedule(schedule_id)
        now = self._now_iso()
        next_run = self._future_iso(int(current["interval_minutes"])) if current["enabled"] else None
        with self.db.transaction() as conn:
            conn.execute(
                """
                UPDATE download_schedules
                SET last_run_at = ?,
                    next_run_at = ?,
                    last_status = ?,
                    last_job_ids_json = ?,
                    last_error = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    now,
                    next_run,
                    status,
                    json.dumps(job_ids or []),
                    error,
                    now,
                    schedule_id,
                ),
            )
        return self.get_schedule(schedule_id)


class TagRepository:
    """Parameterized SQLite repository for unified tags synced from local media, Stash, sidecars, and metadata providers."""

    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    def upsert_tag(
        self,
        *,
        name: str,
        source: str = "local",
        external_id: str | None = None,
        description: str = "",
        aliases: list[str] | None = None,
        category: str | None = None,
        external_scene_count: int = 0,
        external_performer_count: int = 0,
    ) -> tuple[int, bool]:
        """Insert or enrich a normalized tag. Returns (tag_id, created)."""
        clean = normalize_tag(name)
        if not clean:
            raise ValueError("Tag name cannot be empty.")
        tag_slug = slugify(clean)
        clean_aliases = sorted(
            {
                normalize_tag(a)
                for a in (aliases or [])
                if normalize_tag(a) and normalize_tag(a) != clean
            }
        )[:24]
        now = self._now_iso()

        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT * FROM tags WHERE slug = ? OR name = ? LIMIT 1",
                (tag_slug, clean),
            ).fetchone()
            if existing is None:
                cur = conn.execute(
                    """
                    INSERT INTO tags (
                        name, slug, source, external_id, description, aliases_json,
                        category, external_scene_count, external_performer_count, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        clean,
                        tag_slug,
                        source,
                        external_id,
                        description.strip()[:500],
                        json.dumps(clean_aliases),
                        category.strip()[:64] if category and category.strip() else None,
                        max(0, int(external_scene_count)),
                        max(0, int(external_performer_count)),
                        now,
                    ),
                )
                return int(cur.lastrowid), True

            tag_id = int(existing["id"])
            existing_aliases = set(json.loads(existing["aliases_json"] or "[]"))
            merged_aliases = sorted((existing_aliases | set(clean_aliases)) - {clean})[:24]
            next_desc = description.strip()[:500] if description.strip() else str(existing["description"] or "")
            next_source = str(existing["source"] or "local")
            if next_source == "local" and source != "local":
                next_source = source
            next_ext_id = external_id or existing["external_id"]
            next_cat = (
                category.strip()[:64]
                if category and category.strip()
                else existing["category"]
            )
            next_scenes = max(int(existing["external_scene_count"] or 0), max(0, int(external_scene_count)))
            next_perfs = max(int(existing["external_performer_count"] or 0), max(0, int(external_performer_count)))

            conn.execute(
                """
                UPDATE tags
                SET source = ?,
                    external_id = ?,
                    description = ?,
                    aliases_json = ?,
                    category = ?,
                    external_scene_count = ?,
                    external_performer_count = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    next_source,
                    next_ext_id,
                    next_desc,
                    json.dumps(merged_aliases),
                    next_cat,
                    next_scenes,
                    next_perfs,
                    now,
                    tag_id,
                ),
            )
            return tag_id, False

    def link_person_tag(self, person_id: int, tag_id: int, *, source: str = "local") -> bool:
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO person_tags (person_id, tag_id, source)
                VALUES (?, ?, ?)
                """,
                (person_id, tag_id, source),
            )
            return cur.rowcount > 0

    def link_media_tag(self, media_id: int, tag_id: int) -> bool:
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO media_tags (media_id, tag_id)
                VALUES (?, ?)
                """,
                (media_id, tag_id),
            )
            return cur.rowcount > 0

    def delete_tag(self, tag_id: int) -> None:
        with self.db.transaction() as conn:
            cur = conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
            if cur.rowcount == 0:
                raise EntityNotFoundError(f"Tag {tag_id} not found.")

    def list_hub_tags(
        self,
        *,
        source: str | None = None,
        q: str | None = None,
        sort_by: str = "count",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if source and source.strip().lower() != "all":
            clauses.append("t.source = ?")
            params.append(source.strip().lower())
        if q and q.strip():
            term = f"%{q.strip().lower()}%"
            clauses.append(
                "(LOWER(t.name) LIKE ? OR LOWER(COALESCE(t.description, '')) LIKE ? OR LOWER(COALESCE(t.aliases_json, '')) LIKE ?)"
            )
            params.extend([term, term, term])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        if sort_by == "name":
            order_sql = "ORDER BY t.name ASC"
        elif sort_by == "stash_scenes":
            order_sql = "ORDER BY t.external_scene_count DESC, local_media_count DESC, t.name ASC"
        else:
            order_sql = "ORDER BY (local_media_count + local_people_count) DESC, t.external_scene_count DESC, t.name ASC"

        safe_limit = max(1, min(int(limit), 500))
        params.append(safe_limit)

        with self.db.transaction() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    t.id,
                    t.name,
                    t.slug,
                    COALESCE(t.source, 'local') AS source,
                    t.external_id,
                    COALESCE(t.description, '') AS description,
                    COALESCE(t.aliases_json, '[]') AS aliases_json,
                    t.category,
                    COALESCE(t.external_scene_count, 0) AS external_scene_count,
                    COALESCE(t.external_performer_count, 0) AS external_performer_count,
                    t.created_at,
                    t.updated_at,
                    (SELECT COUNT(*) FROM media_tags mt WHERE mt.tag_id = t.id) AS local_media_count,
                    (SELECT COUNT(*) FROM person_tags pt WHERE pt.tag_id = t.id) AS local_people_count
                FROM tags t
                {where_sql}
                {order_sql}
                LIMIT ?
                """,
                params,
            ).fetchall()

            return [
                {
                    "id": int(r["id"]),
                    "name": str(r["name"]),
                    "slug": str(r["slug"]),
                    "source": str(r["source"]),
                    "external_id": r["external_id"],
                    "description": str(r["description"] or ""),
                    "aliases": json.loads(r["aliases_json"] or "[]"),
                    "category": r["category"],
                    "local_media_count": int(r["local_media_count"] or 0),
                    "local_people_count": int(r["local_people_count"] or 0),
                    "external_scene_count": int(r["external_scene_count"] or 0),
                    "external_performer_count": int(r["external_performer_count"] or 0),
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                }
                for r in rows
            ]

    def get_tag_detail(
        self,
        tag_slug: str,
        *,
        media_repo: MediaRepository,
        people_repo: PeopleRepository,
        limit: int = 48,
    ) -> dict[str, Any]:
        norm = normalize_tag(tag_slug)
        slug = slugify(norm)
        with self.db.transaction() as conn:
            row = conn.execute(
                """
                SELECT
                    t.id,
                    t.name,
                    t.slug,
                    COALESCE(t.source, 'local') AS source,
                    t.external_id,
                    COALESCE(t.description, '') AS description,
                    COALESCE(t.aliases_json, '[]') AS aliases_json,
                    t.category,
                    COALESCE(t.external_scene_count, 0) AS external_scene_count,
                    COALESCE(t.external_performer_count, 0) AS external_performer_count,
                    t.created_at,
                    t.updated_at,
                    (SELECT COUNT(*) FROM media_tags mt WHERE mt.tag_id = t.id) AS local_media_count,
                    (SELECT COUNT(*) FROM person_tags pt WHERE pt.tag_id = t.id) AS local_people_count
                FROM tags t
                WHERE t.slug = ? OR t.name = ?
                LIMIT 1
                """,
                (slug, norm),
            ).fetchone()
            if row is None:
                raise EntityNotFoundError(f"Tag '{tag_slug}' not found.")

            tag_id = int(row["id"])
            person_rows = conn.execute(
                """
                SELECT person_id
                FROM person_tags
                WHERE tag_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (tag_id, max(1, min(limit, 100))),
            ).fetchall()
            person_ids = [int(pr["person_id"]) for pr in person_rows]

        media_page = media_repo.list_media_paginated(tag=str(row["name"]), page=1, page_size=limit)
        people = [people_repo.get_person(pid) for pid in person_ids]

        return {
            "tag": {
                "id": tag_id,
                "name": str(row["name"]),
                "slug": str(row["slug"]),
                "source": str(row["source"]),
                "external_id": row["external_id"],
                "description": str(row["description"] or ""),
                "aliases": json.loads(row["aliases_json"] or "[]"),
                "category": row["category"],
                "local_media_count": int(row["local_media_count"] or 0),
                "local_people_count": int(row["local_people_count"] or 0),
                "external_scene_count": int(row["external_scene_count"] or 0),
                "external_performer_count": int(row["external_performer_count"] or 0),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            },
            "people": people,
            "media": media_page["items"],
            "media_total": media_page["total"],
        }

