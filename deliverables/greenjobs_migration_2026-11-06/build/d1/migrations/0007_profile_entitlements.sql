-- Migration 0007 (2026-11-21): parity with the live Strategies accounts (operator rulings 21 Nov: nobody loses access,
-- customers see no change except the UI, zero data loss).
--   1. account_profile_fields: EVERY profile field an account holder has in the export (home address, salary,
--      education, certifications, career history, preferences, settings), per site, shown and edited on
--      /{site}/account/. Field list: platform_worker/src/accounts/profile_fields.json. Non-account candidate records
--      (the candidates table) keep data minimisation; this table is the holder's own account data.
--   2. employer_entitlements + employer_entitlement_ledger: the Recruiters export's entitlement columns
--      (FeaturedAllowance, JobCredits, CVAccess, CVExpiry, CVCredits, AdAccess, AdExpiry, featureScore, Pending) per
--      employer; the employer console spends them (featured / premium job, job credit, CV view), staff adjust them.
--   3. employer_source_fields: every other Recruiters column, raw (zero data loss; nothing reads it but staff).
--   4. job_promotions: the Jobs export's PremiumJob / FeatureScore / HideContactDetails per job (featured stays in
--      job_flags, migration 0005).
-- Run AFTER schema.sql and 0001..0006. Additive only: new tables, nothing is rebuilt. Idempotent: IF NOT EXISTS; a
-- re-run is a no-op. schema.sql carries the same statements for a fresh database.
-- Writers: accounts_import.py (1-3), strategies_import.py --report jobs (4), the Worker (src/accounts/profile.js,
-- src/accounts/entitlements.js). Reader of record for the release gate: reconcile_accounts.py (1, 2).

CREATE TABLE IF NOT EXISTS account_profile_fields (
  account_id TEXT NOT NULL,
  site       TEXT NOT NULL CHECK (site IN ('ie','uk')),
  field      TEXT NOT NULL CHECK (length(field) BETWEEN 1 AND 64),   -- profile_fields.json key (or key__reg)
  value      TEXT NOT NULL CHECK (length(value) <= 20000),            -- '' = cleared by the holder (origin 'account')
  origin     TEXT NOT NULL CHECK (origin IN ('import','account')),    -- 'account' = the holder's own edit: an import never overwrites it
  updated_at TEXT NOT NULL,
  PRIMARY KEY (account_id, site, field)
) STRICT;

-- Current balances. NULL = the export cell was blank: featured / premium / CV credits NULL = none (0); job_credits NULL =
-- not metered (posting is not blocked, as before the switch). Open questions: CUTOVER_RUNBOOK "Employer entitlements".
CREATE TABLE IF NOT EXISTS employer_entitlements (
  employer_id        TEXT PRIMARY KEY,                -- employers.id ('{site}:strat:{ClientPK}')
  site               TEXT NOT NULL CHECK (site IN ('ie','uk')),
  featured_allowance INTEGER CHECK (featured_allowance IS NULL OR featured_allowance BETWEEN 0 AND 100000),
  premium_allowance  INTEGER CHECK (premium_allowance IS NULL OR premium_allowance BETWEEN 0 AND 100000),  -- no export column: staff set it
  job_credits        INTEGER CHECK (job_credits IS NULL OR job_credits BETWEEN 0 AND 100000),
  cv_access          INTEGER CHECK (cv_access IS NULL OR cv_access IN (0, 1)),
  cv_expiry          TEXT,                            -- 'YYYY-MM-DD' (last day of access) or NULL
  cv_credits         INTEGER CHECK (cv_credits IS NULL OR cv_credits BETWEEN 0 AND 100000),
  ad_access          INTEGER CHECK (ad_access IS NULL OR ad_access IN (0, 1)),
  ad_expiry          TEXT,
  feature_score      INTEGER,
  pending            INTEGER CHECK (pending IS NULL OR pending IN (0, 1)),
  source             TEXT NOT NULL CHECK (source IN ('import','console')),  -- 'console' = staff adjusted: an import never overwrites it
  version            INTEGER NOT NULL DEFAULT 1,
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL
) STRICT;

-- Every spend and every staff adjustment. UNIQUE (employer_id, kind, ref): a job is charged once per kind, a CV view
-- once per candidate, an adjustment once per Idempotency-Key, so a retry never double-charges.
CREATE TABLE IF NOT EXISTS employer_entitlement_ledger (
  id          INTEGER PRIMARY KEY,
  employer_id TEXT NOT NULL,
  kind        TEXT NOT NULL CHECK (kind IN ('featured','premium','job_credit','cv_view','adjust')),
  ref         TEXT NOT NULL,                          -- job id | account id | idempotency key
  delta       INTEGER NOT NULL,
  actor       TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  UNIQUE (employer_id, kind, ref)
) STRICT;
CREATE INDEX IF NOT EXISTS employer_entitlement_ledger_emp ON employer_entitlement_ledger (employer_id, created_at);

CREATE TABLE IF NOT EXISTS employer_source_fields (
  employer_id TEXT NOT NULL,
  field       TEXT NOT NULL CHECK (length(field) BETWEEN 1 AND 64),   -- the Recruiters header, as exported
  value       TEXT NOT NULL CHECK (length(value) <= 20000),
  imported_at TEXT NOT NULL,
  PRIMARY KEY (employer_id, field)
) STRICT;

CREATE TABLE IF NOT EXISTS job_promotions (
  job_id        TEXT PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE,
  premium       INTEGER NOT NULL DEFAULT 0 CHECK (premium IN (0, 1)),
  feature_score INTEGER,
  hide_contact  INTEGER CHECK (hide_contact IS NULL OR hide_contact IN (0, 1)),
  source        TEXT NOT NULL CHECK (source IN ('import','console')),
  updated_at    TEXT NOT NULL
) STRICT;
