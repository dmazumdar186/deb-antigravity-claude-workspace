---
id: 2026-12-22-dispatching-staging-run-list-limit-test
triggers: staging dispatch rate limit harness budget link cap re-run
scope: all
strength: 2
status: active
created: 2026-12-22
confirmed: 2026-12-22
source:
supersedes:
---
Before dispatching any staging run, list every limit the test harness itself consumes (rate limits, link caps, single-use sessions) and prove from a live read that the whole run fits inside each one; a run that cannot fit is not dispatched

Why: 22 Dec 2026 GreenJobs: 3 staging runs failed in one day with 0 passes; run 51068541394 failed on J5-NEG-003 because the harness spent the 5-per-10-minute apply budget, and it used up sign-in link slots until 18:13 UTC
