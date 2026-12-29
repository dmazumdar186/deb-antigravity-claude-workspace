---
id: 2026-12-29-limit-belongs-step-never-set-stop
triggers: cap, daily limit, run cap, mail run, cron, digest, shared flag, scheduled job
scope: all
strength: 2
status: active
created: 2026-12-29
confirmed: 2026-12-29
source:
supersedes:
---
A limit that belongs to one step must never set a stop flag shared by later steps; test each cap by using it up and asserting the later steps still run

Why: GreenJobs H39, 2026-12-29: the 50-a-day expiry reminder cap marked the shared mail run as full and the daily job alert digest silently did not run
