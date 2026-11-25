# Obligations register: every Supplier promise in both documents (internal, never sent)

Round 14, 25 Nov 2026 (the Services Agreement is replaced by "GreenJobs – Proposal and Agreement"; DPA rows unchanged in substance). Types: **a** = fully in the Supplier's control and backed by a passing test, code, a written runbook step or a merged code guard; **b** = conditional on a named Client or third-party dependency (the affected item follows the step, not a breach: Proposal section 03; DPA 12); **c** = target or reasonable efforts.
Proposal and Agreement = `SERVICES_AGREEMENT_GREENJOBS_PRODCRAFT.md`; DPA = `DPA_GREENJOBS_PRODCRAFT_FINAL.md`.
Paths: `T/` = `tests/greenjobs_redesign/`; `E/` = `execution/gtm_client_workflows/greenjobs_redesign/`; `RB` = `deliverables/greenjobs_migration_2026-11-06/handover/RUNBOOK.md`; `PC` = `deliverables/greenjobs_migration_2026-11-06/rethink_2026-11-24/PLAN_CONTINUITY_v2.md`.
**Code guards (merged 5975280a; T/test_dpa_guards.py 17 passed)**, `E/dpa_guard.py`: G1 `require_run_path` (:110) / `require_member_input` (:131): member data only in the run folder or R2; a live export needs `--r2` and refuses `--out` (E/strategies_export_bot.py:1448), proved by T/test_dpa_guards.py:117 `test_live_export_refuses_any_local_out_and_needs_r2` and :172 `test_importer_reads_and_writes_member_data_only_in_the_run_folder`; G2 `RunDir` (:282): run folder wiped in try/finally, atexit and SIGINT/SIGTERM, deletion log in `.tmp/gj_deletion_log.jsonl` (E/strategies_export_bot.py:1547), proved by T/test_dpa_guards.py:230 `test_run_folder_deleted_after_forced_exception_in_export_bot`; G3 `mask_email` (:66) / `scrub` (:77): masked output, proved by T/test_dpa_guards.py:325 `test_no_unmasked_email_in_stdout_stderr_or_report`; G4 `require_dpa_signed` (:343): no live run before the signed-DPA marker (E/strategies_export_bot.py:1518), proved by T/test_dpa_guards.py:392 `test_live_run_without_signed_marker_exits_before_any_network_call`; G5 the same location and masking guard in the import, reconcile and backup scripts (E/strategies_import.py:1556, :1579; E/reconcile_accounts.py:382, :411; E/ops/d1_backup.py:33), proved by T/test_dpa_guards.py:197 `test_other_scripts_refuse_member_paths_outside_the_run_folder`. Promote takes a D1 Time Travel bookmark, with no D1 export on the GitHub runner (E/deploy/release.py:1222-1226).
Tests cited passed on 24 Nov 2026 (T/ops 89 passed after the acceptance reconciliation; T/platform 114; T/test_jobs_applications_history.py 10; T/test_strategies_import.py with T/ops/test_metrics.py 50).

## Proposal and Agreement (Round 7: `SERVICES_AGREEMENT_GREENJOBS_PRODCRAFT.md`, "GreenJobs – Proposal and Agreement")

