# GreenJobs CI cost register, 16 Dec 2026 (13:50Z to 16:30Z)

Read-only analysis. Nothing was dispatched, re-run, cancelled, edited or pushed. Source: GitHub REST (`actions/runs`, `/jobs`, `/timing`, `check-runs/{id}/annotations`), workflow files at `origin/main` `9df6b658`, and the saved run lists since 9 Dec (355 runs after merging the 16 Dec refresh).

## Summary

1. 20 GreenJobs runs were created in the window up to the snapshot; 17 of them fall between 13:57Z and 15:21Z, which matches the operator's count. Three more started after billing resumed (15:58Z, 16:04Z, 16:04Z); two were still running at the snapshot, so their minutes are partial.
2. Measured job time: 247.8 job-minutes (285 if each job is rounded up to a whole minute). greenjobs-ci 137.1, greenjobs-trusted-ci-run 58.0, greenjobs-nightly 51.2, greenjobs-cd-staging 1.6.
3. Billed usage: the `/timing` endpoint answers for all 20 runs but reports `billable.UBUNTU.total_ms = 0` for every one, including 25-minute runs. Billed minutes and dollars are therefore not determinable from the API; none are inferred here.
4. Billing block confirmed by annotation text on three runs ("The job was not started because recent account payments have failed or your spending limit needs to be increased"): 49830528622 attempt 1 (15:16:59Z), 49830692062 (15:17:43Z), 49831541092 (15:21:29Z). Jobs ran again from 15:58:05Z. Attempt 2 of 49830528622 is a genuine SAST failure, not billing.
5. Branch protection: `GET branches/main/protection` and `GET rulesets` both return HTTP 403 "Upgrade to GitHub Pro or make this repository public to enable this feature" (not 404). The repository is private, so protection and required checks are unavailable on this plan: the "Required check" comments in `greenjobs_ci.yml` are convention, enforced only by `deploy/release_impact.json` `required_ci_jobs` (python-pytest, tests, sast, worker-vitest, security-tenant-isolation) in the release tooling.
6. Largest avoidable causes (section 2): docs-only changes running the full suite (35 of 160 measurable greenjobs-ci runs in 8 days), automatic cd-staging attempts (77 runs, 0 succeeded), and the same suites re-run on one SHA by a second workflow (trusted-ci, 4 of 20 runs in the window, 58 job-minutes).

## 1. Run register

### 1.1 Runs (20 in 13:50Z to 16:30Z; snapshot taken 16:10Z)

