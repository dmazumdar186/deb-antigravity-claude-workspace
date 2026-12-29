---
id: 2026-12-29-dispatching-greenjobs-promotion-fill-input-staging
triggers: greenjobs promotion, dispatch promote, tooling_sha
scope: all
strength: 2
status: active
created: 2026-12-29
confirmed: 2026-12-29
source:
supersedes:
---
Before dispatching a GreenJobs promotion, fill every input the staging run used, incl. tooling_sha = the staging run's head_sha; an empty one is refused

Why: 29 Dec 2026: promotion 52510471623 refused in verify, tooling_sha left empty; nothing deployed
