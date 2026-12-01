-- 0013: indexes for the every-minute Worker cron (go-live audit 1 Dec 2026, M-scan + LOW audit_log scan).
-- Idempotent (IF NOT EXISTS), additive only: no table rebuild, no data change; safe to re-run.
--   applications_delivery: the retry query (src/index.js scheduled: delivery_status IN ('pending','failed') AND
--     created_at window ORDER BY created_at LIMIT 25) and the ops check (src/opscheck.js: delivery_status = 'failed'
--     AND created_at >= ...) read a few index entries instead of scanning all ~278k applications every minute.
--   audit_log_action_at: the daily mail-cap count (src/mail.js transactionalSentToday: action = 'mail.send' AND at >= ...)
--     and the ops check's daily_cap count.
CREATE INDEX IF NOT EXISTS applications_delivery ON applications (delivery_status, created_at);
CREATE INDEX IF NOT EXISTS audit_log_action_at ON audit_log (action, at);
