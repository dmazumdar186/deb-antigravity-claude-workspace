-- GreenJobs D1 schema (Cloudflare D1 = SQLite). Written 2026-11-07.
-- Idempotent: every statement is IF NOT EXISTS; re-running the file is a no-op.
-- Changing a CHECK on an existing table needs a table rebuild, which IF NOT EXISTS cannot do: such changes ship
-- as d1/migrations/NNNN_*.sql (each idempotent, run once per DB created before it, after this file).
--   0001_apply_mode_consent_alerts.sql (2026-11-20) jobs.apply_mode -> email|link; candidates.strategies_consent;
--                                      import_batches.report_type + 'alerts'
--   0002_job_facets.sql (2026-11-20)    job_facets: canonical sectors/regions/type/workplace/contract/... per job, set at
--                                      write time from taxonomy.json (console, classifier, feed); read by the Worker-rendered
--                                      job pages and /api/stats. The ONE facet table (0003 no longer defines its own).
--   0003_classifier_feed_review_employers.sql (2026-11-20) new tables job_review, job_links, employer_accounts,
--                                      taxonomy_terms (statements: upserts_0003.sql)
--   0004_job_alerts_newsletter.sql (2026-11-20) alert_meta, newsletter_* (listmail)
--   0005_job_flags_featured.sql (2026-11-21) job_flags: the featured flag per job (GAP 7); also below, so a fresh DB has it
--   0006_accounts.sql (2026-11-21)      accounts + sign-in (also below)
--   0007_profile_entitlements.sql (2026-11-21) account profile fields, employer entitlements + ledger, job promotions (also below)
--   0008_legacy_auth_suppression.sql (2026-11-22) legacy password sign-in, imported suppression, imported alert consent (also below)
--   0009_job_history_applications.sql (2026-11-22) verbatim source rows, job meta + history, application files /
--                                      answers / account links (also below; statements: upserts_0009.sql)
--   0011_employer_profiles.sql (2026-11-22) employer_profiles: company profile text for the public profile page (E15; also below)
--   0012_mail_events.sql (2026-11-24) mail_events: provider bounces + complaints per mail stream (fix 11; also below)
--   0014_self_registration.sql (2026-12-03) account_signups, account_registrations, employer_registrations: self-registration
--                                      of candidates and companies (B5; also below)
--   0015_staff_idp.sql (2026-12-04) staff_idp_flows: staff sign-in fallback IdP (hashes only; down file in ../migrations_down/)
--   0023_daily_counts.sql (2027-01-02)  daily_counts: daily view / click totals per job and advert (also below)
-- Apply:  npx wrangler@4 d1 execute greenjobs --file=schema.sql   (local: add --local)
--
-- Stable IDs (the upsert key for every table):
--   imported rows : '{site}:strat:{strategies_id}'   e.g. 'ie:strat:11501460'
--   console rows  : '{site}:gj:{uuid v4}'            generated once by the Worker
--   feed rows     : '{site}:{feed}:{feed_ref}'       phase 2 (broadbean|idibu|logicmelon)
-- site is 'ie' (greenjobs.ie) or 'uk' (greenjobs.co.uk). A Strategies id is only unique per site.
-- Timestamps are ISO-8601 UTC text ('2026-12-03T09:00:00Z'). Emails are stored lower-cased + trimmed.
-- No passwords are stored: staff auth is Cloudflare Access; candidate/employer log-ins are phase 2.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS employers (
  id             TEXT PRIMARY KEY,
  site           TEXT NOT NULL CHECK (site IN ('ie','uk')),
  source         TEXT NOT NULL CHECK (source IN ('strategies','console','feed')),
  source_id      TEXT,
  name           TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  name_norm      TEXT NOT NULL,                       -- lower, punctuation/"ltd|limited|plc" stripped
  contact_name   TEXT,
  contact_email  TEXT,
  phone          TEXT,
  website        TEXT,
  logo_key       TEXT,                                -- R2 key, never a filesystem path
  last_active_at TEXT,
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  UNIQUE (site, source, source_id)
) STRICT;
CREATE INDEX IF NOT EXISTS employers_name_norm ON employers (site, name_norm);

