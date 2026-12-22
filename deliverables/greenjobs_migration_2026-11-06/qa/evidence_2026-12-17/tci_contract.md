# GreenJobs trusted-CI contract, end to end (16-17 Dec 2026)

Worktree `/tmp/claude-0/s/254238327527/scratchpad/tci2`, branch `claude/gj-trusted-ci-run-1797357940`,
commit `095d064f` (local, not pushed) on top of `4cf874e3`.

Paths below: `D` = `execution/gtm_client_workflows/greenjobs_redesign/deploy`, `W` = `.github/workflows`,
`T` = `tests/greenjobs_redesign/test_trusted_ci_fail_closed.py`.
VERIFIED = read in code and/or exercised by a named local test. INFERRED = not exercised; depends on GitHub behaviour.

## 1. Verdict on the reported incompatibility

The earlier claim was "cd-staging's trusted-ci job would fail closed under the stricter verifier".

1. Mechanism REFUTED. Before `095d064f` neither cd-staging nor promote called `trusted_ci.py verify` at all; both
   passed `trusted_ci.json` only to `release_count_gate.py check-evidence` (the count gate, `verify_trusted_ci`).
   Nothing stricter ever ran, so nothing failed closed. VERIFIED (`git show 4cf874e3:W/greenjobs_cd_staging.yml`,
   lines 274-314 and 528-535; `git show 4cf874e3:W/greenjobs_promote.yml` 229-234).
2. Incompatibility CONFIRMED, and worse than stated: the stricter contract was simply not enforced at the staging gate
   or the production gate. Old-shape evidence (merged without `--reports-dir`, no `manifest/`, no `sast_steps.log`,
   no `vitest.json`) passes the count gate with 0 problems and all 6 jobs accepted, and fails `verify` with
   "raw: evidence has no report digests: counts are not bound to raw reports" plus integrity problems.
   VERIFIED by `T::test_the_old_cd_staging_evidence_shape_passes_the_count_gate_but_not_the_verifier`.
3. Further drift found in the old cd-staging job (all VERIFIED by reading the pre-change file):
   - inline Python check demanded `skip == 0`, while policy declares 2 allowed skips for `tests`: a second,
     different copy of the rules;
   - no `PW_CHROMIUM`, so the dashboard DOM suite self-skipped;
   - security suite did not run `security_folder_cv_gate.test.mjs` although it is overlaid;
   - no pre/post-overlay or post-run hash manifests, no `source-id`.
4. A second, structural incompatibility in the verifier itself: `verify_github` required
   `run.head_sha == tooling_sha`. That holds for `greenjobs_trusted_ci_run.yml` (tooling = `github.sha`) but not for a
   cd-staging run triggered by `workflow_run`, where the existing staging gate (`run_trust_problem`) already expects
   `head_sha == release sha`. Wiring `verify` in without addressing this would have rejected every release-branch
   staging run. VERIFIED in code (`D/trusted_ci.py` former line 683 vs `D/release_count_gate.py` 553-573);
   the real GitHub value of `head_sha` under `workflow_run` is INFERRED from that existing gate and its tests.

## 2. Hop table (state after `095d064f`)

| Hop | What is checked | Where | Status |
|---|---|---|---|
| 1 Candidate | exact 40-hex app sha; payload checkout HEAD == sha | `W/greenjobs_cd_staging.yml` authorize + "Hash manifest ... BEFORE the overlay" step | VERIFIED (read) |
| 1 Candidate | tooling sha = input or main tip, must be an ancestor of main | cd_staging authorize "Pin the release tooling sha" | VERIFIED (read) |
| 2 Trusted execution | 6 mandatory suites run from pinned tooling over the candidate; each records real exit code and continues | cd_staging trusted-ci steps, identical to the reference workflow | VERIFIED `T::test_cd_staging_produces_evidence_with_the_reference_workflows_steps` |
| 2 Overlay integrity | only allowlisted harness paths overlaid; pre/post-overlay hash manifests; `audit-overlay`; post-run `audit-overlay --scratch` + `source-id` | same steps; `D/trusted_ci.py` `verify_integrity` 479-534 | VERIFIED (tests in `T`, e.g. the `_no_manifest` tamper case) |
| 3 Structured reports | raw TAP / junit / vitest.json / tests.log / sast_steps.log kept; `merge --reports-dir` digests them, the job records and the manifests | cd_staging "Bind the trusted-CI evidence"; `report_digests` | VERIFIED (same equality test + `--reports-dir` assertion) |
| 3 Run identity | `run_id = cd-staging-<run id>-<attempt>` | merge step env `RUN_ID` | VERIFIED (read) |
| 4 Verifier, in job | count gate + recount from raw reports + report digests + source integrity; any failure, undeclared skip, missing record or sha mismatch fails the job; runs after the upload | cd_staging GATE step (`verify --in-job`) | VERIFIED (text test); behaviour VERIFIED by existing `T` tests |
| 4 Verifier, count gate half | kind/schema, app sha, tooling sha, cases sha256, run id, age 0-24 h, overlay sha vs `git show tooling:path`, per job fail 0 / exit 0 / pass >= 1, undeclared skips, command, test files | `D/release_count_gate.py` `verify_trusted_ci` 1045-1140 | VERIFIED (`test_trusted_ci_gate.py`) |
| 5 Staging gate | GitHub-bound `verify` (run exists, attempt, trusted workflow path, staging provenance, trusted-ci job completed + success, job-log counts == evidence, artifact zip sha256 == API digest, `trusted_ci.json` byte-identical) BEFORE `check-evidence`; a verifier reject fails the step after the gate has reported | cd_staging deploy-staging "Run the 97-case matrix ..." step | wiring VERIFIED `T::test_staging_and_promote_gates_run_the_full_verifier_before_the_count_gate`; verifier logic VERIFIED `T::test_a_cd_staging_run_is_bound_by_the_staging_provenance_rule`; live behaviour INFERRED |
| 5 Staging gate | trusted evidence run id bound to this run (`--run-prefix "$RUN_ID"`) | `check_maintenance` | VERIFIED (read; `test_maintenance_gate.py`) |
| 6 Acceptance evidence | `greenjobs-staging-evidence-<sha>` carries staging_evidence.json, trusted_ci.json, the verifier verdict `trusted_ci_verify.json`, matrix and gate reports; raw reports stay in `greenjobs-trusted-ci-<sha>` of the same run (90 days) | cd_staging upload steps | VERIFIED (read) |
| 7 Production gate | staging run found by artifact name, provenance + conclusion success (`find-staging-run`) | `W/greenjobs_promote.yml`; `run_trust_problem` | VERIFIED (`test_release_integration.py`) |
| 7 Production gate | downloads that run's `greenjobs-trusted-ci-<sha>`; `cmp` with the staging evidence copy; GitHub-bound `verify`; the gate then reads the verified artifact's copy | promote "The staging evidence of exactly this sha" step | wiring VERIFIED (same text test); live behaviour INFERRED |
| 7 Freshness / replay | evidence age 0-24 h (verifier and gate), run id + attempt resolved on GitHub, artifact digest, staging evidence `run_id` prefix, tooling sha equality | `verify`, `check-evidence`, jq checks in promote | VERIFIED in code and unit tests; INFERRED live |

