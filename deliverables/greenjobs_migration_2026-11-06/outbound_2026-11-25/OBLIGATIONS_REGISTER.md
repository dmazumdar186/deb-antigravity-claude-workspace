# Obligations register: every Supplier promise in both documents (internal, never sent)

Round 5, 24 Nov 2026. Types: **a** = fully in the Supplier's control and backed by a passing test, code, a written runbook step or a merged code guard; **b** = conditional on a named Client or third-party dependency (dates move by the delay, no liability: SA 4.3, SA 10.3); **c** = target or reasonable efforts.
SA = `SERVICES_AGREEMENT_GREENJOBS_PRODCRAFT.md`; DPA = `DPA_GREENJOBS_PRODCRAFT_FINAL.md`.
Paths: `T/` = `tests/greenjobs_redesign/`; `E/` = `execution/gtm_client_workflows/greenjobs_redesign/`; `RB` = `deliverables/greenjobs_migration_2026-11-06/handover/RUNBOOK.md`; `PC` = `deliverables/greenjobs_migration_2026-11-06/rethink_2026-11-24/PLAN_CONTINUITY_v2.md`.
**Code guards (merged 5975280a; T/test_dpa_guards.py 17 passed)**, `E/dpa_guard.py`: G1 `require_run_path` (:109) / `require_member_input` (:130): member data only in the run folder or R2; a live export needs `--r2` and refuses `--out` (E/strategies_export_bot.py:1448), proved by T/test_dpa_guards.py:119 `test_live_export_refuses_any_local_out_and_needs_r2` and :174 `test_importer_reads_and_writes_member_data_only_in_the_run_folder`; G2 `RunDir` (:166): run folder wiped in try/finally, atexit and SIGINT/SIGTERM, deletion log in `.tmp/gj_deletion_log.jsonl` (E/strategies_export_bot.py:1547), proved by T/test_dpa_guards.py:232 `test_run_folder_deleted_after_forced_exception_in_export_bot`; G3 `mask_email` (:65) / `scrub` (:76): masked output, proved by T/test_dpa_guards.py:327 `test_no_unmasked_email_in_stdout_stderr_or_report`; G4 `require_dpa_signed` (:225): no live run before the signed-DPA marker (E/strategies_export_bot.py:1518), proved by T/test_dpa_guards.py:394 `test_live_run_without_signed_marker_exits_before_any_network_call`; G5 the same location and masking guard in the import, reconcile and backup scripts (E/strategies_import.py:1556, :1579; E/reconcile_accounts.py:382, :411; E/ops/d1_backup.py:33), proved by T/test_dpa_guards.py:199 `test_other_scripts_refuse_member_paths_outside_the_run_folder`. Promote takes a D1 Time Travel bookmark, with no D1 export on the GitHub runner (E/deploy/release.py:1222-1226).
Tests cited passed on 24 Nov 2026 (T/ops 89 passed after the acceptance reconciliation; T/platform 114; T/test_jobs_applications_history.py 10; T/test_strategies_import.py with T/ops/test_metrics.py 50).

## Services Agreement

