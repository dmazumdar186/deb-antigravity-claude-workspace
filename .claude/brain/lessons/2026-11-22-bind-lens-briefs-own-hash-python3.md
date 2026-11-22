---
id: 2026-11-22-bind-lens-briefs-own-hash-python3
triggers: redteam sha draft-sha lens brief record
scope: all
strength: 2
status: active
created: 2026-11-22
confirmed: 2026-11-22
source:
supersedes:
---
Bind lens briefs to the gate's own hash: python3 execution/infrastructure/redteam_gate.py sha --draft <file>, never sha256sum (the gate normalises text).

Why: 2026-11-22: 16 round-2 verdicts carried sha256sum hashes and the record step refused them all as stale.
