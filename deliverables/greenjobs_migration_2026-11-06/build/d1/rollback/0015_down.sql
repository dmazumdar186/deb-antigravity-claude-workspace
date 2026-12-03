-- Rollback of migration 0015 (B5.5). NOT in migrations/ (wrangler would apply it): run by hand only, after a D1 Time
-- Travel bookmark, when B5.5 is rolled back for good:
--   npx wrangler@4 d1 execute <db> --remote --file=deliverables/greenjobs_migration_2026-11-06/build/d1/rollback/0015_down.sql
-- Drops exactly the three tables 0015 added (daily counts, job references / keywords, attachment rows). No other table
-- is touched; employers.logo_key (schema.sql) stays. R2 objects under media/ are left in place (delete separately).
-- Then remove 0015 from d1_migrations so a later re-apply re-creates them:
--   DELETE FROM d1_migrations WHERE name = '0015_clicks_job_extras_attachments.sql';
DROP INDEX IF EXISTS daily_counts_ref;
DROP INDEX IF EXISTS daily_counts_tag;
DROP TABLE IF EXISTS daily_counts;
DROP INDEX IF EXISTS job_extras_reference;
DROP TABLE IF EXISTS job_extras;
DROP INDEX IF EXISTS job_attachments_job;
DROP TABLE IF EXISTS job_attachments;