| Clause | Promise | Type | Evidence file:line, or dependency |
|---|---|---|---|
| SA 1.1 | Move both boards to the Client's accounts; switch-over Thu 3 Dec 2026 | b | SA 4.1 steps 1-4; SA 4.3 fallback; PC:237-270 (go/no-go) |
| SA 1.4 | Forward the 8 network domains once at the switch-over | b | Client moves those domains to its Cloudflare account. T/ops/test_redirects.py:78 |
| SA 1.5 | Short weekly update to Keith | a | E/ops/keith_weekly.py; T/ops/test_metrics.py:156; RB:46 |
| SA 1.6 | No member data downloaded until the DPA is signed | a | Code guard G4; PC:241 (go/no-go 1) |
| SA 2.1(4) | A colleague is added once the main contact confirms by email | a | RB:206 (add a colleague); T/platform/add_colleague.test.mjs:42, :56 |
| SA 4.2 | The switch-over goes ahead once the Supplier's final checks pass | a | PC:237-270 (go/no-go list and decision rule) |
| SA 4.3 | Fallback where one exists; dependent items delivered once the step is done; aims to tell the same day | c | "aims to"; fallbacks in PC:110-150 (Fallback column) |
| SA 5.1 | Aims to check the Schedule 1 items each working day for 10 working days | c | E/ops/acceptance_check.py; E/ops/acceptance_list.json (A1-A14 tagged `schedule1`); T/ops/test_backup_acceptance.py:164, :232; RB:45 |
| SA 5.2 | Fix reported defects in the Schedule 1 items | c | reasonable efforts |
| SA 6.1 | €600 a month fixed for 6 months (price lock) | a | A price term: nothing to deliver |
| SA 6.7 | Urgent breach assistance given first | a | RB:284-307 (14.2 breach steps) |
| SA 7.4 | On ending, access removed and member data dealt with under the DPA | a | RB:308-323 (14.3 end-of-service steps) |
| SA 8.1 | Copyright assigned on payment; free use meanwhile; licence to general tools | a | Grant of rights: nothing to deliver |
| SA 8.2 | Hand over runbook, test register and repository within 10 working days | b | Client opens a code account and invites the Supplier. Exists today: handover/RUNBOOK.md, handover/TEST_REGISTER.md, handover/SOURCE.md |
| SA 9 | Scripts with member data run only on the Supplier's computer or the Client's Cloudflare account | a | Code guards G1, G5; RB:269-283 (14.1 step 4) |
| SA 11.2 | Tell the Client as soon as it can of a force-majeure delay | c | "as soon as it can" |
| Sch 1.1 | Both boards live with current jobs, in the design approved by the Client | b | SA 4.1 steps 3-4. T/platform/e2e_board.test.mjs:15 |
| Sch 1.2 | Staff post, edit, close in a console | b | Client accounts (Cloudflare Access). T/platform/e2e_board.test.mjs:15, :159 |
| Sch 1.3 | Applications to the per-job inbox or a default inbox the Client names | b | Client names the default inbox; Client's Resend. T/platform/apply_mode.test.mjs:30, :59 |
| Sch 1.4 | Import of what Strategies' reports hold; CVs on delivery | b | Strategies admin login and exports (SA 4.1 step 2), CV export; R2 on. T/test_jobs_applications_history.py:225, :617 |
| Sch 1.5 | Emailed sign-in link; self-posting advertisers keep posting | b | Client's Resend (email delivery). T/platform/accounts.test.mjs:88; T/platform/feed_review_employer.test.mjs:336 |
| Sch 1.6 | Old addresses redirect | b | Domain step (SA 4.1 step 4). T/ops/test_redirects.py:28, :155 |
| Sch 1.7 | Job structured data and sitemaps | b | Boards live (Sch 1.1). T/platform/e2e_board.test.mjs:4, :43 |
| Sch 1.8 | Job alert emails, in small batches | b | Client's email decision; Client's email provider. T/platform/listmail.test.mjs:226, :262 |
| Sch 2.1 | Keep both boards running | c | target, reasonable efforts; uptime is Cloudflare's |
| Sch 2.2 | Fix defects in what was delivered | c | reasonable efforts |
| Sch 2.3 | Uptime and posting checks with alerts to the Supplier | b | Client accounts; alert mail via the Client's Resend. T/ops/test_probe_incidents.py:94; RB:41 |
| Sch 2.3 | Patches and dependency updates within a reasonable time | c | RB:238-250 (weekly dependency audit) |
| Sch 2.4 | Point-in-time recovery as D1 provides; backup exports; restore test before switch-over and quarterly | b | Client's Cloudflare account (D1 Time Travel, RB:113-115) and R2 turned on. E/ops/d1_backup.py, E/ops/d1_restore_drill.py; T/ops/test_backup_acceptance.py:89, :118, :134; RB:107 (step 0), RB:48; PC go/no-go 18 |
| Sch 2.5 | Monthly report | a | E/ops/monthly_report.py; T/ops/test_metrics.py:174; RB:47 |
| Sch 2.6 | The Supplier's DPA duties | a | See the DPA rows |

## DPA

