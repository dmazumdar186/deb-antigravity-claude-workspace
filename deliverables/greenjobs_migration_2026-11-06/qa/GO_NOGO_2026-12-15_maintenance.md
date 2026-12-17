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

## 5. 16 Dec update under GJ-CTO-RELEASE-V1.1.0 (register extended, not replaced)

Refs refreshed 16 Dec: main 9df6b65; production baseline 78e6043; candidate `release/2026-12-15-small-fixes` = **11216ec51def375cddd7d380642caf137c0519c4** (3f5e336 + 0547346 + 11216ec). 3f5e336 and PR #80 are superseded. Directive texts and changelog: `qa/directives/`.

### 5.1 Level 4 gates (0 / 5 / 10; same criteria all day)

The operator's provisional score was 55. Recalculated from evidence at the start of 16 Dec: **35/100**. Current: **40/100** (G2 0 to 5 at 15:17 UTC 16 Dec on runs 49825292508 and 49821977707; no other gate has run or deploy evidence yet that justifies a rise).

| Gate | Start | Now | Evidence for the score | What moves it to 10 |
|---|---|---|---|---|
| G1 source and release identity | 5 | 5 | exact-SHA allowlist works (PR #78); final SHA not yet authorised (PR #83 draft) | PR #83 merged, release manifest bound to 11216ec |
| G2 trustworthy CI | 0 | 5 | correction at tooling 2af88bca (draft PR #84, not merged): run 49825292508 on 3f5e336 SUCCESS with GitHub-bound verify PASS; run 49821977707 on 11216ec FAILURE, matching its real outcome (security job 117 pass / 4 fail, R19); 11 of 11 negative controls fail for the stated reason in each run; run 49817386363 failed closed on unreadable job logs, fixed in 2af88bca | correction merged to main and one trusted-CI run from main whose conclusion matches the job results; cd-staging's own trusted-ci job brought up to the stricter gate |
| G3 regression testing | 5 | 5 | nightly 49673633158 failed; fix run 49813969474 success on branch (PR #82, not merged) | PR #82 merged and one scheduled nightly passes |
| G4 release orchestration | 5 | 5 | cd-staging refuses unauthorised SHAs; `release.py stage` has no retry | one full orchestrated run on 11216ec |
| G5 consistent staging | 0 | 0 | staging split: IE Worker on eea8efd, UK Worker and both Pages on 4b26384 | cd-staging success on 11216ec, both editions |
| G6 acceptance and API contract | 5 | 5 | 97 cases registered; 0 run on staging for this candidate | maintenance gate on 11216ec after deploy, every case dispositioned |
| G7 security and data protection | 5 | 5 | 0547346 restores production's visibility rule, folder gate kept; branch CI 49816450931 success; trusted CI with main's tests expected 4 fails (R19) | R19 decided, trusted CI passes on the candidate |
| G8 backup and recovery | 5 | 5 | backup 49809409133 success at 91.7% of the 300 MiB client limit; restore drill 14 Dec accepted; PR #81 not merged | PR #81 merged, one parts-format backup and restore drill |
| G9 production promotion readiness | 0 | 0 | no staging smoke on the candidate | smoke 0 fail 0 skip, eligibility gate pass |
| G10 monitoring | 5 | 5 | monitor and daily alive mail run; a backup run that never starts raises nothing | second alert path, verified |

Override: none active today (the strict-visibility regression R17 was removed from the candidate before any deploy).

### 5.2 Component register (V1.1.0 section 4 statuses)

| Component | Location | SHA | Evidence | Applies to 11216ec | Status | Smallest next action |
|---|---|---|---|---|---|---|
| Folder CV gate (P2-17/18) | `platform_worker/src/routes/employer.js` | 0547346 | `folder_cv_gate.test.mjs`; CI 49816450931 | yes | 2 IMPLEMENTED, VALIDATION REQUIRED | staging proof on both editions |
| CV visibility rule | `platform_worker/src/accounts/entitlements.js` | 0547346 | text equal to 78e6043; 2,116 value pairs, 0 differences (worker report) | yes | 2 | same |
| Board logos, 6 of 8 | `src/js/main.js`, `src/assets/boards/` | 11216ec | `board_logos_h10.test.mjs`; local run_tests.sh ALL GREEN | yes | 3 PARTIALLY IMPLEMENTED | R20: 2 production redirect entries (operator) |
| Staging authorisation | `deploy/release_branches.json` | e9769d0 (PR #83) | gate test 18 passed | yes | 7 BLOCKED (merge approval) | operator merges PR #83 |
| Trusted-CI correction | branch `claude/gj-trusted-ci-run-1797357940` | 2af88bca | runs 49825292508 (positive, success), 49821977707 (11216ec, accurate failure), 49817386363 (failed closed, fixed); controls 11/11 in each | tooling | 2 | operator merge of draft PR #84; then align the cd-staging trusted-ci job (not run, read from the workflow only) |
| Staging deploy path | `greenjobs-cd-staging` | main | 10013 = Cloudflare incident opouehn312z5, 15 Dec 18:34-18:47 UTC, not UK-specific | yes | 2 | dispatch after PR #83 |
| Staging D1 schema | staging D1 | n/a | 23 migrations incl. 0022 (additive table, unused by the candidate; candidate ships 21) | caveat | 2 | record in the staging verdict |
| Acceptance registry | `tests/greenjobs_matrix/cases.json` | main | 97 cases: 33 staging-runnable, 4 staff-identity, 9 NOT-BUILT (5 required), 4 production-only, 47 without an automated verifier | yes | 3 | maintenance gate run on 11216ec |
| Nightly regression | `.github/workflows/greenjobs_nightly.yml`, `drill/test_staging_token_no_rotate.py` | 0e9d18a (PR #82) | run 49813969474 success | tooling | 2 | merge approval, then a scheduled run |
| Backup capacity | `ops/d1_backup.py`, `ops/d1_restore_drill.py` | ad58ab4 (PR #81) | 7 checks success; 25 tests offline | tooling | 2 | merge approval, one live parts run and drill |
| Restore drill | `qa/evidence/d1_restore_drill_2026-12-14.json` | n/a | operator acceptance recorded 14 Dec | single-object format only | 1 VERIFIED, REUSE | none until the parts format is live |
| Synthetic corpus (R15) | branch `claude/gj-synthetic-corpus-1797358090` | da105e1 | built | yes | 7 BLOCKED (acceptance) | operator accepts or declines |
| Candidate 3f5e336, PR #80 | n/a | 3f5e336 | n/a | no | 6 SUPERSEDED | close PR #80 (operator) |
| Multi-location (Release C) | main only | n/a | per-site multi-region built; canonical identity, dedup, credits, rollback missing | no | 3 | isolated branch after A and B |
| GRE-11 candidate removal | own branch | n/a | erase endpoint never deployed | no | 7 BLOCKED (operator and client) | erase authorisation, retention period |

### 5.3 Blocker register additions

| ID | Failure | Root cause | Class | Pre-existing | Resolution | Needs | Status |
|---|---|---|---|---|---|---|---|
| R16 | (update) | | | | PR #83 authorises 11216ec; PR #80 superseded | merge approval for #83 | open |
| R17 | (update) | | | | removed from the candidate in 0547346: production's rule restored | none for the candidate | closed in candidate (code, CI 49816450931) |
| R18 | (update) | Cloudflare incident opouehn312z5, ended 15 Dec 18:47 UTC | provider | | redeploy via cd-staging | PR #83 | open until a deploy succeeds |
| R19 | main's `security_folder_cv_gate` G2b, G5b, G6, G7 fail on the candidate (5 pass / 4 fail) | main carries the strict policy c5c2cdb; trusted CI runs main's tests | policy | no | decide which policy main carries | operator | open |
| R20 | Conservation and Ecology cannot get their own logos | both domains forward to one identical URL | prod config | yes | change 2 production redirect entries | operator authorisation | open |
| R21 | backup at 91.7% of the 300 MiB upload limit (headroom 26,257,197 bytes) | wrangler client-side limit | recovery | yes | PR #81 (100 MiB parts from 85%) | merge approval | correction ready |
| R22 | nightly red (run 49673633158) | rotation scan walked installed SDK code; performance job had no log upload | test infra | yes | PR #82 | merge approval | correction ready |

### 5.4 Metrics (V1.1.0 section 13)

- M1 blocker closure: 18 at start of 15 Dec; closed 7 (R1, R2, R3, R6, R8, R14 non-blocking, R17). New since: 4 (R19-R22), counted separately.
- M2 Level 4 score: 40/100 (start 35; G2 0 to 5).
- M3 reuse: 7 workstreams, 0 new frameworks, trackers or matrices; all fixes are edits to existing files plus 2 new test files.
- M4 unnecessary rework: 0.
- M5 regressions: 1 found (R17 strict visibility), 0 unresolved in the candidate.
- M6 client delivery coverage on staging: 0 of 13 promised items verified on staging; live 0 of 13.
- M7 release execution: exact-candidate staging deploys 0; promotions 0; post-deploy verifications 0.

### 5.5 Not reviewed today (no exhaustive-assurance claim)

Employer credits, external job feeds, Durable Objects, supply chain, performance under load (`GJ_NIGHTLY_STAGING_LOAD` unreadable), email integrations beyond the existing tests.

### 5.6 Verdict 16 Dec

**NO-GO: specific mandatory blockers remain.** Operator: merge PR #83; decide R19; then staging deploy and smoke can run (engineering). Supersedes the decision list in section 4 where the two differ.

## 6. 16 Dec baseline under GJ-CTO-RELEASE-V1.3.0 (same register, same rubric)

V1.2.0 was supplied by the operator later on 16 Dec and is preserved in `directives/GJ-CTO-RELEASE-V1.2.0.md`; it contains no pre-approved R19 contract. This section resumes from section 5; section 6.5 onward records work under V1.2.0 and V1.3.0 together.

### 6.1 Frozen identities (about 16:00 UTC 16 Dec)

| Item | Value |
|---|---|
| Production application | 78e6043442f9cbf7f1006c4da947539b3171d960 |
| main | 9df6b6586ebbc2d76622ebac7d118d90c0459b27 |
| Candidate | 11216ec51def375cddd7d380642caf137c0519c4 (`release/2026-12-15-small-fixes`) |
| Trusted tooling | 095d064fad04497126344964ea43ba1763dc1c39 (PR #84 head on 17 Dec, not on main; was 2af88bca, then 4cf874e3) |
| Corrective PRs (draft) | #81 backup ad58ab46; #82 nightly 0e9d18a9; #83 authorisation for 11216ec e9769d01; #84 trusted CI 095d064f. #80 (authorisation for 3f5e336) is superseded: excluded |
| GitHub Actions | Blocked by account billing 15:17 to about 15:58 UTC 16 Dec. Runners execute again: probe run 49839621685 (PR #79, 6 of 6 jobs success, 15:58 to 16:09 UTC). Restoration is inferred from that run, not confirmed by the operator |
| Execution budget | Not readable from this session (billing endpoints need account-owner scope) |
| Client acceptance | 0 of 13 Release A and B items verified on staging; 0 verified live |

### 6.2 Level 4 score: 40/100, unchanged

No gate has new evidence since section 5.1, so the score is not re-derived: G1 5, G2 5, G3 5, G4 5, G5 0, G6 5, G7 5, G8 5, G9 0, G10 5. The five V1.3.0 layers: engineering implementation exists for trusted CI, backup capacity, nightly and the candidate; verified capability is limited to the runs listed in section 5; operational availability: Actions runs again since 15:58 UTC 16 Dec (run 49839621685), staging still inconsistent; release eligibility NO; customer delivery 0.

### 6.3 Level 5: 0 of 8 verified

| Capability | Status | Basis |
|---|---|---|
| L5-01 Repeatable production delivery | BLOCKED | Needs 2 approved releases; none eligible yet |
| L5-02 Operational recovery | BLOCKED | Staging exercises need Actions; offline failure-path tests exist (simulated only) |
| L5-03 Backup and disaster recovery | IN PROGRESS | PR #81; restore drill 14 Dec; no live parts upload, no copy outside Cloudflare |
| L5-04 Production observability | IN PROGRESS | greenjobs-monitor exists; one alert channel; no synthetic alert test recorded |
| L5-05 Cost sustainability | IN PROGRESS | Usage measurement from run records, section 6.5 |
| L5-06 Architecture and integration assurance | IN PROGRESS | Section 5.5 lists unreviewed areas |
| L5-07 Maintainability and continuity | IN PROGRESS | This register, directive history, MASTER_OPEN_ITEMS |
| L5-08 Multi-location readiness | IN PROGRESS | Per-site multi-region on main only; canonical identity, dedup, credits, rollback open |

### 6.4 Counters (V1.3.0 section 10), 16 Dec

Verified blockers closed 0 since section 5; newly discovered blockers 1 (Actions billing, lifted 15:58 UTC 16 Dec); unresolved regressions 0 release-critical known on the candidate (R19 is main's stricter policy against production's rule, decision open); components reused: all of section 5.2; unnecessary rework 0; avoidable CI executions 3 (billing-blocked greenjobs-ci runs 49830528622, 49830692062, 49831541092: 0 steps, no minutes consumed); client requirements verified on staging 0, live 0; authorised releases 0; verified recovery exercises 0 under this directive.

### 6.5 CI usage, 16 Dec (V1.2.0 section 3)

Per-run register with workflow, run id, trigger, sha, per-job duration, scope, mandatory, equivalent evidence and superseded: `evidence_2026-12-17/ci_cost_register.md`.

1. 20 GreenJobs runs between 13:50 and 16:30 UTC; 17 of them between 13:57 and 15:21 UTC. Measured job time 247.8 minutes: greenjobs-ci 137.1, trusted-ci-run 58.0, nightly 51.2, cd-staging 1.6.
2. Billed usage: the run timing endpoint returns 0 billable ms for all 20 runs, so billed minutes are not accessible from this session. No dollar figure is inferred.
3. Push and pull_request overlap on one sha: 0 of 180 runs (9 to 16 Dec).
4. Avoidable, 9 to 16 Dec: 35 greenjobs-ci runs on documentation-only changes ran all 6 jobs; 77 automatic cd-staging attempts ended 40 failure, 37 skipped, 0 success; the branch-only trusted-ci workflow re-ran the same suites 4 times on 16 Dec (58 job-minutes).
5. Three corrections are written as diffs against main and pass actionlint; none is applied. D1: a PR that changes only `qa/**/*.md` skips worker-vitest, journeys and security-tenant-isolation (about 29 job executions a week; main and `release/**` unchanged). D2: cd-staging by dispatch only (about 21 runs a week; needs the operator's word). D3: pip and npm cache (under 1 job-minute a run). D1 and D3 edit `greenjobs_ci.yml`, which the maintenance gate blocks inside a maintenance release.

### 6.6 R19 decision package (V1.2.0 section 6)

Full evidence per test: `evidence_2026-12-17/r19_package.md`.

1. Trusted run 49840963630 (tooling 4cf874e3, candidate 11216ec) failed exactly four tests, all on the fixture candidate with no stored visibility answer: G2b (folder add answered 201, expected denial), G5b (listed in CV search), G6 (add answered 200), G7 (add answered 200; no leak assertion failed). The verifier rejected the run: security-tenant-isolation pass 117, fail 4, exit 1. The other five suites were clean (journeys 12, python-pytest 308, sast 4, tests 3258 with 2 declared skips, worker-vitest 255).
2. Finding: main's stricter rule (hidden unless the candidate opted in) is a product-policy change with no recorded client approval. It entered in commit c5c2cdb3 (11 Dec) through the shared `cvVisible`, so CV search and CV view changed with folder add. P2-17 and P2-18 pass without it. The candidate keeps production's rule, identical over 2,116 input pairs.
3. Evidence that points the other way: production's own header comment says unknown means not listed, and the privacy notice says the candidate "can choose to make their CV searchable".
4. Option A, keep production's rule: candidate stays 11216ec; main's `entitlements.js`, the four tests and `parity_gaps.test.mjs` change to that rule. Option B, adopt the strict rule: a new candidate sha, new authorisation, CI and staging; candidates with no stored answer disappear from employer CV search.
5. Not known: how many production profiles have no stored answer (the read-only count was refused by the session's permission layer; it needs an approved read-only mechanism). The client question on this (CUTOVER_RUNBOOK E5) has no answer; the 17 Dec mailbox sweep found no client message on visibility.

### 6.7 Trusted-CI contract (V1.2.0 section 5)

Hop table and what is verified or inferred: `evidence_2026-12-17/tci_contract.md`.

1. Individual negative controls read in job logs 153533268592 and 153516220885: 11 of 11 rejected in each. Gap: no replay or stale-evidence control.
2. Defect found 16 Dec, pre-existing: cd-staging and promote never called `trusted_ci.py verify`; only the count gate judged trusted evidence, and old-shape evidence passes the count gate with 0 problems. Missed because the consumers were reviewed by text, never run against the verifier. Impact: the stricter contract was not enforced at the staging or production gate. Correction: commit 095d064f on PR #84 (cd-staging produces evidence with the reference workflow's steps; cd-staging and promote run the GitHub-bound verify before the count gate). Control: 6 new tests in `test_trusted_ci_fail_closed.py`. Directive: V1.2.0 section 5.
3. Checked 17 Dec in code: the two trusted-CI test files 125 passed (exit 0). Not checked: any real cd-staging or promote run. One verifier rule changed and needs review at integration: a cd-staging run is bound by the staging provenance rule instead of head sha equal to tooling sha.
4. Defect found 16 Dec, new in the correction branch: 2 semgrep highs (`use-defused-xml-parse`) in `trusted_ci.py`. Missed because local tests do not run semgrep and the GitHub check was blocked by billing. Impact: PR #84 `sast` red. Correction 4cf874e3 (`_junit_root` refuses a DTD); `sast` success on GitHub. Control: the sast job and two DTD tests.

### 6.8 Acceptance and integration (V1.2.0 sections 4, 7, 9)

Package: `evidence_2026-12-17/acceptance_package.md`; per-case table `evidence_2026-12-17/acceptance_table97.md`.

1. Registry recount from the runner dispatch tables: 33 / 4 / 9 (5 required) / 4 / 47 = 97, same ids. Gate verdict on 11216ec stays FAIL.
2. NOT-BUILT dispositions, none PASS: J1-COMPANY-004 staff create and duplicate refusal exist at both shas, only the near-match warning is absent (carried baseline for that part only; the built parts need a staff run); J1-ACCOUNTS-003 and -004 no report route at either sha; J1-ACCOUNTS-005 `ad_access` is a stored column only; J1-ACCOUNTS-006 nothing to refuse, must block once -005 ships. The release diff touches none of them. A carried-baseline classification is a policy edit and needs the operator's word.
3. Identity: one operator-attended staff session on staging for J1-SIGNIN-007, J1-ACCOUNTS-007, J1-PERM-001; one operator-controlled non-staff address admitted by the staging Access policy for J1-SIGNIN-012. No credential is requested.
4. Corpus: both tests still skip on 11216ec; the synthetic branch does not replace the production-export run.
5. The 47 without a verifier: 4 coverable now, 24 have tests absent at the sha, 18 have tests changed by the release, 1 is a trend case.
6. 13 client items: implemented 10 (2 partial, 1 no); locally verified 8 (4 partial); CI verified 11 (1 partial); staging verified 0; production verified 0. Partials: board logos 6 of 8 (R20) and B6; A7 is untraced.
7. Integration: PR #81 audit WARNINGS, safe to merge (102 tests; 4 fix-later findings, highest MEDIUM `d1_backup.py:89`); PR #82 audit PASS; trial merge on main in order #81, #82, #83, #84 had 0 conflicts (at 4cf874e3). #83 is valid only while 11216ec stays the candidate. None is merged: integration approval is the operator's.

### 6.9 Verdict 17 Dec

NO-GO — SPECIFIC MANDATORY BLOCKERS REMAIN. Score 40/100, unchanged: no gate has new passing evidence on the candidate. Blockers: R19 decision; PRs #81 to #84 not on main; staging inconsistent; 0 of 13 client items verified on staging. Planning target "17 Dec: billing and R19 resolved" is met for billing only.
