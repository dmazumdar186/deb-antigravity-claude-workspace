-- Migration 0011 (2026-11-22): company profile text per employer, for the public employer profile page (E15, defect D-15).
-- Run AFTER schema.sql and 0001..0010:  npx wrangler@4 d1 execute greenjobs --file=migrations/0011_employer_profiles.sql
-- Live today every employer has a public page (/browse-jobs/<employer>/: name + live jobs); Strategies also holds a
-- company profile text per client. The Recruiters report has no such column, so the full export brings it
-- (strategies_full_import.py entity company_profiles, or a profile column on the Clients table).
-- Additive only: a side table, so employers is not rebuilt. Idempotent: IF NOT EXISTS; a re-run is a no-op.
-- schema.sql carries the same statement for a fresh database.
-- Writers: strategies_full_import.py (source 'import'; never overwrites a 'console' edit) and the staff console.
-- Reader: platform_worker/src/routes/board.js (/{site}/employers/<slug>/), text only, escaped at render.
CREATE TABLE IF NOT EXISTS employer_profiles (
  employer_id  TEXT PRIMARY KEY REFERENCES employers (id) ON DELETE CASCADE,
  profile_text TEXT NOT NULL CHECK (length(profile_text) BETWEEN 1 AND 20000),
  source       TEXT NOT NULL CHECK (source IN ('import','console')),
  updated_at   TEXT NOT NULL
) STRICT;
