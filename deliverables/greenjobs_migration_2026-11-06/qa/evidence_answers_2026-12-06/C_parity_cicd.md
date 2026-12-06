# C. Staging parity, CI/CD, tests, incident gate-gaps, monitoring (read-only, 2026-12-06)

Sources: W = `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml` (755 lines, parsed with tomllib);
E = `execution/gtm_client_workflows/greenjobs_redesign/deploy/environments.json`; CF = Cloudflare API GETs (account
"Accounts@greenjobs.ie's Account") plus one read-only D1 `SELECT COUNT(1)` per DB; GH = `gh api .../actions/runs?per_page=100&page=1..8&created>=2026-11-25`
(789 runs, total_count 789, all pages fetched). Prior audit `qa/CI_PARITY_2026-12-06.md` and `qa/STATUS_QUALITY_2026-12-04.md` cross-checked.

## 1. Staging (staging-gj) vs production: NOT 1:1

Same: Worker code, cron `* * * * *` (W:355-356 vs W:611-612), DO RATE_COUNTER, D1 binding DB + same migrations_dir, R2 binding name CVS,
no KV/queues/services in either. Prior audit noted 6 Dec deployed prod cron vs toml drift; toml now says `* * * * *` for both.

| # | Difference (source) | Bug class it lets through to prod |
|---|---|---|
| 1 | **EQUAL in row counts since 6 Dec (synthetic):** `ops/staging_synthetic_seed.py` loaded jobs 19,499 IE / 53,678 UK (+ facets, flags), employers 2,049, applications 278,361, accounts 171,527 + 180,075 sources, all generated, `@example.com` (ENVIRONMENTS.md "staging-gj at prod scale"); migration 0016 applied on staging. Still differs: values are synthetic (text distribution, real names/encodings), all synthetic jobs `closed`, no job_history / CV blobs / alert rows at prod volume. Before: accounts 3 / jobs 222 / applications 43 | Query-plan / D1 overload / timeouts (exactly the 6 Dec admin 500), pagination, slow sorts, count joins |
| 2 | Hosts: staging workers.dev + pages.dev, `workers_dev=true`, no routes; prod 20+ zone routes on www + apex catch-all, `workers_dev=false` (W:561-609) | Route-pattern gaps, apex->www 301/308 (4 Dec promote 95dafe79 auto-rolled back on this), Pages-vs-Worker path split, cookie/CORS origin bugs |
| 3 | Access: prod app covers 8 paths on greenjobs.ie/.co.uk (apex+www) with IdPs oidc "GreenJobs email code" + onetimepin + cloudflare; staging app covers only pages.dev /admin, /api/admin, IdPs oidc + onetimepin (different OIDC IdP instance) (CF /access/apps, /identity_providers). STAFF_IDP_ISSUER staging = workers.dev host, prod = www.greenjobs.ie (W vars). Staging smoke runs `full_no_access` (admin write flow SKIPPED; E staging-gj `_doc`). 6 Dec: smoke check `admin_list_concurrency` (console list IE+UK x5 at once, 15 s budget) built and unit-tested but SKIPPED live: no Access service token on GreenJobs' account (creating one was refused by the session permission classifier); staff OIDC IdP + PIN on staging already match prod's methods. Still differs: no workers.dev Access (Worker refuses admin there), no service-token admin smoke | Staff sign-in / Access JWT / admin-console bugs reach prod untested by automation (4 Dec staff sign-in P0, 6 Dec admin 500) |
| 4 | Mail: staging DRY_RUN=1, MAIL_PROVIDER/LIST_MAIL_PROVIDER none, MAIL_FROM "", MAIL_DAILY_CAP 0, APPLY_INBOX_* @example.com, LIVE_CONFIRM ""; prod DRY_RUN=0, resend, real inbox, caps 1300/300, LIVE_CONFIRM send-applications, plus prod-only MAIL_FROM_IE/UK, REGISTRATION_NOTIFY_EMAIL (W vars diff) | Deliverability, Resend errors, attachment size/limits, caps/ramp, sender-domain DNS, CV-in-mail failures: none observable on staging |
| 5 | Ops: OPS_CHECKS_ENABLED 0 vs 1, UPTIME_ENABLED 0 vs 1, OPS_ALERT_EMAIL "" vs set, observability block prod-only (W:730) | Cron/alert/heartbeat code paths only run in prod |
| 6 | R2: staging bucket `greenjobs-cvs-staging` created 2026-12-04, location ENAM; prod `greenjobs-cvs` created 2026-11-26, WEUR (CF /r2/buckets). E staging-gj `backup_bucket` "" | Before 4 Dec staging had no CVS -> CV-storage path untested (CV P0); location/latency differences |
| 7 | ROBOTS_INDEX 0 vs 1; ALLOWED_ORIGINS / CANONICAL_ORIGIN_* / HOST_SITE_MAP differ by host | SEO/robots and CORS regressions |
| 8 | Prior audit (CI_PARITY_2026-12-06.md C2): PASSWORD_SIGNIN_ENABLED prod 0 / staging 1; staging lacks secrets RESEND_ALERTS_API_KEY, RESEND_ALERTS_WEBHOOK_SECRET, RESEND_WEBHOOK_SECRET; toml prod block behind deployed prod | Webhook signature paths untested; redeploy-from-toml could revert prod |

