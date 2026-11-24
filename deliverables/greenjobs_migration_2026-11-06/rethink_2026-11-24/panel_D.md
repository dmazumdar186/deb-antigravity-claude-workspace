# Panel D, 24 Nov 2026 (internal): Cherny / Brockman / Hassabis lenses

Judged: `rethink_2026-11-24/PLAN_CONTINUITY.md` (PLAN), `rethink_2026-11-24/WORKAROUNDS_unmovable_data.md` (WA),
`outbound_2026-11-24b/EMAIL_KEITH_STRATEGIES.txt` (KD). D = `deliverables/greenjobs_migration_2026-11-06/`,
W = `execution/gtm_client_workflows/greenjobs_redesign/`. Every finding was checked against the source line cited, not
against the plan's own summary.

## Lens 1. Boris Cherny: tooling craft (is the code ready for the CSV-only path?)

1. **MAJOR: a "full re-pull" in the same manifest downloads nothing old, and never refreshes the alerts report.**
   Evidence: `Store.is_done` skips any window already in the manifest whose file still hashes the same (W/strategies_export_bot.py:701-711).
   `run_live` filters those windows out (bot:1023-1027). The undated report gets the fixed key `site/alerts/all`
   (bot:231-232), so on Wed and Thu it is always "already done". PLAN steps 18-19 (PLAN:76-77) say "recruiters, alerts,
   registration (all full)", but in practice only the last open quarter is fetched again. That misses email changes on
   old records (R18, PLAN:110), alert cancellations, and closures of old jobs.
   Fix: add `--refresh REPORTS` to the bot. It ignores `is_done` for the named reports and stamps a `pull_id` into the
   key (`site/report/window@pull_id`). Alternatively, give every pull its own `--out`/`--r2-prefix` (`pull_2026-12-02`).
   The importer then reads only the latest pull's files. Add an offline test: re-run the alerts plan and assert it is
   downloaded again.

2. **MAJOR: overlapping windows create duplicate applications and break the reconciliation count.**
   1. Evidence: `record()` marks an entry superseded only when `window_start` is the same (bot:713-726).
      `reconcile()` adds up the rows of every non-superseded entry (bot:1067-1080).
   2. Both of the plan's new window shapes overlap the baseline grid (from 2005-01-01 in 3-month steps):
      1. The "12-month windows before 2020" pass (PLAN:76, :141) overlaps baseline windows that start in Apr, Jul and Oct.
      2. "profiles (delta since 27 Nov)" (PLAN:76) starts on 2026-11-27 and overlaps the baseline's last window, which
         includes 27 Nov.
   3. The Job Applications report has no application PK (REAL_HEADERS:188-197). `assign_application_keys` gives a
      second, identical row a **new** key (W/strategies_import.py:1053-1062), so every overlap becomes an extra
      application in D1. The employer sees a duplicate applicant.
   Fix:
   1. In `process()`, before `assign_application_keys`, drop source rows that match exactly on every cell. Keep real
      re-applications, which have a different date or different cells.
   2. Keep every delta on the 3-month grid; a delta then supersedes the baseline window cleanly.
   3. Run the 12-month pass only into a new manifest (finding 1).
   4. Add a test: feed two overlapping files and assert the application count does not change.

3. **MAJOR: reconciliation passes when there are no totals at all, and the totals source has not been switched.**
   1. Evidence: `NO_ADMIN_TOTAL` does not count as a failure (bot:1093-1095, `bad |= status in ("INCOMPLETE","MISMATCH")`).
      The bot exits 0 when the admin page shows no totals.
   2. Config still says `"source": "full_export_row_counts"` with `total_from_tables` (W/strategies_export_config.json:41-51).
      That source will never exist (PLAN:34).
   3. Go/no-go item 5 (PLAN:176) assumes the totals equal "admin-UI totals" that nobody has seen (config:2).
   Fix:
   1. Make `NO_ADMIN_TOTAL` fail with exit 4, unless the operator passes `--accept-no-total`, which is recorded in the
      reconciliation.
   2. Remove `--row-counts`, `totals_from_row_counts` and `total_from_tables`.
   3. After `--discover`, write each report's `total_regex`.
   4. If the admin page shows no count, the total comes from `--admin-totals`, typed from the admin search result
      count. Use an independent cross-check as well: the public board's live-job count compared with D1 live jobs
      (already step 19, PLAN:77).

