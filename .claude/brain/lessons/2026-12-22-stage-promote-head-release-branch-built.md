---
id: 2026-12-22-stage-promote-head-release-branch-built
triggers: staging dispatch release candidate sha promote squash main release branch ancestor
scope: all
strength: 2
status: active
created: 2026-12-22
confirmed: 2026-12-22
source:
supersedes:
---
Stage and promote only the head of the release branch built on the live production sha; never the squash commit on main. Before any staging dispatch assert: git merge-base --is-ancestor <live_sha> <candidate_sha>.

Why: 21 Dec 2026: staged main squash b45d5205 instead of release head 3e14b529; 32 presentation checks failed and one staging run plus 14 hours were lost
