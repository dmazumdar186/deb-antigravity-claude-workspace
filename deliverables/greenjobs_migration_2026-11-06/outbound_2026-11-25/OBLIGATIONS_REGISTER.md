# Obligations register: every Supplier promise in both documents (internal, never sent)

Types: **a** = fully in the Supplier's control and backed today by a passing test, code or a runbook step; **b** = conditional on a named Client or third-party dependency (dates move by the delay, no liability: SA 4.3, SA 10.3); **c** = target or reasonable efforts.
SA = `SERVICES_AGREEMENT_GREENJOBS_PRODCRAFT.md`; DPA = `DPA_GREENJOBS_PRODCRAFT_FINAL.md` (only clause 12.1 was edited in this round).
Paths: `T/` = `tests/greenjobs_redesign/`; `E/` = `execution/gtm_client_workflows/greenjobs_redesign/`; `RB` = `deliverables/greenjobs_migration_2026-11-06/handover/RUNBOOK.md`.
Tests cited were run on 24 Nov 2026 and passed: T/ops (backup_acceptance, probe_incidents, redirects, metrics) 50+30; T/platform (e2e_board, apply_mode, accounts, feed_review_employer, parity, add_colleague, listmail, auth) 73+41; T/test_jobs_applications_history.py 10; T/test_strategies_import.py, with test_metrics.py, 50.
**Weak** = type a whose evidence is only a manual habit, a partial control, or not yet in place.

## Services Agreement

| Clause | Promise | Type | Evidence file:line, or dependency |
|---|---|---|---|
| SA 1.1 | Move both boards to the Client's accounts; switch-over planned Thu 3 Dec 2026 | b | Clause 4 steps 1-8 (Client and Strategies); SA 4.3 |
| SA 1.3 | Second-phase feeds and CRM posting, target late Jan 2027 | b | Client's written confirmation of the tools it uses; each provider's onboarding |
| SA 1.4 | Forward the 8 network domains once at switch-over | b | Client's domain step (SA 4.1 row 7). Code: T/ops/test_redirects.py:78 |
| SA 1.5 | Short weekly update to Keith | a | E/ops/keith_weekly.py; T/ops/test_metrics.py:156; RB:46 |
| SA 1.6 | No personal data downloaded until the DPA is signed | a | **Weak**: no code gate in E/strategies_export_bot.py; manual rule only (`rethink_2026-11-24/PLAN_CONTINUITY_v2.md` [DPA] steps) |
| SA 4.3 | Tell the Client the same day what a late step changes | c | "aims to" |
| SA 5.1 | Check the Schedule 1 items each working day for 10 working days | a | E/ops/acceptance_check.py; T/ops/test_backup_acceptance.py:164, :179; RB:45. **Weak**: E/ops/acceptance_list.json not yet reconciled with Schedule 1 (RB:231) |
| SA 5.2 | Fix reported in-scope items | c | reasonable efforts |
| SA 8.1 | Client may use the code until ownership passes; ownership passes on payment | a | Grant of rights only; nothing to deliver |
| SA 8.2 | Hand over runbook, test register and repository within 10 working days | b | Client opens a code account and invites the Supplier. Exists today: handover/RUNBOOK.md, handover/TEST_REGISTER.md, handover/SOURCE.md |
| SA 9 | Scripts with member data run only on the Supplier's computer or the Client's Cloudflare account | a | **Weak**: E/strategies_export_bot.py:173-185 refuses git or .tmp output, :1520 temporary folder; other scripts have no location guard |
| Sch 1.1 | Both boards live on the domains with current jobs | b | Client accounts and domain step (SA 4.1 rows 4, 7). Code: T/platform/e2e_board.test.mjs:15 |
| Sch 1.2 | Staff post, edit, close in a console | b | Client accounts (Cloudflare Access). T/platform/e2e_board.test.mjs:15, :159 |
| Sch 1.3 | Applications to the per-job inbox or default inbox | b | Default inbox (SA 4.1 row 5); Client's Resend. T/platform/apply_mode.test.mjs:30, :59 |
| Sch 1.4 | Import of what Strategies' reports hold; CVs on delivery | b | Strategies admin login and exports, CV export (SA 4.1 rows 3, 8). T/test_jobs_applications_history.py:225, :617 |
| Sch 1.5 | Emailed sign-in link; self-posting advertisers keep posting | b | Client's Resend (email delivery). T/platform/accounts.test.mjs:88; T/platform/feed_review_employer.test.mjs:336 |
| Sch 1.6 | Old addresses redirect | b | Domain step. T/ops/test_redirects.py:28, :155 |
| Sch 1.7 | Job structured data and sitemaps | b | Boards live (Sch 1.1). T/platform/e2e_board.test.mjs:4, :43 |
| Sch 1.8 | Job alert emails, in small batches | b | Client's email decision (SA 4.1 row 6); Resend or SES. T/platform/listmail.test.mjs:226, :262 |
| Sch 2.1 | Keep both boards running | c | reasonable efforts; uptime is Cloudflare's |
| Sch 2.2 | Daily backups; restore tested before switch-over and quarterly | b | Client turns R2 on (SA 4.1 row 4; RB:102-104 "not yet done"). E/ops/d1_backup.py; T/ops/test_backup_acceptance.py:89, :134 |
| Sch 2.3 | Uptime and posting checks with alerts to the Supplier | b | Client accounts; alert mail via the Client's Resend. T/ops/test_probe_incidents.py:94; RB:41. Scheduling not yet done (RB:255) |
| Sch 2.4 | Patches and dependency updates within a reasonable time | c | RB:236-244 (weekly dependency audit) |
| Sch 2.5 | Structured data, sitemaps, redirects, search console, page speed, figures kept in order | c | reasonable efforts. T/platform/parity.test.mjs:100 |
| Sch 2.6 | Requested content changes and small features | c | rolling, reasonable efforts |
| Sch 2.7 | First-line support on posting issues | c | reasonable efforts, working days |
| Sch 2.8 | Monthly report | a | E/ops/monthly_report.py; T/ops/test_metrics.py:174; RB:47 |
| Sch 2.9 | Reply 1 working day / 4 h posting outage / changes 2 working days / urgent same day | c | Targets. Clock: T/ops/test_probe_incidents.py:154 |