MASTER_OPEN_ITEMS C2 "Staging made prod-like ... (about 31 differ)" is P0 OPEN (`qa/MASTER_OPEN_ITEMS.md:48`). My var diff: 31 differing/prod-only vars (28 differ + 3 prod-only).

**Status after 6 Dec work (sha ae400a7 on staging-gj):** smoke `full_no_access` PASS, 55 PASS / 2 SKIP / 0 FAIL. Equal to prod now: D1 row counts (synthetic) and admin-index migration 0016; console list SQL on that data, IE+UK x5 concurrently against D1: 10/10 ok in 0.95 s. Still differs: #2 hosts, #3 Access service token (admin write flow + concurrency check SKIPPED), #4 mail (DRY_RUN=1; no readable test inbox, operator ruling 2 Dec), #5 ops, #6 R2 location, #7 robots/origins, #8 secrets.

## 2. CI/CD reality

Workflows (.github/workflows):
- greenjobs-ci: push to main only, paths GJ code/deliverables/tests/workflows (greenjobs_ci.yml:10-17) + dispatch; cancel-in-progress; job `sast` (SAST + secret scan + check-config on changed files) -> `tests` needs sast (run_tests.sh, pytest smoke mock, DPA guards, uptime cron). "Nothing here calls Cloudflare" (line 5).
- greenjobs-cd-staging: workflow_run after CI on main; `if conclusion==success && event==push && vars.GREENJOBS_STAGING_READY=='true'` (line 26); `release.py stage --execute` then smoke `--env staging --mode full` (lines 58, 66). Note: targets env `staging` (ProdCraft), not `staging-gj`.
- greenjobs-promote: workflow_dispatch only, environment production; verify job (`release.py verify-promotable`, ancestor of main, cd-staging success for sha) -> promote.
- greenjobs-monitor: cron */10, `if vars.GREENJOBS_MONITOR_READY=='true' || dispatch` (line 31).
- greenjobs-backup: cron 23 2 * * *, same var gate (line 26).
- greenjobs-audit: cron Mon 06:17 + dispatch.

Runs since 2026-11-25 (GH, 789 runs total):
| workflow | runs | conclusions |
|---|---|---|
| greenjobs-ci | 293 (155 on main) | 57 success, 93 failure, 142 cancelled, 1 in progress |
| greenjobs-cd-staging | 147 | 0 success, 18 failure, 129 skipped |
| greenjobs-promote | 107 (named by path) | 107 failure, all event=push on 25 Nov (workflow-file startup failures, 0 jobs); 0 workflow_dispatch runs = never actually run |
| greenjobs-audit | 123 | 122 push startup failures + 1 scheduled failure (46494831416); 0 success |
| greenjobs-monitor | 18 | 18 skipped |
| greenjobs-backup | 7 | 7 skipped |

