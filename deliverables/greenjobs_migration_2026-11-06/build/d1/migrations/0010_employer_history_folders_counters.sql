-- Migration 0010 (2026-11-22): what recruiters see in the Strategies recruiter zone today and the new console lacked
-- (DATA_INVENTORY E17, E19, E21; USER_IMPACT_DIFF S2). Zero data loss; customers see no change except the UI.
--   1. employer_mail_prefs: the Recruiters export's expiryEmail (who gets the job expiry reminder) + Pending (an
--      unapproved recruiter). Writer: accounts_import.py --recruiters-csv. Readers: routes/employer.js (pending ->
--      no posting until staff approve), listmail/expiry.js (the reminder).
--   2. job_expiry_reminders: send ledger of the job expiry reminder, one row per (job, closing date): a renewed job
--      gets a new reminder, a re-run never a second one. Writer: listmail/expiry.js.
--   3. employer_credit_history: job / CV credit usage history (Strategies "credit history" report), as exported.
--      Writer: accounts_import.py --credit-history-csv. New usage after the switch is employer_entitlement_ledger
--      (0007); the console shows both (routes/employer.js /api/employer/credit-history).
--   4. employer_cv_folders + employer_cv_folder_items: saved-candidate folders ("Manage Folders"). Writer:
--      accounts_import.py --cv-folders-csv and the employer console (routes/employer.js /api/employer/folders).
--   5. job_counters: per-job views / searches counted on the new board after the switch; the console shows
--      job_strategies_meta (0009) baseline + these (routes/employer.js, recordJobView).
-- Run AFTER schema.sql and 0001..0009. Additive only: new tables, nothing is rebuilt. Idempotent: IF NOT EXISTS; a
-- re-run is a no-op.

CREATE TABLE IF NOT EXISTS employer_mail_prefs (
  employer_id      TEXT PRIMARY KEY,                     -- employers.id
  site             TEXT NOT NULL CHECK (site IN ('ie','uk')),
  expiry_reminder  INTEGER NOT NULL CHECK (expiry_reminder IN (0, 1)),
  expiry_to        TEXT CHECK (expiry_to IS NULL OR (length(expiry_to) BETWEEN 3 AND 254 AND expiry_to LIKE '%_@_%')),
                                                         -- NULL = the employer's own login addresses
  pending          INTEGER NOT NULL DEFAULT 0 CHECK (pending IN (0, 1)),  -- 1 = awaiting GreenJobs approval
  source           TEXT NOT NULL CHECK (source IN ('import','console')),  -- 'console' = staff set it: never re-imported
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS job_expiry_reminders (
  job_id      TEXT NOT NULL,
  closing_at  TEXT NOT NULL,
  site        TEXT NOT NULL CHECK (site IN ('ie','uk')),
  status      TEXT NOT NULL CHECK (status IN ('sending','sent','dry_run','failed','skipped')),
  attempts    INTEGER NOT NULL DEFAULT 0,
  reason      TEXT,
  day         TEXT NOT NULL,                             -- UTC day of the last claim (daily cap)
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL,
  PRIMARY KEY (job_id, closing_at)
) STRICT;
CREATE INDEX IF NOT EXISTS job_expiry_reminders_day ON job_expiry_reminders (day, status);

CREATE TABLE IF NOT EXISTS employer_credit_history (
  id           TEXT PRIMARY KEY,                         -- '{site}:strat:ch-{24 hex}' (stable over re-imports)
  employer_id  TEXT NOT NULL,
  site         TEXT NOT NULL CHECK (site IN ('ie','uk')),
  kind         TEXT NOT NULL CHECK (kind IN ('job','cv')),
  period       TEXT NOT NULL CHECK (period GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'),   -- YYYY-MM
  at           TEXT,                                     -- the event date when the export gives one
  quantity     INTEGER NOT NULL CHECK (quantity BETWEEN -100000 AND 100000),        -- credits used (+) / returned (-)
  ref          TEXT CHECK (ref IS NULL OR length(ref) <= 200),                      -- job / candidate ref as exported
  raw_json     TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(raw_json)),            -- every cell of the row
  origin       TEXT NOT NULL DEFAULT 'import' CHECK (origin IN ('import')),
  imported_at  TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS employer_credit_history_emp ON employer_credit_history (employer_id, period);

CREATE TABLE IF NOT EXISTS employer_cv_folders (
  id           TEXT PRIMARY KEY,                         -- '{site}:fld:{24 hex}'
  employer_id  TEXT NOT NULL,
  site         TEXT NOT NULL CHECK (site IN ('ie','uk')),
  name         TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
  origin       TEXT NOT NULL CHECK (origin IN ('import','console')),
  source_id    TEXT,                                     -- FolderPK when exported
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  UNIQUE (employer_id, name)
) STRICT;

CREATE TABLE IF NOT EXISTS employer_cv_folder_items (
  folder_id            TEXT NOT NULL REFERENCES employer_cv_folders (id) ON DELETE CASCADE,
  item_key             TEXT NOT NULL,                    -- account id, else 'src:' + CandidatePK (kept, re-attached later)
  account_id           TEXT,
  candidate_source_id  TEXT,
  note                 TEXT CHECK (note IS NULL OR length(note) <= 2000),
  origin               TEXT NOT NULL CHECK (origin IN ('import','console')),
  added_at             TEXT NOT NULL,
  PRIMARY KEY (folder_id, item_key)
) STRICT;

CREATE TABLE IF NOT EXISTS job_counters (
  job_id      TEXT PRIMARY KEY,
  site        TEXT NOT NULL CHECK (site IN ('ie','uk')),
  views       INTEGER NOT NULL DEFAULT 0 CHECK (views >= 0),
  searches    INTEGER NOT NULL DEFAULT 0 CHECK (searches >= 0),
  updated_at  TEXT NOT NULL
) STRICT;