| Clause | Promise | Type | Evidence file:line, or dependency |
|---|---|---|---|
| DPA 1.2 | No lasting copies outside clauses 8.2 and 8.4 | a | RB:269-283 (14.1); code guards G1, G2, G5 |
| DPA 1.3 | Strategies has said it switches off on Sun 6 Dec | a | Statement of what Strategies said: `MG/keith_linkedin_thread_2026-11-06.txt:10` |
| DPA 1.4 | No download until signed | a | Code guard G4 |
| DPA 3.6 (was 3.5) | No other purpose; no marketing, profiling, sale or AI model training | a | RB:339-344 (14.5); RB:345-354 (14.6) |
| DPA 4.3 | The Processor does not read or extract CV contents | a | CVs move as files and are indexed by email only: T/test_cv_email_index.py:40, :67 |
| DPA 6.1 | Process only on instructions; flag unlawful instructions | a | RB:345-354 (14.6) |
| DPA 6.2 | Confidentiality of anyone authorised | a | RB:355-361 (14.7) |
| DPA 6.3 | Article 32 measures, including clause 8 | a | Clause 8 rows below. **Weak**: "all measures required by Article 32" is open-ended |
| DPA 6.4 | Listed sub-processors only; 10 days' notice; bind and remain liable | a | RB:362-369 (14.8) |
| DPA 6.5 | Help with rights requests; pass on within 2 working days | a | RB:370-377 (14.9) |
| DPA 6.6 | Assistance with security, breaches, DPIAs; urgent breach assistance first | a | RB:284-307 (14.2); RB:378-388 (14.10) |
| DPA 6.7 | Delete or return at the end | a | RB:308-323 (14.3) |
| DPA 6.8 | Information and audits | a | RB:378-388 (14.10 compliance pack) |
| DPA 8.1 | Exports and CVs straight into the Controller's R2; backup exports there; nothing downloaded before | b | Controller turns R2 on. Code guard G1; PC:100, PC:126 |
| DPA 8.2 | Scripts run only on the Processor's computer or in the Controller's Cloudflare account | a | Code guards G1, G5 |
| DPA 8.2 | Temporary folder deleted at the end of each run; within 1 working day if interrupted | a | Code guard G2; E/strategies_export_bot.py:1547; RB:269-283 (14.1 step 4) |
| DPA 8.2 | Forwarded emails deleted from mailbox and bin within 2 working days | a | RB:269-283 (14.1 steps 1, 3; reminder per deadline) |
| DPA 8.3 | AI tools see counts and masked identifiers only; a leak is treated as a breach | a | RB:339-344 (14.5); code guard G3; T/test_strategies_import.py:129, :580 |
| DPA 8.4 | No personal data in code or repository; logs masked | a | T/test_strategies_import.py:129, :580; E/reconcile_accounts.py:37; code guards G3, G5 |
| DPA 8.4 | Working lists deleted within 7 days | a | RB:269-283 (14.1 steps 2, 3) |
| DPA 8.4 | Rehearsal imports only in the Controller's own database | a | PC:136 (Rehearsal 2 into production D1); PC:100 (no local volume) |
| DPA 8.4 | Staging and test sites use test data only | a | `MG/rethink_2026-11-20/DECISION.md:75` ("[Test data]"); E/staging_seed.py |
| DPA 8.5 | Two-factor, least privilege, password manager | a | RB:324-338 (14.4); handover/ACCOUNTS.md:51 |
| DPA 8.6 | HTTPS, emailed sign-in link, Access-protected console, D1 recovery and backup exports | b | Controller's accounts and R2. T/platform/accounts.test.mjs:88; T/platform/auth.test.mjs:49; T/ops/test_backup_acceptance.py:89 |
| DPA 8.6 | Restore tested before switch-over and quarterly, once storage is on | b | Controller's R2. RB:107; T/ops/test_backup_acceptance.py:118, :134; PC go/no-go 18 |
| DPA 9 | Breach notice within 48 hours | a | RB:284-307 (14.2 steps and template) |
| DPA 10 | Return on request, then delete within 30 days and confirm | a | RB:308-323 (14.3) |
| DPA 11.2 | No other transfer outside the UK/EEA without instruction | a | RB:345-354 (14.6 step 2) |
| DPA Sch 1 row 4 | Google Analytics held in the Controller's own Google account | b | Controller accepts the property transfer or creates it. RB:389-396 (14.11); `deliverables/greenjobs_redesign_2026-09-22/src/analytics.json:4-5`; E/platform_worker/src/security_headers.js:15 (`GA4_CSP`) |

Counts: Services Agreement a 11, b 13, c 7; DPA a 25, b 4, c 0; total a 36, b 17, c 7.

Still weak: DPA 6.3 (open-ended Art 32 wording); SA 1.6, SA 9, DPA 1.4, DPA 8.2 (location) until the code guards G1-G5 merge.