| # | Created | Workflow | Run id | Event | Head SHA | Branch | Job min (sum of job wall time) | Job min rounded up per job | Conclusion |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 13:57Z | greenjobs-ci | 49813598944 | pull_request | `0792b8d0` | claude/gj-gonogo-1215-1797357025 | 15.2 | 17 | success |
| 2 | 13:59Z | greenjobs-nightly | 49813969474 | workflow_dispatch | `0e9d18a9` | claude/gj-nightly-fix-1797429235 | 25.5 | 27 | success |
| 3 | 14:11Z | greenjobs-ci | 49816450931 | push | `05473460` | release/2026-12-15-small-fixes | 14.0 | 16 | success |
| 4 | 14:13Z | greenjobs-ci | 49816808567 | pull_request | `ad58ab46` | claude/gj-backup-capacity-1797429212 | 16.7 | 20 | success |
| 5 | 14:16Z | greenjobs-trusted-ci-run | 49817386363 | push | `8e4bdf5d` | claude/gj-trusted-ci-run-1797357940 | 21.9 | 24 | failure |
| 6 | 14:23Z | greenjobs-cd-staging | 49818968326 | workflow_run | `9df6b658` | main | 0.6 | 1 | failure |
| 7 | 14:25Z | greenjobs-ci | 49819267227 | pull_request | `0e9d18a9` | claude/gj-nightly-fix-1797429235 | 17.2 | 20 | success |
| 8 | 14:30Z | greenjobs-ci | 49820430395 | push | `11216ec5` | release/2026-12-15-small-fixes | 14.9 | 16 | success |
| 9 | 14:31Z | greenjobs-ci | 49820717859 | pull_request | `e9769d01` | claude/gj-auth-11216ec-1797431445 | 15.9 | 20 | success |
| 10 | 14:33Z | greenjobs-ci | 49821049385 | pull_request | `30546a1a` | claude/gj-gonogo-1215-1797357025 | 17.3 | 20 | success |
| 11 | 14:34Z | greenjobs-nightly | 49821298993 | schedule | `9df6b658` | main | 25.8 | 26 | failure |
| 12 | 14:37Z | greenjobs-trusted-ci-run | 49821977707 | push | `2af88bca` | claude/gj-trusted-ci-run-1797357940 | 14.8 | 17 | failure |
| 13 | 14:43Z | greenjobs-cd-staging | 49823160158 | workflow_run | `9df6b658` | main | 1.0 | 2 | failure |
| 14 | 14:53Z | greenjobs-trusted-ci-run | 49825292508 | workflow_dispatch | `2af88bca` | claude/gj-trusted-ci-run-1797357940 | 21.2 | 24 | success |
| 15 | 15:16Z | greenjobs-ci | 49830528622 | pull_request | `2af88bca` | claude/gj-trusted-ci-run-1797357940 | 0.9 | 2 | failure |
| 16 | 15:17Z | greenjobs-ci | 49830692062 | pull_request | `d85f3804` | claude/gj-gonogo-1215-1797357025 | 0.0 | 1 | failure |
| 17 | 15:21Z | greenjobs-ci | 49831541092 | pull_request | `7d544468` | claude/gj-gonogo-1215-1797357025 | 0.0 | 1 | failure |
| 18 | 15:58Z | greenjobs-ci | 49839621685 | pull_request | `0d6f5918` | claude/gj-gonogo-1215-1797357025 | 17.9 | 21 | success |
| 19 | 16:04Z | greenjobs-trusted-ci-run | 49840963630 | push | `4cf874e3` | claude/gj-trusted-ci-run-1797357940 | 0.1 | 1 | in progress at 16:10Z |
| 20 | 16:04Z | greenjobs-ci | 49840986093 | pull_request | `4cf874e3` | claude/gj-trusted-ci-run-1797357940 | 6.8 | 9 | in progress at 16:10Z |

Total: **247.8 job-minutes** measured (285 if each job is rounded up to a whole minute, the way GitHub meters; this is a derived count, not a billing figure). By workflow: greenjobs-ci 137.1, greenjobs-trusted-ci-run 58.0, greenjobs-nightly 51.2, greenjobs-cd-staging 1.6.

### 1.2 Per-job durations and billed usage

