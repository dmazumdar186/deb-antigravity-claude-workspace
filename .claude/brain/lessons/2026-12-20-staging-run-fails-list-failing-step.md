---
id: 2026-12-20-staging-run-fails-list-failing-step
triggers: staging failed, blocker, promote, verify-promotable, what blocks
scope: all
strength: 2
status: active
created: 2026-12-20
confirmed: 2026-12-20
source:
supersedes:
---
When a staging run fails, list every failing step and every promote precondition it breaks before telling the operator what blocks the release; never name one blocker from a partial read.

Why: 20 Dec 2026: told the operator only the red trusted-ci blocked promote on run 50606265896; the Sanity verify-promotable step had also exited 3 (no greenjobs-ci run for the sha).
