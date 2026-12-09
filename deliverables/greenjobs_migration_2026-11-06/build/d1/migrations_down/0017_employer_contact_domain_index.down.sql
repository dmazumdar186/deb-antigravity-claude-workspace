-- Down for migrations/0017_employer_contact_domain_index.sql. Run by hand only (wrangler d1 execute <db> --file=...), then
-- delete the d1_migrations row named 0017_employer_contact_domain_index.sql so a later apply re-creates it. Drops an index only.
DROP INDEX IF EXISTS employers_contact_domain;
