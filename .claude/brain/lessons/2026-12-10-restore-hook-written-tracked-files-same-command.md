---
id: 2026-12-10-restore-hook-written-tracked-files-same-command
triggers: deploy, promote, release, dirty tree, uncommitted
scope: all
strength: 2
status: active
created: 2026-12-10
confirmed: 2026-12-10
source:
supersedes:
---
Restore hook-written tracked files in the same command that starts a deploy, and read the first lines of the deploy log before reporting it as running.

Why: GreenJobs 11 Dec 2026: dirty tree refused the promote and the script rolled production back one release