| Run id | Jobs (wall seconds, conclusion) | /timing endpoint |
|---|---|---|
| 49813598944 | sast: 36s success; python-pytest: 112s success; worker-vitest: 38s success; security-tenant-isolation: 142s success; tests: 480s success; journeys: 106s success | endpoint OK; billable UBUNTU total_ms=0 |
| 49813969474 | performance: 145s success; regression-full: 1383s success; mutation-proposed: skipped | endpoint OK; billable UBUNTU total_ms=0 |
| 49816450931 | sast: 22s success; python-pytest: 139s success; tests: 681s success | endpoint OK; billable UBUNTU total_ms=0 |
| 49816808567 | sast: 53s success; python-pytest: 140s success; security-tenant-isolation: 125s success; tests: 554s success; journeys: 89s success; worker-vitest: 40s success | endpoint OK; billable UBUNTU total_ms=0 |
| 49817386363 | resolve candidate sha: 7s success; trusted-ci: 948s success; verify: 237s failure; controls: 124s success | endpoint OK; billable UBUNTU total_ms=0 |
| 49818968326 | authorize: 34s failure; deploy-staging: skipped | endpoint OK; billable UBUNTU total_ms=0 |
| 49819267227 | sast: 57s success; journeys: 93s success; python-pytest: 137s success; worker-vitest: 35s success; tests: 616s success; security-tenant-isolation: 96s success | endpoint OK; billable UBUNTU total_ms=0 |
| 49820430395 | sast: 59s success; tests: 700s success; python-pytest: 138s success | endpoint OK; billable UBUNTU total_ms=0 |
| 49820717859 | sast: 26s success; security-tenant-isolation: 138s success; worker-vitest: 33s success; python-pytest: 149s success; tests: 487s success; journeys: 123s success | endpoint OK; billable UBUNTU total_ms=0 |
| 49821049385 | sast: 31s success; security-tenant-isolation: 141s success; tests: 582s success; journeys: 116s success; python-pytest: 129s success; worker-vitest: 38s success | endpoint OK; billable UBUNTU total_ms=0 |
| 49821298993 | regression-full: 1487s failure; performance: 58s failure; mutation-proposed: skipped | endpoint OK; billable UBUNTU total_ms=0 |
| 49821977707 | resolve candidate sha: 6s success; trusted-ci: 745s failure; verify: 20s failure; controls: 114s success | endpoint OK; billable UBUNTU total_ms=0 |
| 49823160158 | authorize: 61s failure; deploy-staging: skipped | endpoint OK; billable UBUNTU total_ms=0 |
| 49825292508 | resolve candidate sha: 5s success; trusted-ci: 1114s success; verify: 27s success; controls: 125s success | endpoint OK; billable UBUNTU total_ms=0 |
| 49830528622 | sast [attempt 1]: 2s failure; python-pytest: skipped; worker-vitest: skipped; security-tenant-isolation: skipped; journeys: skipped; tests: skipped; sast [attempt 2]: 53s failure; tests: skipped; security-tenant-isolation: skipped; journeys: skipped; worker-vitest: skipped; python-pytest: skipped | endpoint OK; billable UBUNTU total_ms=0 |
| 49830692062 | sast: 2s failure; journeys: skipped; worker-vitest: skipped; tests: skipped; security-tenant-isolation: skipped; python-pytest: skipped | endpoint OK; billable UBUNTU total_ms=0 |
| 49831541092 | sast: 2s failure; journeys: skipped; tests: skipped; worker-vitest: skipped; python-pytest: skipped; security-tenant-isolation: skipped | endpoint OK; billable UBUNTU total_ms=0 |
| 49839621685 | sast: 57s success; python-pytest: 135s success; worker-vitest: 33s success; journeys: 122s success; security-tenant-isolation: 97s success; tests: 633s success | endpoint OK; billable UBUNTU total_ms=0 |
| 49840963630 | resolve candidate sha: 5s success; trusted-ci: running at snapshot | endpoint OK; billable UBUNTU total_ms=0 |
| 49840986093 | sast: 52s success; python-pytest: 139s success; journeys: 84s success; tests: running at snapshot; worker-vitest: 36s success; security-tenant-isolation: 98s success | endpoint OK; billable UBUNTU total_ms=0 |

### 1.3 Scope, mandate, equivalence, supersession

