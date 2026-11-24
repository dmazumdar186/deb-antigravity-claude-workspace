-- AFV fix round 1: consent, outcomes, session dedupe, alert failures, rate log, per-minute counters, ops state.
-- Apply with `wrangler d1 migrations apply afv-enquiries` (local or --remote). Wrangler records applied migrations
-- in d1_migrations and never re-runs one, so re-applying is a no-op; new tables/indexes also use IF NOT EXISTS.
ALTER TABLE enquiries ADD COLUMN session_key TEXT;
ALTER TABLE enquiries ADD COLUMN dedupe_key TEXT;
ALTER TABLE enquiries ADD COLUMN followup_consent INTEGER NOT NULL DEFAULT 0;
ALTER TABLE enquiries ADD COLUMN followup_consent_version TEXT;
ALTER TABLE enquiries ADD COLUMN followup_consent_at TEXT;
ALTER TABLE enquiries ADD COLUMN priority INTEGER NOT NULL DEFAULT 0;
ALTER TABLE enquiries ADD COLUMN contacted_at TEXT;
ALTER TABLE enquiries ADD COLUMN outcome TEXT;          -- e.g. no_answer | not_interested | offer_made | referred_free_advice | completed | spam
ALTER TABLE enquiries ADD COLUMN outcome_at TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_enq_dedupe ON enquiries (dedupe_key);
CREATE INDEX IF NOT EXISTS idx_enq_created ON enquiries (created_at);

ALTER TABLE callbacks ADD COLUMN changes INTEGER NOT NULL DEFAULT 1;
ALTER TABLE callbacks ADD COLUMN alert_emails INTEGER NOT NULL DEFAULT 1;  -- existing rows already had their one email
ALTER TABLE callbacks ADD COLUMN updated_at TEXT;

ALTER TABLE events ADD COLUMN source TEXT;
CREATE INDEX IF NOT EXISTS idx_events_ts ON events (ts);

CREATE TABLE IF NOT EXISTS event_counts (
  minute TEXT NOT NULL,            -- YYYY-MM-DDTHH:MM (UTC)
  name TEXT NOT NULL,              -- page_view | form_start
  page TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT '', -- utm_source or referrer host
  n INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (minute, name, page, source)
);
CREATE TABLE IF NOT EXISTS failed_alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  enquiry_id INTEGER,
  kind TEXT NOT NULL,              -- enquiry | callback
  channel TEXT NOT NULL,           -- telegram | email
  error TEXT,
  ts TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_failed_ts ON failed_alerts (ts);
CREATE TABLE IF NOT EXISTS rate_log (
  key TEXT NOT NULL,
  ts TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_rate ON rate_log (key, ts);
CREATE TABLE IF NOT EXISTS ops_state (
  key TEXT PRIMARY KEY,
  value TEXT,
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
