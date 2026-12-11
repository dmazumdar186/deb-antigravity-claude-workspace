# Release 78e6043: live feature checks and journey runs, 11 Dec 2026

All checks below ran on LIVE (www.greenjobs.ie, www.greenjobs.co.uk), read only, 09:05 to 09:13 UTC 11 Dec 2026,
unless a line says "test site". No production data was written by these checks.

## Released commits (previous production version ddfad5a9, now 78e6043)
1. 982749f, 43f5d7c: employer pages, employers index, home page Latest roles and hiring strip come from live data.
2. ab350e8, ba5b1d9, 755aa57: staff-uploaded employer logos. Create company takes an optional logo (PNG, JPEG or WebP, up to 1 MB); "Company logo (add or replace)" for an existing company. Logo shown on the company's jobs and employer page.
3. 109340e, 8ae0866, 8ed9878: staff Companies page: list and search, Edit, Disable and Enable.
4. 519712c: GRE-6 ConservationJobs: the jobs-list filter matches the server search exactly.
5. 143f144, 4c2696d, 6aedac4, 440f434, c403bf3, 7d7907f: GRE-5 job description editor fixes (cursor position, undo, no raw codes, spacing; old descriptions with a cut-off formatting tag keep their text).
6. dbbf575: GRE-10 LinkedIn group link in the footer; GRE-9 rates and job-details email addresses shown as text with a Copy button on the employers page.
7. 257510f: sign-ups download counts people who opted in to the newsletter on the old site.
8. 2c94340: the employer name on a job page links to its company page; the "Hide closed roles" option (it had no effect) is removed.
9. 07fcabb: home page job counter shows the live number of jobs; it can lag by up to 5 minutes.

## Live results (PASS unless stated)
1. Home pages IE and UK: HTTP 200; footer has linkedin.com/groups/2052280/; "Hide closed roles" absent.
2. https://www.greenjobs.ie/ie/employers/arbtech/ and https://www.greenjobs.co.uk/uk/employers/arbtech/: HTTP 200; IE page shows "2 live roles".
3. Employers page Copy buttons present: IE 3, UK 4. Presence only; the click was not tested on live.
4. Jobs list, sector "Ecology, nature recovery & biodiversity": IE 20 roles of 143; UK 31 roles of 152. https://www.conservationjobsuk.com/ answers 301 to https://www.greenjobs.co.uk/uk/jobs/ with that sector filter, and the page lists roles.
5. A job page carries a link to its employer page on both sites.
6. Job counter: IE 143, UK 152, equal to /api/stats at the same moment (evidence_release_78e6043_live_checks_2026-12-11.md).
7. Staff, signed in on both sites: the staff Accounts page /admin/accounts HTTP 200, shows "Create company" and 2 logo file inputs; the staff Companies page /admin/companies HTTP 200, 50 rows, 50 Edit buttons, 1 Enable button (one company is currently disabled on each site); /api/admin/companies 200; /api/admin/jobs 200; sign-ups download /api/admin/signups.csv 200, columns email,name,site,signed_up_at.
8. NOT checked on live today: creating, editing, disabling or enabling a company (writes to production), a logo upload, the editor itself, the Copy button click. These are covered by the automated suite on this code and by the test-site run before release.

## Journey runs, 11 Dec (matrix of 97 cases, 186 rows = case x site)
1. Live, read-only cases: 26 rows run, 24 PASS, 2 FAIL, 0 BLOCKED.
   FAIL J3-SEARCH-001 IE and UK: keyword "engineer" count on the page differs from the independent recount (IE 99 vs 84, UK 97 vs 79). Defect candidate, not investigated.
2. Test site, read-only cases: 26 rows run, 18 PASS, 6 FAIL, 2 BLOCKED.
   FAIL J3-SEARCH-001 IE, UK (same count mismatch: 88 vs 69, 28 vs 19). FAIL J6-UX-001 and J6-SMOKE-001 IE, UK: /admin/ on the test site does not hand over to the sign-in gate the way production does (test-site difference, not a production fault; live passed both). BLOCKED J3-SEARCH-003 IE, UK: no closed job on the test site to check.
3. Test site, sign-in, CI and write cases: 45 rows run, 21 PASS, 21 FAIL, 3 BLOCKED.
   FAIL, needs a staff identity on the test site: J1-SIGNIN-007, J1-SIGNIN-012, J1-ACCOUNTS-007, J1-PERM-001 (IE, UK). FAIL "create tagged draft job: HTTP 400": J1-LIST-001 (IE, UK), defect candidate, not investigated. FAIL, feature not built: J1-ACCOUNTS-003, J1-ACCOUNTS-004 (admin report), J2-JOBS-006, J4-ONBOARD-003 (card payment). FAIL, needs an application without a CV: J2-APPS-002 (IE, UK). FAIL J6-REGR-001: no daily production regression is scheduled.
4. Still manual: 59 cases (40 that write on the test site, 19 that need an inbox). No runner exists for them.
