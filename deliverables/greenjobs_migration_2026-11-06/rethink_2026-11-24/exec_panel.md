# Executive panel (GreenJobs / Gaia Talent's own team), Tue 24 Nov 2026

Internal, never sent. Panel brief: `rethink_2026-11-24/PANEL_BRIEF.md`. Seats: CEO (Keith Molony, MD), CTO, CDO, CPO, each
reading as GreenJobs' own executive, not as ProdCraft. Paths are relative to `deliverables/greenjobs_migration_2026-11-06/`
(D) unless they start with `execution/` (W = `execution/gtm_client_workflows/greenjobs_redesign/`). PLAN =
`rethink_2026-11-24/PLAN_CONTINUITY.md`; WA = `rethink_2026-11-24/WORKAROUNDS_unmovable_data.md`; KD =
`outbound_2026-11-24b/EMAIL_KEITH_STRATEGIES.txt`. Every claim below was checked against the primary file named.

Severity: BLOCKER = a customer loses access, a board goes dark, data is silently lost, or a legal breach. MAJOR = a
likely customer-visible failure, an embarrassment, or an unowned dependency. MINOR = worth fixing, not gating.

## 1. CEO (Keith): would he accept this plan and these asks?

Short answer: he accepts the date and the admin-login ask. He would stop at the cost, at the number of things his two
staff are asked to do, and at a "does not move" list that a later email then partly reverses.

1. **MAJOR. The email bill may be 57 times what he was quoted, and he hears about it on Mon 30 Nov.**
   1. Evidence: the proposal and Diana's sent email say Resend is $20 a month (outbound_2026-11-24/EMAIL_DIANA_ACCOUNTS.txt:7;
      handover/ACCOUNTS.md:5). The sizing says the covering plan is Scale 2.5M at $1,150 a month
      (W/deploy/ENVIRONMENTS.md:223-248; PLAN:46). The plan raises it with Keith on Mon 30 Nov (PLAN:69, PLAN:120).
      DECISION.md:3 records that Keith "will not pay for a third-party service".
   2. The guess comes from a 7-row fixture (ENVIRONMENTS.md:226-229). The real figure is probably far lower: about 15
      hand-posted jobs a month means most daily digests are empty and never sent (ENVIRONMENTS.md:248).
   3. Fix: compute the real alert count and the real "digest with at least one new job" rate from the Sat 28 baseline.
      Tell Keith in the Wed 25 status, in one line, that the email plan is confirmed from real numbers on Sat 28 and
      that the default is to stay on the $20 plan, with alert digests capped to fit it and sign-in mail kept first.
      Never let him learn about a $1,150 option from an invoice. The price decision stays with the operator and Keith.
2. **MAJOR. The draft tells him six things "do not move", while the workaround file finds partial routes for four of them,
   and three asks that only he can send are missing from the same email.**
   1. Evidence: KD:16-23 lists screening answers, cover letters, extra users, saved jobs, form messages and passwords
      as not moving. WA:9-13 and WA:303-315 find partial or full routes for E11, E16, E34 and E41 (mail trails,
      `EditedBy`, the CV drop). The asks that have to reach Paul before Sun 6 Dec are WA:289-293: keep the data after
      switch-off (Art 28(3)(g)), send the suppression list, and put application attachments and concern uploads in the
      CV drop. None of them is in KD or in PLAN section 4 (PLAN:114-120).
   2. Keith would forward one block to Paul on Wed 25 and a second, contradicting block a day later. That costs him
      credibility with a supplier who has just said no.
   3. Fix: one block, sent once. Add three numbered lines to KD's block: (a) keep GreenJobs' data after switch-off
      until GreenJobs confirms it is returned, then delete it; (b) the unsubscribe and bounce list, so GreenJobs can
      honour opt-outs; (c) files uploaded with applications and with the concern form, in the same secure CV link.
      Rewrite "does not move" as "comes across in part", one line per item, and keep the outright "does not move" for
      passwords and saved jobs only. The wording of the Art 28 line is the operator's call (legal).
