# 13 CI integration: run all verified suites on PR and nightly

Date: 11 Dec 2026. Branch: `worktree-agent-a1ceee21d42b169d6` (base `d43e828`). Nothing pushed; no deploy, promote or release step added or changed.

## 1. Files

| File | Change |
|---|---|
| `.github/workflows/greenjobs_ci.yml` | Adds `pull_request` (same paths), keeps `push` to main and `workflow_dispatch`. Splits tests into named jobs. Adds `worker-vitest`, `journeys`, `security-tenant-isolation`. `sast` unchanged. |
| `.github/workflows/greenjobs_nightly.yml` | New. `schedule` 03:17 UTC plus `workflow_dispatch`. Jobs: `regression-full`, `performance`, `mutation-proposed` (guarded). |
| `tests/greenjobs_redesign/security/local_worker_setup.mjs` | New. Writes the gitignored `.tmp/security_qa/` config and a `.dev.vars` made only of fixed placeholder values. Prints file names, never values. |
| this file | New. |

`greenjobs_cd_staging.yml` and `greenjobs_promote.yml` are unchanged. CD triggers on `workflow_run` of `greenjobs-ci` with `branches: [main]` (`greenjobs_cd_staging.yml:14`), so PR runs of CI do not start a staging deploy.

Both workflow files parse with `yaml.safe_load`. actionlint is not installed here, so workflow syntax beyond YAML validity is unverified.

## 2. Required check names (branch protection)

These are the job names shown on a PR. Enable each as a required status check on `main`:

1. `sast`
2. `python-pytest`
3. `tests`
4. `worker-vitest`
5. `journeys`
6. `security-tenant-isolation`

Operator step (repo settings, not changeable from here): Settings, Branches, rule for `main`, enable "Require status checks to pass before merging", add the six names above, and enable "Require branches to be up to date". Not enabled by this change.

## 3. Mapping of the brief's gates

| Brief gate | Job | What it runs |
|---|---|---|
| (a) pytest pinned to 3.13 | `python-pytest`, `tests`, nightly | `actions/setup-python` 3.13 (CI previously 3.11) |
| (b) Node tests, platform glob | `tests` | `run_tests.sh` tier 3, `node --test 'tests/greenjobs_redesign/platform/*.test.mjs'` (`run_tests.sh:77`), plus the `deliverables/greenjobs_redesign_2026-09-22/src/js` suite (`run_tests.sh:79`). Nightly runs it again inside `regression-full`. |
| (c) Worker Vitest | `worker-vitest` | `npm ci` and `npm test` (`vitest run`) in `platform_worker` |
| (d) 12 journeys | `journeys` | `node --test --test-concurrency=1 --test-reporter=tap journey_*.test.mjs`. Fails if TAP shows any skip or todo. |
| (e) tenant isolation | `security-tenant-isolation` | `local_worker_setup.mjs`, D1 schema and migrations, `wrangler dev` on 127.0.0.1 port 8787 (`localhost` in the generated HOST_SITE_MAP), wait for `/api/health`, `security_routes*.test.mjs` with `WRANGLER_BIN`, skip check, then `pkill` of the wrangler process it started. |

The platform glob is a required gate only through `tests`, not as its own job. A separate job would duplicate about 8 minutes of `run_tests.sh` for no gain.

## 4. Local results (this worktree, Python 3.13.18, Node 22.23.5)

| Gate | Result | Duration |
|---|---|---|
| Smoke `pytest tests/greenjobs_redesign/smoke -q` | 270 passed, 0 failed | 68.3 s |
| DPA three files | 38 passed, 0 failed | 12.9 s |
| Full collection `pytest --collect-only tests/greenjobs_redesign` | 1307 tests collected | 2.6 s |
| Worker Vitest `npm test` | 2 files, 12 passed | 2.34 s (wall 3.3 s) |
| Journeys, serial, TAP | 12 run, 12 pass, 0 fail, 0 skipped | 44.4 s |
| Security routes against local wrangler dev | 86 pass, 0 fail, 0 skipped | about 27 s wall |
| `run_tests.sh` offline pack (earlier run, 08_test_perf.md) | rc 0 | 8.0 min |
| uptime cron | 6 pass | 0.4 s |
| Node platform glob | NOT RUN LOCALLY (see section 5) | n/a |

Count discrepancies: the brief says 83 platform test files. `ls tests/greenjobs_redesign/platform/*.test.mjs` returns 81. The journey count of 12 matches. The security glob `security_routes*.test.mjs` matches one file.