4. **MAJOR: the overnight run dies the first time it has to log in again.**
   1. Evidence: when the bot gets HTML instead of a CSV, `download_one` logs in again (bot:1006-1009). `login()` then
      asks for a **new** emailed code (bot:836-843).
   2. `_read_code` waits 600 s for `--code-file`, then raises `Refusal`, which ends the run with exit 2 (bot:802-824, :1218).
   3. The code goes to debanjan@prodcraft.fyi (KD:9). So a session that expires at 02:00 stops the Wed-night pull
      until a person wakes up.
   Fix:
   1. Add a small poller on that mailbox (the Gmail API on the operator's account) that writes the newest code to
      `--code-file`.
   2. Add a wrapper loop that re-runs the bot on exit 2 or 5. The manifest makes re-runs safe.
   3. Name a person who is awake for Wed 17:00-03:00 as the backstop.

5. **MAJOR: the CV join by bare file name can attach one candidate's CV to another account.**
   1. Evidence: `f = cv_dir / cv_name`, a flat folder keyed by `CVName` (W/accounts_import.py:930, :946-947).
   2. Two holders with the same `CVName` ("CV.docx") both get the same file: one of them gets a stranger's CV, which
      is a personal-data breach.
   3. KD:11 lets Strategies choose "member's ID **or** email", but neither one is wired. The index loader is still only
      a plan task (PLAN:142).
   Fix:
   1. Add `--cv-index CSV`, mapping `CandidatePK` or email to a relative path. Join on `CandidatePK` first.
   2. Refuse with exit 3 when a `CVName` maps to more than one holder and no index is given.
   3. Report `cv_name_collisions` in `reconcile_accounts`.
   4. Any file over `CV_MAX_BYTES` (5 MB, accounts_import.py:56, :949) is counted only as `cv_bad_file`. Also list it
      in the manifest so it is ticketed, not lost.
   5. **This becomes a BLOCKER if the Sat 28 baseline shows duplicate `CVName` values.**

6. **MINOR: small loose ends.**
   1. `reconcile_jobs.py` also has `--expect-site-tag` (W/reconcile_jobs.py:623). PLAN:36 and :145 name only the
      importer; the flag must be left off the UK reconcile too, or the 8 sector domains' jobs show as missing.
   2. `--discover` saves only the landing page and the reports page (bot:1147-1166). The WA R1 "link map" survey
      (WA:53-56) needs a `--survey` mode: nav link paths only, depth 2, no values.
   3. Build the CV uploader (PLAN:142) on the bot's existing R2 SigV4 class (bot:552-660), not a new client.
   4. Production `CV_STORAGE = "attach"` (W/platform_worker/wrangler.toml:341) can stay. Imported CVs use
      `ACCOUNT_CV_STORE = "r2"` (wrangler.toml:355), so the `CVS` binding must exist before `release.py check-config`
      runs on Mon 30.

VERDICT: **AMEND**. The CSV path is close, but findings 1-5 are code changes that PLAN §5 (PLAN:140-145) does not list.
Add them to the Wed 25 tasks, with fixtures, before the first live login.

## Lens 2. Greg Brockman: execution and reliability (25 Nov - 6 Dec)

Critical path, day by day, and its float:
1. Tue 24: KD sent.
2. Wed 25: Keith forwards it to Paul.
3. Thu 26 to Mon 30 12:00: admin login (**zero float at Mon 30**).
4. Fri 27 to Mon 30 09:00: Diana opens the accounts.
5. Fri 27 / Mon night: baseline.
6. Sat 28 / Tue: import and real counts.
7. Mon 30: NS change and provisioning.
8. Tue 1 12:00: Resend verified.
9. Wed 2 17:00: go/no-go and re-pull.
10. Thu 3 06:00-08:45: delta; 09:00 switch.
11. Thu 3 by 18:00: CVs in R2.
12. Fri 4 17:00: last rollback.
13. Sun 6: Strategies off.

The two longest chains with no slack are admin login → baseline → counts → recovery list, and accounts → zone → NS →
Resend.

1. **MAJOR: go/no-go item 4 cannot be checked at the time it is scheduled.**
   PLAN:175 requires reconcile "on the baseline plus Wed delta" at Wed 17:00. But the Wed pull only starts at 17:00
   (PLAN:76), the same minute as the go/no-go (PLAN:75).
   Fix:
   1. At Wed 17:00, gate on the baseline plus a **Tue 1 night delta**.
   2. Move the Wed-delta check to the Thu 08:55 re-check, which already exists (PLAN:186).

2. **MAJOR: the Wed-night chain is never rehearsed or timed from start to finish.**
   1. The Tue 1 rehearsal covers rollback and CV upload only (PLAN:149). Nobody has timed pull → import → D1 apply →
      reconcile.
   2. The D1 apply time has never been measured. `accounts_import` writes every column of every holder to
      `account_profile_fields` (W/accounts_import.py:10-12), which is millions of rows for about 178k holders (PLAN:31).
   3. The 06:00-08:45 window (PLAN:77) leaves 2 h 45 min for a delta, a re-import and a reconcile.
   Fix:
   1. Treat the Sat 28 baseline as **Rehearsal 1**: time each stage and write the times down.
   2. Run **Rehearsal 2** on Tue 1 night: the exact Wed sequence into production D1.
   3. If the apply takes more than 90 min, emit SQL only for rows whose source hash changed since the last pull.
   4. Add "Wed sequence fits 17:00-03:00 and 06:00-08:45 on measured times" as a go/no-go item.

3. **MAJOR: one person is the single point of failure, and the CV export is not yet promised.**
   1. Debanjan receives the admin codes (KD:9), runs 17:00-03:00 and 06:00-12:00, and does the CV upload until 18:00.
   2. Strategies' single CV export depends on a developer whose time Paul has not yet confirmed (SOURCE_strategies:25-27).
   3. One illness, one dead laptop, or one missed code email breaks the switch.
   Fix:
   1. Set up a second operator, or a scheduled worker, with written run cards for each night step.
   2. Pick up codes automatically (Lens 1 #4).
   3. Run the bot from a cloud host, not the laptop.
   4. The CV fallback window (up to Fri 4 12:00, PLAN:78) is already right; confirm it with Paul in the Thu 26 answer.

4. **MAJOR: a rollback throws away what customers did on the new board.**
   1. Rollback restores the web records (PLAN:102, CUTOVER_RUNBOOK:178-182). Jobs posted or edited, applications made
      and accounts created on the new board between Thu 09:00 and the rollback have no way back to Strategies.
   2. Posting on Strategies has been frozen since Wed 17:00 (PLAN:74).
   Fix: add a rollback step to the runbook:
   1. Export the new-board jobs, applications and sign-ups from D1 as CSV.
   2. Rashieda re-keys the jobs in the Strategies admin; applications have already been mailed to employers.
   3. Lift the freeze on Strategies.
   4. Send one plain notice to the affected recruiters.
   5. Rehearse it on Tue 1 with the rollback drill.

5. **MAJOR: the only fallback after 6 Dec is asked for too late.**
   1. Keith ask 4, the extension, goes out only if Wed 2 fails, "the same evening" (PLAN:119, :186).
   2. Strategies cannot arrange servers in 3 days from an evening email, and R11 has "no second fallback" (PLAN:103).
   Fix: put it in the Keith block now as a conditional: "If we need it, could the old sites stay on until Sun 13 Dec?
   We would tell you by Wed 2 Dec." It costs nothing to ask and settles R11 early.

6. **MINOR: timing in the drafts does not match.**
   1. KD:24 says the Cloudflare account must be open "by Mon 30 Nov". PLAN:64 and :124 ask Diana for Fri 27. Change KD
      to "as early as possible, ideally Fri 27 Nov".
   2. If the login only arrives on Mon 30 12:00, discover, config, `verified:true` and the baseline all fall on Mon
      night. That leaves exactly one real run before Wed. Say so in PLAN step 4. The Wed 25 code tasks must pass
      offline on fixtures before then.

VERDICT: **APPROVE WITH CHANGES** (findings 1-5).

## Lens 3. Demis Hassabis: systems and long horizon (DNS, mail, sector domains, data after 6 Dec, month 1)

1. **BLOCKER: one bad bulk send can take down sign-in links, which locks everyone out.**
   1. **No live bounce or complaint intake.** Nothing in `platform_worker/src` writes to `mail_suppression`, and there
      is no Resend event webhook (grep for `INSERT ... mail_suppression`, `webhook` and `bounced`: none). Suppression
      covers imported rows only (listmail/suppression.js:1-9).
   2. **One shared domain.** List mail and sign-in links send from the same `send.` domain
      (D/build/CUTOVER_RUNBOOK.md:67-70).
   3. **No ramp.** `LIST_MAIL_DAILY_CAP = 95239` applies from day 1 (wrangler.toml:347), and no ramp or warm-up code
      exists in `listmail/` (grep `ramp|warm`: none). PLAN R5 (PLAN:97) promises a ramp that is not built.
   4. **Automatic re-confirm mails.** The Worker sends one "Keep your … job alerts?" mail to every pending imported row
      (listmail/alerts.js:10-12, :124) once `ALERTS_ENABLED = "1"` (wrangler.toml:342).
   5. Result: the first digests and re-confirms go to 2005-era addresses on a cold domain. The bounce spike puts the
      Resend account under review, sign-in links stop, and members are locked out.
   Fix, all before Thu 3:
   1. Use two Resend domains: `send.` for sign-in and application mail, and `alerts.` for list mail.
   2. Add a Resend webhook route that writes `mail_suppression` scope `all` on a hard bounce or complaint.
   3. Add a ramp flag that caps list mail at about 2k on day 1. It doubles daily only while the previous day's bounce
      rate is under 2% and complaints are under 0.1%, starting with the most recent `LastLoggedIn`.
   4. Keep re-confirm mail **off** at the switch (new flag `ALERT_RECONFIRM_ENABLED = "0"`).
   5. Test the "pause list mail" switch on Tue 1.

2. **MAJOR (legal; operator's call): the code sends the mail that WA says is unlawful.**
   1. WA:210-212 says an opt-in request to people with no recorded consent "is itself marketing" (Flybe, Honda).
   2. `alerts.js:124` sends exactly that ("Keep your job alerts?") to imported rows with no consent recorded.
   Fix: present the choice to the operator:
   1. Option A: no re-confirm mail. Pending alerts stay silent, and the member confirms in the account.
   2. Option B: send it, framed as a service notice with no promotion, after /redteam.
   Default is A until the operator rules. This also lowers the risk in finding 1.

3. **MAJOR: the alert volume breaks the large mailbox providers' sender rules.**
   1. `greenjobs.ie` has **no** DMARC record (D/build/dns/ZONE_INVENTORY_2026-11-20.md:162). `.co.uk` has `p=none`
      (ZONE_INVENTORY:45).
   2. Gmail's and Yahoo's bulk-sender rules (since Feb 2024) require SPF, DKIM, DMARC and one-click unsubscribe for
      anyone sending more than 5,000 a day. The planned alert volume is well above that (PLAN:46).
   3. One-click unsubscribe is already built (listmail/core.js:135).
   Fix:
   1. At step 8 (PLAN:66), add `_dmarc.greenjobs.ie TXT "v=DMARC1; p=none; rua=mailto:dmarc@…"`. With `p=none`,
      today's Hosting Ireland mail is unaffected.
   2. Add `rua` to `.co.uk`.
   3. Read the reports in week 1 before tightening anything.

4. **MAJOR: data held at Strategies after 6 Dec has no instruction, and KD is out of date.**
   1. KD:9-24 has no keep / return / delete instruction. WA:12 and :90-91 say "keep" is what turns 6 Dec "from a cliff
      into a soft date".
   2. Without a later "delete and confirm", Strategies holds the data of about 178k members indefinitely, which is a
      liability for the controller.
   3. KD:16-22 still lists 6 items as "does not move", but WA now routes parts of them:
      1. E41: through the staff inboxes (WA:196, :201).
      2. E34: through R3 and R9 (WA:170).
   4. KD also leaves out the R9 request: application attachments and concern-form uploads in the CV drop (WA:292).
   Fix: present two options to the operator for KD:
   1. A paragraph that says "keep everything until we confirm receipt, then delete it and confirm in writing"
      (Art 28(3)(g)), plus the suppression-list request framed as compliance (WA:225).
   2. Re-word the "does not move" list as "not in the reports; we are recovering what we can from GreenJobs' own
      mailboxes", and add the R9 line.

5. **MAJOR: the sector domains go dark or break HTTPS after 6 Dec unless decided now.**
   1. All 8 point at Strategies' redirect IP (PLAN:40).
   2. Cloudflare Bulk Redirects only act on hostnames proxied through a Cloudflare zone. That means 8 more NS changes at
      123 Reg, and none of them is in Diana's asks (PLAN:122-129).
   3. Registrar forwarding often does not serve HTTPS, so old `https://` links and search results would show errors.
   4. The domains also carry their own mail records (`include:secureserver.net`, ZONE_INVENTORY:55-124), which must be
      copied.
   Fix:
   1. Add the 8 domains as free Cloudflare zones at step 8, with every record copied.
   2. Diana moves their NS together with the two main domains on Mon 30.
   3. Bulk Redirects then go live on Thu 3, with path-level 301s.
   4. Keep the 123 Reg forward as the fallback only. Record the renewal dates and owner in ACCOUNTS.md.

6. **MAJOR: Strategies' old mail keeps running in month 1.**
   1. Strategies' own alert and expiry mails keep going out until 6 Dec. From Thu 3, members get two digests (old and
      new).
   2. `include:spf.strategiesuk.net` stays in both SPF records (ZONE_INVENTORY:33, :44), so Strategies can still send
      as GreenJobs after it has left.
   3. Old unsubscribe links are mapped only for `/membership-cancellation.asp` (W/ops/redirects.py:137; WA:222).
   Fix:
   1. One line in the Keith block: "please stop the sites' outgoing alert and expiry emails at 09:00 Thu 3 Dec".
   2. Map the old unsubscribe URL pattern before Thu 3, from one forwarded alert email.
   3. Remove the Strategies SPF include about Mon 14 Dec, once the DMARC reports show no Strategies traffic.
   4. Month-1 checklist:
      1. Daily D1 backup and one restore drill after the switch.
      2. Resend plan re-sized to the real volume (R6).
      3. Search Console re-verified and sitemaps submitted for both boards.
      4. Check `RATE_SIGNIN_PER_10MIN = "5"` per IP (wrangler.toml:358) against shared office or university IPs on switch day.

VERDICT: **AMEND**. Finding 1 is a lock-out path (BLOCKER) that the plan's R5 mitigation describes but the code does
not build.
