# GreenJobs maintenance release 2026-12-15: GO/NO-GO package

Prepared 15 Dec 2026, 19:00 CET; updated 19:45 CET. **Verdict: NO-GO.** The verdict is NO-GO because operator decisions are pending (section 4) and there is no successful staging deploy and smoke of the final candidate. No production change has been made.

Evidence levels: E1 source-inspected, E2 test-executed, E3 staging-observed, E4 production-observed.

## 1. Identity (the 22-item package, section 16 of the directive)

| # | Item | Value | Level |
|---|---|---|---|
| 1 | Production (baseline) sha | 78e6043442f9cbf7f1006c4da947539b3171d960, worker_version e8e2b26b-2d84-4bdc-a49e-dd7b2de6009d | E4 |
| 2 | LKG recorded | bootstrap run 49587301300 (Pages ie 0cca8547, uk af019a68) | E3 |
| 3 | Candidate sha | **3f5e336aab393c80440b4bb0aca5036bc4f5a394** on `release/2026-12-15-small-fixes` (fast-forward from eea8efd; adds the minimal P2-17/18 parts of c5c2cdb). Supersedes eea8efd | E2 |
| 4 | Candidate scope | 78e6043..eea8efd: 52 files, +3337/-259; 0 migrations (last 0021), erase.js absent, redirect files identical to production, cross-country sign-in only in an incident doc. eea8efd..3f5e336: 5 files, +291/-8 (entitlements.js, employer.js, 3 test files) | E2 |
| 5 | Excluded from the batch | GRE-11 erase (899571f), legacy-domain redirect config (5533aad), board logos (eea8efd, depend on redirects), migration 0022, main-only changes | E1/E2 |
| 6 | Tooling sha (main) | 770e6d00c04fd3850851057f1941f8bf136d46f4 (moving ref today; pinned in the correction) | E1 |
| 7 | Generated assets | export run twice: zero diff, site_assets.gen.js sha256 c88a223f (stable) | E2 |
| 8 | Committed site/ snapshot | not reproducible locally (248 mod / 22 new); release rebuilds Pages from live data, so the snapshot does not ship | E1, non-blocking |
| 9 | Branch CI (candidate's own jobs) | eea8efd: run 49600307014 success. 3f5e336: run 49613305733 (sast, python-pytest success; tests success (jobs 152788266430, 152788578260, 152788578364)) | E3 (Actions) |
| 10 | Full local suite | run_tests.sh EXIT 0, ALL GREEN: pytest 335+38, node 728 pass/0 fail/2 skip, 31/0, ops 389, unit+integration 1373/0/0, release 305, dashboard 15, Quick Match 25/0 | E2 |
| 11 | Trusted main CI vs candidate (Option A), GitHub Actions | 3f5e336: run 49615328867 job 152805389857, artifact 16918368243 (sha256:e2be2318...): security 112/0/0, tests 1875/0/2 skip, python-pytest 307/1 (test_dpa_guards Windows owner check, pid 4242; dpa_guard.py and the test are byte-identical in prod 78e6043, 3f5e336 and main, so outside the candidate diff; root cause not proven, re-run refused 403). eea8efd: run 49612813411, security 110/2 (P2-17/18). Overlay +25 harness files, 0 pruned, 6748 app files identical. Tamper tests 11/11 rejected. Branch claude/gj-trusted-ci-run-1797357940 4a8a101, not merged | E3 |
| 12 | Quick Match privacy | IE + UK, JS on and off: marker never in URL, fragment, navigations, ~105 requests, storage, cookies, IndexedDB, cache, history; no share control | E2 (static pages); Worker-rendered list pages not yet browser-checked |
| 13 | Schema / data compatibility | no migration in the diff; deploy applies 0001..0021 idempotently on staging; production applies migrations only after a Time Travel bookmark | E1/E2 |
| 14 | Mail | staging DRY_RUN="1": no mail sent; tests prove dry-run answers the same | E2 |
| 15 | Staging deploy + full smoke | NOT YET. PR #78 merged (main 9df6b65). eea8efd runs 49613058150 (2 attempts) and 49615174763: authorize passed, then the Worker deploy failed with Cloudflare API code 10013 on POST /deployments (version uploads succeed; Workers degraded on the Cloudflare status page). The third run deployed IE staging (version a0c4d066) but failed on UK, so staging is split. Smoke never ran. 3f5e336 needs PR #80 merged | E3 failed (provider) |
| 16 | Maintenance gate | FAIL (run 49571120578 on 4b26384; local impact on eea8efd) | E2 |
| 17 | Rollback | Worker + Pages auto-rollback on promote/smoke/record failure (drill tests pass); D1 never auto-restored | E1/E2 |
| 18 | D1 restore drill | not drilled | open |
| 19 | Locks | local lease tested; R2 lock stale-after-120-min untested | E1 |
| 20 | Evidence freshness | 24 h default; baseline_sha must equal LKG | E1 |
| 21 | Policy correction | `claude/gj-trusted-ci-gate` 6e38a89: 717 tests pass; not merged | E2 |
| 22 | Post-release check | staff sign-in IE + UK, /api/admin/jobs 200, real apply with CV, mail in inbox; roll back first on any failure | plan |

## 2. Gate verdict on eea8efd with the trusted-CI correction (local, real job results)

1. As run: FAIL. Blocked by security (P2-17, P2-18), tests (2 skips), ci_config, routing, 5 NOT-BUILT cases.
2. If P2-17/18 were fixed: FAIL. Blocked by 2 skips, ci_config, 5 NOT-BUILT.
3. If the 2 named skips were also allowed: only J1-COMPANY-004 and J1-ACCOUNTS-003..006 (NOT-BUILT) remain.

The negative proofs (D2): 17 binding negatives plus 6 jobs x (missing / failed / skipped / non-zero exit) all FAIL as required; 9 app-path overlay attempts refused.

## 3. Blocker register

| ID | Failure | Root cause | Class | Pre-existing | Resolution | Needs | Status |
|---|---|---|---|---|---|---|---|
| R1 | GRE-11 erase in batch | merged into release branch | destructive data | no | reverted 899571f | none | closed (E2) |
| R2 | redirect capability changed | 01527b5/1b6acbb | prod config | no | restored 5533aad | none | closed (E2) |
| R3 | board logos wrong without ?board= | keyed on redirect param | UX | no | held back eea8efd | ships with redirects | closed (E2) |
| R4 | worker-vitest, journeys, security jobs absent | release line has 3 jobs, policy needs 6 | process | yes | trusted CI from pinned main | merge approval | correction ready |
| R5 | ci_config blocks | any CI change blocks | process | yes | non-blocking only when trusted CI covers all jobs clean | merge approval | correction ready |
| R6 | required test files absent at sha | tests exist only on main | process | yes | overlay-only test evidence | merge approval | cleared in correction |
| R7 | P2-17, P2-18 folder add ignores CV visibility / entitlement | fix c5c2cdb only on main; production has the gap | security | yes | minimal parts of c5c2cdb in 3f5e336; 10/10 offline + main security suite 121/121; unfixed code fails 7/10 | R17 decision | fixed in candidate (E2) |
| R8 | security suites race in parallel | shared prepareRun | test infra | yes | --test-concurrency=1 | in correction | cleared |
| R9 | 4 staff-identity cases fail by construction | no staging staff Access identity | process | yes | staging staff identity | operator-held code | open |
| R10 | 5 NOT-BUILT cases required | matrix marks them NOT-BUILT | policy | yes | operator decision (build, or treat identical baseline/candidate as non-blocking) | approval | open |
| R11 | tooling not pinned | workflows check out `main` | provenance | yes | tooling_sha pinned, promote refuses empty | merge approval | correction ready |
| R12 | R2 stale lock untested | no test | recovery | yes | add test | none | open (low) |
| R13 | D1 restore not drilled | never automatic | recovery | yes | staged drill | window | open |
| R14 | site/ snapshot not reproducible | snapshot stale | build | yes | deploy rebuilds | none | non-blocking |
| R15 | 2 skips in tests job (GRE-5 editor corpus, render sweep) | need a production export (personal data) | process | yes | allow exactly those 2 named skips with reason text checked | approval | open |
| R16 | candidate not authorized for staging | allowlist | process | no | eea8efd: PR #78 merged; 3f5e336: PR #80 (one line) | merge approval for #80 | open |
| R17 | strict CV-visibility rule hides legacy candidates with no anonymity answer (absent, '' or unrecognised) from CV search, view and folder add | 3f5e336 accepts only an explicit "not anonymous" answer; production shows them | privacy / product | no | approve strict rule, or keep production's rule for search/view and enforce only the folder checks | operator (and likely client) | open; affected count not measured (production read not permitted from this session) |
| R18 | staging Worker deploy fails, code 10013 | Cloudflare API, intermittent (3 of 3 runs failed, IE succeeded once) | provider | no | retry when Cloudflare recovers; support ticket if it persists | none / ticket | open |

## 4. Decisions needed from the operator

1. Merge PR #80 (authorize 3f5e336). PR #78 is merged.
1a. R17: strict legacy CV-visibility rule, or production's rule for search/view.
2. Approve merging the trusted-CI correction (`claude/gj-trusted-ci-gate`).
3. Allow the 2 named corpus skips (R15), or provide a sanitised corpus path.
4. NOT-BUILT cases (R10): decide how the gate treats them.
5. Done in 3f5e336, subject to 1a.
6. Staging staff identity for R9.
7. Production promotion, after 1-6 and a staging smoke with 0 SKIP.
