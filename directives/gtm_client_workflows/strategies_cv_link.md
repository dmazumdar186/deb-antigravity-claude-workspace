# Strategies CV link (archive → candidate accounts on production)

## Goal
Every CV file from the Strategies exports (5104.zip = .IE, 5105.zip = .UK), already archived in R2 by
`strategies_cv_fetch.py`, ends up stored on production and attached to its candidate account, or is listed with a
reason. Proof: archive count = sum of outcomes; every import row has its R2 object with the recorded size; sampled
sha256 re-hashes equal; one current CV per account; a rerun links 0.

## Tools/Scripts
`execution/gtm_client_workflows/greenjobs_redesign/strategies_cv_link.py` (link + verify);
`strategies_cv_names.py` (rebuild the names map from a zip's central directory);
`strategies_cv_identity.py` (identity gate: sampled CVs must name their own account holder);
`strategies_cv_serve_check.py` (serve check: the live Worker serves each sampled import CV byte-identical to D1).

## Inputs
1. `--site ie|uk`.
2. `--target staging|production` (required). `TARGETS` maps each to its D1 database id and CV R2 bucket
   (`greenjobs-cvs-staging` / `greenjobs-cvs`, the wrangler.toml CVS binding per environment).
3. `--names FILE` (required unless `--verify`): JSON {archive rel path → original zip file name}. The archive key is
   `<prefix>/<site>/_unmatched/<sha256('/'.join(zip path parts))[:12]><ext lower>`; the name comes from the zip listing.
4. `--prefix` (default `cv_inbox`, the fetch step's `--r2-prefix`); `--live` (default dry run: reads only);
   `--verify` with `--sample N` (default 200); `--limit N` (first N accounts, canary); `--workers` (default 12);
   `--report FILE` (required).
   `--names` may be a zip holding one JSON map (the UK map is >2 MB; the redteam gate blocks commands naming files
   >2 MB). `--exclude-keys FILE` (one archive key per line) skips archive objects that belong to the other site
   (13,484 IE objects misfiled under `uk/`, F2).
5. Env: `CLOUDFLARE_ACCOUNT_ID`; archive S3 key (`R2_*`, read only); one of `GREENJOBS_CF_TOKEN`,
   `CLOUDFLARE_API_TOKEN`, `GREENJOBS_CF_TOKEN_B` (D1 + R2 REST; all are rotated). The archive S3 key gets 403 on
   the CV buckets, so target objects go through the Cloudflare REST object API.
6. D1 of the target: `account_sources` (site, kind='candidate', source_id = n of `CV_<n>.<ext>`, cv_filename) and `accounts.status`.
7. Names map rebuild (`strategies_cv_names.py`): `--url` (https URL honouring Range, e.g. a link-shared Drive
   usercontent URL), `--site ie|uk`, `--out FILE.zip`; optional `--archive-keys FILE` (one R2 key per line) with
   `--exclude-out FILE`. Reads only the zip's central directory via Range requests (no full download, no password;
   zip64 handled); same `CV_EXT` filter and `member_of` key rule as the fetch step. Writes `--out` (zip holding
   `names.json`), `<out>.sizes.json` {key → uncompressed size}, and `--exclude-out` (archive keys not in this zip).
   Stdout: counts only. Exits via SystemExit if the server ignores Range, the EOCD is missing, the entry count
   differs from the EOCD total, or two members map to one key.
8. Identity gate (`strategies_cv_identity.py`, reads only): `--site`, `--target`, `--sample N` (default 200),
   `--seed`, `--report FILE`, `--min-match` (default 0.80), `--max-baseline` (default 0.05), `--max-wrong` (default 0),
   `--max-ambiguous` (default 0.01 of readable), `--single-site` (staging only: skip accounts that also hold a
   CV-bearing candidate source on the other site). Env: the same Cloudflare token vars as the link script.
9. Serve check (`strategies_cv_serve_check.py`): `--site`, `--target`, `--sample N` (default 10), `--seed` (default 1),
   `--report FILE`. Env: `CLOUDFLARE_ACCOUNT_ID` + the same Cloudflare token vars. Writes D1 `account_sessions` rows
   (one 10-minute session per sampled account, same shape as `createSession`) and deletes each in `finally`; no other
   table is written. Hosts: staging Pages hosts, production `greenjobs.ie` / `greenjobs.co.uk`.

## Mapping rule
1. `CV_<n>.<ext>` → account with `account_sources(site, 'candidate', source_id=n)`.
2. The file equal to `cv_filename` is current; other files of n are previous.
3. No current file in the export → best other non-empty file becomes current (`current_fallback`: pdf > docx > doc).
4. No account → `no_candidate_account_for_id`; account deleted → `account_deleted`; name not `CV_<n>` → `name_not_CV_n`.
5. `salvage()` runs before conversion: an RMS-encrypted file (`MSMAMARPCRYPT` header) → outcome `unreadable_source`
   with its reason, nothing stored; a PDF behind a junk prefix (`%PDF-` within the first 4096 bytes) is cut to that
   offset, no `%%EOF` required; a text-only file (>=95% printable in its head) is converted as rtf / html / txt by its
   head, and a truncated RTF gets its missing closing braces appended first; a fragment under 1024 bytes with no
   document signature → `unreadable_source` (reason gives the byte count).
6. Bytes not PDF/DOC/DOCX (by magic bytes, `accounts_import.cv_kind`) → converted to PDF with LibreOffice
   headless (`to_pdf`: one profile dir per thread, a separate `out/` outdir so a `.pdf` input is never its own
   output). If conversion fails, `unconvertible()` decides: Windows executable (`MZ` header), >=50% zero bytes, XPS
   (zip with `FixedDocumentSequence`), or no document signature in the first 4096 bytes → `unreadable_source` with
   that evidence, nothing stored; otherwise `failed` (fix and rerun). 5105 held one file of each salvage/unconvertible
   class (6 total).
7. 0-byte file → `empty_file` (listed; nothing to store). Same content twice for one account → `duplicate_content_same_account`.

## Outputs
1. R2 bucket of the target: `accounts/<account_id>/cv/import-<archive sha256[:16]>.<ext>`.
2. D1 `account_cvs` rows, origin `import`; previous rows inserted first, then the current one (CASE: current only if
   the account has no current row, so a candidate's own upload always wins). Every INSERT is guarded by NOT EXISTS on
   store_key and on (account_id, 'import', sha256), account not deleted, source row still matching.
3. Promote step per account (emitted when the account has new statements or any existing import rows): the newest
   non-deleted import row goes `previous → current` only if the account has no current row. This also repairs an
   account that an earlier run left with only 'previous' imports and no current row; 0 rows when a current exists.
4. `--report` JSON: target, counts, roles, conversions, unmatched reasons, `sql_statements`, `failed_sql_batches` +
   `failed_batches` (statement count and error per failed D1 batch), failed files, per-file outcome, and a `proof`
   block: `archive == mapped + unmatched` and `files this run == sum(outcomes)` (internal ids and hashed archive
   keys only; no names, emails or file names).
5. `--verify` report: import rows vs R2 listing (missing, size mismatch), sha sample mismatches, accounts without any
   current (upload-current excluded), multi-current; prints `VERIFY PASS|FAIL`.
6. Identity report: current_import_cvs, sampled, readable, no_text, match/match_rate, baseline_match/baseline_rate,
   wrong_person, ambiguous + `ambiguous_by_reason` (`blank_owner`: owner has no first or last name;
   `same_first_name`: every other account the CV names shares the owner's first name with a different surname),
   account ids only; prints `IDENTITY PASS|FAIL`. PASS = readable >= 20, match_rate >= 0.80, baseline_rate <= 0.05,
   wrong_person <= 0, ambiguous <= 0.01 x readable. Exit 0 pass, 1 fail.
7. Serve-check report: site, target, host, pool, sampled, served_identical, anonymous_status, sessions_left, per-sample
   status/sha_ok/error (account ids only); prints `SERVE PASS|FAIL`. PASS = every sample 200 with body sha256 equal to
   `account_cvs.sha256`, anonymous GET (no cookie) answers 401, 0 sessions left. Empty pool → FAIL. Exit 0 pass, 1 fail.

## Steps
1. Operator rule: every live run goes to `--target staging` first, in full, in this order; only then `--target production`:
   1. the live run (`--live`);
   2. `--verify --sample 500` (expect `VERIFY PASS`);
   3. a rerun that must show `linked` 0 (no-op, `already_linked` only);
   4. the serve check (`strategies_cv_serve_check.py --site --target`), final gate after verify + identity: samples N
      current-import CVs of active accounts, inserts a 10-minute `account_sessions` row each, GETs `/<site>/account/cv`
      with the `__Host-gj_acct` cookie, compares body sha256 to D1, deletes every session it made, and checks an
      anonymous request gets 401 (expect `SERVE PASS`).
2. Within a target: dry run (default) with `--limit 300`; then `--live --limit 5` canary; `--verify`; rerun the canary
   (expect `already_linked` only); then the full `--live` run and steps 1.2–1.4.
   Full run order per site: staging `--live`; staging `--verify --sample 500`; staging rerun that links 0; production
   canary `--live --limit` (100 IE, 2000 UK) + identity gate 3x `--sample 300` (expect PASS each time); production full
   `--live`; `--verify --sample 500`; identity gate; rerun that links 0.
   Identity on staging: valid on staging IE only with `--single-site`; not valid on staging UK (see Edge cases 7).
   On production run it without `--single-site`.
3. The staging Worker check targets the Pages hosts (`greenjobs-gj-stg-ie.pages.dev` and the UK equivalent); the
   `workers.dev` hosts now answer 301 to Pages and must not be used for the check.
4. Speed: ~8.8 PUT/s with 12 workers and 3 tokens (measured 2026-12-08; no 429 seen).
5. Staging IE evidence, 2026-12-08: outcomes linked 2 / already_linked 13302 / empty_file 69 / unreadable_source 3 /
   failed 0; unmatched `no_candidate_account_for_id` 108; verify PASS (sha sample 500, 0 mismatch); rerun no-op
   (already_linked 13304); Worker check 10/10.

6. Staging UK, 2026-12-08: staging's UK `account_sources` held synthetic source_ids (non-numeric), so every UK file
   was unmatched. Fix (operator-approved): remap staging's 147,847 UK candidate rows to production's numeric source_ids
   and cv_filenames in sorted order (scratch script, idempotent, rerun no-op). After the remap the plan matched:
   archive 80,059 (after excluding 13,484), accounts 74,689, files 79,017, unmatched 1,042.
7. A full UK dry run converts every file (~80 s per 1,000 accounts, ~100 min); run it in the background with a
   2-hour timeout, or skip to the canary once the plan counts match.

## Removing the Irish copies left under uk/ (tracker H35, 2026-12-29)
`ops/cv_duplicate_cleanup.py` (shared parts in `ops/cleanup_common.py`) deletes objects under `cv_inbox/uk/_unmatched/`
in `greenjobs-archive` that are copies of the Irish export under `cv_inbox/ie/_unmatched/`. The product bucket
`greenjobs-cvs` is not touched.
1. Dry run (default, about 8 minutes): `python3 execution/gtm_client_workflows/greenjobs_redesign/ops/cv_duplicate_cleanup.py`.
   It writes the exact list to `.tmp/greenjobs_ops/cv_duplicate_cleanup/list.json` and prints counts by reason.
2. An object is listed only if all hold, read live: its file belongs to an Irish candidate number; the `ie/` object of the
   same name has the same size and checksum; it is not part of the UK export; no key or path column of any table holds it.
3. The recorded names maps of 8-9 Dec were session files and are lost. Both lists are rebuilt from D1 `account_sources`:
   the archive name is `sha256("Cands/CV_<number>.<ext>")[:12]`. A recorded list can still be given with `--irish-list`.
4. Files whose number D1 has on neither board are left out (`not_on_irish_list`). `--include-unowned` lists them too; every
   other check still applies, and an object uploaded after the UK export began always counts as UK.
5. Delete: add `--execute --expect-count N --accept-rebuilt-list` (N from the dry run). It repeats all checks, then works in
   256 batches; before each batch it reads both copies and D1 again and checks that no backup or release runs.
6. It stops on the first unexpected answer. Run the same command again: finished batches are skipped. A new dry run is
   refused while a delete run is unfinished. R2 keeps no old versions: the `ie/` copy is the way back.

## Edge cases
1. D1 batch fails after the R2 PUT (after 10 tries with capped backoff on 429/5xx): the batch is recorded in the report
   (`failed_batches`), the run goes on, and exits 1 at the end; rerun re-PUTs the same key (idempotent) and inserts
   the row. An interrupted live run prints `RUN INTERRUPTED n/m files processed`.
4. No Cloudflare token in env → SystemExit; names map not equal to the archive listing → exit 2 with the four counts.
5. A file whose archive sha/size differs from the listing, or whose archive object is missing → `failed` (never aborts).
6. No `soffice`/`libreoffice` on PATH or conversion timeout (180 s) → conversion returns nothing → `failed`.
2. A migrated candidate's first upload demotes the import current row and prunes previous rows down to
   `ACCOUNT_CV_KEEP_VERSIONS - 1` (worker behaviour, routes.js upload).
3. `cv_filename` recorded but no file in the export: ie 8, uk 7 (2026-12-08); those accounts keep the
   "CV has not arrived yet" note unless another file of theirs was promoted.
7. Staging UK candidate accounts are synthetic: 0 of 147,847 staging UK emails overlap production, so a CV can never
   name its staging owner and the identity gate is invalid there (it would FAIL on match_rate). Staging IE accounts are
   real but shared with UK sources, hence `--single-site`. Production needs neither caveat.
8. Identity gate with fewer than 20 readable CVs in the sample (scanned/image PDFs count as `no_text`) → FAIL loud; raise
   `--sample`. `wrong_person` > 0 is never excused: fix the mapping before any further live run.
9. `TRIES` is 10 (~5 min capped backoff): production R2/D1 throttles longer than staging (29 batches failed at 6 tries).

## Contract
Idempotent; dry run by default; `--live` writes the `--target` (staging before production, always). Exit 1 if any
file failed or any D1 batch failed (also `--verify` FAIL), 2 if the names map does not match the archive listing exactly.

## Changelog
| Date | Change |
|------|--------|
| 2026-12-29 | `ops/cv_duplicate_cleanup.py`: dry-run-first removal of the Irish copies under `uk/` (H35). |
| 2026-12-08 | `strategies_cv_serve_check.py` added as the final gate (serve check): temp sessions, cookie GET of `/<site>/account/cv`, sha256 vs D1, anonymous 401, sessions cleaned up; `SERVE PASS\|FAIL`, exit 0/1. |
| 2026-12-08 | `strategies_cv_names.py` (names map from zip central directory via Range) and `strategies_cv_identity.py` (identity gate: `--single-site`, `--max-ambiguous` 0.01 with `blank_owner`/`same_first_name`, `wrong_person` must be 0) documented; `salvage()` closes truncated RTF, junk-prefixed PDF needs no `%%EOF`; new `unconvertible()` → `unreadable_source` for MZ, >=50% zeros, XPS, no signature (5105: 6 files); `TRIES` 10; full staging→production run order with canary + identity 3x300; staging UK accounts synthetic so identity invalid there. |
| 2026-12-08 | `--names` zip, `--exclude-keys`; staging UK synthetic-ID remap; dry-run duration. |
| 2026-12-08 | Required `--target staging\|production`; staging-first operator rule with Worker check on Pages hosts; failed D1 batches reported + exit 1; promote step repairs previous-only accounts; `salvage()` (RMS, junk-prefixed PDF, text as rtf/html/txt, small fragments); `to_pdf` separate outdir; proof block; staging IE evidence. |
