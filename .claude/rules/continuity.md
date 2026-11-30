# Continuity: nothing ever stops (Always Active, non-negotiable, 2026-11-30)

Operator rule: "every plan needs two backup plans, two workaround plans and two fallback options ... if A stops,
B keeps things working like nothing happened while A is fixed; C is ready so that if B stops while A is not fixed,
C keeps the platform up."

## Scope
1. **Running systems** (serve a customer or run unattended: GreenJobs, AFV, JT, every client site, every scheduled
   job): MANDATORY register + gate below, no exceptions.
2. **Every other plan** (a build, a send, a migration step): a 6-line `Continuity:` block in the plan
   (2 backups, 2 workarounds, 2 fallbacks, one line each). A reply or a lookup needs none.

## Definitions (each must sit on a different provider or failure domain from A)
1. **Backup**: a restorable copy of data or state (e.g. D1 export to R2 + a second copy elsewhere).
2. **Workaround**: another route to the same function (e.g. CI on a cloud scheduled session when GitHub Actions stops).
3. **Fallback**: a degraded mode that keeps users served (e.g. static board from the last export if the Worker fails).
B = first of each, C = second. C never shares B's failure cause.

## Register and gate
1. One file per system: `docs/continuity/<system>.json`: for each critical function, `primary`, `backups[2]`,
   `workarounds[2]`, `fallbacks[2]`, each with `how`, `failure_domain`, `last_drill` (date) and `evidence` (path/sha).
2. `python3 execution/infrastructure/continuity_gate.py` fails if any running system lacks the register, has fewer
   than 2 of any kind, repeats a failure domain inside a function, or has a drill older than 90 days.
3. A missing layer is built before new features on that system. A layer that needs spend is proposed with its
   cost; the operator's word decides; until then the register marks it `pending_spend` (still counted missing).
4. Drill = actually switching to B or C in a safe window (or a staging replay) and recording the evidence.

## Cost discipline (same date, non-negotiable)
Prefer free tiers and resources already paid for; reuse one layer across systems where it does not share the
failure. Tokens: minimal cost, maximum efficacy in every context window (`token-economy.md`).
