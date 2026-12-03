-- Migration 0015 (2026-12-03, release B5.5): Keith Molony's 3 Dec decisions and the staff asks.
--   1. daily_counts: per-day counts of job-page views, external apply clicks (/go/job/<slug>) and banner / tile advert
--      clicks (/go/ad/<id>), for the staff per-client report (/api/admin/report). job_counters (0010) stays the
--      cumulative per-job count the employer console shows; this table is the dated series. Writer: the Worker
--      (src/clicks.js). ref = the job id (view, apply_click) or the advert id (ad_click); tag = the advertiser's
--      company-page slug for an ad_click ('' otherwise), so a report can attribute advert clicks to an employer.
--   2. job_extras: per-job fields the jobs table does not carry: the employer's own job reference (shown on the job
--      page, searchable in the admin list), free keywords (used by the board search) and a job's 4th and 5th sector
--      (Keith: up to 5 sectors; job_facets.sectors_json keeps its CHECK of <= 3, which SQLite cannot change without a
--      table rebuild, so the first 3 stay there and the rest are here). Writer: the posting console (routes/admin.js,
--      routes/employer.js).
--   3. job_attachments: documents (PDF / DOC / DOCX, sniffed by magic bytes, size-capped) on a job, stored in R2 under
--      media/att/; linked on the job page while the job is live. Writer: routes/media.js.
-- Employer logos need no new column: employers.logo_key (schema.sql) holds the R2 key (media/logo/...).
-- Run AFTER schema.sql and 0001..0014. Additive only: three new tables and their indexes, nothing is rebuilt, no row is
-- changed. Idempotent: IF NOT EXISTS; a re-run is a no-op. schema.sql carries the same statements for a fresh database.
-- Reversible: d1/rollback/0015_down.sql drops exactly these three tables (and so only the data written into them).

CREATE TABLE IF NOT EXISTS daily_counts (
  day    TEXT NOT NULL CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
  site   TEXT NOT NULL CHECK (site IN ('ie','uk')),
  kind   TEXT NOT NULL CHECK (kind IN ('view','apply_click','ad_click')),
  ref    TEXT NOT NULL CHECK (length(ref) BETWEEN 1 AND 200),
  tag    TEXT NOT NULL DEFAULT '' CHECK (length(tag) <= 120),
  n      INTEGER NOT NULL DEFAULT 0 CHECK (n >= 0),
  PRIMARY KEY (day, site, kind, ref)
) STRICT;
CREATE INDEX IF NOT EXISTS daily_counts_ref ON daily_counts (kind, ref, day);
CREATE INDEX IF NOT EXISTS daily_counts_tag ON daily_counts (kind, tag, day);

CREATE TABLE IF NOT EXISTS job_extras (
  job_id      TEXT PRIMARY KEY,
  site        TEXT NOT NULL CHECK (site IN ('ie','uk')),
  reference   TEXT CHECK (reference IS NULL OR length(reference) BETWEEN 1 AND 60),
  keywords    TEXT CHECK (keywords IS NULL OR length(keywords) BETWEEN 1 AND 300),
  more_sectors_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(more_sectors_json) AND json_type(more_sectors_json) = 'array'
                AND json_array_length(more_sectors_json) <= 2),
  updated_at  TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS job_extras_reference ON job_extras (site, reference);

CREATE TABLE IF NOT EXISTS job_attachments (
  id            TEXT PRIMARY KEY,                     -- '{site}:att:{24 hex}'
  job_id        TEXT NOT NULL,
  site          TEXT NOT NULL CHECK (site IN ('ie','uk')),
  r2_key        TEXT NOT NULL UNIQUE CHECK (r2_key GLOB 'media/att/*' AND length(r2_key) <= 200),
  filename      TEXT NOT NULL CHECK (length(filename) BETWEEN 1 AND 120),
  content_type  TEXT NOT NULL CHECK (content_type IN ('application/pdf','application/msword',
                  'application/vnd.openxmlformats-officedocument.wordprocessingml.document')),
  bytes         INTEGER NOT NULL CHECK (bytes BETWEEN 1 AND 5242880),
  sha256        TEXT NOT NULL CHECK (length(sha256) = 64),
  status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','removed')),
  created_by    TEXT NOT NULL,
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS job_attachments_job ON job_attachments (job_id, status);