| Run id | Test scope | Mandatory? | Equivalent evidence already existed (same workflow, same SHA)? | Superseded / cancelled? | Note |
|---|---|---|---|---|---|
| 49813598944 | sast + python-pytest + tests + worker-vitest + journeys + security-tenant-isolation (6 jobs) | Yes (PR gate) | No | No | PR 79, qa-Markdown-only PR; D1 would skip 3 jobs |
| 49813969474 | regression-full (offline pack + full pytest dir + journeys + tenant isolation) + performance | No (manual dispatch to prove nightly fix, PR 82) | No | No | Dispatch on a branch; same SHA 0e9d18a9 then also ran greenjobs-ci (49819267227) |
| 49816450931 | sast + python-pytest + tests + worker-vitest + journeys + security-tenant-isolation (6 jobs) | Yes (release candidate push) | No | No | Ran 3 jobs only: release branch carries an older greenjobs_ci.yml |
| 49816808567 | sast + python-pytest + tests + worker-vitest + journeys + security-tenant-isolation (6 jobs) | Yes (PR gate) | No | No | PR 81, code change |
| 49817386363 | resolve + trusted-ci (all 6 CI suites on pinned candidate) + verify + controls | No (workflow exists only on PR 84 branch) | Partly: candidate 3f5e336a | No | verify job failed; push trigger fired on a tooling edit |
| 49818968326 | authorize only (deploy-staging skipped) | No | n/a | n/a | Automatic attempt after 49816450931; SHA 05473460 not pinned in release_branches.json; authorize failed in 34 s |
| 49819267227 | sast + python-pytest + tests + worker-vitest + journeys + security-tenant-isolation (6 jobs) | Yes (PR gate) | No | No | PR 82, workflow + test change |
| 49820430395 | sast + python-pytest + tests + worker-vitest + journeys + security-tenant-isolation (6 jobs) | Yes (release candidate push) | No | No | 3 jobs only (older workflow file on release branch) |
| 49820717859 | sast + python-pytest + tests + worker-vitest + journeys + security-tenant-isolation (6 jobs) | Yes (PR gate) | No | No | PR 83, pins 11216ec5 in release_branches.json |
| 49821049385 | sast + python-pytest + tests + worker-vitest + journeys + security-tenant-isolation (6 jobs) | Yes (PR gate) | No | No | PR 79, qa-Markdown-only; D1 would skip 3 jobs |
| 49821298993 | regression-full (offline pack + full pytest dir + journeys + tenant isolation) + performance | Yes (scheduled nightly; ran 14:34Z, cron is 03:17Z, delayed by GitHub) | No | No | Failed: regression-full and performance |
| 49821977707 | resolve + trusted-ci (all 6 CI suites on pinned candidate) + verify + controls | No (branch-only workflow) | Yes: candidate 11216ec5 passed greenjobs-ci push 49820430395 13 min earlier (3 of 6 jobs) | No | trusted-ci job failed |
| 49823160158 | authorize only (deploy-staging skipped) | No | n/a | n/a | Automatic attempt after 49820430395; 11216ec5 not yet pinned on main; authorize failed in 61 s |
| 49825292508 | resolve + trusted-ci (all 6 CI suites on pinned candidate) + verify + controls | No (manual dispatch) | Yes: third trusted run of the day; candidate 3f5e336a already ran in 49817386363 | No | Success; same tooling SHA 2af88bca as 49821977707 |
| 49830528622 | sast + python-pytest + tests + worker-vitest + journeys + security-tenant-isolation (6 jobs) | Yes (PR gate) | No for greenjobs-ci on 2af88bca; the trusted-ci workflow ran the same 6 suites from this branch 3 times | No | Attempt 1: billing block (sast 2 s, not started). Attempt 2 at 15:58Z: genuine SAST failure on changed Python |
| 49830692062 | sast + python-pytest + tests + worker-vitest + journeys + security-tenant-isolation (6 jobs) | Yes (PR gate) | No | Yes: superseded 4 min later by 7d544468 | BILLING: job not started. PR 79 qa-Markdown-only |
| 49831541092 | sast + python-pytest + tests + worker-vitest + journeys + security-tenant-isolation (6 jobs) | Yes (PR gate) | No | Yes: superseded by 0d6f5918 at 15:58Z | BILLING: job not started. PR 79 qa-Markdown-only |
| 49839621685 | sast + python-pytest + tests + worker-vitest + journeys + security-tenant-isolation (6 jobs) | Yes (PR gate) | No | No | PR 79 qa-Markdown-only; first run of this PR after billing resumed; D1 would skip 3 jobs |
| 49840963630 | resolve + trusted-ci (all 6 CI suites on pinned candidate) + verify + controls | No (branch-only workflow) | Yes: candidate 11216ec5, third suite run on that SHA today | No | Push trigger on tooling edit |
| 49840986093 | sast + python-pytest + tests + worker-vitest + journeys + security-tenant-isolation (6 jobs) | Yes (PR gate) | No | No | PR 84, code change |

## 2. Workflow analysis (files at origin/main 9df6b658; counts 9 Dec 00:31Z to 16 Dec 16:08Z, 8 days)

### 2.1 Measured counts

