-- Migration 0006 (2026-11-21): candidate + employer ACCOUNTS on the new boards (operator ruling 21 Nov: nobody loses
-- access to their account at the switch on 3 Dec).
-- Run AFTER schema.sql and 0001..0005 (wrangler d1 migrations apply tracks it). Additive only: new tables, nothing is
-- rebuilt, so 0001's table rebuilds never touch these rows. Idempotent: IF NOT EXISTS; a re-run is a no-op. schema.sql
-- carries the same statements for a fresh database.
-- Writers: strategies_import.py --report accounts (accounts_import.py: every candidate and employer account holder of the
-- Strategies export) and the Worker (src/accounts/: email-link sign-in, account pages, staff recovery).
-- Reader of record for the release gate: execution/.../greenjobs_redesign/reconcile_accounts.py.
-- PII: accounts holds the account holder's own email + profile (they hold an account); no token, session or CSRF value
-- is ever stored in clear (sha256 only); audit_log rows name ids and field names only.

-- One login identity per email address, across both boards (an IE and a UK registration with one email = one account).
CREATE TABLE IF NOT EXISTS accounts (
  id              TEXT PRIMARY KEY,                    -- 'acct:' + 24 hex (derived from the first identity, stable on re-import)
  email_norm      TEXT UNIQUE CHECK (email_norm IS NULL OR (length(email_norm) BETWEEN 3 AND 254 AND email_norm LIKE '%_@_%'
                                     AND email_norm = lower(trim(email_norm)))),  -- NULL = absent/invalid in the export
  status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','needs_recovery','deleted')),
  recovery_reason TEXT CHECK (recovery_reason IS NULL OR recovery_reason IN ('email_absent','email_invalid','email_conflict','email_dead')),
  first_name      TEXT CHECK (first_name IS NULL OR length(first_name) <= 60),
  last_name       TEXT CHECK (last_name IS NULL OR length(last_name) <= 60),
  phone           TEXT CHECK (phone IS NULL OR length(phone) <= 40),
  location        TEXT CHECK (location IS NULL OR length(location) <= 120),
  headline        TEXT CHECK (headline IS NULL OR length(headline) <= 200),
  sectors_json    TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(sectors_json)),
  origin          TEXT NOT NULL DEFAULT 'import' CHECK (origin IN ('import','signup')),
  last_sign_in_at TEXT,
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL,
  deleted_at      TEXT
) STRICT;

-- Every Strategies identity that maps to an account (reconciliation key: site + kind + source_id).
CREATE TABLE IF NOT EXISTS account_sources (
  site              TEXT NOT NULL CHECK (site IN ('ie','uk')),
  kind              TEXT NOT NULL CHECK (kind IN ('candidate','employer')),
  source_id         TEXT NOT NULL,                     -- CandidatePK | ClientPK
  account_id        TEXT NOT NULL,
  employer_id       TEXT,                              -- kind employer: '{site}:strat:{ClientPK}'
  source_email_hash TEXT,                              -- sha256(lower(trim(export email))); never the address
  cv_filename       TEXT,                              -- Strategies CVName (a reference; the file comes separately)
  imported_at       TEXT NOT NULL,
  PRIMARY KEY (site, kind, source_id)
) STRICT;
CREATE INDEX IF NOT EXISTS account_sources_account ON account_sources (account_id);

-- Saved jobs (the old wish list, jobWishList.asp). job_id is a jobs.id; a closed or unknown job stays listed as closed.
CREATE TABLE IF NOT EXISTS account_saved_jobs (
  account_id TEXT NOT NULL,
  job_id     TEXT NOT NULL,
  origin     TEXT NOT NULL CHECK (origin IN ('import','account')),
  saved_at   TEXT NOT NULL,
  PRIMARY KEY (account_id, job_id)
) STRICT;

