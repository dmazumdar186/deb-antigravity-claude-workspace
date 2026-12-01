---
id: 2026-12-01-cutover-plan-trace-write-path-staff
triggers: cutover, switch day, dns flip, freeze, final export, downtime, floor walk, go-live
scope: all
strength: 2
status: active
created: 2026-12-01
confirmed: 2026-12-01
source:
supersedes:
---
In every cutover plan, trace each write path (staff, customers, candidates) from the final export to the DNS flip plus TTL, prove nothing is lost or blocked, and live-test every access the plan assumes after DNS moves

Why: 1 Dec 2026: GreenJobs runbook had a posting freeze and a 75-min unsynced window (08:15 export to 09:30 flip) and assumed staff console access; operator rule since day 1: no downtime
