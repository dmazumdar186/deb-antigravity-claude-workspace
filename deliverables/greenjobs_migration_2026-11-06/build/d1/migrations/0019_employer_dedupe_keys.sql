-- 0019: duplicate guard for staff "Create company" (Diana 10 Dec 2026, platform_worker/src/accounts/register.js
-- staffCreateCompany). Additive only: one new table, no rebuild, no change to existing rows; idempotent (IF NOT EXISTS).
--   employer_dedupe_keys: one row per (site, kind, key) a staff-created company claims: kind 'name' = employers.name_norm,
--     kind 'domain' = its website host (lower case, no "www."). The PRIMARY KEY makes a second company with the same
--     normalised name or website domain on the same board impossible at the database: the claim is the first statement
--     of the create batch, so a double submit or a race aborts the whole batch (no employer, login or mail).
--   The Worker also checks every existing employer of the site (imported, self-registered) before it writes.
-- Down: ../migrations_down/0019_employer_dedupe_keys.down.sql (kept outside migrations/ so wrangler never applies it).
CREATE TABLE IF NOT EXISTS employer_dedupe_keys (
  site        TEXT NOT NULL CHECK (site IN ('ie','uk')),
  kind        TEXT NOT NULL CHECK (kind IN ('name','domain')),
  key         TEXT NOT NULL CHECK (length(key) BETWEEN 1 AND 200),
  employer_id TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  PRIMARY KEY (site, kind, key)
) STRICT;
