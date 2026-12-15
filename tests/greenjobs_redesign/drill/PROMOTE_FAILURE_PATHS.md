# GreenJobs production promote: failure paths (operator condition 8)

Evidence: `tests/greenjobs_redesign/drill/test_promote_failure_paths.py` (45 tests, offline: FakeCF runner/API, no
network, no Cloudflare, no secrets). Run: `python3 -m pytest -q tests/greenjobs_redesign/drill` (116 passed, 15 Dec).
D1-D5 were fixed on 15 Dec; their former `*CURRENT_BEHAVIOUR_DEFECT*` tests are now positive `*fixed_D<n>*` tests.

## Code rollback (Worker + Pages to the recorded previous versions): demonstrated in tests

| Path | Behaviour | Evidence (test) | Gap |
|---|---|---|---|
| a. Preflight / gate fails before mutation | GateError, zero Cloudflare mutations, record `failed`, record-smoke exit 1 `partial=false`; workflow rollback step sees nothing deployed and exits 0 without calling rollback | `test_a_*`, `test_step_nothing_deployed_*`, `test_step_no_record_*` | none |
| b. Worker live, Pages deploy fails (partial) | record `failed`, `worker_version_id` set; record-smoke `partial=true`, exit 1; rollback restores Worker V_OLD + both Pages deployments, `rolled_back=true`; the intent is marked `rolled_back` (persisted), so the next promote is not refused; a failed rollback leaves intent + lkg.json untouched (`recover` is the path) | `test_b_worker_deployed_pages_failed_*`, `test_b_fixed_D2_*`, `test_step_partial_deploy_calls_rollback` | none (D2 fixed) |
| c. Smoke FAIL after full deploy | record-smoke status fail, exit 1 (triggers rollback step); empty-checks or foreign-sha smoke never a pass; rollback restores previous and reverts lkg.json to the intent's previous LKG (only when lkg.json names this run; a record from another run never touches the ledger); a failing R2 persist fails loud and restores the local lkg.json | `test_c_*`, `test_c_fixed_D1_*` | none (D1 fixed) |
| d. post_deploy_gate.json FAIL / missing / foreign sha / unreadable | fails closed: status fail, exit 1, `rolled_back=null` + `rollback_pending=true` until the rollback step runs (then true, or false on failure) | `test_d_post_deploy_gate_*`, `test_d_fixed_D3_*` | none (D3 fixed) |
| e. Rollback fails | Worker rollback exit 1 -> StepError, `rollback_failed`, `rolled_back=false`; Pages not serving target -> StepError, partial `done=[worker]`; CLI exits 1; the workflow step fails (bash -e), no "rolled back" line; a failing post-rollback smoke fails the step with "production is NOT healthy" | `test_e_*`, `test_step_rollback_failure_fails_the_step_loud`, `test_step_fixed_D5_*` | none (D5 fixed) |
| f. No previous version / first deploy | rollback refuses (GateError, `rollback_impossible`), points to `release.py unroute`, zero calls; any missing Worker/Pages target refuses; missing lkg.json -> promote refuses before any mutation | `test_f_*` | none |
| Ledger pull (fresh runner) | after the staging record, before the evidence / release gates, lock and deploy: `release_ledger_r2.py pull --env production --names lkg.json promotion_intent.json --allow-absent`; no `if`, not soft; missing lkg.json -> `::error` naming `bootstrap_lkg: true`, exit 1; a missing intent is allowed | `test_f_fixed_D4_*` | none (D4 fixed) |
| Protected bootstrap | `bootstrap_lkg: true` dispatch (same production approval): refuses if lkg.json is already in R2; skips staging evidence / Playwright / promote; runs `release.py bootstrap --execute` after preflight and the lock; never deploys; lkg.json persisted to R2 by release.py | `test_yaml_protected_bootstrap_*`, `test_f_fixed_D4_ledger_pull_step_bash` | none |
| Workflow wiring | gates -> preflight -> lock -> promote -> smoke -> record -> rollback; rollback `if: failure() && (smoke/record/promote failed) \|\| cancelled() && promote not skipped` (cancel / job timeout); unlock, R2 push, artifact `always()`; alert `always()` + `exit 1` | `test_yaml_*` | none (D5 fixed) |

## Database recovery (D1 Time Travel bookmark recorded; restore manual, NOT drilled)

- The bookmark is taken before any migration (`time-travel info` precedes `migrations apply`), stored in the record
  (`previous.d1_bookmark`, `backup`) and in the promotion intent (`test_g_bookmark_is_taken_before_*`).
- `rollback` and `recover` NEVER restore D1 (no `time-travel restore` call); they record and print the manual command
  `wrangler d1 time-travel restore greenjobs --bookmark <bm> --env production` (`test_g_*`).
- `rolled_back=true` therefore means CODE (and lkg.json / intent) restored only. A migration that changed data/schema stays in place after a
  rollback; restoring it is a manual operator step that discards writes since the bookmark. Not exercised here; no
  claim of complete restoration is made.

## Defects (all fixed 15 Dec on branch w4-recovery)

- D1 fixed: `rollback()` calls `reconcile_ledger_after_rollback()` (deploy/release.py), which rewrites lkg.json from
  the intent's previous LKG when lkg.json names this run, appends an `lkg_reverted` ledger row and persists to R2.
  `commit_lkg()` still runs inside `promote()`, before the smoke; the revert covers the smoke-fail case.
- D2 fixed: the same call marks `promotion_intent.json` `rolled_back` (a done stage, `DONE_STAGES`), persisted to R2;
  the deploy record now carries `run_id` so the match is exact.
- D3 fixed: record-smoke sets `rolled_back=null`, `rollback_pending=true` on a failed smoke / post-deploy gate after a
  successful promote; only `rollback()` sets `rolled_back` (true, or false on failure).
- D4 fixed: `greenjobs_promote.yml` pulls lkg.json + promotion_intent.json from R2 into `$LEDGER`; a first run uses the
  protected `bootstrap_lkg` dispatch. The promote and rollback steps now also get the R2 ledger token, so
  `r2_persist` can write lkg.json / the intent back.
- D5 fixed: the rollback step also runs on `cancelled()` once promote started (covers the 60-min job timeout); a
  failing post-rollback smoke exits 1 with `::error::`.
