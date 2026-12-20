-- Centerfold Migration 002: Followed Subjects & Normalized Media Tagging
-- Adds is_followed on people and normalized tags / media_tags join table.

ALTER TABLE people
ADD COLUMN is_followed INTEGER NOT NULL DEFAULT 0 CHECK (is_followed IN (0, 1));

CREATE INDEX IF NOT EXISTS idx_people_followed ON people(is_followed);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    slug TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS media_tags (
    media_id INTEGER NOT NULL REFERENCES media_items(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (media_id, tag_id)
);

CREATE INDEX IF NOT EXISTS idx_tags_slug ON tags(slug);
CREATE INDEX IF NOT EXISTS idx_media_tags_tag ON media_tags(tag_id, media_id);
CREATE INDEX IF NOT EXISTS idx_media_tags_media ON media_tags(media_id);
