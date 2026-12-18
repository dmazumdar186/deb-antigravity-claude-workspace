-- 0021: index for the staff company list (operator QA on staging, 10 Dec 2026: GET /api/admin/companies = 500 'internal').
-- Idempotent (IF NOT EXISTS), additive only: no table rebuild, no data change; safe to re-run.
--   jobs_employer_status: src/accounts/companies.js listCompanies counts each company's live jobs with a correlated
--     subquery on jobs.employer_id. No index led with employer_id, so SQLite scanned the whole jobs table once per
--     company: measured on the staging database, 4,706,105 rows read and 13.8 s for one unfiltered IE page (444
--     companies x ~10.6k rows), after which D1 answered "overloaded" to the next requests. With the index the same
--     page reads 1,048 rows in 1 ms (UK: 3,424 rows, 4 ms).
-- Down: ../migrations_down/0021_jobs_employer_index.down.sql (kept outside migrations/ so wrangler never applies it).
CREATE INDEX IF NOT EXISTS jobs_employer_status ON jobs (employer_id, status);
