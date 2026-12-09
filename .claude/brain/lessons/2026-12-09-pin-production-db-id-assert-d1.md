---
id: 2026-12-09-pin-production-db-id-assert-d1
triggers: d1 write, strategies_cv_link, cf.d1, production grant, employer_accounts
scope: all
strength: 2
status: active
created: 2026-12-09
confirmed: 2026-12-09
source:
supersedes:
---
Pin production DB_ID with an assert before any D1 write through strategies_cv_link.CF; the helper defaults to staging

Why: 9 Dec 2026: CHM login grant first ran on staging, wrote a stray audit_log row, 0 prod writes
