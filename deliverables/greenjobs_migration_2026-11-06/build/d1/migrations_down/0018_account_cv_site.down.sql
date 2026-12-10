-- Down for migrations/0018_account_cv_site.sql. By hand only; then delete the d1_migrations row for 0018.
ALTER TABLE account_cvs DROP COLUMN site;