CREATE TABLE IF NOT EXISTS jobs (
  id             TEXT PRIMARY KEY,
  site           TEXT NOT NULL CHECK (site IN ('ie','uk')),
  source         TEXT NOT NULL CHECK (source IN ('strategies','console','feed')),
  source_id      TEXT,
  employer_id    TEXT REFERENCES employers (id),
  title          TEXT NOT NULL CHECK (length(title) BETWEEN 3 AND 160),
  location       TEXT NOT NULL CHECK (length(location) BETWEEN 1 AND 120),
  region         TEXT,
  job_type       TEXT,                                -- Permanent | Contract | Temporary | Home Based ...
  sal_min        INTEGER CHECK (sal_min IS NULL OR sal_min >= 0),
  sal_max        INTEGER CHECK (sal_max IS NULL OR sal_max >= 0),
  currency       TEXT CHECK (currency IS NULL OR currency IN ('EUR','GBP')),
  period         TEXT CHECK (period IS NULL OR period IN ('year','day','hour','month')),
  sal_text       TEXT,
  sectors_json   TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(sectors_json)),
  summary        TEXT,
  description    TEXT NOT NULL CHECK (length(description) BETWEEN 20 AND 20000), -- plain text / limited markdown, escaped on render
  -- Per-job apply mode (client answer Q8, 10-11 Nov: per client, an email or an ATS link).
  --   email : on-site form; routed to apply_email, or the APPLY_ROUTING default when apply_email is NULL
  --   link  : external ATS; apply_url required, /api/apply answers 409, apply_email never stored
  apply_mode     TEXT NOT NULL DEFAULT 'email' CHECK (apply_mode IN ('email','link')),
  apply_email    TEXT CHECK (apply_email IS NULL OR (length(apply_email) BETWEEN 3 AND 254
                   AND apply_email LIKE '%_@_%' AND apply_email = lower(trim(apply_email)))),  -- never public
  apply_url      TEXT CHECK (apply_url IS NULL OR (apply_url LIKE 'https://%' AND length(apply_url) <= 2000)),
  status         TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','live','closed')),
  posted_at      TEXT,
  closing_at     TEXT,
  closed_at      TEXT,
  created_by     TEXT NOT NULL,                       -- staff email from Cloudflare Access, or 'import'
  version        INTEGER NOT NULL DEFAULT 1,          -- optimistic lock for console edits
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL,
  CHECK (sal_min IS NULL OR sal_max IS NULL OR sal_min <= sal_max),
  CHECK ((apply_mode = 'link' AND apply_url IS NOT NULL AND apply_email IS NULL)
      OR (apply_mode = 'email' AND apply_url IS NULL)),                -- exactly one target per mode
  UNIQUE (site, source, source_id)
) STRICT;
CREATE INDEX IF NOT EXISTS jobs_live ON jobs (site, status, closing_at);
CREATE INDEX IF NOT EXISTS jobs_employer_status ON jobs (employer_id, status);
CREATE INDEX IF NOT EXISTS jobs_site_updated ON jobs (site, updated_at DESC, id); -- 0016_admin_jobs_index.sql (2026-12-06): admin jobs list order, no full sort

CREATE TABLE IF NOT EXISTS candidates (
  id                TEXT PRIMARY KEY,
  site              TEXT NOT NULL CHECK (site IN ('ie','uk')),
  source            TEXT NOT NULL CHECK (source IN ('strategies','apply','phase2')),
  source_id         TEXT,
  email_norm        TEXT NOT NULL,
  first_name        TEXT,
  last_name         TEXT,
  phone             TEXT,
  location          TEXT,
  headline          TEXT,                             -- from the Strategies "profiles" report
  sectors_json      TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(sectors_json)),
  cv_key            TEXT,                             -- R2 key; CV files are not in the CSV exports
  consent_marketing INTEGER NOT NULL DEFAULT 0 CHECK (consent_marketing IN (0,1)),
  consent_at        TEXT,
  registered_at     TEXT,
  last_active_at    TEXT,                             -- retention filter reads this
  strategies_consent INTEGER CHECK (strategies_consent IS NULL OR strategies_consent IN (0,1)), -- Strategies 'Consent' (1/0/unknown); 0 = never email
  created_at        TEXT NOT NULL,
  updated_at        TEXT NOT NULL,
  UNIQUE (site, email_norm)
) STRICT;

CREATE TABLE IF NOT EXISTS applications (
  id               TEXT PRIMARY KEY,
  site             TEXT NOT NULL CHECK (site IN ('ie','uk')),
  source           TEXT NOT NULL CHECK (source IN ('strategies','apply')),
  source_id        TEXT,
  job_id           TEXT NOT NULL REFERENCES jobs (id),
  candidate_id     TEXT REFERENCES candidates (id),
  applicant_name   TEXT NOT NULL CHECK (length(applicant_name) BETWEEN 1 AND 120),
  applicant_email  TEXT NOT NULL,
  phone            TEXT,
  cover_note       TEXT CHECK (cover_note IS NULL OR length(cover_note) <= 5000),
  cv_key           TEXT,
  routed_to        TEXT,                              -- inbox address chosen by the routing rule
  delivery_status  TEXT NOT NULL DEFAULT 'pending' CHECK (delivery_status IN ('pending','dry_run','sent','failed','imported')),
  dedupe_key       TEXT NOT NULL UNIQUE,              -- sha256(site|job_id|applicant_email): one application per person per job
  submitted_at     TEXT NOT NULL,
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL,
  UNIQUE (site, source, source_id)
) STRICT;
CREATE INDEX IF NOT EXISTS applications_job ON applications (job_id, submitted_at);

