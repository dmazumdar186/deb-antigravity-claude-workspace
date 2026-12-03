---
id: 2026-12-03-rebuilding-lost-branch-worktree-run-git
triggers: lost branch, rebuild, worktree missing, handoff, in progress
scope: all
strength: 2
status: active
created: 2026-12-03
confirmed: 2026-12-03
source: 713ab4a (origin/greenjobs/commit-b53, pushed 2026-12-03T16:15Z by the parallel window)
supersedes:
---
Before rebuilding any 'lost' branch or worktree, run git ls-remote right then and ask the operator whether another window is still pushing; never rebuild work that may be in flight

Why: 3 Dec: commit-b53 was missing at session start, so a worker started rebuilding it while the operator's other window pushed 713ab4a minutes later; tokens wasted at 77% weekly
