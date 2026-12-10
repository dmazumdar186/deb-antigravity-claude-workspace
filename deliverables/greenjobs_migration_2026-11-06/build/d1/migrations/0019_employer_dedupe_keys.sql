-- 0019: duplicate guard for staff "Create company" (Diana 10 Dec 2026, platform_worker/src/accounts/register.js
-- staffCreateCompany). Additive only: one new table, no rebuild, no change to existing rows; idempotent (IF NOT EXISTS, INSERT OR IGNORE backfill below).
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
-- Backfill (operator 10 Dec: a duplicate company account is a showstopper): every EXISTING employer claims its
-- (site, name_norm) and its website host, so the database itself refuses a staff-created company that matches one.
-- Safe on data that already holds duplicates: INSERT OR IGNORE keeps the FIRST claim per key (lowest employer id,
-- the same row the Worker's check shows) and skips the rest; no existing row is changed, merged or deleted, so the
-- migration cannot fail on existing duplicates. Re-running it inserts nothing new (idempotent). Host rule = register.js
-- websiteDomain(): lower case, scheme dropped, cut at the first / ? # : , "www." and a trailing dot dropped; a host
-- that is not plain [a-z0-9.-] (user@, IDN, spaces) is left to the Worker's own check.
INSERT OR IGNORE INTO employer_dedupe_keys (site, kind, key, employer_id, created_at)
  SELECT site, 'name', name_norm, id, created_at FROM employers
  WHERE site IN ('ie','uk') AND length(name_norm) BETWEEN 1 AND 200
  ORDER BY id;
INSERT OR IGNORE INTO employer_dedupe_keys (site, kind, key, employer_id, created_at)
  SELECT site, 'domain', host, id, created_at FROM (
    SELECT id, site, created_at,
      rtrim(CASE WHEN h LIKE 'www.%' THEN substr(h, 5) ELSE h END, '.') AS host
    FROM (
      SELECT id, site, created_at,
        CASE WHEN instr(c, '/') > 0 THEN substr(c, 1, instr(c, '/') - 1) ELSE c END AS h
      FROM (
        SELECT id, site, created_at,
          replace(replace(replace(
            CASE WHEN u LIKE 'https://%' THEN substr(u, 9) WHEN u LIKE 'http://%' THEN substr(u, 8) ELSE u END,
          '?', '/'), '#', '/'), ':', '/') AS c
        FROM (SELECT id, site, created_at, lower(trim(website)) AS u FROM employers
              WHERE site IN ('ie','uk') AND website IS NOT NULL AND trim(website) <> '')
      )
    )
  )
  WHERE length(host) BETWEEN 1 AND 200 AND instr(host, '.') > 0 AND host NOT GLOB '*[^a-z0-9.-]*'
  ORDER BY id;
