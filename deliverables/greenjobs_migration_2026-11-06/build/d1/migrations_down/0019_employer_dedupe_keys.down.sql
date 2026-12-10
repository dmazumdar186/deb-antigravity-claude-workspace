-- Down for migrations/0019_employer_dedupe_keys.sql. Run by hand only (wrangler d1 execute <db> --file=...), then delete
-- the d1_migrations row named 0019_employer_dedupe_keys.sql so a later apply re-creates it. Drops the guard table only
-- (the companies it guarded stay).
DROP TABLE IF EXISTS employer_dedupe_keys;
