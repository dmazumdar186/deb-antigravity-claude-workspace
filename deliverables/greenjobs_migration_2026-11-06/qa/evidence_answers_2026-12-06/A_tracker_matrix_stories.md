# A. Tracker, severity matrix, user stories: evidence answers (6 Dec 2026, read-only)

Abbreviations: `D` = `deliverables/greenjobs_migration_2026-11-06`. `EV` = `D/evidence`. Git refs fetched 6 Dec ~16:40Z.
Live baseline (from the brief, confirmed by files): prod Worker `cfb532f5` (EV/health_2026-12-06/RESULTS.md:5; EV/promote_2026-12-06/deploy_record.json:32), source `177d6b36` (2026-12-04T16:32:40Z). Promote of `a8f794d4` -> Worker `84ee9375` (deploy_record.json:59) was rolled back 16:26Z (EV/promote_2026-12-06/RESULTS.md:4). So every code change after 177d6b36 (incl. 939ec1bb C2/C3/C4/C6/D3 and 8ba44ca0 admin-list fix) is NOT live.
Rule used: "NO EVIDENCE" where no file/commit/run was found. Mapping of an evidence file to a matrix case ID is this audit's mapping (no evidence file or test uses case IDs except TEST_MATRIX.md itself and STATUS_QUALITY_2026-12-04.md; `git grep -E 'J[1-6]-[A-Z]+-[0-9]{3}'` over origin/main, greenjobs/cv-storage-fix, modest-ride-cle439, commit-b55 and every remote branch updated since 3 Dec).

## 1. Tracker (MASTER_OPEN_ITEMS.md)

Version used: origin/main = origin/claude/wonderful-mccarthy-slh2r6 (both last touched by 939ec1bb, 2026-12-06T10:53:48Z). origin/greenjobs/cv-storage-fix has the 4 Dec version (3440ee39); the only diff is row C9 (`git diff origin/greenjobs/cv-storage-fix origin/main -- .../MASTER_OPEN_ITEMS.md`: 1 line). No other row was updated on 6 Dec despite the 6 Dec evidence below (tracker is stale).
Item count: 42 (A1-A14, B1-B13, C1-C9, D1-D6; MASTER_OPEN_ITEMS.md:12-65). Section E (honesty log, lines 67-74) is not items.

6 Dec evidence sources: EV/health_2026-12-06/RESULTS.md (H), EV/apply_cv_live_2026-12-06/RESULTS.md (AP), EV/b6_d3_2026-12-06/RESULTS.md (BD), EV/promote_2026-12-06/RESULTS.md (PR), EV/a1_cv_import/RESULTS.md (A1R, commit 72e70038, 6 Dec), qa/CI_PARITY_2026-12-06.md (CP), qa/SWEEP_2026-12-06.md (SW). CI runs: `gh api .../actions/runs?created=>=2026-12-03` (read-only, 6 Dec ~16:40Z).

