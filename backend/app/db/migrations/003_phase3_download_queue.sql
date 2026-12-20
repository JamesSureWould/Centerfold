-- Centerfold Migration 003: Download Queue Retry, Rate-Limit Domain Tracking & Phase 3 Indexes

ALTER TABLE jobs ADD COLUMN attempt_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE jobs ADD COLUMN max_attempts INTEGER NOT NULL DEFAULT 3;
ALTER TABLE jobs ADD COLUMN next_retry_at TEXT;
ALTER TABLE jobs ADD COLUMN target_domain TEXT;

CREATE INDEX IF NOT EXISTS idx_jobs_type_status_created ON jobs(job_type, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_retry ON jobs(status, next_retry_at);
