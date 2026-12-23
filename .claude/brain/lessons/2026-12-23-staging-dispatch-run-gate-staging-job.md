---
id: 2026-12-23-staging-dispatch-run-gate-staging-job
triggers: staging dispatch pre-dispatch proof impact unmapped release gate
scope: all
strength: 2
status: active
created: 2026-12-23
confirmed: 2026-12-23
source:
supersedes:
---
Before any staging dispatch, run every gate the staging job runs offline against the candidate at the pinned tooling sha, including the maintenance gate's impact check on its own map, not only the scope planner

Why: 23 Dec 2026: Release C staging run 51329847231 failed on 3 files unmapped in release_impact.json; pre-dispatch proofs covered only release_impact_map.json; cost one ~27 min run
