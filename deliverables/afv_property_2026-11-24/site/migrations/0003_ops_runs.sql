-- afv-ops runs on ONE cron (*/15) and dispatches by UTC time; this marker table makes the daily and weekly jobs
-- run at most once per period. Idempotent: IF NOT EXISTS, and wrangler never re-applies a recorded migration.
CREATE TABLE IF NOT EXISTS ops_runs (
  job TEXT NOT NULL,        -- daily | weekly
  period TEXT NOT NULL,     -- YYYY-MM-DD (daily) or the Monday's date (weekly)
  ran_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  PRIMARY KEY (job, period)
);
