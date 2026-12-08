# Strategies CV link (archive → candidate accounts on production)

## Goal
Every CV file from the Strategies exports (5104.zip = .IE, 5105.zip = .UK), already archived in R2 by
`strategies_cv_fetch.py`, ends up stored on production and attached to its candidate account, or is listed with a
reason. Proof: archive count = sum of outcomes; every import row has its R2 object with the recorded size; sampled
sha256 re-hashes equal; one current CV per account; a rerun links 0.

## Tools/Scripts
`execution/gtm_client_workflows/greenjobs_redesign/strategies_cv_link.py`

## Inputs
1. `--site ie|uk`.
2. `--names FILE`: JSON {archive rel path → original zip file name}. The archive key is
   `<prefix>/<site>/_unmatched/<sha256('/'.join(zip path parts))[:12]><ext lower>`; the name comes from the zip listing.
3. Env: `CLOUDFLARE_ACCOUNT_ID`; archive S3 key (`R2_*`, read only); one of `GREENJOBS_CF_TOKEN`,
   `CLOUDFLARE_API_TOKEN`, `GREENJOBS_CF_TOKEN_B` (D1 + R2 REST; all are rotated). The archive S3 key gets 403 on
   `greenjobs-cvs`, so production objects go through the Cloudflare REST object API.
4. D1 `greenjobs`: `account_sources` (site, kind='candidate', source_id = n of `CV_<n>.<ext>`, cv_filename) and `accounts.status`.

## Mapping rule
1. `CV_<n>.<ext>` → account with `account_sources(site, 'candidate', source_id=n)`.
2. The file equal to `cv_filename` is current; other files of n are previous.
3. No current file in the export → best other non-empty file becomes current (`current_fallback`: pdf > docx > doc).
4. No account → `no_candidate_account_for_id`; account deleted → `account_deleted`; name not `CV_<n>` → `name_not_CV_n`.
5. Bytes not PDF/DOC/DOCX (by magic bytes, `accounts_import.cv_kind`) → converted to PDF with LibreOffice
   headless; conversion failure → `failed` (fix and rerun).
6. 0-byte file → `empty_file` (listed; nothing to store). Same content twice for one account → `duplicate_content_same_account`.

## Outputs
1. R2 `greenjobs-cvs`: `accounts/<account_id>/cv/import-<archive sha256[:16]>.<ext>`.
2. D1 `account_cvs` rows, origin `import`; previous rows inserted first, then the current one (CASE: current only if
   the account has no current row, so a candidate's own upload always wins). Every INSERT is guarded by NOT EXISTS on
   store_key and on (account_id, 'import', sha256), account not deleted, source row still matching.
3. `--report` JSON: counts, roles, conversions, unmatched reasons, failed files, per-file outcome (internal ids and
   hashed archive keys only; no names, emails or file names).

## Steps
1. Dry run (default) with `--limit 300`; then `--live --limit 5` canary; `--verify`; rerun the canary (expect
   `already_linked` only); then the full `--live` run; `--verify --sample 500`; full rerun (expect 0 linked).
2. Speed: ~8.8 PUT/s with 12 workers and 3 tokens (measured 2026-12-08; no 429 seen).

## Edge cases
1. D1 batch fails after the R2 PUT: the run stops; rerun re-PUTs the same key (idempotent) and inserts the row.
2. A migrated candidate's first upload demotes the import current row and prunes previous rows down to
   `ACCOUNT_CV_KEEP_VERSIONS - 1` (worker behaviour, routes.js upload).
3. `cv_filename` recorded but no file in the export: ie 8, uk 7 (2026-12-08); those accounts keep the
   "CV has not arrived yet" note unless another file of theirs was promoted.

## Contract
Idempotent; dry run by default; `--live` writes production. Exit 1 if any file failed, 2 if the names map does not
match the archive listing exactly.
