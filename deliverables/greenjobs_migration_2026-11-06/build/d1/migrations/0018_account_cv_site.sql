-- 0018: tag every stored CV with the board it belongs to (P0: an upload used to prune imported CVs; the account page showed
-- one CV with no site filter). Additive: one nullable column, no table rebuild, no CV row or object touched.
--   site: 'ie' | 'uk' | NULL (legacy rows not yet tagged; shown on every board of the account until the importer re-run tags them).
-- Backfill: an account whose candidate sources are all on ONE board gets that board; dual-board accounts stay NULL.
ALTER TABLE account_cvs ADD COLUMN site TEXT CHECK (site IS NULL OR site IN ('ie','uk'));
UPDATE account_cvs SET site = (SELECT MIN(s.site) FROM account_sources s WHERE s.account_id = account_cvs.account_id AND s.kind = 'candidate')
  WHERE site IS NULL AND (SELECT COUNT(DISTINCT s.site) FROM account_sources s WHERE s.account_id = account_cvs.account_id AND s.kind = 'candidate') = 1;
