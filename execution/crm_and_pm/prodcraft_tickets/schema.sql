-- Prodcraft Tickets: D1 schema. Idempotent (IF NOT EXISTS); safe to re-run.
CREATE TABLE IF NOT EXISTS tenants (
  id INTEGER PRIMARY KEY,
  slug TEXT NOT NULL UNIQUE,          -- used in the client's link: /c/<slug>
  name TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- role 'staff' = Prodcraft (tenant_id NULL, sees every client); role 'client' = one tenant only.
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  tenant_id INTEGER REFERENCES tenants(id),
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('staff','client')),
  pw_hash TEXT NOT NULL,
  pw_salt TEXT NOT NULL,
  must_change_pw INTEGER NOT NULL DEFAULT 1,
  disabled INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  CHECK ((role = 'staff' AND tenant_id IS NULL) OR (role = 'client' AND tenant_id IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS login_failures (
  email TEXT NOT NULL,
  at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_login_failures ON login_failures(email, at);

CREATE TABLE IF NOT EXISTS tickets (
  id INTEGER PRIMARY KEY,
  tenant_id INTEGER NOT NULL REFERENCES tenants(id),
  number INTEGER NOT NULL,            -- per-client number shown as GJ-12
  type TEXT NOT NULL CHECK (type IN ('bug','defect','suggestion','feedback')),
  title TEXT NOT NULL,
  severity TEXT NOT NULL CHECK (severity IN ('S1','S2','S3','S4')),
  priority TEXT NOT NULL CHECK (priority IN ('P0','P1','P2','P3')),
  status TEXT NOT NULL DEFAULT 'new',
  impact TEXT NOT NULL,
  affected TEXT NOT NULL,
  workaround TEXT NOT NULL,
  steps TEXT NOT NULL,
  expected TEXT NOT NULL,
  actual TEXT NOT NULL,
  acceptance TEXT NOT NULL,
  page_url TEXT NOT NULL DEFAULT '',
  gates TEXT NOT NULL DEFAULT '{}',   -- JSON: resolution gate -> 1
  reporter_id INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  first_response_at TEXT,
  resolved_at TEXT,
  closed_at TEXT,
  internal INTEGER NOT NULL DEFAULT 0, -- 1 = staff-only; client sessions never see it (migrations/0001)
  external_key TEXT,                   -- stable import key, e.g. tracker row G65
  staff_notes TEXT NOT NULL DEFAULT '',   -- staff-only layer; stripped from client sessions
  owner TEXT NOT NULL DEFAULT '',         -- client-visible progress layer
  due_date TEXT NOT NULL DEFAULT '',
  progress_note TEXT NOT NULL DEFAULT '',
  UNIQUE (tenant_id, number)
);
CREATE INDEX IF NOT EXISTS idx_tickets_tenant ON tickets(tenant_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tickets_external ON tickets(tenant_id, external_key);

CREATE TABLE IF NOT EXISTS comments (
  id INTEGER PRIMARY KEY,
  ticket_id INTEGER NOT NULL REFERENCES tickets(id),
  user_id INTEGER REFERENCES users(id),
  kind TEXT NOT NULL DEFAULT 'comment' CHECK (kind IN ('comment','event')),
  body TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_comments_ticket ON comments(ticket_id);

-- Attachments (screenshots, videos, logs). Stored in D1 as 1 MiB chunks because R2 is not enabled
-- on the account. status: uploading -> ready (or deleted; abandoned uploads are purged after a day).
CREATE TABLE IF NOT EXISTS attachments (
  id INTEGER PRIMARY KEY,
  ticket_id INTEGER NOT NULL REFERENCES tickets(id),
  user_id INTEGER NOT NULL REFERENCES users(id),
  name TEXT NOT NULL,
  mime TEXT NOT NULL,
  size INTEGER NOT NULL,
  chunks INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'uploading' CHECK (status IN ('uploading','ready','deleted')),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_attachments_ticket ON attachments(ticket_id, status);
CREATE TABLE IF NOT EXISTS attachment_chunks (
  attachment_id INTEGER NOT NULL REFERENCES attachments(id),
  idx INTEGER NOT NULL,
  data BLOB NOT NULL,
  PRIMARY KEY (attachment_id, idx)
);
