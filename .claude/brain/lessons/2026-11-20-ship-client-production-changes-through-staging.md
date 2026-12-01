---
id: 2026-11-20-ship-client-production-changes-through-staging
triggers: deploy, production, prod, staging, ci/cd, go live, push live, push to production, rollback, hotfix, promote, live site, merge to main, tests pass, republish, preview site, ci green, release
scope: all
strength: 3
status: active
created: 2026-11-20
confirmed: 2026-11-26
source: 4d4e57b (earliest commit holding this lesson in a shallow clone)
supersedes:
---
Ship client production changes only via staging and CI/CD gates (tests, staging e2e, approved promote, recorded rollback)

Why: GreenJobs 2026-11-20: operator required staging and a CI/CD pipeline; nothing unchecked on a client's live production.
