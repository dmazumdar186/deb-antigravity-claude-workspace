# GreenJobs: open continuity layers (28 Dec 2026)

Next to `docs/continuity/greenjobs.json`. The register holds what exists and its evidence; this file holds what is
still open. Costs marked "est." are not quotes. `GJ` = `execution/gtm_client_workflows/greenjobs_redesign`.

## 1. Layers to build or switch on

| # | Layer (register entry) | How | Failure domain | Cost per month | Effort | Needs |
|---|---|---|---|---|---|---|
| 1 | Second copy of the export (`data_store.backups[1]`, `member_signin.backups[1]`) | `ops/d1_backup.py` already copies to S3 once the approval is recorded | aws-s3 | est. under USD 1 | 1 h, then a restore drill from that copy | GreenJobs' AWS account, bucket and key; the recorded approval for AWS as sub-processor |
| 2 | Read-only mirror redeployed (`public_boards.backups[1]`, `data_store.fallbacks[0]` and `[1]`; also puts the apply-by-email links live) | Drill A | vercel | 0 on the current project (confirm the plan allows commercial use) | 1 h | Operator's go for a public deployment |
| 3 | Maintenance page host (`public_boards.fallbacks[0]`) | `ops/maintenance_page.py --out DIR`, upload the two files to a static host that is neither Cloudflare nor Vercel | second-host | 0 to est. USD 1 | 1 h | Choice of host and an account in GreenJobs' name |
| 4 | DNS repoint (`public_boards.fallbacks[1]`) | Written procedure: point both board names at the mirror or the maintenance page. If Cloudflare itself is down, the name servers change at the registrar | dns-repoint | 0 | 2 h | Registrar logins for both domains; both names added on the target host; a safe window |
| 5 | Second mail provider (`applications.workarounds[0]`, `member_signin.workarounds[1]`) | Second sender in the Worker, chosen by a variable; own sending records | second-mail-provider | est. USD 10 to 15 | 1 to 2 days | **Spend decision**, account, DNS records, sub-processor approval |
| 6 | Sign-in help that does not use Resend (`member_signin.workarounds[0]`) | Send the staff recovery link through provider 5; needs no separate account | second-mail-provider would repeat, so a third route is needed for 2/2 | 0 extra | 0.5 day after 5 | Decision on the third route |
| 7 | Staff access without Cloudflare Access (`staff_console.workarounds[1]`) | The two Access sign-in methods stop together. A separate emergency sign-in in the Worker would be independent | worker sign-in | 0 | 1 to 2 days plus a security review | Decision: a second door is also a second thing to protect |
| 8 | Watchdog on the monitor (`monitoring.backups[1]`) | Schedule `ops/monitor_watchdog.py --send` every 2 h | claude-cloud-watchdog | 0 (uses the existing plan) | 15 min | Operator creates the scheduled task; R2 read access in that session |
| 9 | Daily expiry report (`monitoring.workarounds[1]`) | Schedule `ops/continuity_check.py` daily | claude-cloud | 0 | 15 min | Operator creates the scheduled task. Different provider from 8 would be better: both stop with Claude cloud |
| 10 | Alert by email outside Resend (`monitoring.fallbacks[1]`) | Send the Worker alert through provider 5 | second-mail-provider | 0 extra | 1 h after 5 | Layer 5 |
| 11 | Own GitHub runner (`ci_release.workarounds[0]`) | Register one machine as a runner, used only for private-branch jobs | self-hosted-runner | 0 on an existing machine | 2 h | A machine that stays on. The repository is public: outside pull requests must never reach this runner |

Only layer 5 is `pending_spend`. 1, 3 and 4 wait on accounts or logins, not on money.

## 2. Drills to run (none were run on 28 Dec except the read-only check, `continuity_check.py`)

Files from the export hold personal data: use the `$GJ_RUN_DIR` run folder and remove it afterwards.
Record each drill in the register with its real date and an evidence file.

