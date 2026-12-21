# GreenJobs DNS and mail cut-over runbook

Written 2026-11-07. Internal. Applies to greenjobs.ie and greenjobs.co.uk (apex and www, plus any subdomain found
in the inventory). Times are Irish / UK time (GMT in December, same as UTC).

Hard facts: Strategies' contract ends Sun 6 Dec 2026, but it gives **no access after Thu 3 Dec** (the old sites switch
off Sun 6 Dec per Paul, 30 Nov). **Hard stop 14:00 UTC** (self-imposed; panel F06, 2 Dec: no certificate-expiry time is
backed by stored evidence, so none is used): the switch is complete by 14:00 UTC and there is no rollback to
Strategies (§4 is fix-forward). Changing DNS cuts access to the old sites, so the final export runs **before** DNS
moves. Status 28 Nov: both zones and every record are in GreenJobs' Cloudflare account (path A, nameservers moved). DNS is not managed by Strategies; who holds it is the answer to Q2. Mailbox host
is the answer to Q3.

Command convention: lines marked **[READ-ONLY]** only query. Lines marked **[OPERATOR CHANGE]** change live
state; only the operator runs them, and only after the step above passes. `D` is the domain under test
(`greenjobs.ie` or `greenjobs.co.uk`); run every check for both.

DNS lookups (1 Dec: `dig` is not installed in the cloud containers): every lookup uses DNS-over-HTTPS with `curl` +
`jq`. Define once per shell (also in the §2 shell block); `doh` asks Cloudflare (1.1.1.1), `doh8` asks Google (8.8.8.8):

```
doh()  { curl -fsS -H 'accept: application/dns-json' "https://cloudflare-dns.com/dns-query?name=$2&type=$1" | jq -r '.Answer[]?.data'; }
doh8() { curl -fsS "https://dns.google/resolve?name=$2&type=$1" | jq -r '.Answer[]?.data'; }
```

`doh MX D` = `dig +short MX D @1.1.1.1`. Tested 1 Dec from a cloud session: `doh MX greenjobs.ie` printed
`10 filter1.webhostingireland.ie.` and `20 filter2.webhostingireland.ie.`; `doh8 MX greenjobs.co.uk` printed
`0 mail.greenjobs.co.uk.`. Like `dig +short`, a name behind a CNAME also prints the CNAME target line.

## 0. Two paths (decided by the answer to Q2)

| | Path A: nameservers move to Cloudflare (preferred) | Path B: nameservers stay at the current DNS host |
|---|---|---|
| Zone | Added to GreenJobs' Cloudflare account; every record recreated there before the NS change | Records edited at the current host |
| Web records | Pages custom domains on apex and www; Worker routes on the same hosts | `www` CNAME to the Pages project `*.pages.dev`; apex by ALIAS/ANAME/flattening if the host supports it, otherwise apex forwards to www at the host |
| Worker | Routes on the board hosts (`/api/*`, `/admin/*`) | Reached through the Pages project (service binding) or its `workers.dev` host with `ALLOWED_ORIGINS`; decide at build |
| Access | Self-hosted app on `D/admin*` | Confirm Access covers the hostname actually used for `/admin/` |
| Rollback | None to Strategies after 3 Dec: fix forward (§4) | None to Strategies after 3 Dec: fix forward (§4) |
| Extra risk | NS change itself (registrar step, propagation) | Depends on the host's UI and TTL limits |

In path A the nameserver change happens at T-3 (Mon 30 Nov) with **every record still pointing at Strategies
and the current mail host**. Only the web records change on switch day. This splits the two risks.

## 1. Before switch day

### T-7, Thu 26 Nov

- [ ] Export the current zone file for both domains from the DNS host and store it in GreenJobs' storage
      (not git). Owner: DNS holder (Q2) with us. If the host has no export, screenshot every record page.
- [ ] Inventory every record into a table (type, name, value, TTL): A, AAAA, CNAME, MX, TXT (SPF, DKIM, DMARC,
      Google / Microsoft / other verification), CAA, SRV, and every subdomain. Cross-check with: **[READ-ONLY]**
      ```
      for t in A AAAA CNAME MX TXT CAA NS SOA; do echo "== $t"; doh $t D; doh $t www.D; done
      doh TXT _dmarc.D
      doh TXT google._domainkey.D        # selector names come from the zone export, try each one found
      ```
- [x] Record Strategies' current web values (apex A, www A/CNAME). Kept for reference only: from 3 Dec they are not a
      rollback target (§4).
- [ ] Note the current TTLs. Note who can change records and how fast (phone number for switch day).

### Fri 27 Nov

- [ ] Staging sign-off by Keith on the test address. No sign-off on an item: it moves to phase 2.
- [ ] Dated design screenshots of what Keith signed off: **[READ-ONLY]**
      `python3 execution/gtm_client_workflows/greenjobs_redesign/ops/design_snapshot.py --date 2026-11-27`. This writes
      `~/greenjobs_archive/greenjobs_design_signoff_2026-11-27/` (PNGs + manifest) and one log line. Upload it to
      GreenJobs' R2 once storage is open, else keep it in the operator's archive. Never commit it (RUNBOOK 2.2).
- [ ] Path A: zone created in GreenJobs' Cloudflare account; every inventoried record recreated **exactly**,
      MX / SPF / DKIM / DMARC first. Proxy off (DNS only) on every mail-related and verification record.
- [ ] Diff the Cloudflare zone against the export. **[READ-ONLY]**
      Cloudflare's copy (`$CF`/`$H` from the §2 shell block; `ZID=$(curl -fsS -H "$H" "$CF/zones?name=D" | jq -r '.result[0].id')`)
      `curl -fsS -H "$H" "$CF/zones/$ZID/dns_records?type=MX&per_page=100" | jq -r '.result[] | "\(.name) \(.content)"'`
      vs public `doh MX D` and `doh8 MX D` (repeat per record type; DoH cannot target one nameserver, the zone API can).

### T-3, Mon 30 Nov (path A only)

- [ ] **[OPERATOR CHANGE]** Registrar: set nameservers to the Cloudflare pair for the zone.
- [ ] Verify mail before anything else: **[READ-ONLY]** `doh NS D`, `doh MX D`,
      `doh8 MX D`, `doh TXT D`.
- [ ] Send a real test mail from an outside account to info@D and reply from info@D. Both arrive. Check the
      received headers show SPF and DKIM pass.
- [ ] Web still serves Strategies: `curl -sI https://www.D/` **[READ-ONLY]** shows the old server.

### T-2, Tue 1 Dec (48 h before)

- [x] **[OPERATOR CHANGE]** Lower TTL to 300 s on apex and www web records (both paths). Done: all 4 TTL 300, DNS-only, verified 1 Dec.
- [ ] Do **not** lower or touch MX in the web switch. MX keeps its value and TTL.
- [ ] If Resend sends from the domain (`MAIL_PROVIDER=resend` for applications, and alerts if kept):
      **[OPERATOR CHANGE]** add Resend's DKIM / SPF / return-path records on the dedicated sending subdomain
      **`send.greenjobs.ie` / `send.greenjobs.co.uk`** (UID E3: never `mail.*` or `webmail.*`: `mail.greenjobs.ie`
      and `mail.greenjobs.co.uk` are the existing mail-server hosts, A 185.43.232.13, and `mail.greenjobs.co.uk` is
      the .co.uk MX; ZONE_INVENTORY_2026-11-20). First **[READ-ONLY]** `for t in A AAAA CNAME MX TXT; do doh $t send.D; done` must answer nothing (DoH
      answers `ANY` with NOTIMP, so ask per type).
      Senders: `MAIL_FROM` / `LIST_FROM_IE` / `LIST_FROM_UK` use `@send.greenjobs.ie` / `@send.greenjobs.co.uk`
      (`release.py check-config` refuses any other sender domain). The apex SPF record for the mailboxes, MX and
      the `mail.` / `webmail.` records are not edited. Verify in Resend; send a test to our own inbox.
- [ ] 301 map loaded on staging; spot check 20 old ASP URLs per site (list from the 22 Sep scrape).

- [x] Monitoring (28 Nov): the hourly `ops/go_live_monitor.py --send` and the daily `ops/d1_backup.py --live` (02:23 UTC)
      run as scheduled tasks in the "GreenJobs ops runner" cloud session (Telegram primary; GitHub workflows
      `greenjobs_monitor.yml` / `greenjobs_backup.yml` stay dormant). Production `OPS_ALERT_EMAIL` is set and the Worker
      uptime cron is ON (`UPTIME_ENABLED = "1"`, four board targets); both take effect at the switch-day promote, and the
      alert mail once mail is live (§2 row 7c). `PRE-MON` evidence stays in `acceptance_evidence.json` (RUNBOOK 2.1).

### T-1, Wed 2 Dec

- [ ] **Member data stays in R2 / D1 or one run folder (DPA 8.2, Schedule 3).** Do every T-1 import and reconciliation
      step below inside ONE run folder: `python3 execution/gtm_client_workflows/greenjobs_redesign/dpa_guard.py run --
      bash` opens a shell with `$GJ_RUN_DIR` (a `gj_run_*` folder under the system temp dir, mode 0700). The folder and
      everything in it are deleted when that shell exits, including after an error or Ctrl-C, and one line goes to
      `.tmp/gj_deletion_log.jsonl`. CV files: when Strategies sends its secure CV link, run
      `python3 execution/gtm_client_workflows/greenjobs_redesign/strategies_cv_fetch.py --url <link> --site S --live --r2`
      (straight to R2 `cv_inbox/S/<CandidatePK|email>/`), then pull `cv_inbox/S/` into `$GJ_RUN_DIR/cvs/S/` for `--cv-dir`.
      Fetch the export CSVs from R2 into it
      (`npx wrangler@4 r2 object get greenjobs-archive/strategies_export/<key> --file "$GJ_RUN_DIR/<key>" --remote`).
      The scripts refuse member-data inputs and outputs anywhere else, such as `~/`, Downloads, the repo or `.tmp/`.
      Finish the session the same day.
- [ ] Final delta export from Strategies "Download Reports" (Strategies still reachable), per site, all five
      types. Stored in GreenJobs' storage only.
      **Who and how (verified 1 Dec):** Us, from a cloud session; nothing from the operator or client. Login = the admin
      login Keith emailed on 25 Nov (Gmail thread "Admin login", forwarded to the connected inbox); read it from there at
      run time, pass it only as env `STRATEGIES_USER_*` / `STRATEGIES_PASS_*`, never in a file in the repo, chat or log.
      1 Dec `strategies_export_bot.py --live --discover`: ie and uk both "logged in", no emailed code needed, exit 0.
      Destination `--r2` = env `R2_BUCKET` greenjobs-archive in GreenJobs' account (verified 1 Dec). The same applies
      to the Thu 08:15 cut-off export (row 5).
- [ ] Validator dry-run on the delta (`strategies_import.py ... --report`), then emit SQL into `$GJ_RUN_DIR` and
      **[OPERATOR CHANGE]** apply to production D1. Re-run shows zero new rows (`import_batches`).
- [ ] **Accounts (operator ruling 21 Nov: nobody loses access).** Per site, from the same final export:
      `python3 execution/gtm_client_workflows/greenjobs_redesign/accounts_import.py --site S --registration-csv ...
      --profiles-csv ... --alerts-csv ... --recruiters-csv ... --other-site-recruiters-csv <other site's Recruiters export>
      [--saved-jobs-csv ...] --cv-dir $GJ_RUN_DIR/cvs
      --as-of <today> --emit-sql $GJ_RUN_DIR/sql/S_7_accounts.sql --cv-manifest-out $GJ_RUN_DIR/sql/S_cv_upload.json`
      (inside the run folder; `mkdir -p $GJ_RUN_DIR/cvs/S` first, empty until Strategies sends the CVs), then
      **[OPERATOR CHANGE]** apply it to
      production D1 and upload each CV in the manifest to R2 (`npx wrangler@4 r2 object put greenjobs-cvs/<key>
      --file <path> --content-type <type> --remote`). EVERY account holder is imported (no retention or consent
      filter on their own account); alerts stay consent-gated and pending.
- [ ] **Candidate config 3.1 (Keith, 30 Nov) on the dry run.** Per site, after the accounts SQL, the same commands as
      switch-day row 5 (`--report candidates` and `--report profiles` with `--candidate-config
      $GJ_RUN_DIR/candidate_config.json`, a copy of
      `deliverables/greenjobs_migration_2026-11-06/build/import/candidate_config_2026-11-30.json`: the importer reads
      inputs only from the run folder). Both exit 0; apply after the accounts SQL. Consumer: the consented marketing
      list (newsletter / alerts audience); the list stream goes live at the switch with commit B (operator 1 Dec:
      `LIST_MAIL_PROVIDER = "resend"`, senders on `alerts.*`, `LIST_MAIL_DAILY_CAP = "300"`).
- [ ] Production Worker secrets are set on switch day, right after the first promote (§2 row 3): the Worker does not
      exist before it. Without `ACCOUNT_SIGNING_KEY` sign-in answers 503 (fails closed).
- [ ] **HARD GATE: accounts reconciliation, per site.** Export the CV manifest (staff: `GET /api/admin/accounts/cv-manifest`,
      every page merged into `{"cvs": [...]}`) and production D1 (`npx wrangler@4 d1 export greenjobs --remote
      --output $GJ_RUN_DIR/d1_S.sql`), then **[READ-ONLY]**
      `python3 execution/gtm_client_workflows/greenjobs_redesign/reconcile_accounts.py --site S <the same CSVs> --cv-dir
      $GJ_RUN_DIR/cvs --d1-sqlite $GJ_RUN_DIR/d1_S.sqlite (from `ops/d1_dump_to_sqlite.py $GJ_RUN_DIR/d1_S.sql $GJ_RUN_DIR/d1_S.sqlite`) --cv-manifest $GJ_RUN_DIR/cv_S.json --accept-recovery-reason
      cv_not_in_export --out $GJ_RUN_DIR/recon_S.json`.
      Exit 0 = every holder is `imported`, `deleted-by-holder`, `needs-staff-recovery` WITH a ticket (staff console
      `/admin/accounts`: re-attach to a new verified email, or open a `cv` / `other` ticket), or `needs-staff-recovery`
      whose ONLY reason is `cv_not_in_export` (accepted: the CV files arrive with Strategies' CV drop; `recon_S.json`
      `accepted_recovery.cv_not_in_export` lists the count and ids). **Exit 1 = no go**: fix the import or open the
      tickets, re-run until 0. Only `cv_not_in_export` is accepted by default.
      **[OPERATOR DECISION] holders with no usable email** (30 Nov rehearsal: IE `email_absent` 20, `email_invalid`
      170; UK `email_invalid` 8): they still fail the gate. Either staff open a ticket for each in `/admin/accounts`
      before the switch, or the operator writes the exception and the gate is re-run with `--accept-recovery-reason
      email_absent` and/or `--accept-recovery-reason email_invalid` added. Never added by default.
