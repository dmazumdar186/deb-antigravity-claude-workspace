-- AFV Property Services enquiry store (Cloudflare D1, SQLite). Idempotent: safe to re-run.
CREATE TABLE IF NOT EXISTS enquiries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  page TEXT NOT NULL,
  category TEXT NOT NULL,
  name TEXT NOT NULL,
  email TEXT NOT NULL,
  message TEXT,
  utm_source TEXT,
  utm_medium TEXT,
  utm_campaign TEXT,
  referrer TEXT,
  ip_hash TEXT,
  status TEXT NOT NULL DEFAULT 'new'
);
CREATE INDEX IF NOT EXISTS idx_enq_email_page ON enquiries (email, page, created_at);
CREATE INDEX IF NOT EXISTS idx_enq_ip ON enquiries (ip_hash, created_at);
CREATE TABLE IF NOT EXISTS callbacks (
  enquiry_id INTEGER PRIMARY KEY REFERENCES enquiries(id),
  phone TEXT NOT NULL,
  best_time TEXT,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS events (
  name TEXT NOT NULL,
  page TEXT,
  ts TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_events ON events (name, ts);
