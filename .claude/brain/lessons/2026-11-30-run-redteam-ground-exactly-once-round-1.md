---
id: 2026-11-30-run-redteam-ground-exactly-once-round-1
triggers: redteam ground round cap, ground twice, status email gate
scope: all
strength: 2
status: active
created: 2026-11-30
confirmed: 2026-11-30
source:
supersedes:
---
Run redteam_gate.py ground exactly once before the round-1 lenses; fix grounding hits inside that same round, because every ground call counts as a round toward the 2-round cap

Why: 30 Nov GreenJobs status email: a second pre-lens ground run consumed round 2, so the gate refused the real round 2 after the lens fixes
