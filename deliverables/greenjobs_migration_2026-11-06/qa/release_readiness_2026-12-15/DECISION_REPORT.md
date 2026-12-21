# GreenJobs release 4b26384: consolidated release-readiness decision report

Date: 15 Dec 2026. Release: `4b2638432b663c2b6cf61dbff9703992344bfee8` (branch `release/2026-12-15-small-fixes`). Tooling: main `ba7f1b6`.
Companion files: `acceptance_97_cases.md` (the 97 cases one by one), `pipeline_trace.md` (stage trace; its rows 4, 5 and 7 date from an earlier run and are superseded by section 1 below).

**Decision: NOT RELEASABLE TODAY under the current acceptance policy.** Staging deploy and the full staging smoke pass. The promote evidence gate and the post-deploy gate cannot pass as built. 51 mandatory cases have no verification method, and 3 production-only cases can only fail. Promote has not been dispatched. Production is untouched.

## 1. Current staging result (run 49539347471, GitHub Actions, dispatched from main for 4b26384)

| Item | Result | Evidence |
|---|---|---|
| Workflow | success (authorize + deploy-staging) | run 49539347471 |
| Staging deploy | both Workers + IE/UK Pages; D1 bookmark; "No migrations to apply!" | job log |
| Full smoke | PASS, 68 checks, 0 FAIL, 0 SKIP, admin write flow included; export_auth now passes | `smoke staging-gj (full): PASS` |
| R2 record + smoke push, unlock | ok (sha256 2b979bd7321c, 98d708676e73) | job log |
| Evidence artifact | `greenjobs-staging-evidence-4b26384...` (id 16880801073) | artifact |
| 97-case matrix | PASS 24, FAIL 11, BLOCKED 34, NOT_AUTOMATED 19, NOT-BUILT 9 | staging_evidence.json |
| Evidence gate | FAIL `['failed','unverifiable']`: 24/93 pre_deploy PASS | check-evidence report |

Security probe (anonymous curl, read-only, this session): staging Pages IE/UK `/admin/` and `/api/admin/jobs` return 302 to the Access login; the staging Worker returns 401; www.greenjobs.ie and www.greenjobs.co.uk `/api/admin/jobs` return 302 to Access. **Anonymous admin access is correctly refused.** The 4 matrix FAILs that claimed otherwise are runner defects (section 3).

Production today: greenjobs.ie goes to www then /ie/; greenjobs.co.uk goes to www then /uk/; `/uk/` returns 200 `x-gj-render: static-stamped`. The new platform is serving the previous release.

## 2. Dependency assessment (SHA to production verification and recovery)

| # | Stage | Status | Basis |
|---|---|---|---|
| 1 | SHA/branch authorization (release_branch_gate) | VERIFIED | run 49539347471 authorize |
| 2 | CI for the SHA | UNVERIFIED this session | verify_ci_green runs inside promote; not re-checked |
| 3 | Staging credentials (CF token, Access pair, build token, R2) | VERIFIED | deploy + smoke export_auth PASS |
| 4 | Staging deploy | VERIFIED | run log |
| 5 | Staging full smoke | VERIFIED | 68 PASS / 0 SKIP |
| 6 | Staging record + R2 evidence storage/retrieval | VERIFIED (write); retrieval by promote UNVERIFIED | R2 push ok; promote never ran |
| 7 | 97-case evidence generation | VERIFIED runs; output defective | 3 matrix crashes (section 3) |
| 8 | Evidence gate (check-evidence) | **BLOCKED by construction** | gate requires every pre_deploy PASS; 51 have no verifier, 9 NOT-BUILT |
| 9 | Production approval (env `production` reviewers) | UNVERIFIED | GitHub env API returns 403 here |
| 10 | Prod credentials (GREENJOBS_PROD_CLOUDFLARE_API_TOKEN, _BUILD_TOKEN, GREENJOBS_LEDGER_R2_API_TOKEN) | UNVERIFIED | secret listing returns 403 |
| 11 | Config preflight + fail-closed target check | VERIFIED staging path; prod UNVERIFIED | unit tests + staging run |
| 12 | Prod D1 migration level / data preservation | UNVERIFIED | payload carries 0001-0021, no destructive migration expected; 0022 not in payload; prod applied level unknown |
| 13 | Prod Worker + IE/UK Pages deploy | UNVERIFIED | promote never ran |
| 14 | Prod read-only smoke | UNVERIFIED | export_auth SKIPs if build token unset, FAILs if wrong |
| 15 | Prod production_only matrix + post-deploy gate | **BLOCKED by construction** | 3 inbox cases are always NOT_AUTOMATED, so the gate fails and **automatic rollback fires on every promote** |
| 16 | Automatic rollback (Worker + Pages) | UNVERIFIED in pipeline | structural tests only; drills ran on legacy staging (22-23 Nov) |
| 17 | D1 recovery | VERIFIED manually (restore drill 14 Dec, 5,095,755 rows); never automatic | rollback leaves D1 untouched by design |
| 18 | Alert + record | UNVERIFIED | present in YAML |
| 19 | Post-release health, customer access | UNVERIFIED | depends on 13-15 |