| # | Question | Measured | Evidence |
|---|---|---|---|
| 1 | push + pull_request on the same SHA (greenjobs-ci) | 0 of 180 distinct SHAs; 0 same-SHA same-event repeats | 181 greenjobs-ci runs grouped by head_sha. `push` is limited to `main` and `release/**`, PRs come from `claude/*` branches, so the two triggers never meet on one SHA. No correction needed |
| 2 | Re-verification of an identical tree after merge | Every merged PR runs the full suite again on main's merge commit | By design: main is a release candidate line. Kept |
| 3 | Docs-only pushes to main running all 6 jobs | 24 of 76 main pushes with a resolvable SHA changed only Markdown under `deliverables/greenjobs_migration_2026-11-06/` (20 of them only under `qa/`); 12 of the 24 were cancelled by a newer push | Delta = previous greenjobs-ci SHA on main to this SHA, limited to the workflow's five trigger paths |
| 4 | Docs-only pull requests running all 6 jobs | 11 of 84 PR runs with a resolvable SHA belong to a PR whose whole GreenJobs-path diff is `qa/**/*.md` (5 success, 4 failure, 1 cancelled, 1 running). 5 of the 11 are in today's window (PR 79) | merge-base(origin/main, head) to head. A further 8 PR runs had a docs-only push delta on a PR that also holds code; GitHub evaluates `paths` on the whole PR diff, so those cannot be narrowed |
| 5 | cd-staging automatic attempts | 77 workflow_run runs: 40 failure, 37 skipped, 0 success. (The earlier "48 failure" figure is 40 workflow_run + 8 workflow_dispatch failures.) Failures median 43 s, 32.8 minutes wall in total; skipped runs start no runner | By day: 9 Dec 31, 10 Dec 19, 11 Dec 7, 13 Dec 2, 14 Dec 12, 15 Dec 4, 16 Dec 2 |
| 6 | cd-staging after the trigger was narrowed to `release/**` (commit 035bff65, 14 Dec 15:09Z) | 6 runs in 2 days, all `authorize` failures on release pushes whose SHA was not pinned in `release_branches.json` | Each follows a green greenjobs-ci push on `release/2026-12-15-small-fixes` by 2 to 4 s |
| 7 | Superseded runs | 43 cancelled greenjobs-ci runs (24 push, 19 pull_request), 208 wall-minutes spent before cancellation | `concurrency: greenjobs-ci-${{ github.ref }}`, `cancel-in-progress: true` |
| 8 | Obsolete-candidate runs | trusted-ci ran candidate `3f5e336a` twice and `11216ec5` twice today; `11216ec5` had already passed greenjobs-ci push 49820430395 | Workflow file exists only on PR 84's branch, not on main |
| 9 | Re-run attempts | 4 runs with run_attempt > 1 (49251166405 x5, 49532496003 x2, 49613058150 x2, 49830528622 x2) | runs list |

### 2.2 Findings per workflow file

| # | File | Finding | Disposition |
|---|---|---|---|
| 1 | greenjobs_ci.yml | `paths` includes `deliverables/greenjobs_migration_2026-11-06/**`, so any Markdown note triggers all 6 jobs. A plain path exclusion is NOT safe: 33 test files under `tests/greenjobs_redesign` name `.md` files (eye-review, acceptance map, runbooks), and the secret scan and member-data guard must see every committed file. Those tests all sit in `sast`, `python-pytest` and `tests`. The three local-Worker jobs (worker-vitest, journeys, security-tenant-isolation) read no qa Markdown (checked: only a comment in `security_routes_part2.test.mjs`; vitest reads `build/d1/schema.sql` and migrations, which are not `.md`) | Diff D1 (pull requests only) |
| 2 | greenjobs_ci.yml | `python-pytest` runs `tests/greenjobs_redesign/smoke` and the three DPA files; `tests` runs the same files again inside `run_tests.sh` (lines 74 and 87). Measured 112 to 149 s per run, on every completed run (106 successful runs in 8 days) | No diff: `python-pytest` is a named entry in `release_impact.json` `required_ci_jobs`; removing or thinning it weakens a mandatory check. Operator decision only |
| 3 | greenjobs_ci.yml | Caching: only `worker-vitest` uses `setup-node` `cache: npm`. No pip cache (pip install 8 to 39 s in 2 jobs), no npm cache in tests / journeys / security (npm ci 10 to 16 s in 3 jobs), Playwright + Chromium downloaded with `--with-deps` in 3 jobs (20 to 43 s each) | Diff D3 (pip + npm). Playwright cache not proposed: the split between browser download and apt packages is not measurable from the API |
| 4 | greenjobs_ci.yml | Setup overhead per job today (checkout + setup + installs before the first test step): sast about 20 to 30 s of 22 to 59 s; python-pytest about 45 to 55 s of 112 to 149 s; tests about 50 to 90 s of 480 to 700 s; worker-vitest about 25 s of 33 to 40 s; journeys about 45 to 75 s of 89 to 123 s; security about 35 to 45 s of 96 to 142 s. `sast` uses `fetch-depth: 0` (checkout 16 to 50 s) and it needs history for the diff base | Kept |
| 5 | greenjobs_ci.yml | Concurrency is per ref with cancel-in-progress on every ref, main and `release/**` included: 23 main runs and 1 release run were cancelled, so those SHAs have no complete evidence of their own (the next SHA carries it) | No cost correction; flagged as a verification gap for the operator, since turning cancellation off on main would add runs |
| 6 | greenjobs_ci.yml | The release branch `release/2026-12-15-small-fixes` carries an older copy of this file: its push runs execute 3 jobs (sast, python-pytest, tests), not 6 | Outside cost scope; release evidence on that branch lacks worker-vitest, journeys, security-tenant-isolation from greenjobs-ci |
| 7 | greenjobs_cd_staging.yml | `workflow_run` on every completed greenjobs-ci run for `release/**`. `authorize` has no concurrency group (by design) and does two checkouts, one with `fetch-depth: 0` (18 to 45 s). 0 of 77 automatic attempts succeeded; both successful staging deploys since 9 Dec were `workflow_dispatch` | Diff D2, needs the operator's word (it changes how a release reaches staging) |
| 8 | greenjobs_nightly.yml | `regression-full` runs `run_tests.sh` (513 to 617 s) and then the full pytest directory (663 to 807 s), which repeats every pytest file the pack already ran; `performance` times the same three entry points again. One scheduled run a day plus 1 dispatch today | Not touched (scheduled verification) |
| 9 | greenjobs_nightly / audit / promote / cd_staging | `upload-artifact` appears once per workflow; greenjobs-ci uploads none. No repeated artifact generation on main's files. trusted-ci (branch only) uploads the evidence pack on each of its runs | No correction |
| 10 | greenjobs_backup.yml, greenjobs_monitor.yml | Own single concurrency groups, `cancel-in-progress: false`. Monitor cron `*/10` produced 12 scheduled runs in 8 days (9 skipped), backup 8 | Not touched, per brief |
| 11 | greenjobs_trusted_ci_run.yml (PR 84 branch only) | `push` trigger on `claude/gj-trusted-ci-run-*` plus the PR's own greenjobs-ci run: each tooling push runs the six suites twice (once on the pinned candidate, once on the PR head). 4 runs, 58.0 job-minutes in the window | Recommendation before merge, no diff against main: dispatch-only trigger, since the candidate is an explicit input |