- [ ] **Jobs + applications (operator ruling 22 Nov: zero data loss).** Migration
      `d1/migrations/0009_job_history_applications.sql` applied to production D1 (**[OPERATOR CHANGE]**, idempotent).
      Per site, from the same final export: `strategies_import.py --site S --report jobs --csv ... --emit-sql
      $GJ_RUN_DIR/sql/S_2_jobs.sql` and `--report applications --csv ... --jobs-csv ... --emit-sql $GJ_RUN_DIR/sql/S_5_apps.sql`
      (EVERY job, live and closed, and EVERY application: no retention cut, no consent filter; every source row is
      also kept verbatim in `strategies_source_rows`). When Strategies' full database export arrives, use it instead:
      first **[READ-ONLY]** `strategies_full_import.py --site S --export $GJ_RUN_DIR/export_S/ --row-counts $GJ_RUN_DIR/counts_S.csv
      --discover` must exit 0 (exit 3 lists every table / column holding data that nothing maps: add the alias to
      `strategies_full_export_mapping.json`, or record an `archive_ok` ruling with the operator's word), then
      `--manifest $GJ_RUN_DIR/manifest_S.csv --files-dir $GJ_RUN_DIR/files_S/ --emit-sql $GJ_RUN_DIR/sql/S_5_full.sql --upload-plan-out
      $GJ_RUN_DIR/sql/S_app_files.json`; **[OPERATOR CHANGE]** apply the SQL (after accounts) and upload each file of the
      plan (`npx wrangler@4 r2 object put greenjobs-cvs/<store_key> --file <local> --content-type <type> --remote`).
- [ ] **HARD GATE: jobs + applications reconciliation, per site** (next to the accounts gate; same D1 export).
      Staff: `GET /api/employer/application-files/manifest` (every page via `?after=<next>`, merged into
      `{"files": [...]}`), then **[READ-ONLY]**
      `python3 execution/gtm_client_workflows/greenjobs_redesign/reconcile_jobs.py --site S --jobs-csv ... --applications-csv ...
      --d1-sqlite $GJ_RUN_DIR/d1_S.sqlite --as-of <the import's as-of> --out $GJ_RUN_DIR/recon_jobs_S.json` (report CSVs), or with the
      full export `--export $GJ_RUN_DIR/export_S/ --row-counts ... --manifest ... --files-dir ... --store-manifest
      $GJ_RUN_DIR/appfiles_S.json`. Exit 0 = every job and application present with the same per-row hash and verbatim
      source row (counts per status match), every answer and history event present, every file's D1 sha256 =
      manifest = download = stored object. **Exit 1 = no go**: a refused row (`rejected:<reason>`, kept verbatim in
      `strategies_source_rows`) or a missing / mismatched file is listed with its id; fix and re-run until 0. Employer
      edits and staff closes since the import are listed as explained, not failures.
- [ ] Switch flags ON in production and staging alike (operator rulings 21/22 Nov; `release.py check-config` refuses
      anything else): `ALERTS_ENABLED`, `NEWSLETTER_ENABLED`, `EMPLOYER_POSTING_ENABLED`, `ACCOUNTS_ENABLED` = `"1"`.
      Employers keep self-posting, with their imported allowances (below). Secrets: §2 row 3.
- [ ] **Mail caps (1 Dec: alerts live at the switch, zero added spend).** One Resend Pro team (50,000 a month shared by
      both streams, overage OFF), two streams on separate domains and keys: production `MAIL_DAILY_CAP = "1300"`
      (transactional: sign-ins < 1,050, applications < 1,250, ops alerts the last 50; `APPLY_MAIL_RESERVE = "200"`,
      `OPS_ALERT_MAIL_RESERVE = "50"`) + `LIST_MAIL_DAILY_CAP = "300"` (alerts + newsletter on `alerts.*`):
      31 x (1,300 + 300) = 49,600 <= 50,000 (`release.py check-config` refuses more). Real volume
      (`qa/evidence/mail_volume_2026-12-01.json`, export 27 Nov): 4,515 applications in 12 months, busiest day 46
      (both boards), 109 alert subscriptions (80 addresses). Commit B turns the list stream on (§2 "Prepared" item 2).
      A day that hits a cap alerts within 2 h (monitor `mail_caps`); raise it by a committed change + promote, with the
      operator's word (spend). Count: `SELECT COUNT(DISTINCT site || email_norm) FROM alert_subscriptions WHERE status =
      'active'`.
- [x] **Resend plan: as stated by the client (operator decision 2 Dec evening; recorded, no further ask).** Diana,
      26 Nov 09:38 ("Re: Admin login"): "Resend done", in answer to the guide step "Choose the **Pro** plan at $20 a month
      (50,000 emails a month)" (`guides/resend_account.md` §2; `outbound_2026-11-25/SOURCES_DIANA_2026-11-26.md`:6).
      Recorded as Pro; the caps above are sized to it. A refused send on the day is handled by the mail kill switch (§4).
- [ ] **Alerts sending domains verified (T-1).** `python3 $GJ/ops/resend_domains.py --with-alerts --live --verify`
      prints `alerts.greenjobs.ie: exists (verified, ...)` and the same for `alerts.greenjobs.co.uk` (DNS added 1 Dec by
      `ops/resend_dns_apply.py --live`). The `RESEND_ALERTS_API_KEY` key itself is created on switch day by
      `ops/resend_worker_keys.py --live --env production --only RESEND_ALERTS_API_KEY` straight into the Worker secret, seconds
      after the DNS flip (§2 row 7c; floor walk 2: not before, see row 3); nobody pastes it.
- [ ] Reconciliation also checks, per holder, every profile field (`profile_fields_missing` and
      `profile_fields_mismatched` must be 0, `profile_hash_mismatch` 0) and, per employer, the entitlements and every
      raw Recruiters column (migration 0007).
- [x] **No freeze (operator rule: no downtime; corrected 1 Dec).** Staff, employers and candidates keep using the old boards
      normally until the DNS flip (row 7). Everything written on Strategies after the 08:15 cut-off export is caught by
      row 9b (catch-up export through Strategies' origin host after the flip). From row 9b on, staff post on the new
      console (`/admin/` on the live boards). The earlier "post on staging" plan was impossible: staging-gj has no Access.
- [ ] Production Pages deploys run inside `release.py promote` (§2 row 2); `robots.txt` allows crawling; sitemap absolute.
- [ ] Commits A and B prepared and staged (§2 "Prepared on Wed 2 Dec").
- [ ] Go/no-go call at 17:00 against §3.

## 2. Switch day, Thu 3 Dec (rewritten 28 Nov: one ordered table, all done by 14:00 UTC)

**Hard stop 14:00 UTC.** Strategies gives no access after 3 Dec and there is **no rollback to Strategies**. Every row below is finished by **14:00 UTC**. A failure is fixed forward (§4). Times
are UTC (= Irish / UK time in December).

**Prepared on Wed 2 Dec (T-1), before 20:00:**

1. Commit **A** = the release candidate on `main`, staged on **staging-gj** (staging in GreenJobs' own account). Floor walk
   2 (1 Dec): the names below were set nowhere; in the §2 shell first:
   ```
   export GREENJOBS_STAGING_ENV=staging-gj GREENJOBS_RELEASE_TARGET=staging-gj
   export GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN="${GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN:-${GREENJOBS_CF_TOKEN:-$GREENJOBS_CF_TOKEN_B}}"
   export GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID="${GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID:-6b0991735e0b119bf486ac8a99291402}"
   ```
   then `bash $GJ/deploy/stage.sh` (dry run: exit 0, every step `[staging-gj]`, ledger `.tmp/greenjobs_release/staging-gj/`;
   verified 1 Dec with these exports, and `release.py`'s execute gates pass with them and refuse without) and
   `bash $GJ/deploy/stage.sh --execute` for a staging smoke pass for A (staging-gj has no Access: smoke mode
   `full_no_access`, so every promote below carries `--accept-no-access-staging`). Copy
   `.tmp/greenjobs_release/staging-gj/deploy_record.json` to `.tmp/greenjobs_release/staging_A.json` (the ledger keeps only
   the last staged record). The ledger is container-local: right after the copy, `python3 $GJ/deploy/release_ledger_r2.py
   push --names staging_A.json --execute` (R2 `greenjobs-backups/release/staging_A.json`, read back by sha256; without
   `--execute` it only prints the `wrangler r2 object put/get --remote` commands).
2. Commit **B** = A + the live-vars flip, ONE committed change to `[env.production.vars]` only:
   `MAIL_PROVIDER = "resend"`, `DRY_RUN = "0"`, `LIVE_CONFIRM = "send-applications"`, plus the client inputs
   `APPLY_INBOX_IE`, `APPLY_INBOX_UK`, `STAFF_EMAILS`, `ACCESS_AUD` and `ACCESS_TEAM_DOMAIN` (the production Access
   application on `www.<zone>/admin*`, created by the operator in GreenJobs' account), plus the list stream (operator
   1 Dec: job alerts and the newsletter go live at the switch, zero added spend; 2 Dec evening: list sending GO at the switch, consented only, operator; key put in row 7): `LIST_MAIL_PROVIDER = "resend"`,
   `LIST_FROM_IE = "GreenJobs <alerts@alerts.greenjobs.ie>"`, `LIST_FROM_UK = "GreenJobs <alerts@alerts.greenjobs.co.uk>"`
   (both domains in GreenJobs' Resend team, DNS added 1 Dec; key `RESEND_ALERTS_API_KEY`, row 3). The caps are already
   in A (`MAIL_DAILY_CAP` 1,300 + `LIST_MAIL_DAILY_CAP` 300: 31 x 1,600 = 49,600 <= Pro 50,000). While
   `ALERTS_ENABLED = "1"`, `check-config --golive` refuses B without both list values. Never a dashboard edit: the next
   promote would silently overwrite it. `python3 $GJ/deploy/release.py check-config --golive` must print
   `production (go-live): ok` (exit 0) on B. Stage B the same way; copy its record to `staging_B.json`. B stays on its
   own branch until row 3b (promoted BEFORE the flip since floor walk 2). `check-config --golive` also refuses B unless `DRY_RUN = "0"` and
   `LIVE_CONFIRM = "send-applications"` (floor walk 1 Dec: a B that left `DRY_RUN = "1"` used to pass and ship dry
   mail). After the copy: `python3 $GJ/deploy/release_ledger_r2.py push --names staging_B.json --execute`.
3. The cut-off pull (Wed 17:00) re-runs `ops/import_rehearsal.py` inside `dpa_guard.py run --` with verdict PASS.
   The marker is container-local, so in that Wednesday session, before the pull (DPA signed by Keith 26 Nov 11:03,
   CLIENT_STEPS `signed_proposal_dpa`; a role, never a name), from the repo root:
   ```
   mkdir -p .tmp && printf '%s\n' '{"signed_on": "2026-11-26", "signed_by": "Controller director"}' > .tmp/greenjobs_dpa_signed.json
   ```
   Verified 1 Dec: `dpa_guard.require_dpa_signed()` accepts it, and `import_rehearsal.py` inside `dpa_guard.py run --` passes
   the DPA gate with it (stops later at the R2 step when R2 env is absent) and refuses (exit 2) without it. The same line opens every Thursday session that
   downloads (rows 5, 9b, 9c): the export bot, `assemble_import_inputs.py --execute` and import_rehearsal refuse without it.
   Its accounts gate now needs reconcile_accounts exit 0 (default `--accept-recovery-reason cv_not_in_export`), so
   the email_absent / email_invalid holders FAIL it until the operator decides (§1 T-1 hard gate); with the
   operator's word, re-run with `--accept-recovery-reason cv_not_in_export --accept-recovery-reason email_absent
   --accept-recovery-reason email_invalid` (naming any reason replaces the default list).

**Shell used by every row** (cloud session or the operator's terminal; values never printed):

```
GJ=execution/gtm_client_workflows/greenjobs_redesign
# Two trees (panel round 2 R01). $MAIN = the release checkout: rows 1, 2, 3b, 8, 8b and any rollback run there after
# `git checkout <A>` / `<B>` (release.py --execute needs HEAD = the sha). $DATA = a worktree of origin/main: rows 5, 6, 9b,
# 9c run there (B3 lacks ops/d1_dump_to_sqlite.py and has an older export config and runbook; read THIS file from $DATA).
# Not the other way round: the repo's redteam hook refuses release.py (even check-config) from any tree other than the
# tracked workspace (tested 2 Dec 23:30 on a .tmp worktree and on one outside the repo). Ledger + build token stay in $MAIN.
MAIN=$(cd "$(git rev-parse --path-format=absolute --git-common-dir)/.." && pwd); DATA=$MAIN/.tmp/gj_data
# cloud sessions carry GREENJOBS_CF_TOKEN (+ backup _B), not GREENJOBS_PROD_*: release.py reads the PROD names
# (environments.json production), so set them from the session token when unset. GreenJobs' account id is not a secret.
export GREENJOBS_PROD_CLOUDFLARE_API_TOKEN="${GREENJOBS_PROD_CLOUDFLARE_API_TOKEN:-${GREENJOBS_CF_TOKEN:-$GREENJOBS_CF_TOKEN_B}}"
export GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID="${GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID:-6b0991735e0b119bf486ac8a99291402}"
[ -n "$GREENJOBS_PROD_CLOUDFLARE_API_TOKEN" ] || echo "STOP: no Cloudflare token in GREENJOBS_PROD_*, GREENJOBS_CF_TOKEN or _B"
export CLOUDFLARE_API_TOKEN="$GREENJOBS_PROD_CLOUDFLARE_API_TOKEN" CLOUDFLARE_ACCOUNT_ID="$GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID"
WR="npx --no-install --prefix=$GJ/platform_worker wrangler"     # pinned copy: run `npm ci` in $GJ/platform_worker once
WCFG="--config $GJ/platform_worker/wrangler.toml --env production"
LEDGER=$MAIN/.tmp/greenjobs_release/production
CF=https://api.cloudflare.com/client/v4; H="Authorization: Bearer $CLOUDFLARE_API_TOKEN"
doh()  { curl -fsS -H 'accept: application/dns-json' "https://cloudflare-dns.com/dns-query?name=$2&type=$1" | jq -r '.Answer[]?.data'; }
doh8() { curl -fsS "https://dns.google/resolve?name=$2&type=$1" | jq -r '.Answer[]?.data'; }
# BUILD_TOKEN (panel F11): the value lives in the cloud environment secret GREENJOBS_PROD_BUILD_TOKEN (same pattern as the
# session's GREENJOBS_STAGING_BUILD_TOKEN; name per deploy/ENVIRONMENTS.md and greenjobs_promote.yml). Row 3 puts it on the
# Worker; the smoke (row 8) and the section 3 item 2 count check read it here. No operator step (operator 2 Dec: we do it):
# unset -> reuse the session file, else generate once and keep it (0600, gitignored .tmp, never printed). Container lost
# after row 3 -> generate a new one and re-put it on the Worker (row 3's put command): builds read it only from the secret.
BT_FILE=$MAIN/.tmp/greenjobs_release/prod_build_token; mkdir -p $MAIN/.tmp/greenjobs_release
[ -n "$GREENJOBS_PROD_BUILD_TOKEN" ] || { [ -s "$BT_FILE" ] || (umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(48), end="")' > "$BT_FILE"); export GREENJOBS_PROD_BUILD_TOKEN="$(cat "$BT_FILE")"; }
export GREENJOBS_SMOKE_BUILD_TOKEN="$GREENJOBS_PROD_BUILD_TOKEN"
# r2keep FILE NAME (panel F05): the production ledger is container-local; copy each file to R2 right after it is written,
# read it back, compare bytes. release_ledger_r2.py push refuses non-staging records, so this uses its put/get commands.
r2keep() { local k=greenjobs-backups/release/$2; $WR r2 object put $k --file $1 --remote && $WR r2 object get $k --file $1.r2 --remote && cmp -s $1 $1.r2 && rm -f $1.r2 && echo "ok: $1 -> r2://$k" || echo "FAIL r2keep $1 (re-run)"; }
# restore after a container loss: $WR r2 object get greenjobs-backups/release/<NAME> --file $LEDGER/<file> --remote
```

**Session setup, 07:00 (before row 1; every new shell or container, idempotent; the shell above first).** `<A>` = `$A`,
`<B>` = `$B` (B3), `$B2` = the fallback (§2 "Fallback").

```
A=7f0e452585a86c6dc13e3657298403b1c3018321; B=1d5fd927858ab7e8a506b694655cadb756431a39; B2=d6cde833643c6ca5a01526eaab9895fcf03a67eb
git -C "$MAIN" fetch -q origin main greenjobs/commit-b3-golive
git -C "$MAIN" worktree add -f "$DATA" origin/main 2>/dev/null || git -C "$DATA" checkout -q --detach origin/main
npm ci --prefix "$MAIN/$GJ/platform_worker" --no-audit --no-fund   # wrangler for $WR in $MAIN (panel R12: absent in a fresh container); node_modules survives git checkout
npm ci --prefix "$DATA/$GJ/platform_worker" --no-audit --no-fund   # the same in $DATA (each tree resolves $WR from its own platform_worker)
mkdir -p "$DATA/.tmp" && printf '%s\n' '{"signed_on": "2026-11-26", "signed_by": "Controller director"}' > "$DATA/.tmp/greenjobs_dpa_signed.json"   # dpa_guard reads <tree>/.tmp
cd "$MAIN"   # release rows; data rows: cd "$DATA", then the shell block above again (it sets LEDGER etc. from $MAIN)
# a `git checkout <A>/<B>` in $MAIN that refuses over local changes (e.g. session hooks' .claude/brain observations): `git stash -u`, then retry
```

Verified 2 Dec ~23:40: `git worktree add` of main + `npm ci` in it (5 s) -> `wrangler 4.166.0`, `ops/d1_dump_to_sqlite.py --help`,
and `dpa_guard.py run --` resolve the DPA marker to `$DATA/.tmp/`; data scripts run from the worktree pass the hook. Dry
`release.py promote --sha $B --staging-record .tmp/greenjobs_release/staging_B3.json --accept-no-access-staging` from the
tracked checkout: exit 0, 33 lines, every wrangler / Pages command printed (the `destructive migration(s) pending: 0001`
GATE line is a dry-run artefact: a dry run lists no applied migrations; `--execute` reads the real list), `record:
$MAIN/.tmp/greenjobs_release/production/deploy_record.json` (`status: planned`; the dry run writes it, row 2 overwrites).

**Ledger copies to R2 (panel F05), each right after the file is written:** row 2: `r2keep $LEDGER/deploy_record.json
prod_row2_deploy_record.json`; row 3b (after promote): `r2keep $LEDGER/deploy_record.json prod_row3b_deploy_record.json`,
then the D1 bookmark before row 5's import: `$WR d1 time-travel info greenjobs $WCFG > $LEDGER/d1_bookmark_pre_row5.txt &&
r2keep $LEDGER/d1_bookmark_pre_row5.txt prod_d1_bookmark_pre_row5.txt`; row 7 (after the chained flip): `r2keep
$LEDGER/dns_flip.log prod_row7_dns_flip.log`; after any rollback / unroute (§4): `r2keep $LEDGER/deploy_record.json
prod_rollback_deploy_record.json`. Each prints `ok: ... -> r2://greenjobs-backups/release/...`; a `FAIL` line: re-run it
before the next row.

**Rows 5 and 6** (in `$DATA`, never in `$MAIN` (R01): one `python3 $GJ/dpa_guard.py run -- bash`, the shell above inside it, the DPA marker present). The
08:15 export (`cutoff`, below) lands in R2 `strategies_export/cutoff_<today>/` as `<site>/<report>/<window>@cutoff.csv`;
`ops/assemble_import_inputs.py` (floor walk 2) turns its manifest into the importer inputs `$GJ_RUN_DIR/<site>_<name>.csv`
(sha256 checked; name map `recruiters candidates->registration profiles jobs applications alerts`; a site/report
missing from the pull is exit 3, never an empty import). CV files, if Strategies has sent them, under
`$GJ_RUN_DIR/cvs/<site>/`. The importers and the reconciles are pure local work and
run in parallel; every `d1 execute` stays serial, in the order shown. Each job's output is in `$R/<name>.log`.

```
R=$GJ_RUN_DIR; D=$(date -u +%F)   # the import's as-of = today (UTC)
P=strategies_export/cutoff_$D; T0=2026-11-27   # T0: the archive's last day; the delta re-pulls from there (upserts)
cp deliverables/greenjobs_migration_2026-11-06/build/import/candidate_config_2026-11-30.json $R/candidate_config.json
mkdir -p $R/cvs/ie $R/cvs/uk
pids=(); names=()
bg() { local n=$1; shift; "$@" > "$R/$n.log" 2>&1 & pids+=($!); names+=("$n"); }
sq() { local n=$1; shift; "$@" > "$R/$n.log" 2>&1 || { echo "FAIL $n exit $? (see $R/$n.log)"; SQBAD=1; }; }  # serial: reconciles (15 GB container, T-1 2 Dec)
waitall() { local bad=${SQBAD:-0} i rc; SQBAD=0; for i in "${!pids[@]}"; do wait "${pids[$i]}" && continue; rc=$?
  echo "FAIL ${names[$i]} exit $rc (see $R/${names[$i]}.log)"; bad=1; done; pids=(); names=(); return $bad; }
acct() { echo --registration-csv $R/$1_registration.csv --profiles-csv $R/$1_profiles.csv --alerts-csv $R/$1_alerts.csv --recruiters-csv $R/$1_recruiters.csv; }

cutoff() {  # 08:15, done before 08:45 ('Members profile' is refused 08:45-17:00 UTC): profiles first, then the rest
okx() { "$@"; local r=$?; [ $r -eq 0 ] || [ $r -eq 4 ]; }  # bot exit 4 = totals unbalanced (a delta never matches the all-time counters); the assembler checks every file
okx python3 $GJ/strategies_export_bot.py --live --sites ie,uk --reports profiles --delta-since $T0 --until $D --pull-id cutoff --accept-no-total --r2 --r2-prefix $P || { echo "cut-off export (profiles) failed"; return 1; }
okx python3 $GJ/strategies_export_bot.py --live --sites ie,uk --reports recruiters,candidates,jobs,applications,alerts --delta-since $T0 --until $D --pull-id cutoff --accept-no-total --r2 --r2-prefix $P || { echo "cut-off export failed"; return 1; }
python3 $GJ/ops/assemble_import_inputs.py --prefix $P --out-dir $R --execute || { echo "cut-off inputs incomplete"; return 1; }; }

row5() {  # functions return instead of exit: an exit would end the dpa_guard shell and delete $R
# generate all SQL in parallel (10 importer runs), stop on any non-zero exit
for S in ie uk; do
  UKJ=(); [ $S = ie ] && UKJ=(--uk-jobs-csv $R/uk_jobs.csv)
  bg ${S}_accounts python3 $GJ/accounts_import.py --site $S $(acct $S) --other-site-recruiters-csv $R/$([ $S = ie ] && echo uk || echo ie)_recruiters.csv --cv-dir $R/cvs --as-of $D --emit-sql $R/${S}_accounts.sql --cv-manifest-out $R/${S}_cv_upload.json
  bg ${S}_candidates python3 $GJ/strategies_import.py --site $S --report candidates --csv $R/${S}_registration.csv --candidate-config $R/candidate_config.json --allow-low-yield --as-of $D --emit-sql $R/${S}_candidates.sql
  bg ${S}_profiles python3 $GJ/strategies_import.py --site $S --report profiles --csv $R/${S}_profiles.csv --candidates-csv $R/${S}_registration.csv --candidate-config $R/candidate_config.json --allow-low-yield --as-of $D --emit-sql $R/${S}_profiles.sql
  bg ${S}_jobs python3 $GJ/strategies_import.py --site $S --report jobs --csv $R/${S}_jobs.csv "${UKJ[@]}" --as-of $D --emit-sql $R/${S}_jobs.sql --max-reject-rate 0.05
  bg ${S}_applications python3 $GJ/strategies_import.py --site $S --report applications --csv $R/${S}_applications.csv --jobs-csv $R/${S}_jobs.csv --as-of $D --emit-sql $R/${S}_applications.sql --max-reject-rate 0.05
done
waitall || { echo "row 5: importer failed, nothing applied"; return 1; }
# apply serially (accounts first, then candidate config 3.1, then jobs, then applications)
for f in ie_accounts uk_accounts ie_candidates uk_candidates ie_profiles uk_profiles ie_jobs uk_jobs ie_applications uk_applications; do
  $WR d1 execute greenjobs --remote --file $R/$f.sql --yes $WCFG || [ ! -f $R/$f.sql ] || { echo "row 5: d1 execute $f failed"; return 1; }  # an importer that kept 0 rows writes no SQL file
done
echo "row 5: done"; }  # then upload each CV in $R/<site>_cv_upload.json to R2 as in §1 T-1 (none until the CVs arrive)

row6() {  # one export, then the 4 reconciles in parallel (>= 16 GB RAM: each loads the dump into SQLite)
$WR d1 export greenjobs --remote --output $R/d1.sql $WCFG || return 1
python3 $GJ/ops/d1_dump_to_sqlite.py $R/d1.sql $R/d1.sqlite || return 1  # T-1 2 Dec: --d1-dump loads the dump in RAM and is killed on a 15 GB container
# $R/cv_<site>.json: the staff CV manifest as in §1 T-1; when no CV file was imported: echo '{"cvs":[]}' > $R/cv_<site>.json
for S in ie uk; do
  UKJ=(); [ $S = ie ] && UKJ=(--uk-jobs-csv $R/uk_jobs.csv)
  sq recon_accounts_$S python3 $GJ/reconcile_accounts.py --site $S $(acct $S) --cv-dir $R/cvs --cv-manifest $R/cv_$S.json --d1-sqlite $R/d1.sqlite --as-of $D --accept-recovery-reason cv_not_in_export --accept-recovery-reason email_absent --accept-recovery-reason email_invalid --out $R/recon_$S.json
  sq recon_jobs_$S python3 $GJ/reconcile_jobs.py --site $S --jobs-csv $R/${S}_jobs.csv --applications-csv $R/${S}_applications.csv "${UKJ[@]}" --d1-sqlite $R/d1.sqlite --as-of $D --max-explained 0 --out $R/recon_jobs_$S.json
done
waitall && echo "row 6: all 4 exit 0" || { echo "row 6: RED: fix forward; the flip goes ahead by 12:30 regardless (approvals item 7)"; return 1; }; }
cutoff && row5 && row6   # with CV files imported: `cutoff && row5`, upload them (§1 T-1), then `row6`
```

**Rows 9b and 9c** (catch-up after the flip; rewritten floor walk 2). What each Strategies report's date window filters
on (REAL_HEADERS_2026-11-19 columns; 27 Nov test: a Jobs window returned only rows created inside it; 0 rows on any
window's last day while the end was exclusive): Jobs `CreateDate`/`LiveDate`, Recruiters `CreateDate`, Members
registration `registerDate`, Members profile `dRegisterDate`, Job Applications `ApplicationDate`; Jobs By Email has no
filter. **No report filters on a change date**, so an edit or close of an OLDER job, recruiter or member made on
Strategies never appears in a dated window. Hence: jobs, recruiters and members registration are pulled over the FULL
range (9b), members profile over the full range after 17:00 (9c: refused 08:45-17:00 UTC), applications since `T0`
(an application's date never moves) and Jobs By Email whole; then `assemble_import_inputs.py --changed-since` hands the
importers only the rows that differ from the latest copy already imported (archive + Wednesday's delta in
`strategies_export/`, then the 08:15 pull), so the post-flip D1 writes stay small (a full re-import would hold D1 for
most of the ~45 min rehearsal, with the boards live). Expected run time, from the 27 Nov full pull's manifest
(per-site download gaps): jobs ~83 min per site (IE 22 yearly windows ~225 s each, 60 MB; UK 88 quarterly windows
~57 s each, 195 MB), recruiters 2-3 min, members registration 3-5 min, applications 2-3 min, profiles IE ~3 min / UK
~6 min. The two sites run in parallel (one admin login each; 27 Nov ran them one after the other in one process):
9b ~90-95 min wall (09:40 -> ~11:15), then import + reconcile ~15-25 min; 9c ~10 min + ~15 min. Each runs in `$DATA` (R01) in ONE NEW
`python3 $GJ/dpa_guard.py run -- bash` with the §2 shell, the DPA marker line (Prepared item 3), the "Rows 5 and 6"
block pasted WITHOUT its last line (definitions only), the Strategies login (Keith's 25 Nov email) as env only,
`$R/cv_<site>.json` as in row 6, and then:

```
D=2026-12-03   # pinned (panel 2 Dec): a Fri 4 Dec re-run must reuse Thursday's prefixes; Strategies access after 3 Dec is NOT confirmed (§2 hard stop)
P=strategies_export/cutoff_$D   # re-pinned AFTER D (panel round 2 R05): the pasted rows 5-6 definitions computed P from today's date
C=strategies_export/catchup_$D
X="python3 $GJ/strategies_export_bot.py --live --via-origin --accept-no-total --until $D --r2"
okx() { "$@"; local r=$?; [ $r -eq 0 ] || [ $r -eq 4 ]; }
pull_site() { local S=$1 JM=12; [ "$1" = uk ] && JM=3   # one chain per site = one login at a time; UK jobs in quarters as 27 Nov
  okx $X --sites $S --reports applications,alerts --delta-since $T0 --r2-prefix $C/${S}_today &&
  okx $X --sites $S --reports recruiters,candidates --since 2005-01-01 --months 12 --r2-prefix $C/${S}_ids &&
  okx $X --sites $S --reports jobs --since 2005-01-01 --months $JM --r2-prefix $C/${S}_jobs; }
CU=(--prefix $C/ie_today --prefix $C/ie_ids --prefix $C/ie_jobs --prefix $C/uk_today --prefix $C/uk_ids --prefix $C/uk_jobs)
BASE=(--changed-since strategies_export --changed-since $P)   # EVERY pull imported so far (archive + Wed delta, 08:15)
applycu() { local f; for f in "$@"; do   # serial, accounts first; an importer that kept 0 rows wrote no file
  [ -f $R/$f.sql ] || { echo "$f: no changed rows"; continue; }
  $WR d1 execute greenjobs --remote --file $R/$f.sql --yes $WCFG || { echo "d1 execute $f failed"; return 1; }; done; }

row9b() {  # after row 7 + 10 min
python3 $GJ/ops/assemble_import_inputs.py --prefix $P --reports profiles --out-dir $R --execute || return 1   # 08:15 profiles for acct
bg pull_ie pull_site ie; bg pull_uk pull_site uk
waitall || { echo "9b: export failed (see $R/pull_*.log); re-run row9b (done windows are skipped)"; return 1; }
python3 $GJ/ops/assemble_import_inputs.py "${CU[@]}" "${BASE[@]}" --reports recruiters,candidates,jobs,applications,alerts --suffix _cu --out-dir $R --execute || return 1
for S in ie uk; do   # --max-reject-rate 0.25: the changed set is small, a few of the ~0.4% too_long rows can tip 0.05; every refused row is kept verbatim and listed
  UKJ=(); [ $S = ie ] && UKJ=(--uk-jobs-csv $R/uk_jobs_cu_full.csv)
  bg cu_${S}_accounts python3 $GJ/accounts_import.py --site $S --registration-csv $R/${S}_registration_cu.csv --profiles-csv $R/${S}_profiles.csv --alerts-csv $R/${S}_alerts_cu.csv --recruiters-csv $R/${S}_recruiters_cu.csv --other-site-recruiters-csv $R/$([ $S = ie ] && echo uk || echo ie)_recruiters_cu_full.csv --cv-dir $R/cvs --as-of $D --emit-sql $R/${S}_accounts_cu.sql --cv-manifest-out $R/${S}_cv_upload_cu.json
  bg cu_${S}_candidates python3 $GJ/strategies_import.py --site $S --report candidates --csv $R/${S}_registration_cu.csv --candidate-config $R/candidate_config.json --allow-low-yield --as-of $D --emit-sql $R/${S}_candidates_cu.sql
  bg cu_${S}_jobs python3 $GJ/strategies_import.py --site $S --report jobs --csv $R/${S}_jobs_cu.csv "${UKJ[@]}" --as-of $D --emit-sql $R/${S}_jobs_cu.sql --max-reject-rate 0.25
  bg cu_${S}_applications python3 $GJ/strategies_import.py --site $S --report applications --csv $R/${S}_applications_cu.csv --jobs-csv $R/${S}_jobs_cu_full.csv --as-of $D --emit-sql $R/${S}_applications_cu.sql --max-reject-rate 0.25
done
waitall || { echo "9b: importer failed, nothing applied"; return 1; }
applycu ie_accounts_cu uk_accounts_cu ie_candidates_cu uk_candidates_cu ie_jobs_cu uk_jobs_cu ie_applications_cu uk_applications_cu || return 1
echo "9b: applied; its export + reconciles run in row9c after 17:00 (panel 2 Dec: a D1 export blocks the live DB, so none on launch morning)"; }

row9b_recon() {  # called from row9c BEFORE its own import, so profiles match the 08:15 file; re-assembles 9b inputs from R2 (deterministic)
python3 $GJ/ops/assemble_import_inputs.py --prefix $P --reports profiles --out-dir $R --execute || return 1
python3 $GJ/ops/assemble_import_inputs.py "${CU[@]}" "${BASE[@]}" --reports recruiters,candidates,jobs,applications,alerts --suffix _cu --out-dir $R --execute || return 1
$WR d1 export greenjobs --remote --output $R/d1.sql $WCFG || return 1
python3 $GJ/ops/d1_dump_to_sqlite.py $R/d1.sql $R/d1.sqlite || return 1  # T-1 2 Dec: --d1-dump loads the dump in RAM and is killed on a 15 GB container
for S in ie uk; do   # against the FULL catch-up files; NO --max-explained: console edits since the flip are legitimate (read the explained list)
  UKJ=(); [ $S = ie ] && UKJ=(--uk-jobs-csv $R/uk_jobs_cu_full.csv)
  sq cu_recon_accounts_$S python3 $GJ/reconcile_accounts.py --site $S --registration-csv $R/${S}_registration_cu_full.csv --profiles-csv $R/${S}_profiles.csv --alerts-csv $R/${S}_alerts_cu.csv --recruiters-csv $R/${S}_recruiters_cu_full.csv --cv-dir $R/cvs --cv-manifest $R/cv_$S.json --d1-sqlite $R/d1.sqlite --as-of $D --accept-recovery-reason cv_not_in_export --accept-recovery-reason email_absent --accept-recovery-reason email_invalid --out $R/recon_cu_$S.json
  sq cu_recon_jobs_$S python3 $GJ/reconcile_jobs.py --site $S --jobs-csv $R/${S}_jobs_cu_full.csv --applications-csv $R/${S}_applications_cu.csv "${UKJ[@]}" --d1-sqlite $R/d1.sqlite --as-of $D --out $R/recon_jobs_cu_$S.json
done
waitall && echo "9b recon: all 4 exit 0; read explained in recon_jobs_cu_*.json" || { echo "9b recon failed: fix, re-run row9c (idempotent)"; return 1; }; }

row9c() {  # after 18:00 UTC Thu (or Fri 4 Dec before 08:45); 17:05 was still refused on 2 Dec: members profile over the full range
row9b_recon || return 1   # 9b's reconciles first, on D1 before 9c's profile import
okx $X --sites ie,uk --reports profiles --since 2005-01-01 --months 12 --r2-prefix $C/profiles || return 1
python3 $GJ/ops/assemble_import_inputs.py --prefix $C/profiles --prefix $C/ie_ids --prefix $C/uk_ids --prefix $C/ie_today --prefix $C/uk_today --reports profiles,candidates,recruiters,alerts --suffix _9c "${BASE[@]}" --changed-since $C/ie_ids --changed-since $C/uk_ids --out-dir $R --execute || return 1
for S in ie uk; do   # registration _9c = the members whose profile changed or who hold an alert (the importers need them side by side)
  bg c9_${S}_accounts python3 $GJ/accounts_import.py --site $S --registration-csv $R/${S}_registration_9c.csv --profiles-csv $R/${S}_profiles_9c.csv --alerts-csv $R/${S}_alerts_9c.csv --recruiters-csv $R/${S}_recruiters_9c.csv --other-site-recruiters-csv $R/$([ $S = ie ] && echo uk || echo ie)_recruiters_9c_full.csv --cv-dir $R/cvs --as-of $D --emit-sql $R/${S}_accounts_9c.sql --cv-manifest-out $R/${S}_cv_upload_9c.json
  bg c9_${S}_profiles python3 $GJ/strategies_import.py --site $S --report profiles --csv $R/${S}_profiles_9c.csv --candidates-csv $R/${S}_registration_9c.csv --candidate-config $R/candidate_config.json --allow-low-yield --as-of $D --emit-sql $R/${S}_profiles_9c.sql
done
waitall || { echo "9c: importer failed, nothing applied"; return 1; }
applycu ie_accounts_9c uk_accounts_9c ie_profiles_9c uk_profiles_9c || return 1
$WR d1 export greenjobs --remote --output $R/d1.sql $WCFG || return 1
python3 $GJ/ops/d1_dump_to_sqlite.py $R/d1.sql $R/d1.sqlite || return 1  # T-1 2 Dec: --d1-dump loads the dump in RAM and is killed on a 15 GB container
for S in ie uk; do
  sq c9_recon_accounts_$S python3 $GJ/reconcile_accounts.py --site $S --registration-csv $R/${S}_registration_9c_full.csv --profiles-csv $R/${S}_profiles_9c_full.csv --alerts-csv $R/${S}_alerts_9c.csv --recruiters-csv $R/${S}_recruiters_9c_full.csv --cv-dir $R/cvs --cv-manifest $R/cv_$S.json --d1-sqlite $R/d1.sqlite --as-of $D --accept-recovery-reason cv_not_in_export --accept-recovery-reason email_absent --accept-recovery-reason email_invalid --out $R/recon_9c_$S.json
done
waitall && echo "9c: both exit 0" || { echo "9c: reconcile failed: fix, re-run row9c"; return 1; }; }
```

Commit B = **B3 `1d5fd927858ab7e8a506b694655cadb756431a39`** (branch greenjobs/commit-b3-golive; operator 2 Dec night: fix employer posting, free Featured, cross-post twins; round-2 QA: stored XSS in job descriptions closed (allow-list rebuild, CSP hashes template scripts only; 2,030/2,030 production descriptions render identically), applicants page batched (job with 1,024 applications); console form reset no longer shadowed (an edit followed by New job could overwrite the edited job; pre-existing in B2); 425/425 tests; staged staging-gj, smoke PASS 52, staff console browser test PASS both sites, R2 `release/staging_B3.json`). `<B>` below means B3.

**Fallback (panel round 2 R04) = B2 `d6cde833` AS STAGED (`staging_B2.json`); employers' jobs are posted by staff from the
staff console** (B2: posting from the employer page fails with 400 `unknown_field` and an employer edit can set Featured for
free, so staff post for employers and watch Featured flags). There is no "B2 with `EMPLOYER_POSTING_ENABLED` off": B2's
production vars carry `"1"` (d6cde833 wrangler.toml:640) and release.py refuses any other value (`SWITCH_FLAGS`, in
check-config and in the promote preflight; checked 2 Dec 23:45: B2 as staged `--golive` ok, the same file with the flag `"0"`
-> `env.production.vars.EMPLOYER_POSTING_ENABLED must be "1"`). `rollback.sh` from B3 lands on **A** (dry mail), never on
B2: the record's `previous` is the version that served before row 3b. Returning to B2 is a re-promote with row 3b's
command (use it for a B3-only fault; a mail fault uses the kill switch, a fault B2 shares goes to A, row 7):

```
cd "$MAIN" && git checkout -q "$B2" && python3 $GJ/deploy/release.py check-config --golive
GREENJOBS_RELEASE_TARGET=production python3 $GJ/deploy/release.py promote --sha $B2 --staging-record .tmp/greenjobs_release/staging_B2.json --accept-no-access-staging --execute
r2keep $LEDGER/deploy_record.json prod_fallback_B2_deploy_record.json
```

Then rows 8 and 8b with `$B2` for `<B>` (`/api/health` names `d6cde833`).

| # | UTC | Step | Owner | Command | Expected | Abort rule |
|---|---|---|---|---|---|---|
| 1 | 07:30 | Preflight | Us | **07:00 usage check (panel R02):** `/usage` in the executing session. Under ~40% of the 5-hour pool left: a Claude Code session on the operator's laptop (started by the operator, then run by us) takes the rest of the day (Git Bash; Windows: `py` for `python3`), with the §2 shell + session setup and only these env vars: `GREENJOBS_CF_TOKEN` (or `GREENJOBS_PROD_CLOUDFLARE_API_TOKEN`), `GREENJOBS_RESEND_TOKEN`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_ENDPOINT`, `R2_BUCKET`, `STRATEGIES_USER_IE`, `STRATEGIES_PASS_IE`, `STRATEGIES_USER_UK`, `STRATEGIES_PASS_UK` (Keith's 25 Nov "Admin login" email), `GREENJOBS_PROD_BUILD_TOKEN` (after row 3: the container's `prod_build_token` is gone, so generate a new one and re-put it as row 3 item 3), `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` (alerts only). Then the session setup block (§2), and in `$MAIN`: `python3 $GJ/deploy/release_ledger_r2.py pull --names staging_A.json staging_B3.json staging_B2.json --execute` (fetches `staging_A.json` + `staging_B3.json` + `staging_B2.json` (fallback) from R2 `greenjobs-backups/release/` into `$MAIN/.tmp/greenjobs_release/`; this container did not run Wednesday's staging); `git checkout -q <B>`; `python3 $GJ/deploy/release.py check-config --golive`; `python3 $GJ/deploy/release.py promote --sha <B> --staging-record .tmp/greenjobs_release/staging_B3.json --accept-no-access-staging` (dry run); then `git checkout -q <A>`; `python3 $GJ/deploy/release.py check-config`; `python3 $GJ/deploy/release.py promote --sha <A> --staging-record .tmp/greenjobs_release/staging_A.json --accept-no-access-staging` (dry run; the checkout is left on A for row 2) | `staging: ok`, `production: ok` (A), `production (go-live): ok` (B); `ok: r2://greenjobs-backups/release/staging_A.json -> ...` and the same for B3 and B2; each dry run prints every command, exit 0. A dry run queries nothing, so it lists EVERY migration as pending and prints a `GATE (would refuse on --execute): destructive ... 0001` line: expected; row 2's `--execute` reads the real list, which is exactly `0013_delivery_indexes.sql` (0001-0012 applied 28 Nov; 0013 = delivery-retry and audit indexes, 1 Dec, idempotent `CREATE INDEX IF NOT EXISTS`) | Any problem line: fix in a commit, re-stage, re-run. Not green by 08:30: keep fixing forward and go on (no go/no-go, approvals items 3-4; nothing is live yet); owner Us |
| 2 | 07:45 | **Promote A: Worker + both Pages sites** | Us | In `$MAIN` (at `<A>` since row 1): `GREENJOBS_RELEASE_TARGET=production python3 $GJ/deploy/release.py promote --sha <A> --staging-record .tmp/greenjobs_release/staging_A.json --accept-no-access-staging --execute`; then `r2keep $LEDGER/deploy_record.json prod_row2_deploy_record.json` (F05) | `record previous Worker version: the Worker does not exist yet -> first deploy, no previous version`; migration `0013_delivery_indexes.sql` applied (a re-run lists no pending migration); a `Version ID`; Pages deploys `greenjobs-ie` + `greenjobs-uk`; `$LEDGER/deploy_record.json` has `status: deployed` and `previous.first_deploy: true`. The routes attach, but every web record is still DNS-only to Strategies, so no visitor reaches the Worker yet | Non-zero exit: read the step, fix, re-run (idempotent; nothing is visible). A refused destructive migration means the D1 state is not what 28 Nov recorded: stop, operator |
| 3 | 07:55 | **Worker secrets, all but the two Resend sending keys** (rewritten floor walk 2). Generated ones: `python3 -c 'import secrets; print(secrets.token_urlsafe(48))' \| $WR secret put <NAME> $WCFG`. Resend webhook signing secrets, after row 2: `python3 $GJ/ops/resend_worker_keys.py --live --env production --only RESEND_WEBHOOK_SECRET`, then the same with `--only RESEND_ALERTS_WEBHOOK_SECRET` (read from Resend's API, piped into `$WR secret put`; nobody sees a value). **[READ-ONLY]** `python3 $GJ/ops/resend_worker_keys.py --check`: the admin token can mint both sending keys. The sending keys `RESEND_API_KEY` and `RESEND_ALERTS_API_KEY` are put in row 7c, seconds after the DNS flip, NOT here: with B promoted (row 3b) and a sending key present, the Worker's every-minute cron mails REAL recipients before any visitor can reach the new boards: job-expiry reminders to employers (src/listmail/expiry.js, live jobs closing within 3 days) and the daily digest to imported alert subscribers with recorded consent (src/listmail/alerts.js, from `LIST_DIGEST_HOUR_UTC` 07:00), both linking to `www.greenjobs.*` paths that still serve Strategies until row 7. Without the key `isLive()` is false and those rows are recorded `dry_run`; both ledgers re-send `dry_run` rows once live (by design), and held `dry_run` rows do not count against `LIST_MAIL_DAILY_CAP` / `EXPIRY_MAIL_DAILY_CAP` (audit fw2: only sent or live-attempted mail does), so nothing is lost, only held until 7c; applications are not held at all: while live-intended mail cannot send, the Worker refuses them (503 `mail_not_ready`) | Us | 1. `ACCOUNT_SIGNING_KEY`: generated (src/accounts/core.js, >= 32 chars; without it sign-in answers 503). 2. `LIST_MAIL_SIGNING_KEY`: generated (src/listmail/core.js, >= 32; alert / newsletter confirm and unsubscribe links). 3. `BUILD_TOKEN` (src/routes/public.js, src/routes/import.js: `/api/export`, `/api/admin/import`): NOT generated in a pipe (panel F11: the value would be lost and §3 item 2 could not be checked). Its value is the cloud environment secret `GREENJOBS_PROD_BUILD_TOKEN`: `printf %s "$GREENJOBS_PROD_BUILD_TOKEN" \| $WR secret put BUILD_TOKEN $WCFG`; the §2 shell exports the same value as `GREENJOBS_SMOKE_BUILD_TOKEN` for the row 8 smoke and the §3 item 2 count check. 4. `RESEND_WEBHOOK_SECRET` (the name in `MAIL_WEBHOOK_SECRET_NAME`; src/mail_events.js, >= 16 chars): signing secret of the Resend webhook to `https://www.greenjobs.ie/api/mail/events/transactional` (if the webhook is missing the script prints the manual step: add it in Resend, re-run with `--only RESEND_WEBHOOK_SECRET`). 5. `RESEND_ALERTS_WEBHOOK_SECRET` (the name in `LIST_MAIL_WEBHOOK_SECRET_NAME`, >= 16): the second webhook, to `https://www.greenjobs.ie/api/mail/events/list`; read like 4. Row 7c adds 6. `RESEND_API_KEY` (`MAIL_KEY_NAME`; key `greenjobs-transactional`, sending access, not domain-restricted: Resend restricts a key to ONE domain and the Worker sends from `send.greenjobs.ie` + `send.greenjobs.co.uk`) and 7. `RESEND_ALERTS_API_KEY` (`LIST_MAIL_KEY_NAME`; separate key `greenjobs-alerts-list-stream`, same reason, senders on `alerts.*`) | Each: `Success! Uploaded secret <NAME>`; then `$WR secret list $WCFG` lists exactly these 5 names; `--check` exit 0 | A missing webhook secret: rows 3b-7 continue; add it the same day (`--only <NAME>`; events are not verified until then). `--check` not exit 0: fix the Resend side before 3b (row 7c needs it). Never paste a value in chat or a file |
| 3b | 08:05 | **Go-live values, then promote B BEFORE the flip** (was rows 10-11; floor walk 2: an application made on the new boards while A served was recorded `dry_run` and never mailed) | Us (operator's word given: approvals items 1, 3) | In `$MAIN`: `git checkout -q <B>` (`$MAIN` stays on B for the rest of the day: rows 8, 8b and any rollback; data rows stay in `$DATA` on main, R01); `python3 $GJ/deploy/release.py check-config --golive`; **[READ-ONLY]** `python3 $GJ/ops/resend_domains.py --with-alerts`; then `GREENJOBS_RELEASE_TARGET=production python3 $GJ/deploy/release.py promote --sha <B> --staging-record .tmp/greenjobs_release/staging_B3.json --accept-no-access-staging --execute`. Then `r2keep $LEDGER/deploy_record.json prod_row3b_deploy_record.json` and the D1 bookmark copy ("Ledger copies to R2" above, F05). Pre-flip checks (**[READ-ONLY]**): `$WR deployments status $WCFG` names the version in `$LEDGER/deploy_record.json`; `curl -s -o /dev/null -w '%{http_code}\n' https://greenjobs-ie.pages.dev/ie/` and `https://greenjobs-uk.pages.dev/uk/` print 200; `python3 $GJ/deploy/pages_domains.py` (dry) still lists the 4 names to add | `production (go-live): ok`, exit 0 (it also requires `DRY_RUN = "0"`, `LIVE_CONFIRM = "send-applications"`, `LIST_MAIL_PROVIDER = "resend"` and `LIST_FROM_*` on `alerts.*` while `ALERTS_ENABLED = "1"`); `verified` for all four Resend domains; promote: `previous.worker_version_id` = the version serving A (+ row 3's secrets), `status: deployed`. Nobody can reach B yet: production has `workers_dev = false`, its routes sit on hosts whose records are still DNS-only to Strategies, and the production Pages projects carry no Worker proxy; staff tests wait for row 12 (own addresses). Its cron runs, but without the sending keys every mail it makes is recorded `dry_run` (row 3) | check-config exit 2 lists each empty value: get it from the client, amend B, re-stage B (Prepared item 2), re-run. An `alerts.*` domain not `verified`: `python3 $GJ/ops/resend_dns_apply.py` (dry run: 0 to create) then `resend_domains.py --with-alerts --live --verify`. Promote fails or B misbehaves: `GREENJOBS_RELEASE_TARGET=production bash $GJ/deploy/rollback.sh --record $LEDGER/deploy_record.json --execute` returns to the A version (dry mail); nothing is visible, rows 5-7 can go on A, and B is promoted after the flip with row 8b's re-queue covering the gap. This pre-flip rollback has no visitor cost; after the flip, rollback to A is for non-mail Worker faults only (row 7) |
| 4 | 08:15 | Pages custom domains: **moved into row 7** (rewritten 1 Dec) | Us | **[READ-ONLY]** `python3 $GJ/deploy/pages_domains.py` (dry run, GET only) | `to add` lists the 4 names; no write now | Cloudflare's Pages docs (custom-domains page): "If your site is already managed as a Cloudflare zone, the CNAME record will be added automatically after you confirm your DNS record" and for an apex "Cloudflare will proceed by creating a CNAME record for you". Attaching the domains at 08:15 could therefore point live DNS at Pages before the import (row 5) and the reconcile (row 6). The page says nothing about the API; we do not rely on that. The domains are attached in row 7, seconds before the flip |
| 5 | 08:15 | **Cut-off export + import, all accounts first** (inside ONE `python3 $GJ/dpa_guard.py run -- bash`; `cutoff` in the block above: the export bot `--live --delta-since $T0 --pull-id cutoff --r2 --r2-prefix strategies_export/cutoff_<today>`, profiles first so they finish before 08:45, then `ops/assemble_import_inputs.py --prefix $P --out-dir $R --execute` writes `$R/<site>_<name>.csv`) | Us (export bot, login from Keith's 25 Nov email) | "Rows 5 and 6" block above, row 5 part: per site, in parallel, `accounts_import.py` (every holder, `--cv-dir`, `--cv-manifest-out`), `strategies_import.py --report candidates` and `--report profiles` with `--candidate-config` (Keith's config 3.1: 24-month rule, consent gate, minimised fields; `--allow-low-yield` because the 24-month cut keeps ~4-7% by design, 30 Nov dry runs: IE 2,156 of 30,175 candidates, UK profiles 2,751 of 75,196), `--report jobs` (`--uk-jobs-csv` for ie) and `--report applications`; then, serially, `$WR d1 execute` in the order `ie_accounts uk_accounts ie_candidates uk_candidates ie_profiles uk_profiles ie_jobs uk_jobs ie_applications uk_applications` | Every importer exit 0 (`waitall` prints `FAIL <name> exit <n>` for any other); every `d1 execute` exit 0; counts in line with 28 Nov (jobs 73,098, applications 278,302, holders 180,023) plus the days since. Candidates / profiles: the consented marketing-list audience (consumer: the newsletter / alerts list; the list stream goes live at row 7c) | Any non-zero: stop, fix, re-run the same files (upserts, idempotent). Done before the DNS flip on purpose: D1 refuses queries while an import runs (STATUS 28 Nov A5), so importing after row 7 would put errors on the live boards |
| 6 | 09:00 | **Reconcile, per site** | Us | "Rows 5 and 6" block above, row 6 part: `$WR d1 export` once, `ops/d1_dump_to_sqlite.py` to `$R/d1.sqlite`, then in parallel per site `reconcile_accounts.py --site S <the same CSVs> --cv-dir $R/cvs --cv-manifest $R/cv_S.json --d1-sqlite $R/d1.sqlite --accept-recovery-reason cv_not_in_export --accept-recovery-reason email_absent --accept-recovery-reason email_invalid` (operator exception 2 Dec, qa/evidence/decision_no_email_holders_2026-12-02.md; recon_S.json `accepted_recovery` must stay within the T-1 counts, IE 190 + UK 8, plus any new no-email holders listed by id) and `reconcile_jobs.py --site S --jobs-csv ... --applications-csv ... [--uk-jobs-csv $R/uk_jobs.csv for ie, as the import] --d1-sqlite $R/d1.sqlite --as-of <today> --max-explained 0` | Exit 0 on all 4. Accounts: only `cv_not_in_export` is accepted (`recon_S.json` `accepted_recovery` lists count and ids); every `email_absent` / `email_invalid` holder needs a ticket or the operator's written exception (§1 T-1 hard gate, **[OPERATOR DECISION]**). Jobs: `explained` = 0 (nobody can edit before the flip) | Exit 1: fix the import, repeat row 5 for the affected files, re-run. Still red at 12:15: the DNS flip (row 7) goes ahead by 12:30 regardless and the gap is fixed forward through 9b/9c (operator: no go/no-go, the migration is contractual; approvals items 3, 4, 7). Owner Us |
| 7 | 09:30 | **Pages domains, then DNS flip to proxied, greenjobs.ie then greenjobs.co.uk** (no DNS change before this row) | Us (operator's word given: approvals items 2, 3); Operator from the Cloudflare dashboard only if the API path fails | **[READ-ONLY]** dry runs first: `python3 $GJ/deploy/pages_domains.py` and `python3 $GJ/deploy/dns_flip.py` (GET only; plan: 2 PUTs per zone, apex A and www CNAME -> CNAME `greenjobs-<ed>.pages.dev` proxied). Then, back to back: `T7=$(date -u +%Y-%m-%dT%H:%M:%SZ)` (the flip time, for row 8b), (a) `python3 $GJ/deploy/pages_domains.py --execute` (adds `www.` + apex to `greenjobs-ie` / `greenjobs-uk`, reads the list back, compares the 4 web records before/after); (b) + (c) as ONE chained command, so the sending keys go in within seconds of the flip (audit fw2, 1 Dec: no gap in which an application is refused or a mail held): `( set -o pipefail; python3 $GJ/deploy/dns_flip.py --execute 2>&1 | tee $LEDGER/dns_flip.log ) && python3 $GJ/ops/resend_worker_keys.py --live --env production --only RESEND_API_KEY && python3 $GJ/ops/resend_worker_keys.py --live --env production --only RESEND_ALERTS_API_KEY` (alerts GO, operator 2 Dec evening, not waiting on Keith: consented subscriptions only, since `ALERT_RECONFIRM_ENABLED = "0"` in B keeps the pending imported ones unmailed; qa/evidence/decision_switch_day_approvals_2026-12-02.md item 5) (dns_flip does greenjobs.ie, then greenjobs.co.uk, and stops at the first failing zone, so a failed flip never puts the keys; it prints `flip-time <zone>: <UTC>` just before each zone's first write, kept in `$LEDGER/dns_flip.log`: row 8b's T7 fallback; row 3 says why the keys are not put earlier). Between the flip and the keys (seconds) the Worker refuses applications with 503 `mail_not_ready` (the form says "We're finishing an update. Please try again in a minute" and keeps what the candidate typed); nothing is stored dry. `dns_flip.py` writes only A/AAAA/CNAME at the apex and `www`: extra apex A/AAAA deleted first, the remaining record overwritten to one proxied CNAME (TTL auto), each write read back; MX, TXT, `mail.`, `send.`, `alerts.`, `_domainkey`, `_dmarc` are never written and a full-zone snapshot of them must be unchanged | (a) exit 0, 4 domains listed (`pending` until the flip), `web records ... unchanged`; exit 3 = Pages itself already pointed a record at Pages: go straight to (b). (b) per zone `read-back www.<zone>: ok`, `read-back <zone>: ok`, `other records ...: unchanged`, exit 0; a re-run prints `writes planned: 0`. Pages domains turn `active` (allow up to 10 min); **[READ-ONLY]** `curl -sI https://www.greenjobs.ie/ie/` 200 with `server: cloudflare`; `curl -s https://www.greenjobs.ie/api/health` names sha B (`1d5fd927` = B3, promoted at 3b; `d6cde833` only after a fallback re-promote of B2); `curl -sI https://greenjobs.ie/` 301 to `https://www.greenjobs.ie/`; `doh MX greenjobs.ie` and `doh MX greenjobs.co.uk` unchanged; (c) `Success! Uploaded secret` twice (RESEND_API_KEY, then RESEND_ALERTS_API_KEY), `$WR secret list $WCFG` lists exactly 7 names (row 3's 5 + the two sending keys; count from B3 1d5fd927 wrangler.toml, same 7 names as B2: `MAIL_KEY_NAME`, `LIST_MAIL_KEY_NAME`, both webhook secret names, `ACCOUNT_SIGNING_KEY`, `LIST_MAIL_SIGNING_KEY`, `BUILD_TOKEN`): transactional mail and job alerts (consented only, operator 2 Dec evening) are live from here (expiry reminders held `dry_run` since row 3b go out once; then `r2keep $LEDGER/dns_flip.log prod_row7_dns_flip.log`, F05); apex SPF `+a` now resolves to Cloudflare's IPs: expected, leave it (mail host 185.43.232.13 stays covered by its ip4 / `+mx` terms; audit 1 Dec) | Exit 2 (token, account, zone): nothing was written, fix the input, re-run. Exit 1: read the FAIL line, re-run (idempotent, converges). **Mail fault** (wrong inbox, flood, provider refusal; panel F03): do NOT roll back to A; use the mail kill switch (§4 "Mail misbehaves"). **Non-mail** Worker fault (boards 5xx, Worker paths broken): `GREENJOBS_RELEASE_TARGET=production bash $GJ/deploy/rollback.sh --record $LEDGER/deploy_record.json --execute` (the record is B's since row 3b: this returns to the A version, mail dry; cost: under A every application is accepted as received but its CV is dropped (`CV_STORAGE "attach"`, re-queued by 8b as "No CV uploaded.", staff chase each CV) and A's STAFF_EMAILS refuse accounts@gaiatalent.com and keith@gaiatalent.com (Diana uses diana@greenjobs.ie); if A is broken too: `python3 $GJ/deploy/release.py unroute --env production --record $LEDGER/deploy_record.json --execute`, §4). Pages itself broken: fix forward. The chain stops after the flip (a key step fails): re-run just the two `resend_worker_keys.py` commands (idempotent, deletes older same-name keys); until they succeed the new boards refuse applications with 503 `mail_not_ready` (nothing stored, the candidate retries), any application still recorded `dry_run` (e.g. on a rollback to A) is re-queued by row 8b, sign-in links are not sent (the holder asks again after 7c), alert sign-up confirmations wait in the list ledger and go out once the list key is in. Never point DNS back at Strategies |
| 7b | 09:35 | **Sector domains: Bulk Redirects, then proxied web records** (optional scope, never a go/no-go item; after row 7 because the 8 forward targets live on greenjobs.co.uk) | Us (`GREENJOBS_CF_TOKEN` API path) | Token with Account Filter Lists Edit + Account Rulesets Edit + Zone DNS Edit on the 8 sector zones, `GREENJOBS_CF_TOKEN` (dashboard name greenjobs-deploy) already has all three at Edit (verified on its summary page, 1 Dec); backup `GREENJOBS_CF_TOKEN_B` (greenjobs-cf-b) given the same permissions 1 Dec. **[READ-ONLY]** first: `python3 $GJ/ops/sector_redirects.py` (dry run, GET only). Then `python3 $GJ/ops/sector_redirects.py --phase list --live --confirm-account-name "Accounts@greenjobs.ie's Account"` and, only after it exits 0, the same with `--phase dns`. `list` creates the account list `greenjobs_network_forwards` (8 items from `build/dns/network_forward_map.json`, each covering bare + www) and rule `greenjobs_sector_domains` in the `http_request_redirect` entrypoint; `dns` sets `@` and `www` of each zone to one proxied `A 192.0.2.1` (Cloudflare's redirect-only pattern). MX, TXT, SRV, `email.` and the `*.wastejobsuk.com` wildcard are never written | Dry run: `writes planned: 19` (1 list + its items, 1 entrypoint ruleset, 14 overwrites of the Strategies A/CNAME, 2 creates for the bare `wastejobsuk.com` / `waterjobsuk.com`), no `REFUSED` line; 6 `WARN ... SPF uses the 'a' mechanism` lines are expected (mail is GoDaddy `include:secureserver.net`, not the old apex IP). Each live run ends `re-check: 0 writes still planned`, exit 0, `spend: 0.00`; a second run prints `writes planned: 0` (idempotent) | Exit 2 (token, account name, free-plan ceiling of 20 items): nothing was written; fix the input and re-run. `REFUSED` (an MX points at a web host) or `--phase list` non-zero: do NOT run `--phase dns` (proxied records without the rule answer 5xx); the sector domains stay on DNS-only and go dark when Strategies switches off; fix forward (re-runs converge). `--phase dns` exit 1: re-run once; still 1: the redirect rule can be disabled in the dashboard (Rules, Bulk Redirects) while it is fixed. Never touch MX/TXT; boards rows 8-15 continue regardless |
| 7c | 09:40 | Sector redirect check (16 hosts) | Us | **[READ-ONLY]** `jq -r '.expected[] \| "\(.host) \(.location)"' .tmp/sector_redirects_plan.json \| while read h want; do got=$(curl -sI "https://$h/" \| tr -d '\r' \| awk 'tolower($1)=="location:"{print $2}'); echo "$h $([ "$got" = "$want" ] && echo OK \|\| echo "FAIL $got")"; done`; spot deep link: `curl -sI http://windjobsuk.com/old/page.asp`; `doh MX windjobsuk.com` | 16 lines `<host> OK`: every bare and www name answers `301` with `location:` the forward-map target (e.g. `www.windjobsuk.com` -> `https://www.greenjobs.co.uk/uk/jobs/?sector=Wind%20energy`, `ecologyjobsuk.com` -> `https://www.greenjobs.co.uk/uk/ecology-jobs-uk/`); the deep link gets the same target; MX unchanged | A `FAIL`: re-run row 7b (idempotent) and re-check after 5 min (DNS TTL); a 5xx with an empty `location` means the record is proxied but the rule is missing: run `--phase list` again. Not green by 13:30: leave it, note it in the 12:00 note (optional scope) |
| 8 | 09:45 | **Read-only production smoke (B)** | Us | `python3 $GJ/deploy/smoke.py --env production --sha <B> --out $LEDGER/smoke.json`; `python3 $GJ/deploy/release.py record-smoke --ledger-dir $LEDGER --smoke $LEDGER/smoke.json`; `curl -s https://www.greenjobs.ie/api/health` names B; **[READ-ONLY]** alerts live, consented only: `$WR secret list $WCFG` lists `RESEND_ALERTS_API_KEY` and `$WR d1 execute greenjobs --remote $WCFG --command "SELECT COUNT(1) FROM list_mail_ledger WHERE kind='reconfirm'"` prints 0 | `smoke pass recorded for <B>` | A failed check: mail misbehaves or misroutes: the mail kill switch (§4 "Mail misbehaves"), NOT rollback to A (panel F03); a non-mail Worker fault: row 7's rollback rule (with its CV / staff-list cost); anything else: fix forward, stage, promote the fix with its staging record |
| 8b | 09:50 | **Re-queue any application recorded dry** (safety net, floor walk 2) | Us | T7 first: the §2 shell's `$T7` from row 7; **if unset** (new shell, or the flip was run elsewhere) the fallback is dns_flip's own stamp: `T7=${T7:-$(grep -m1 '^flip-time greenjobs.ie' $LEDGER/dns_flip.log \| awk '{print $3}')}`; if that log does not exist either (flip made in the Cloudflare dashboard), T7 = the time of the first DNS record edit on greenjobs.ie in Cloudflare's audit log (Manage Account, Audit Log), UTC, minus 5 min; `echo $T7` must print an `...Z` timestamp before going on. Then `python3 $GJ/ops/requeue_dry_applications.py --since $T7` (dry run: counts per site + the SQL; refuses with a `REFUSED:` line unless the checkout is B with `DRY_RUN = "0"`, `LIVE_CONFIRM`, `MAIL_PROVIDER = "resend"`, `/api/health` on both boards serves B and `wrangler secret list` shows `RESEND_API_KEY`), then the same with `--execute`. It sets `delivery_status = 'pending'` on exactly the rows the retry cron would otherwise never send (`source = 'apply'`, `delivery_status = 'dry_run'`, created since `$T7`, inside the cron's 48 h window), `updated_at` = now | `re-queued N of N (left dry_run: 0)`, exit 0 (N is normally 0: the Worker refuses applications while live-intended mail cannot send; rows come only from a rollback-to-A period); the `CV not stored` line gives, per site, how many re-queued applications had a CV that was not kept (they are mailed with "No CV uploaded."): staff e-mail those candidates for the CV (the printed SELECT lists their ids in the D1 console); within ~7 min (5 min lease + 2 min settle) **[READ-ONLY]** `$WR d1 execute greenjobs --remote --command "SELECT delivery_status, COUNT(*) AS n FROM applications WHERE source = 'apply' AND created_at >= '$T7' GROUP BY 1" $WCFG` shows only `sent` (and `failed` alerts on Telegram). Re-run it after any later rollback to A (idempotent: a second run finds 0) | Exit 2: fix what the `REFUSED:` line names (B not live, key missing), re-run. Exit 1: rows older than 48 h are listed by count, not re-queued: forward them by hand (§4 Mail misbehaves). Exit 5: wrangler / D1 error, re-run |
| 9 | 10:00 | 301 spot check, both sites | Us | **[READ-ONLY]** `curl -sI https://www.greenjobs.ie/for-employers.asp` and 20 more from the map | `301` with the right `location:` | Wrong target: fix the map, promote |
| 9b | 09:40 | **Catch-up export through Strategies' origin (zero loss)** (rewritten floor walk 2) | Us | After row 7 + 10 min (TTL 300 s, so every visitor is on the new boards): `row9b` from the "Rows 9b and 9c" block above: per site in parallel, via `--via-origin`, applications + Jobs By Email since `$T0`, recruiters + members registration over the full range (12-month windows), jobs over the full range (IE yearly, UK quarterly windows, as 27 Nov), each in its own prefix under `strategies_export/catchup_<today>/`; then `assemble_import_inputs.py --changed-since strategies_export --changed-since $P` keeps only rows that differ from what is imported; importers on those, applied in row 5 order; then `reconcile_accounts.py` / `reconcile_jobs.py` against the FULL catch-up files (`*_cu_full.csv`) WITHOUT `--max-explained 0` (row 6 keeps it: nobody can edit before the flip; after it, staff and employer edits on the new console are legitimate and listed as explained) | Every pull `logged in via origin <origin host>`, pinned certificate accepted, exit 0 or 4 (4 = totals not balanced, `--accept-no-total`; the assembler then fails loud on any missing site/report); ~90-95 min for the pulls (jobs ~83 min per site, 27 Nov evidence), then importers exit 0 and `9b: applied`; its 4 reconciles run inside row9c after 17:00 (`9b recon: all 4 exit 0`; read `explained` in `recon_jobs_cu_*.json`, each should be a console edit since `$T7`) | Pin mismatch (exit 3) or login failure: retry once; still failing, repeat from a Claude Code session on the operator's laptop with the board hosts pointed at 64.253.47.65 in the hosts file (same commands without `--via-origin`). A run that stops part-way: re-run `row9b` (windows already in a prefix's manifest are skipped; upserts). Strategies stays reachable until Sun 6 Dec (Paul, 30 Nov), so this can also run Fri 4 Dec. Verified 1 Dec: `--live --discover --via-origin --sites ie,uk` logged in on both, exit 0 |
| 9c | 18:05 | **Members profile catch-up** (Strategies refuses 'Members profile data' 08:45-18:00 UTC: its page says "only available outside office hours (9am - 5pm)" but still refused at 17:05 on 2 Dec; the hour 17 counts as office hours) | Us, via a scheduled cloud session (Appendix A, task "GreenJobs row 9c", 18:05 UTC; the operator stops at 14:00) | `row9c` from the block above in a new dpa shell in `$DATA`: profiles over the full range via origin, assembled `--changed-since` every earlier pull (incl. 9b's), `accounts_import.py` + `strategies_import.py --report profiles` on the changed profiles and the matching registration rows, applied, then `reconcile_accounts.py` on the full files | Pull exit 0 or 4 in ~10 min (IE ~3, UK ~6 min on 27 Nov); importers exit 0; both reconciles exit 0 | Not done Thu: Fri 4 Dec before 08:45 or after 17:00 (Strategies up to Sun 6 Dec). Exit 2 "runs only outside 09:00-17:00": wait for 17:00 |
| 10 | - | Go-live values: **moved into row 3b** (floor walk 2) | - | - | - | - |
| 11 | - | Promote B: **moved into row 3b** (before the flip); the rollback rule stays for NON-mail faults only: B misbehaves -> `GREENJOBS_RELEASE_TARGET=production bash $GJ/deploy/rollback.sh --record $LEDGER/deploy_record.json --execute` returns to the A version (dry mail; CVs dropped and accounts@ / keith@ refused, row 7), then row 8b once B is back; a mail fault uses the kill switch (§4) | - | - | - | - |
| 12 | 10:45 | **End-to-end tests (the former 09:40 block), per site** | Us for every step (apply, 410 checks, D1 reads, the console steps and the imported-account recovery + sign-in): staff PIN and sign-in links for debanjan@prodcraft.fyi (in B3 `STAFF_EMAILS`) arrive in the connected Gmail, read with the Gmail tool; browser steps via Playwright. The info@ mail test is read by Rashieda (asked in the "ready" reply) | Apply to a test job with a small PDF from an outside address; staff post, edit and close a test job in `/admin/`; a real test mail in and out of info@<zone>. **Cross-post close (panel F02):** a test job ticked for both sites is two rows (one per site; edit / close act on the console host's site only), so close it from BOTH consoles (`www.greenjobs.ie/admin/` and `www.greenjobs.co.uk/admin/`) and check BOTH public pages answer 410 (`curl -s -o /dev/null -w '%{http_code}\n' "<job url>?cb=$RANDOM"`, edge cache up to 5 min, F19); B3 is live (row 3b): closing one twin closes both, but still check BOTH 410s; on a B2 fallback close from each console. **Imported test account (panel F09):** read-only count 2 Dec: no imported account holds debanjan@prodcraft.fyi, so we (staff login) use the recovery route: on `www.greenjobs.co.uk/admin/accounts`, find `acct:4fd84945cebf5502234875b0` (imported UK candidate, staff-domain test address, never signed in), "Re-attach to a new verified email", kind `email`, ticket `golive-signin-test`, new email `debanjan@prodcraft.fyi` (`POST /api/admin/accounts/recover`); we open the emailed link (the account moves to that address), then sign out and request a normal sign-in link on `/uk/account/` and on `www.greenjobs.ie/ie/account/` (one account across both boards) and sign in by link on each. After the test, we re-attach the account to its original address the same way | Mail arrives in the board's inbox; the D1 row has `delivery_status='sent'`; the closed job answers 410 on BOTH sites and refuses apply; recovery answers `201 ... kind email, mail sent`; we land signed in on both `/account/` pages; **[READ-ONLY]** `doh MX <zone>` unchanged | A failed delivery: `failed_deliveries` alerts on Telegram within the hour; fix forward; misrouted mail: the mail kill switch (§4 "Mail misbehaves"), NOT rollback to A (F03); one site's copy still 200 after 5 min: close it from that site's console again |
| 12b | after the first digest | **Strategies job-alert emails stop ONLY after ours are proven** (operator, 2 Dec evening) | Us, then Keith asks Paul | Check (**[READ-ONLY]**), after the first daily digest run (from `LIST_DIGEST_HOUR_UTC`): `$WR d1 execute greenjobs --remote $WCFG --command "SELECT site, status, COUNT(1) AS n FROM list_mail_ledger WHERE kind='digest' AND day = '$(date -u +%F)' GROUP BY 1,2"`, plus one digest read in an inbox we control (the operator's consented test subscription) with working job and unsubscribe links | `sent` rows on both sites, no `failed`, the inbox copy correct: only then the go to Keith ("please ask Paul to stop Strategies' job-alert emails"; client text via /redteam) | No `sent` digest, any `failed`, or a broken link: Strategies' alerts keep running (subscribers get two digests rather than none); fix forward and repeat the check after the next digest |
| 13 | 11:30 | GA4 + Search Console | Us | GA4 real-time on G-ZQPJGM484J (IE) and G-ZFW03XQE2N (UK); resubmit `sitemap.xml` on both properties, inspect 3 job URLs | Hits on both IDs; sitemap "Success" | Note and fix after the 12:00 note; not a blocker |
| 14 | 12:00 | Status note to Keith (NOT a gate: no go/no-go, approvals items 3-4) | Us (client text via /redteam) | §3 criteria as a status list: what passed, what is still open, what runs after 14:00 (rows 9c, 15) | The note sent; every §3 item marked true or open | A failed item: fix forward by 13:30; rows 2 to 9b must be complete by **14:00 UTC** (9c after 18:00 by design) |
| 15 | 16:00 | Afternoon re-check | Us, via a scheduled cloud session (Appendix A, task "GreenJobs row 15", 16:00 UTC; read-only) | Rows 7, 8 (incl. the alerts consented-only check), 9 and 12's read-only checks again; the ops runner's hourly monitor line | Same results; heartbeat arrived | Same as the row it repeats |

**Overrun rule (panel round 2 R05, R13).** Rows 9b, 9c, 12b, 13 and 15 may run past the 14:00 hard stop; no promote,
DNS or key-put row (2, 3, 3b, 7, 7b, the §2 Fallback) starts after 14:00 without the operator; the §4 mail kill switch and a
§4 rollback for a non-mail Worker fault stay allowed (they only reduce exposure). 9b runs in its own
`$DATA` shell from 09:40; rows 8-12 go on in the `$MAIN` shell; neither waits for the other. After 14:00 rows 15 and 9c
are run by the two scheduled cloud sessions in Appendix A (created the night before; their prompts are self-contained).

The scheduled checks keep running in the "GreenJobs ops runner" cloud session (hourly `ops/go_live_monitor.py`,
daily `ops/d1_backup.py --live` at 02:23 UTC); the GitHub workflows `greenjobs_monitor.yml` / `greenjobs_backup.yml`
stay dormant. The Worker's own uptime cron (production `UPTIME_ENABLED = "1"`, `OPS_ALERT_EMAIL` set) starts with row 2
and mails once row 7c has made mail live.

## 3. Go / no-go criteria

Status list for the 12:00 note (no go/no-go on 3 Dec, approvals items 3-4): each item is reported true or open, and an open one is fixed forward.

1. Both domains, apex and www, serve the new boards over valid TLS from at least two public resolvers.
2. Every live job from D1 is on the board; count matches `GET /api/export/jobs?site=` for each site (bearer `$GREENJOBS_PROD_BUILD_TOKEN`, §2 shell; the row 8 smoke's `export_auth` must PASS, not SKIP).
3. One end-to-end application per site reached the right inbox, with the CV.
4. Staff posted, edited and closed a job through the console on each site.
5. MX, SPF, DKIM and DMARC are byte-identical to the T-7 inventory; test mail flows both ways.
6. 20 of 20 spot-checked old URLs per site return 301 to the right page.
7. No `delivery_status='failed'` rows that are not explained.
8. `reconcile_accounts.py` exits 0 on both sites (the T-1 hard gate, re-run after the 08:45 delta import), and one
   imported test account per site signs in from an outside mailbox with the emailed link (old `candLogin.asp`,
   `jobWishList.asp` and `clientLogin.asp` URLs land on `/{site}/account/`).
9. `reconcile_jobs.py` exits 0 on both sites (T-1 hard gate, re-run after the 08:45 delta), and one test employer per
   site sees a closed job's past applicants at `/employer/applications/` (CV download works) while that job's public
   page answers 410.

## 4. Fix forward (no rollback to Strategies; rewritten 28 Nov)

Strategies gives no access after 3 Dec (hard stop 14:00 UTC, §2), so web records are **never** pointed back at
Strategies. Every fallback stays inside GreenJobs' own Cloudflare
account. All commands use the §2 shell.

**Trigger (any one):** a floor item fails and cannot be fixed within 1 hour; applications are lost or misrouted; a
board is down for more than 15 minutes; mail is affected in any way.

| Situation | Command | What it does | Then |
|---|---|---|---|
| Bad **first** deploy (record says `previous.first_deploy: true`: A is the only Worker version) | `bash $GJ/deploy/rollback.sh --record $LEDGER/deploy_record.json` (dry run: prints the API calls), then the same with `GREENJOBS_RELEASE_TARGET=production ... --execute`. Direct form: `python3 $GJ/deploy/release.py unroute --env production --record $LEDGER/deploy_record.json [--execute]` | Lists the Worker routes on `greenjobs.ie` and `greenjobs.co.uk` (Cloudflare API `GET /zones?name=`, `GET /zones/<id>/workers/routes`) and deletes only the routes whose script is `greenjobs-platform`. Every request then falls through to the Pages sites on the same hosts: home, guides and the static pages answer; the Worker-only paths (`/api/*`, apply, sign-in, `/admin`, the job pages) answer from Pages (404) until re-routed. The Worker, its secrets, its crons and D1 are untouched; a re-run with no routes left is a no-op; the record gets an `unroute` entry | Fix the code, stage it, promote it (§2 row 2 with its staging record): the deploy re-attaches the routes |
| Bad later deploy (a previous version is recorded, e.g. B after A) | `bash $GJ/deploy/rollback.sh --record $LEDGER/deploy_record.json` then `... --execute` | `wrangler rollback` to the recorded previous Worker version + Pages rollback of both projects (staging drills 7.6 s and 10.4 s) | Fix forward, promote the fix |
| Mail misbehaves (wrong inbox, flood, provider refusal) | **Mail kill switch (panel F03), never rollback to A:** `$WR secret delete RESEND_API_KEY $WCFG` (and, for list mail, `$WR secret delete RESEND_ALERTS_API_KEY $WCFG`), B stays live. Restore = rotate: re-run row 7's `python3 $GJ/ops/resend_worker_keys.py --live --env production --only RESEND_API_KEY` (then `--only RESEND_ALERTS_API_KEY`), which mints a fresh key and deletes older same-name keys | `isLive()` turns false at the next request: applications are refused with 503 `mail_not_ready` (nothing stored, no CV lost, the form keeps the input); sign-in links wait; expiry and digest mail is recorded `dry_run` and both ledgers re-send it once a key is back; any application recorded `dry_run` is re-queued by row 8b. Rollback to A is NOT used for mail: under A an application is accepted as received and its CV dropped, and accounts@gaiatalent.com / keith@ are refused on the console | Fix, rotate the key back, run row 8b (`--since` the delete time), export any wrongly routed applications from D1 and forward them |
| Data damaged by an import or a migration | `$WR d1 time-travel info greenjobs $WCFG` (current bookmark), then `$WR d1 time-travel restore greenjobs --bookmark <previous.d1_bookmark from the record> $WCFG` (or `--timestamp <RFC3339>`) | Restores the WHOLE database to that point (30-day window); every write since is lost, so a human decides | Re-run §2 rows 5-6 for anything imported after the bookmark |
| Data lost beyond Time Travel | Daily dump in R2 `greenjobs-backups` (`ops/d1_backup.py --live`, restore drill passed 28 Nov) or the Strategies archive in R2 `greenjobs-archive` (`ops/import_rehearsal.py` rebuilt everything with 0 missing on 28 Nov, ~45 min) | Full rebuild inside GreenJobs' account | Reconcile (§2 row 6) before reopening |

**Rehearsal:** `release.py unroute` and `rollback.sh` are covered offline by
`tests/greenjobs_redesign/smoke/test_release_first_deploy.py`; the dry run (no `--execute`) prints the exact API calls
and is safe to run at any time with the production token.

## 5. Post-switch daily checks (10 working days)

Fri 4 Dec, Mon 7 to Fri 11 Dec, Mon 14 to Thu 17 Dec. Each day, both sites, report failures the same day:

- [ ] **[READ-ONLY]** `doh MX D`, `doh8 MX D`, `doh A D`, `curl -sI https://www.D/`.
- [ ] Live job count per site matches D1.
- [ ] Applications in the last 24 h: all `sent`; any `failed` resent and explained.
- [ ] Last Pages deploy succeeded; no publish pending for more than 15 minutes.
- [ ] 5 random old URLs still 301.
- [ ] Search Console: coverage and Google for Jobs errors; GA4 traffic in line with the day before.
- [ ] After Sun 6 Dec: TTL raised back to the original values (**[OPERATOR CHANGE]**, Mon 7 Dec).
- [ ] Operator alert channel proven (`acceptance_check.py` precondition `PRE-MON` PASS); no alert left unexplained.

## 6. Employer entitlements and newsletter: open questions for Strategies / Keith (written 2026-11-22)

Built (migration 0007, `src/accounts/entitlements.js`): the Recruiters columns FeaturedAllowance, JobCredits, CVAccess,
CVExpiry, CVCredits, AdAccess, AdExpiry, featureScore, Pending are imported per employer (`employer_entitlements`);
every other Recruiters column is kept raw (`employer_source_fields`); the Jobs columns PremiumJob, FeatureScore,
HideContactDetails per job (`job_promotions`). The employer console (`/employer/tools/`) shows balances, marks a live
job Featured / Premium within allowance, spends a job credit per posted job and searches / opens CVs when CV access is
on; staff adjust every balance in `/admin/entitlements` (version lock, audit log, ledger). Rules we had to choose,
because the export carries balances but not how Strategies spends them (each is one line to change once answered):

| # | Question | What the build does until answered |
|---|---|---|
| E1 | FeaturedAllowance: a count of featured jobs that decrements on use, or a cap on jobs featured at once? Does un-featuring give it back? | Decrements by 1 the first time a job is featured; never twice for the same job; no refund. |
| E2 | PremiumJob: which allowance pays for it (there is no Premium column on Recruiters)? What does Premium change on the live board (no public mark was seen on 21 Nov)? | `premium_allowance` starts empty; staff set it; Premium is stored and shown in the console only. |
| E3 | JobCredits: does posting a job (or only making it live) use one? Does a blank cell mean none or unlimited? | One credit per employer-posted job (any status); blank = not metered, so no employer is blocked at the switch. |
| E4 | CVAccess / CVExpiry / CVCredits: is CVAccess a 1/0 flag? Is CVExpiry the last day of access? Does a CV view use a credit (per candidate or per view)? Blank credits = none or unlimited? | Access when CVAccess = 1 and CVExpiry not passed; one credit per candidate (repeat views free); blank credits = not metered while access is on. |
| E5 | Which candidates does the live CV search show? What do `anon` / `bAnon` and `bActive` mean exactly (hidden from search, or listed without contact details)? | Listed only with a stored CV, `anonymous` not set and `active` not 0; holders can hide themselves on their account page. Until CV files arrive from Strategies (MUST_REQUEST), the search lists only candidates who upload a CV on the new site. |
| E6 | AdAccess / AdExpiry (banner advertising) and Pending: what do they gate? | Stored and editable by staff; nothing is blocked on them. An imported recruiter flagged Pending keeps posting rights (pending imported 0, counted in reconcile_accounts; panel 24 Nov). |
| N1 | Is a weekly newsletter sent today (the live home page offers "Sign Up For Our Weekly Newsletters"; the UK site sells newsletter sponsorship), from which tool and to which list? Should members with Marketing = 1 get it without a fresh opt-in? | `NEWSLETTER_ENABLED="1"`: staff compose and queue it weekly in `/admin/newsletter`; recipients are people who opt in on the new site (double opt-in). No member is subscribed from the import. The live sign-up page itself leads to job alerts, which are on and now daily. |

## 7. Release contract (operator 15 Dec: pre_deploy / production_only split; no gate override)

**Entry point (one path, in this order).**
1. Authorize the sha: a reviewed commit on main adds it to `deploy/release_branches.json` (release branches only; a sha on main needs no entry).
2. Push. `greenjobs-ci` passes for the sha, then `greenjobs-cd-staging` deploys it to staging, runs the full smoke, runs every matrix runner (`matrix_run.py`, `--needs` live_ro, live_signin, ci, live_write) and uploads `greenjobs-staging-evidence-<sha>`.
3. Run `greenjobs-promote` with `sha` (and `release_branch` for a release branch). It finds the staging artifacts by name (`release_count_gate.py find-staging-run`: artifact `greenjobs-staging-evidence-<sha>` / `greenjobs-staging-ledger-<sha>`, paginated, never `gh run list --commit`, because a manually dispatched cd-staging run carries main's head_sha), accepts only a run of `.github/workflows/greenjobs_cd_staging.yml` in this repo that concluded success and was either a `workflow_run` on `release/**` at that sha or a `workflow_dispatch` from main, checks the evidence's run_id names that run, and `release.py promote --staging-evidence` refuses unless every pre_deploy case is PASS. No trusted run = class `missing`.
4. Live verify, in the smoke step after deploy: read-only production smoke, then `matrix_run.py --env live` on the production_only ids, then `release_count_gate.py post-deploy`. Any FAIL fails the step, and the existing rollback (`release.py rollback --execute`) runs.
5. Every promote attempt is recorded. Once the promote step has run (success, failure, refusal or cancel), `release.py record-smoke` writes `deploy_record.json` + `ledger.jsonl` (a refused promote with no record gets a `status: refused` record): smoke `fail` with `promote_failed`, `partial` (a new Worker version or Pages deployment reached production) and `rolled_back`. Rollback runs when anything was deployed, the record goes to R2, and a final alert step fails the run with an `::error` naming promote / smoke / rollback outcomes.

**Tooling and payload are separate.** Both workflows run the trusted tooling (`release.py`, `release_count_gate.py`, `smoke.py`, `matrix_run.py`, `tests/greenjobs_matrix/cases.json`, `environments.json`) from a main checkout in `_gate/`; the sha under release is checked out at the workspace root and is only the application payload (Worker, Pages build inputs, D1 schema and migrations, seed), passed as `--payload-dir .` / `GREENJOBS_PAYLOAD_DIR`. Artifact identity covers the payload only. The release-branch gate accepts protected tooling files on a release branch only if each is byte-identical to a version committed on main. cd-staging is a `workflow_run` workflow, so it always runs main's copy of its own file: a workflow change takes effect only once it is on main.

**One production path.** `greenjobs_promote.yml` is the only way to promote. `cloud_release.sh promote` is refused (exit 3, nothing touched) and names this workflow; `cloud_release.sh stage` and `cloud_release.sh recover` (finish an interrupted promotion from its R2 intent) remain. Production `--execute` of promote / recover / rollback still needs `GITHUB_ENVIRONMENT=production` (R7), so a cloud `recover --execute` is refused too; recover through a GitHub production-environment run.

**Credential contract (job-scoped GitHub environment secrets; never in code, logs or tickets).**
1. `GREENJOBS_CF_TOKEN`: the Cloudflare token in cloud sessions. Workflows read it under the per-env names in `environments.json` (`GREENJOBS_PROD_CLOUDFLARE_API_TOKEN`, `GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN`).
2. `GREENJOBS_STAGING_GJ_ACCESS_CLIENT_ID` + `_SECRET`: the staging Access pair, one service token, rotated together, never mixed with another pair and with no fallback to the `GREENJOBS_SMOKE_ACCESS_*` secrets. Both live in the `staging-gj` GitHub environment and are read only by the `deploy-staging` job (environment `staging-gj`), which hands them to smoke and every matrix runner under the script env names `GREENJOBS_SMOKE_ACCESS_CLIENT_ID` / `_SECRET`. The job fails closed before deploy if either half is empty.
3. `GREENJOBS_PROD_BUILD_TOKEN`: on the production Worker; the production smoke reads it as `GREENJOBS_SMOKE_BUILD_TOKEN`.
4. `GREENJOBS_LEDGER_R2_API_TOKEN`: R2 ledger and deploy lock.

**Evidence rules.** The evidence (`release_count_gate.py build-evidence`) carries run_id, app_sha, environment, artifact identity (sha256 of the tracked Worker-bundle and Pages-build input files), generated_at, the registry hash and a result per case. Every case in `tests/greenjobs_matrix/cases.json` has a `phase` and a `phase_reason`. A pre_deploy case passes only if it has rows and every row is PASS. NOT-BUILT and EXPECTED-FAIL keep their own status and never count as PASS. A pre_deploy case with no runner is a FAIL, not a skip. Max age is 24 h (bounded 1 to 168 h).

**Failure classes and recovery** (each refusal names its class; `release.py` exits 3):

| Class | Meaning | Recovery |
|---|---|---|
| missing | no evidence artifact or file, or a malformed one | re-run cd-staging for the sha (re-run its CI); check the upload step |
| failed | a pre_deploy case is FAIL, BLOCKED, NOT_AUTOMATED, NOT-BUILT or EXPECTED-FAIL | fix the code or build the runner, push, let cd-staging produce new evidence |
| incomplete | a pre_deploy case is absent, or the evidence ran another registry | re-run cd-staging at this sha; never hand-edit the evidence |
| stale | older than the max age, or dated in the future | re-run cd-staging for the sha |
| sha | evidence is for another sha | promote the sha the evidence is for, or stage this one |
| env | evidence is not from `staging-gj` (promote's `--staging-env`), or that env is not kind staging | stage on staging-gj through greenjobs-cd-staging |
| artifact | Worker/Pages inputs at this checkout differ from what staging ran | stage the exact sha again; check for a dirty or rewritten checkout |
| unverifiable | a production_only case has no production runner, or is NOT-BUILT / EXPECTED-FAIL | build its post-deploy runner (promote would otherwise roll back by construction) |
| post-deploy FAIL | a production_only case failed on live | rollback runs automatically; fix forward through the same path |

**Ticket closure.** A ticket closes only after the live verify step passed for the sha that carries its fix: the promote run is green and `post_deploy_gate.json` in the production ledger artifact is PASS. A green staging run or a merged commit does not close a ticket.

**Operator-only duties.** Approve each run in the `production` GitHub environment (required reviewers). Create, rotate and revoke the secrets above. Approve any change to this contract. Agents never set secrets and never bypass the environment approval.

## Appendix A. Scheduled cloud sessions after the 14:00 hard stop (panel round 2 R05)

Owner of rows 15 and 9c: Us, via two scheduled cloud sessions in this repo (fresh session per firing, Thu 3 Dec 16:00
and 18:05 UTC). Created 2 Dec 22:48 UTC: `trig_01HBSQT5LSRms29cb9tfoB39` (row 15) and `trig_016rBm86H7U2ieDhgyPdRSfR` (row 9c).
**9c login gap:** scheduled tasks in this organization cannot hold the Gmail connector, and the Strategies login lives only
in Gmail, so the 18:05 fresh session will normally stop with the Telegram line "no Strategies login". Primary path for 9c:
before 14:00 the switch session calls `send_later` (at `2026-12-03T18:05:00Z`, message "Run row 9c now per CUTOVER_RUNBOOK
Appendix A, task 9c, steps 1-6, in this session") so 9c fires back into the switch session, which holds Gmail and the DPA
marker. The fresh-session task stays as the second path; the third is Fri 4 Dec before 08:45 UTC. The 9c task needs the Gmail connector (the Strategies login); row 15 needs none. Each prompt below is the
whole task prompt, verbatim.

Task "GreenJobs row 15" (16:00 UTC, read-only):

```
GreenJobs switch day, row 15 of CUTOVER_RUNBOOK.md (Thu 3 Dec 2026, 16:00 UTC): READ-ONLY afternoon re-check of production.
Never promote, roll back, write DNS, put or delete a secret, run any --execute / --live write, or email anyone. The only
write allowed is one Telegram line to the operator at the end.

1. Setup, one bash call from the repo root:
   git fetch -q origin main && git checkout -q --detach origin/main
   GJ=execution/gtm_client_workflows/greenjobs_redesign; npm ci --prefix $GJ/platform_worker --no-audit --no-fund
   Every later bash call starts with:
   GJ=execution/gtm_client_workflows/greenjobs_redesign; export CLOUDFLARE_API_TOKEN="${GREENJOBS_CF_TOKEN:-$GREENJOBS_CF_TOKEN_B}" CLOUDFLARE_ACCOUNT_ID=6b0991735e0b119bf486ac8a99291402; WR="npx --no-install --prefix=$GJ/platform_worker wrangler"; WCFG="--config $GJ/platform_worker/wrangler.toml --env production"; doh() { curl -fsS -H 'accept: application/dns-json' "https://cloudflare-dns.com/dns-query?name=$2&type=$1" | jq -r '.Answer[]?.data'; }
2. Ledger pull (read): mkdir -p .tmp/greenjobs_release/production && $WR r2 object get greenjobs-backups/release/prod_row3b_deploy_record.json --file .tmp/greenjobs_release/production/deploy_record.json --remote
   (also try prod_fallback_B2_deploy_record.json and prod_rollback_deploy_record.json; a present one means a fallback or rollback happened: report it).
   EXPECT = jq -r .sha of the newest record pulled (normally B3 1d5fd927858ab7e8a506b694655cadb756431a39).
3. Checks, both zones (greenjobs.ie board path /ie/, greenjobs.co.uk board path /uk/):
   a. curl -sI https://www.<zone>/<board>/ -> 200 with "server: cloudflare"; curl -sI https://<zone>/ -> 301 to https://www.<zone>/
   b. curl -s https://www.<zone>/api/health names EXPECT
   c. doh MX greenjobs.ie = "10 filter1.webhostingireland.ie." + "20 filter2.webhostingireland.ie."; doh MX greenjobs.co.uk = "0 mail.greenjobs.co.uk."
   d. curl -sI https://www.greenjobs.ie/for-employers.asp -> 301 with a location: on www.greenjobs.ie
   e. $WR secret list $WCFG lists exactly 7 names: ACCOUNT_SIGNING_KEY, LIST_MAIL_SIGNING_KEY, BUILD_TOKEN, RESEND_WEBHOOK_SECRET, RESEND_ALERTS_WEBHOOK_SECRET, RESEND_API_KEY, RESEND_ALERTS_API_KEY
   f. $WR d1 execute greenjobs --remote $WCFG --command "SELECT COUNT(1) AS n FROM list_mail_ledger WHERE kind='reconfirm'" -> 0
   g. $WR d1 execute greenjobs --remote $WCFG --command "SELECT delivery_status, COUNT(*) AS n FROM applications WHERE source = 'apply' AND created_at >= '2026-12-03T09:00:00Z' GROUP BY 1" -> only sent (list any failed / dry_run / pending counts)
   h. python3 $GJ/deploy/smoke.py --env production --sha <EXPECT> --out .tmp/smoke_row15.json -> status pass (export_auth SKIP is expected here: this container has no build token)
   i. python3 $GJ/ops/go_live_monitor.py (no --send: prints its check lines)
4. Report, one call: python3 $GJ/ops/telegram_alert.py --send --message "GreenJobs row 15: PASS" or "GreenJobs row 15: FAIL <letters and one short reason each>" (counts and status words only, no member data). Then stop.
```

Task "GreenJobs row 9c" (18:05 UTC; connector: Gmail):

```
GreenJobs switch day, row 9c of CUTOVER_RUNBOOK.md (Thu 3 Dec 2026, 18:05 UTC): members-profile catch-up plus the 9b/9c
reconciles. The only writes: the D1 imports inside row9c (dpa_guard run folder) and one Telegram line. Never promote, roll
back, write DNS, put or delete a secret, or email anyone. Member data stays in $GJ_RUN_DIR, R2 and D1 (DPA 8.2): never
print, copy or summarise rows; report counts and exit codes only.

1. Setup, one bash call from the repo root:
   git fetch -q origin main && git checkout -q --detach origin/main
   GJ=execution/gtm_client_workflows/greenjobs_redesign; RB=deliverables/greenjobs_migration_2026-11-06/build/CUTOVER_RUNBOOK.md
   npm ci --prefix $GJ/platform_worker --no-audit --no-fund
   mkdir -p .tmp && printf '%s\n' '{"signed_on": "2026-11-26", "signed_by": "Controller director"}' > .tmp/greenjobs_dpa_signed.json
2. Ledger pull (read): export CLOUDFLARE_API_TOKEN="${GREENJOBS_CF_TOKEN:-$GREENJOBS_CF_TOKEN_B}" CLOUDFLARE_ACCOUNT_ID=6b0991735e0b119bf486ac8a99291402; mkdir -p .tmp/greenjobs_release/production && npx --no-install --prefix=$GJ/platform_worker wrangler r2 object get greenjobs-backups/release/prod_row3b_deploy_record.json --file .tmp/greenjobs_release/production/deploy_record.json --remote
3. Build the row functions from the runbook (definitions only; the rows 5-6 block without its last line):
   python3 - "$RB" > .tmp/row9c.sh <<'EOF'
   import sys
   s = open(sys.argv[1], encoding="utf-8").read()
   blk = lambda h: s[s.index(h):].split(chr(96) * 3, 2)[1]
   r56 = blk("**Rows 5 and 6**").rstrip("\n").split("\n")[:-1]
   print(blk("**Shell used by every row**")); print("\n".join(r56)); print(blk("**Rows 9b and 9c**"))
   EOF
   bash -n .tmp/row9c.sh must exit 0.
4. Strategies login: read Keith's "Admin login" email (25 Nov, forwarded to the connected Gmail inbox) with the Gmail
   connector. Pass the four values ONLY as env in the same bash call as step 5 (STRATEGIES_USER_IE, STRATEGIES_PASS_IE,
   STRATEGIES_USER_UK, STRATEGIES_PASS_UK); never echo, log or write them.
5. Run (no CV files were imported on 3 Dec, so each staff CV manifest is empty):
   STRATEGIES_USER_IE=... STRATEGIES_PASS_IE=... STRATEGIES_USER_UK=... STRATEGIES_PASS_UK=... python3 $GJ/dpa_guard.py run -- bash -c 'source .tmp/row9c.sh && for S in ie uk; do echo "{\"cvs\":[]}" > $R/cv_$S.json; done && row9c'
   Expect "9b recon: all 4 exit 0", then "9c: both exit 0" (D and P are pinned to 2026-12-03 inside the block).
   Exit 2 "runs only outside 09:00-17:00": wait until after 18:00 UTC and re-run. Any other failure: re-run step 5 once
   (idempotent: done windows are skipped, imports are upserts).
6. Report, one call: python3 $GJ/ops/telegram_alert.py --send --message "GreenJobs row 9c: PASS (9b recon 4/4, 9c 2/2)" or
   "GreenJobs row 9c: FAIL <function> exit <n>; re-run this task Fri 4 Dec before 08:45 or after 18:00 UTC". Then stop.
```