No downstream stage is marked verified because its code exists or its unit tests pass (310 tests passed, main_ro; used only as supporting evidence).

## 3. Confirmed blockers (all examined, not just the latest)

1. **Policy gap, gate cannot pass.** 51 pre_deploy cases (23 P0) have no verification method at all; 9 are NOT-BUILT; the gate does not accept smoke checks or manual evidence. Needs an operator policy decision.
2. **Post-deploy gate always fails.** J1-SIGNIN-006, J2-SIGNIN-001, J3-PROFILE-001 need an inbox; promote would deploy, fail its own gate and roll back. Needs a policy decision (or an inbox runner, 3-4 h).
3. **Runner defects (tooling, not app):**
   1. `matrix_run crashed: KeyError: 'sub'`, 3 times (matrix_run.py reads `f0['sub']`/`e0['sub']`). Corrected after investigation: the crash hit the HTML report after the JSON was written, so it caused 0 of the 34 BLOCKED rows; it cost the exit code and report only.
   2. "Anonymous" admin probes return 200/403 where curl gets 302/401: the runner most likely sends Access service-token headers. False FAILs: J1-SIGNIN-011, J1-PERM-003, J6-UX-001, J6-SMOKE-001.
   3. J2-JOBS-003: Playwright `add_cookies` "Invalid cookie fields".
   4. J6-SANITY-001: sign-in-link 429, from the Worker's per-address cap of 3 being hit by repeated runs.
4. **Real FAILs needing data or a decision:** J1-SIGNIN-007/012, J1-ACCOUNTS-007, J1-PERM-001 need a staff Access identity on staging; J2-APPS-002 needs an application without a CV (fixture); J6-REGR-001 needs a scheduled daily prod regression.
5. **Unresolved:** J3-SEARCH-001 keyword count (IE 88 vs 69, UK 28 vs 19). Not yet known whether the app or the recompute is wrong. It must be investigated before release; a wrong public count is customer-visible.
   Update (15 Dec, later): resolved as a runner defect. The recompute ignored job descriptions; the app counts are correct (patched recompute equals the page on staging IE/UK and production IE/UK, 0 ID differences). Fixed in the runner commit.

## 4. Unverified downstream prerequisites

Production reviewers; existence and validity of the 3 prod secrets; prod D1 migration level; prod Worker/Pages deploy; prod smoke with the build token; rollback inside the promote workflow; alert path; CI status re-check for the SHA. None can be verified from this session: the GitHub env/secret API returns 403, and promote has never run.

## 5. Disposition of all 97 (details per case: `acceptance_97_cases.md`)

| Group | Count | P0 | Meaning |
|---|---|---|---|
| A: existing runner | 32 | 15 | Can produce PASS once the runner defects are fixed (24 PASS today) |
| B: covered by smoke, unmapped | 1 | - | J3-SEARCH-002 (smoke browser_apply_cv, account_apply_stored_cv) |
| C: no verification method | 51 | 23 | Missing automation is **not** a PASS; each needs a runner, a smoke mapping or manual evidence |
| D: NOT-BUILT (held) | 9 | - | Feature absent; gate treats them as held |
| E: production_only | 4 | - | J6-SMOKE-001 runnable; 3 inbox cases unverifiable |

Discrepancies between matrix, runners, evidence and gate:
1. The gate requires evidence the runners cannot produce: 60 pre_deploy cases cannot pass by construction.
2. The coverage map lists 41 PASS-able cases; matrix_signin always FAILs 4 of them, so the real number is 33-37.
3. build_evidence reads matrix JSON only; smoke results and manual evidence never reach the gate.
4. RUNNER_NEEDS omits staging_write, although 5 staging_write cases are implemented.
5. The gate ignores the case `coverage` field. TEST_MATRIX.md is missing from main; two registries carry stale counts.

## 6. Minimum durable corrections for today (proposed; none implemented)

| # | Correction | Policy change? | Effort |
|---|---|---|---|
| 1 | Fix runner defects 3.1-3.4 in one PR (KeyError, no Access headers on anonymous probes, cookie fields, rate-limit-aware sign-in link) | No | 2-3 h |
| 2 | Add a `verifier` field per case (runner, smoke_check, manual_evidence, not_built) and a CI lint that fails when a mandatory case has none | **Yes** | 1-2 h |
| 3 | build_evidence ingests smoke checks and signed manual evidence files; the gate accepts them per the verifier field | **Yes** | 2 h |
| 4 | Post-deploy gate: inbox cases verified by a defined method (manual evidence within N minutes, or an inbox runner) rather than failing by construction | **Yes** | 1 h (manual) / 3-4 h (runner) |
| 5 | Resolve J3-SEARCH-001 (app vs recompute) | No | 1 h |
| 6 | Staging fixtures: staff Access identity, application without CV | No | 1 h |

