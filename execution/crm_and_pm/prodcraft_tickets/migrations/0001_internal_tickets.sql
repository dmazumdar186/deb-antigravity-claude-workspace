-- 2026-12-07: two-layer tickets + stable external key for imports (tracker_to_tickets.py).
-- Run once on an existing DB: npx wrangler d1 execute prodcraft-tickets --remote --file migrations/0001_internal_tickets.sql -y
-- internal = 1: whole ticket never returned to a client session (worker.js scope()); staff see everything.
-- staff_notes: staff-only layer on any ticket; worker.js loadTicket() strips it for client sessions.
-- owner / due_date / progress_note: client-visible progress layer.
-- Internal tickets use negative numbers so the client's visible numbering (GRE-1, GRE-2, ...) has no gaps.
ALTER TABLE tickets ADD COLUMN internal INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tickets ADD COLUMN external_key TEXT;
ALTER TABLE tickets ADD COLUMN staff_notes TEXT NOT NULL DEFAULT '';
ALTER TABLE tickets ADD COLUMN owner TEXT NOT NULL DEFAULT '';
ALTER TABLE tickets ADD COLUMN due_date TEXT NOT NULL DEFAULT '';
ALTER TABLE tickets ADD COLUMN progress_note TEXT NOT NULL DEFAULT '';
CREATE UNIQUE INDEX IF NOT EXISTS idx_tickets_external ON tickets(tenant_id, external_key);
