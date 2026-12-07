-- GreenJobs sign-ups, week Mon 30 Nov - Sun 6 Dec 2026, per site. READ-ONLY (SELECT only).
-- Run against PROD D1:  wrangler d1 execute <prod-db> --remote --file=<this file>
-- Approximates routes/signups.js at 87993f25 (old-platform rule incl. new_marketing). Known gap: buckets old-platform
-- rows by p.site only; the export also requires site_tag GRJ2 (ie) / GJUK (uk), so per-site counts here can exceed it.
-- Yes/no words mirror accounts_import.py TRUE_WORDS / FALSE_WORDS.
-- The export's final count also applies cross-source dedupe and suppression (JS); the authoritative
-- number is the row count of GET /api/admin/signups.csv?site=<ie|uk>&from=2026-11-30&to=2026-12-06.
-- Week bounds below are UTC (GMT in winter = Irish/UK local time).

WITH f AS (
  SELECT p.account_id, p.site,
    MAX(CASE WHEN p.field = 'registered' THEN p.value END) AS registered,
    MAX(CASE WHEN p.field = 'consent' THEN lower(trim(p.value)) END) AS consent,
    MAX(CASE WHEN p.field = 'marketing' THEN lower(trim(p.value)) END) AS m1,
    MAX(CASE WHEN p.field = 'marketing__reg' THEN lower(trim(p.value)) END) AS m2,
    MAX(CASE WHEN p.field = 'new_marketing' THEN lower(trim(p.value)) END) AS nl
  FROM account_profile_fields p GROUP BY p.account_id, p.site
),
old_src AS (
  SELECT f.site, a.email_norm FROM f JOIN accounts a ON a.id = f.account_id
   AND a.status = 'active' AND a.deleted_at IS NULL
  WHERE substr(f.registered, 7, 4) || '-' || substr(f.registered, 4, 2) || '-' || substr(f.registered, 1, 2)
        BETWEEN '2026-11-30' AND '2026-12-06'
    AND f.consent IN ('1','-1','true','yes','y','t','on')
    AND ( f.nl IN ('1','-1','true','yes','y','t','on')
       OR ( coalesce(f.m1,'') NOT IN ('0','false','no','n','f','off')
        AND coalesce(f.m2,'') NOT IN ('0','false','no','n','f','off')
        AND (f.m1 IN ('1','-1','true','yes','y','t','on') OR f.m2 IN ('1','-1','true','yes','y','t','on')) ) )
),
new_src AS (
  SELECT r.site, a.email_norm FROM account_registrations r JOIN accounts a ON a.id = r.account_id
   AND a.status = 'active' AND a.deleted_at IS NULL
  WHERE r.marketing_consent = 1 AND datetime(r.consent_at) >= '2026-11-30 00:00:00' AND datetime(r.consent_at) < '2026-12-07 00:00:00'
),
nl_src AS (
  SELECT s.site, s.email_norm FROM newsletter_subscribers s
  WHERE s.status = 'active' AND s.consent_at IS NOT NULL
    AND datetime(s.consent_at) >= '2026-11-30 00:00:00' AND datetime(s.consent_at) < '2026-12-07 00:00:00'
),
u AS (SELECT site, lower(email_norm) AS e FROM old_src UNION SELECT site, lower(email_norm) FROM new_src
      UNION SELECT site, lower(email_norm) FROM nl_src)
SELECT site,
  (SELECT count(*) FROM old_src o WHERE o.site = u.site) AS old_platform,
  (SELECT count(*) FROM new_src n WHERE n.site = u.site) AS new_platform,
  (SELECT count(*) FROM nl_src s WHERE s.site = u.site) AS newsletter,
  count(*) AS distinct_before_suppression
FROM u GROUP BY site ORDER BY site;
