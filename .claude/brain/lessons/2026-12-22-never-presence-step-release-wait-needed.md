---
id: 2026-12-22-never-presence-step-release-wait-needed
triggers: wait, slot, wake, reminder, staging, message me, later
scope: all
strength: 2
status: active
created: 2026-12-22
confirmed: 2026-12-22
source:
supersedes:
---
Never make the operator's presence a step in a release: when a wait is needed, arm a background timer in the session that wakes it, and check that the wake mechanism really fires before relying on it

Why: 22 Dec 2026: asked the operator to send a message at 14:20 CET to start the GreenJobs staging run because a scheduled reminder could not wake the session; operator is not at the system all day
