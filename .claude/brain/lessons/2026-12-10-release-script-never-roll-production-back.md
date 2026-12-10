---
id: 2026-12-10-release-script-never-roll-production-back
triggers: rollback, release script, gate, promote, cloud_release
scope: all
strength: 2
status: active
created: 2026-12-10
confirmed: 2026-12-10
source:
supersedes:
---
A release script must never roll production back when it refused before deploying anything; test the refuse path.

Why: GreenJobs 11 Dec 2026: gate refusal rolled live back to the noon build for 15 minutes plus
