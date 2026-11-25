# GreenJobs DNS and mail cut-over runbook

Written 2026-11-07. Internal. Applies to greenjobs.ie and greenjobs.co.uk (apex and www, plus any subdomain found
in the inventory). Times are Irish / UK time (GMT in December, same as UTC).

Hard facts: Strategies' contract ends Sun 6 Dec 2026. Changing DNS cuts access to the old sites, so the final
export runs **before** DNS moves. DNS is not managed by Strategies; who holds it is the answer to Q2. Mailbox host
is the answer to Q3.

Command convention: lines marked **[READ-ONLY]** only query. Lines marked **[OPERATOR CHANGE]** change live
state; only the operator runs them, and only after the step above passes. `D` is the domain under test
(`greenjobs.ie` or `greenjobs.co.uk`); run every check for both.

## 0. Two paths (decided by the answer to Q2)

| | Path A: nameservers move to Cloudflare (preferred) | Path B: nameservers stay at the current DNS host |
|---|---|---|
| Zone | Added to GreenJobs' Cloudflare account; every record recreated there before the NS change | Records edited at the current host |
| Web records | Pages custom domains on apex and www; Worker routes on the same hosts | `www` CNAME to the Pages project `*.pages.dev`; apex by ALIAS/ANAME/flattening if the host supports it, otherwise apex forwards to www at the host |
| Worker | Routes on the board hosts (`/api/*`, `/admin/*`) | Reached through the Pages project (service binding) or its `workers.dev` host with `ALLOWED_ORIGINS`; decide at build |
| Access | Self-hosted app on `D/admin*` | Confirm Access covers the hostname actually used for `/admin/` |
| Rollback | Restore the saved web records in Cloudflare (NS stay; fastest) | Restore the saved web records at the current host |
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
      for t in A AAAA CNAME MX TXT CAA NS SOA; do echo "== $t"; dig +short $t D; dig +short $t www.D; done
      dig +short TXT _dmarc.D
      dig +short TXT google._domainkey.D        # selector names come from the zone export, try each one found
      ```
- [ ] Record Strategies' current web values (apex A, www A/CNAME) as the **rollback values**. Two people check them.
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
      `dig +short MX D @<cloudflare-ns>` vs `dig +short MX D` (repeat per record type).

### T-3, Mon 30 Nov (path A only)

- [ ] **[OPERATOR CHANGE]** Registrar: set nameservers to the Cloudflare pair for the zone.
- [ ] Verify mail before anything else: **[READ-ONLY]** `dig +short NS D`, `dig +short MX D @1.1.1.1`,
      `dig +short MX D @8.8.8.8`, `dig +short TXT D`.
- [ ] Send a real test mail from an outside account to info@D and reply from info@D. Both arrive. Check the
      received headers show SPF and DKIM pass.
- [ ] Web still serves Strategies: `curl -sI https://www.D/` **[READ-ONLY]** shows the old server.

### T-2, Tue 1 Dec (48 h before)

- [ ] **[OPERATOR CHANGE]** Lower TTL to 300 s on apex and www web records (both paths).
- [ ] Do **not** lower or touch MX in the web switch. MX keeps its value and TTL.
- [ ] If Resend sends from the domain (`MAIL_PROVIDER=resend` for applications, and alerts if kept):
      **[OPERATOR CHANGE]** add Resend's DKIM / SPF / return-path records on the dedicated sending subdomain
      **`send.greenjobs.ie` / `send.greenjobs.co.uk`** (UID E3: never `mail.*` or `webmail.*`: `mail.greenjobs.ie`
      and `mail.greenjobs.co.uk` are the existing mail-server hosts, A 185.43.232.13, and `mail.greenjobs.co.uk` is
      the .co.uk MX; ZONE_INVENTORY_2026-11-20). First **[READ-ONLY]** `dig +short ANY send.D` must answer nothing.
      Senders: `MAIL_FROM` / `LIST_FROM_IE` / `LIST_FROM_UK` use `@send.greenjobs.ie` / `@send.greenjobs.co.uk`
      (`release.py check-config` refuses any other sender domain). The apex SPF record for the mailboxes, MX and
      the `mail.` / `webmail.` records are not edited. Verify in Resend; send a test to our own inbox.
- [ ] 301 map loaded on staging; spot check 20 old ASP URLs per site (list from the 22 Sep scrape).

