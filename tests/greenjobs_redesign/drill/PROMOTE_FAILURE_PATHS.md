# GreenJobs production promote: failure paths (operator condition 8)

Evidence: `tests/greenjobs_redesign/drill/test_promote_failure_paths.py` (35 tests, offline: FakeCF runner/API, no
network, no Cloudflare, no secrets). Run: `python3 -m pytest -q tests/greenjobs_redesign/drill` (106 passed, 15 Dec).
Tests named `*CURRENT_BEHAVIOUR_DEFECT*` pin today's behaviour where it is not the safe one (flip them once fixed).

## Code rollback (Worker + Pages to the recorded previous versions): demonstrated in tests

| Path | Behaviour | Evidence (test) | Gap |
|---|---|---|---|
| a. Preflight / gate fails before mutation | GateError, zero Cloudflare mutations, record `failed`, record-smoke exit 1 `partial=false`; workflow rollback step sees nothing deployed and exits 0 without calling rollback | `test_a_*`, `test_step_nothing_deployed_*`, `test_step_no_record_*` | none |
| b. Worker live, Pages deploy fails (partial) | record `failed`, `worker_version_id` set; record-smoke `partial=true`, exit 1; rollback restores Worker V_OLD + both Pages deployments, `rolled_back=true` | `test_b_worker_deployed_pages_failed_*`, `test_step_partial_deploy_calls_rollback` | D2 |
| c. Smoke FAIL after full deploy | record-smoke status fail, exit 1 (triggers rollback step); empty-checks or foreign-sha smoke never a pass; rollback restores previous | `test_c_*` | D1 |
| d. post_deploy_gate.json FAIL / missing / foreign sha / unreadable | fails closed: status fail, exit 1, `rolled_back=true` | `test_d_post_deploy_gate_*` | D3 |
| e. Rollback fails | Worker rollback exit 1 -> StepError, `rollback_failed`, `rolled_back=false`; Pages not serving target -> StepError, partial `done=[worker]`; CLI exits 1; the workflow step fails (bash -e), no "rolled back" line | `test_e_*`, `test_step_rollback_failure_fails_the_step_loud` | D5 |
| f. No previous version / first deploy | rollback refuses (GateError, `rollback_impossible`), points to `release.py unroute`, zero calls; any missing Worker/Pages target refuses; missing lkg.json -> promote refuses before any mutation | `test_f_*` | D4 |
| Workflow wiring | gates -> preflight -> lock -> promote -> smoke -> record -> rollback; rollback `if: failure() && (smoke/record/promote failed)`; unlock, R2 push, artifact `always()`; alert `always()` + `exit 1` | `test_yaml_*` | D5 |

## Database recovery (D1 Time Travel bookmark recorded; restore manual, NOT drilled)

- The bookmark is taken before any migration (`time-travel info` precedes `migrations apply`), stored in the record
  (`previous.d1_bookmark`, `backup`) and in the promotion intent (`test_g_bookmark_is_taken_before_*`).
- `rollback` and `recover` NEVER restore D1 (no `time-travel restore` call); they record and print the manual command
  `wrangler d1 time-travel restore greenjobs --bookmark <bm> --env production` (`test_g_*`).
- `rolled_back=true` therefore means CODE restored only. A migration that changed data/schema stays in place after a
  rollback; restoring it is a manual operator step that discards writes since the bookmark. Not exercised here; no
  claim of complete restoration is made.

## Defects (file:line; not fixed here, tooling owned by another worker)

- D1 `release.py:2446` `commit_lkg()` runs inside `promote()`, before the workflow smoke and post-deploy gate, and
  `rollback()` (`release.py:2459`) never reverts lkg.json. After a smoke-fail rollback the stored LKG names the bad
  release; the next promote is refused ("differs from the stored LKG") until lkg.json is fixed by hand.
- D2 `release.py:2459` rollback leaves `promotion_intent.json` at its incomplete stage; the next promote is refused
  until `release.py recover` runs (a second rollback). Safe but a manual step.
- D3 `release.py:3040` record-smoke sets `rolled_back=true` on a post-deploy-gate failure before any rollback has run;
  if the rollback step dies outside StepError/GateError or is cancelled, the durable record claims a restore.
- D4 `.github/workflows/greenjobs_promote.yml:90` `$LEDGER` is a fresh runner dir and no step pulls `lkg.json` /
  `promotion_intent.json` from R2 (release.py persists them there). In CI the R4 gate (`release.py:2139`) finds no
  lkg.json and refuses every promote before mutation, and a previous run's incomplete intent is never seen.
- D5 `greenjobs_promote.yml:300` rollback `if: failure()` is false on cancellation / 60-min job timeout, so a
  deploy cancelled mid-way is recorded and alerted but not rolled back; `:312` a failing post-rollback smoke only
  echoes `::error::` and does not fail the step.