## DPA (text as fixed by the operator and counsel; not softened here)

| Clause | Promise | Type | Evidence file:line, or dependency |
|---|---|---|---|
| DPA 1.2 | No lasting copies outside clause 8.2 and 8.4 | a | **Weak**: rests on 8.2 and 8.4 habits below |
| DPA 1.4 | No download until signed | a | **Weak**: as SA 1.6 |
| DPA 6.1 | Process only on instructions; flag unlawful instructions | a | **Weak**: process duty (Art 28(3)(a)), no runbook step |
| DPA 6.2 | Confidentiality of anyone authorised | a | One person today. **Weak**: no written undertaking on file |
| DPA 6.3 | "All measures required by Article 32", including clause 8 | a | **Weak and open-ended**: Art 32 wording is mandatory, but "all measures" has no fixed list beyond clause 8 |
| DPA 6.4 | Listed sub-processors only; 10 days' notice; bind and remain liable | a | Schedule 2 (Google only). **Weak**: no runbook step |
| DPA 6.5 | Help with rights requests; pass on within 2 working days | a | **Weak**: manual, no runbook step |
| DPA 6.6 | Assistance with security, breaches, DPIAs | c | "taking into account the information available" |
| DPA 6.7 | Delete or return at the end | a | **Weak**: manual (see DPA 10) |
| DPA 6.8 | Information and audits | a | **Weak**: no compliance pack exists yet |
| DPA 8.1 | Exports and CVs straight into the Client's R2; backups in the Client's account | b | Client turns R2 on. E/strategies_export_bot.py:173 (--out must be GreenJobs storage). Conflicts with PLAN_CONTINUITY_v2.md:100 (T11, local staging) |
| DPA 8.2 | Temporary working folder deleted at the end of each run, incl. a failed run | a | E/strategies_export_bot.py:1520 (TemporaryDirectory, removed on exit or error). **Weak** for the other scripts |
| DPA 8.2 | Forwarded emails deleted from mailbox and bin within 2 working days | a | **Weak**: manual |
| DPA 8.3 | AI tools see counts and masked identifiers only | a | **Weak**: no technical control; masking helpers T/test_strategies_import.py:129, :580 |
| DPA 8.4 | No personal data in code or repo; logs masked | a | T/test_strategies_import.py:129, :580; E/reconcile_accounts.py:37 |
| DPA 8.4 | Working lists deleted from the mailbox within 7 days | a | **Weak**: manual |
| DPA 8.4 | Rehearsal imports only in the Client's database | b | Client's Cloudflare account and D1 |
| DPA 8.5 | Two-factor, least privilege, password manager | a | handover/ACCOUNTS.md:51. **Weak**: manual |
| DPA 8.6 | HTTPS, emailed sign-in link, Access-protected console, daily backups | b | Client accounts. T/platform/accounts.test.mjs:88; T/platform/auth.test.mjs:49; T/ops/test_backup_acceptance.py:89 |
| DPA 8.6 | Restore tested before switch-over and each quarter | a (as worded) | **Weak / conflict**: needs R2 on the Client's account (RB:102-104, not done; no live drill yet, RB:118-119). Unconditional in the DPA |
| DPA 9 | Breach notice within 48 hours | a | **Weak**: RB section 8 covers outages, not breach notice |
| DPA 10 | Delete within 30 days and confirm in writing | a | **Weak**: manual |
| DPA 11.2 | No other transfer outside the UK/EEA without instruction | a | Abstention; Schedules 1-2 |

Counts: Services Agreement a 6, b 14, c 8; DPA a 19, b 3, c 1; total a 25, b 17, c 9.
