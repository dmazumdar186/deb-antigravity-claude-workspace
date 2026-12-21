---
id: 2026-12-21-build-features-parallel-own-branch-worktree
triggers: release, gate, parallel, staging, deploy, ship
scope: all
strength: 2
status: active
created: 2026-12-21
confirmed: 2026-12-21
source:
supersedes:
---
Build features in parallel (own branch + worktree each); release one at a time via a queue, each rebased on the live sha and passing its own impact-scoped gate (block only on live PASS -> FAIL)

Why: 21 Dec 2026 GreenJobs: one global 97-case gate failed the erase release on 10 pre-existing failures; operator asked for Google/Meta style parallel build