Without 2-4 the gate stays FAIL whatever else is fixed. All 97 requirements stay; no case is waived or moved to post-deploy because its automation is incomplete.

## 7. Operator actions (one request)

1. **Approve or reject** the acceptance contract in corrections 2-4: the verifier field + lint, smoke and manual evidence as accepted verification, and the method for the 3 inbox production-only cases. If approved, say whether manual evidence for the 23 P0 group-C cases is acceptable for this release.
2. **Confirm** (GitHub Settings > Environments > production): required reviewers exist, and GREENJOBS_PROD_CLOUDFLARE_API_TOKEN, GREENJOBS_PROD_BUILD_TOKEN, GREENJOBS_LEDGER_R2_API_TOKEN are present. Names only; no values.
3. **Provide** a staff Access identity usable on staging (for the 4 staff cases), or accept those 4 as manual evidence.
4. **Approve the promote run** in the `production` environment when it is dispatched.
5. No new credential, rotation or regeneration is requested.

## 8. Critical path and estimate

Approval (1) → corrections 1+5+6 run in parallel with 2-4 → staging re-run (about 25 min) → manual evidence for the remaining P0 C cases (if approved: 3-5 h for 23 cases) → evidence gate PASS → promote with approval (about 20 min) → prod smoke + post-deploy gate → verify both sites.
Estimate: 9-12 working hours after approval. Today's window ends at 21:00 CET, so **the earliest evidence-based production release is 16 Dec**, provided approval arrives by the start of that day and J3-SEARCH-001 is not an app defect.

## 9. Deferrable permanent improvements

1. Inbox runner (staging mail outbox or Gmail) for the 16 + 3 inbox cases.
2. Runners for the remaining staging_write cases, replacing manual evidence.
3. Staging-only Cloudflare token or account (isolation today is name-based; GREENJOBS_CF_TOKEN fallback can write to both).
4. End-to-end rollback drill of the promote workflow on staging-gj.
5. Scheduled daily prod regression (J6-REGR-001, GRE-INT-33).
6. Rebuild TEST_MATRIX.md and correct the stale registry counts.

## Validation of the release system (directive item 4)

| Scenario | Result |
|---|---|
| Valid evidence accepted | UNVERIFIED live (no complete evidence exists); unit-tested (test_staging_evidence_gate, 34 tests) |
| Missing/invalid evidence rejected | VERIFIED live: run 49539347471 gate FAIL on missing PASSes |
| Incorrect credentials fail safely | VERIFIED live: run 49538045225 export_auth 401 failed smoke and blocked the record |
| Staging cannot target prod | VERIFIED by fail-closed check + unit tests; limitation: shared account and fallback token |
| Failed deploy/verification triggers recovery | UNVERIFIED live; structural tests only. Cannot be executed safely without a prod promote |
| Rollback does not overwrite customer data | VERIFIED by design: rollback touches Worker and Pages only, never D1 |
| No undocumented manual steps | The D1 restore is manual and documented; promote approval is manual by design |

## Staging re-run after the runner fixes (15 Dec, run 49549912973)

CD from main ac4f58e (PR #75 merged) staged release 4b26384 on staging-gj. Smoke passed, and the gate verdict is FAIL. It is evaluated at 13:37Z and is valid for 24 h, so it expires at 16 Dec 13:37Z.

| | Run 49539347471 | Run 49549912973 |
|---|---|---|
| PASS (of 93 pre_deploy) | 24 | 30 |
| FAIL | 10 | 6 |
| BLOCKED | 34 | 32 |
| NOT-BUILT | 9 | 9 |
| NOT_AUTOMATED | 16 | 16 |

1. Six cases moved to PASS on both sites:
   1. J1-PERM-003 and J1-SIGNIN-011: anonymous probes now carry no token.
   2. J2-JOBS-003: cookie Path=/.
   3. J3-SEARCH-001: the keyword job-count discrepancy. The recompute now matches lib.js, and the site was correct.
   4. J6-SANITY-001: synthetic-account sign-in.
   5. J6-UX-001.
2. Six FAILs remain, and each is a real finding, not a runner defect:
   1. J1-SIGNIN-007, J1-SIGNIN-012, J1-ACCOUNTS-007 and J1-PERM-001 need a staff Access identity. The Worker refuses service tokens for staff routes by design.
   2. J2-APPS-002: the applicants page loads (HTTP 200), but for an application with no files the Files cell is blank instead of "no CV". The release code renders `''` there. This is a product gap and a spec question for the client. The fix sits outside this release's diff.
   3. J6-REGR-001: no daily production regression is scheduled. This is unchanged and is GRE-INT-33.