| ID | Title (short) | Pri | Tracker status | 6 Dec evidence / commits since 3 Dec | Class |
|---|---|---|---|---|---|
| A1 | Import Strategies CV exports (deadline ~10 Dec) | P0 | OPEN | A1R:6-8 links "shared separately", not in mailbox; export not downloaded; prod account_cvs 5 of 171,526 (A1R:13); DPA marker missing (A1R:29); commit 72e70038 | BLOCKED-on-client (download links from Keith/Strategies, A1R:28; plus operator-held DPA marker A1R:29) |
| A2 | JD editor cursor jumps | P1 | OPEN | NO EVIDENCE (no commit since 3 Dec) | OPEN |
| A3 | JD paragraph/heading spacing | P1 | OPEN | NO EVIDENCE | OPEN |
| A4 | CV attached on every apply path | P1 | IN-PROGRESS | AP: UK on-site email-mode apply PASS live 6 Dec 11:05Z (AP:12-18, Gmail 1a24b079f14381d5 with cv.pdf). IE, link-apply, account stored-CV paths: NO EVIDENCE | OPEN (1 path proven live) |
| A5 | Reply to Rashieda (logo, CV visibility) | P1 | OPEN | NO EVIDENCE of send; SW:30 "F05 CV-visibility reply still owed" | OPEN |
| A6 | Footer wording (Keith approved) | P2 | OPEN | NO EVIDENCE (2dc5031f/8c3b6679 are employers-note tap targets, not footer) | OPEN |
| A7 | B Corp logo + B Lab link | P2 | NEEDS-CLIENT | SW:20 B Lab URL still outstanding | BLOCKED-on-client (B Lab profile URL) |
| A8 | One font family / sizes | P2 | OPEN | NO EVIDENCE | OPEN |
| A9 | Rebrand logo/branding | P3 | NEEDS-OPERATOR | NO EVIDENCE | OPEN (awaiting operator scope/price) |
| A10 | AWS guide for Diana | P1 | OPEN | NO EVIDENCE | OPEN |
| A11 | B5.5 build list A-H + 2 must-fixes | P1 | OPEN | NO EVIDENCE of promote (B5.5 only on origin/greenjobs/commit-b55 per tracker C9, line 55) | OPEN |
| A12 | CV retention + payment provider answers | P2 | NEEDS-CLIENT | SW:20 Keith's retention answer outstanding | BLOCKED-on-client (Keith's answers) |
| A13 | Delete test data | P3 | NEEDS-OPERATOR | AP:21 test application left "awaiting operator's word" | OPEN (awaiting operator) |
| A14 | Remaining STATUS_FEEDBACK rows | - | see file | not re-evaluated per row here; tracker line 9 says 26 of 51 not closed (4 Dec) | OPEN |
| B1 | Run all 97 matrix cases staging AND live | P0 | OPEN | No matrix run on 6 Dec; latest count 71 never run (STATUS_QUALITY_2026-12-04.md:29) | OPEN |
| B2 | Migrated candidate link sign-in live | P0 | OPEN | NO EVIDENCE | OPEN |
| B3 | Migrated employer (e.g. Aether) sign-in live | P0 | OPEN | NO EVIDENCE (H:8 signed in "ZZ Test - GreenJobs QA", a test employer, not migrated) | OPEN |
| B4 | Candidate sees own applications | P1 | OPEN | NO EVIDENCE (AP candidate applied without an account, AP:4) | OPEN |
| B5 | Every staff address signs in on live | P0 | NEEDS-CLIENT | Only debanjan@prodcraft.fyi: H:6-7 PASS IE+UK; PR staff_signin_ie_after_rollback.json PASS. keith@, accounts@, diana@, rashieda.ely@, rashieda@: NO EVIDENCE | BLOCKED-on-client (each staff user signs in once) |
| B6 | Cross-employer CV isolation on live | P1 | OPEN | BD:5-24 PASS (404/401, no bytes), UK host; IE employer session not tested (BD:24) | CLOSED-with-live-evidence (UK side; IE employer session untested) |
| B7 | Alerts/confirm/approval/notice/expiry/newsletter delivered | P1 | OPEN | NO EVIDENCE for these mail types on 6 Dec (only staff code, employer link, application mail: H:6-8, AP:15) | OPEN |
| B8 | Candidate confirmation email missing | P1 | OPEN | AP:16 confirmed none arrived live 6 Dec | OPEN |
| B9 | Parity spec vs Indeed/WTTJ/old site | P1 | OPEN | NO EVIDENCE | OPEN |
| B10 | Logo on staff-posted ECIU/ELVES job live | P1 | OPEN | SW:20 no client reply; depends on Rashieda posting (row text) | BLOCKED-on-client (Rashieda posts the job) |
| B11 | UK compass/sectors 40 of 80 | P2 | OPEN | NO EVIDENCE | OPEN |
| B12 | Search cache shows closed job 5 min | P2 | OPEN | NO EVIDENCE | OPEN |
| B13 | Unexplained registration-link auto-press | P2 | OPEN | NO EVIDENCE | OPEN |
| C1 | Update PRIORITY_MATRIX with 3-4 Dec bugs | P1 | OPEN | PRIORITY_MATRIX last commit 87b3e4e1 2026-12-03T16:40:42Z | OPEN |
| C2 | Staging prod-like | P0 | OPEN | CP:28-37: 5 needs-fix diffs; 939ec1bb sets staging ACCOUNT_CV_STORE=r2, PASSWORD_SIGNIN 0, cron (toml, code); staging still no Access (PR:1, write_flow SKIP), missing 3 Resend secrets (CP:34) | OPEN (partial fix in code) |
| C3 | CI green; CD/promote/monitor/backup/audit succeed | P0 | OPEN | greenjobs-ci success once on a8f794d4 (run 47649467795, 12:28Z) but failures 47641994649, 47647117695, 47648284507 (6 Dec); cd-staging 47650453814 failure "GATE: CLOUDFLARE_API_TOKEN is not set" 12:39Z; monitor/backup skipped every run 3-6 Dec | OPEN |
| C4 | Release gate requires CI + full matrix | P0 | OPEN | 939ec1bb: verify_promotable checks greenjobs-ci for the sha; no-Access staging needs --operator-approval. "Gate test that blocks a failing build": NO EVIDENCE. Full matrix not required (CP:25: smoke mode=full only) | FIXED-in-code-not-live (not proven blocking) |
| C5 | Daily production E2E with alerts | P0 | OPEN | NO EVIDENCE; monitor runs all skipped (CI list above) | OPEN |
| C6 | Merge cv-storage-fix + monitor-fixes to main | P1 | OPEN | Merged: eae8f227, 939ec1bb (6 Dec). "Alerts silent 24h": NO EVIDENCE | FIXED-in-code-not-live (merge done; done-when not evidenced) |
| C7 | Metrics/OKRs | P1 | OPEN | NO EVIDENCE | OPEN |
| C8 | Restore drill + continuity register | P1 | OPEN | NO EVIDENCE | OPEN |
| C9 | Migration renumber 0015 | P2 | OPEN (6 Dec: NOT renamed) | MASTER line 55 | OPEN |
| D1 | HTTPS-only all zones | P0 | CLOSED 4 Dec | Closing evidence 4 Dec (commit 3b7f01e1). Not re-checked 6 Dec (prod smoke checks apex->www 301, not http->https) | CLOSED-with-live-evidence (4 Dec) |
| D2 | Cloudflare PIN codes missing | P1 | IN-PROGRESS | Email-code route works live 6 Dec (H:6-7). "Cause found or PIN route removed by decision": NO EVIDENCE | OPEN |
| D3 | GA on verify page leaks token | P1 | OPEN | BD:26-34 FAIL live both boards 6 Dec; fix in 939ec1bb (no-tracking shell) not live (a8f794d4 rolled back) | FIXED-in-code-not-live |
| D4 | DMARC p=none | P2 | OPEN | NO EVIDENCE | OPEN |
| D5 | SPF/DKIM/DMARC from headers | P2 | OPEN | NO EVIDENCE | OPEN |
| D6 | Spam allowlist client mailboxes | P1 | NEEDS-CLIENT | NO EVIDENCE | BLOCKED-on-client (their admin allowlists senders) |

