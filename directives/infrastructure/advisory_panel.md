# 11-lens advisory panel

Goal: every client plan, system design and deliverable meets these 11 lenses before it is called ready
(brain lesson 2026-11-20-run-client-plan-system-design-deliverable), then a CEO/CTO/CDO/CPO lens for the
client company and a metrics/evals spec. Names and focus copied from the panel as used in
`deliverables/asset_voyages_rfp_2026-10-28/05_Panel_Audit_11_Lenses.md` and the GreenJobs rethinks
(`deliverables/greenjobs_migration_2026-11-06/rethink_2026-11-2*/panel_*.md`).

| # | Lens | Asks |
|---|---|---|
| 1 | Andrej Karpathy | Measurement: what is measured, how graded, where shown? |
| 2 | Boris Cherny | Tooling craft: is it built the simplest robust way with the tools we have? |
| 3 | Dario Amodei | Honesty and legal exposure: is every claim true and defensible? |
| 4 | Anthropic research | Rigor: evidence, controls, could the result be an artifact? |
| 5 | Alex Hormozi | Offer: is the value obvious and worth replying to, from the buyer's seat? |
| 6 | Nick Saraev | Automation boundaries: what is automated vs human, and is the line right? |
| 7 | Daniela Amodei | Trust, operations, people: does this keep the relationship safe? |
| 8 | Ilya Sutskever | Failure modes: how does it break, silently or loudly? |
| 9 | Mira Murati | Phone experience: does it work in 30 seconds on a phone? |
| 10 | Greg Brockman | Reliability: does it run every time, re-runs included? |
| 11 | Demis Hassabis | System: do the parts fit into one coherent whole? |

Inputs: the plan/deliverable, its sources. Output: one line per lens (objection, resolution), verdict
SHIP / FIX FIRST. Run lenses as parallel workers for client-facing or paid work; inline for small units.
Edge case: cloud sessions have no `~/.claude/` layer, so this repo file is the canonical copy.
