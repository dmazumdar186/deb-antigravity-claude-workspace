# Release E (3bfc9093) live checks, 23-24 Dec 2026

Live sha: 3bfc9093dedf15dbded73739f9ca6cc767ad2803 (branch release/2026-12-23-rel-e-on-d). Rollback target: 68c23b94 (Release D).
Contents: editor defect B, editor provenance mark, test companies hidden by a shared name-prefix rule, tests. Analytics policy change left out (awaits operator's word).

## Pipeline
| Step | Run | Result |
|---|---|---|
| greenjobs-ci on the exact sha | 51450829557 | success |
| Staging, scoped lane | 51454430894 | success |
| Promote to production | 51458427988 | success |

## Post-release checks (where: LIVE)
| Check | Result |
|---|---|
| /api/health on greenjobs.ie and greenjobs.co.uk | both report release 3bfc9093dedf |
| IE staff sign-in (operator test address), started 23:05:26Z | PASS; /api/admin/jobs 200; used code refused on reuse (400) |
| UK staff sign-in, started 23:05:48Z (22 s after IE, not the same instant) | PASS; /api/admin/jobs 200; reuse refused (400) |
| Apply with CV, first attempt | FAIL rc 1: check crashed (missing output folder) before its close step |
| Apply with CV, second attempt 23:12:09Z-23:12:34Z | PASS: create 201, two applies 201, close 200, public read after close 410 (IE) / 404 (UK) |
| Application mails for the second attempt | 2 of 2 arrived (23:12:20Z, 23:12:31Z) |
| Leftover open test listing from the crashed attempt | visible on both boards about 23:10-23:25Z; closed via the staff close route (200); feeds then IE 165 / UK 171 with 0 test listings |
| Test-company fix, 3 ways (feed, desktop 1280, phone 390; /, /jobs, employers list) | 0 test-name hits; 12 page loads 200, 0 page errors |
| Fix code at the live sha | present: routes/board.js (isTestEmployer), render/sanitise.js (gje mark), test_employers.json |
| Page look, 10 pages x desktop 1366 / phone 390 | 20 of 20: 200, no sideways scroll, 0 broken images, 0 page errors, 0 failed requests |
| Live data recheck (location links, typed filter, map clicks, detail pages) | IE 13 checks, UK 10 checks; bad 0, non-GET 0 on both |

## Still open on live after E (measured 24 Dec, UK feed)
1. 6 UK-board jobs with an Irish location (Dublin x4 variants, Sligo, Galway) carry region "London". Stored data; needs 6 staff-console edits. Customer-visible.
2. 3 UK-board jobs "Ireland (nationwide)" carry region "Country" / regions "UK-wide / remote".
3. region differs from regions[0] on 81 IE + 36 UK jobs (H27 contract item).
4. Console message on every page: analytics script blocked by the content policy (fix held for the operator's word).

## Not proven
1. A real test company's page answering 404 (only a made-up slug tried).
2. A real employer whose name starts "Test" staying listed (none in live feeds; unit tests only).
3. Editor defect B on production (needs an authenticated editor session).
4. Existing candidates and employers sign in and see their data.
5. Screenshots of the sign-ins and of D's fixes were captured, not judged.
6. The apply check's own test employer name is not matched by the test-company rule, so its listing is public while open.
