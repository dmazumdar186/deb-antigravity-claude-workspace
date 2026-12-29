# GreenJobs operations runbook

Handover document (promise P19). Written 2026-11-21 from the repository as it stands. Every command below names the
script that runs it and every script exists in the repo. Anything that is not built, not wired or not set up yet says
**not yet done**. No secret values appear here; secrets are named only.

Paths are relative to the repository root. `GJ` = `execution/gtm_client_workflows/greenjobs_redesign`.

## 1. What runs where

| Piece | What it is | Where it runs | Source |
|---|---|---|---|
| Boards (greenjobs.ie, greenjobs.co.uk) | Static pages, built by `GJ/build_site.py` | Cloudflare Pages: `greenjobs-ie`, `greenjobs-uk` (production); `greenjobs-stg-ie`, `greenjobs-stg-uk` (staging) | `deliverables/greenjobs_redesign_2026-09-22/src/` |
| Platform Worker | Job pages, job API, staff console, apply endpoint, review queue, alerts and newsletter | Cloudflare Workers: `greenjobs-platform` (production), `greenjobs-platform-staging` and `greenjobs-platform-staging-uk` (staging) | `GJ/platform_worker/` |
| Database | D1 `greenjobs` (production), `greenjobs-staging` | Cloudflare D1 | `deliverables/greenjobs_migration_2026-11-06/build/d1/` |
| Staff login | Cloudflare Access in front of `/admin*` and `/api/admin/*`, re-verified inside the Worker | Cloudflare Zero Trust | `GJ/platform_worker/src/auth.js` |
| Mail | Resend, dry-run until go-live | Resend account | `GJ/platform_worker/src/mail.js` |
| Pipeline | CI, deploy to staging, gated promote, weekly audit | GitHub Actions | `.github/workflows/greenjobs_{ci,cd_staging,promote,audit}.yml` |
| Ops scripts | Probe, incidents, backup, DNS watcher, metrics, reports | Run from a machine or scheduler (section 3) | `GJ/ops/` |

Full design: `deliverables/greenjobs_migration_2026-11-06/build/ARCHITECTURE.md`. Names and gates:
`GJ/deploy/ENVIRONMENTS.md`. Worker routes and config: `GJ/platform_worker/README.md`.

State today (21 Nov 2026): staging is live on ProdCraft's Cloudflare account (IE board `https://greenjobs-stg-ie.pages.dev/ie/`,
UK board `https://greenjobs-stg-uk.pages.dev/uk/`); the production Cloudflare account does not exist yet, so production
is **not yet done** (see ACCOUNTS.md). Applications and alerts are dry-run: no email is sent anywhere.

Production stores CV files in the Client's R2 storage (`greenjobs-cvs`): Strategies' CV export goes from its secure link straight into R2, and nothing is downloaded before R2 is open (DPA 8.1). Staging attaches CVs to the application email (`CV_STORAGE=attach`) and stores none.

Operator state directory for the ops scripts: `.tmp/greenjobs_ops/` (scratch, never committed; `GJ/ops/common.py`
`STATE_DIR`). On the handover machine, point `--state-dir` at a folder in GreenJobs' own storage.

## 2. Daily, weekly, monthly

