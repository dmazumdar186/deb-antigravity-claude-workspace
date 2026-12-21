# Release model: parallel build, serial release (workspace-wide, 2026-12-21)

## Goal
Ship faster without coupling releases. Operator (21 Dec 2026): "Releases don't go in parallel ever. They go
only one after the other." / "We cannot share the same gate for everything." / build "like Google and Meta".

## Inputs
Live sha per system; one branch per feature; the system's impact map (file -> feature -> cases).

## Tools/Scripts
Per system release tooling (GreenJobs: `greenjobs_ci.yml`, `greenjobs_cd_staging.yml`, `release.py`).
The per-release gate engine is NOT built yet (pending operator go, 21 Dec 2026).

## Outputs
One gate verdict and one auto cost/impact record (files, cases, run minutes, spend, rollback time) per release.

## Steps
1. Build in parallel: one feature = one branch from the live sha + one worktree + one worker.
2. Queue releases: one queue per system; only the queue head may use staging or production.
3. At the head: rebase onto the current live sha; a conflict returns it to build.
4. Manifest: diff vs the live sha.
5. Impact map: changed files -> features -> required cases; an unmapped file makes every case required.
6. Required cases PASS with 0 SKIP.
7. Regression: run every case; block only on PASS-on-live -> FAIL. Pre-existing failures become dated tickets;
   ceiling = count at adoption, any new one blocks.
8. Smoke floor: full staging smoke 0 FAIL / 0 SKIP.
9. Write the auto record (no manual cost analysis; depth set by risk class: standard = presentation lane,
   normal = full gate, emergency = full gate, queue jump only with the operator's word).
10. Promote, run post-release checks, roll back automatically on failure; then release the next queue item.

## Edge Cases
1. Parallel releases are refused: one staging and one production per system share the database and deploy
   slot, so a failure cannot be attributed and a rollback reverts both. A second staging environment is the
   precondition; propose it with its cost first.
2. The impact map is wrong: step 7 (all cases run) catches a regression only where the case passes on live.
3. A case needs an identity staging lacks: it is required only when the release touches that area, and is
   reported unmet, never passed.
4. Measured (GreenJobs, 21 Dec 2026): CI ~17 min + staging ~30 min = ~47 min per queue slot; CI spend $0.
