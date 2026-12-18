-- B5.3 (3 Dec 2026): repair Strategies-imported salaries stored in minor units / as 0 placeholders.
-- Same rule as strategies_import.strategies_salary(). NOT applied by any script: the operator runs it once,
-- after exporting the before-values:
--   wrangler d1 execute <db> --remote --json --command "SELECT id, sal_min, sal_max FROM jobs WHERE id LIKE '%:strat:%' AND (sal_min = 0 OR sal_max = 0 OR sal_min > 400000 OR sal_max > 400000)" > before.json
--   wrangler d1 execute <db> --remote --file ops/d1_salary_minor_units_fix_2026-12-03.sql
-- Idempotent: after one run no row matches (scaled figures are <= 400000; zeros are NULL).

UPDATE jobs SET sal_min = NULL WHERE id LIKE '%:strat:%' AND sal_min = 0;
UPDATE jobs SET sal_max = NULL WHERE id LIKE '%:strat:%' AND sal_max = 0;

UPDATE jobs
SET sal_min = CASE WHEN sal_min IS NULL THEN NULL ELSE sal_min / 100 END,
    sal_max = CASE WHEN sal_max IS NULL THEN NULL ELSE sal_max / 100 END
WHERE id LIKE '%:strat:%'
  AND MAX(COALESCE(sal_min, 0), COALESCE(sal_max, 0)) > 400000
  AND MAX(COALESCE(sal_min, 0), COALESCE(sal_max, 0)) / 100 <= 400000
  AND (sal_min IS NULL OR sal_min % 100 = 0)
  AND (sal_max IS NULL OR sal_max % 100 = 0);