| Section | Promise | Type | Evidence file:line, or dependency |
|---|---|---|---|
| 02 item 1 | Both boards live on Thu 3 Dec with current jobs; staff post, edit, close in a console | b | Section 03 steps 1-4; T/platform/e2e_board.test.mjs:15, :159 |
| 02 item 2 | Self-posting advertisers keep posting once they sign in by the emailed link | b | Section 03 steps; GreenJobs' Resend. T/platform/feed_review_employer.test.mjs:336; T/platform/accounts.test.mjs:88 |
| 02 item 3 | Job alert emails once GreenJobs decides on sending, in small batches | b | GreenJobs' email decision and provider. T/platform/listmail.test.mjs:226, :262 |
| 02 item 4 | The old addresses in the redirect map (about 1,200; 1,206 mapped) redirect | b | Domain step (03 step 4). RB:271; T/ops/test_redirects.py:28, :155 |
| 02 item 5 | Google for Jobs data and sitemaps | b | Boards live. T/platform/e2e_board.test.mjs:4, :43 |
| 02 item 6 | Applications to the inbox GreenJobs chooses | b | GreenJobs names the inbox; its Resend. T/platform/apply_mode.test.mjs:30, :59 |
| 02 item 7 | Sign-in by an emailed link | b | GreenJobs' Resend (email delivery). T/platform/accounts.test.mjs:88 |
| 02 item 8 | Daily checks of the switch-over items for 10 working days | a | E/ops/acceptance_list.json (the 9 items and "What moves", round 8), read by E/ops/acceptance_check.py; T/ops/test_backup_acceptance.py:251 `test_acceptance_list_matches_proposal_section_02_item_by_item` (90 passed); RB:52 |
| 02 item 9 | Access help for staff, advertisers and members for 10 working days after the switch-over | a | RB:457-466 (section 16); RB:243 (add a colleague); acceptance item A16 in E/ops/acceptance_list.json |
| 02 design | Dated screenshots of the design shown on the test boards on Fri 27 Nov kept | a | E/ops/design_snapshot.py:129 `snapshot` with E/ops/capture_boards.mjs (captures the two staging test boards); T/ops/test_design_snapshot.py:36, :73, :96, :115 (4 tests); RB:72-94 (2.2); build/CUTOVER_RUNBOOK.md:44 (Fri 27 Nov step). Live run by the orchestrator, 25 Nov 10:22 UTC: 6 PNGs of greenjobs-stg-ie and greenjobs-stg-uk, both HTTP 200, with a manifest; evidence file `deliverables/greenjobs_migration_2026-11-06/evidence/design_snapshot_trial_2026-11-25_manifest.json` (live run on both test boards, HTTP 200, 25 Nov 10:22 UTC; board mode records ETag, CF-Ray and the HTML hash, build git sha only with --local) |
| 02 what moves | Records the Strategies reports hold; CVs once Strategies delivers | b | Strategies admin login (03 step 2) and exports; R2 on (03 step 3). T/test_jobs_applications_history.py:225, :617; code guard G1; CV link to R2: E/strategies_cv_fetch.py:157 `run`, T/test_strategies_cv_fetch.py:38, :75, :87, :100, :145, :156, :168; the fetch accepts a ZipCrypto zip and refuses AES zips, so CVs move only as Strategies delivers them |
| 02 what does not move | A colleague login is added once the main contact confirms by email | a | RB:243; T/platform/add_colleague.test.mjs:42, :56 |
| 02 domains | Forward the 8 network domains once, after GreenJobs moves them | b | GreenJobs moves the domains. T/ops/test_redirects.py:78 |
| 02 second phase | Feeds and one CRM; target late January 2027, not a commitment | c | Target; each provider's onboarding; GreenJobs confirms the CRM in writing |
| 02 maintenance | Keep both boards running; uptime a target | c | Target; hosting is Cloudflare's |
| 02 maintenance | Fix faults in what ProdCraft delivered | c | Reasonable efforts |
| 02 maintenance | Monitoring with alerts, starting once GreenJobs' accounts are open | b | GreenJobs' accounts (cron is off, `UPTIME_ENABLED = "0"` in every environment, E/platform_worker/wrangler.toml:50, :151, :246, :377, until they are open); E/platform_worker/src/uptime.js:30 `runUptime`, E/platform_worker/src/mail.js:171 `opsAlert`; T/platform/uptime_cron.test.mjs (6 tests); T/ops/test_probe_incidents.py:94; precondition PRE-MON in E/ops/acceptance_check.py:45 `grade_precondition`, T/ops/test_backup_acceptance.py:264 `test_acceptance_fails_while_uptime_monitoring_is_off`; RB:63-71 (2.1 switch-on); E/platform_worker/src/mail.js:47 `isOpsLive` (the ops alert reaches OPS_ALERT_EMAIL while DRY_RUN=1, so go/no-go 14 can pass on Wed 2); PRE-MON also needs MAIL_PROVIDER = "resend" and MAIL_FROM (E/ops/acceptance_list.json:176-188), T/ops/test_backup_acceptance.py:282 `test_pre_mon_fails_while_the_ops_alert_cannot_be_sent` |
| 02 maintenance | Backups and a restore test before the switch-over and quarterly, once storage is open | b | GreenJobs' R2. D1 Time Travel (RB:150-152); E/ops/d1_backup.py; T/ops/test_backup_acceptance.py:108, :137, :153; RB:144; PC go/no-go 18; E/ops/d1_backup.py:64 `parse_counts` fails loud |
| 02 maintenance | Monthly report | a | E/ops/monthly_report.py; T/ops/test_metrics.py:174; RB:55 |
| 02 maintenance | Short weekly update to Keith for the whole agreement, listing the requests done that week | a | E/ops/keith_weekly.py:96 `render`, :77 `requests_done`, :56 `log_request`; T/ops/test_metrics.py:156, :210 `test_weekly_lists_requests_done_in_the_week_only`, :227 `test_weekly_empty_requests_and_missing_log`, :236 `test_weekly_request_with_an_email_is_refused_and_masked_if_hand_edited`, :252 `test_weekly_log_cli_appends_one_line`, :259 `test_weekly_log_warns_on_a_first_last_name_pair`; RB:53; RB:54 (log each request as it is done) |
| 02 maintenance | ProdCraft's duties under the DPA | a | See the DPA rows |
| 02 changes and support | Changes and support requests taken on, timing agreed in writing or else within a reasonable time; a change is an edit to content, copy, sectors, salary bands or settings or a small adjustment to an existing page; new features may be declined (a disputed request is a new feature); support means help on working days for staff and advertisers using the boards, sign-in help for members, and other member questions staff pass on; covered by the fee in the first 6 months and until a new price is agreed; no fixed hours; faults fixed with reasonable efforts | c | "Reasonable time" and "reasonable efforts"; categories from the 30 Sep proposal (`deliverables/greenjobs_redesign_2026-09-22/proposal/GreenJobs_Proposal_v1.0_2026-09-30.md:127`); each request logged for the weekly update: E/ops/keith_weekly.py:56 `log_request`, RB:54 |
| 02 changes and support | The 11 open inputs from the 28 Sep 2026 change document go in within one working day of arriving complete; ProdCraft says what is missing within one working day | b | GreenJobs sends each input complete. RB:467-479 (section 17: check, apply, promote, log with `keith_weekly.py log`; Wed 2-Thu 3 Dec note) |
| 03 timing | Switch once ProdCraft's final checks pass | a | PC:237-270 (go/no-go list and decision rule) |
| 03 timing | Fallback where one exists; affected item follows the late step; aims to say the same day | c | "aims to"; fallbacks in PC:110-150 |
| 04 investment | €600 fixed for 6 months from the switch-over, then €600 until a new price is agreed in writing; nothing charged above it in those 6 months except the one-off €1,500 and urgent breach assistance under DPA 6.6 | a | A price term: nothing to deliver |
| 05.3 | Source-code ownership on payment of the €1,500; free use meanwhile; licence to general tools | a | Grant of rights: nothing to deliver |

