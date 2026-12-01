---
id: 2026-11-30-run-redteam-ground-exactly-once-round-1
triggers: redteam ground round cap, ground twice, status email gate, redteam, red team, red-team, verdict, lens verdict, record the verdict, provenance, transcript_final_text, redteam_gate, transcript, hash mismatch, hand-back, sha256sum, sha, draft sha, hash, lens brief, redteam_gate.py, stale, record, refused as stale
scope: all
strength: 2
status: active
created: 2026-11-30
confirmed: 2026-11-30
source: execution/infrastructure/redteam_gate.py
supersedes: 2026-11-21-brief-redteam-lens-round-1-attachment, 2026-11-21-save-redteam-lens-verdict-own-transcript, 2026-11-22-bind-lens-briefs-own-hash-python3
---
Redteam: run ground once before round 1; brief every lens with every attachment and the gate's own sha (redteam_gate.py sha); save each verdict from its own transcript (subagent_final_text), never retyped

Why: 30 Nov GreenJobs status email: a second pre-lens ground run consumed round 2, so the gate refused the real round 2 after the lens fixes
