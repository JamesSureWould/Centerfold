-- Centerfold Migration 001: Future-Proof Identity, Media Library & Worker Queue Schema
-- Enforces strict foreign keys, normalized aliases/external_ids, SHA-256 deduplication,
-- library section tracking (/media/People, /media/Artists, /media/_Unsorted),
-- and SQLite-backed background jobs with append-only execution logs.

CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    sort_name TEXT NOT NULL,
    bio TEXT NOT NULL DEFAULT '',
    birthdate TEXT,
    country TEXT,
    avatar_media_id INTEGER,
    cover_media_id INTEGER,
    is_favorite INTEGER NOT NULL DEFAULT 0 CHECK (is_favorite IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- Separate aliases table for stage names, maiden names, transliterations, and search matching
CREATE TABLE IF NOT EXISTS person_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    alias TEXT NOT NULL,
    alias_normalized TEXT NOT NULL,
    is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (person_id, alias_normalized)
);

-- Future-proof external identity mapping (stashdb_id, stash_id, whisparr_id, babepedia_slug, tmdb_id, social handles)
CREATE TABLE IF NOT EXISTS person_external_ids (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    external_id TEXT NOT NULL,
    url TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (provider, external_id)
);

-- Normalized publication, studio, event, creator platform, and _General sources
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL DEFAULT 'publication',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- Curated media assets residing under /media with cached derivatives under /config/cache
CREATE TABLE IF NOT EXISTS media_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    library_section TEXT NOT NULL DEFAULT 'people' CHECK (library_section IN ('people', 'artists', 'unsorted')),
    person_id INTEGER REFERENCES people(id) ON DELETE SET NULL,
    artist_name TEXT,
    source_id INTEGER REFERENCES sources(id) ON DELETE SET NULL,
    media_type TEXT NOT NULL CHECK (media_type IN ('image', 'video', 'gif')),
    relative_path TEXT NOT NULL UNIQUE,
    filename TEXT NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    file_size INTEGER NOT NULL DEFAULT 0,
    file_mtime REAL NOT NULL DEFAULT 0,
    mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
    width INTEGER,
    height INTEGER,
    duration_sec REAL,
    fps REAL,
    captured_date TEXT,
    source_url TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    thumb_rel_path TEXT,
    preview_rel_path TEXT,
    classification_stage TEXT NOT NULL DEFAULT 'scan',
    classification_confidence REAL NOT NULL DEFAULT 1.0,
    is_favorite INTEGER NOT NULL DEFAULT 0 CHECK (is_favorite IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- Asynchronous SQLite-backed background worker queue
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL CHECK (job_type IN ('download', 'scan', 'classify', 'thumbnail', 'enrich')),
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'completed', 'failed', 'cancelled')),
    payload_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT NOT NULL DEFAULT '{}',
    progress_current INTEGER NOT NULL DEFAULT 0,
    progress_total INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    started_at TEXT,
    finished_at TEXT
);

-- Live execution logs per background job
CREATE TABLE IF NOT EXISTS job_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    level TEXT NOT NULL DEFAULT 'INFO' CHECK (level IN ('DEBUG', 'INFO', 'WARNING', 'ERROR')),
    message TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- Performance & lookup indexes
CREATE INDEX IF NOT EXISTS idx_people_sort_name ON people(sort_name);
CREATE INDEX IF NOT EXISTS idx_people_display_lower ON people(LOWER(display_name));
CREATE INDEX IF NOT EXISTS idx_people_favorite ON people(is_favorite);
CREATE INDEX IF NOT EXISTS idx_person_aliases_norm ON person_aliases(alias_normalized);
CREATE INDEX IF NOT EXISTS idx_person_aliases_person ON person_aliases(person_id);
CREATE INDEX IF NOT EXISTS idx_person_ext_person ON person_external_ids(person_id, provider);
CREATE INDEX IF NOT EXISTS idx_person_ext_provider ON person_external_ids(provider, external_id);
CREATE INDEX IF NOT EXISTS idx_media_section ON media_items(library_section, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_media_person ON media_items(person_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_media_source ON media_items(source_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_media_type ON media_items(media_type);
CREATE INDEX IF NOT EXISTS idx_media_favorite ON media_items(is_favorite);
CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_job_logs_job_id ON job_logs(job_id, id ASC);

-- Automatic updated_at triggers
CREATE TRIGGER IF NOT EXISTS trg_people_updated_at
AFTER UPDATE ON people
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE people SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = OLD.id;
END;

CREATE TRIGGER IF NOT EXISTS trg_person_external_ids_updated_at
AFTER UPDATE ON person_external_ids
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE person_external_ids SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = OLD.id;
END;

CREATE TRIGGER IF NOT EXISTS trg_media_items_updated_at
AFTER UPDATE ON media_items
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE media_items SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = OLD.id;
END;
