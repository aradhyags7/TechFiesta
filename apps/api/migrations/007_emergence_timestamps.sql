-- Forward-only migration: add distinct Chronos v1 emergence timestamps.
-- Legacy rows keep NULL values and are NOT backfilled from first_seen_at.

ALTER TABLE emergence_records ADD COLUMN estimated_at TEXT;
ALTER TABLE emergence_records ADD COLUMN detected_at TEXT;
