-- AFV Phase-1 KPIs (DAT-1). Read-only SELECTs on D1 afv-enquiries; no personal data leaves these queries (counts only).
-- Run one named query:  npx wrangler d1 execute afv-enquiries --remote --command "<paste the query>"   (reads only)
-- Definitions and launch targets: directives/gtm_client_workflows/afv_property.md §KPIs.
--
-- Caveats that apply to every query:
--  * visits = page_view counts and form starts = form_start counts are FLOORS: functions/api/event.js stops writing a
--    (minute, event) after EVENT_WRITES_PER_MIN increments (default 20) and answers "202 sampled". Visitors who block
--    scripts or never fire the beacon are not counted either.
--  * step-1 completions = rows in enquiries (one per saved step 1, deduped by session + content), excluding status 'test'.
--  * callback requests = rows in callbacks (one per enquiry; changes update the same row), excluding test enquiries.
--  * "source" = utm_source, else the referrer host, else '' (direct / unknown). For enquiries it is derived the same way.
--  * weeks are ISO-ish: strftime('%Y-W%W') (Monday-start week number of the year, UTC).
--  * retention: rows older than RETENTION_DAYS (365) are deleted by afv-ops, so history is at most 12 months.
--  * Rates divide by a floor (visits), so the true step-1 rate is at most the figure shown.

-- name: visits
SELECT COALESCE(SUM(n), 0) AS visits FROM event_counts WHERE name = 'page_view';

-- name: form_starts
SELECT COALESCE(SUM(n), 0) AS form_starts FROM event_counts WHERE name = 'form_start';

-- name: step1_completions
SELECT COUNT(*) AS step1_completions FROM enquiries WHERE status != 'test';

-- name: callback_requests
SELECT COUNT(*) AS callback_requests
FROM callbacks c JOIN enquiries e ON e.id = c.enquiry_id
WHERE e.status != 'test';

-- name: step1_rate   (step-1 completions / visits; NULL until there is a visit)
SELECT ROUND(100.0 * (SELECT COUNT(*) FROM enquiries WHERE status != 'test')
       / NULLIF((SELECT SUM(n) FROM event_counts WHERE name = 'page_view'), 0), 2) AS step1_rate_pct;

-- name: callback_rate   (callback requests / step-1 completions)
SELECT ROUND(100.0 * (SELECT COUNT(*) FROM callbacks c JOIN enquiries e ON e.id = c.enquiry_id WHERE e.status != 'test')
       / NULLIF((SELECT COUNT(*) FROM enquiries WHERE status != 'test'), 0), 2) AS callback_rate_pct;

-- name: form_start_rate   (form starts / visits: is the form seen and touched at all?)
SELECT ROUND(100.0 * (SELECT SUM(n) FROM event_counts WHERE name = 'form_start')
       / NULLIF((SELECT SUM(n) FROM event_counts WHERE name = 'page_view'), 0), 2) AS form_start_rate_pct;

-- name: by_page   (funnel per page: visits, form starts, step-1 completions, callbacks, step-1 rate, callback rate)
WITH v AS (SELECT page, SUM(CASE WHEN name = 'page_view' THEN n ELSE 0 END) AS visits,
                  SUM(CASE WHEN name = 'form_start' THEN n ELSE 0 END) AS form_starts
           FROM event_counts GROUP BY page),
     q AS (SELECT e.page, COUNT(*) AS step1, COUNT(c.enquiry_id) AS callbacks
           FROM enquiries e LEFT JOIN callbacks c ON c.enquiry_id = e.id
           WHERE e.status != 'test' GROUP BY e.page),
     p AS (SELECT page FROM v UNION SELECT page FROM q)
SELECT p.page, COALESCE(v.visits, 0) AS visits, COALESCE(v.form_starts, 0) AS form_starts,
       COALESCE(q.step1, 0) AS step1_completions, COALESCE(q.callbacks, 0) AS callback_requests,
       ROUND(100.0 * COALESCE(q.step1, 0) / NULLIF(v.visits, 0), 2) AS step1_rate_pct,
       ROUND(100.0 * COALESCE(q.callbacks, 0) / NULLIF(q.step1, 0), 2) AS callback_rate_pct
FROM p LEFT JOIN v ON v.page = p.page LEFT JOIN q ON q.page = p.page
ORDER BY visits DESC, step1_completions DESC;