## 5. Redteam gate diagnosis (platform Node run blocked locally)

Classification: **intentional fail-closed safety block in this Claude Code session. Not a configuration problem, not a missing dependency.** Not bypassed.

Evidence:
- `execution/infrastructure/redteam_gate.py:3301`: `MAX_ARG_FILES = 64`.
- `redteam_gate.py:3379-3380`: a shell glob that matches more than 64 files raises `ScanLimit("glob ... matches more than 64 files")`.
- `redteam_gate.py:4035` (`_bash_decision`) and the `except ScanLimit` handlers near `:4070-4113` turn the limit into a deny.
- `.claude/settings.json:204`: PreToolUse hook (`redteam-outward-gate.sh pre`) runs this for Bash and MCP tool calls in the Claude Code session.
- `tests/greenjobs_redesign/platform/*.test.mjs` matches 81 files, over the limit, so the session refuses the Bash command.

GitHub Actions does not read `.claude/` and does not run this gate. CI runs the same glob unchanged (`run_tests.sh:77`). I did not split the glob, wrap it in a script, or raise the limit to get under it. A local full platform run is therefore not possible in this session. Whether to grant a local exception is an operator decision (see section 8).

## 6. Nightly

- `regression-full` (03:17 UTC): `run_tests.sh` (includes the platform glob), full pytest over `tests/greenjobs_redesign` (1307 collected; the full run has not been executed, see section 7), Worker Vitest, the 12 journeys, the tenant-isolation run.
- `performance` (report only, per `08_test_perf.md` policy): timed smoke, DPA and uptime runs, written to an artifact `greenjobs-perf-timings`. The staging load test (`perf/load_test.py --check`) runs only when repo variable `GJ_NIGHTLY_STAGING_LOAD` is `true`. It targets `*.pages.dev` and `*.workers.dev` staging hosts and sends rate-limited dry-run apply POSTs.
- `mutation-proposed` (PROPOSED, off): runs only when repo variable `GJ_MUTATION_ENABLED` is `true`. Tool: Stryker `@stryker-mutator/core@10.1.1` with `@stryker-mutator/vitest-runner@10.1.1` (both published 2026-10-23, at least two weeks old, both verified to exist on npm) against the Worker JavaScript, which holds the tenant-isolation logic. Requires `platform_worker/stryker.conf.mjs`, which does not exist yet. Cost: **estimate, not measured**. Expected to scale with mutant count times the 2.3 s Vitest run; capped at 60 minutes by `timeout-minutes`. Python mutation (mutmut) is not wired.

Nightly failures are visible in the Actions tab only. No alert is wired.

## 7. Unverified (needs a real GitHub run)

1. Every job on a GitHub-hosted runner, including `sast`'s `workspace_sast.py` path.
2. `playwright install --with-deps chromium` on the runner, and the journeys' Chromium launch there. Local run used `/usr/bin/google-chrome`; the harness BLOCKED path would show up as a skip, which now fails the job.
3. `requirements-greenjobs.txt` installs under Python 3.13 on a clean runner. Local smoke and DPA ran on the local 3.13 install.
4. `wrangler dev` started with `nohup ... &` survives across steps and is answered on `localhost:8787` in CI. The cleanup `pkill -f "dev --local --config .tmp/security_qa/wrangler.toml"` matches the wrangler `cli.js` argument list; wrangler's workerd child processes may remain until the runner is discarded.
5. The full nightly pytest directory (1307 tests) has never been run end to end in this session. Some files may need live credentials or network and will fail nightly.
6. Mutation: not run, cost not measured.
7. `npm audit` advisories reported by `npm ci` in `platform_worker` were not investigated.
8. Product finding F1 (`src/index.js:50` `FALLBACK_HEADER` named export and `:565` `RateCounter` re-export break `wrangler dev` with "Incorrect type for map entry"). CI works around it in the generated test config with `entry.js`. Production is not verified by this change; the fix belongs in product code and is not in scope here.

## 8. Operator decisions needed

1. **PR gating versus the 29 Nov decision.** The 29 Nov header in `greenjobs_ci.yml` excluded PRs to save Actions minutes. The 11 Dec brief requests PR gating with the full pack. This change follows the brief. The cost is roughly the sum of the six jobs per PR push; no measured figure exists yet.
2. Enable the six required checks (section 2).
3. Whether to allow the local platform glob run through a redteam exception. Not needed for CI.
4. Whether to set `GJ_NIGHTLY_STAGING_LOAD` and `GJ_MUTATION_ENABLED`.
5. Whether to fix F1 in product code.