### Totals
| Class | P0 | P1 | P2 | P3 | - | Total |
|---|---|---|---|---|---|---|
| CLOSED-with-live-evidence | 1 (D1) | 1 (B6) | 0 | 0 | 0 | 2 |
| FIXED-in-code-not-live | 1 (C4) | 2 (C6, D3) | 0 | 0 | 0 | 3 |
| BLOCKED-on-client | 2 (A1, B5) | 2 (B10, D6) | 2 (A7, A12) | 0 | 0 | 6 |
| OPEN | 6 (B1, B2, B3, C2, C3, C5) | 14 | 8 | 2 (A9, A13: awaiting operator) | 1 (A14) | 31 |
| Total | 10 | 19 | 10 | 2 | 1 | 42 |

Not a tracker row but found today: P0 `/api/admin/jobs` 500 (D1 overload from unindexed admin list). Commit 8ba44ca0 body: 84ee9375 and cfb532f5 run byte-identical code on that route and "cfb532f5 hit the same 500 class on 5 Dec 02:24Z". So the LIVE Worker carries this defect; the fix (8ba44ca0, migration 0016) is not live. PR:3, PR:8.

## 2. Severity/priority matrix

File: `D/qa/PRIORITY_MATRIX_2026-12-03.md` (S1-S4 severity x P1-P3 priority, lines 6-11). Last update: commit 87b3e4e1, 2026-12-03T16:40:42Z (`git log origin/main -- ...`). Not updated since (tracker C1 OPEN).
Section A: 40 rows (ids 1-42, no 5 or 19).

| Sev \ Pri | P1 | P2 | P3 | Total |
|---|---|---|---|---|
| S1 | 8 | 0 | 0 | 8 |
| S2 | 12 (incl. row 32 "P1 display / P2 multi-region") | 7 | 0 | 19 |
| S3 | 2 | 7 | 4 | 13 |
| Total | 22 | 14 | 4 | 40 |
(Matches STATUS_QUALITY_2026-12-04.md:46.) Section B lists 7 further "fixed today (verified)" items (lines 63-70).

Recorded run results inside the file: production runs only, all dated 3 Dec or earlier: rows 1 (B4 prod E2E), 24 (live GET 3 Dec), 29 (b4_prod_e2e FAIL 1), 32 (live API 3 Dec), 33, 34, 35 (b5_prod_e2e), 36 (FIXED data 3 Dec 16:00Z, prod D1 read) = 8 rows. Rows 38, 41, 42 cite test files for a B5.4 fix (2c26620) but no run output/date. Staging runs cited: 0. Re-run on 4-6 Dec: NO EVIDENCE.