3. **MAJOR. The only full fallback for "no rollback after Sun 6 Dec" is asked of Strategies at 17:00 on Wed 2 Dec.**
   1. Evidence: PLAN:103 (R11, "no full mitigation"), PLAN:119 (Keith ask 4 goes out only if the Wed 2 go/no-go fails).
      Strategies needs developer time even for its own CV export (SOURCE_strategies_2026-11-24.txt:25). A Wednesday
      evening ask for a Monday extension gets no answer in time.
   2. Fix: put one conditional line in the block now: "If we need it, could the old sites stay up until Wed 9 Dec?
      We would tell you by 17:00 on Fri 4 Dec." It costs Keith nothing to ask early. Whether to pay for it is his and
      the operator's call.
4. **MAJOR. His two staff carry about 14 asks in 10 days, and the draft tells him "Diana has nothing to do".**
   1. Evidence: KD:9 ("Diana has nothing to do"). The asks named for Diana in PLAN:122-129 are six, two of them
      conditional (F-LOGIN, F-RESEND), plus the zone files (PLAN:66). The asks for Diana or Rashieda in WA are four
      more: forward one application email and one alert email with headers (WA:287-288), an inbox export (WA:196), and
      invoices (WA:253). Rashieda has the recovery list, the posts held during the freeze and the access emails on
      Thu 3 (PLAN:133-134).
   2. Fix: delete "and Diana has nothing to do" from KD:9. True as of today would be "nothing for Diana in this block".
      Send Diana one numbered list of everything she is asked for to 3 Dec, with dates, and send Rashieda the same.
      Name Debanjan as Rashieda's cover on Thu 3 for access tickets (`/admin/accounts`).
5. **MINOR. KD:24 says the account must be open "by Mon 30 Nov, as already planned", while PLAN:64 and PLAN:124 ask Diana
   for Fri 27.** Keith reads two dates. Fix: "ideally by Fri 27 Nov, at the latest Mon 30 Nov".
6. **MINOR. The draft does not name which company is the data controller.** Keith signs as MD of GreenJobs Ltd
   (SOURCE_keith_2026-11-23.txt:1; DECISION.md:86) but forwarded Paul's email under a Gaia Talent Ltd signature
   (SOURCE_strategies_2026-11-24.txt:1). An Art 28 instruction has to come from the company that holds the Strategies
   contract. Fix: the operator confirms the legal entity before the "keep" line goes into the block.

Would worry him most: the price, the reputational cost of a mass notice telling 178k members to "download your data"
(WA:99-105; see CPO 6), and having no way back after Sun 6.

**VERDICT: AMEND.** The date and the admin-login ask are sound. Merge KD and WA's asks into one block, add the early
extension line, and fix the Resend cost surprise and the Diana line before he sees it.

## 2. CTO: is the technical approach sound, and does GreenJobs own it afterwards?

Short answer: sound and well fenced (idempotent bot, header checks, reconcile gates, a rehearsed rollback). Ownership
after the switch is not yet real: the code and pipeline stay with ProdCraft, and the watchers the plan relies on are not
scheduled.