-- Stored CV, versioned by the application (R2 has no object versions): every upload is a new object + row; the
-- previous version is kept (status 'previous', at most ACCOUNT_CV_KEEP_VERSIONS) until replaced again or deleted.
CREATE TABLE IF NOT EXISTS account_cvs (
  account_id   TEXT NOT NULL,
  version      INTEGER NOT NULL CHECK (version >= 1),
  store_key    TEXT NOT NULL UNIQUE,                   -- 'accounts/{account_id}/cv/v{version}-{rand}.{ext}' (never the file name)
  sha256       TEXT NOT NULL CHECK (length(sha256) = 64),
  bytes        INTEGER NOT NULL CHECK (bytes > 0),
  ext          TEXT NOT NULL CHECK (ext IN ('pdf','doc','docx')),
  content_type TEXT NOT NULL,
  origin       TEXT NOT NULL CHECK (origin IN ('upload','import')),
  status       TEXT NOT NULL CHECK (status IN ('current','previous','deleted')),
  uploaded_at  TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  PRIMARY KEY (account_id, version)
) STRICT;

-- CV bytes on an environment without R2 (staging: R2 is not enabled on our account, code 10042). ACCOUNT_CV_STORE="d1"
-- only; production stores CVs in R2 (release.py check-config refuses "d1" there). Base64 text in <= 1 MB parts.
CREATE TABLE IF NOT EXISTS account_cv_blobs (
  store_key TEXT NOT NULL,
  part      INTEGER NOT NULL CHECK (part >= 0),
  data      TEXT NOT NULL,
  PRIMARY KEY (store_key, part)
) STRICT;

-- One-time sign-in links: 15 minutes, single use, only sha256(token) is stored. account_id NULL = an address with no
-- account (same work and same answer as a known one: no enumeration; nothing is mailed to it).
CREATE TABLE IF NOT EXISTS account_login_tokens (
  token_hash  TEXT PRIMARY KEY,
  email_hash  TEXT NOT NULL,                           -- sha256('gj-acct|' + email): per-address throttle, no address
  account_id  TEXT,
  purpose     TEXT NOT NULL CHECK (purpose IN ('sign_in','recover')),
  recovery_id TEXT,
  site        TEXT NOT NULL CHECK (site IN ('ie','uk')),
  expires_at  TEXT NOT NULL,
  used_at     TEXT,
  created_at  TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS account_login_tokens_email ON account_login_tokens (email_hash, created_at);

CREATE TABLE IF NOT EXISTS account_sessions (
  session_hash TEXT PRIMARY KEY,                       -- sha256(cookie value)
  account_id   TEXT NOT NULL,
  site         TEXT NOT NULL CHECK (site IN ('ie','uk')),
  created_at   TEXT NOT NULL,
  expires_at   TEXT NOT NULL,
  last_seen_at TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS account_sessions_account ON account_sessions (account_id);

-- Staff recovery tickets (dead or absent email, missing CV file ...). kind 'email' re-attaches the account to a new
-- address once its holder opens the link sent there (verified); the reconciliation gate counts a needs-staff-recovery
-- account as not missing only while such a ticket exists.
CREATE TABLE IF NOT EXISTS account_recoveries (
  id             TEXT PRIMARY KEY,                     -- 'rcv:' + uuid (derived from the Idempotency-Key)
  account_id     TEXT NOT NULL,
  kind           TEXT NOT NULL CHECK (kind IN ('email','cv','other')),
  ticket         TEXT NOT NULL CHECK (length(ticket) BETWEEN 3 AND 64),
  new_email_norm TEXT,
  status         TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','verified','cancelled')),
  requested_by   TEXT NOT NULL,                        -- staff email (Cloudflare Access)
  created_at     TEXT NOT NULL,
  verified_at    TEXT,
  updated_at     TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS account_recoveries_account ON account_recoveries (account_id);

-- Skip-if-done for the accounts import (import_batches' report_type CHECK predates accounts).
CREATE TABLE IF NOT EXISTS account_import_batches (
  sha256      TEXT PRIMARY KEY,
  site        TEXT NOT NULL CHECK (site IN ('ie','uk')),
  report      TEXT NOT NULL,
  rows_in     INTEGER NOT NULL,
  rows_kept   INTEGER NOT NULL,
  imported_at TEXT NOT NULL
) STRICT;
