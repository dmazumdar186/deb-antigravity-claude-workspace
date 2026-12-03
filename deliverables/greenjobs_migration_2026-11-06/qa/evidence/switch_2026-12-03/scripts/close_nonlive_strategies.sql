-- close_nonlive_strategies.sql (2026-12-03) -- PREPARED, NOT EXECUTED. Needs the operator's go before any run.
-- S1: strategies_import.py set status 'live' from ExpiryDate alone, so jobs Strategies marks DELETED / EXPIRED
-- (job_strategies_meta.source_status) went live: 66 DELETED + 4 EXPIRED IE, 18 DELETED + 1 EXPIRED UK (89 rows).
-- Fixed in the importer (live iff JobStatus = 'LIVE' and closing_at > import instant); this closes the rows already live.
-- Closing mirrors the console close action (platform_worker/src/routes/admin.js:51-52 SQL_JOB_CLOSE + closeJob's
-- 'job.close' audit row, admin.js:318-325): status 'closed', closed_at = now, version + 1, updated_at = now.
-- A non-draft job missing from the live query answers 410 (routes/board.js:216, routes/public.js:99).
-- Idempotent: the UPDATE only touches rows still live; the audit insert is OR IGNORE on (request_id, action, entity_id).
-- Schema: jobs (migrations/0001_apply_mode_consent_alerts.sql), job_strategies_meta (migrations/0009), audit_log (schema.sql).

-- (a) Affected rows (read-only). Expect 89 at 2026-12-03 (IE 70, UK 19).
SELECT j.id, j.site, j.title, m.source_status, j.status
FROM jobs j
JOIN job_strategies_meta m ON m.job_id = j.id
WHERE j.source = 'strategies'
  AND j.status = 'live'
  AND upper(trim(coalesce(m.source_status, ''))) <> 'LIVE'
ORDER BY j.site, j.id;

-- (b) The fix (run (a) first; run (b) only on the operator's go). Audit rows first, then the close.
INSERT OR IGNORE INTO audit_log (at, actor, action, entity, entity_id, request_id, detail_json)
SELECT strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), 'import', 'job.close', 'job', j.id,
       'fix-close-nonlive-strategies-2026-12-03', '{"fields":["status","closed_at"],"reason":"source_status_not_live"}'
FROM jobs j
JOIN job_strategies_meta m ON m.job_id = j.id
WHERE j.source = 'strategies'
  AND j.status = 'live'
  AND upper(trim(coalesce(m.source_status, ''))) <> 'LIVE';

UPDATE jobs
SET status = 'closed',
    closed_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now'),
    version = version + 1,
    updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
WHERE source = 'strategies'
  AND status = 'live'
  AND id IN (SELECT job_id FROM job_strategies_meta WHERE upper(trim(coalesce(source_status, ''))) <> 'LIVE');

-- Post-check (expect 0): live strategies rows whose source status is not LIVE.
SELECT count(1) AS still_live_nonlive
FROM jobs j
JOIN job_strategies_meta m ON m.job_id = j.id
WHERE j.source = 'strategies' AND j.status = 'live' AND upper(trim(coalesce(m.source_status, ''))) <> 'LIVE';
