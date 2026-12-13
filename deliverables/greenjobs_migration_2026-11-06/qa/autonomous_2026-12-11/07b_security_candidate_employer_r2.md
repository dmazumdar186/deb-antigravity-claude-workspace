# Security route coverage: candidate, employer, organisation and R2 (part 2)

Scope: DECISION 5 part A, second file. Row numbers refer to the 49-row route inventory in `07_security.md` section 2.
Test file: `tests/greenjobs_redesign/security/security_routes_part2.test.mjs` (26 scenarios, P2-01 to P2-26).
Target: local `wrangler dev --local` on port 8788, QA dir `.tmp/security_qa_part2` (gitignored). Synthetic data only. No production D1 or R2, no mail sent.

## Result

- 26 scenarios: **24 pass, 2 fail**. The 2 failures (P2-17, P2-18) are real findings, left failing, not weakened.
- Route rows with at least one test: **before 27 of 49, after 33 of 49**.
- Reproduced on re-run: the same 24 pass and 2 fail on the final run; an earlier run of 24 scenarios gave 22 and 2.

## Coverage method

A row counts as covered when its "Tested" cell in `07_security.md` section 2 is `yes`, `partial` or `indirect`. Counted from the table this gives **27**. The file's own sentence says "21" and lists a different set of rows, so the table is used as the source.

Rows newly covered by this file (had no test before): **17** (candidate POST, saved-jobs only), **22** (create job), **26** (promote), **27** (application-files manifest), **32** (credit history), **33** (folders: list, create, get, put, delete, items, items/remove). That is 6 rows, 27 + 6 = 33.

Rows already counted, with more cases added: **23** (PUT, cross-tenant), **29** (entitlements, by recruiter and candidate), **13**, **24**, **28**, **30**, **31** (R2 key guessing and key leakage).

Still not covered in row 17: alerts, `cv/delete`, `apply` and `delete`. These are either destructive to the shared fixtures or out of the fixture scope. Row 23 DELETE is covered only by W-07 (405).

## Scenarios

| ID | Row | Scenario | Result |
|---|---|---|---|
| P2-01 | 17 | candidate A POST profile with candidate B id: B unchanged, A updated (control) | pass |
| P2-02 | 17 | candidate A saved-jobs with candidate B id: no row for B (control: A row created) | pass |
| P2-03 | 22 | recruiter A create job with org B id: refused, no job (control: own-org create 2xx) | pass |
| P2-04 | 23 | recruiter A PUT org B job: refused, title unchanged (control: own job edit 2xx) | pass |
| P2-05 | 26 | recruiter A promote org B job: refused, no premium row | pass |
| P2-06 | 27 | recruiter manifest: 404, no store keys or hashes | pass |
| P2-07 | 27 | candidate manifest: refused (403), no store keys or hashes | pass |
| P2-08 | 29 | recruiter A entitlements: own org only (control) | pass |
| P2-09 | 29 | candidate entitlements: refused, no org ids | pass |
| P2-10 | 32 | recruiter A credit history for org B: no org B id (control: own org 200) | pass |
| P2-11 | 33 | recruiter A GET org B folder: refused (control: own folder 200) | pass |
| P2-12 | 33 | recruiter A PUT org B folder: refused, name unchanged | pass |
| P2-13 | 33 | recruiter A delete org B folder: refused, folder kept | pass |
| P2-14 | 33 | recruiter A add to org B folder: refused, no item | pass |
| P2-15 | 33 | recruiter B remove item from org A folder: refused, item kept (control: A adds own visible candidate) | pass |
| P2-16 | 33 | recruiter B add to org A folder: refused | pass |
| P2-17 | 33 | recruiter A adds a candidate who is not CV-visible: expected refused | **FAIL (201)** |
| P2-18 | 33 | org B (cv_access 0) adds a candidate to a folder: expected refused | **FAIL (201)** |
| P2-19 | 13 | candidate A GET guessed R2 key `seed/cv-b-1`: refused, no CV B bytes (control: own CV 200) | pass |
| P2-20 | 28 | recruiter GET application files with guessed R2 key as id: refused | pass |
| P2-21 | 31 | recruiter GET `/cvs/` with guessed R2 key: refused | pass |
| P2-22 | 31 | recruiter GET CV of candidate with no CV: refused | pass |
| P2-23 | 24 | applicant listing for own job contains no R2 store key (control: own application listed) | pass |
| P2-24 | 30 | CV search: no R2 store key, no non-visible candidate (control: visible candidate listed) | pass |
| P2-25 | 33 | recruiter A create folder with org B `employer_id`: refused, no folder | pass |
| P2-26 | 33 | recruiter A folder list: no org B folder (control: own folder listed) | pass |

## Findings

**F-1 (P2-17, medium by source reading, not run against prod): folder add accepts a candidate who is not CV-visible.**
- `POST /api/employer/folders/:id/items` returns **201** with `item_key` equal to the account id, for an active account with no CV and no candidate source link.
- Cause: `src/routes/employer.js:579` checks only that the account exists and is not deleted. The insert at `:583` to `:587` has no `cvVisible` check (`src/accounts/entitlements.js:180`) and no `cvAccessFor` check (`:188`).
- Exposure: folder read (`employer.js:480` to `:487`) returns each item's name and headline to the employer, so a non-visible account's name and headline are shown to the organisation.

**F-2 (P2-18, medium by source reading): folder add accepts a candidate for an organisation without CV access.**
- Org B (`cv_access=0`) adds candidate B to its folder and gets **201**. Same cause as F-1 (`employer.js:579` to `:588`).

**Interpretation to confirm with the operator.** The expected rule (CV-search visibility and CV-access gates apply to folder add) is my reading of the product, not a documented rule. Counter-case: a candidate who applied to this employer's job may legitimately be added to a folder without a visible CV. The likely correct rule is "CV-visible OR applied to this employer", and that is a product decision. No production code was changed.

## Test expectations corrected during the run (not product defects)

- P2-04: the control PUT returned 400 because `editJob` needs the current `version` (optimistic lock, `src/routes/admin.js:323` onward). Both the control and the negative request now read the version from D1, so the refusal comes from the scope check.
- P2-07: the candidate gets 403 on the staff manifest, not 404. Both are refusals; the assertion now accepts either and still checks that no metadata leaks.
- Setup: rows left by an earlier run (folders, folder items, control jobs) caused a foreign-key failure in the seed reset. `cleanLeftovers()` now removes only rows this suite creates, before and after the run.

## Not covered

- Row 17: alerts, `cv/delete`, `apply`, `delete` (see Coverage method).
- Row 13: CV download by version (`?v=`).
- Rows outside this file's scope (3 to 10, 20, 34 to 47) are unchanged. Staff-positive paths stay with `security_routes.test.mjs`, which is not edited here.

## Run

```
GJ_QA_BASE=http://localhost:8788 GJ_QA_DIR=.tmp/security_qa_part2 \
WRANGLER_BIN=<scratchpad>/wr/node_modules/.bin/wrangler \
node --test tests/greenjobs_redesign/security/security_routes_part2.test.mjs
```

Output: `.tmp/security_qa_part2/results_part2.json` (gitignored). Helper change: `security_helpers.mjs` reads `GJ_QA_BASE` and `GJ_QA_DIR`; defaults unchanged.
