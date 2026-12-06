-- Down for migrations/0015_staff_idp.sql. Run by hand only (wrangler d1 execute <db> --file=...), then delete the
-- d1_migrations row named 0015_staff_idp.sql so a later apply re-creates it. Drops sign-in attempts only (no member data).
DROP INDEX IF EXISTS staff_idp_flows_expires;
DROP INDEX IF EXISTS staff_idp_flows_auth;
DROP TABLE IF EXISTS staff_idp_flows;