TEST_MATRIX.md (origin/claude/modest-ride-cle439, commit b50f955f 2026-12-04T08:49:45Z, the only commit): 97 cases / 270 executions, P0 43 cases / 138 executions (TEST_MATRIX §3.5). It has a P0 flag and status, no S-level. Status per §3.4: OPEN 72, EXPECTED-FAIL-ON-PROD 13, NOT-BUILT 12 (STATUS_QUALITY:12 says 14/11; the matrix's own §3.4 and a row parse give 13/12). No run results are recorded in the file. OPERATOR_TEST_REQUIREMENTS.md (same branch) last commit dc762515 2026-12-04T09:46:08Z; it defines journeys, no cases.
Run results for matrix cases (latest consolidated: STATUS_QUALITY_2026-12-04.md:21-29, 4 Dec): executed on staging 9, on prod 25, passed prod 23, union 26, never run 71; P0 never run 26 of 43 (line 35-39). Its main source `SP/prod_run/RESULTS.md` was session scratch, not committed (STATUS_QUALITY:5-6,14): not reproducible from the repo.

## 3. User stories / journeys

Journey = role: J1 staff/admin, J2 existing (migrated) employer, J3 existing (migrated) candidate, J4 new employer, J5 new candidate, J6 cross-cutting (TEST_MATRIX §2; OPERATOR_TEST_REQUIREMENTS:25-48). 25 prod roles R01-R25 (TEST_MATRIX §1).
Automated test linked to a case ID: NO EVIDENCE for all 97 (no file references a case ID). Automated checks that partly cover cases: `execution/gtm_client_workflows/greenjobs_redesign/deploy/smoke.py` (staging full_no_access 52 checks, prod read_only 36) and offline platform tests (STATUS_QUALITY:57-75; none touch prod).

Per-case 6 Dec runs (this audit's mapping; all PASS unless noted):
1. J1-SIGNIN-002 (debanjan@ sign-in): prod PASS IE+UK on cfb532f5 (H:6-7); IE PASS after rollback (PR:5).
2. J1-LIST-001 (admin jobs list): prod /api/admin/jobs 200 on cfb532f5 (H:6-7); FAIL 500 on 84ee9375 IE+UK 16:22Z (PR:3).
3. J1-PERM-002/003/004 (partial: anon, forged JWT, service token on /admin, /api/admin/jobs, smoke-link): staging PASS on a8f794d4 (staging_smoke.json admin_fail_closed x12).
4. J2-ISOLATION-002: prod PASS, UK only (BD:5-24).
5. J2-APPS-001 (partial: ZZ Test, a test employer, not migrated): dashboard lists the application, CV download 200 (AP:17-18).
6. J2-JOBS-001 (partial: reopen/close via employer API, ZZ Test): prod PASS (AP:9, AP:19).
7. J3-SEARCH-002 (partial: on-site apply UK with and without CV, anonymous applicant): prod PASS (AP:10-13); staging browser_apply ie/uk, browser_apply_cv ie, browser_link_apply PASS (staging_smoke.json).
8. J3-ALERTS-002 (employer mail with CV): prod PASS UK (AP:15).
9. J3-SEARCH-004 / J6-SMOKE-001 (partial: stats_parity, jobs_api): staging + prod smoke PASS (staging_smoke.json, prod_smoke.json).
10. J6-SEC-001 (headers): staging + prod smoke PASS. J6-UX-002 (partial, browser_layout 0 overflow): staging + prod PASS.
11. J6-EMAIL-001 (partial: staff code, employer link, application+CV mails arrived): prod (H:6-8, AP:15); UK application mail sent From send.greenjobs.ie (AP:24, P2).
12. J6-SANITY-002 (rollback restores behaviour): prod PASS (PR:4-5). J6-SMOKE-002 (smoke detects a broken route): FAIL in practice: neither smoke caught the admin 500 (PR:8).

### Totals per role (4 Dec audit counts + 6 Dec additions)
| Role (journey) | Defined | Automated (case-linked) | Run staging 4 Dec / +6 Dec | Run prod 4 Dec / +6 Dec | Passing prod (4 Dec) / 6 Dec status |
|---|---|---|---|---|---|
| Staff/admin (J1) | 41 (8 NOT-BUILT) | 0 | 4 / +3 partial (PERM-002/003/004) | 9 / SIGNIN-002, LIST-001 | 9 / LIST-001 FAILED on 84ee9375, passes on live cfb532f5 |
| Migrated employer (J2) | 14 (3 NOT-BUILT) | 0 | 2 / 0 | 2 / +ISOLATION-002, partial APPS-001, JOBS-001 | 2 / all 6 Dec PASS; migrated-employer sign-in never run |
| Migrated candidate (J3) | 11 | 0 | 2 / SEARCH-002 partial | 5 / SEARCH-002 partial, ALERTS-002 | 4 / PASS; imported-candidate sign-in (PROFILE-001) never run |
| New employer (J4) | 8 (1 NOT-BUILT) | 0 | 0 / 0 | 2 / 0 | 2 / no 6 Dec run |
| New candidate (J5) | 9 | 0 | 0 / 0 | 1 / 0 | 1 / no 6 Dec run; B8 no confirmation mail |
| Cross-cutting (J6) | 14 | 0 | 1 / SEC-001, SMOKE-001, UX-002 partial | 6 / +EMAIL-001 partial, SANITY-002 | 5 / SMOKE-002 failed in practice (PR:8) |
| Total | 97 | 0 | 9 (4 Dec) | 25 (4 Dec) | 23 (4 Dec) |
Other roles: R04 anonymous applicant (4,087 apps) is exercised by AP; R13 dual role, R07/R17 needs_recovery, R18 disabled, R22/R23 subscribers: NO EVIDENCE of any run 4-6 Dec.
6 Dec additions are partial and do not change the "71 never run" figure by a verifiable count; no consolidated matrix run exists for 6 Dec (NO EVIDENCE).

## 4. Not exercised by staging smoke (staging-gj has no Access, write_flow SKIP)

Source: smoke.py:12-20 (mode doc), 941-1060 (write_flow + account_flow), 1101-1111 (no_access_flow records SKIP), 1189-1194; staging_smoke.json write_flow "skip" (a8f794d4, PR:1).
Checks skipped: admin_create[email|link], job_visible, open job page, apply_mode, API apply (both modes), apply[no_cv] (cv_required 400), admin_close, closed_status (410), account_sign_in_link, account_sign_in, account_page, account_save_job, account_cv_upload, account_apply_stored_cv, account_sign_out.
Cases therefore not exercised on staging (mapping): J1-POST-001, J1-POST-002, J1-POST-004; J3-SEARCH-002 (API apply and server-side no-CV refusal; browser apply still runs); J3-SEARCH-003 (closed job); J3-PROFILE-001/002 (sign-in, CV upload); J3-ALERTS-001 (save job); J5-REGISTER-002 (CV upload, apply with stored CV); J6-SANITY-001 (sign-in + admin list); J1-SIGNIN-007/011 and any staff-authenticated read. More broadly no smoke mode makes a staff-authenticated request on staging, so every built J1 case except the fail-closed negatives (PERM-002/003/004) is uncovered: 33 built J1 cases minus 3 = 30. This is the gap that let the 6 Dec admin 500 through (PR:6, PR:8).
Tracker items whose staging proof is blocked by this: B1 (staging half), C2 (parity), C4 (full-mode gate; promote accepted with --accept-no-access-staging, smoke.py:19-20).

## 5. Ten most important gaps
1. Live P0 latent: /api/admin/jobs 500 under D1 load also hits cfb532f5 (8ba44ca0 body, 5 Dec 02:24Z); fix not live; no tracker row. Staff log in Mon 7 Dec (HANDOFF_2026-12-06.md:16).
2. No smoke covers staff admin: staging no Access (write_flow SKIP), prod read_only (PR:8).
3. B1: 71/97 cases never run (26/43 P0); 0 case-linked automated tests; no 6 Dec matrix run.
4. B2/B3: migrated candidate (169,646) and employer (1,602) sign-in on live: NO EVIDENCE.
5. B5: 5 client staff addresses never signed in.
6. A1: CV exports deadline ~10 Dec, links missing, DPA marker missing; account_cvs 5.
7. C3/C5: cd-staging fails (CLOUDFLARE_API_TOKEN, run 47650453814); monitor/backup always skipped; no daily prod E2E.
8. D3: GA token leak live on both boards; fix only in code.
9. B7/B8: alert/approval/expiry/newsletter delivery unproven; no candidate confirmation mail.
10. C8 no restore drill since cutover; C1 severity matrix and the tracker itself not updated with 4-6 Dec evidence.
