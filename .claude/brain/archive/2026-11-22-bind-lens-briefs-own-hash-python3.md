---
id: 2026-11-22-bind-lens-briefs-own-hash-python3
triggers: redteam, red team, sha256sum, sha, draft sha, hash, lens brief, redteam_gate.py, stale, record, refused as stale, lens
scope: all
strength: 2
status: archived
created: 2026-11-22
confirmed: 2026-11-22
source:
supersedes:
---
Bind lens briefs to the gate's own hash: python3 execution/infrastructure/redteam_gate.py sha --draft <file>, never sha256sum (the gate normalises text).

Why: 2026-11-22: 16 round-2 verdicts carried sha256sum hashes and the record step refused them all as stale.
