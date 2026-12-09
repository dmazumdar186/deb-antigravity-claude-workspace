-- 0017: index for the employer scope hint (incident 9 Dec 2026, platform_worker/src/accounts/scope_hints.js).
-- Idempotent (IF NOT EXISTS), additive only: no table rebuild, no data change; safe to re-run.
--   employers_contact_domain: SQL_DOMAIN_ON_SITE asks "does any employer of this board have a contact address at this
--     domain?" (LIMIT 1). Without it that is a scan of every employer of the site per account-page view; with it, one
--     index probe. The query repeats this exact expression (SQLite uses an expression index only on an identical match).
-- Down: ../migrations_down/0017_employer_contact_domain_index.down.sql (kept outside migrations/ so wrangler never applies it).
CREATE INDEX IF NOT EXISTS employers_contact_domain ON employers (site, lower(substr(trim(contact_email), instr(trim(contact_email), '@') + 1)));
