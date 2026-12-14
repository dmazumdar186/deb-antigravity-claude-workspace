---
id: 2026-12-14-run-redteam-ground-final-complete-draft
triggers: redteam ground round cap placeholder draft sha
scope: all
strength: 2
status: active
created: 2026-12-14
confirmed: 2026-12-14
source:
supersedes:
---
Run redteam ground only on the final, complete draft: each distinct sha grounded on a draft path counts as a review round, so wording passes and placeholders burn the 2-round cap before any lens runs

Why: 14 Dec 2026: defect A PR body and PR #60 SAST comment each hit the round cap from pre-lens ground iterations (336f44dd35c7/8e406b89c569, df4144546940/929f73771452) with zero lens rounds
