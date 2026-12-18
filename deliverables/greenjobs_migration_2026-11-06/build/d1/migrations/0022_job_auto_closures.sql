-- 0022: automatic-closure marker. One row per feed job that the feed closed because it was absent from an
-- authoritative FULL feed. Only these rows may reopen (feed reopen rule, sql_0003.js). A manual closure never has a row.
-- Additive: a new table, no data change. Down: migrations_down/0022_job_auto_closures.down.sql
CREATE TABLE IF NOT EXISTS job_auto_closures (
  job_id     TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
  site       TEXT NOT NULL CHECK (site IN ('ie','uk')),
  closed_at  TEXT NOT NULL,
  updated_at TEXT NOT NULL
) STRICT;
