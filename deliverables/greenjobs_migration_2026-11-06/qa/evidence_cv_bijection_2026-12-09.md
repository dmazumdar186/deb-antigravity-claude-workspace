# GreenJobs: CV 1:1 evidence (old candidate file to new account CV), 9 Dec 2026

Question: "If a candidate had 2 CVs on the old UK site and 2 on the old IE site, will they see all 4 on the matching sites? I need a guaranteed 1:1 match."

Method: every check below was read-only against production (D1 `80afd052`, R2 `greenjobs-cvs`, archive `greenjobs-archive`). Nothing was written. Scripts and raw outputs are in the session scratchpad `bij/` (`q.py`, `collect.py`, `heads.py`, `ana.py`, `extra.py`, `serve.py`, plus `ana.json` and `serve.json`). Only account ids are recorded; no names, emails or CV text.

## Verdict

1. **Data layer (one old file maps to one stored CV, on the right person): PROVEN for every file that could be stored.** There are 0 violations of any type across 93,543 source files and 90,901 stored rows.
2. **"The candidate sees all 4, each on its own site": NOT TRUE today. This is a code issue, not a data issue.**
   1. The account page shows one CV: the `current` one.
   2. Older imported CVs are stored but hidden (6,986 CVs across 6,214 accounts).
   3. An account is shared by both sites, so both sites show the same CV.
   4. The first new upload prunes the hidden imports down to 1.
3. **Live sign-in (B2): NOT PROVEN.** No real sign-in by emailed link has been done on the live site.

## 1. Source side: (old candidate id, CV file) pairs

The source is the archived export. Each file is named `CV_<CandidatePK>.<ext>` in the zip directory manifests (`names_ie.zip` and `names_uk.zip`, built from the zip central directories). Each file was checked two ways: the manifest against the live archive listing, and the zip-directory size against the archive object size.

| | IE (export 5104) | UK (export 5105) |
|---|---|---|
| Archive objects | 13,484 | 80,059 (excludes 13,484 IE copies, F2) |
| Manifest entries, equal to the listing | 13,484, yes | 80,059, yes |
| Zip size vs object size mismatches | 0 | 0 |
| Archive objects with sha256 metadata (HEAD) | 13,484 / 13,484 | 80,059 / 80,059 |
| Distinct old candidates | 13,160 | 75,690 |
| Candidates with more than 1 file | 318 (312 with 2, 6 with 3) | 4,107 (3,854 with 2, 245 with 3, 7 with 4, 1 with 5) |

The F2 duplicates were checked the same way. All 13,484 UK-prefix copies are byte-identical to IE: size equal 13,484 and sha equal 13,484. None of them is in the UK manifest.

The old platform held one `CVName` per candidate record (IMPORT_MAPPING.md, DATA_INVENTORY E33). The extra files in the export are earlier uploads, so they were never all shown together on the old profile.

## 2. Target side

| | Count |
|---|---|
| `account_cvs` rows | 90,910: 83,915 import/current, 6,986 import/previous, 8 upload/current, 1 upload/deleted |
| R2 objects under `accounts/` | 90,909 |
| Malformed import keys, or key not matching its account | 0 / 0 |
| Duplicate `store_key` | 0 (one R2 object per row; no object is shared) |

## 3. Bijection checks (counts, then ids)

**Forward check (each source file to its stored rows), using the rule `account_sources(site, candidate, CandidatePK)` → account, then key `import-<sha16>`:**

| Outcome | IE | UK |
|---|---|---|
| Exactly 1 row | 13,301 | 78,267 |
| Full sha equal to the archive | 13,010 | 77,006 |
| sha differs because the file was converted to PDF or salvaged (size in D1 = R2) | 291 | 1,261 |
| Empty file (0 bytes, nothing to store) | 69 | 737 |
| Unreadable source | 5 | 12 |
| No candidate account (no email or never imported) | 108 | 1,042 |
| Account deleted | 1 | 1 |
| **MISSING (0 rows) / MANY (2+ rows)** | **0 / 0** | **0 / 0** |

The rows reconcile with the source: 13,301 + 69 + 5 + 108 + 1 = 13,484 for IE, and 78,267 + 737 + 12 + 1,042 + 1 = 80,059 for UK.

**Reverse check (each import row back to its source files):**

1. 90,234 rows have exactly 1 source file.
2. 667 rows have 2 source files. In all 667, the same account had the byte-identical file on both IE and UK, and it is stored once. No content was lost: the file is the same one, and the account is the same.
3. 0 rows have no source (orphans).

