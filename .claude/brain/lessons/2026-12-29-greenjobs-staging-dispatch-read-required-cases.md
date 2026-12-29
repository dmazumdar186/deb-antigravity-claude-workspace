---
id: 2026-12-29-greenjobs-staging-dispatch-read-required-cases
triggers: staging run dispatch mint session identity case j1-signin-007 wrangler r2 handoff
scope: all
strength: 2
status: active
created: 2026-12-29
confirmed: 2026-12-29
source:
supersedes:
---
Before a GreenJobs staging dispatch, read the plan's required cases; if an identity case (e.g. J1-SIGNIN-007) is listed, mint the session into R2 first and see rc=0 (npm ci in platform_worker first).

Why: 2026-12-29: release 3 staging run 52484302350 was dispatched without the staff session J1-SIGNIN-007 needs; the late mint then failed because wrangler was not installed, after the emailed code was already used.
