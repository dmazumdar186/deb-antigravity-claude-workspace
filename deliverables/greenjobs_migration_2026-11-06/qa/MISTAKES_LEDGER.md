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
