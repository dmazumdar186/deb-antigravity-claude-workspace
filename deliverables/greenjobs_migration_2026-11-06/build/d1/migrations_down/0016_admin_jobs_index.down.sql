-- Down for migrations/0016_admin_jobs_index.sql. Run by hand only (wrangler d1 execute <db> --file=...), then delete the
-- d1_migrations row named 0016_admin_jobs_index.sql so a later apply re-creates it. Drops an index only (no data).
DROP INDEX IF EXISTS jobs_site_updated;
