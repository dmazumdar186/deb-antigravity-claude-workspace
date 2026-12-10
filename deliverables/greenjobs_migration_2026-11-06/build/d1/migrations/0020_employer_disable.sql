-- 0020: staff "Disable company" / "Enable" (operator 10 Dec 2026, platform_worker/src/accounts/companies.js).
-- Additive only: two new tables, no rebuild, no change to existing rows; idempotent (IF NOT EXISTS). No row is ever
-- deleted by the Worker: a company is never removed, only switched off and on.
--   employer_status: one row per company staff have disabled at least once. disabled = 1 stops posting (staff console
--     and the employer's own sign-in); disabled_at is the instant of the CURRENT (latest) disable.
--   employer_disable_jobs: exactly which jobs a disable closed (keyed by company + that disable's instant), and what
--     the next Enable did with each: 'reopened', 'expired' (closing date passed, left closed), 'changed' (closed,
--     reopened or edited by someone since, left alone) or 'not_reopened' (staff chose not to reopen). NULL = undecided.
-- Down: ../migrations_down/0020_employer_disable.down.sql (kept outside migrations/ so wrangler never applies it).
CREATE TABLE IF NOT EXISTS employer_status (
  employer_id TEXT PRIMARY KEY,
  site        TEXT NOT NULL CHECK (site IN ('ie','uk')),
  disabled    INTEGER NOT NULL CHECK (disabled IN (0,1)),
  disabled_at TEXT,
  updated_by  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS employer_disable_jobs (
  employer_id TEXT NOT NULL,
  disabled_at TEXT NOT NULL,
  job_id      TEXT NOT NULL,
  outcome     TEXT CHECK (outcome IS NULL OR outcome IN ('reopened','expired','changed','not_reopened')),
  decided_at  TEXT,
  PRIMARY KEY (employer_id, disabled_at, job_id)
) STRICT;