## 3. Proposed corrections (exact diffs against origin/main 9df6b658, NOT applied)

Each diff was produced with `diff -u` from the file at origin/main, checked with `git apply --cached --check` against a scratch index, parsed as YAML and passed through actionlint 1.7.12. Copies: `/tmp/claude-0/s/254238327527/scratchpad/reg/d/D1.diff`, `/tmp/claude-0/s/254238327527/scratchpad/reg/d/D2.diff`, `/tmp/claude-0/s/254238327527/scratchpad/reg/d/D3.diff`.

Landing note for D1 and D3: `release_impact.json` classes any change to `greenjobs_ci.yml` as `blocks_in_maintenance` ("changes how the mandatory tests or CI run"), so they must land on main outside a maintenance release and are not eligible for the release branch.

### D1. `ci-docs-only-pr-scope` (greenjobs_ci.yml)

1. What: on a pull request whose diff inside the five trigger paths is only `deliverables/greenjobs_migration_2026-11-06/qa/**/*.md`, skip worker-vitest, journeys and security-tenant-isolation. The decision and file count are written to the job log and the run summary (auditable disposition per run).
2. Avoided: 0 whole runs; 11 runs in 8 days qualify, about 10 a week, so about 29 job executions a week. At today's measured durations (36 s + 105 s + 125 s) that is about 4.4 job-minutes per run, about 42 a week (6 per run, about 58 a week, if rounded up per job).
3. Unchanged: sast (secret scan, config check), python-pytest (DPA and member-data guards) and tests (every test that reads a qa document) still run on those PRs. Pushes to `main` and `release/**` and manual dispatches always run all six jobs, so release-candidate evidence and `required_ci_jobs` on a release SHA are untouched. Any non-Markdown file, any file outside `qa/`, a deletion or rename of code, an empty diff or a missing base all fall back to the full suite. A skipped job reports "skipped", which GitHub counts as passing if protection is ever enabled.
4. Not covered on purpose: docs-only pushes to main (about 21 a week). Skipping them would remove full verification on main.