## DPA

| Clause | Promise | Type | Evidence file:line, or dependency |
|---|---|---|---|
| DPA 1.2 | No lasting copies outside clauses 8.2 and 8.4 | a | RB:307-322 (14.1); code guards G1, G2, G5 |
| DPA 1.3 | Strategies has said it switches off on Sun 6 Dec | a | Statement of what Strategies said: `deliverables/greenjobs_migration_2026-11-06/keith_linkedin_thread_2026-11-06.txt:13` |
| DPA 1.4 | No download until signed | a | Code guard G4 |
| DPA 3.6 (was 3.5) | No other purpose; no marketing, profiling, sale or AI model training | a | RB:378-383 (14.5); RB:384-393 (14.6) |
| DPA 4.3 | The Processor does not read or extract CV contents | a | CVs move as files and are indexed by email only: T/test_cv_email_index.py:40, :67 |
| DPA 6.1 | Process only on instructions; flag unlawful instructions | a | RB:384-393 (14.6) |
| DPA 6.2 | Confidentiality of anyone authorised | a | RB:394-400 (14.7) |
| DPA 6.3 (clause 8 measures) | The measures in clause 8 | a | Code guards G1-G4 and their tests (header); the clause 8 rows below |
| DPA 6.4 | Listed sub-processors only; 10 days' notice; bind and remain liable | a | RB:401-408 (14.8) |
| DPA 6.5 | Help with rights requests; pass on within 2 working days | a | RB:409-416 (14.9) |
| DPA 6.6 | Assistance with security, breaches, DPIAs; urgent breach assistance first, invoiced after (price agreed, or fair market rate after 14 days) | a | RB:323-346 (14.2); RB:417-427 (14.10) |
| DPA 6.7 | Delete or return at the end | a | RB:347-362 (14.3) |
| DPA 6.8 | Information and audits | a | RB:417-427 (14.10 compliance pack) |
| DPA 8.1 | Exports and CVs straight into the Controller's R2; backup exports there; nothing downloaded before | b | Controller turns R2 on. Code guard G1; PC:100, PC:126 |
| DPA 8.2 | Scripts run only on the Processor's computer or in the Controller's Cloudflare account | a | Code guards G1, G5 |
| DPA 8.2 | Temporary folder deleted at the end of each run; if interrupted, when the next run starts | a | E/dpa_guard.py:244 `sweep_stale`, run at `RunDir.__enter__` (:293); T/test_dpa_guards.py:414 `test_stale_run_folder_from_a_killed_run_is_swept_when_the_next_run_starts`; code guard G2; RB:307-322 (14.1 step 4); on Windows E/dpa_guard.py:165 `_win_pid_alive`, T/test_dpa_guards.py:434 `test_owner_check_on_windows_uses_openprocess_never_os_kill`; E/dpa_guard.py:199 `proc_start`, T/test_dpa_guards.py:486 `test_reused_pid_with_a_different_start_time_is_stale` |
| DPA 8.2 | Forwarded emails deleted from mailbox and bin within 2 working days | a | RB:307-322 (14.1 steps 1, 3; reminder per deadline) |
| DPA 8.3 | AI tools see counts and masked identifiers only; a leak is treated as a breach | a | RB:378-383 (14.5); code guard G3; T/test_strategies_import.py:129, :580 |
| DPA 8.4 | No member data in code or repository; logs masked | a | T/test_repo_member_data.py:70, :85; T/test_strategies_import.py:129, :580; E/reconcile_accounts.py:37; code guards G3, G5 |
| DPA 8.4 | Working lists deleted within 7 days | a | RB:307-322 (14.1 steps 2, 3) |
| DPA 8.4 | Rehearsal imports only in the Controller's own database | a | PC:136 (Rehearsal 2 into production D1); PC:100 (no local volume) |
| DPA 8.4 | Staging and test sites use test data only | a | `deliverables/greenjobs_migration_2026-11-06/rethink_2026-11-20/DECISION.md:75` ("[Test data]"); E/staging_seed.py |
| DPA 8.5 | Two-factor, least privilege, password manager | a | RB:363-377 (14.4); handover/ACCOUNTS.md:51 |
| DPA 8.6 | HTTPS, emailed sign-in link, Access-protected console, D1 recovery and backup exports | b | Controller's accounts and R2. T/platform/accounts.test.mjs:88; T/platform/auth.test.mjs:49; T/ops/test_backup_acceptance.py:108 |
| DPA 8.6 | Restore tested before switch-over and quarterly, once storage is on | b | Controller's R2. RB:144; T/ops/test_backup_acceptance.py:137, :153; PC go/no-go 18 |
| DPA 8.2 | Sign-in help and other requests members send directly, and the replies in Sent, deleted within 2 working days (replies: of receipt of the member's email); a data-protection rights request first passed on under 6.5; sign-in help answered directly as support, including changing a sign-in address once confirmed | a | RB:307-322 (14.1 steps 1-3); RB:457-466 (section 16 steps 2, 6); RB:409-416 (14.9); DPA Schedule 2 row 3 |
| DPA 9 | Breach notice within 48 hours; if incapacitated, as soon as able | a | RB:323-346 (14.2 steps and template) |
| DPA 10 | Return on request, then delete within 30 days and confirm | a | RB:347-362 (14.3) |
| DPA 11.2 | No other transfer outside the UK/EEA without instruction | a | RB:384-393 (14.6 step 2) |
| DPA Sch 1 row 4 | Google Analytics held in the Controller's own Google account | b | Controller accepts the property transfer or creates it. RB:428-435 (14.11); `deliverables/greenjobs_redesign_2026-09-22/src/analytics.json:4-5`; E/platform_worker/src/security_headers.js:15 (`GA4_CSP`) |

## Mandatory standard (statutory; risk-based, not provable by test)

| Clause | Duty | Label | Note |
|---|---|---|---|
| DPA 6.3 | All measures required by Article 32 | mandatory standard | GDPR Article 32 applies whatever the contract says; risk-based, so no test can prove it. The contract's own measures are the clause 8 rows (type a) |

Counts: Proposal and Agreement a 10, b 12, c 5; DPA a 26, b 4, c 0; mandatory standard 1 (listed separately); total a 36, b 16, c 5.

Still weak: none. Nothing pending (engineer rounds merged through 14180c3b).
