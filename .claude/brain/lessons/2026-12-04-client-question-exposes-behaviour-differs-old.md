---
id: 2026-12-04-client-question-exposes-behaviour-differs-old
triggers: client question, regression, explain, cv, logo, old site, reply
scope: all
strength: 2
status: active
created: 2026-12-04
confirmed: 2026-12-04
source: deliverables/greenjobs_migration_2026-11-06/qa/OPERATOR_DECISIONS_2026-12-04.md (ed8e16af)
supersedes:
---
When a client question exposes behaviour that differs from the old system, treat it as a regression bug (severity, fix, staging proof) before any reply; never explain a regression to a client as how it works

Why: 4 Dec 2026: a draft client reply explained that new-site applications never show CVs in the employer account (the old site stored them) and that a late-created employer has no logo, instead of fixing both; the operator flagged it as a P0 blocker.
