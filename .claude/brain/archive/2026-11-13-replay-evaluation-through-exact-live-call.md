---
id: 2026-11-13-replay-evaluation-through-exact-live-call
triggers: eval, benchmark, replay, metrics, recall, precision, evaluator
scope: all
strength: 2
status: archived
created: 2026-11-13
confirmed: 2026-11-13
source: f12b5c2
supersedes:
---
Trust eval numbers only after replaying through the exact live call path, same exclusions and session state

Why: 2026-11-13 brain eval let always-loaded core lessons compete for per-prompt slots the live hook excludes; 32 of 51 hits in a replay were core, hiding weak recall.
