---
id: 2026-12-30-dispatching-greenjobs-staging-run-dispatch-greenjobs-ci
triggers: staging dispatch release branch greenjobs-ci promotable
scope: all
strength: 2
status: active
created: 2026-12-30
confirmed: 2026-12-30
source:
supersedes:
---
Before dispatching a GreenJobs staging run, dispatch greenjobs-ci on the release branch for that exact sha and run release_preflight.py with --require-ci

Why: Staging run 52726797792 (30 Dec 2026) stopped after a passing full smoke because greenjobs-ci never ran for the sha; same gate on 23 Dec
