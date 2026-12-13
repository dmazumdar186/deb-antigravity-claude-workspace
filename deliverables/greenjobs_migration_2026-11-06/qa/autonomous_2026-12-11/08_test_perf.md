# Phase 8: Test-suite performance (measure first, report only)

Worktree: `/home/user/deb-antigravity-claude-workspace/.claude/worktrees/agent-a0e649791fa522f3f`. No tests deleted or consolidated. No CI file changed. Timings were taken before any repo change in this worktree, while another session shared the CPU, so they are indicative.

## 1. Before timings (wall clock)

| Entry point | Runs | Result | Wall time (ms) | Mean |
|---|---|---|---|---|
| `python -m pytest tests/greenjobs_redesign/smoke -q` (CI step) | 3 | 270 passed each | 62,034 / 60,355 / 60,613 | 61.0 s |
| `pytest -q test_dpa_guards.py test_strategies_cv_fetch.py test_repo_member_data.py` (CI step, also run_tests tier 2b) | 3 | 38 passed each | 12,753 / 12,585 / 12,722 | 12.7 s |
| `node --no-warnings --test tests/greenjobs_redesign/platform/uptime_cron.test.mjs` (CI step) | 3 | 6 pass, 0 fail each | 371 / 387 / 421 | 0.40 s |
| `bash build/run_tests.sh` (offline pack, 6 tiers, `PYTHON=python3`) | 1 | rc 0, ALL GREEN | 482,844 | 8.0 min |
| Node platform glob `node --test 'tests/greenjobs_redesign/platform/*.test.mjs'` (run_tests tier 3) | 0 | **blocked** | not measured | n/a |
| Smoke with `--durations=15` (diagnostic run, 1x) | 1 | 270 passed | 66,410 (pytest-reported) | n/a |

Labels: smoke, named and uptime timings **verified** (3 runs each). `run_tests.sh` total **verified** (1 run); per-tier split **not-tested** (the script does not time tiers). Node platform glob **blocked**: the redteam gate refused the command with "matches more than 64 files" (79 files, 587 top-level `test()`/`it()` calls). It was not rewritten to get past the gate; a follow-up run needs the lead to approve a form the gate can vouch for (for example, a file list or a runner config).

`run_tests.sh` ran under local Python 3.13; CI uses 3.11. Local versus CI timings are therefore not directly comparable.

## 2. Flaky check (3 runs)

| Entry point | Identical pass/fail/test-ID set across 3 runs (JUnit XML) | Flaky tests |
|---|---|---|
| smoke | yes: 270 IDs, same set each run | 0 |
| named three | yes: 38 IDs, same set each run | 0 |
| uptime (Node) | yes: 6 pass each run | 0 |

**Flaky count from 3 runs: 0.** Scope: three CI entry points only. `run_tests.sh` and the Node platform glob ran once and were not repeated, so their flakiness is **not-tested**.

## 3. Duplicate executions (verified from source)

- The smoke suite runs **twice per CI run**: inside `run_tests.sh` tier 5 (`pytest ... tests/greenjobs_redesign/smoke`, line 87) and again as its own CI step (`greenjobs_ci.yml` line 121). Roughly 61 s of the CI time is repeated work.
- The named three files run **twice**: `run_tests.sh` tier 2b (line 74) and CI step line 124. About 12.7 s is repeated.
- Not verified: whether the second run catches anything the first does not (same code, same environment), so this is a candidate for consolidation, not a proven duplicate.

Candidate overlaps inside smoke (names only, not verified by assertion diff; **not-tested**):
- `test_release.py` (65 collected) vs `test_release_first_deploy.py` (42) vs `test_release_qa_2026_11_22.py` (8): several rollback and dry-run checks.
- `test_smoke_client.py` (55) and `test_r3_1` browser tests vs the Playwright scripts they call.

## 4. Where smoke time goes (1 diagnostic run, `--durations=15`)

| Test | Phase | Seconds |
|---|---|---|
| `test_smoke_client.py::test_browser_smoke_script_catches_a_form_that_posts_to_the_wrong_origin` | call | 19.9 |
| `test_stat_markers.py::test_every_home_and_dashboard_figure_is_marked` | setup | 13.7 |
| `test_smoke_client.py::test_r3_1_browser_smoke_script_attaches_the_pdf` | call | 10.0 |
| `test_stat_markers.py::test_stats_json_with_an_unknown_marker_fails_the_build` | call | 7.0 |
| `test_stat_markers.py::test_deploy_gate_accepts_the_overlaid_build_and_rejects_tampering` | call | 5.8 |

