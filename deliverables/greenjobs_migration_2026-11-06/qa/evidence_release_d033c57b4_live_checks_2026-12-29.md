# Live checks: release d033c57b4 (job description files, form guard, account page spacing, mirror export key), 29 Dec 2026

Rollback target: `abd1bb2548aa543d13eeb4c3ce652dcbb2428792`. Staging run 52574054634: success, 73 PASS, 0 SKIP, 0 FAIL,
13 of 13 required cases. No backup was running at the promotion. Promotion 52580819092: success, 58 PASS lines, no SKIP,
no FAIL. Its case matrix had 8 rows: 2 executed and passed, 6 are not automated.

## Live, both boards (29 Dec, 18:09 to 18:30 UTC)
1. `/api/health`: release `d033c57b4bb177ac05f97a04dd1092ef8c065756`.
2. H14: `export_auth` PASS (without the key 401, with it 200). The promotion makes a fresh key, sets it on the live Worker
   and uses it for this check. The earlier key was already lost.
3. Staff sign-in on greenjobs.ie and greenjobs.co.uk: PASS (code mails 1a2c2fed89f10976, 1a2c2ffc1965f96d);
   `/api/admin/jobs` 200; a used code is refused with 400. Read-only console check: PASS on both.
4. GRE-6, ConservationJobs: 22 job cards, 200.
5. F5: test job on both boards, PDF attached by staff 200, public download 200 with identical bytes, link on both job
   pages; after closing the page answers 410 and the file 404.
6. Application with a CV on both boards: 201. Mails in the inbox: 1a2c3027c1eca804 (candidate, IE), 1a2c3027a8ea8734 and
   1a2c3027cf466857 (employer). The UK candidate's mail was filed as spam (H33).
7. H43: 10 account views at 1366 and 390 px: all 200, no sideways scrolling, no target too small; spacing good in 9.
8. Home and job pages show 161 (IE) and 167 (UK) live roles; 173 pictures on the job page, none broken.

## Found
1. The account pages say "0 live roles" in the footer (H44). Older than this release, so no reason to roll back.
2. "Hiring?" on the sign-in page is tight (H43).

## Not proven
An employer uploading a file on live; the staff form in a browser; Safari and Firefox; a rollback across a changed export key.
Uploaded files are not scanned for viruses.
