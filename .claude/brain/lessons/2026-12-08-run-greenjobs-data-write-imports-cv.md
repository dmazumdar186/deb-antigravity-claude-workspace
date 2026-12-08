---
id: 2026-12-08-run-greenjobs-data-write-imports-cv
triggers: production, import, link, backfill, staging, d1, r2, greenjobs
scope: all
strength: 2
status: active
created: 2026-12-08
confirmed: 2026-12-08
source:
supersedes:
---
Run every GreenJobs data write (imports, CV links, backfills) on staging-gj in full first: live run, verify, rerun no-op, Worker check; only then production

Why: 8 Dec 2026: strategies_cv_link IE was started straight on production; operator: 'Don't skip staging'