CREATE TABLE IF NOT EXISTS alert_subscriptions (
  id                 TEXT PRIMARY KEY,
  site               TEXT NOT NULL CHECK (site IN ('ie','uk')),
  email_norm         TEXT NOT NULL,
  query_json         TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(query_json)),
  query_hash         TEXT NOT NULL,                   -- sha256 of canonical query_json
  frequency          TEXT NOT NULL DEFAULT 'weekly' CHECK (frequency IN ('daily','weekly')),
  status             TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','active','unsubscribed')),
  confirm_token_hash TEXT,                            -- only hashes of tokens are stored
  unsub_token_hash   TEXT,
  last_sent_at       TEXT,
  consent_at         TEXT,
  created_at         TEXT NOT NULL,
  updated_at         TEXT NOT NULL,
  UNIQUE (site, email_norm, query_hash)
) STRICT;

CREATE TABLE IF NOT EXISTS audit_log (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  at          TEXT NOT NULL,
  actor       TEXT NOT NULL,                          -- staff email, 'public', 'import'
  action      TEXT NOT NULL,                          -- job.create | job.update | job.close | application.create | import.batch ...
  entity      TEXT NOT NULL,
  entity_id   TEXT NOT NULL,
  request_id  TEXT NOT NULL,                          -- Idempotency-Key or cf-ray; replay = no new row
  detail_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(detail_json)), -- never PII values, only field names
  UNIQUE (request_id, action, entity_id)
) STRICT;

-- Skip-if-done marker for CSV import batches: a file whose sha256 is here is not imported again.
CREATE TABLE IF NOT EXISTS import_batches (
  sha256       TEXT PRIMARY KEY,
  site         TEXT NOT NULL CHECK (site IN ('ie','uk')),
  report_type  TEXT NOT NULL CHECK (report_type IN ('recruiters','candidates','profiles','jobs','applications','alerts')),
  rows_in      INTEGER NOT NULL,
  rows_kept    INTEGER NOT NULL,
  imported_at  TEXT NOT NULL
) STRICT;

