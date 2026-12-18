# GreenJobs quality engineering: evidence audit (4 Dec 2026)

Read-only audit. No production writes, deploys or mails. Every number below comes from a command run in this audit or a
cited file:line. `UNVERIFIED` = not checked from source. Paths are repo-relative unless absolute. `D` =
`deliverables/greenjobs_migration_2026-11-06`. `SP` = `/tmp/claude-0/s/367320076307/scratchpad` (session scratch; not
committed, may be cleared).

## 1. Test matrix vs executed evidence

Source: `git show origin/claude/modest-ride-cle439:D/qa/TEST_MATRIX.md` (199 lines; commit b50f955f). Parsed rows:
97 cases, 270 executions, 43 P0 (matrix §3 line 159 "Total | 97 | 53 | 44 | 270"). Matrix status column: 72 OPEN,
14 EXPECTED-FAIL-ON-PROD, 11 NOT-BUILT.

Evidence read: `SP/prod_run/RESULTS.md` (prod, read-only GET/HEAD, "Executions: 248, PASS: 236, FAIL: 12"; the only
evidence that uses matrix IDs), `D/evidence/staff_signin/RESULTS.md` + `prod/RESULTS.md`, `D/evidence/cv_storage/`,
`D/evidence/home_logos_2026-12-04/README.txt`, `D/evidence/client_answers_2026-12-04/live_test_results.md`,
`D/evidence/b541_cv_release/live_3d/{RESULTS.md,run2,run3_docx}`, `D/evidence/b541_cv_release/*smoke*.json`.
Mapping of non-ID evidence to matrix cases is this audit's judgement; "(p)" = partial (one board, one role, or a subset of
the case's steps).

| Journey | Enumerated | Executed staging | Executed prod | Passed (prod) | Cases executed |
|---|---|---|---|---|---|
| J1 staff | 41 | 4 | 9 | 9 | SIGNIN-002/008/010 (stg run2 + prod ie/uk), PERM-002 (stg+prod), PERM-003, POST-004, POST-001(p uk), COMPANY-001(p uk), COMPANY-002(p) |
| J2 employer | 14 | 2 | 2 | 2 | ISOLATION-002(p, stg only: CV URL 404 for employer B), APPS-001(p: CV download stg+prod), JOBS-001(p prod) |
| J3 candidate | 11 | 2 | 5 | 4 | SEARCH-001, SEARCH-003, SEARCH-004 (stg PASS, **prod FAIL 8/8**), SEARCH-002(p: apply with CV, uk, stg+prod), ALERTS-002 (employer mail with CV, prod) |
| J4 new employer | 8 | 0 | 2 | 2 | ONBOARD-001, ONBOARD-002 (uk only, `live_test_results.md`) |
| J5 new candidate | 9 | 0 | 1 | 1 | REGISTER-002(p: pdf/doc/docx apply, run3_docx) |
| J6 cross-cutting | 14 | 1 | 6 | 5 | PERF-001(p), SEC-001, SEC-002 (**FAIL 2/8**: plain HTTP deep pages 200), SMOKE-001, UX-001(p anon), UX-002 |
| **Total** | **97** | **9** | **25** | **23** | union staging+prod = 26 cases; **71 never run** |

Executions: only `prod_run` counts executions (248, its own dimension split, plus 4 non-matrix checks: COMPANY-PAGES,
LINKS (2/2 FAIL, 7 ie + 8 uk links to 410 job pages), LOGOS, R03-ANON). Per-case executions vs the matrix's 270:
UNVERIFIED (dimensions differ). `prod_run/RESULTS.md:42` itself says 82 of 97 cases need sign-in/write/inbox/CI.

