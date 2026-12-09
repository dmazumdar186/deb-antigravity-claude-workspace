---
id: 2026-12-09-production-alert-names-record-pending-company
triggers: pending company, duplicate, self-registration, parked, alert
scope: all
strength: 2
status: active
created: 2026-12-09
confirmed: 2026-12-09
source:
supersedes:
---
When a production alert names a new record (pending company, duplicate, failed job), log it in the tracker the same turn with its live impact checked in code, even if the fix is parked for the operator

Why: 9 Dec 2026: CHM duplicate company uk:gj:7efbea8d seen and parked but never logged; it blocked new job posts (createOwn 400) and the operator had to ask