**Other checks:**

| Check | Result |
|---|---|
| R2 object missing for a live row | 0 |
| R2 size differs from D1 | 0 (all 90,903 live rows) |
| R2 object with no D1 row | 0 |
| Deleted row whose object is still present | 0 |
| UK run ledger (47,234 linked entries) agrees with this mapping | 47,234 / 0 disagree |
| CV on the wrong candidate | 0 (every row is reached from its own CandidatePK) |

Same file on 2 or more accounts: 406 file contents, 829 rows. Each of those rows traces back to its own old candidate record, so this is 1:1 with the source. The old platform simply held the same file under 2 or more candidate records, plausibly the same person registered with two emails (not verified, since names and emails were not read):

1. 360 groups are within one edition.
2. 35 groups span both editions.
3. Each account has its own copy of the object.

**Served-bytes check** (read-only GET through the Cloudflare API, sha256 and size checked against D1): IN PROGRESS at 19:42Z: 2,999 of the first 3,000 sampled rows matched sha256 and size, 1 request errored (to retry); the run is throttled by the API rate limit and the final count will be added when it finishes. The sample covered every live row of the 6,212 accounts that have 2 or more imported CVs, plus a random 300 (seed 9).

Earlier gates (8 to 9 Dec, same pipeline):

1. Verify PASS for both editions.
2. Signed-cookie serve check: 10/10 per edition, with anonymous requests getting 401.
3. Text identity gate: 3 × 300 per edition, wrong_person 0.

The cookie serve check was not rerun today because it inserts session rows in D1.

## 4. Multi-CV candidates and people on both sites

| | IE | UK |
|---|---|---|
| Multi-file candidates with at least 2 storable files | 313 | 4,026 |
| Every storable file has its own row | 313 | 4,026 |
| Every row is live (not deleted) | 313 | 4,026 |
| All of a candidate's files are distinct content | 313 | 4,026 |
| Accounts holding CVs from 2 or more candidate ids on the same site | 0 | 0 |

People with CVs in both editions: 3,046 accounts. Their current CV comes from IE in 2,412 accounts, and from a file that is identical on IE and UK in 634.

In practice, the UK site shows the IE CV to those people. No dual account has a UK-only current CV (counted: 0); this is consistent with IE being linked first and the UK run adding its files as `previous`.

## 5. What the candidate actually sees (code path)

All references are to `platform_worker/src/accounts/routes.js`.

1. `summary()` (line 356) selects only the single `status='current'` row. `cv_versions` is counted but never shown.
2. The dashboard renders one "Stored: EXT, size, date, Download" link.
3. `cvDownload` and `currentCv` (lines 612-625 and 752) serve only the current row. There is no site filter, because `account_cvs` has no site column and one account spans both sites.
4. `cvUpload` (lines 576-590) demotes current to previous, then deletes previous versions beyond `ACCOUNT_CV_KEEP_VERSIONS=2`.

So, for the example candidate (2 UK files and 2 IE files, all different):

1. All 4 are stored on their one account. This is proven at the data level.
2. Both sites show the same single CV (the IE one).
3. The other 3 are hidden.
4. The candidate's first new upload deletes 2 of the hidden ones.

Across the platform: 83,917 accounts see 1 CV. 6,214 accounts have 6,986 imported CVs they cannot see.

## 6. Not proven, and the cheapest safe proof

1. **B2: a real person signs in on live and opens their CV.** Not done. The cheapest safe proof, at about 30 minutes and $0:
   1. Create a synthetic candidate in a throwaway old-format record with 2 IE files and 2 UK files and an operator `+alias` email.
   2. Run it through the real `accounts_import` and `strategies_cv_link` path against production.
   3. Sign in by emailed link from the alias inbox on both `/ie` and `/uk`.
   4. Record what is shown and downloaded.
   5. Delete the synthetic account afterwards.
   6. This needs the operator's go-ahead and the alias inbox.
2. **"All 4 visible, per edition" is not possible without a worker change.** The change would list every live CV, tag each with its source site (from `account_sources`), and stop the upload pruning of imported rows. It is a design decision for the operator.
3. **The original 5104 and 5105 zips are not on this machine.** The source side relies on the recorded zip-directory manifests, which agree 1:1 with the archive by name and size.
4. **Candidates with no account:**
   1. 108 IE and 1,042 UK files have no linked account.
   2. 806 files are empty.
   3. 17 files are unreadable.
   4. None of these can be shown to anyone, by design.
