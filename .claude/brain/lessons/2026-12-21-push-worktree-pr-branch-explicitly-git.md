---
id: 2026-12-21-push-worktree-pr-branch-explicitly-git
triggers: push worktree branch pr head merge main
scope: all
strength: 2
status: active
created: 2026-12-21
confirmed: 2026-12-21
source:
supersedes:
---
Push a worktree to its PR branch explicitly (git push origin HEAD:<pr-head-ref>), never bare HEAD, since local branch names can differ

Why: 21 Dec: bare 'git push origin HEAD' from wt_erase2 created stray branch gj-erase-merge instead of updating PR #120