What runs on a schedule, and what does not (checked against the code 25 Nov 2026):
- **Uptime:** the production Worker's own cron (`GJ/platform_worker/src/uptime.js`; production `crons = ["* * * * *"]`)
  checks the four `UPTIME_TARGETS` board pages every minute and mails `OPS_ALERT_EMAIL` when one is down (one mail per
  target per UTC hour; live mail only, so the mail itself needs the commit B mail settings). Production
  `wrangler.toml` sets `UPTIME_ENABLED = "1"` and `OPS_ALERT_EMAIL` (the operator's inbox, 28 Nov), so it is ON from the
  switch-day promote (section 2.1). Staging keeps `UPTIME_ENABLED = "0"` and `OPS_ALERT_EMAIL = ""`.
- **Backups:** D1 Time Travel keeps 30 days of point-in-time restore automatically, inside Cloudflare. `d1_backup.py
  --live` is a **manual** export to R2, run before every promote and on demand. No scheduler runs it.
- **`dns_watcher.py` and `metrics.py`:** run **by hand** at the cadence below. No scheduler runs them, and only
  `greenjobs-audit` is scheduled in GitHub (section 12). `uptime_probe.py --live` stays the manual check for mail
  records and the posting checks.

| Cadence | Task | Command | Script |
|---|---|---|---|
| Every minute, automatic (production, from the promote) | Board uptime + alert mail to `OPS_ALERT_EMAIL` (Worker cron) | none (section 2.1) | `GJ/platform_worker/src/uptime.js` |
| Daily, by hand | Mail records and posting checks | `python3 GJ/ops/uptime_probe.py --live [--send]` | `GJ/ops/uptime_probe.py` |
| Every 10 min, by hand | DNS watcher (only while domains are moving) | `python3 GJ/ops/dns_watcher.py [--send]` | `GJ/ops/dns_watcher.py` |
| Automatic | D1 point-in-time restore (Time Travel, 30 days) | none | Cloudflare D1 |
| Before every promote, and on demand, by hand | D1 export to R2 | `python3 GJ/ops/d1_backup.py --live` | `GJ/ops/d1_backup.py` |
| Daily, by hand | Status page and measures | `python3 GJ/ops/metrics.py --inputs DIR` (`--send` refused: operator rule 2026-11-26) | `GJ/ops/metrics.py` |
| Daily, 3-16 Dec 2026 | Acceptance check | `python3 GJ/ops/acceptance_check.py --date YYYY-MM-DD` | `GJ/ops/acceptance_check.py` |
| Weekly (Mon) | Dependency audit (automatic), Keith's weekly email draft (6 lines, with the requests done that week) | `python3 GJ/ops/keith_weekly.py --next-step "TEXT"` | `GJ/ops/keith_weekly.py` |
| As each request is done | Log it for the weekly update: one line. Describe the request, never the member: no names (a First Last pair gets a warning) and no email (refused) | `python3 GJ/ops/keith_weekly.py log "What was done" [--status open]` | `GJ/ops/keith_weekly.py` (log at `~/greenjobs_archive/requests_log.jsonl`) |
| Monthly | Monthly report, compat-date check (automatic in the first week) | `python3 GJ/ops/monthly_report.py --month YYYY-MM --changes FILE` | `GJ/ops/monthly_report.py` |
| Quarterly | Restore drill | `python3 GJ/ops/d1_restore_drill.py --live` | `GJ/ops/d1_restore_drill.py` |

`--send` on every script is off by default: the script writes to an outbox in the state directory. Live sending needs
`RESEND_API_KEY`, `OPS_MAIL_FROM` and the recipient variable (`OPS_ALERT_EMAIL` for the operator; `DIANA_EMAIL` for the
DNS "done" email). Client-facing templates additionally need their sha256 in `GJ/ops/approved_templates.json`, which is
empty today, so no client email can go live yet (`GJ/ops/notify.py`).

### 2.1 Monitoring alerts to the operator (Telegram primary, 26 Nov; Worker alert email second, 28 Nov)

1. Alerts go to the operator from the hourly Claude scheduled task `trig_018DZQWcu9rX7B65ibMGK4u8`
   (`dns_watcher.py --parity` now, `uptime_probe.py --live` from Thu 3 Dec), through `GJ/ops/telegram_alert.py` to his
   own Telegram chat (phone push first, switched 26 Nov because it did not reach him). It alerts only on a confirmed
   failure, plus one daily 'GreenJobs monitor alive' line. Operator confirmed the Telegram sample 26 Nov ~17:10 UTC.
   Second, independent path (28 Nov, guardrail gaps 4/5; go-live audit 1 Dec H2): production `wrangler.toml`
   `[env.production.vars]` sets `UPTIME_ENABLED = "1"`, `OPS_CHECKS_ENABLED = "1"` and `OPS_ALERT_EMAIL` (the operator's
   inbox), so from the switch-day promote the Worker cron mails that inbox on a board outage (checked every minute), on
   failed deliveries / mail caps (hourly at minute 5) and with a daily 08:05 UTC "Worker cron alive" heartbeat, on the
   `OPS_ALERT_MAIL_RESERVE` budget. The Worker holds no Telegram secret; Telegram stays on `ops/go_live_monitor.py`.
   Verified 2 Dec from the built production Worker (wrangler dry-run build: `UPTIME_ENABLED ("1")`, `OPS_ALERT_EMAIL`
   set): `qa/evidence/golive_monitor_alert_live_2026-12-02.md`.
2. Prove the path once: run the task against a deliberately wrong baseline and see the alert arrive. Record it, and each
   daily alive line, in `acceptance_evidence.json`:
   `{"PRE-MON": {"forced_failure_alert": {"at": "<ISO>", "note": "..."}, "alive_alert": {"at": "<ISO>", "note": "..."}}}`.
3. The acceptance check (`acceptance_check.py`, precondition `PRE-MON`) FAILs every day until a forced-failure alert is
   recorded and the last alive alert is at most 26 h old. Known conflict (2 Dec): `acceptance_check.py` PRE-MON also
   FAILs when production sets `OPS_ALERT_EMAIL`, which the configuration above now does on purpose; that rule predates
   the 28 Nov decision and needs a code change (not part of this doc fix).

### 2.2 Fri 27 Nov: dated design screenshots for the sign-off

The Proposal says ProdCraft keeps dated screenshots of the test boards shown for the sign-off.
1. `python3 GJ/ops/design_snapshot.py --date 2026-11-27` captures the two test boards Keith was given
   (https://greenjobs-stg-ie.pages.dev/ie/ and https://greenjobs-stg-uk.pages.dev/uk/; 1440 light, 1440 dark and
   390, full page) with `GJ/ops/capture_boards.mjs`. It saves the PNGs in
   `~/greenjobs_archive/greenjobs_design_signoff_2026-11-27/`. The folder is never inside the repo; the script refuses
   that path.
   `manifest.json` records each board's deployed version. The boards expose no version, so this is the fetch time,
   HTTP status, ETag, Last-Modified, CF-Ray and the sha256 of the page HTML, plus the sha256 of each PNG.
   `build_git_sha` applies only to `--local`. Use `--local` only if the test boards cannot be reached: it captures
   the local build with `GJ/capture_states.mjs`, and only then does the manifest record the build's git sha.
2. It also logs one line to `design_snapshots.jsonl` in the state directory, with the date, folder, PNG count and
   source (test boards or local build).
3. Once GreenJobs' R2 is open, upload the folder:
   `npx wrangler@4 r2 object put greenjobs-archive/design_signoff/2026-11-27/<file> --file <file> --remote`, once
   per file. Until then, keep it in the operator's archive.
4. Do not commit any PNG.

Daily check by a person (10 minutes): open the status page `status/status.html` in the state directory
(written by `metrics.py`); anything red or UNMEASURED is read before anything else. A figure with no input shows
"UNMEASURED", never a pass.

## 3. Post, edit, close, reopen a job (staff console)

Staff open `https://www.greenjobs.ie/admin/` (or the staging IE host's `/admin/`). Cloudflare Access asks for a
login; the email must be on the Access policy and in the Worker's `STAFF_EMAILS`. Code: `GJ/platform_worker/src/routes/console.js`,
`routes/admin.js`.

1. **Post:** choose IE, UK or both in one form; fill title, employer, location, description, closing date, apply mode
   (email: on-site form, or link: the employer's own https URL), salary. Save. The job is public once the Worker reads it
   from D1 (job pages are rendered by the Worker; there is no rebuild). A posted job gets id `{site}:gj:{uuid}`; a retry
   with the same `Idempotency-Key` never duplicates.
2. **Edit:** every field except the employer. A stale edit (someone else saved first) answers 409: reload and redo it.
3. **Close:** the console asks to confirm; the job leaves the board and its page answers 410. Closing twice is harmless.
4. **Reopen:** edit a closed job, set status back to live and a new closing date in the future, Save. A closing date in
   the past is refused ("The closing date has passed").
5. Jobs imported from Strategies (`source='strategies'`) that are edited in the console are overwritten by the next
   import upsert (`platform_worker/README.md` known limits).

Tested by `tests/greenjobs_redesign/platform/e2e_board.test.mjs` (post, edit, close, reopen) and
`deliverables/greenjobs_migration_2026-11-06/build/features/posting_console.feature`.

## 4. Review queue

`/admin/review` (staff only; `GJ/platform_worker/src/routes/` review routes, README "Routes"). Jobs whose sector the
classifier is unsure of arrive here (feed jobs as drafts that go live on approval; Strategies jobs stay live and only
their sector is confirmed).

- Approve: accepts the suggested sectors. Change and approve: pick 1 to 3 sectors from the frozen vocabulary
  (`GJ/platform_worker/src/taxonomy.json`).
- A decided review is final; a closed job never goes live through review.
- The Gaia feed into the board is **off** and was never promised (RECORD P13): `FEED_IMPORT_ENABLED="0"`. The sync
  script `GJ/gaia_feed_sync.py` and `GJ/gaia_d1_sync.py` exist but nothing runs them on a schedule (not yet done).

## 5. Applications

`POST /api/apply` stores the application and mails it to the site inbox (`APPLY_INBOX_IE`, `APPLY_INBOX_UK`) or the
job's own address. Today `DRY_RUN="1"`: stored, not mailed. Going live is an operator decision, one change:
`DRY_RUN="0"`, `LIVE_CONFIRM="send-applications"`, `MAIL_PROVIDER="resend"`, `MAIL_FROM`, the inboxes, secret
`RESEND_API_KEY`, then deploy through the pipeline (section 7). The cron `*/10 * * * *` retries `pending`/`failed`
deliveries from the last 48 hours. `MAIL_DAILY_CAP` is the spend guard; each live send writes an `audit_log` row `mail.send`.
A failed live send with a CV answers 502 `delivery_failed` and the candidate resends.

## 6. Restore from backup

D1 point-in-time restore is D1 Time Travel (automatic, 30 days). `GJ/ops/d1_backup.py --live` is a manual export to
the R2 bucket `greenjobs-backups` (`GJ_BACKUP_BUCKET`), object `d1/<date>.sql`, run before every promote and on
demand; no scheduler runs it. This needs R2 enabled on the production account (**not yet done**; R2 is
not enabled on the staging account either, `deploy/environments.json` `_r2_note`). Before every production promote the
pipeline records a D1 Time Travel bookmark inside Cloudflare; no D1 export runs on the GitHub runner (`GJ/deploy/release.py`).

0. **Before the switch-over (go/no-go item), once the Client's R2 is open:** run `python3 GJ/ops/d1_restore_drill.py --live`
   against the newest backup export. A FAIL is a no-go for the switch. If R2 is not open, the item is marked "waiting on
   the Client's storage" (DPA 8.6) and the quarterly drill starts once it is.
1. **Prove a backup restores (quarterly, safe):** `python3 GJ/ops/d1_restore_drill.py --live` restores the newest
   backup into a scratch database `greenjobs-drill-<date>`, compares row counts, deletes only the scratch database.
   Offline check of a downloaded dump: `python3 GJ/ops/d1_restore_drill.py --sqlite DUMP`.
2. **Undo a bad deploy or bad write, up to 30 days back:** D1 Time Travel. The pipeline records a bookmark at each
   promote; the rollback prints the exact command (`GJ/deploy/release.py`, `wrangler d1 time-travel restore <db> --bookmark <id>`).
   A human runs it; D1 is never restored automatically.
3. **Restore from an R2 dump:** download the object with `wrangler r2 object get greenjobs-backups/d1/<date>.sql`, restore it
   first into a scratch database as in step 1, check it, then apply to production with
   `wrangler d1 execute greenjobs --remote --file=<dump>`. Dumps contain personal data: keep them in GreenJobs' storage only.
4. Tell Keith what was restored and what is lost between the backup and the incident.

The first real restore drill has not been run against production (**not yet done**). Whether the drill has ever run live
anywhere is not recorded in the repo.

## 7. Release, promote, roll back

Nothing reaches production unchecked: CI, then staging with smoke tests, then a manual gated promote of that exact commit.
Details: `GJ/deploy/ENVIRONMENTS.md`, directive "Release pipeline".

1. **Change and test:** open a pull request touching GreenJobs paths. `greenjobs-ci` runs the secret scan, SAST,
   `release.py check-config`, then `bash deliverables/greenjobs_migration_2026-11-06/build/run_tests.sh` and
   `python3 -m pytest tests/greenjobs_redesign/smoke` (`.github/workflows/greenjobs_ci.yml`). Locally run the same.
2. **Staging:** merging to `main` triggers `greenjobs-cd-staging`, which deploys that sha (D1 schema, migrations, public
   seed, Worker, both boards) and runs `GJ/deploy/smoke.py --env staging --mode full --sha <sha>`. It only runs when the
   repository variable `GREENJOBS_STAGING_READY` is `true` (`greenjobs_cd_staging.yml`). By hand: `bash GJ/deploy/stage.sh`
   prints the commands; `GREENJOBS_RELEASE_TARGET=staging bash GJ/deploy/stage.sh --execute` runs them.
3. **Promote:** run the `greenjobs-promote` workflow manually (Actions, "Run workflow") with the full 40-character sha.
   The `production` GitHub environment needs a required reviewer. The sha must be on `main` with a passing staging record.
   It records the previous Worker and Pages versions and a D1 Time Travel bookmark (no D1 export), migrates, deploys, then runs
   `smoke.py --env production --mode read_only`. By hand: `bash GJ/deploy/promote.sh --staging-record <deploy_record.json>`.
   Destructive migrations (DROP, DELETE, RENAME, TRUNCATE) need `--allow-destructive` and a verified backup.
4. **Roll back:** automatic on a failed production smoke (Worker and both Pages projects, then smoke again). By hand:
   `bash GJ/deploy/rollback.sh --record <deploy_record.json>` prints the plan; add `--execute` with
   `GREENJOBS_RELEASE_TARGET=production` to run it. D1 data is restored by a person (section 6, step 2).
5. Placeholders `REPLACE_WITH_STAGING_D1_ID`, `REPLACE_WITH_PRODUCTION_D1_ID` in `platform_worker/wrangler.toml` and
   `environments.json` must be filled before a live run; `--execute` refuses while any `REPLACE_` is present. The
   production D1 id and Pages projects do not exist yet (**not yet done**).
6. Record of every run: `deploy_record.json`, `ledger.jsonl`, `summary.md`, artifact `greenjobs-<env>-ledger-<sha>`.

Domain switch (DNS and mail) is a separate, rehearsed procedure: `deliverables/greenjobs_migration_2026-11-06/build/CUTOVER_RUNBOOK.md`.
It is not yet done; planned switch day is Thu 3 Dec 2026.

## 8. Incident response

Severity 1 is a posting outage; severity 2 is anything else. The Proposal and Agreement sets no uptime figure and no response or change time (sections 02 Maintenance and 05.1): handle incidents as soon as reasonably possible. The probe and incident clock record times for the monthly report only.

1. **Detect:** `uptime_probe.py --live` checks 20 hostnames, MX/SPF against the zone inventory, and per board the posting
   checks (`/admin/` not 5xx or 404, `GET /api/jobs` 200, `OPTIONS /api/apply` 2xx). Each failing core check opens one
   incident in the state directory and, with `--send`, alerts `OPS_ALERT_EMAIL` at once. Probe scheduling: **not yet done**.
2. **Acknowledge:** `python3 GJ/ops/incidents.py list`, then `python3 GJ/ops/incidents.py ack <id>`. The ack records the
   response time that SLA2 is graded on.
3. **Triage:** `GET /api/health` on the board host (release sha, Worker version, D1 reachable). Posting outage: check
   Cloudflare status, then the last deploy in the ledger; if it is the cause, roll back (section 7, step 4).
4. **Mail or DNS drift:** `dns_watcher.py` alerts on MX/SPF change and exits 2. Never edit the inventory to silence it;
   an approved mail change goes in `--baseline`.
5. **Data problem:** section 6.
6. **After:** tell Keith in writing what happened and when it was fixed; put the cause in the monthly report
   (`monthly_report.py --changes FILE`). Uptime and response figures come from the probe log and incidents, so a gap in
   probing shows as UNMEASURED, not as good.

Who is paged: Telegram (`ops/telegram_alert.py`, section 2.1) and `OPS_ALERT_EMAIL` (set in production `wrangler.toml`
to the operator's inbox; empty means no alert mail, which is the staging setting). There is no on-call commitment (section 02 Maintenance of the Proposal and Agreement); ProdCraft's illness is covered by its section 05.4.

## 9. Rotate every secret (by name)

Values live only in GitHub environment secrets, Cloudflare Worker secrets and the operator's password manager. Never in
the repo, logs or chat. Names and users are from `GJ/deploy/ENVIRONMENTS.md` and `platform_worker/wrangler.toml`.

| Secret | Held in | Rotate by |
|---|---|---|
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | GitHub environment `staging` | Create a new API token in Cloudflare (Workers Scripts Edit, D1 Edit, Pages Edit, R2 Edit), replace the secret, delete the old token |
| `GREENJOBS_PROD_CLOUDFLARE_API_TOKEN`, `GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID` | GitHub environment `production` | Same, on the GreenJobs account |
| `GREENJOBS_SMOKE_ACCESS_CLIENT_ID`, `GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET` | `staging` | Create a new Access service token; update both secrets and `ACCESS_SERVICE_TOKEN_IDS` in `wrangler.toml` `[env.staging.vars]`; deploy; delete the old token |
| `GREENJOBS_PROD_ACCESS_CLIENT_ID`, `GREENJOBS_PROD_ACCESS_CLIENT_SECRET` | `production` (optional) | Same, only if the hidden canary is used |
| `BUILD_TOKEN` (Worker secret) and `GREENJOBS_STAGING_BUILD_TOKEN` / `GREENJOBS_PROD_BUILD_TOKEN` (GitHub) | Worker and GitHub | Generate a long random value; `cd GJ/platform_worker && npx wrangler secret put BUILD_TOKEN --env production` (or `staging`); set the same value in the GitHub secret. Production: while `GREENJOBS_PROD_BUILD_TOKEN` is unset, every promote replaces the Worker's value with a fresh random one (H14) |
| `RESEND_API_KEY` | Worker secret (and the ops machine environment) | New key in Resend; `npx wrangler secret put RESEND_API_KEY --env production`; revoke the old key |
| `LIST_MAIL_SIGNING_KEY` | Worker secret | `npx wrangler secret put LIST_MAIL_SIGNING_KEY --env production` (32+ characters). Rotating it invalidates outstanding confirm and unsubscribe links |
| Strategies export login | Not stored in the repo | Reset by Strategies after the final export (`GJ/strategies_export_bot.py` directive) |

After any rotation: run `python3 GJ/deploy/release.py scan-secrets <changed files>` (it fails on a committed secret), then a staging
smoke. Staging secrets that are not yet in a GreenJobs-owned account are rotated again at handover (ACCOUNTS.md).

## 10. Add or remove a staff user

Two places must agree, or the user is locked out (fail closed):

1. Cloudflare Zero Trust, Access, the self-hosted application covering `/admin*` and `/api/admin/*` on both domains:
   add the email to the allow policy.
2. `STAFF_EMAILS` (comma list) in the Worker vars, `GJ/platform_worker/wrangler.toml`, `[env.production.vars]` (and
   staging); then deploy through the pipeline (section 7). Remove a user from both.

Employer logins and self-posting (CHM Recruit, Mattinson and every other employer account) are ON at the switch
(`EMPLOYER_POSTING_ENABLED="1"` in staging and production; operator ruling 2026-11-21, commit fa37ec2a; checklist P11 PASS). The grant statement is
in `platform_worker/README.md` "Feed import, review queue, employer posting". Production `STAFF_EMAILS`, `ACCESS_AUD`
and `ACCESS_TEAM_DOMAIN` are empty in `wrangler.toml` today: **not yet done** (needs the production Access application).

### Add a colleague to a recruiter account

No database insert by hand. The procedure:

1. The recruiter's main contact (the address on the Recruiters row) emails GreenJobs asking for the colleague's
   address to be added. Staff reply only to that main-contact address; a request from the colleague alone is refused.
   The email's reference is the ticket.
2. Staff open `/admin/accounts` (Access, staff only), section "Add a colleague to a recruiter account": recruiter
   (ClientPK, or `ie:strat:ClientPK` / `uk:strat:ClientPK` on that site's domain), colleague email, ticket.
3. Submit once without "Apply": a preview (`would_add`, nothing written). Check the employer id is the right firm.
4. Tick "Apply" (and "Email the colleague the normal sign-in link" if the main contact asked) and submit again.
   The colleague signs in at `/{site}/account/` with that address and reaches `/employer/` for that firm only.

Rules the console enforces (`POST /api/admin/accounts/add-colleague`, `platform_worker/src/accounts/admin.js`): staff
only, never a service token; a re-run changes nothing (`exists`); an address that belongs to another account (a
candidate, another firm, a deleted account) is refused (`email_in_use`), and a login staff disabled is not re-enabled
(`login_disabled`); the colleague's access ends with the firm's contract (the latest end date of its active logins);
one audit row `account.colleague_add` (staff email, firm, ticket; never the address). Removing a colleague is unchanged:
set that `employer_accounts` row to `disabled`.

## 11. Reports

| Report | Command | Notes |
|---|---|---|
| Status page and measures (SLA, M1-M11, backup age, drill) | `python3 GJ/ops/metrics.py --inputs DIR` | Writes `status.json`, `status.html`, `measures_ie.json`, `measures_uk.json` in the state directory. Missing inputs show UNMEASURED |
| Keith's weekly email (6 lines; last: requests done this week, from `keith_weekly.py log`) | `python3 GJ/ops/keith_weekly.py --next-step "TEXT" [--out FILE]` | Renders text only; never sends. Outward text goes through the redteam gate first |
| Monthly report | `python3 GJ/ops/monthly_report.py --month YYYY-MM --changes FILE [--out FILE]` | Same rule; traffic from `traffic_<month>.json` in the inputs |
| Acceptance, 10 working days | `python3 GJ/ops/acceptance_check.py --date YYYY-MM-DD` | Evidence is the operator's dated `acceptance_evidence.json`; list `GJ/ops/acceptance_list.json` is reconciled item by item with the switch-over items in section 02 of the Proposal and Agreement (engineer, pending merge) |
| Redirect coverage | `python3 GJ/ops/redirects.py build [--live-ids FILE]`, then `python3 GJ/ops/redirects.py crawl --live` | 1,206 old URLs mapped; `crawl --live` measures the real result after the switch |
| Test register | `python3 GJ/ops/test_register.py --run --out deliverables/greenjobs_migration_2026-11-06/handover/TEST_REGISTER.md` | Regenerates TEST_REGISTER.md |
| Release ledger | CI artifact `greenjobs-<env>-ledger-<sha>` | One per deploy |

## 12. Dependency updates and the weekly audit

Inventory and owners: `GJ/deploy/DEPENDENCIES.md`.

- `.github/dependabot.yml`: weekly Monday PRs for npm (`platform_worker`), pip (`requirements-greenjobs.txt`) and
  GitHub Actions. Each PR runs `greenjobs-ci`; after merge, staging deploys and smoke tests; production moves only by the
  manual promote (section 7).
- `greenjobs-audit` (`.github/workflows/greenjobs_audit.yml`, Monday 06:17 UTC and on demand): `npm audit` and `pip-audit`;
  a HIGH/CRITICAL npm finding or any pip advisory fails the job and opens or updates the one issue labelled
  `greenjobs-audit`. That issue is the alert channel: someone must be watching the repository's notifications
  (not yet done for GreenJobs-owned notification settings).
- First week of each month the same workflow runs `GJ/deploy/compat_check.py`; a `compatibility_date` older than 90 days
  fails the job. Bump it in `platform_worker/wrangler.toml` as a normal change.
- Update steps: review the PR, check CI is green, merge, check the staging smoke passed, then promote.

## 13. Not yet done (summary, verified against the repo on 2026-11-21)

- Production Cloudflare account, zones, Pages projects, Worker, D1, Access application, Resend domain: not created.
- Production `wrangler.toml` ids and Access values (`REPLACE_WITH_PRODUCTION_D1_ID`, empty `ACCESS_*`, `STAFF_EMAILS`).
- Monitoring switch-on (section 2.1). `dns_watcher.py`, `metrics.py`, `acceptance_check.py` and the `d1_backup.py`
  export are run by hand; backups between exports are D1 Time Travel.
- R2 on the production account (backup exports and CVs need it); first live backup export and restore drill.
- Live email (`DRY_RUN` is `"1"` everywhere); approved client email templates (`approved_templates.json` empty).
- Domain switch and the cutover rehearsal; the eight network-domain forwards (included once at the switch-over, Proposal and Agreement section 02, Network domains).
- Move of the repository to a GreenJobs-owned private repository (SOURCE.md).
- Named on-call after handover. (Acceptance list to match the switch-over items in section 02 of the Proposal and Agreement, engineer pending merge; earlier version: `GJ/ops/acceptance_list.json`, test `test_acceptance_list_matches_schedule_1_item_by_item`.)

## 14. DPA duties (the Processor's manual duties under the data processing agreement)

Evidence for the DPA duties that no code enforces. Each step is done by the Processor (Debanjan Mazumdar) and logged as
one line in `.claude/notes/` as `[gj-dpa] <step>: <date>, <counts only>`: never a name, address or file name of a member.

### 14.1 Mailbox and working-list deletion (DPA 8.2, 8.4, Schedule 3)

Run **at the end of every script run**, **the day after any interrupted run**, **every Friday**, and **on each deadline day**: on receiving a forwarded email that
holds member data, or a sign-in help or other request a member sends directly, set a reminder for the second working day after receipt; on sending a working list, set a reminder
for the seventh day after sending. Run the checklist when each reminder fires.

1. Mailbox debanjan@prodcraft.fyi, Inbox and All Mail: find every email forwarded by GreenJobs that holds member data, and every sign-in help or other request a member sent directly
   (CSV, CV, application or member details). Delete each one received 2 or more working days ago.
2. Sent: find every working list sent to GreenJobs staff. Delete each one sent 7 or more days ago. Also find every reply
   sent to a member's direct email; delete each one 2 or more working days after the member's email was received.
3. Bin: select the emails deleted in steps 1 and 2 and choose "Delete forever". The bin must hold none of them.
4. Machine running the scripts (only the Processor's own computer, or the Controller's Cloudflare account): no folder
   named `gj_export_*` or `gj_run_*`, or file named `.strat_import_*`, is left in the system temp folder; no Strategies CSV or CV
   file is in Downloads or the desktop. Delete any found, including from the computer's bin.
5. Log the line: counts deleted per step, and "none left".

### 14.2 Personal data breach: notice within 48 hours (DPA 9)

1. **Hour 0:** write down the time you became aware. Stop the leak: revoke the exposed key or login (section 9),
   remove access, pause list mail if mail is involved.
2. **By hour 24:** collect what is known: what happened, which data types (DPA clause 4), approximate number of people
   and records, likely consequences, what was done.
3. **By hour 48 at the latest (sooner if known sooner):** send the notice below to Keith Molony, keith@gaiatalent.com,
   with what is known; do not wait for the full picture.
4. **After:** send an update each time more is learned, and a closing note. Log each send. The Processor never
   notifies a regulator or members itself; that is the Controller's decision.

Notice template (plain text, no member data in it):

    Subject: GreenJobs: personal data breach notice (DPA clause 9)
    Keith,
    I became aware of a personal data breach at [time, date].
    1. What happened: [one or two lines].
    2. Data affected: [types, from DPA clause 4].
    3. Approximate numbers: [people] people, [records] records.
    4. Likely consequences: [one line].
    5. What I have done: [containment steps].
    6. What I recommend you decide: [for example, whether to notify the regulator within your 72 hours].
    I will update you by [time].

### 14.3 End of services: delete or return (DPA 6.7, 10)

1. If the Controller asks, return any copy still held (into its own storage) before deleting it; the live data is
   already in the Controller's accounts.
2. Ask the Controller to remove the Processor's access: Cloudflare member, Cloudflare Access `STAFF_EMAILS`, Resend,
   any other email provider, GitHub organisation, GA4 and Search Console.
3. Revoke the Processor's own API tokens and delete the GreenJobs entries in the password manager.
4. Run 14.1 in full, with no age limit: every GreenJobs email with member data and every working list is deleted and
   removed from the bin.
5. Within 30 days of the end, send this confirmation and log it:

    Subject: GreenJobs: deletion confirmed (DPA clause 10)
    Keith,
    The services ended on [date]. My access to GreenJobs' accounts has been removed, and I have deleted every copy of
    GreenJobs' personal data I held, including emails and their bin copies. I hold none.

### 14.4 Two-factor sign-in on every account (DPA 8.5; ACCOUNTS.md)

Checked at set-up and on the first Friday of each month (tick and log):

| Account (ACCOUNTS.md row) | Whose two-factor | Check |
|---|---|---|
| Cloudflare production account (1-6) | Controller turns it on; Processor's own Cloudflare login has it on | Profile, Authentication |
| Cloudflare staging account (11) | Processor | Profile, Authentication |
| Resend (7) | Controller's owner login; Processor's member login | Account settings, Security |
| GA4 and Search Console (8) | The Processor's Google login | Google account, Security, 2-Step Verification |
| Domain registrars and DNS hosts (9) | Controller (Processor holds no login) | Asked in the domain guides |
| GitHub (10) | Processor's GitHub login; organisation requires it | Settings, Password and authentication |
| Mailbox debanjan@prodcraft.fyi (DPA Schedule 2) | Processor | Google account, Security, 2-Step Verification |
| Strategies admin login (outgoing) | Strategies' own sign-in codes go to the mailbox above | Reset after the final export |

### 14.5 AI tools (DPA 8.3)

AI tools see counts and masked identifiers only (for example `j***@e***.com`), never member records, CV files, CSV
rows or forwarded member emails. Scripts print counts and masked identifiers (`si.mask_email`); paste only that output
into an AI tool. If member data reaches an AI tool, treat it as a breach and follow 14.2.

### 14.6 Following instructions (DPA 6.1)

1. Instructions come only from this agreement pair and from emails by Keith Molony or a person he has named in writing.
   Keep the naming email in the folder `GreenJobs/DPA/instructions` of the Processor's mailbox (labels, no member data).
2. Before acting on a new instruction that changes what is done with member data (a new export, a transfer, a deletion,
   a new provider), check it against DPA clauses 3, 8 and 11. If it falls outside them, or might break data-protection
   law, reply the same working day: "I think this instruction may not be allowed under data-protection law because
   [reason]; please confirm or change it." Do nothing with the data until he answers.
3. If a law requires processing without an instruction, tell Keith first unless the law forbids it. Log the line.

### 14.7 Confidentiality undertaking (DPA 6.2)

1. Today only Debanjan Mazumdar processes the data. His undertaking is the signed DPA itself.
2. Before anyone else gets access: they sign a one-page confidentiality undertaking (keep member data confidential, use
   it only for the DPA's purposes, delete it when their work ends), the new-sub-processor step in 14.8 is done if they
   are a business, and a copy goes to Keith. No access is given before both.

### 14.8 Sub-processor change notice (DPA 6.4)

1. Before adding or changing a sub-processor, email Keith at least 10 days ahead: who, what data, where, why, and
   their data processing terms (link). Subject: "GreenJobs: new sub-processor notice (DPA 6.4)".
2. Wait the 10 days. If Keith objects on reasonable grounds, do not add it; propose another way. If no solution is
   agreed, either party may end the services under DPA 6.4 (or on 30 days' notice, Proposal and Agreement section 04).
3. Update DPA Schedule 2 in the next signed version, and the copy kept with the agreements.

### 14.9 Data-subject requests (DPA 6.5)

1. A request that reaches the Processor (access, correction, deletion, restriction, portability, objection) is passed
   to Keith within 2 working days: forward the request, without answering the person. Set a reminder on receipt.
2. Do not reply to the person except: "I have passed your request to GreenJobs, who will reply."
3. When Keith instructs, help: find the records in D1 (staff console or a read query), export, correct or delete as
   instructed, and confirm to Keith what was done. Log counts only.

### 14.10 Compliance pack for information and audits (DPA 6.8)

Keep, and update when anything changes, a folder `GreenJobs/DPA/compliance` (no member data) with:
1. The signed DPA and Proposal and Agreement.
2. This runbook's section 14 and the `[gj-dpa]` log lines (counts only).
3. The two-factor checklist from 14.4, dated.
4. The current sub-processor list (DPA Schedule 2) and each 14.8 notice.
5. The latest restore-drill result and backup-export dates.
On a written questionnaire, answer from this folder within 10 working days. An inspection follows DPA 6.8 (30 days'
notice, at most once a year unless a breach or a regulator requires it).

### 14.11 Google Analytics move (DPA Schedule 1)

At account set-up, the GA4 property for each board is moved to, or created under, the Client's own Google account
(Admin, Account settings: transfer the property, or create it there). The Processor keeps at most user access granted
by the Client, never ownership. Log the date. The GA4 measurement IDs the boards use are configured in
`deliverables/greenjobs_redesign_2026-09-22/src/analytics.json` (lines 4-5), and the allowed GA4 hosts in `GA4_CSP`
(`GJ/platform_worker/src/security_headers.js:15`); after the move, check both still match the Client's property.

## 15. Member data in the scripts (DPA guards, `GJ/dpa_guard.py`)

- **Where member data may be written.** Strategies CSVs, CV files, account exports and the SQL built from them go only
  to the Controller's R2/D1 or to one temporary run folder (`<system temp>/gj_run_*`, mode 0700). The scripts refuse
  (exit 2) any other local path for both inputs and outputs, such as the repo, `.tmp/`, Downloads or a fixed folder.
  `strategies_export_bot.py --live` needs `--r2`, refuses `--out`, and saves its CSVs straight to R2. Without
  `--live` it only plans and writes nothing. To import, open one run folder
  (`python3 GJ/dpa_guard.py run -- bash`), fetch the CSVs from R2 into `$GJ_RUN_DIR`, and run the importers there.
  See `build/CUTOVER_RUNBOOK.md`, T-1.
- **Deletion.** The run folder is deleted when the run ends, including a failed run, an exception, Ctrl-C or SIGTERM.
  Each run adds one line to `.tmp/gj_deletion_log.jsonl` with the run id, time, file count, bytes and `deleted`. The
  line holds no personal data.
- **Output.** Printed lines, logs and reports show counts and masked emails only (`a***@d***.ie`).

### Signed-DPA marker (live export)

`strategies_export_bot.py --live` refuses with exit 2, before any network call, until
`.tmp/greenjobs_dpa_signed.json` exists and holds `{"signed_on": "YYYY-MM-DD", "signed_by": "<role>"}`. Use a role
such as "Controller director", never a name or an email. Write the file only after both parties have signed (DPA
1.4). Offline plans do not need it.

## 16. Access help after the switch-over (Proposal and Agreement, section 02, item 9)

For the 10 working days after the switch-over, on each working day:
1. Read the sign-in help and other requests that reached debanjan@prodcraft.fyi, the inbox GreenJobs named, and Rashieda's forwards.
2. Member or advertiser cannot sign in: in the staff console, check the account exists for that address; if it does, ask them to request a new sign-in link from the sign-in page. If the address on the account no longer works, change it only after the member confirms from the old address or GreenJobs staff confirm who they are; prefer confirmation by GreenJobs staff when the old address no longer works. Route: `POST /api/admin/accounts/recover` with `kind` `email` and `new_email` (staff console, `GJ/platform_worker/src/accounts/admin.js:4`); it sends a sign-in link to the new address. Authority: the Controller's standing instruction in DPA clause 8.2 (sign-in help, including changing an account's sign-in address). Any other correction, deletion or access request about a member's data goes to Keith under section 14.9.
3. Extra colleague on a recruiter account: section 10, "Add a colleague", once the main contact confirms by email.
4. Staff cannot reach the console: check `STAFF_EMAILS` and the Cloudflare Access policy.
5. Reply to each request the same working day where possible, and log counts only (`[gj-access] <date>: n answered, n open`). Record the day's line as the evidence for acceptance item A16.
6. Sign-in help or another request a member sends directly to debanjan@prodcraft.fyi is handled the same way as one GreenJobs forwards. A request about the member's data (access, correction, deletion), other than a sign-in address change under step 2, is first passed on to Keith under section 14.9 (DPA 6.5). The member's email and ProdCraft's reply are deleted from the mailbox, Sent folder and bin within 2 working days of receipt (section 14.1; DPA 8.2, Schedule 2 row 3).

## 17. The 11 change-document inputs (Proposal and Agreement, section 02, "Changes and support")

The 11 open inputs from GreenJobs' change document of 28 September 2026 (for example testimonials, logo permissions,
figures, or a decision listed in the costing brief) go in within one working day of arriving complete.
1. On receipt, check the input is complete. If it needs a decision or more information from GreenJobs, reply within
   one working day saying what is missing; the working day starts again when the missing part arrives.
2. Set a reminder for the next working day.
3. Apply the input to the build (content or configuration), run the suite, deploy to staging, check the page, then
   promote as in section 7. Use the fallback of section 7 if the promote fails.
4. Log it the same day: `python3 GJ/ops/keith_weekly.py log "Change-document input applied: <item>"` (no personal
   data; an email address is refused). It appears in that week's update to Keith.

Inputs arriving Wed 2 or Thu 3 Dec: apply them after the switch steps on Thu 3 Dec, and tell the sender that day.
