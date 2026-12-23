# Evidence: release 3588272d (staff erase fix), live checks, 23 Dec 2026

All times UTC. No candidate details, account ids, tokens or sign-in codes are recorded here.

## Release

| Step | Run | Result |
|---|---|---|
| Earlier release 3e14b529 (staff erase work): scoped staging / promote | 51183235395 / 51187760225 | success / success (22 Dec) |
| Erase preview on production at 3e14b529 | staff erase route | FAIL: HTTP 500 on both boards for the one candidate with a record |
| Cause | read-only replay on production D1 | one query joined 6 SELECTs; D1 accepts 5 (probe on staging D1: 5 ok, 6 refused) |
| Fix 3588272d | 2 files: `platform_worker/src/accounts/erase.js`, one added guard test | erase tests 15 pass; the guard fails on the old code |
| Staging dispatch 1 | 51199836459 | refused at `authorize`: branch not in the allowlist |
| Allowlist PR #136 | checks 7/7, merged as 59bf5604 | text review 4 of 4 PASS in 1 round, 1 minor note left unapplied |
| Staging dispatch 2 | 51203869969 | refused at `authorize`: pinned tooling sha older than the allowlist merge |
| Staging dispatch 3 | 51204055968 | refused at Sanity: no CI run on the exact candidate sha |
| CI on 3588272d | 51207269831 | success |
| Scoped staging | 51209076280 | success |
| Promote to production | 51213222325 | success, about 01:05 |

Production is 3588272d8fe67860871cca9a52780d7fba71c77a. Rollback target is 3e14b529914f332073870449295acf7aa32cbe7b.

## Checks on production after the release (run from the session container)

| Check | Time | Result |
|---|---|---|
| IE staff sign-in (operator test address) | 01:05 | PASS: `/api/admin/jobs` 200, admin page 200, code replay refused (400) |
| UK staff sign-in (same address) | 01:05 | PASS: `/api/admin/jobs` 200, admin page 200, code replay refused (404) |
| Live apply with a CV, both boards | 01:09:13 to 01:09:39 | PASS: job create 201; IE apply 201; UK apply 201; close 200; public page after close IE 410, UK 404 |
| Apply notification mail in the inbox | 01:09:25 and 01:09:36 | PASS: 2 mails arrived (Gmail message ids 1a2a072304e1cc02, 1a2a0725a455fc51) |

Test items left in production by this check and the one on 3e14b529: 4 closed internal test jobs (2 per check, one per board), 4 application rows, 4 synthetic CV files, 4 notification mails and 7 sign-in code mails in the operator's own inbox.

## Candidate removal (ordered 21 Dec)

| Candidate | Preview | Apply | Re-check |
|---|---|---|---|
| A (request of 14 Dec) | IE: 404 no record. UK: 200, 1 active account, 1 application, 1 source row, 2 sign-in tokens, 11 profile fields | UK: 200, erased, status deleted | 404 on both boards |
| B (request of 17 Dec) | 404 on both boards; count-only reads on production D1 gave 0 in every table for the given address | nothing to erase | 404 on both boards |

Not checked: newsletter suppression for either candidate (separate system).