```diff
--- a/.github/workflows/greenjobs_ci.yml
+++ b/.github/workflows/greenjobs_ci.yml
@@ -38,6 +38,8 @@
   sast:
     runs-on: ubuntu-latest
     timeout-minutes: 10
+    outputs:
+      docs_only: ${{ steps.scope.outputs.docs_only }}
     steps:
       - name: Checkout
         uses: actions/checkout@v4
@@ -75,6 +77,29 @@
           echo "count=$(wc -l < "$RUNNER_TEMP/gj.txt" | tr -d ' ')" >> "$GITHUB_OUTPUT"
           cat "$RUNNER_TEMP/gj.txt"
 
+      # Cost scope (16 Dec): a PULL REQUEST whose GreenJobs-path diff is only Markdown under .../qa/ skips only the three
+      # local-Worker jobs (worker-vitest, journeys, security-tenant-isolation), which read no such file.
+      # sast, python-pytest and tests still run. Pushes to main and release/** and dispatches run all six.
+      - name: Scope (pull request that changes only qa Markdown)
+        id: scope
+        env:
+          EVENT: ${{ github.event_name }}
+          BASE_PR: ${{ github.event.pull_request.base.sha }}
+        run: |
+          docs_only=false
+          if [ "$EVENT" = "pull_request" ] && git cat-file -e "$BASE_PR^{commit}" 2>/dev/null; then
+            # same five paths as the `on:` filters above; a file outside them never triggered this workflow
+            git diff --name-only --no-renames "$BASE_PR" HEAD -- \
+              execution/gtm_client_workflows/greenjobs_redesign deliverables/greenjobs_migration_2026-11-06 \
+              deliverables/greenjobs_redesign_2026-09-22/src tests/greenjobs_redesign \
+              ':(glob).github/workflows/greenjobs_*.yml' > "$RUNNER_TEMP/all.txt"
+            if [ -s "$RUNNER_TEMP/all.txt" ] && ! grep -Evq '^deliverables/greenjobs_migration_2026-11-06/qa/.+\.md$' "$RUNNER_TEMP/all.txt"; then
+              docs_only=true
+            fi
+          fi
+          echo "docs_only=$docs_only" >> "$GITHUB_OUTPUT"
+          echo "scope: docs_only=$docs_only ($(wc -l < "$RUNNER_TEMP/all.txt" 2>/dev/null || echo 0) changed files)" | tee -a "$GITHUB_STEP_SUMMARY"
+
       - name: Secret scan (changed files)
         if: steps.changed.outputs.count != '0'
         run: |
@@ -175,6 +200,7 @@
   # Required check: worker-vitest
   worker-vitest:
     needs: sast
+    if: needs.sast.outputs.docs_only != 'true'
     runs-on: ubuntu-latest
     timeout-minutes: 15
     defaults:
@@ -200,6 +226,7 @@
   # Required check: journeys
   journeys:
     needs: sast
+    if: needs.sast.outputs.docs_only != 'true'
     runs-on: ubuntu-latest
     timeout-minutes: 30
     steps:
@@ -233,6 +260,7 @@
   # runtime with placeholder secrets only (local_worker_setup.mjs); no production secret is used.
   security-tenant-isolation:
     needs: sast
+    if: needs.sast.outputs.docs_only != 'true'
     runs-on: ubuntu-latest
     timeout-minutes: 25
     env:
```

### D2. `cd-staging-dispatch-only` (greenjobs_cd_staging.yml) — needs the operator's word

1. What: remove the `workflow_run` trigger. Staging is then reached only by `workflow_dispatch` from main with `sha` and `release_branch`, which is how both successful deploys since 9 Dec ran.
2. Avoided: 77 runs in 8 days historically (about 67 a week); at the rate since the 14 Dec narrowing, 6 runs in 2 days, about 21 a week, each a 34 to 61 s `authorize` job that ends red.
3. Unchanged: the `authorize` job, the `release_branch_gate.py` check against main's `release_branches.json`, the `staging-gj` environment, the deploy concurrency group and the R2 lock are untouched; nothing can deploy that could not deploy before. The `workflow_run` clause left in the `if:` expression is then dead and harmless.
4. Changed, hence the operator's word: a pinned release SHA no longer stages automatically after its CI goes green; someone must dispatch it. The fail-closed red run that today records "this SHA was refused" also disappears.
5. Alternative if the operator declines: keep as is. The cost is about 1 job-minute per release push.

```diff
--- a/.github/workflows/greenjobs_cd_staging.yml
+++ b/.github/workflows/greenjobs_cd_staging.yml
@@ -10,10 +10,8 @@
 # staging-gj; no workflow-level env, and the env-less authorize job reads no secret.
 
 on:
-  workflow_run:
-    workflows: ["greenjobs-ci"]
-    types: [completed]
-    branches: ["release/**"]
+  # workflow_run entry removed 16 Dec (CI cost register): 77 automatic attempts since 9 Dec, 0 succeeded. Stage a
+  # release sha by dispatch from main with sha + release_branch; the authorize job below is unchanged.
   workflow_dispatch:
     inputs:
       sha:
```

