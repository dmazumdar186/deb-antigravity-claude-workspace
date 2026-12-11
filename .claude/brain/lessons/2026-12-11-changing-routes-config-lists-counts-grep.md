---
id: 2026-12-11-changing-routes-config-lists-counts-grep
triggers: route wrangler config count pinned test full suite
scope: all
strength: 2
status: active
created: 2026-12-11
confirmed: 2026-12-11
source:
supersedes:
---
Before changing routes, config lists or counts, grep the tests for the pinned number or list and run those files first; start the full suite only after they pass.

Why: 11 Dec 2026 GreenJobs: 4 new Worker routes broke 2 tests pinning 62 routes and the staging include list; a 10-minute full run was wasted
