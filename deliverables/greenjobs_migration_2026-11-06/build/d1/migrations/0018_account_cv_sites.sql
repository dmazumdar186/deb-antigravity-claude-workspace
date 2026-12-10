-- 0018: which edition each stored CV came from (P0 10 Dec 2026: UK/IE CVs of one account were shown as one).
-- Additive and idempotent (CREATE ... IF NOT EXISTS): no change to the 90,910-row account_cvs table, safe to re-run.
-- A row per (account_id, version) with site 'ie'|'uk'. A CV with no row has an unknown site (shown without a tag).
-- Backfill of the imported rows comes from the Strategies link run (file -> candidate -> account_sources.site); not done here.
-- Down: ../migrations_down/0018_account_cv_sites.down.sql
CREATE TABLE IF NOT EXISTS account_cv_sites (
  account_id TEXT NOT NULL,
  version    INTEGER NOT NULL CHECK (version >= 1),
  site       TEXT NOT NULL CHECK (site IN ('ie','uk')),
  PRIMARY KEY (account_id, version)
) STRICT;