**A. Mirror from the real export** (`data_store.fallbacks[0]`, `[1]`, `public_boards.backups[1]`)
1. `npx wrangler r2 object get greenjobs-backups/d1/<date>.sql.gz --remote --file "$GJ_RUN_DIR/d1.sql.gz"`, then `gunzip` it.
2. `python3 GJ/ops/d1_dump_to_sqlite.py "$GJ_RUN_DIR/d1.sql" "$GJ_RUN_DIR/d1.sqlite"`
3. `python3 GJ/ops/mirror_deploy.py --sqlite "$GJ_RUN_DIR/d1.sqlite"` (dry run). Pass: exit 0, job counts match the live boards.
4. The same with `--live`. Pass: both boards open in a browser, banner shown, one job per board has the email link.

29 Dec: steps 1 to 3 passed on the export of that day (`data_store.fallbacks[0]`). Step 1 needs `d1_backup.fetch_backup()`: since 18 Dec
a backup is a manifest plus 3 parts, so the single `wrangler r2 object get` finds nothing. Step 4 is open.

**B. Staff lists from the export** (`staff_console.fallbacks[1]`): after A2,
`python3 GJ/ops/staff_exports.py --sqlite "$GJ_RUN_DIR/d1.sqlite" --out "$GJ_RUN_DIR/staff"`. Pass: `jobs_live.csv` matches the console's live count.
29 Dec: first run listed 332 against 330 live (jobs that closed at a time earlier that day). Corrected; the second run passed, 330 of 330
(compared with the public boards, not the console).

**C. Failed delivery retried** (`applications.backups[0]`), staging with a test inbox: make the mail key invalid, apply once,
confirm the delivery row is `failed`, restore the key, wait 2 minutes. Pass: the row is `sent` and one mail arrives, not two.
29 Dec: passed on a local copy of the Worker with a stand-in provider (`ops/drill_application_retry.mjs`). Staging is still worth one run.
2 Jan 2027: not run on staging: the mail key cannot be read back, so it could not be restored (`deliverables/greenjobs_migration_2026-11-06/qa/evidence/drill_staging_2027-01-02.md`).

**D. Token rotation** (`credentials.fallbacks[1]`): `greenjobs_token_rotation_runbook.md`, steps 1 to 7.

**E. Token expiry alert** (`credentials.fallbacks[0]`): create a read-only token that expires within the warning window and run
`ops/go_live_monitor.py` with it and `--send`. Pass: one Telegram alert. Delete the token.

**F. Pages-only boards** (`public_boards.backups[0]`), staging first:
`release.py unroute --env <env> --record <deploy_record.json>`, read the plan, then add `--execute`. Pass: boards and job pages answer
without the Worker. Redeploy to restore the routes. Steps: `deliverables/greenjobs_migration_2026-11-06/ROLLBACK_RUNBOOK.md`.
2 Jan 2027: not run: `unroute` refuses every environment but production, and staging has no zone routes (`deliverables/greenjobs_migration_2026-11-06/qa/evidence/drill_staging_2027-01-02.md`).

**G. Time Travel** (`data_store.workarounds[2]`), staging only: note a bookmark, change one test row,
`npx wrangler d1 time-travel restore <staging db> --bookmark <bookmark>`. Pass: the row is back. It overwrites the whole database.
2 Jan 2027: passed on staging: row back, all 65 table counts equal. The database is called `greenjobs-staging-2` in the account; `greenjobs-staging` is the retired copy (`deliverables/greenjobs_migration_2026-11-06/qa/evidence/drill_staging_2027-01-02.md`).

**H. Applicants forwarded by hand** (`applications.workarounds[1]`), staging: with one failed delivery, staff find it in the console,
download the CV and send it on. Pass: done from the console alone.

**I. Rest:** staff task done by the operator with the console locked (`staff_console.fallbacks[0]`); Access policy rebuilt from
`STAFF_EMAILS` on staging (`staff_console.backups[1]`); an application sent to the site inbox and confirmed by GreenJobs (`applications.fallbacks[1]`).

**Next restore drill:** due by 14 Mar 2027 (90 days after 14 Dec): `python3 GJ/ops/d1_restore_drill.py --live --verify --key d1/<date>.sql.gz`.