-- Featured adverts (GAP 7, migration 0005_job_flags_featured.sql holds the same statement for an existing DB).
CREATE TABLE IF NOT EXISTS job_flags (
  job_id     TEXT PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE,
  featured   INTEGER NOT NULL DEFAULT 0 CHECK (featured IN (0, 1)),
  source     TEXT NOT NULL CHECK (source IN ('import','console')),
  updated_at TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS job_flags_featured ON job_flags (featured);

-- Accounts (operator ruling 2026-11-21; migration 0006_accounts.sql holds the same statements for an existing DB).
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

-- Edition of each stored CV (0018_account_cv_sites.sql, 2026-12-10). No row = site unknown.
CREATE TABLE IF NOT EXISTS account_cv_sites (
  account_id TEXT NOT NULL,
  version    INTEGER NOT NULL CHECK (version >= 1),
  site       TEXT NOT NULL CHECK (site IN ('ie','uk')),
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

-- Profile fields, employer entitlements, job promotions (migration 0007_profile_entitlements.sql holds the same statements for an existing DB).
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

-- Legacy password sign-in, imported suppression, imported alert consent (migration 0008_legacy_auth_suppression.sql holds the same statements for an existing DB).
CREATE TABLE IF NOT EXISTS account_passwords (
  account_id  TEXT NOT NULL,
  cred_id     TEXT NOT NULL,                       -- 'gj' (the modern re-hash) | '{site}:{kind}:{source_id}' (imported)
  scheme      TEXT NOT NULL CHECK (scheme IN ('gj-pbkdf2-sha256','md5','sha1','sha256','md5-salt-pre','md5-salt-post',
                'sha1-salt-pre','sha1-salt-post','sha256-salt-pre','sha256-salt-post','bcrypt','pbkdf2-sha1',
                'pbkdf2-sha256','pbkdf2-sha512')),
  hash        TEXT NOT NULL CHECK (length(hash) BETWEEN 8 AND 512),
  salt        TEXT CHECK (salt IS NULL OR length(salt) <= 512),
  iterations  INTEGER CHECK (iterations IS NULL OR iterations BETWEEN 1 AND 10000000),
  origin      TEXT NOT NULL CHECK (origin IN ('import','rehash')),
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL,
  PRIMARY KEY (account_id, cred_id)
) STRICT;

CREATE TABLE IF NOT EXISTS account_login_names (
  site        TEXT NOT NULL CHECK (site IN ('ie','uk')),  -- usernames are per board (clientLogin.asp on each site)
  login_norm  TEXT NOT NULL CHECK (length(login_norm) BETWEEN 1 AND 254 AND login_norm = lower(trim(login_norm))),
  account_id  TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  PRIMARY KEY (site, login_norm)
) STRICT;
CREATE INDEX IF NOT EXISTS account_login_names_account ON account_login_names (account_id);

CREATE TABLE IF NOT EXISTS account_password_failures (
  ident_hash   TEXT PRIMARY KEY,                    -- sha256('gj-pw|' + lower(trim(typed identifier))): known or not
  failures     INTEGER NOT NULL DEFAULT 0,
  window_start TEXT NOT NULL,
  updated_at   TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS mail_suppression (
  site        TEXT NOT NULL CHECK (site IN ('ie','uk','all')),     -- 'all' = both boards (bounces, complaints)
  email_hash  TEXT NOT NULL,                                       -- sha256('gj-list|' + lower(trim(email)))
  scope       TEXT NOT NULL CHECK (scope IN ('all','list','alerts','newsletter')),
                                   -- all: every mail (hard bounce); list: every list mail; alerts | newsletter: that list
  reason      TEXT NOT NULL CHECK (reason IN ('unsubscribe','hard_bounce','complaint')),
  origin      TEXT NOT NULL CHECK (origin IN ('import','webhook','staff')),
  source_at   TEXT,                                                -- the export's date, when given
  created_at  TEXT NOT NULL,
  PRIMARY KEY (site, email_hash, scope)
) STRICT;
CREATE INDEX IF NOT EXISTS mail_suppression_hash ON mail_suppression (email_hash);

CREATE TABLE IF NOT EXISTS alert_import_consent (
  sub_id      TEXT PRIMARY KEY,                    -- alert_subscriptions.id
  verdict     TEXT NOT NULL CHECK (verdict IN ('recorded','none','refused')),
  mail_ok     INTEGER NOT NULL CHECK (mail_ok IN (0, 1)),   -- 1: a pending row may get one confirm mail
  created_at  TEXT NOT NULL
) STRICT;

-- Every job, every application, their history and files (migration 0009_job_history_applications.sql holds the same
-- statements for an existing DB; read it for the column notes).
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

-- Automatic-closure marker (migration 0022): a feed job closed because a FULL feed no longer listed it. Only these reopen.
CREATE TABLE IF NOT EXISTS job_auto_closures (
  job_id     TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
  site       TEXT NOT NULL CHECK (site IN ('ie','uk')),
  closed_at  TEXT NOT NULL,
  updated_at TEXT NOT NULL
) STRICT;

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

-- Company profile text per employer (E15, migration 0011_employer_profiles.sql holds the same statement for an existing DB).
CREATE TABLE IF NOT EXISTS employer_profiles (
  employer_id  TEXT PRIMARY KEY REFERENCES employers (id) ON DELETE CASCADE,
  profile_text TEXT NOT NULL CHECK (length(profile_text) BETWEEN 1 AND 20000),
  source       TEXT NOT NULL CHECK (source IN ('import','console')),
  updated_at   TEXT NOT NULL
) STRICT;

-- Provider bounce + complaint events per mail stream (migration 0012_mail_events.sql holds the same statements).
CREATE TABLE IF NOT EXISTS mail_events (
  event_id    TEXT PRIMARY KEY,
  stream      TEXT NOT NULL CHECK (stream IN ('transactional','list')),
  kind        TEXT NOT NULL CHECK (kind IN ('hard_bounce','soft_bounce','complaint')),
  email_hash  TEXT NOT NULL,
  day         TEXT NOT NULL,
  created_at  TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS mail_events_day ON mail_events (stream, day, kind);

-- Self-registration (migration 0014_self_registration.sql holds the same statements; comments there).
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

-- 0015 (migrations/0015_staff_idp.sql): staff sign-in fallback IdP attempts, hashes only.
CREATE TABLE IF NOT EXISTS staff_idp_flows (
  id_hash TEXT PRIMARY KEY,
  email TEXT,
  code_hash TEXT,
  client_id TEXT NOT NULL,
  redirect_uri TEXT NOT NULL,
  state TEXT NOT NULL,
  nonce TEXT,
  code_challenge TEXT,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'verified', 'redeemed', 'burned')),
  auth_code_hash TEXT,
  auth_expires_at TEXT
);
CREATE INDEX IF NOT EXISTS staff_idp_flows_auth ON staff_idp_flows (auth_code_hash);
CREATE INDEX IF NOT EXISTS staff_idp_flows_expires ON staff_idp_flows (expires_at);

-- 0023 (migrations/0023_daily_counts.sql): daily view and click totals per job and per advert, no visitor data.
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
