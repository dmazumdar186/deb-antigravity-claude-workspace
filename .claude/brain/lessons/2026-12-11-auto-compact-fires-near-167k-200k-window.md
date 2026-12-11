---
id: 2026-12-11-auto-compact-fires-near-167k-200k-window
triggers: handoff compact context window tokens new session cap
scope: all
strength: 2
status: active
created: 2026-12-11
confirmed: 2026-12-11
source:
supersedes:
---
Auto-compact fires near 167k (200k window minus buffer), below the 170k handoff cap: at 150k commit a handoff file, push, give the operator the new-session prompt, and say if the session was compacted.

Why: 11 Dec 2026: operator found the session auto-compacting instead of opening new windows, burning tokens (screenshot 166.3k of 200k)
