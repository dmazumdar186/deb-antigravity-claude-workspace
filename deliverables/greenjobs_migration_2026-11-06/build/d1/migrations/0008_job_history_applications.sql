-- 0008 (2026-11-22): every job, every application, their history and files (operator ruling: zero data loss;
-- customers see no change except the UI). Additive only: new tables, no rebuild, no data touched. Idempotent
-- (IF NOT EXISTS everywhere): safe to run twice, as one transaction (D1 --file).
-- Statements: d1/upserts_0008.sql. Writers: strategies_import.py (report CSVs), strategies_full_import.py (the full
-- database export). Readers: routes/employer.js (applicants per job), routes/applications.js (a member's own
-- history), reconcile_jobs.py (the cutover hard gate).

-- Every source row the importers read for jobs / applications / their files, answers and history, verbatim (every
-- column, mapped or not, duplicated headers suffixed '#2'), with what became of it. Nothing read is ever dropped:
-- a row the D1 CHECKs refuse is still here (disposition 'rejected:<reason>') and reconcile_jobs counts it missing.
CREATE TABLE IF NOT EXISTS strategies_source_rows (
  site         TEXT NOT NULL CHECK (site IN ('ie','uk')),
  source_table TEXT NOT NULL CHECK (length(source_table) BETWEEN 1 AND 80),  -- report or dump table name
  source_id    TEXT NOT NULL CHECK (length(source_id) BETWEEN 1 AND 80),    -- JobPK | ApplicationPK | row hash
  entity       TEXT NOT NULL CHECK (entity IN ('job','application','application_file','application_answer','job_question','job_event')),
  target_id    TEXT,                                                       -- the D1 id it became (NULL: not imported)
  disposition  TEXT NOT NULL CHECK (disposition = 'imported' OR disposition LIKE 'rejected:%' OR disposition LIKE 'excluded:%'),
  row_sha256   TEXT NOT NULL CHECK (length(row_sha256) = 64),                -- sha256 of row_json
  row_json     TEXT NOT NULL CHECK (json_valid(row_json)),
  imported_at  TEXT NOT NULL,
  PRIMARY KEY (site, source_table, source_id)
) STRICT;
CREATE INDEX IF NOT EXISTS strategies_source_rows_target ON strategies_source_rows (target_id);

-- Strategies job fields the jobs table has no column for (E03, E07, E08): employer's reference, the source status,
-- the baseline counters the employer sees today, the last edit.
CREATE TABLE IF NOT EXISTS job_strategies_meta (
  job_id          TEXT PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE,
  site            TEXT NOT NULL CHECK (site IN ('ie','uk')),
  job_ref         TEXT CHECK (job_ref IS NULL OR length(job_ref) <= 80),
  source_status   TEXT CHECK (source_status IS NULL OR length(source_status) <= 40),
  no_applications INTEGER CHECK (no_applications IS NULL OR no_applications >= 0),
  no_views        INTEGER CHECK (no_views IS NULL OR no_views >= 0),
  no_searches     INTEGER CHECK (no_searches IS NULL OR no_searches >= 0),
  last_change_at  TEXT,
  edited_by       TEXT CHECK (edited_by IS NULL OR length(edited_by) <= 200),
  imported_at     TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS job_strategies_meta_ref ON job_strategies_meta (site, job_ref);

-- Job events (added / edited / renewed / expired / deleted, by whom). Imported events are never rewritten.
CREATE TABLE IF NOT EXISTS job_history (
  id          TEXT PRIMARY KEY,                                            -- '{site}:strat:jh-{24 hex}'
  site        TEXT NOT NULL CHECK (site IN ('ie','uk')),
  job_id      TEXT NOT NULL,                                               -- jobs.id (no FK: an event may outlive a row)
  action      TEXT NOT NULL CHECK (length(action) BETWEEN 1 AND 40),
  actor       TEXT CHECK (actor IS NULL OR length(actor) <= 200),
  at          TEXT,
  origin      TEXT NOT NULL CHECK (origin IN ('import','console')),
  detail_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(detail_json)),
  imported_at TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS job_history_job ON job_history (job_id, at);

-- Files of an application (CV, cover letter, other attachments). source_path + sha256 + bytes are the Strategies
-- manifest line; store_key is the R2 object (CVS binding) once uploaded; NULL store_key = the file did not arrive
-- (reconcile_jobs: missing). The employer downloads it from /api/employer/applications/:id/files/:n.
CREATE TABLE IF NOT EXISTS application_files (
  application_id TEXT NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
  kind           TEXT NOT NULL CHECK (kind IN ('cv','cover','attachment')),
  source_path    TEXT NOT NULL CHECK (length(source_path) BETWEEN 1 AND 500),
  file_name      TEXT CHECK (file_name IS NULL OR length(file_name) <= 255),
  store_key      TEXT UNIQUE,
  bytes          INTEGER CHECK (bytes IS NULL OR bytes >= 0),
  sha256         TEXT CHECK (sha256 IS NULL OR length(sha256) = 64),
  content_type   TEXT,
  imported_at    TEXT NOT NULL,
  PRIMARY KEY (application_id, kind, source_path)
) STRICT;

-- Answers to the job's filter (screening) questions, as the employer saw them.
CREATE TABLE IF NOT EXISTS application_answers (
  application_id TEXT NOT NULL REFERENCES applications (id) ON DELETE CASCADE,
  question_key   TEXT NOT NULL CHECK (length(question_key) BETWEEN 1 AND 80),
  position       INTEGER NOT NULL DEFAULT 0,
  question       TEXT NOT NULL CHECK (length(question) <= 2000),
  answer         TEXT NOT NULL CHECK (length(answer) <= 20000),
  imported_at    TEXT NOT NULL,
  PRIMARY KEY (application_id, question_key)
) STRICT;

-- Which account an imported application belongs to (E36): by the export's CandidateFK (account_sources), else by
-- email. The member's own history also matches applicant_email = accounts.email_norm at read time.
CREATE TABLE IF NOT EXISTS application_accounts (
  application_id TEXT PRIMARY KEY REFERENCES applications (id) ON DELETE CASCADE,
  account_id     TEXT NOT NULL,
  linked_by      TEXT NOT NULL CHECK (linked_by IN ('candidate_id','email')),
  linked_at      TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS application_accounts_account ON application_accounts (account_id);
CREATE INDEX IF NOT EXISTS applications_email ON applications (applicant_email);
