# A1 CV import: preparation results (2026-12-06)

No personal data in this file: counts only.

## Export location
1. Strategies' mail of 3 Dec 2026 (forwarded by the client the same day) says the CV exports are ready: one zip for the .co.uk network, one for .ie. The password is in that mail. The download links were "shared separately" and are not in our mailbox: searched the Strategies, Gaia Talent and GreenJobs threads since 25 Nov. Nothing has a link, attachment or Drive file.
2. Strategies will delete the exports one week after 3 Dec (about 10 Dec) unless the client confirms the download first.
3. Result: the export has not been downloaded. Export row and file counts per board: unknown (blocked).

## Live D1 (read-only SELECT, 2026-12-06)
| DB | account_cvs | of which origin=import | accounts | accounts with a CV |
|---|---|---|---|---|
| greenjobs (prod) | 5 | 0 | 171,526 | 5 |
| greenjobs-staging | 0 | 0 | 3 | 0 |

Matched and unmatched export rows: not computable until the export is in hand.

## Import tooling (branch greenjobs/cv-storage-fix, no new script needed)
1. `strategies_cv_fetch.py --url <link> --site ie|uk --live --r2`: streams the zip into a dpa_guard run folder, reads the password from env `GJ_CV_ZIP_PASSWORD` or stdin only, uploads each CV to R2 `cv_inbox/<site>/<CandidatePK|email>/`, counts unmatched files under `_unmatched/`, then wipes the folder.
2. `accounts_import.py --cv-dir ... --cv-manifest-out ... --emit-sql ...`: inserts into account_cvs with NOT EXISTS guards on store_key and on (account_id, import, sha256), so a re-run is a no-op.
3. Tests: 64 passed (test_strategies_cv_fetch, test_accounts_import, test_dpa_guards).

## Dry run and staging
1. Prod dry run: not run, because there is no input file.
2. Staging: not possible. greenjobs-staging has no R2 binding (wrangler.toml `[env.staging]`: R2 not enabled, ACCOUNT_CV_STORE=d1). It also holds only 3 accounts, so a reconcile there could not match the export.

## Blockers
1. The two download links (UK and IE). Ask Keith Molony (Gaia Talent): he received them from Paul Bowers (Strategies). Fallback: Paul resends them directly to the processor.
2. The signed-DPA marker `.tmp/greenjobs_dpa_signed.json` is missing in this checkout, and `--live` refuses to run without it.
3. Before Strategies' deadline, the client must confirm the download, or ask for an extension.