Roughly 56 s of the 66 s run is in these five items. The two browser-smoke tests (about 30 s) launch a browser through a subprocess script; the number of browser launches was not traced (**not-tested**). The `test_stat_markers` setup (13.7 s) and calls (12.8 s) are likely a build step. Labels: timings **verified**; the cause of each is **not-tested**.

Browser startup per tier: the smoke and named pytest entry points do not call `chromium.launch` or `sync_playwright` directly (grep of the smoke dir and the named files: no hits). Browser work sits in subprocess scripts and in the Node tests (`dashboard_dom.test.mjs`, the `platform/*browser*.test.mjs` files).

## 5. Parallelisation candidates

- `run_tests.sh` tiers run strictly in sequence with `|| fail=1`. Tiers 2, 2b, 3, 5 and 6 share no state beyond `.tmp/` and could run as concurrent jobs. Not measured. Label: **not-tested**.
- pytest-xdist: no `-n` flag and no xdist config in `run_tests.sh`, `greenjobs_ci.yml`, `pytest.ini`, `setup.cfg` or `pyproject.toml`. Whether it is installed and whether these tests are order-independent was not checked. Label: **not-tested**.
- Node `--test` already runs files concurrently by default on Node 22; the platform glob is the largest candidate, but it was blocked from measurement.

## 6. Tests under `tests/` that CI and `run_tests.sh` never invoke (static match, verified)

Scope: test files matching `test_*.py` or `*.test.*` under `tests/` (326 files). Invoked by name or directory in run steps (CI run steps and `run_tests.sh` pytest/node lines): 137. Not invoked: 189.

Greenjobs-related and not invoked (25):
- `tests/greenjobs_redesign/`: `layout.test.mjs`, `test_accounts_import_crosssite.py`, `test_cutover_runbook_commands.py`, `test_cv_email_index.py`, `test_cv_inbox_reprefix.py`, `test_emit_sql_statements.py`, `test_eye_review_r4.py`, `test_gaps.py`, `test_import_speed_lastchange.py`, `test_member_signin_paths.py`, `test_panel_2026_11_24_import.py`, `test_panel_2026_11_24_pipeline.py`, `test_release_count_gate.py`, `test_rescue_rules.py`, `test_resend_dns_apply.py`, `test_rule_a_live_source.py`, `test_sanitise_r2.py`, `test_scrape.py`, `test_snapshot.py`, `test_staging_synthetic_seed.py`, `test_strategies_import_title_entities.py`, `test_strategies_salary_units.py`
- `tests/greenjobs_matrix/`: `test_cases_registry.py`, `test_matrix_signin.py`
- `tests/test_greenjobs_access_invariants.py`

Other projects (164, out of greenjobs scope): `prodcraft_medspa` (17), `_archived_v1` (11), `mobile_apps` (11), `infrastructure` (5), and singletons.

Caveat: the match is static. A file could still run through a script or hook that the match did not read (**not-tested**).

## 7. Tier proposal (report only, no changes made)

Measured numbers are verified; the proposed split is a plan and not yet timed.

- **Tier A, fast dev checks (target under 20 s):** named three (12.7 s) + uptime (0.4 s) + `platform_worker` vitest (2.8 s on `npm test`) + `node --check` on changed JS. Sum of measured parts: about 16 s.
- **Tier B, Worker and DB tests:** smoke minus the browser-subprocess tests (about 30 s saved from the 61 s baseline; the remainder not measured) + the vitest suite + the Node platform glob (79 files, blocked; needs a gate-compliant form before measuring).
- **Tier C, critical browser E2E:** the two `test_smoke_client.py` browser tests and `test_r3_1` (about 30 s), `dashboard_dom.test.mjs`, the `platform/*browser*.test.mjs` files. Run once per release, not per commit.
- **Tier D, nightly regression, mutation, security:** the 25 uninvoked greenjobs files (after review of whether each still holds), `test_eye_review_r2/r3/r4` (eye review), and a mutation pass. No mutation tooling exists in the repo today (**not-tested**).

Consolidation candidates for a later task (not done here): remove the second smoke and named-three executions (about 73 s per CI run) after confirming the first run covers the same set. This needs a CI change, which this task does not permit.

## 8. Caveats

1. Timings taken on a shared CPU; treat deltas under about 10% as noise.
2. Python 3.13 local versus 3.11 in CI.
3. Node platform glob blocked by the redteam gate; not evaded.
4. `run_tests.sh` only timed in total.
5. Duplicate and overlap claims are from file and line references and test names, not from assertion-level comparison.
