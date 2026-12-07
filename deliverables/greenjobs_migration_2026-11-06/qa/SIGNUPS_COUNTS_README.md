# Sign-ups counts, week 30 Nov - 6 Dec 2026: provenance and re-check

Status: UNVERIFIED. Must be re-run read-only against prod D1 before any count is quoted again.

## Where the numbers came from
1. `d1d5695` (MASTER_OPEN_ITEMS A15): files sent 7 Dec ~11Z were ie 9 / uk 25 (rule before `new_marketing`).
2. Same row, 7 Dec ~12Z: a cross-site join defect; corrected counts ie 8 / uk 24 (fixed by `00a71647`).
3. "IE 10 / UK 25" (quoted for `87993f25`, new_marketing opt-in) appears in no commit or deliverable.
   It was a live session count with no recorded query; treat it as unsourced.

## Expected values (source sha 87993f25)
- ie 10, uk 25 (unsourced claim, to confirm or correct).
- Lower bound: ie 8, uk 24 (the corrected pre-new_marketing counts); new_marketing can only add rows.

## How to re-check (read-only)
1. `wrangler d1 execute <prod-db> --remote --file=deliverables/greenjobs_migration_2026-11-06/qa/signups_counts_2026-11-30_week.sql`
   (SELECT only; per-source and distinct counts before suppression).
2. Authoritative: row count of the staff export `/api/admin/signups.csv?site=ie|uk&from=2026-11-30&to=2026-12-06`.
3. Record the result and date here. Never commit the CSVs or any address.