CI red on main (failure until next success, cancelled ignored): 10 windows, 180.5 h total since 25 Nov. Longest: 2026-11-29T00:10Z -> 2026-12-01T10:18Z (58 h, first fail 46205111403, sast); 2026-12-03T11:31Z -> 2026-12-06T12:28Z (72.9 h, first fail 47096837004: sast ruff SIM102 ops/common.py:349 + semgrep JWT literal smoke.py:1006 per prior audit); 2026-11-25T15:27Z -> 11-26T20:57Z (29.5 h). CI was red throughout the 3-5 Dec incident window, and 47636931877 (6 Dec) failed in `tests` (offline pack).

cd-staging never succeeded: every one of 18 failures inspected (47650453814, 46626684539 logs) ends "GATE: CLOUDFLARE_API_TOKEN is not set", exit 3; env block prints CLOUDFLARE_* empty. The 18 executions mean GREENJOBS_STAGING_READY evaluates 'true'.

Prod deploys were done by hand from agent sessions with `release.py promote/rollback` (run_url "" in `.tmp/greenjobs_release/production/deploy_record.json`): ledger `.tmp/greenjobs_release/production/ledger.jsonl` 6 Dec a8f794d4 planned 16:21:40Z -> deployed 16:23 -> smoke (read_only) pass 16:24 -> rolled_back 16:26:15Z. Git records: 221701f6 (3 Dec B5.4 deploy record, rollback to a774da1), de152ef1 (4 Dec 95dafe79 auto-rolled back), 9f693c4b (924a9f3a rolled back, Pages ids restored by hand), 3d1278b1 (5a678aee rolled back), 07027044 (8c2112cd LIVE), 7e0ce78a (6 Dec a8f794d4 rolled back). Live line cfb532f5 came from branch greenjobs/cv-storage-fix, which has no CI run (CI_PARITY_2026-12-06.md C3). The release gate (`release.py verify_promotable`) needs a passing staging smoke but not a green CI (STATUS_QUALITY_2026-12-04.md §4; CI_PARITY C4).

## 3. Test inventory (tests/greenjobs_redesign)

Files: 62 `*.test.mjs`, 71 `test_*.py`, 1 `.feature` (25 Scenarios). Cases: 991 `def test_`, 448 top-level `test(` in mjs (node reports 536 incl. generated/parametrised).
Runs here (6 Dec):
- `node --test tests/greenjobs_redesign/platform/*.test.mjs`: rc=0, 536 pass / 0 fail (21.2 s).
- `pytest tests/greenjobs_redesign`: see result line at end of this file.
- `build/run_tests.sh` (CI offline pack): see result line at end of this file.

Coverage measurement: none in CI or package.json/run_tests.sh/run_all.py (grep for c8, --experimental-test-coverage, pytest-cov, --cov: 0 hits). Only a manual coverage.py recipe for the static site build (`tests/greenjobs_redesign/COVERAGE.md:1-12`, dated 2026-09-28) and a manual node coverage command for `lib.js`/`dashboard.js`. Worker coverage: NO EVIDENCE.

Specific tests:
- Authenticated admin list under load/concurrency: NO. `platform/admin_jobs_prod_p0.test.mjs` (added 6 Dec in 8ba44ca0, after the incident) checks prod vars + Access identity -> 200, filters, and EXPLAIN uses the index, on tiny node:sqlite data; no concurrency/volume test. `b541_hotfix.test.mjs:69` only checks the rate limiter budget.
- Employer job post with logo upload: NO. No logo upload route exists in Worker src (logo_key read-only in routes/board.js:51); logo tests are manifest/mapping checks (logos_*_2026_12_04.test.mjs, brand_featured.test.mjs).
- Candidate search: PARTIAL offline (eye_review_r5.test.mjs:125 search results, parity_gaps.test.mjs:236 CV search for employers); nothing against prod volume.
- Email deliverability: NO real deliverability test. Offline only: recording mailer, webhook bounce/complaint suppression (panel_2026_11_24.test.mjs:133), provider timeout (audit_fixes.test.mjs:112). Staging DRY_RUN=1 sends nothing.
- Migrated-user sign-in: offline only (accounts.test.mjs:88 link flow, :391 imported employer mapping). Live: MASTER_OPEN_ITEMS B2/B3 P0 OPEN ("real sign-in evidence").
Scheduled automated tests against production: 0 (STATUS_QUALITY_2026-12-04.md §3).

