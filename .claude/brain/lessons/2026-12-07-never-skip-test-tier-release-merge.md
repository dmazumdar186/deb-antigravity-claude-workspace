---
id: 2026-12-07-never-skip-test-tier-release-merge
triggers: prod release merge deploy import smoke skip test
scope: all
strength: 2
status: active
created: 2026-12-07
confirmed: 2026-12-07
source:
supersedes:
---
Never skip any test tier before a release or merge: unit, integration, system, E2E, smoke, sanity, regression, performance, TDD and BDD all run and pass; a skipped tier is a failed release

Why: Operator 7 Dec 2026, GreenJobs CV import to prod: hard rule, never ever skip testing
