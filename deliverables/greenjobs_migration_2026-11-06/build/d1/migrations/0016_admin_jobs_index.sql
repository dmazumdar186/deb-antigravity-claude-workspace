-- 0016: index for the staff console's job list (P0 6 Dec 2026, promote of a8f794d4: GET /api/admin/jobs = 500 on IE + UK).
-- Idempotent (IF NOT EXISTS), additive only: no table rebuild, no data change; safe to re-run.
--   jobs_site_updated: src/routes/admin.js listAdminJobs pages a site's jobs ORDER BY updated_at DESC, id LIMIT 51.
--     Without it SQLite walked every job of the site (19.5k on ie) through jobs_live, ran 4 LEFT JOIN lookups per row and
--     sorted in a temp B-tree: ~150k+ D1 rows read per console load (D1 analytics 16:25Z: 501k rows/min vs ~90k base).
--     Two staff consoles loading at once (IE + UK) queued D1 for 5-8 s and the queries failed -> handled 500 'internal'.
--     With it the list reads one index page (51 rows + their joins) and the unfiltered COUNT is a covering index count.
-- Down: ../migrations_down/0016_admin_jobs_index.down.sql (kept outside migrations/ so wrangler never applies it).
CREATE INDEX IF NOT EXISTS jobs_site_updated ON jobs (site, updated_at DESC, id);
