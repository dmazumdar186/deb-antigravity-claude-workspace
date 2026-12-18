---
id: 2026-12-02-editing-rewording-lessons-re-run-brain-eval
triggers: brain lesson reword eval labels precision regress
scope: all
strength: 2
status: active
created: 2026-12-02
confirmed: 2026-12-02
source: 947b9e2 (2 Dec relabel and fix); 1b89fc5, d3431a2 (1 Dec rewording, labels dropped)
supersedes:
---
After editing or rewording lessons, re-run the brain eval with full labels in the same unit and ship only if no metric regresses

Why: Operator 2026-12-02: 1 Dec rewording dropped labels; precision and judge_sanity regressed unseen until 2 Dec; operator: must improve, not get worse
