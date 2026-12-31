"""Parameterized SQLite database connection manager and versioned SQL migration runner."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


class Database:
    """Thread-safe SQLite helper enforcing WAL mode, foreign keys, and versioned migrations."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path.resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=15.0,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 10000;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
        rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        return {str(r["name"]) for r in rows}

    def _ensure_compat_columns(
        self, conn: sqlite3.Connection, existing_versions: set[str], applied_now: list[str]
    ) -> None:
        """
        Idempotent column migrations that upgrade existing /config SQLite databases safely
        without wiping data or failing if a column was already added.
        """
        jobs_cols = self._table_columns(conn, "jobs")
        if jobs_cols and "max_items" not in jobs_cols:
            conn.execute("ALTER TABLE jobs ADD COLUMN max_items INTEGER")

        if "005_job_max_items" not in existing_versions:
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)",
                ("005_job_max_items",),
            )
            existing_versions.add("005_job_max_items")
            applied_now.append("005_job_max_items")

        # Safe, idempotent migration: rename legacy '_General' source to 'Gallery' without wiping data.
        sources_cols = self._table_columns(conn, "sources")
        if sources_cols:
            legacy_rows = conn.execute(
                "SELECT id FROM sources WHERE LOWER(name) = '_general' OR LOWER(slug) = '_general'"
            ).fetchall()
            gallery_row = conn.execute(
                "SELECT id FROM sources WHERE LOWER(name) = 'gallery' OR LOWER(slug) = 'gallery' LIMIT 1"
            ).fetchone()

            if legacy_rows:
                if gallery_row is not None:
                    gallery_id = int(gallery_row["id"])
                    conn.execute(
                        "UPDATE sources SET name = ?, slug = ?, category = ? WHERE id = ?",
                        ("Gallery", "gallery", "general", gallery_id),
                    )
                    for legacy in legacy_rows:
                        legacy_id = int(legacy["id"])
                        if legacy_id == gallery_id:
                            continue
                        conn.execute(
                            "UPDATE media_items SET source_id = ? WHERE source_id = ?",
                            (gallery_id, legacy_id),
                        )
                        conn.execute("DELETE FROM sources WHERE id = ?", (legacy_id,))
                else:
                    primary_id = int(legacy_rows[0]["id"])
                    conn.execute(
                        "UPDATE sources SET name = ?, slug = ?, category = ? WHERE id = ?",
                        ("Gallery", "gallery", "general", primary_id),
                    )
                    for duplicate in legacy_rows[1:]:
                        dup_id = int(duplicate["id"])
                        conn.execute(
                            "UPDATE media_items SET source_id = ? WHERE source_id = ?",
                            (primary_id, dup_id),
                        )
                        conn.execute("DELETE FROM sources WHERE id = ?", (dup_id,))

        if "006_rename_general_to_gallery" not in existing_versions:
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)",
                ("006_rename_general_to_gallery",),
            )
            existing_versions.add("006_rename_general_to_gallery")
            applied_now.append("006_rename_general_to_gallery")

        # Safe, idempotent migration: add 64-bit perceptual hash column for visual duplicate quality/source arbitration.
        media_cols = self._table_columns(conn, "media_items")
        if media_cols:
            if "phash" not in media_cols:
                conn.execute("ALTER TABLE media_items ADD COLUMN phash TEXT")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_media_person_phash ON media_items(person_id, phash)"
            )

        if "007_media_phash" not in existing_versions:
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)",
                ("007_media_phash",),
            )
            existing_versions.add("007_media_phash")
            applied_now.append("007_media_phash")

    def run_migrations(self, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
        """Apply any pending numbered *.sql migrations atomically and return applied versions."""
        applied_now: list[str] = []
        with self.transaction() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
                );
                """
            )
            existing = {
                row["version"]
                for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
            }

            migration_files = sorted(migrations_dir.glob("*.sql"))
            for sql_file in migration_files:
                version = sql_file.stem
                if version in existing:
                    continue
                sql_script = sql_file.read_text(encoding="utf-8")
                conn.executescript(sql_script)
                conn.execute("PRAGMA foreign_keys = ON;")
                conn.execute(
                    "INSERT INTO schema_migrations (version) VALUES (?)",
                    (version,),
                )
                existing.add(version)
                applied_now.append(version)

            # Safe, idempotent column upgrades for existing /config databases
            self._ensure_compat_columns(conn, existing, applied_now)

        return applied_now

    def current_migration_version(self) -> str | None:
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1"
            ).fetchone()
            return str(row["version"]) if row else None

    def ping(self) -> bool:
        with self.transaction() as conn:
            row = conn.execute("SELECT 1 AS ok").fetchone()
            return bool(row and row["ok"] == 1)
