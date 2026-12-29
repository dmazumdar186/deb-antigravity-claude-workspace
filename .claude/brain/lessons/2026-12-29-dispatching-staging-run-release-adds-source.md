---
id: 2026-12-29-dispatching-staging-run-release-adds-source
triggers: staging dispatch, release impact, new source file, preflight, greenjobs release
scope: all
strength: 2
status: active
created: 2026-12-29
confirmed: 2026-12-29
source:
supersedes:
---
Before dispatching a staging run whose release adds a source file, map the file in BOTH deploy/release_impact_map.json and deploy/release_impact.json and run release_preflight.py locally until PASS

Why: Staging run 52569629873 was refused in preflight on 2026-12-29: two new Worker files were mapped in only one file