1. **MAJOR. The watchers and backups that R9-R11 rely on run on nobody's schedule.**
   1. Evidence: handover/RUNBOOK.md:35-37 ("Scheduling: **not yet done**... run them by hand"). PLAN:103 (R11 relies on
      a daily D1 backup to R2 and 10 days of daily checks), PLAN:85 ("uptime and DNS watchers").
      `uptime_probe.py` is meant to run every 5 min (RUNBOOK:42). Over 3-6 Dec it would run by hand.
   2. Fix: before the Wed 2 go/no-go, schedule `uptime_probe`, `dns_watcher`, `d1_backup` and `metrics` on GreenJobs'
      own account (a Cloudflare cron Worker, or GitHub Actions in GreenJobs' repo). Add "watchers scheduled and the
      first alert received" as go/no-go item 14.
2. **MAJOR. GreenJobs does not own the code or the deploy pipeline on 3 Dec.**
   1. Evidence: handover/ACCOUNTS.md:23 and :109-111 (the code is in ProdCraft's workspace repository; the GreenJobs
      organisation is "not yet done"). Production secrets live in GitHub environments of that repository
      (ACCOUNTS.md:66-68). PLAN has no step that moves the repository.
   2. The "fix forward" path after Fri 4 (PLAN:83) runs from ProdCraft's repository. If ProdCraft is unavailable,
      GreenJobs has a live site it cannot redeploy.
   3. Fix: put a dated step in PLAN section 2: GreenJobs GitHub organisation (Diana, a click guide) by Mon 30; the
      repository moved and the production environment re-created there by Mon 7 Dec at the latest. Until then the
      handover is partial, and the status should say so.
3. **MAJOR. Nobody can show the reconciliation is complete if the admin page shows no totals.**
   1. Evidence: nobody has seen the admin area (W/strategies_export_config.json:2, `verified:false`). The plan assumes
      the admin page shows totals that can be typed in (PLAN:34, PLAN:62, PLAN:176). If the page shows none, "100%
      reconciled" has no denominator.
   2. Missed check: the reports carry their own counts. Recruiters has `NoJobs`, `NoLiveJobs` and `NoApps` per company,
      Jobs has `NoApplications` per job, and Registration has `HasCV` and `HasJobsByEmail` per member
      (build/import/REAL_HEADERS_2026-11-19.json, Recruiters and Jobs keys). Sums across reports give a cross-check
      that does not depend on Strategies.
   3. Truncation: a date window that returns a round number of rows, or the same count as the previous window, may be
      a silent cap. Split it and pull again.
   4. Fix: add both checks to `reconcile_*` as WARN gates (see the metrics M-R7 and M-R8 below).
4. **MAJOR. A monthly Resend quota is shared by every email the account sends, so Worker caps cannot hold back mail for
   sign-in once the quota runs out.**
   1. Evidence: PLAN:69 and PLAN:98 ("Pro with alert digests capped to fit; sign-in/application mail reserved").
      wrangler.toml:329-350 sizes the daily caps for the Scale plan (`LIST_MAIL_DAILY_CAP` 95,239). Pro's 50,000 a month
      is the whole account's quota, sign-in links included (ENVIRONMENTS.md:248).
   2. Fix: if Pro is chosen, set `LIST_MAIL_DAILY_CAP` to (50,000 − projected transactional − 20% margin) ÷ 30, and add a
      quota guard that stops list mail at 80% of the month's quota. Test it on staging before Wed 2.
5. **MINOR. Import time for about 178k holders is not measured.** Every profile column becomes a row in
   `account_profile_fields` (W/accounts_import.py:10-12), so the Wed-night window (PLAN:76, ends 03:00) depends on a
   number nobody has. Fix: time the Sat 28 baseline import end to end and add "import ≤ 3 h" to the go/no-go.
6. **MINOR. The overnight pulls need an emailed sign-in code** (W/strategies_export_config.json:22-29). If the session
   expires at 01:00, the pull waits for Debanjan to be awake. Fix: measure the session lifetime during discover on
   Thu 26 Nov and plan the Wed-night run in chunks that fit inside it, with a named person on call.

**VERDICT: APPROVE WITH CHANGES.** The mechanics are sound. Items 1, 2 and 4 must be dated in the plan before go/no-go.

## 3. CDO: completeness, consent, retention, CV security, and what is lost

Short answer: the consent defaults are good (no newsletter without a recorded opt-in; account deletions never mailed).
The legal base for ProdCraft handling 178k people's data is not in the plan at all, retention is open, and the CV path
has a wrong-person risk.

1. **BLOCKER (legal). The plan pulls every member's personal data from Fri 27 Nov, and no data-processing agreement
   between GreenJobs and ProdCraft is recorded.**
   1. Evidence: DECISION.md:47 and :56 ("The contract and DPA with Keith. The data downloads wait on them"),
      STATUS_2026-11-21.md:109 (D10, blocked), handover/ACCOUNTS.md:117 (archive waits for the DPA),
      qa/ACCEPTANCE_CHECKLIST.md:41 (P16 blocked on "DPA signed"). PLAN never mentions a DPA. Its fallback at PLAN:67
      loads the baseline "into a scratch D1 on our account", which puts personal data on ProdCraft's account.
      WA:287-288 and :196 also ask for application emails and inbox exports to be sent to us.
   2. Fix: make "Art 28 DPA GreenJobs → ProdCraft signed" a hard dependency of PLAN step 7 and of the WA R3 forwards.
      It is the operator's call (legal), so present it as the one operator gate on Fri 27. Drop the "scratch D1 on our
      account" fallback. If GreenJobs' account is late, the baseline waits on an encrypted local volume, or the
      operator rules otherwise in writing.
2. **MAJOR. Where data lands before GreenJobs' storage exists is not specified.**
   1. Evidence: PLAN:65 says "CSVs to GreenJobs storage", but no GreenJobs storage exists until the account opens
      (handover/ACCOUNTS.md:14-18), and R2 is not in Diana's invite roles (PLAN:39). The bot only refuses a git
      checkout or `.tmp` (W/strategies_export_bot.py:147-160); it does not require encryption.
   2. Fix: one line in PLAN section 5. The baseline goes to an encrypted volume on the operator's machine, readable only
      by the operator, and moves to `greenjobs-backups` the day R2 opens. Delete the local copy after the copy's sha256
      matches the manifest, and log the deletion. The same rule covers the CV archive on Thu 3.
3. **MAJOR. A CV could be attached to the wrong person.**
   1. Evidence: KD:11 asks for files indexed "by the member's ID or email". The importer merges the same email across IE
      and UK into one account (W/accounts_import.py:9-11), and CandidatePK is per site
      (REAL_HEADERS: Registration `SiteTag`, `CandidatePK`, `CVName`). An email-only index can put a UK CV on a merged
      account's IE profile, or pick the older of two files.
   2. Fix: ask for the index as site + CandidatePK + file name (email only as a cross-check). Grade it with metric M-C3
      (0 orphans, 0 conflicts). Ask for the secure link to go to two named GreenJobs addresses, with an expiry. The
      sharing link stays GreenJobs', not ours.
4. **MAJOR. Retention is still undecided, and every holder back to 2005 is imported with no window.**
   1. Evidence: W/accounts_import.py:7-8 ("no retention window and no consent filter"), DECISION.md:48 ("Keith decides
      retention in writing"), STATUS_2026-11-21.md:61 (still open). WA:90-91 also asks Strategies to keep the data, with
      no end date.
   2. This is right for access at the switch, because the invariant says nobody loses access. Storage limitation
      (Art 5(1)(e)) still needs a written rule from the controller.
   3. Fix: ask Keith one question in the Wed 25 status, with a default: dormant accounts (`LastLoggedIn` more than N
      years ago) are told and then deleted after a date set by Keith; silence by a date keeps the default. Give the
      "keep" instruction to Strategies an end: until GreenJobs confirms it has the data, then delete and confirm in
      writing. Give the raw archive in R2 an access list and a destroy date.
5. **MAJOR. Alert consent: what the code does and what Keith is told do not match.**
   1. Evidence: KD:14 says "job alerts move". The code imports an alert as active only with recorded consent. Without
      it the alert is `pending` with one "Keep your job alerts?" mail. With an exported `Consent = 0` it is pending with
      no mail at all. Pending rows are deleted after 30 days and suppressed for good
      (W/accounts_import.py:13-16; W/platform_worker/src/listmail/alerts.js:8-12).
   2. WA:210-212 argues that a re-consent mail to people without consent is itself marketing (Flybe and Honda).
      Whether a confirm mail for an alert the person set up is a service message is a judgement nobody has recorded.
   3. Fix: record the ruling in DECISION.md (the operator's call). Count active, pending-with-mail and
      pending-without-mail from the Sat 28 baseline. Tell Keith in one line that alerts without recorded consent need
      one click to keep.
6. **MINOR. What is lost, and whether that is acceptable** (WA:303-315 checked against REAL_HEADERS):
   1. Acceptable: passwords (replaced by the sign-in link); saved jobs (short-lived); screening answers (they matter
      only while a job is live); alert frequency (there is no such setting).
   2. Acceptable if the routes run: cover letters, form messages and extra users, through the mail trail, the CV drop
      and the `EditedBy` rebuild. Credit history, rebuilt from invoices.
   3. Not acceptable without the default: the suppression list. The R10 default (WA:221, built) covers it, but the
      rule has to be checked on the Sat 28 data, WA:235-236.
   4. Not named anywhere: the link from an application to the person is by email and name only. Job Applications has
      no CandidatePK (REAL_HEADERS Job Applications: `JobPk`, `Name`, `CandEmail`). Applications from addresses that
      changed since cannot be linked to the account. Fix: report the unlinked count (M-R4) and show those applications
      under the job, not the person.

**VERDICT: AMEND.** Item 1 is a legal blocker the operator must close or rule on before Fri 27. Items 2-5 are one line
each in the plan.

## 4. CPO: recruiters and candidates on and after 3 Dec

Short answer: posting continuity is well covered (freeze route, delta, comparison with the public board, Rashieda's
morning). Account continuity has three quiet gaps: sign-ups during DNS propagation, alerts that need one click, and
recruiters who knew only their username.

1. **BLOCKER. Accounts created or changed on Strategies during DNS propagation are never pulled.**
   1. Evidence: the final delta runs 06:00-08:45 Thu (PLAN:77), and the web records switch at 09:10 (IE) and 10:15 (UK)
      (PLAN:79). Until resolvers expire the old values, some visitors still reach Strategies, which "still serves until
      6 Dec" (PLAN:100). The Fri 4 re-pull covers applications only (PLAN:82). A person who registers, sets an alert or
      changes their email on the old site on Thu 3 has no account on the new one.
   2. Fix: make PLAN step 24 the same set as step 19 (registration, recruiters, alerts, jobs, applications, each since
      Thu 06:00), on Fri 4 at 09:00 and again on Sat 5. Reconcile after each. The cost is a few downloads.
2. **MAJOR. Recruiters who sign in with a username today may not know which email is on their account.**
   1. Evidence: recruiters sign in by username today (PLAN:29; DATA_INVENTORY:91). The new page asks only for an email
      (qa/evidence/signin_link_only_2026-11-24.md:5). The page gives one answer for every unknown address, to prevent
      enumeration (W/platform_worker/src/accounts/routes.js:6). A recruiter who types a colleague's address sees "check
      your email" and nothing arrives.
   2. Fix: on the sign-in page, "Use the email address of your GreenJobs account, not your old username." For every
      recruiter with a live job or a post in the last 90 days (count from Sat 28), Rashieda tells them by Tue 1 Dec
      which address is on their account. Track "link requested for an unknown address" (M-S4) through Fri.
3. **MAJOR. Some alert subscribers stop getting alerts after the switch, and nobody is told.**
   1. Evidence: CDO 5. Pending alerts need one click; those with `Consent = 0` exported get no mail at all, and after
      30 days the alert is deleted (alerts.js:8-12). From the candidate's side, "my daily email stopped".
   2. Fix: the account page already shows "waiting for your confirmation" (routes.js:313). Add a banner on first sign-in
      when an alert is pending, and count the pending alerts that expire (M-M5). Keith hears the figure, not a surprise.
4. **MAJOR. The first-contact plan for 178k members contradicts itself.**
   1. Evidence: PLAN:97 (R5: "no bulk confirm mails at the switch"; alerts ramp) and WA:223 (R12: a staged service
      notice to all account holders 3-5 Dec) and WA:278 (send a notice at or before the switch). Together with about
      62,000 sign-in links in switch week (ENVIRONMENTS.md:248), this mail comes from a new domain with no reputation.
   2. Fix: decide once. At the switch, explain on the site (home banner, the sign-in page, and a redirect from the old
      login URLs, already built, PLAN:177). After 48 hours of clean bounce figures, send the service notice in batches,
      newest `LastLoggedIn` first, and pause if M-M1 goes WARN. Keith approves the text through /redteam.
5. **MAJOR. One person covers every human route on Thu 3.**
   1. Evidence: Rashieda posts the frozen jobs, answers access emails and works the recovery list (PLAN:133-134;
      NOTICE_CHM_v2.txt:7,9). The only fallback is Debanjan posting (PLAN:109).
   2. Fix: name Debanjan as second responder for `/admin/accounts` tickets on 3-4 Dec, with a target of reply within 2
      working hours (M-S3). Diana is the backup poster, if Keith agrees.
6. **MINOR. A mass "download your data before 6 Dec" notice would cause the alarm it is meant to avoid.**
   1. Evidence: WA:99-105 (R6, to members), WA:300-301.
   2. Fix: limit R6 to CHM Recruit, Mattinson and Gaia, the self-posting firms (REVIEW_2026-11-16_keith_answers.md:21),
      in Rashieda's existing thread. No member-wide notice.

Also checked and fine:
1. Old login URLs land on `/{site}/account/` (PLAN:177).
2. About 1,200 old URLs get 301s (DECISION.md:23).
3. Applications keep a cover note on the new board (W/platform_worker/src/routes/apply.js:91).
4. Jobs posted on Strategies after the freeze are caught by the delta and the public-board diff (PLAN:77).

**VERDICT: AMEND.** Item 1 is a one-line fix that closes an access gap. Items 2-5 make "seamless" true for the people
most likely to write in.

## 5. Metrics and evals, Wed 2 to Fri 4 Dec

Rules:
1. Every metric is graded by a script, never by eye. Each one is PASS, WARN, FAIL or UNMEASURED, and UNMEASURED is
   never a pass (RUNBOOK:58).
2. Machine output goes to the ops state directory in GreenJobs' storage as JSON, and onto the existing status page
   `status/status.html` (W/ops/metrics.py), which the operator reads hourly on 3 Dec.
3. Keith's daily status keeps its fixed form (where we stand / built / left / tomorrow; no counts or debug, CLAUDE.md
   output contract). A FAIL that touches customers is told to Keith the same day in plain words (RUNBOOK:164). Adding
   figures to his email needs the operator's word.
4. Roll-up: any FAIL in sections A, S or P before Fri 4 17:00 is checked against the rollback triggers
   (CUTOVER_RUNBOOK:178). A WARN opens a ticket the same day.

### A. Reconciliation (when: Wed 2 23:00, Thu 3 08:55, Fri 4 09:00 and 17:00, Sat 5)

| # | Metric | Source | PASS | WARN | FAIL |
|---|---|---|---|---|---|
| M-R1 | Account holders per site: distinct CandidatePK in Registration = imported + deleted-by-holder + needs_recovery with a ticket | `reconcile_accounts.py` exit code + JSON | missing 0, exit 0 | none | any missing, or a needs_recovery without a ticket |
| M-R2 | Employers: distinct ClientPK in Recruiters = employers imported; each has ≥ 1 sign-in email or a ticket | `reconcile_accounts.py` | 0 without a route | none | any without a route |
| M-R3 | Jobs: D1 live jobs = admin live total = scrape of the live public board (diff by JobPK) | `reconcile_jobs.py --jobs-csv` + board scrape | diff 0 both ways | admin total missing (UNMEASURED) and scrape diff 0 | any diff |
| M-R4 | Applications: rows = admin total; % linked to an account by email; applications made on Strategies Thu-Fri loaded | `reconcile_jobs.py` + delta manifest | equal; delta loaded | unlinked > 5% (shown under the job) | rows missing |
| M-R5 | Alerts: Jobs By Email rows = active + pending (mail) + pending (no mail) + over the cap of 10 | `accounts_import.py` summary | sums exact | `HasJobsByEmail=1` with no row > 1% | sums differ |
| M-R6 | Deltas: registration, recruiters and alerts since Thu 06:00 loaded on Fri 09:00 and Sat (CPO 1) | delta manifest | loaded, reconciled | none | not run |
| M-R7 | Cross-report check: Σ Recruiters.NoJobs vs Jobs rows; Σ Jobs.NoApplications vs Applications rows; Σ HasCV vs CV index | new check in `reconcile_*` | within 0.5% | 0.5-2% (explained in a note) | > 2% |
| M-R8 | Window coverage: manifest windows continuous from 2005-01-01 to the cut, 100% header match, no window at a round or repeated count | `strategies_export_bot` manifest | no gap, no suspect window | suspect window re-split and re-pulled | gap or header mismatch |

### C. CVs (when: Thu 3 10:00 to Fri 4 17:00, every 2 h)

| # | Metric | PASS | WARN | FAIL |
|---|---|---|---|---|
| M-C1 | Files received per site vs Σ `HasCV=1` | ≥ 99% | 95-99% (listed to Keith for Strategies) | < 95% |
| M-C2 | Files in R2 with sha256 equal to the archive | 100% by Thu 18:00 | 100% by Fri 12:00 | below 100% at Fri 17:00 |
| M-C3 | Index mapping on site + CandidatePK: orphans (no account) and conflicts (two files for one key) | 0 and 0 | orphans ≤ 0.5%, ticketed | any conflict |
| M-C4 | Local copies deleted after verification; deletion logged | logged | none | a copy remains on Sat 5 |

### S. Sign-in (when: 3 Dec 09:00 to 4 Dec 18:00)

| # | Metric | Source | PASS | WARN | FAIL |
|---|---|---|---|---|---|
| M-S1 | Synthetic sign-in, hourly: test candidate and test recruiter per site, to Gmail, Outlook and one company mailbox. Link in the inbox (not spam) within 2 min; sign-in succeeds | probe + mailbox check | 100% | one miss | two misses in a row (rollback trigger check) |
| M-S2 | Real completion: sign-in links used ÷ links requested, per hour | D1 sign-in token table (counts only) | ≥ 70% | 50-70% | < 50% |
| M-S3 | Access tickets: opened, closed, median time to first reply | `/admin/accounts` tickets | median ≤ 2 working hours | ≤ 4 h | > 4 h, or any open past 1 working day |
| M-S4 | Links requested for unknown addresses ÷ all requests (sign of username or email confusion) | Worker counter | ≤ 10% | 10-25% | > 25% |

### M. Mail (when: hourly on 3 Dec, then every 4 h)

| # | Metric | PASS | WARN | FAIL |
|---|---|---|---|---|
| M-M1 | Hard bounce rate per stream (transactional, list), from Resend events | < 2% | 2-4% (slow the list ramp) | > 4% (pause alerts) |
| M-M2 | Complaint rate | < 0.1% | 0.1-0.3% | > 0.3% (pause list mail) |
| M-M3 | Application mail: every application has a delivered event within 10 min; none undelivered after the 48 h retry | 100% | delayed but delivered | any lost (rollback trigger) |
| M-M4 | Quota: month-to-date sends and the month-end projection vs the plan quota | projection < 80% | 80-100% (list cap lowered) | > 100% with sign-in mail sharing the quota |
| M-M5 | Alerts: first digest Fri 4 07:00 sent = expected matches; pending alerts with no confirmation (count) | equal | pending > 30% of imported | digest not sent |
| M-M6 | Inbound mail and DNS: MX, SPF and DKIM byte-equal to the inventory; hourly test mail to info@ on both domains arrives | all | one late | one lost, or a record changed |

### P. Posting and availability (when: probe every 5 min; synthetic posting 3 Dec 10:30 and 14:00, 4 Dec 09:00)

| # | Metric | PASS | WARN | FAIL |
|---|---|---|---|---|
| M-P1 | Synthetic post → on the board ≤ 15 min → edit → close (410) → reopen, per site | all steps | one step slow | any step fails |
| M-P2 | Freeze backlog: jobs emailed to Rashieda = jobs live by Thu 12:00 | equal | live by 17:00 | any not live on Fri |
| M-P3 | Self-posting recruiters (CHM, Mattinson, Gaia) signed in and posted or edited at least once by Fri 17:00 | all | one not yet (contact by phone or email) | one blocked |
| M-P4 | Uptime of both boards and the 8 sector domains (`uptime_probe.py`) | ≥ 99.9%, no gap > 5 min | gap 5-30 min | gap > 30 min (rollback trigger) |
| M-P5 | Apply 5xx rate; p95 for apply, list, job and search vs staging (575 / 194 / 719 / 717 ms, HANDOFF Live state) | < 0.5%; p95 ≤ 1.5× staging | ≤ 2%; ≤ 2× | worse |
| M-P6 | Old URLs: a sample of 200 of the 1,200 redirects plus `candLogin.asp` / `clientLogin.asp` return 301 to the right target | 100% | ≥ 98% (fixed the same day) | < 98% |

### Exit criteria for the switch window (Fri 4 Dec 17:00, last rollback decision)

1. Sections A, S and P are all PASS, or WARN with a named fix.
2. C is PASS or WARN.
3. M has no FAIL.
4. The status page shows no UNMEASURED item.
5. Anything else is decided by the operator and Keith before 17:00 and recorded in DECISION.md.

## 6. Panel summary

1. CEO: **AMEND.** MAJOR: Resend cost surprise; one block, not two (add keep, suppression and attachments, and soften
   "does not move"); ask for the extension now; Diana's load and the "nothing to do" line.
2. CTO: **APPROVE WITH CHANGES.** MAJOR: watchers and backups not scheduled; GreenJobs does not own the repo or the
   pipeline; no completeness proof if the admin page has no totals (use the report columns that carry counts); the
   Resend quota is shared.
3. CDO: **AMEND.** BLOCKER: no GreenJobs→ProdCraft DPA before the Fri 27 pull, and a fallback on ProdCraft's account.
   MAJOR: interim storage; CV index by site + CandidatePK; retention rule; alert-consent ruling.
4. CPO: **AMEND.** BLOCKER: accounts created during DNS propagation are never pulled. MAJOR: username to email
   confusion; alerts that silently need a click; first-contact plan contradicts itself; one person covers Thu 3.
