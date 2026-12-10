-- Down for migrations/0020_employer_disable.sql. Run by hand only (wrangler d1 execute <db> --file=...), then delete
-- the d1_migrations row named 0020_employer_disable.sql so a later apply re-creates it. Drops the two tables only:
-- every disabled company becomes enabled again; the jobs a disable closed stay closed (reopen them one by one).
DROP TABLE IF EXISTS employer_disable_jobs;
DROP TABLE IF EXISTS employer_status;