## 3. What changed in `095d064f`

1. `W/greenjobs_cd_staging.yml`
   - trusted-ci job: steps from the pre-overlay hash to the GATE replaced by the reference workflow's steps
     (only the run-id prefix, artifact name and 90-day retention differ); job env gains `TCI`; the inline Python
     check is gone, the job ends in `verify --in-job`.
   - deploy-staging: runs `trusted_ci.py verify --repo` on the downloaded artifact before `check-evidence`; the count
     gate still reports by class; a verifier reject then fails the step. Verdict uploaded as `trusted_ci_verify.json`.
2. `W/greenjobs_promote.yml`: when the staging evidence carries `trusted_ci.json`, downloads the same run's
   trusted-CI artifact, requires byte identity, runs the GitHub-bound `verify`, and stops on any failure.
3. `D/trusted_ci.py` `verify_github`: for a run whose path is the cd-staging workflow, the `head_sha == tooling_sha`
   rule is replaced by the staging gate's own provenance rule (`run_trust_problem`: path, head repository, event,
   `release/**` + `head_sha == app sha` under `workflow_run`, `main` under dispatch). Run conclusion is not asked
   there (the run is still in progress at the staging gate); the trusted-ci job's conclusion is. The reference
   workflow keeps the tooling-head rule (`T::test_the_reference_workflow_keeps_its_tooling_head_binding`).
4. `D/release_count_gate.py` `run_trust_problem`: new keyword `concluded=True`; default behaviour unchanged
   (`T::test_run_trust_problem_still_demands_a_successful_concluded_run_by_default`).
5. `T`: 6 new tests (41 in the file).

Decision taken without the operator, flagged for review: item 3. It changes which rule binds a cd-staging run. It adds
checks for that path and removes one that could not hold on release-branch runs; under `workflow_dispatch` the pinned
tooling sha is no longer tied to the run's head by GitHub facts (it is tied by the consumer's expected value, the
evidence, and the overlay content hashes against `git show <tooling sha>:<path>`).

## 4. Local results

| Check | Result |
|---|---|
| `python3 -m pytest tests/greenjobs_redesign -q -k "trusted_ci or release or staging_evidence or promote"` | exit 0, 484 passed, 1355 deselected |
| the three `test_trusted_ci_*.py` files | exit 0, 148 passed |
| drill/, smoke/test_pipeline_hardening.py, test_maintenance_gate.py, test_release_integration.py (they read the workflow text) | exit 0, 328 passed |
| `yaml.safe_load` on the three workflows | parsed |
| actionlint on the three workflows | exit 0, no findings |
| drift tests against the pre-change workflows | both fail, as they must |

## 5. Not verifiable without a GitHub run

1. No cd-staging or promote run has executed these steps. Nothing was dispatched.
2. The value GitHub reports as `head_sha` / `head_branch` for a `workflow_run`-triggered cd-staging run is taken from
   the existing gate's assumption, not observed here.
3. The staging-gate `verify` runs while the run is in progress, with one attempt and no retry: whether the finished
   trusted-ci job's log and the artifact digest are always served by then is unknown. The reference workflow retries
   6 times for exactly this; if it proves flaky the step fails closed, it never passes wrongly.
4. The job-log count lines (`<job>: pass N fail N skip N exit N`) appearing in the cd-staging job log is expected
   because the steps are identical to the reference workflow's, whose real runs passed; not observed for cd-staging.
5. The runner behaviour of the added suite steps inside cd-staging (Chromium path, raw log tee) is the reference
   workflow's, proven only there.
6. Both workflows take their tooling from the pinned main sha: until this branch is on main, and for any explicit
   `tooling_sha` older than it, `trusted_ci.py` or its subcommands are absent and the steps fail closed.
7. Promote later than 24 h after the staging run is rejected on age by both the verifier and the count gate (unchanged
   policy, now enforced twice).
8. Trusted evidence stays optional at both gates when the file is absent (unchanged operator design: absent evidence
   only removes credit). It is mandatory-and-verified only when present.
9. The full `tests/greenjobs_redesign` suite (1,839 tests) was not run, only the subsets above.
