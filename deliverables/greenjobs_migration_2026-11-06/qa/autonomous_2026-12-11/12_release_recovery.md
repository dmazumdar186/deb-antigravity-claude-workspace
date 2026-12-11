# 12 Release crash recovery (DECISION 4): evidence

Date: 2026-12-11. Branch `worktree-agent-a2ee79b8dbec81852`. Base: fast-forwarded to d43e828 (the worktree HEAD was 498580e, an ancestor; `git merge --ff-only d43e828` on a clean tree). Not pushed.

Offline only. Every Cloudflare, R2, GitHub and smoke call is a stub or a monkeypatched runner. No real promote, rollback or recover was run. No dry-run made a network call.

## Stage model

`intent -> migrated -> worker_promoted -> pages_deployed -> verified -> committed`, plus `recovered`.

- `intent` is written durably (atomic write plus R2 persist, fail closed) before the first mutation.
- `committed` and `recovered` are the done stages (`DONE_STAGES`). Any other stage blocks the next promote until `release.py recover` resolves it.
- `lkg.json` changes only inside `commit_lkg()`, after `verified`.
- Recovery restores the LKG stored in the intent (or `lkg.json` if it already names this run). It never reads an older ledger record.

## Test results

Commands: `pytest tests/greenjobs_redesign/drill/ -q -p no:cacheprovider` and `pytest tests/greenjobs_redesign/smoke/ -q -p no:cacheprovider`.

| Suite | RED (unchanged code) | GREEN (this commit) |
|---|---|---|
| `drill/test_release_crash_recovery.py` (release.py) | 16 failed, 2 passed (0.47-0.90 s). Failure reasons: 9 x "DID NOT RAISE Crash", 3 x `AttributeError: no attribute 'recover'`, 1 x "DID NOT RAISE StepError", 1 x TypeError (no intent file), 1 x LKG not advanced on commit, 1 x lock not released on exit | 21 passed |
| `drill/test_cloud_release_refused_promote.py` (cloud_release.sh) | 1 failed, 2 passed (HEAD script, 1.05 s) | 3 passed |
| `drill/` total | n/a | 23 passed, exit 0, 1.65 s (pytest) / 1.96 s wall |
| `smoke/` | n/a | 270 passed, 3 warnings, exit 0, 64.6 s. The earlier baseline of 157 was not reproduced: the smoke tests are identical between 498580e and d43e828, and this tree collects 270. Source of 157 unknown |

The 2 passing RED tests in the crash file are the refused-before-intent controls, which the original code already satisfied.

### Fault injection by stage (non-StepError exception raised at each critical stage)

| Stage | Test | RED on unchanged code (each row is one of the 16 failures above) | GREEN |
|---|---|---|---|
| intent | `test_crash_at_stage_recovers_exact_lkg[intent]` | fails (no `recover` method) | pass |
| migrated | `[migrated]` | fails | pass |
| worker_promoted | `[worker_promoted]` | fails | pass |
| pages_deployed | `[pages_deployed]` | fails | pass |
| verified | `[verified]` | fails | pass |
| after lkg written, before commit mark | `test_crash_after_lkg_written_before_commit_mark_keeps_the_verified_release` | fails | pass (status `finalized`) |
| after commit | `test_crash_after_commit_is_not_rolled_back` | fails | pass |
| after unrecorded Worker deploy | `test_crash_after_unrecorded_worker_deploy_recovers_exact_lkg` | fails | pass |
| mid Pages deploy | `test_crash_mid_pages_deploy_recovers_both_sites` | fails | pass |

Each crash test asserts that recovery restores exactly the stored LKG id and never an older ledger entry.

### Other required assertions

- Concurrent promote is refused and writes nothing: `test_concurrent_promote_is_refused_and_writes_nothing`.
- Expired lease is taken over: `test_expired_lease_is_taken_over`.
- Next promote refused until recovery resolves an incomplete run: `test_next_promote_is_refused_until_the_incomplete_deploy_is_recovered`.
- Refused promote before intent writes nothing: `test_refused_promote_before_intent_writes_nothing[destructive_without_flag|wrong_sha_staging_record]`.
- Successful promote commits the LKG: `test_successful_promote_commits_the_lkg`.
- `recover` dry-run changes nothing and calls nothing: `test_recover_dry_run_changes_and_calls_nothing`, and the CLI form `test_cli_recover_dry_run_changes_nothing`.
- R2 persist fails closed: `test_r2_persist_pushes_the_file_and_fails_closed` (subprocess monkeypatched).
- Intent not durable blocks every mutation: `test_intent_not_durable_blocks_every_mutation`.
- Recover without a stored LKG is loud: `test_recover_without_stored_lkg_is_loud`.

### Cloud script change (documented strengthening, not a weakening)

`cloud_release.sh` promote block:
- pulls `promotion_intent.json` and `lkg.json` from R2 before judging the run, with the same retry schedule, and fails closed on a failed pull;
- on promote failure, runs `release.py recover` (dry-run, then `--execute`) instead of `rollback --record`, and only when an intent file exists;
- keeps the record-driven rollback only for a post-commit smoke failure (see DECISION NEEDED);
- pushes `promotion_intent.json` and `lkg.json` with the record.

`test_failed_deploy_rolls_back_to_its_own_recorded_previous` was replaced by `test_failed_deploy_recovers_to_the_stored_lkg_not_a_record`. The new test asserts zero record-driven rollbacks and one `recover --execute` restoring the stored LKG (V_LIVE / D_LIVE). The two refused-promote controls are unchanged. The stub `release.py` now writes an intent and handles `recover`. `bash -n` passes.

## UNVERIFIED against real Cloudflare / R2

- Worker rollback and Pages restore through `recover` have not been exercised against Cloudflare. The Worker "verified" check uses the version id returned by the wrangler deploy, not a re-read.
- R2 durability of `promotion_intent.json` depends on the persist push succeeding. The subprocess path is covered only by a monkeypatched test.
- D1 is not restored automatically. A Time Travel bookmark is printed for manual restore.
- The R2 lock is not a mutex (no compare-and-swap). The local lock protects one ledger directory only; cloud re-pulls the ledger each run.

## DECISION NEEDED

1. R2 lock is not a true mutex (no CAS). Two cloud runs could interleave.
2. Live-vs-stored LKG mismatch: `begin_intent` refuses ("reconcile lkg.json by hand"). Refuse or reconcile?
3. Post-commit smoke failure still rolls back from this run's record, while `lkg.json` already names the new release. Operator should choose: keep, or hold and alert only.
4. R2 pull cannot tell not-found from transient failure. The cloud pull fails closed after retries. This blocks the very first production promote, which has no intent or LKG yet. A bootstrap step is needed.
5. `recover` CI guard uses HEAD when `--sha` is omitted. The cloud script now passes `--sha` explicitly.

## Files

- `execution/gtm_client_workflows/greenjobs_redesign/deploy/release.py`
- `execution/gtm_client_workflows/greenjobs_redesign/deploy/cloud_release.sh`
- `tests/greenjobs_redesign/drill/test_release_crash_recovery.py` (new)
- `tests/greenjobs_redesign/drill/test_cloud_release_refused_promote.py`
- `deliverables/greenjobs_migration_2026-11-06/qa/autonomous_2026-12-11/12_release_recovery.md` (this file)