-- name: by_source   (same funnel per source; enquiry source = utm_source, else the referrer host)
WITH v AS (SELECT source, SUM(CASE WHEN name = 'page_view' THEN n ELSE 0 END) AS visits,
                  SUM(CASE WHEN name = 'form_start' THEN n ELSE 0 END) AS form_starts
           FROM event_counts GROUP BY source),
     q AS (SELECT COALESCE(NULLIF(e.utm_source, ''),
                  CASE WHEN e.referrer LIKE 'http%://%' THEN substr(substr(e.referrer, instr(e.referrer, '://') + 3), 1,
                       CASE WHEN instr(substr(e.referrer, instr(e.referrer, '://') + 3), '/') > 0
                            THEN instr(substr(e.referrer, instr(e.referrer, '://') + 3), '/') - 1 ELSE 80 END) END, '') AS source,
                  COUNT(*) AS step1, COUNT(c.enquiry_id) AS callbacks
           FROM enquiries e LEFT JOIN callbacks c ON c.enquiry_id = e.id
           WHERE e.status != 'test' GROUP BY 1),
     s AS (SELECT source FROM v UNION SELECT source FROM q)
SELECT s.source, COALESCE(v.visits, 0) AS visits, COALESCE(v.form_starts, 0) AS form_starts,
       COALESCE(q.step1, 0) AS step1_completions, COALESCE(q.callbacks, 0) AS callback_requests,
       ROUND(100.0 * COALESCE(q.step1, 0) / NULLIF(v.visits, 0), 2) AS step1_rate_pct,
       ROUND(100.0 * COALESCE(q.callbacks, 0) / NULLIF(q.step1, 0), 2) AS callback_rate_pct
FROM s LEFT JOIN v ON v.source = s.source LEFT JOIN q ON q.source = s.source
ORDER BY visits DESC, step1_completions DESC;

-- name: weekly   (one row per week: the four counts and the two rates)
WITH v AS (SELECT strftime('%Y-W%W', substr(minute, 1, 10)) AS week,
                  SUM(CASE WHEN name = 'page_view' THEN n ELSE 0 END) AS visits,
                  SUM(CASE WHEN name = 'form_start' THEN n ELSE 0 END) AS form_starts
           FROM event_counts GROUP BY 1),
     q AS (SELECT strftime('%Y-W%W', e.created_at) AS week, COUNT(*) AS step1, COUNT(c.enquiry_id) AS callbacks
           FROM enquiries e LEFT JOIN callbacks c ON c.enquiry_id = e.id
           WHERE e.status != 'test' GROUP BY 1),
     w AS (SELECT week FROM v UNION SELECT week FROM q)
SELECT w.week, COALESCE(v.visits, 0) AS visits, COALESCE(v.form_starts, 0) AS form_starts,
       COALESCE(q.step1, 0) AS step1_completions, COALESCE(q.callbacks, 0) AS callback_requests,
       ROUND(100.0 * COALESCE(q.step1, 0) / NULLIF(v.visits, 0), 2) AS step1_rate_pct,
       ROUND(100.0 * COALESCE(q.callbacks, 0) / NULLIF(q.step1, 0), 2) AS callback_rate_pct
FROM w LEFT JOIN v ON v.week = w.week LEFT JOIN q ON q.week = w.week
ORDER BY w.week DESC;

-- name: time_to_contact   (median and worst hours from step 1 to first contact; contacted_at is set by the runbook SQL)
WITH t AS (SELECT (julianday(contacted_at) - julianday(created_at)) * 24 AS h FROM enquiries
           WHERE status != 'test' AND contacted_at IS NOT NULL),
     o AS (SELECT h, ROW_NUMBER() OVER (ORDER BY h) AS rn, COUNT(*) OVER () AS cnt FROM t)
SELECT (SELECT COUNT(*) FROM t) AS contacted,
       (SELECT COUNT(*) FROM enquiries WHERE status != 'test' AND contacted_at IS NULL) AS not_yet_contacted,
       ROUND((SELECT AVG(h) FROM o WHERE rn IN ((cnt + 1) / 2, (cnt + 2) / 2)), 1) AS median_hours,
       ROUND((SELECT MAX(h) FROM t), 1) AS worst_hours;
