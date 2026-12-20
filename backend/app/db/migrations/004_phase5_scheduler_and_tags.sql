-- Centerfold Migration 004: Download Scheduler & Multi-Source Tags Hub
-- Adds download_schedules table, enriches tags with source/external metadata, and adds person_tags join table.

CREATE TABLE IF NOT EXISTS download_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    scope_type TEXT NOT NULL CHECK (scope_type IN ('person', 'source', 'url')),
    person_id INTEGER REFERENCES people(id) ON DELETE CASCADE,
    source_slug TEXT,
    urls_json TEXT NOT NULL DEFAULT '[]',
    tool TEXT NOT NULL DEFAULT 'auto' CHECK (tool IN ('auto', 'gallery-dl', 'yt-dlp')),
    interval_minutes INTEGER NOT NULL DEFAULT 1440 CHECK (interval_minutes >= 15),
    max_items_override INTEGER,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    last_run_at TEXT,
    next_run_at TEXT,
    last_status TEXT,
    last_job_ids_json TEXT NOT NULL DEFAULT '[]',
    last_error TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_download_schedules_due
    ON download_schedules(enabled, next_run_at);
CREATE INDEX IF NOT EXISTS idx_download_schedules_person
    ON download_schedules(person_id);
CREATE INDEX IF NOT EXISTS idx_download_schedules_source
    ON download_schedules(source_slug);

ALTER TABLE tags ADD COLUMN source TEXT NOT NULL DEFAULT 'local';
ALTER TABLE tags ADD COLUMN external_id TEXT;
ALTER TABLE tags ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE tags ADD COLUMN aliases_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE tags ADD COLUMN category TEXT;
ALTER TABLE tags ADD COLUMN external_scene_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tags ADD COLUMN external_performer_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tags ADD COLUMN updated_at TEXT;

CREATE INDEX IF NOT EXISTS idx_tags_source ON tags(source);

CREATE TABLE IF NOT EXISTS person_tags (
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    source TEXT NOT NULL DEFAULT 'local',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (person_id, tag_id)
);

CREATE INDEX IF NOT EXISTS idx_person_tags_tag ON person_tags(tag_id, person_id);
CREATE INDEX IF NOT EXISTS idx_person_tags_person ON person_tags(person_id);
