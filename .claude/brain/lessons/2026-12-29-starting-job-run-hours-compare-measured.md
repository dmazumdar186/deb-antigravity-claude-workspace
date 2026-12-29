---
id: 2026-12-29-starting-job-run-hours-compare-measured
triggers: background job, long deletion, time limit, bulk run
scope: all
strength: 2
status: active
created: 2026-12-29
confirmed: 2026-12-29
source:
supersedes:
---
Before starting a job that may run for hours, compare its measured rate with the harness time limit (background max 2 h) and split it into resumable parts that each fit.

Why: 2026-12-29: deletion of 13,376 duplicate CV copies was stopped by the 2 h limit at 9,264 and had to be resumed
