# Phase 9: CI/CD gating (static review, 2026-12-11)

Scope: `.github/workflows/greenjobs_ci.yml`, `greenjobs_cd_staging.yml`, `greenjobs_promote.yml`, and `build/run_tests.sh` (which CI calls). Read-only. No workflow was run, dispatched or changed. Nothing here calls Cloudflare or GitHub Actions.

## Gate chain as written

| Gate | Trigger | What it runs | Stops on |
|---|---|---|---|
| 1. `greenjobs-ci` | push to `main` touching GreenJobs paths | `sast` (secret scan, workspace SAST on changed Python, `node --check`, `release.py check-config`), then `tests` (`run_tests.sh` offline pack, `smoke` pytest, DPA guards, uptime cron test) | any failing step |
| 2. `greenjobs-cd-staging` | `workflow_run` of gate 1 with conclusion success, on `main`, gated by repo var `GREENJOBS_STAGING_READY=true` | preflight, R2 deploy lock, stage deploy, full smoke (0 FAIL, 0 SKIP), `record-smoke`, `verify-promotable`, push ledger to R2, unlock | any failing step |
| 3. `greenjobs-promote` | manual `workflow_dispatch` on `main` or `release/*`, behind the `production` environment (required reviewers) | `verify` (sha on main), then staging record pull from R2 (fallback: CD artifact), `verify-promotable` for this sha, preflight, lock, promote, read-only smoke, record, automatic rollback on failure, ledger to R2, unlock | any failing step; rollback only if a deploy record shows a deployed version |

## Verified by reading (static)

- All three workflow files parse as YAML (`python3 yaml.safe_load`): CI has jobs `sast`, `tests`; CD has `deploy-staging`; promote has `verify`, `promote`.
- Production promote needs a staging record for the exact sha: `release.py verify-promotable` runs in both CD and promote. Promote cannot take a sha that staging did not smoke with 0 FAIL / 0 SKIP.
- Concurrency: CI cancels superseded runs on `main`; CD and promote never cancel a running deploy (`cancel-in-progress: false`), and one deploy per environment is enforced by group name.
- Rollback in promote fires only on `failure()` and only when `deploy_record.json` shows `worker_version_id` or Pages deployments. The runner is a fresh checkout, so no stale local record can drive a rollback there. The stale-record bug (GRE-INT-176) was in `deploy/cloud_release.sh`, not in these workflows. It is fixed in b1ebbc7.

## Gaps found

1. **No pre-merge gate.** CI runs only on push to `main` (PRs deliberately excluded, per the header comment). A failing change reaches `main` before any test runs on it. Mitigation that exists: CD skips when CI fails, and production needs a staging record for the sha. Gap that remains: `main` can hold a red sha, and staging stays on the older sha until a green one lands. Proposed (not applied): run `tests` on pull requests too, which costs Actions minutes; the operator decides.
2. **23 test files are never invoked by CI or `run_tests.sh`.** Computed by checking each `test_*.py` / `*.test.mjs` under `tests/greenjobs_redesign/` against the glob-aware coverage of `run_tests.sh` and `greenjobs_ci.yml`. Covered by glob: `platform/*.test.mjs`, `ops/`, `smoke/`. Unreached:
   - `drill/test_cloud_release_refused_promote.py` (GRE-INT-176 regression test, added in b1ebbc7; it is not in CI)
   - `layout.test.mjs`
   - `test_release_count_gate.py` (a release-count gate: relevant to promotion, unreached)
   - `test_sanitise_r2.py`, `test_cv_email_index.py`, `test_member_signin_paths.py`, `test_rule_a_live_source.py`, `test_resend_dns_apply.py`, `test_rescue_rules.py`, `test_staging_synthetic_seed.py`, `test_snapshot.py`, `test_scrape.py`, `test_gaps.py`, `test_cutover_runbook_commands.py`, `test_emit_sql_statements.py`, `test_eye_review_r4.py`, `test_import_speed_lastchange.py`, `test_accounts_import_crosssite.py`, `test_cv_inbox_reprefix.py`, `test_panel_2026_11_24_import.py`, `test_panel_2026_11_24_pipeline.py`, `test_strategies_import_title_entities.py`, `test_strategies_salary_units.py`
   - Not run anywhere in CI (by design, but listed): `security/`, `perf/`, `staging/editor_journey_staging.mjs`, `features/` (BDD; only `bdd_runner` in `platform/` covers it, not verified here)
   - Count: 23 top-level/drill/layout files, plus the directories above.
3. **Browser coverage in CI is partial.** CI installs Playwright 1.63.0 and Chromium, and `platform/*.test.mjs` includes browser tests (`companies_journey_browser`, `console_desc_editor_browser`, `ux_audit_browser_2026_12_01`). The 97-journey browser set (GRE-INT-177) is not in CI. `run_all.py` is not called by CI.
4. **Staging gate depends on the staging smoke only.** Staging is not a replica of production (operator constraint). The promote gate proves the code passed staging, not that production data behaves the same.
5. **Two gates use a repo variable as a kill switch.** `GREENJOBS_STAGING_READY` skips CD silently when unset (`if:` is false, the run shows as skipped, not failed). A missing variable means staging is never deployed and nothing alerts. Proposed: a failing alert when CI succeeds but CD is skipped for longer than one run. Not implemented here.

## Not verified

- No run of any workflow (no dispatch, no push). Behaviour is from the YAML only.
- Whether `greenjobs-cd-staging` currently runs (depends on the repo variable, which I cannot read from here).
- Whether `features/` BDD is executed by `platform/bdd_runner.test.mjs` (not read in this phase).

## Recommendations (none applied; each needs the operator's word)

- Add the 23 unreached test files to a CI tier, starting with `drill/test_cloud_release_refused_promote.py` and `test_release_count_gate.py`. Adding them is safe; a failing one must be fixed, not deleted.
- Decide whether PRs get the offline pack (cost vs. gap in gap 1).
- Add a skipped-CD alert (gap 5).

## Labels

- Verified (by reading): gate chain, concurrency, rollback condition, the 23-file unreached list.
- Not tested: any live run of the three workflows.
- Blocked: reading repo variables and environment reviewers (needs GitHub settings access).