P0 never run on staging or prod (26 of 43):
J1-SIGNIN-001, 003, 004, 005 (Rashieda's own 10:48 email is a relay, not test evidence), 006 (apex), 007 (sign-out),
009 (expired code), 011, 012, 013; J1-POST-002; J1-LIST-003; J2-SIGNIN-001, 002, 004; J2-JOBS-002 (0 credits);
J3-PROFILE-001 (imported candidate sign-in); J3-ALERTS-001; J4-ONBOARD-004; J4-NEG-004; J5-REGISTER-001, 003;
J6-EMAIL-001 (several mail types arrived incidentally in the live runs, never as a case); J6-SMOKE-002; J6-REGR-001; J6-REGR-002.

## 2. Severity x priority matrix

Path: `D/qa/PRIORITY_MATRIX_2026-12-03.md` (81 lines). Commits (git log --all): 981b2478, f5a40716, 17901746, 87b3e4e1;
**last commit 2026-12-03 16:40:42 +0000**; HEAD copy identical to 87b3e4e1 (md5 9478b34d...).

Section A: 40 rows (ids 1-42, no 5, 19). S/P counts: S1/P1 8, S2/P1 12, S2/P2 7, S3/P1 2, S3/P2 7, S3/P3 4
(S1 8, S2 19, S3 13; P1 22, P2 14, P3 4). Status text: 4 FIXED (36, 38, 41, 42), 9 "fix in B5 / fix pass" (1, 6, 10,
11, 12, 13, 26, 33, 34; not re-verified here), 27 open. Section B lists 7 more fixed items.

Current? **No.** Nothing dated 4 Dec. Today's P0s: CV not stored (fixed in 58b39d27, proven live run2/run3) is absent;
logos (5 jobs showing monograms) absent (row 6 is logo click tracking); closed jobs leaking (row 36 fixed 3 Dec; row 29
covers snapshot 410 links as S3/P2, but the 4 Dec leak via home Latest roles and the 7+8 broken links are not rows);
stale home stats (rows 38/42 cover the title count and live.js dates; `prod_run` J3-SEARCH-004 "home loads only
/api/config, never /api/stats" is not a row); staff sign-in (Access PIN not arriving, IdP state 512 cap, CSP form-action)
absent.

## 3. Automated tests

Counts (static grep, `tests/greenjobs_redesign/`): 59 `*.test.mjs` files, 437 `test(`/`it(` calls; 70 `test_*.py`
files, 972 `def test_`. Latest runs today: node platform suite 54 files / 520 pass (`SP/node_platform.log`, 12:05Z),
522 pass + a second block 72 pass / 3 fail (`SP/node4.log`, 14:14Z); pytest 1,153 passed, 4 failed, 18 errors
(`SP/pytest4.log`, 14:22Z; fails in `smoke/test_release_first_deploy.py` x3, `test_eye_review_r2.py` phone layout);
`run_all.py` 3,151 checks rc=0 (`SP/run_all4.log`, 14:27Z; `tests/greenjobs_redesign/COVERAGE.md:72`).

What the 3,151 are (`run_all.py:70-77`): python build+validate+scrape+gaps 1,360 (static site build, offline);
node `lib.js`+`dashboard.js` 44 (unit); Playwright dashboard DOM 15 and layout regression 1,732 (browser, against the
locally built static site). None touch the Worker, D1, Access, mail or production.

| Class | What | Runs against prod |
|---|---|---|
| Unit | node lib/dashboard 44; most pytest files (import, sanitise, classifier, DPA guards) | no |
| Build/static | run_all python tier 1,360; layout 1,732; DOM 15 | no |
| API/Worker (offline) | `platform/*.test.mjs` 520-522: real Worker code on node:sqlite D1, R2 as a Map, recording mailer, local RS256 Access JWTs ("Nothing here touches the network", `platform/helpers.mjs:1-3`) | no |
| Browser E2E | `ux_audit_browser_2026_12_01.test.mjs` (5), static-site Playwright tiers | no |
| Live | `deploy/smoke.py` (prod `read_only` 36 checks; staging `full_no_access` 52), one-off proof scripts (`ops/staff_signin_proof.mjs`, live_3d runs) | only smoke.py at promote time, run by hand |

Automated tests that run against production on a schedule: **0** (see §4, §6).

Why the counts missed today's P0s (assertion vs user experience):
1. CV not stored: config was `CV_STORAGE "attach"` by design; tests asserted the mail attachment; employers saw no CV in
   the console ("prod D1: 5 new applications since 3 Dec ... 0 stored", 58b39d27). No test asserted "employer can open the CV".
2. Staff sign-in: `staff_idp` tests (24/24) used a short `state`; real Access sends 1,385 chars against a 512 cap, then CSP
   `form-action` blocked the last hop (`D/evidence/staff_signin/RESULTS.md` 7a-cause, root cause 2). Offline JWTs never
   exercise Access or inbox delivery; the PIN route failed live at 15:17Z (`live_3d/RESULTS.md` step 1).
3. Stale stats: `live_consistency.test.mjs` proves one live rule across the Worker on a seeded SQLite D1; the production
   home page is a build-time snapshot (106 vs 105 ie, 82 vs 81 uk; sector cards off by up to 12; `prod_run` J3-SEARCH-004).
4. Closed jobs / broken links: static tiers check the built pages are well-formed, not that the jobs in them are still live
   in prod D1; fixed by "rule A" (4b52b073) only today; `prod_run` LINKS still found 15 links to 410 pages.
5. Logos: brand manifest test checked listed logos; 5 live employers were missing from the 21 Nov map
   (`platform/logos_2026_12_04.test.mjs:1-3`). Tests check what is in the fixture, not what production serves.

## 4. CI/CD

Workflows touching GreenJobs (6 of 15 in `.github/workflows/`); history from
`gh api .../actions/workflows/<file>/runs?per_page=100` (counts over the last 100 runs) and `status=success` total_count:

| Workflow | Trigger | Total runs | Last 100 | Latest | Successes ever |
|---|---|---|---|---|---|
| greenjobs-ci | push to main (GreenJobs paths) + dispatch | 509 | 23 success, 38 failure, 39 cancelled | failure, 2026-12-03 11:31Z | last success 2026-12-03 09:43Z |
| greenjobs-cd-staging | workflow_run after CI on main; needs `vars.GREENJOBS_STAGING_READY=='true'` | 166 | 83 skipped, 17 failure | skipped, 2026-12-03 11:33Z | **0** |
| greenjobs-promote | workflow_dispatch (required reviewer) | 116 | 100 failure | failure, 2026-11-25 | **0** |
| greenjobs-monitor | cron `*/10 * * * *`; needs `vars.GREENJOBS_MONITOR_READY` | 11 | 11 skipped | skipped, 2026-12-04 08:58Z | **0** |
| greenjobs-backup | cron `23 2 * * *`; same var | 5 | 5 skipped | skipped, 2026-12-04 03:21Z | **0** |
| greenjobs-audit | cron `17 6 * * 1` + dispatch | 452 | 100 failure | failure, 2026-11-30 | **0** |

CI runs offline tests only (`greenjobs_ci.yml`: run_tests.sh, `pytest smoke -q` "mock, no network", DPA guards, uptime
cron unit) and "Nothing here calls Cloudflare" (line 5). Repo variable values: UNVERIFIED (proxy 403 on actions/variables).

Release gate: `release.py:891-901` refuses promote unless the same sha has an executed, passing **staging smoke**
record. It does not require a green CI run or the unit/pytest suites. Production smoke after promote auto-rolls back
(`promote.sh:45-53`). Daily production E2E: **none** (no workflow runs one; monitor/backup skipped every time).

Today's deploys were by hand from a session (`promote.sh`), not CI: 95dafe79 rolled back (prod smoke probed apex, 301 to
www; 28 checks fail in `b541_cv_release/smoke.json`), 924a9f3a rolled back (stale `redirects[uk]` expectation; rollback
record held wrong Pages ids, restored by hand, 9f693c4b), 5a678aee rolled back (`stats_parity[uk]` edge race, 3d1278b1),
8c2112cd live with smoke PASS (07027044). Three of four promotes failed on smoke-harness expectations, not product code.

## 5. Staging (staging-gj) vs production parity

From `platform_worker/wrangler.toml` (tomllib diff): 36 vars identical; staging 67 vars, prod 70. Differences and risk:

| Item | staging-gj | production | Can a bug pass staging? |
|---|---|---|---|
| Hosts | `greenjobs-gj-stg-{ie,uk}.pages.dev` + workers.dev (`workers_dev=true`, no routes) | 38 zone routes on www + apex, apex 301 to www | **Yes**: apex 301 failed prod smoke (95dafe79) |
| Redirects / Bulk Redirects | pages.dev, no zone rules | zone redirect rules | **Yes**: stale `redirects[uk]` list (924a9f3a) |
| Edge cache | pages.dev | custom-domain edge, s-maxage 300 on search | **Yes**: stats_parity race (5a678aee); search shows closed jobs ~5 min |
| DRY_RUN / mail | DRY_RUN=1, MAIL_PROVIDER none, LIST_MAIL_PROVIDER none, MAIL_DAILY_CAP 0, no MAIL_FROM | DRY_RUN=0, resend, caps 1300/300 | **Yes**: no real mail on staging, so inbox delivery, rate limits (3 codes/10 min hit in run2) and PIN non-arrival are prod-only |
| Access | AUD 7b57..., `full_no_access` smoke (admin write flow skipped) | AUD e630..., Access PIN + IdP | **Yes**: staff sign-in failures |
| Sign-in | PASSWORD_SIGNIN_ENABLED=1 (test employers use passwords) | 0 (magic link only) | **Yes**: magic-link path not exercised on staging |
| CV store | ACCOUNT_CV_STORE d1; bucket greenjobs-cvs-staging | r2; greenjobs-cvs | **Yes**: different code path for account CVs |
| D1 data | greenjobs-staging: 133 ie / 81 uk live jobs (`staging_gj_smoke.json`) | greenjobs: 105 ie / 81 uk (`smoke_prod_www_on_67a8d435.json`) | **Yes**: seeded data; 171,523 accounts only in prod (matrix) |
| Cron / monitors | no triggers; UPTIME 0; OPS_CHECKS 0; no OPS_ALERT_EMAIL | cron `* * * * *`; UPTIME 1; OPS_CHECKS 1 | **Yes**: cron/alert code never runs on staging |
| Observability | none | enabled, sampling 1 | logs only in prod |
| Other | ROBOTS_INDEX 0, APPLY_INBOX example.com, no REGISTRATION_NOTIFY_EMAIL, STAFF_IDP issuer workers.dev | ROBOTS 1, real inboxes, notify 3 addresses, issuer www | registration notification and IdP issuer path prod-only |

## 6. Metrics, OKRs, evals

1. OKRs: none (`grep -i OKR` hits only `__pycache__` binaries).
2. `ops/metrics.py` (M1-M11 + status.html + measures JSON, dead-man on M3 during 3-16 Dec): no `status.json`/`measures_*.json`/
   `probe_log.jsonl` found in the repo; not referenced by any workflow except a comment (`greenjobs_backup.yml:6`). Last run: UNVERIFIED / none found.
3. `greenjobs-monitor` (go_live_monitor.py --send): 11 runs, all skipped. One manual run in a session today:
   `SP/monstate/go_live_monitor_state.json` last_run 2026-12-04T12:49:23Z, last_heartbeat null.
4. Worker cron in prod (uptime.js, opscheck.js) is configured on (`UPTIME_ENABLED=1`, `OPS_CHECKS_ENABLED=1`, cron every
   minute). Whether it ran and alerted today: UNVERIFIED (no D1 or Workers-log read in this audit).
5. Acceptance score: last `D/qa/evidence/acceptance_score_2026-11-24.json`. Feed eval: `D/build/feed/eval_report.md` (one-off).
6. `greenjobs-audit` weekly: 452 runs, 0 successes.

Net: no measurement is running on a schedule with recorded output; the only live checks today were hand-run.
