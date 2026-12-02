# Staff console test on staging-gj, 2 Dec 2026 (Claude in Chrome steps, verified in staging D1)

Test job "GJ staging test - please ignore", posted from the IE console with both sites ticked, status Live.

| Step | IE | UK | D1 evidence |
|---|---|---|---|
| 4 Console sign-in (Access, One-time PIN) | PASS | PASS (reused session; unauthenticated /admin/ and /api/admin 302 to Access login, workers.dev 401) | curl 2 Dec ~19:35 UTC |
| 5 Post, both sites | PASS | PASS | two rows, source console, version 1, 18:13:13Z |
| 6 Public page | PASS | PASS | Chrome 19:13-19:14 |
| 7 Edit title (from IE console) | PASS | **FAIL** | IE version 2 18:14:11Z; UK unchanged version 1 |
| 8 Close (from IE console) | PASS, 410 | **FAIL**, 200 old title | IE closed 18:26:53Z; UK still live |
| 8b Close UK copy from UK console | n/a | PASS, 410 | UK closed 18:32:14Z, version 2 |

## Defect (open)
A job posted to both sites is stored as two unlinked rows (`ie:gj:<uuid1>`, `uk:gj:<uuid2>`). Edit and close
apply only to the copy on the console used. Workaround: manage each site's copy from that site's console.

## Note
Public job pages carry `s-maxage=300`: after a close, the edge can serve the old live page for up to 5 minutes
(seen: cache HIT, age 116 s, HTTP 200 after the row was deleted; cache-busted request 404).

## Cleanup
Both test rows deleted from staging D1 with their job_flags, job_facets, job_counters rows (2 each); audit_log
rows (5) kept as the record. After: 0 rows left, 209 live jobs (unchanged).

## Re-test on B3 `036a296b` (2 Dec, 22:1x-22:23 UTC, Claude in Chrome, verified in staging D1)

| Step | Result | D1 / HTTP |
|---|---|---|
| 1 Post, both sites | PASS, both View-live links absolute https | rows ie:gj:f7ddcb71-... and uk:gj:f7ddcb71-... (one shared uuid) |
| 2 Both public pages | PASS | 200 / 200 |
| 3 Edit title (IE console) | PASS, 2 View-live links | both rows same EDITED title |
| 4 UK console lists the edit | PASS | |
| 5 Close from IE | PASS | both 410; UK console shows closed |
| 6 Reopen from IE, close from UK | PASS | both 200, then both 410; D1 both closed 22:22:41Z, version 5 |

Plain URL after close: 410 from the edge at 22:23:30 (Chrome's earlier 200 was a cached copy, s-maxage 300 / max-age 60).
Cleanup: both rows deleted with job_flags, job_facets, job_counters (2 each); audit_log kept; 0 left, 209 live jobs.
Before this re-test, the B3 deploy had emptied the staging-gj Access vars (503 auth_unavailable on /admin); fixed by
cherry-picking cf3b67a3 (staging sections only) into B3 = 036a296b.
