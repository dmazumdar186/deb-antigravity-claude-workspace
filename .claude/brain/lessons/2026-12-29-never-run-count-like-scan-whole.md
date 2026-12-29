---
id: 2026-12-29-never-run-count-like-scan-whole
triggers: production d1 count query live database overloaded table
scope: all
strength: 2
status: active
created: 2026-12-29
confirmed: 2026-12-29
source:
supersedes:
---
Never run a count or LIKE scan over a whole big table in the live GreenJobs D1; filter on an indexed column or count a staging copy

Why: 29 Dec 2026: a count over application_accounts (274,260 rows) overloaded the live database for two reads
