# CV site backfill (account_cv_sites)

Goal: tag each imported Strategies CV with its source edition so the account page can show "UK site" / "Ireland site" and order per edition (P0 10 Dec 2026, migration 0018).

Script: `execution/gtm_client_workflows/greenjobs_redesign/cv_site_backfill.py`. Tests: `tests/greenjobs_redesign/test_cv_site_backfill.py`.

## Inputs
1. D1 `account_cvs` (origin `import`, not deleted), `account_sources` (kind `candidate`: site, account_id), `account_cv_sites` (must exist; migration 0018).
2. R2 archive (`cv_inbox/<site>/...`, read-only) for accounts on both editions only. `store_key import-<sha16>` is the first 16 hex of the archive object's sha256 (`x-amz-meta-sha256`).

## Rules
1. Account with candidate sources on one site: all its imported CVs get that site.
2. Dual account: the file's sha16 is looked up in each site's archive. One site: that site. Both (byte-identical copy): left untagged, counted as `both`. Not found: untagged, `no source`.
3. No candidate source: untagged, `no source`, listed with the reason.
4. Existing tags are never overwritten (`ON CONFLICT DO NOTHING`); a re-run writes 0.

## Run
1. `python3 cv_site_backfill.py --env production` (default dry run, read-only; prints counts: tagged ie, tagged uk, both, no source, reasons, first 20 untagged ids).
2. `--apply --env staging-gj` first; production needs `--apply --env production --confirm-prod`. Apply refuses if `account_cv_sites` is missing.
3. `--no-archive` skips the R2 read (dual accounts stay untagged).

## Edge cases
1. Untagged CVs show without a site tag and sort between this edition's and the other edition's.
2. A UK-prefix archive copy that was excluded from the UK link run still counts as present on UK, so its sha reads as `both` and stays untagged (safe, never wrong).
3. Counts and internal ids only; no names, emails or file names are printed.
