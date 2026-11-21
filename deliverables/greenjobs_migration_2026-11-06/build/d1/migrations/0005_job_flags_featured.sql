-- Migration 0005 (2026-11-21): the featured flag on a job (USER_IMPACT_DIFF GAP 7).
-- Run AFTER schema.sql and 0001..0004:  npx wrangler@4 d1 execute greenjobs --file=migrations/0005_job_flags_featured.sql
-- Live today: 53 of 83 UK jobs and 90 of 144 IE jobs are featured adverts (/featured-jobs/; the featuredJob card class),
-- the live search results list them first, and the new employers page sells "Featured job at the top of results pages".
-- Additive only: a side table, so jobs is not rebuilt. Idempotent: IF NOT EXISTS; a re-run is a no-op. schema.sql
-- carries the same statement for a fresh database.
-- Writers: strategies_import.py (Jobs export FeaturedAdvert, else the live board's flag captured by
-- capture_live_brand.py; source 'import' never overwrites a staff choice) and the staff console (source 'console').
-- Reader: platform_worker/src/routes/board.js (featured first, "Featured" tag on the card).
CREATE TABLE IF NOT EXISTS job_flags (
  job_id     TEXT PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE,
  featured   INTEGER NOT NULL DEFAULT 0 CHECK (featured IN (0, 1)),
  source     TEXT NOT NULL CHECK (source IN ('import','console')),
  updated_at TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS job_flags_featured ON job_flags (featured);
