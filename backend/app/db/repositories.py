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

    def _hydrate_person(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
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
                SUM(CASE WHEN media_type IN ('video', 'gif') THEN 1 ELSE 0 END) AS clip_count
            FROM media_items
            WHERE person_id = ?
            """,
            (person_id,),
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

            items = [self._hydrate_person(conn, row) for row in rows]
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

    def get_person(self, person_id: int) -> dict[str, Any]:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
            if row is None:
                raise EntityNotFoundError(f"Person {person_id} not found.")
            return self._hydrate_person(conn, row)

    def get_person_sources(self, person_id: int) -> list[dict[str, Any]]:
        """Return available Source folders and exact media counts for a Person."""
        with self.db.transaction() as conn:
            if not conn.execute("SELECT 1 FROM people WHERE id = ?", (person_id,)).fetchone():
                raise EntityNotFoundError(f"Person {person_id} not found.")
            rows = conn.execute(
                """
                SELECT
                    COALESCE(s.name, '_General') AS name,
                    COALESCE(s.slug, '_general') AS slug,
                    COUNT(*) AS count
                FROM media_items m
                LEFT JOIN sources s ON s.id = m.source_id
                WHERE m.person_id = ?
                GROUP BY COALESCE(s.name, '_General'), COALESCE(s.slug, '_general')
                ORDER BY
                    CASE WHEN COALESCE(s.name, '_General') = '_General' THEN 1 ELSE 0 END ASC,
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
        slug = "_general" if clean_name == "_General" else slugify(clean_name)
        effective_category = "general" if clean_name == "_General" else category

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
                "SELECT * FROM media_items WHERE sha256 = ?",
                (sha256,),
            ).fetchone()
            return dict(row) if row else None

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
        source_url: str | None = None,
        metadata_json: str | None = None,
    ) -> tuple[int, str]:
        meta_payload = metadata_json if metadata_json is not None else "{}"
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
                        duration_sec = ?, fps = ?, thumb_rel_path = ?, preview_rel_path = ?,
                        source_url = COALESCE(?, source_url)
                    WHERE id = ?
                    """,
                    (
                        library_section, person_id, artist_name, source_id,
                        media_type, relative_path, filename, file_size,
                        file_mtime, mime_type, width, height,
                        duration_sec, fps, thumb_rel_path, preview_rel_path,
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
                    width, height, duration_sec, fps, source_url, metadata_json,
                    thumb_rel_path, preview_rel_path, classification_stage,
                    classification_confidence
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    library_section, person_id, artist_name, source_id, media_type,
                    relative_path, filename, sha256, file_size, file_mtime, mime_type,
                    width, height, duration_sec, fps, source_url, meta_payload,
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
        favorites_only: bool = False,
        tag: str | None = None,
        search: str | None = None,
        shuffle: bool = False,
        seed: int | None = None,
        page: int = 1,
        page_size: int = 48,
    ) -> dict[str, Any]:
        safe_page = max(1, page)
        safe_page_size = max(1, min(page_size, 200))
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
            if clean_source == "_general":
                clauses.append("(LOWER(COALESCE(s.name, '_general')) = '_general')")
            else:
                clauses.append("LOWER(s.name) = ?")
                params.append(clean_source)
        if media_type and media_type.strip().lower() != "all":
            mt = media_type.strip().lower()
            if mt == "photos":
                clauses.append("m.media_type = 'image'")
            elif mt == "clips":
                clauses.append("m.media_type IN ('video', 'gif')")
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
        active_seed = (seed if seed is not None else random.randint(1, 2_000_000_000)) if shuffle else None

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

            if shuffle and active_seed is not None:
                order_sql = "ORDER BY (((m.id * 1103515245) + ?) & 2147483647) ASC"
                query_params = [*params, active_seed, safe_page_size, offset]
            else:
                order_sql = "ORDER BY m.created_at DESC, m.id DESC"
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
        into /media/People/<Name>/<Source>/ (or _General/Photos|Clips) and updating SQLite atomically.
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
            if not cleaned_source or cleaned_source.lower() == "_general":
                effective_source_for_path = None
                target_source_id = self.get_or_create_source("_General")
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
    ) -> dict[str, Any]:
        job_id = f"{job_type}-{uuid.uuid4().hex[:12]}"
        safe_max = max(1, min(int(max_attempts), 10))
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO jobs (id, job_type, status, payload_json, max_attempts, target_domain)
                VALUES (?, ?, 'queued', ?, ?, ?)
                """,
                (job_id, job_type, json.dumps(payload or {}), safe_max, target_domain),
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
                    WHERE id = ?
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
                    WHERE id = ?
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
                WHERE id = ?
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
        """Cancel a queued job before execution starts."""
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise EntityNotFoundError(f"Job '{job_id}' not found.")
            if row["status"] == "queued":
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
                conn.execute(
                    "INSERT INTO job_logs (job_id, level, message) VALUES (?, 'WARNING', ?)",
                    (job_id, "Job cancelled while queued."),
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
                WHERE id = ?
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
                WHERE id = ?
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
            "next_retry_at": row["next_retry_at"] if "next_retry_at" in row_keys else None,
            "target_domain": row["target_domain"] if "target_domain" in row_keys else None,
            "error_message": row["error_message"],
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "logs": logs,
        }
