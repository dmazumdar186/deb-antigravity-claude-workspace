-- Migration 0014 (2026-12-03): self-registration on the boards (operator 3 Dec: the old Strategies sites let new
-- candidates and new companies register; the new boards must too).
-- Run AFTER schema.sql and 0001..0013. Additive only: three new tables, nothing is rebuilt, no row is changed.
-- Idempotent: IF NOT EXISTS; a re-run is a no-op. schema.sql carries the same statements for a fresh database.
-- Writer: the Worker (src/accounts/register.js). PII: account_signups.payload_json holds what the person typed
-- (name, company details) until the link is used or expires (then it is cleared); no token is stored in clear.
--   account_signups        one-time "finish creating your account" links (15 minutes, single use, sha256 only), the
--                          registration twin of account_login_tokens (whose purpose CHECK cannot take a new value
--                          without a table rebuild)
--   account_registrations  one row per self-registered account: site of origin, kind, the job alerts / newsletter
--                          consent (0/1) with its timestamp, the privacy-notice acknowledgement timestamp
--   employer_registrations one row per employer row a company registration created (site 'both' = two rows); staff
--                          approve or reject it (Pending companies, /admin/accounts). Posting is blocked while
--                          pending (employer_entitlements.pending = 1) and after a rejection (employer_accounts
--                          status 'disabled'), server-side in routes/employer.js authenticateEmployer().

CREATE TABLE IF NOT EXISTS account_signups (
  token_hash   TEXT PRIMARY KEY,                       -- sha256(token)
  email_hash   TEXT NOT NULL,                          -- sha256('gj-acct|' + email): per-address throttle (shared with sign-in)
  kind         TEXT NOT NULL CHECK (kind IN ('candidate','employer')),
  site         TEXT NOT NULL CHECK (site IN ('ie','uk')),
  payload_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(payload_json) AND length(payload_json) <= 4000),
  expires_at   TEXT NOT NULL,
  used_at      TEXT,
  created_at   TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS account_signups_email ON account_signups (email_hash, created_at);

CREATE TABLE IF NOT EXISTS account_registrations (
  account_id       TEXT PRIMARY KEY,
  site             TEXT NOT NULL CHECK (site IN ('ie','uk')),      -- site of origin
  kind             TEXT NOT NULL CHECK (kind IN ('candidate','employer')),
  marketing_consent INTEGER NOT NULL CHECK (marketing_consent IN (0, 1)),  -- job alerts / newsletter, OFF by default
  consent_at       TEXT NOT NULL,                                 -- when the choice above was recorded (verify time)
  privacy_ack_at   TEXT NOT NULL,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS employer_registrations (
  employer_id   TEXT PRIMARY KEY,                      -- employers.id ('{site}:gj:{uuid}', source 'console')
  site          TEXT NOT NULL CHECK (site IN ('ie','uk')),
  account_id    TEXT NOT NULL,
  email_norm    TEXT NOT NULL,
  company_name  TEXT NOT NULL CHECK (length(company_name) BETWEEN 2 AND 200),
  contact_name  TEXT NOT NULL CHECK (length(contact_name) BETWEEN 1 AND 120),
  phone         TEXT NOT NULL CHECK (length(phone) <= 40),
  website       TEXT CHECK (website IS NULL OR length(website) <= 200),
  sites_requested TEXT NOT NULL CHECK (sites_requested IN ('ie','uk','both')),
  status        TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
  decided_by    TEXT,
  decided_at    TEXT,
  created_at    TEXT NOT NULL,
  updated_at    TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS employer_registrations_status ON employer_registrations (site, status, created_at);
CREATE INDEX IF NOT EXISTS employer_registrations_account ON employer_registrations (account_id);
