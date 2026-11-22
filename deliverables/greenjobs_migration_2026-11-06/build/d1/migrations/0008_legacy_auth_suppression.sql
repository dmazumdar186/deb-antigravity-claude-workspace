-- Migration 0008 (2026-11-22): legacy password sign-in, the imported suppression list, imported alert consent
-- (operator rulings: no one loses access; customers see no change except the UI; zero data loss).
--   1. account_passwords: the Strategies password hash of each account holder (scheme set by config once Strategies
--      states it) and, after the first good sign-in, its PBKDF2-SHA256 re-hash (src/accounts/passwords.js). An account
--      with no row signs in by email link only (src/accounts/core.js, unchanged).
--   2. account_login_names: Strategies recruiter usernames (clientLogin.asp signs in by username) -> the account.
--   3. account_password_failures: failed password attempts per sha256(identifier), durable lockout window.
--   4. mail_suppression: unsubscribes, bounces and complaints imported from the Strategies export (accounts_import.py
--      --suppression-csv). Honoured by every list mail (listmail/core.js sendListMail) and, for scope 'all', by every
--      mail the Worker sends (mail.js deliver). list_suppression (0004) stays as the Worker's own record.
--   5. alert_import_consent: per imported Jobs By Email row, whether Strategies recorded consent. Consent recorded:
--      the row is imported 'active' (no re-confirmation). Not recorded: 'pending' and one confirm mail (mail_ok = 1)
--      unless Consent = 0 was exported (mail_ok = 0: confirm in the account only).
-- Run AFTER schema.sql and 0001..0007. Additive only: new tables, nothing is rebuilt. Idempotent: IF NOT EXISTS; a
-- re-run is a no-op. schema.sql carries the same statements for a fresh database.
-- PII: no password, hash input or address in clear in any log; mail_suppression holds sha256('gj-list|' + email) only.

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
