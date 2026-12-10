---
id: 2026-12-10-6th-greenjobs-staging-smoke-24-h
triggers: staging smoke 429 account_sign_in_link rate_limited
scope: all
strength: 2
status: active
created: 2026-12-10
confirmed: 2026-12-10
source:
supersedes:
---
Before a 6th GreenJobs staging smoke in 24 h, check the smoke account's sign-in tokens on staging D1 (cap 6/day, 3/hour); clear only that synthetic account's staging tokens, never the cap or smoke.py

Why: 10 Dec 2026: 7th staging run on ddfad5a9 failed account_sign_in_link with 429 after 6 runs that day; cost one 15-min re-run
