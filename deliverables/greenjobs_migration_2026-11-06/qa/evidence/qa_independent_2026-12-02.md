# Independent QA: GreenJobs go-live coverage and twin-path audit, 2 Dec 2026 (night before the switch)

Author: independent QA pass (third-party view). Sources: the Worker source (`platform_worker/src`), `wrangler.toml`,
`build_site.py`, `ops/`, `deploy/`, the tests, `CUTOVER_RUNBOOK.md` and raw evidence files only. The team's own coverage
claims (`golive_flow_coverage_2026-12-02.md`, `STATUS_*`, `HANDOFF_*`) were deliberately NOT read.
Staging probes: read-only GETs only (no POST, no admin write, no mail). Production: untouched.

## 1. Definitions

Coverage class per flow (best evidence found, current or near-current code):

| Code | Meaning |
|---|---|
| N | none |
| U | unit/offline only (node:test on FakeD1/sqlite, pytest) |
| A | deployed staging, API/curl level (incl. the release smoke's HTTP checks, wrangler D1 reads, my GET probes) |
| B | deployed staging, real browser (Playwright `browser_*` checks of `deploy/smoke.py` / `browser_smoke.mjs`) |
| P | production |

**Coverage % = flows with B or P evidence / all inventoried application flows.** Runbook rows are scored separately.

Caveat that applies to every B: the newest real-browser run is `deliverables/greenjobs_migration_2026-11-06/evidence/staging_smoke_full_2026-11-26.json`
(sha `f700367f`, the OLD staging account). Between that sha and the switch release B2 `d6cde833`, 14 Worker/build files changed
(490+/110-), including `routes/apply.js` (+70: the 503 `mail_not_ready` path), `index.js`, `mail.js`, `accounts/routes.js`,
`render/pages.js`, `build_site.py` (+159). No browser run exists on B2 or on staging-gj. HEAD also differs from B2 in
`src/mail.js` (+46) and `src/routes/apply.js` (+4) (recipient guard, commit `0ca5f594`): not in what ships.

## 2. Test suites run tonight (by me)

| Suite | Command | Result |
|---|---|---|
| Worker unit/integration | `node --test tests/greenjobs_redesign/platform/<46 files>.test.mjs` | **410 / 410 pass** (335 top-level, 4 suites), 15 s |
| Redirect rules | `node --test tests/greenjobs_redesign/ops/redirect_rules.test.mjs` | 6 / 6 pass |
| Board JS | `node --test lib.test.js dashboard.test.js` (deliverables/greenjobs_redesign_2026-09-22/src/js) | 43 / 43 pass |
| Python (all of tests/greenjobs_redesign except platform/) | `python3 -m pytest tests/greenjobs_redesign --ignore=.../platform` | see §2a |

`run_all.py` was not used: it rewrites `COVERAGE.md` (side effect).

### 2a. Python result

- `pytest` (ops, smoke, security, root tests): **1,112 passed, 2 failed, 18 errors** in 441 s. The 18 errors are all
  `fixture 'tmp_root' not found` in `test_gaps.py` / `test_scrape.py`: script-style tests that run through
  `test_build.py`'s `main()`, not pytest (harness artefact, not a product failure).
- `python3 tests/greenjobs_redesign/test_build.py` (build + validator + scrape + gaps): **1,328 passed, 0 failed**.
- The 2 real failures are both in `test_cutover_runbook_commands.py` (F-0 below):
  `test_rows_5_6_block_wires_the_audit_fixes` and `test_email_recovery_reasons_are_an_operator_decision_not_a_default`.

Totals tonight: 410 + 6 + 43 node, 1,112 + 1,328 python = **2,899 checks pass, 2 fail** (both runbook-vs-test drift).

**F-0 (red test on main):** `tests/greenjobs_redesign/test_cutover_runbook_commands.py::test_rows_5_6_block_wires_the_audit_fixes`
fails at line 129, and `test_email_recovery_reasons_are_an_operator_decision_not_a_default` fails with it: the runbook
(edited today, commits 5b84677c / 3c86b0d5 / 37c9d7eb) now hard-codes `--accept-recovery-reason email_absent` and
`email_invalid` next to `cv_not_in_export` in the rows 5-6 reconcile command; the tests say email recovery reasons must be
an operator decision, never a default. If the operator ruled it (a decision file dated 2 Dec exists), update the tests;
if not, the reconcile gate will silently pass accounts with no or a bad email. Decide before row 5; main is red until then.

## 3. New defects found (reproduced offline on the real schema unless stated)

Repro script (kept out of the repo): `/tmp/claude-0/-home-user-deb-antigravity-claude-workspace/ce384e1d-23fa-5480-a6ea-550331fbe5b6/scratchpad/repro/qa_repro.mjs`
(copy into `tests/greenjobs_redesign/platform/` to run; it uses `helpers.mjs`).

| ID | Sev | Defect | Where | Evidence |
|---|---|---|---|---|
| D1 | **High** | **Employer self-posting from the UI always fails.** `/employer/console.js` is the staff `console.js` with only the URL rewritten; on create it always sends `workplace`, `featured`, `sites`, `region_by_site`, which the employer `CREATABLE` set does not allow -> `400 unknown_field`. Every API test posts a hand-made body, so the suite is green. `EMPLOYER_POSTING_ENABLED = "1"` in production ("employers keep posting"). | `src/routes/employer.js:48` (CREATABLE), `:246-247` (JS rewrite), `src/routes/console.js:213,222-225` | repro: `400 {"error":"unknown_field","fields":["workplace","featured","sites","region_by_site"]}` |
| D2 | **High** (revenue) | **Employer can make own job Featured for free.** Employer edit is passed straight to the staff `editJob`, whose `EDITABLE` includes `featured`; no entitlement charge (`promote` path bypassed). The employer console even renders the Featured checkbox. | `src/routes/employer.js:286` -> `src/routes/admin.js:58,298-302` | repro: PUT `{version:1, featured:true}` -> 200, `job_flags.featured = 1`, 0 ledger rows |
| D3 | High (known class, confirmed wider) | Cross-posted staff job = 2 unlinked rows. Besides edit: **close** on IE leaves the UK twin live; the IE console cannot even address the UK id (`parseJobId` site prefix -> 404); reopen, featured, closing date, expiry, counters, applicants and promote are all per row. Nothing in `job_links` ties them. | `src/routes/admin.js:132-137, 219, 317-332` | repro: after IE close, UK row `live`; close of UK id from IE host -> 404 |
| D4 | Medium | **"View live" link for the UK twin 404s on production.** `publicPath` is relative (`/uk/jobs/gj-.../`); on `www.greenjobs.ie` only `/ie/jobs*` is routed to the Worker, so `/uk/jobs/...` is served by Pages (no such file). The Worker's own cross-edition redirect (`board.js:196-199`) is dead code in production for the same reason. | `src/routes/admin.js:107`, `src/routes/console.js:105`, `wrangler.toml` production routes | staging GET `greenjobs-gj-stg-ie.pages.dev/uk/jobs/does-not-exist/` -> 404, no `x-gj-render` |
| D5 | Medium (SEO) | **Each host's static `sitemap.xml` lists the other edition's 17 pages on its own host** (e.g. `www.greenjobs.ie/uk/jobs/index.html`), which are Pages static copies whose canonical points to the other domain; `www.greenjobs.ie/uk/jobs/` is a frozen build-time UK list (staging: 50 links vs 77 live), not Worker-rendered. | `build_site.py:3992-3993` (loops all editions with one `site_base`) | staging GET: IE `sitemap.xml` 34 locs, 17 `/uk/`; UK host the mirror |
| D6 | Low | Static `/uk/account/` on the IE host (and `/ie/account/` on UK) serves a sign-in form posting to `sign-in` (relative) -> `/uk/account/sign-in` on the IE host is not Worker-routed -> dead form. Reachable from D5's sitemap. | build output + production routes | staging GET 200 page, `action="sign-in"`; the target GET 404 |
| D7 | Medium | **Staff cannot use the staff side of `/employer/*` in production** (credit history / folders / applicants for any employer `?employer=`, `/api/employer/application-files/manifest`): the Access app covers only `/admin` and `/api/admin`, so no `Cf-Access-Jwt-Assertion` reaches `/employer`, and staff are never authorised via the account cookie. | `ops/access_setup.py:34`, `src/routes/employer.js:67-77` | code read; staging `/employer/` -> 401 |
| D8 | Low | Release hygiene: HEAD has `mail.js`/`apply.js` changes not in B2; a re-stage from HEAD on the day would ship code with no staging smoke. | `git diff d6cde833 HEAD` | 2 files, +48 |
| D9 | Info | Staging topology differs from production: two Workers (IE + UK) with separate RATE_COUNTER DO namespaces and no cron on UK, `*/10` cron vs production every minute; UK staff console was never reachable on the old staging (no Access app on `-staging-uk`). So no UK admin write has ever run deployed. | `wrangler.toml:226-237, 423-428, 559` | |
| D10 | Low (runbook) | Row 9b is timed 09:40 but listed after row 9 (10:00); row 7c also 09:40. Order is by row text ("after row 7 + 10 min"), so timing column misleads a floor walker. | `CUTOVER_RUNBOOK.md:427-431` | |

Twin-path checks that came out clean (code read): account sessions (host-only cookie, `/{site}/account` refuses the other
site), saved-job and alert lists across sites (links go to the right edition; apply only on same site), alert/newsletter
sign-ups and unsubscribes are per (site, email), employer scope bound to `site`, mail sender per board (`MAIL_FROM_IE/UK`),
apex -> www twin redirect (301 GET, 308 others, before webhooks; webhooks registered on www), Access app covers apex+www of
both zones, sitemap-jobs.xml per host (IE 132 / UK 77 = board counts), legacy `.asp` job URL resolves on the host's own
edition, edge cache is per URL (a close is public within <= 300 s; no purge on write, by design).

## 4. Flow inventory and coverage matrix

Columns: flow; IE / UK class; evidence. Raw evidence paths are under `deliverables/greenjobs_migration_2026-11-06/` unless absolute.

### 4.1 Public / candidate (board host)

| # | Flow | IE | UK | Evidence |
|---|---|---|---|---|
| 1 | Static pages (home, guides, about, legal) on Pages | B | B | browser_layout[ie/uk] 26 Nov |
| 2 | Job list `/{ed}/jobs/` + filters + paging (Worker) | B | B | browser_layout; my GET 200 x-gj-render worker |
| 3 | Job page `/{ed}/jobs/<slug>/` | B | B | browser_apply navigates it; job_page[ie/uk] |
| 4 | Sector page `/{ed}/sectors/<slug>/` | A | A | my GET 200 worker |
| 5 | Employer profile `/{ed}/employers/<slug>/` | U | U | parity tests only |
| 6 | Closed/removed job 410 page | A | U | board_job_page[closed-*] (IE jobs only) |
| 7 | Short redirect `/jobs` -> `/{ed}/jobs/` | A | U | my GET 301 |
| 8 | Cross-edition path on other host | A (D4/D5) | A | my GETs |
| 9 | Old `.asp` job URL -> job or list | A | U | my GET 301 |
| 10 | Legacy page 301s (Pages `_redirects`) | A | A | redirects[ie/uk]; golive_legacy_login 32/32 |
| 11 | Sector-domain bulk redirects (16 hosts) | U (dry) | U (dry) | golive_sector_redirects_dryrun |
| 12 | `sitemap-jobs.xml` | A | A | my GET (132 / 77) |
| 13 | `sitemap.xml` static | A (D5) | A (D5) | my GET |
| 14 | robots.txt / noindex flip | A (staging) / U (prod build) | same | golive_robots |
| 15 | Legacy RSS `/jobboard/xmlfeeds/jobfeed.asp` | A | A | golive_rss_feed |
| 16 | Public API `/api/jobs`, `/api/jobs/:id`, `?view=board`, `/api/stats`, `/api/config` | A | A | jobs_api, stats_parity |
| 17 | `/api/export/jobs` (BUILD_TOKEN) | A | - | export_auth |
| 18 | Apply, email mode, no CV | B | B | browser_apply[ie/uk] (old sha) |
| 19 | Apply with CV upload | B | **U** | browser_apply_cv[ie] only |
| 20 | Apply, link mode (external URL) | B | U | browser_link_apply |
| 21 | Apply without JS (HTML result page) | U | U | eye_review tests |
| 22 | Apply refused 503 `mail_not_ready` (switch window) | U | U | apply.js:99; changed after last browser run |
| 23 | Application mail actually delivered (Resend) | U | U | mail_live_staging STOPPED_AT_STEP_2 |
| 24 | Application retry (cron, 48 h, lease) | U | U | worker/golive_audit tests |
| 25 | Job alert sign-up | A | A | alert_signup; job_alerts_staging |
| 26 | Alert confirm (GET button / POST) | A (partial) | U | job_alerts_staging step 2 PARTIAL |
| 27 | Alert unsubscribe (GET/POST, suppression) | U | U | listmail tests |
| 28 | Alert daily digest (cron) | A (dry) | U | job_alerts_staging step 3 |
| 29 | Alert re-confirm of imports (flag off) | U | U | listmail tests |
| 30 | Newsletter sign-up (double opt-in) | A | A | golive_newsletter_signup |
| 31 | Newsletter confirm / unsubscribe | U | U | same file: "Not covered" |
| 32 | Account: request sign-in link | A | U | account_sign_in_link (smoke hook) |
| 33 | Account: verify link -> session | A | U | account_sign_in |
| 34 | Account: password sign-in (flag off) | U | U | accounts tests |
| 35 | Account dashboard | A | U | account_page |
| 36 | Profile edit | U | U | |
| 37 | Saved jobs add/remove | A | U | account_save_job |
| 38 | Manage alerts from account | U | U | |
| 39 | CV upload / download / delete | A / U / U | U | account_cv_upload |
| 40 | Apply with stored CV | A | U | account_apply_stored_cv |
| 41 | My applications list | U | U | |
| 42 | Sign out | A | U | account_sign_out |
| 43 | Delete account | U | U | |
| 44 | Legacy login URL redirects (candLogin.asp ...) | A | A | golive_legacy_login 32/32 |

### 4.2 Employer (`/employer`, Access JWT or account cookie)

| # | Flow | IE | UK | Evidence |
|---|---|---|---|---|
| 45 | Employer console page load | U | U | staging `/employer/` 401 (no session) |
| 46 | Employer create job **via the UI** | U, **defect D1** | U, D1 | API-shaped tests only |
| 47 | Employer edit / close own job | U, **D2** | U | |
| 48 | Promote Featured / Premium (credits) | U | U | entitlements tests |
| 49 | Tools: balances, CV search, CV view charge | U | U | |
| 50 | Applicants per job + CV files | U | U | employer_applications tests |
| 51 | Folders (create/rename/delete/items) | U | U | employer_0010 tests |
| 52 | Credit history | U | U | |
| 53 | Pending-approval recruiter refused | U | U | |

### 4.3 Staff (`/admin`, Access)

| # | Flow | IE | UK | Evidence |
|---|---|---|---|---|
| 54 | Access login + console load | A (302 to team login) | A (302) | my GETs; access_setup_live (policy, prod) |
| 55 | Create job, one site | A (service token, old staging) | **N** | admin_create[*] 26 Nov; admin_e2e_staging 2 Dec **BLOCKED** |
| 56 | Create job, both sites | U (D3) | U | panel tests |
| 57 | Edit job (version lock) | U | U | no deployed edit check |
| 58 | Close job | A (old staging) | **N** | admin_close[*] |
| 59 | Reopen job | U | U | |
| 60 | Featured flag | U | U | |
| 61 | Review queue approve | U | U | |
| 62 | Accounts lookup / recover (mail) | U | U | |
| 63 | Add colleague (mail) | U | U | add_colleague tests |
| 64 | Entitlements console (PUT balances) | U | U | |
| 65 | Newsletter compose / preview / test / send | U | U | golive_newsletter "Not covered" |
| 66 | List measures | U | U | |
| 67 | Feed import (flag off) | U | U | |
| 68 | CV manifest (reconcile gate) | U | U | |

### 4.4 Mail types, webhooks, crons

| # | Flow | Class | Evidence |
|---|---|---|---|
| 69 | Mail: application to employer/inbox | U | no live send anywhere |
| 70 | Mail: sign-in link / recover / add-colleague | U | |
| 71 | Mail: alert confirm, digest, reconfirm | U (A dry ledger) | |
| 72 | Mail: newsletter confirm, issue, [TEST] | U (A dry ledger for confirm) | |
| 73 | Mail: job expiry reminder | U | |
| 74 | Mail: ops alerts (failed deliveries, caps, 08:05 heartbeat), uptime down | U | |
| 75 | Webhooks `/api/mail/events/{transactional,list}` (bounce, complaint -> suppression, ramp pause) | U | |
| 76 | Go-live monitor -> Telegram | A | golive_monitor_alert (real Telegram) |
| 77 | Cron: retries | U | |
| 78 | Cron: listmail drain + measures | A (dry, staging `*/10`) | prod `* * * * *` never run |
| 79 | Cron: opscheck | U | |
| 80 | Cron: uptime | U | |

### 4.5 Score

| Class (best of IE/UK) | Flows |
|---|---|
| B | 6 (#1, 2, 3, 18, 19, 20) |
| P | 0 |
| A | 29 |
| U | 45 |
| N (as best) | 0 (but #55, #58 UK = N) |

**Coverage = 6 / 80 = 7.5 %** (B or P on either site). Counting a flow only when BOTH sites have B: 3 / 80 = 3.8 %
(#19, #20 are IE-only). Deployed at any level (A or better): 35 / 80 = 44 %. And every B is on a sha 6 days and
490 changed lines older than B2.

### 4.6 Runbook rows that change state (`CUTOVER_RUNBOOK.md` §2)

| Row | Change | Rehearsed? |
|---|---|---|
| 1 | release ledger pull (R2) | A (release_ledger tests + earlier pulls) |
| 2 | Promote A: Worker + both Pages | A on staging (stage records); never on production account |
| 3 | Worker secrets (5) | N (production) |
| 3b | go-live values + promote B | staging promote A; `check-config --golive` U |
| 5 | Cut-off export + import (accounts, candidates, jobs, applications) | A (import_rehearsal 28/30 Nov); F-0 test red on its command block |
| 6 | Reconcile per site | A (rehearsal) |
| 7 | Pages domains + DNS flip + sending keys | U / dry-run only (`dns_flip.py`, `pages_domains.py` GET plans) |
| 7b | Sector Bulk Redirects + proxied records | U dry |
| 8b | Re-queue dry applications | U dry (golive_requeue_dry_dryrun) |
| 9b / 9c | Catch-up export / members profile | A partial (changed_since PASS, no D1 write) |
| 12 | E2E: apply, staff post/edit/close, sign-in | First real run (P) is on the day. **Does not include**: UK `/admin/` writes beyond "per site", a cross-posted job, employer UI posting, alert/newsletter confirm, webhooks |
| 13 | Search Console sitemap resubmit | N (and D5 puts cross-edition URLs in it) |
| rollback | `rollback.sh` | A (rollback_drill 22 Nov, rollback_do_drill 23 Nov) |

## 5. Risk-ranked list (untested or defective) with the cheapest test

| Rank | Risk | Why it hurts on the day | Cheapest test before / at the switch |
|---|---|---|---|
| 1 | D1 employer UI posting broken | Every self-posting employer (CHM, Mattinson ...) gets "Not saved: unknown_field" from 09:30 | Tonight: run `qa_repro.mjs` (10 s). Fix = strip `sites`/`region_by_site`/`featured`/`workplace` in the employer JS or accept them; then re-run the repro and a browser post on staging-gj with a test employer account |
| 2 | D2 free Featured via employer edit | Paid product given away silently | Same repro; fix = reject `featured` for non-staff in `employerRoute` before `editJob` |
| 3 | D3 cross-posted twins diverge (close/edit/reopen/expiry) | A job closed on one board stays live and takes applications on the other | Add to row 12: post to both, close on IE, check UK still live (expected today) -> staff instruction "close on both hosts" until linked |
| 4 | Staff writes never deployed on B2; UK console never | Row 12 is the first time UK `/admin/` writes run | Tonight: OTP login on staging-gj (`board_otp`, cf3b67a3) and post/edit/close one job on the UK pages.dev host |
| 5 | No real mail ever delivered by the Worker (applications, sign-in, alert/newsletter confirm) | Silent loss of applications or locked-out members | Row 7c+5 min: own address -> apply, sign-in link, alert confirm, newsletter confirm on BOTH boards; check D1 `sent` + inbox |
| 6 | Browser evidence stale (f700367 vs B2; apply.js changed) | The 503 `mail_not_ready` path and form keep-what-was-typed never seen in a browser | Tonight: `node deploy/browser_smoke.mjs` against staging-gj boards (dry mail) |
| 7 | UK apply with CV and link apply never browser-tested | UK is 74 % of application volume (3,343 / 4,515) | Same browser run, `apply_cv[uk]`, `link[uk]` |
| 8 | Webhooks (bounce/complaint) untested deployed | Ramp pause and suppression depend on them | After row 3: Resend dashboard "send test event" to both webhooks; check `audit_log` / suppression row |
| 9 | Crons in live mode never run (every-minute prod vs `*/10` staging): retries, expiry reminders, digest, opscheck heartbeat | Mail bursts or silence | After 7c: Workers Logs for `scheduled` output in the first 5 minutes; 08:05 UTC heartbeat mail next morning |
| 10 | F-0 red runbook test on main | The import accepts 2 more recovery reasons than the gate test says | Before row 5: decide, update test or runbook, re-run the 1 test (2 s) |
| 11 | D7 staff locked out of `/employer` staff views | Staff cannot see an employer's applicants/credits on the day | After 7: staff GET `/employer/credits/?employer=...` (expect 401 today); fix = add `employer`, `api/employer` to Access paths? (would also gate employers: needs design) |
| 12 | D4 / D5 / D6 cross-edition static paths | Broken "View live" link for UK twins; Search Console warnings | Row 13: check sitemap.xml before resubmitting; fix build loop to own edition |
