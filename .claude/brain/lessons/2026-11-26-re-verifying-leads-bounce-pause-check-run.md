---
id: 2026-11-26-re-verifying-leads-bounce-pause-check-run
triggers: bounce, instantly, paused, reoon, bounce rate
scope: all
strength: 2
status: active
created: 2026-11-26
confirmed: 2026-11-26
source: 31e882e9
supersedes:
---
Before re-verifying leads after a bounce pause, check the run log and bounce timestamps; leads already kept as main by a prior run need no new Reoon spend, and a fresh cloud container has no .tmp cache

Why: 2026-11-26 NY campaign: bounce_fix refused at 100% unverified only because the cloud .tmp cache was missing
