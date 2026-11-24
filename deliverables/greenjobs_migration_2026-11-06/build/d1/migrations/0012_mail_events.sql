-- Migration 0012 (2026-11-24): provider bounce + complaint events per mail stream (panel review 24 Nov, fix 11).
-- Run AFTER schema.sql and 0001..0011:  npx wrangler@4 d1 execute greenjobs --file=migrations/0012_mail_events.sql
-- Written by platform_worker/src/mail_events.js (POST /api/mail/events/{transactional|list}, signed webhooks): a hard
-- bounce or a complaint also writes mail_suppression (origin 'webhook'), which every send checks. Read by the list-mail
-- ramp (mail_events.js rampCap: yesterday's hard-bounce and complaint rates of the list stream).
-- Additive only: a new table. Idempotent: IF NOT EXISTS; a re-run is a no-op. schema.sql carries the same statements.
-- PII: email_hash = sha256('gj-list|' + lower(trim(email))) only; no address in clear.
CREATE TABLE IF NOT EXISTS mail_events (
  event_id    TEXT PRIMARY KEY,                          -- provider event id (svix-id) + '#' + recipient index
  stream      TEXT NOT NULL CHECK (stream IN ('transactional','list')),
  kind        TEXT NOT NULL CHECK (kind IN ('hard_bounce','soft_bounce','complaint')),
  email_hash  TEXT NOT NULL,
  day         TEXT NOT NULL,                             -- UTC day received (YYYY-MM-DD)
  created_at  TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS mail_events_day ON mail_events (stream, day, kind);