- [ ] **[OPERATOR CHANGE]** Switch on monitoring once GreenJobs' Cloudflare account and alert inbox are open:
      set `UPTIME_ENABLED = "1"`, `UPTIME_TARGETS = "https://www.greenjobs.ie/,https://www.greenjobs.co.uk/"` and `OPS_ALERT_EMAIL` (the operator's alert inbox), plus `MAIL_PROVIDER = "resend"`, `MAIL_FROM` (a `send.` sender, e.g. `"GreenJobs <alerts-ops@send.greenjobs.ie>"`) and the `RESEND_API_KEY` secret, in `GJ/platform_worker/wrangler.toml` `[env.production.vars]`, then deploy through the pipeline. Without the provider and sender the alert cannot be sent (`mail.js` `isOpsLive`) (RUNBOOK 2.1). Until then the acceptance precondition `PRE-MON` fails.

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
- [ ] Validator dry-run on the delta (`strategies_import.py ... --report`), then emit SQL into `$GJ_RUN_DIR` and
      **[OPERATOR CHANGE]** apply to production D1. Re-run shows zero new rows (`import_batches`).
- [ ] **Accounts (operator ruling 21 Nov: nobody loses access).** Per site, from the same final export:
      `strategies_import.py --report accounts --site S --registration-csv ... --profiles-csv ... --alerts-csv ...
      --recruiters-csv ... [--saved-jobs-csv ...] [--cv-dir ...] --emit-sql $GJ_RUN_DIR/sql/S_7_accounts.sql
      --cv-manifest-out $GJ_RUN_DIR/sql/S_cv_upload.json` (inside the run folder), then **[OPERATOR CHANGE]** apply it to
      production D1 and upload each CV in the manifest to R2 (`npx wrangler@4 r2 object put greenjobs-cvs/<key>
      --file <path> --content-type <type> --remote`). EVERY account holder is imported (no retention or consent
      filter on their own account); alerts stay consent-gated and pending.
- [ ] **[OPERATOR CHANGE]** Production secret `ACCOUNT_SIGNING_KEY` (>= 32 random chars) on the Worker:
      `npx wrangler@4 secret put ACCOUNT_SIGNING_KEY --env production`. Without it sign-in answers 503 (fails closed).
- [ ] **HARD GATE: accounts reconciliation, per site.** Export the CV manifest (staff: `GET /api/admin/accounts/cv-manifest`,
      every page merged into `{"cvs": [...]}`) and production D1 (`npx wrangler@4 d1 export greenjobs --remote
      --output $GJ_RUN_DIR/d1_S.sql`), then **[READ-ONLY]**
      `python3 execution/gtm_client_workflows/greenjobs_redesign/reconcile_accounts.py --site S <the same CSVs> --cv-dir ...
      --d1-dump $GJ_RUN_DIR/d1_S.sql --cv-manifest $GJ_RUN_DIR/cv_S.json --out $GJ_RUN_DIR/recon_S.json`.
      Exit 0 = every holder is `imported`, `deleted-by-holder`, or `needs-staff-recovery` WITH a ticket (staff console
      `/admin/accounts`: re-attach to a new verified email, or open a `cv` / `other` ticket). **Exit 1 = no go**: fix
      the import or open the tickets, re-run until 0. Until Strategies sends the CV files every holder with a CV is
      `needs-staff-recovery` (reason `cv_not_in_export`), so the gate cannot pass on tickets alone without the
      operator's explicit word.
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
      --d1-dump $GJ_RUN_DIR/d1_S.sql --as-of <the import's as-of> --out $GJ_RUN_DIR/recon_jobs_S.json` (report CSVs), or with the
      full export `--export $GJ_RUN_DIR/export_S/ --row-counts ... --manifest ... --files-dir ... --store-manifest
      $GJ_RUN_DIR/appfiles_S.json`. Exit 0 = every job and application present with the same per-row hash and verbatim
      source row (counts per status match), every answer and history event present, every file's D1 sha256 =
      manifest = download = stored object. **Exit 1 = no go**: a refused row (`rejected:<reason>`, kept verbatim in
      `strategies_source_rows`) or a missing / mismatched file is listed with its id; fix and re-run until 0. Employer
      edits and staff closes since the import are listed as explained, not failures.
- [ ] Switch flags ON in production and staging alike (operator rulings 21/22 Nov; `release.py check-config` refuses
      anything else): `ALERTS_ENABLED`, `NEWSLETTER_ENABLED`, `EMPLOYER_POSTING_ENABLED`, `ACCOUNTS_ENABLED` = `"1"`.
      Employers keep self-posting, with their imported allowances (below). Secrets: `LIST_MAIL_SIGNING_KEY`,
      `ACCOUNT_SIGNING_KEY`.
- [ ] **Mail caps vs daily alerts.** Job alerts go out daily (as live). `LIST_MAIL_DAILY_CAP` (100) and `MAIL_DAILY_CAP`
      (200) must be at least the number of active alert subscribers + expected sign-in and application mails, or some
      subscribers miss a day. Count: `SELECT COUNT(DISTINCT site || email_norm) FROM alert_subscriptions WHERE status =
      'active'` (after re-confirmations) and raise both caps with the operator's word (they are spend guards).
- [ ] Reconciliation also checks, per holder, every profile field (`profile_fields_missing` and
      `profile_fields_mismatched` must be 0, `profile_hash_mismatch` 0) and, per employer, the entitlements and every
      raw Recruiters column (migration 0007).
- [ ] Freeze: from 17:00, staff post on the new console only (on staging hostnames). Old board content is frozen.
- [ ] Production Pages deploy built from production D1; `robots.txt` allows crawling; sitemap absolute.
- [ ] Go/no-go call at 17:00 against §3.

## 2. Switch day, Thu 3 Dec

| Time | Step | Owner | Verify |
|---|---|---|---|
| 08:30 | Re-check rollback values and mail baseline | Us | **[READ-ONLY]** `dig +short MX D`, `dig +short A D`, `dig +short CNAME www.D` match the T-7 inventory |
| 08:45 | Last delta check: any applications on Strategies since T-1? Export them if so | Keith's exporter + us | Count noted |
| 08:50 | Accounts delta: re-import accounts from the 08:45 export, re-run `reconcile_accounts.py` per site | Us | Exit 0 on both sites (no go otherwise) |
| 08:55 | Jobs + applications delta: re-import from the 08:45 export, re-run `reconcile_jobs.py` per site | Us | Exit 0 on both sites (no go otherwise) |
| 09:00 | **[OPERATOR CHANGE]** Worker vars to live: `DRY_RUN="0"`, `LIVE_CONFIRM="send-applications"`; confirm `APPLY_INBOX_IE/UK`, `MAIL_FROM` | Operator | `wrangler deployments list` shows the new version |
| 09:10 | **[OPERATOR CHANGE]** Switch web records for greenjobs.ie (apex + www) to Pages | DNS holder / operator | **[READ-ONLY]** `dig +short A D @1.1.1.1`, `dig +short CNAME www.D @8.8.8.8` |
| 09:20 | Web check IE | Us | **[READ-ONLY]** `curl -sI https://D/`, `curl -sI https://www.D/` give 200 or one 301 to the canonical host; valid TLS |
| 09:30 | 301 spot check IE | Us | **[READ-ONLY]** `curl -sI https://www.D/for-employers.asp` and 20 more from the map return `301` with the right `location:` |
| 09:40 | End-to-end application IE: apply to a test job with a small PDF from an outside address | Us | Mail arrives in the IE inbox; row in D1 with `delivery_status='sent'`; CV in R2 |
| 09:50 | Console check IE: staff post, edit, close a test job | Keith's poster | Job appears after the next rebuild (≤ 5 min cron + build); closed job refuses apply |
| 10:00 | Mail check IE: real test mail in and out of info@D | Us + Keith | Arrives; **[READ-ONLY]** `dig +short MX D` unchanged |
| 10:15 | Repeat 09:10 to 10:00 for greenjobs.co.uk | Same | Same |
| 11:30 | GA4 real-time shows hits on both IDs (G-ZQPJGM484J IE, G-ZFW03XQE2N UK) | Us | Real-time view |
| 11:45 | Search Console: resubmit `sitemap.xml` for both properties; inspect 3 job URLs | Us (access per Q11) | Sitemap status "Success" |
| 12:00 | Go/no-go confirmation | Debanjan + Keith | §3 criteria, written in the thread |
| 16:00 | Afternoon re-check of every row above | Us | Same results |

## 3. Go / no-go criteria

Go only if all are true:

1. Both domains, apex and www, serve the new boards over valid TLS from at least two public resolvers.
2. Every live job from D1 is on the board; count matches `GET /api/export/jobs?site=` for each site.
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

## 4. Rollback

**Trigger (any one):** a floor item fails and cannot be fixed within 2 hours; applications are lost or misrouted;
a board is down for more than 30 minutes; mail is affected in any way.

**Window:** Strategies switches off on Sun 6 Dec, so the last rollback decision is **Fri 4 Dec 17:00**. After that
we fix forward.

**Steps:**

1. **[OPERATOR CHANGE]** Restore the saved web records (apex and www) to Strategies' values from the T-7 inventory.
   Path A: in the Cloudflare zone. Path B: at the current host. TTL stays 300 s.
2. **[OPERATOR CHANGE]** Worker `DRY_RUN="1"` so nothing sends from the new stack.
3. Verify: **[READ-ONLY]** `dig +short A D @1.1.1.1`, `curl -sI https://www.D/` shows the old server.
4. Mail: nothing to do. MX was never changed during the web switch.
5. Export any applications that reached the new stack during the switch and forward them to the inbox.
6. Tell Keith the cause and the new switch time, still before Fri 4 Dec 17:00 if possible.

**Rehearsal:** rollback is rehearsed once on staging (switch `staging.` record to a placeholder and back) before T-2,
with times recorded.

## 5. Post-switch daily checks (10 working days)

Fri 4 Dec, Mon 7 to Fri 11 Dec, Mon 14 to Thu 17 Dec. Each day, both sites, report failures the same day:

- [ ] **[READ-ONLY]** `dig +short MX D`, `dig +short A D`, `curl -sI https://www.D/`.
- [ ] Live job count per site matches D1.
- [ ] Applications in the last 24 h: all `sent`; any `failed` resent and explained.
- [ ] Last Pages deploy succeeded; no publish pending for more than 15 minutes.
- [ ] 5 random old URLs still 301.
- [ ] Search Console: coverage and Google for Jobs errors; GA4 traffic in line with the day before.
- [ ] After Sun 6 Dec: TTL raised back to the original values (**[OPERATOR CHANGE]**, Mon 7 Dec).
- [ ] Monitoring on (`acceptance_check.py` precondition `PRE-MON` PASS); no uptime alert left unexplained.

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