### D3. `ci-pip-npm-cache` (greenjobs_ci.yml) — optional, low value

1. What: `cache: pip` on the two Python 3.13 setups, keyed on `requirements-greenjobs.txt`; `cache: npm` on the three Node setups that run `npm ci` for `platform_worker`, keyed on its lockfile (the same key worker-vitest already uses).
2. Avoided: 0 runs. Expected about 0.5 to 1 job-minute of raw time per full run (5 installs of 8 to 39 s each become cache restores). With per-job rounding the billed effect may be nil. Stated as an expectation, not measured.
3. Unchanged: the same pinned versions install from the same lockfile and requirements file; no test, job or trigger changes. Caches are scoped per branch by GitHub; a pull request cannot write a cache that main reads.
4. Applies independently of D1 (the hunks do not overlap; if both are wanted, apply D1 first, then D3 applies with line offsets).

```diff
--- a/.github/workflows/greenjobs_ci.yml
+++ b/.github/workflows/greenjobs_ci.yml
@@ -111,6 +111,8 @@
         uses: actions/setup-python@v5
         with:
           python-version: "3.13"
+          cache: pip
+          cache-dependency-path: execution/gtm_client_workflows/greenjobs_redesign/requirements-greenjobs.txt
 
       # browser_smoke.mjs (deploy/) resolves playwright from the repo root or /opt/node22; without this step
       # the two browser smoke tests got {"error": "playwright not installed"} and KeyError 'checks' (CI run 48777679970).
@@ -148,11 +150,15 @@
         uses: actions/setup-python@v5
         with:
           python-version: "3.13"
+          cache: pip
+          cache-dependency-path: execution/gtm_client_workflows/greenjobs_redesign/requirements-greenjobs.txt
 
       - name: Set up Node 22
         uses: actions/setup-node@v4
         with:
           node-version: "22"
+          cache: npm
+          cache-dependency-path: execution/gtm_client_workflows/greenjobs_redesign/platform_worker/package-lock.json
 
       - name: Install pinned Python packages and wrangler (a Dependabot PR tests its own bump here)
         run: |
@@ -210,6 +216,8 @@
         uses: actions/setup-node@v4
         with:
           node-version: "22"
+          cache: npm
+          cache-dependency-path: execution/gtm_client_workflows/greenjobs_redesign/platform_worker/package-lock.json
 
       - name: Install worker dependencies (wrangler is used by some journeys' helpers)
         run: npm ci --prefix execution/gtm_client_workflows/greenjobs_redesign/platform_worker
@@ -245,6 +253,8 @@
         uses: actions/setup-node@v4
         with:
           node-version: "22"
+          cache: npm
+          cache-dependency-path: execution/gtm_client_workflows/greenjobs_redesign/platform_worker/package-lock.json
 
       - name: Install worker dependencies (wrangler)
         run: npm ci --prefix execution/gtm_client_workflows/greenjobs_redesign/platform_worker
```

## 4. Not proposed, with reason

1. Removing or merging `python-pytest` into `tests`: it is a named mandatory job in `release_impact.json`.
2. Excluding Markdown from `paths`: tests read those files, and with no branch protection the skipped workflow would leave no check at all on the commit.
3. Any change to `main` / `release/**` push verification, nightly, audit, backup or monitor schedules.
4. Disabling cancel-in-progress on main: raises cost; listed as a verification gap in 2.2 row 5.
5. Process lever outside the workflow files: 24 docs-only pushes to main in 8 days (about 21 a week) each start a full release-candidate run. Landing qa notes in one batch per work unit would avoid most of them with no workflow change; that is an operator working-practice decision.

## 5. Method limits

1. 9 of 177 greenjobs-ci push / pull_request runs have a SHA no longer fetchable (deleted branches); they are excluded from the docs-only counts.
2. PR docs-only classification uses today's `origin/main` merge-base, not the PR base at event time.
3. Job minutes are sums of job wall time from the jobs API (queue time excluded); runs 49840963630 and 49840986093 were still running at the snapshot.
4. The link from a cd-staging run to its triggering CI run is by timestamp (2 to 4 s after the CI run completed); the runs API does not expose it.
