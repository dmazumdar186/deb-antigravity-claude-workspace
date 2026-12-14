# GreenJobs mistakes ledger

One row per mistake. A row closes only when a CODE gate (test, hook, release check) would now stop it, not a note.
Gate column says which kind protects it today: CODE (enforced), HOOK (injected text, can still be ignored), NONE.

| # | Date | Mistake | Cost | Gate now | Kind |
|---|---|---|---|---|---|
| 1 | 6 Dec | Asked operator to copy Cloudflare secrets into GitHub though they were in the env | operator time, trust | STANDING.md rule 1 | HOOK |
| 2 | 6 Dec | Said "not in the mailbox" for the Strategies CV link; Keith's Drive share (forwarded 13:34Z) was there | A1 nearly missed before 10 Dec deletion | STANDING.md rule 4 | HOOK |
| 3 | 6 Dec | Called staging "green" as if it proved prod; staging has 3 accounts, no Access, mail dry run | false confidence | STANDING.md rule 2 | HOOK |
| 4 | 6 Dec | Blamed admin 500 on the new build; same 500 hits the live version (5 Dec) | wrong rollback rationale | admin_jobs_prod_p0.test.mjs (plan + prod vars) | CODE |
| 5 | 3-6 Dec | CI red on main 72.9 h (SAST + 3 stale apply tests) while deploys continued by hand | bugs shipped unchecked | release.py verify_ci_green (fail closed, exact sha) | CODE |
| 6 | 25 Nov-6 Dec | cd-staging 0/147 success, promote never ran; prod deployed by hand | no pipeline gate | release.py gate only; workflow still broken | NONE |
| 7 | 3-6 Dec | Tracker and severity matrix not updated with evidence | operator cannot see status | STANDING.md header | HOOK |
| 8 | 3 Dec | Reply said CVs arrive attached while new-site CVs were not stored until 4 Dec | client told something untrue | redteam gate (facts traced) | HOOK |
| 9 | 3-6 Dec | 4 promises in sent mail not kept (Copy confirm, 7A walk-through, CV-required notice, AWS guide) | client trust | STANDING.md rule 6 | HOOK |
| 10 | 4 Dec | Staff locked out (Access state > 512 chars, CSP redirect) | staff blocked | unit tests with real-length state | CODE |
| 11 | 3 Dec | CVs not visible to employers (CV_STORAGE attach) | P0 | tests on stored CV + live apply E2E | CODE |
| 12 | 6 Dec | No logo upload exists; never surfaced as a gap | client expectation | tracker row needed | NONE |
| 13 | 6 Dec | Monitoring and backup workflows never ran (GREENJOBS_MONITOR_READY unset) | no alerting | NONE | NONE |
| 14 | 8 Dec | staging-gj smoke Access secret stored nowhere (GitHub secrets write refused by the cloud proxy, env vars plain text), so the GRE-4 release could not run its full smoke | GRE-4 release ~6 h late | cloud_release.sh stage rotates the staging-only token per run, memory only, probes IE/UK 200 | CODE |
| 15 | 8 Dec | Release paused for the operator's "GO" on a transient Cloudflare 971 throttle, after the operator had said keep going | ~15 min idle, operator stuck | 971 backoff in cloud_release.sh (rotate, ledger push/pull); brain lesson | CODE |
| 16 | 9 Dec | Journey testing reported as finished to the operator while tracker B1 had 71/97 matrix cases never run on live; staging has 3 accounts vs ~171k live (C2 open), no daily live E2E (C5 open). GRE-5 (editor) and GRE-6 (empty ConservationJobs) then reached the client | client trust, contractual risk | live read-only sweep of every public page vs D1 counts started 9 Dec; brain lesson (coverage reported only as executed/enumerated); C2/C5 P0 | PARTIAL |
| 17 | 10 Dec | Company Edit / Disable / Enable handed to the operator for QA while refused on staging (encoded company id not decoded before the route match; missed twice) | operator QA time, quality rated 2-3/10 | real-browser journey test against the real Worker (companies_journey_browser.test.mjs); straight, edge, boundary and negative cases before any hand-over (brain lesson) | CODE |
| 18 | 10 Dec | QA link sent without the list of staging vs production differences; "97 journeys" quoted as covered when the last real run was 69 PASS, 33 FAIL, 84 BLOCKED | operator misled on coverage | every QA link carries the differences list; counts quoted only from a run of that day (brain lessons) | PROCESS |
| 19 | 11 Dec | Two refused promotes (uncommitted hook-written log; then the 97/97 gate) made cloud_release.sh roll production back to the release before the live one: live was one release behind for about 10 min (00:52-01:02 CET), then restored by hand | production regression window ~10 min | restore hook-written files in the same command as a deploy and read the first log lines (brain lessons); cloud_release.sh must not roll back when the promote refused before deploying (H3 open) | PARTIAL |
| 20 | 11 Dec | Stale job count reported to the operator as "home shows 138 while live is 143": visitors saw 143 (the browser corrects it); only the page source, title and description kept the build-time number | wrong problem statement to the operator | the count is now stamped into every static page as it is served (live_stamp.js, H1); report what a real browser shows, not raw HTML | CODE |
| 21 | 3-14 Dec | Country switch on Worker-rendered account pages linked to the stale Pages copy of the other edition on the SAME host; sign-in there returned 405. No test, smoke or acceptance check followed the switch from an account page or posted to the form it lands on (tests ran without CANONICAL_ORIGIN; prod smoke hits the apex, GETs only) | P0: some UK/IE sign-ins failed; count unknown (no Pages logs) | signin_405_switch.test.mjs (red/green, runs in CI); live smoke gate pending | PARTIAL |