## 4. P0/P1 incidents since 3 Dec: root cause and gate gap

| Incident | Root cause (commit) | Gate that should have caught it | Why it did not |
|---|---|---|---|
| CVs not visible to employers (3-4 Dec; "5 new applications since 3 Dec ... 0 stored", 58b39d27) | CV_STORAGE "attach" by design, 6a648796 (21 Nov eye review r3 "CV attached not stored") | Acceptance/BDD test "employer opens applicant CV"; staging E2E | Tests asserted the mail attachment, not employer visibility (STATUS_QUALITY §3 item 1); staging had no R2 bucket until 4 Dec (CF R2 creation date) and DRY_RUN=1 sends no mail |
| Staff/admins blocked from console (3-4 Dec) | (a) Access OTP PIN mail not arriving (live_3d/RESULTS.md step 1, 0 Cloudflare emails by 15:26Z); (b) fallback IdP 44a41b78: STATE_RE cap 512 vs Access 1,385-char state (fixed cf8ec928), /verify 302 blocked by CSP form-action (fixed e05de1d9) (evidence/staff_signin/RESULTS.md:27,45) | Staging smoke with real Access login; prod smoke of the staff flow | Unit tests used short synthetic state and local JWTs; staging smoke is full_no_access (admin flow SKIPPED); prod smoke read_only; CI red at the time anyway |
| Admin API 500 on /api/admin/jobs (5 Dec 02:24Z on cfb532f5; 6 Dec 16:25Z on a8f794d4, rolled back) | Unindexed admin list: full-site scan, 4 joins/row, COUNT joined employers (list SQL dates to df851941; fix 8ba44ca0 + migration 0016) | Staging load test on prod-shaped data; admin flow in staging/prod smoke | Staging D1 has 222 jobs vs 73,177; no load/concurrency test; staging smoke skips admin write flow and prod smoke is read-only (promote_2026-12-06/RESULTS.md item 6) |
| Promote rollbacks 4 Dec (95dafe79 apex 301, 924a9f3a redirects[uk], 5a678aee stats_parity[uk]) | Smoke expectations vs prod host topology (de152ef1, 9f693c4b, 3d1278b1) | Staging with prod-like hosts (apex->www) | Staging is workers.dev/pages.dev only, no routes/zones (difference #2) |

## 5. Monitoring/backup gate

`gh api .../actions/variables` -> HTTP 403 "not permitted through this proxy" (secrets and environments endpoints also 403). Indirect: greenjobs-monitor 18/18 and greenjobs-backup 7/7 runs concluded `skipped` (latest monitor 47650383855 at 2026-12-06T12:38Z, backup 47639376136 at 10:36Z), and both jobs run when `vars.GREENJOBS_MONITOR_READY=='true'` -> the variable is NOT 'true' (unset or other). No dispatch run either. GitHub-side monitoring and D1 backups: not running. (Worker-side UPTIME_ENABLED=1 / OPS_CHECKS_ENABLED=1 in prod toml are the only in-platform checks.)

## Test run results
- node platform suite: rc=0, 536/536 pass.
- `python3 -m pytest tests/greenjobs_redesign -q`: rc=1, 1,179 passed, 0 failed, 18 errors (11 test_gaps.py + 7 test_scrape.py, all "fixture 'tmp_root' not found": script-style files that run via their own main(), not real failures). 590 s.
- `build/run_tests.sh` (CI pack): rc=1. Tier 1 schema ok (16 migrations x2); tier 2 pytest 331 passed / 1 failed (test_analytics.py::test_api_base_wires_the_boards_to_the_worker_origin, FileNotFoundError .tmp/ga_test_off/404.html; the same test passed in the full pytest run, so likely a collision from running both suites concurrently on the shared .tmp path: inconclusive, re-run alone to confirm); other tiers: node 38, node 536, 29, 7 all pass; pytest 33 and 376 pass; static unit+integration 1,360 pass; dashboard DOM 15 pass.
