---
id: 2026-11-25-replaying-gate-past-defects-count-catch
triggers: replay, backtest, catch rate, escaped defects, gate evaluation, fix commit, recall
scope: all
strength: 2
status: active
created: 2026-11-25
confirmed: 2026-11-25
source: directives/infrastructure/fact_register.md
supersedes:
---
When replaying a gate on past defects, count a catch only if the hit is on the lines the fix changed AND on the fact that defect was about; several defects often share one fix commit

Why: Fact-register replay 2026-11-25 first claimed 16/20 caught; scoped to each defect's fact it was 4/20
