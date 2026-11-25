# GreenJobs cutover plan v2 (after the 24 Nov panel review), Tue 24 Nov 2026

Internal, never sent. Replaces `rethink_2026-11-24/PLAN_CONTINUITY.md` (v1) where they differ; v1 facts 1-7 and 9-19 still
hold. Paths are relative to `deliverables/greenjobs_migration_2026-11-06/` (D); `W/` = `execution/gtm_client_workflows/greenjobs_redesign/`.
Panels: `panel_A.md` (PA), `panel_B.md` (PB), `panel_C.md` (PC), `panel_D.md` (PD), `exec_panel.md` (PX), all in
`rethink_2026-11-24/`. Drafts being written in parallel by other workers (read, not edited here):
`outbound_2026-11-25/EMAIL_KEITH_DECISIONS.txt` (KE), `EMAIL_DIANA_UPDATE.txt` (DE), `EMAIL_RASHIEDA_COVER.txt` (RE),
`DPA_GREENJOBS_PRODCRAFT.md` (DPA).

**Operator rulings (24 Nov, DECISION.md "Operator rulings (24 Nov)").**
1. Thu 3 Dec is fixed. Late inputs no longer move it; we switch with the fallbacks below.
2. Items that cannot move after the workaround search are N/A with the workaround noted, out of the 97% denominator.
3. Invariant: seamless for every customer, no dark site, no loss of access.
4. A GreenJobs-ProdCraft data processing agreement is signed by Thu 26 Nov **before any download** (operator drafts: DPA).
5. Keith decides three things this week: (a) email sending setup and cost; (b) alert subscribers with no recorded consent;
   (c) Strategies standby past Sun 6 Dec plus keep-then-delete of GreenJobs' data, else Cloudflare rollback only.

**Code worker, in parallel (status: in progress; each item is "fixed in code" below only once merged and the suite is green):**
C1 password sign-in off in production; C2 no re-confirm mail (imported subscriptions held pending Keith b);
C3 `Pending` recruiters can post; C4 sign-in page help copy; C5 bot re-pull/refresh; C6 dedupe of identical source rows;
C7 reconcile fails without totals, plus report-carried cross-checks; C8 re-login checkpoint; C9 CV match by site +
CandidatePK; C10 delta re-pull of accounts/profiles 3-6 Dec; C11 separate transactional and alert senders with caps,
ramp and bounce/complaint suppression; C12 no `--expect-site-tag` on UK.

## 1. Corrections to v1 and to WA (auditor notes, checked against source 24 Nov)

| # | Was | Now (evidence) |
|---|---|---|
| 1 | WA:77 `AppLink` at RH:153 | RH:154 (IE), RH:349 (UK) (`build/import/REAL_HEADERS_2026-11-19.json`) |
| 2 | v1:4 day-for-day rule at HANDOFF:19, DECISION:90 | HANDOFF_2026-11-23.md:20 and rethink_2026-11-20/DECISION.md:90 and :101; superseded by DECISION.md "Operator rulings (24 Nov)" 1 |
| 3 | Auditor: "INV:55 has no checkbox list" | Verified: INV:55 does carry it (`/recruiter-zone-advertising-form.asp` checkboxes `bannerAd, emailCamp, companyProfile, featEmployerBtn, featuredJob, jbeAlert, weeklyJob, sponsorOpp, newsJobWeek, weeklyNews, membership`). WA:34's citation stands |
| 4 | WA:70 "SRC-diana:39"; WA:36 "SRC-diana:43" (file has 11 lines) | Gaia posts its own jobs: SOURCE_diana_2026-11-19.txt:5. Jobs By Email has 13 columns: SOURCE_diana:3 and :9 |
| 5 | v1:40 "same apex IP on the 8 sector domains" | Corrected (DNS over HTTPS, cloudflare-dns.com, 24 Nov 11:01 UTC): apex A 212.250.3.80 on **6 of 8** (conservation, ecology, environmental, renewableenergy, wind, solar); wastejobsuk.com and waterjobsuk.com have **no apex A**; `www.` of all 8 is a CNAME to `www-greenjobs-co-uk.cname.strategiesuk.net` (64.253.47.65). `renewablejobsuk.com` is NXDOMAIN (status 3) and is not one of the 8 (guides/123reg.md:6). The auditor's "7 of 8" is corrected to 6 of 8 apex, 8 of 8 www |
| 6 | v1:40-41 PTR "24 Nov" without evidence | Same DoH run: `80.3.250.212.in-addr.arpa PTR www-redirection.strategiesuk.net.`; `13.232.43.185.in-addr.arpa PTR jade.webhostingireland.ie.`; `mail.greenjobs.co.uk A 185.43.232.13`. Command: `curl -s "https://cloudflare-dns.com/dns-query?name=<name>&type=<A or PTR>" -H 'accept: application/dns-json'` |
| 7 | v1 fact 8 "password sign-in off" | Resolved: production sign-in is link-only (C1, commit 203afed8) |
| 8 | v1 fact 20 "CVs ride on the mail only" | Imported CVs use `ACCOUNT_CV_STORE = "r2"` (wrangler.toml:355); the `CVS` R2 binding must exist before `release.py check-config` (PD L1.6.4) |
| 9 | v1 step 24 re-pulls applications only | Step 24 re-pulls registration, profiles, recruiters, alert sign-ups, jobs and applications since Thu 06:00, on Fri 4, Sat 5 and Sun 6 early (section 3) |
| 10 | Weekly newsletter subscribers (E42, P15) absent from v1 | No report holds them (W/accounts_import.py:133-134). Built from Registration `Marketing` / `Consent` = 1 and Profile `bnew_marketingVal` = 1 (recorded opt-in only, R10); task T9; sent on the bulk stream under Keith (a), never before the ramp clears |
| 11 | v1 Keith ask 4 only if Wed 2 fails; E27 listed N/A-able | Extension asked now (Keith c). E27 is re-scoped (route: emailed link), not N/A |
| 12 | exec_panel "33-metric spec" (brief) | Corrected: exec_panel.md section 5 holds **28** metrics (A 8, C 4, S 4, M 6, P 6). Kept unchanged, see section 7 |

## 2. Every BLOCKER and MAJOR, with its resolution

Resolution types: **CODE** (code worker item Cn, or task Tn in section 5); **PLAN** (changed here); **ASK** (to the
person named, section 4); **OP** / **KEITH** (decision); **RISK** (accepted, with reason).

### BLOCKERs (8 findings, 4 distinct issues)

| ID | Finding | Resolution |
|---|---|---|
| PA L1.1 | Resend plan, caps and "sign-in reserved" fallback rest on a 7-row guess; Pro quota is exhausted by sign-in mail alone | CODE C11 (separate senders, per-stream caps, ramp) + T5 (quota guard: list mail stops at 80% of the month) + ASK Diana row counts now (no data, no DPA needed) + KEITH (a) by Mon 30. Default until (a): transactional stream only, alerts held |
| PA L3.1 | Chain A: quota exhaustion locks people out | Same as PA L1.1; production caps re-sized to the plan Keith picks, never left at Scale size on a Pro account (go/no-go 3) |
| PA L3.2 / PD L3.1 | Chain B: bounce spike on a cold shared domain suspends sign-in mail; no live bounce intake, no ramp, auto re-confirm mails | CODE C11 (two sending domains: `send.` transactional, `alerts.` list; Resend webhook writes `mail_suppression`; ramp ~2k day 1, doubling only while bounces < 2% and complaints < 0.1%, newest `LastLoggedIn` first) + C2 (re-confirm off). PLAN: "pause list mail" switch tested Tue 1 (go/no-go 3) |
| PA L2.1 / PC L2.1 / PX CDO1 | No GreenJobs-ProdCraft DPA before downloads; "scratch D1 on our account" fallback | OP ruling 4: DPA drafted (DPA, operator checks entity and SIRET flags), Keith signs by Thu 26. PLAN: hard dependency of every download, import, CV and mailbox step (steps marked [DPA]); scratch-D1 fallback **dropped**; until GreenJobs R2 exists data sits on an encrypted volume on the operator's machine (section 5 T11). Row counts (no data) are allowed before it. If unsigned Fri 27 09:00: baseline slips to Mon 30 night at the latest (zero float); unsigned Mon 30 12:00 = release blocker, operator rules in writing |
| PX CPO1 | Accounts created or changed on Strategies during DNS propagation never pulled | PLAN step 24 = full delta set (registration, profiles, recruiters, alerts, jobs, applications) Fri 4 09:00, Sat 5, Sun 6 early; reconcile after each (metric M-R6). CODE C10 |

### MAJORs

| ID | Finding | Resolution |
|---|---|---|
| PA L1.2 | 3-10 h and ~880 downloads are arithmetic; undated Jobs By Email cannot be batched | PLAN: at discover, time one window per report and the full Jobs By Email per site; Wed-night budget from those times; if Jobs By Email times out, split by the search field (SOURCE_strategies:14) and decide before Wed 2. Adaptive windows (PB L1.4) in T3 |
| PA L1.3 | Date filter meaning assumed; deltas depend on it | PLAN: discover records which date each report filters on. If creation date: jobs and profiles re-pulled in full Wed night (profiles in quiet hours) via C5 `--refresh`; public-board diff made two-way (live on D1, gone from old board = close on D1) |
| PA L1.4 / PD L1.3 / PX CTO3 | Admin-UI totals assumed; reconcile exits 0 with no totals | CODE C7 (NO_ADMIN_TOTAL fails unless `--accept-no-total` is recorded; cross-checks Σ Recruiters.NoJobs vs Jobs, Σ Jobs.NoApplications vs Applications, Σ HasCV vs CV index; round/repeated window counts re-split): metrics M-R7, M-R8 |
| PA L1.5 | Recruiter email coverage, HasCV, CV count/size unknown | ASK Diana row counts (Recruiters ~2,034 rows, REVIEW:24); ASK Strategies via Keith: CV count and size per site (KE block 3) |
| PA L2.2 | Production password sign-in on | Resolved by C1 (commit 203afed8) |
| PA L2.3 / PB L3.1 / PC L1.1 / PC L2.2 / PX CEO2 / PD L3.4 | Keith draft sells a six-item loss list WA already shrank; overstates what moves; omits CV-drop ride-along, CV count, keep | PLAN: KE already restructures ("move" / "recovered another way, or not carried"). Remaining deltas for KE's owner in section 4.1. The old draft `outbound_2026-11-24b/EMAIL_KEITH_STRATEGIES.txt` is superseded and not sent |
| PA L2.4 / PB L2.3 / PC L2.3 / PD L3.2 / PX CDO5 | Importer sends a re-consent mail to alert rows without recorded consent (WA:210-212 calls it marketing) | CODE C2 (held, no mail) + KEITH (b). Until (b): held subscriptions stay silent; the account page shows "waiting for your confirmation" (routes.js:313). Ruling recorded in DECISION.md when Keith answers |
| PA L2.5 | WA scope creep crowds the 9-day path | PLAN: before 3 Dec only zero-build checks: one forwarded alert email and (after DPA) one application email, the forms question, opt-out count, `CVAccess` check, link map from `--discover` (no crawler). R1 crawler, R12 notice, credit-history rebuild, R6 notice, paid extract: after 7 Dec, and only if Keith (c) "keep" is granted |
| PA L3.3 | Chain C: login late, baseline late, go/no-go fails | PLAN: F-LOGIN question goes to Diana now (DE delta 1), not on Thu 26; F-LOGIN trigger Fri 27 09:00 (PC L3.6), hard latest Mon 30 12:00. Staff-run download remains the DPA-blocked fallback (into GreenJobs storage only) |
| PA L3.4 | Chain D: single CV export lost or unusable | ASK Strategies via Keith: count and size before delivery, sample index Wed 2, keep source files until we confirm receipt (KE 3 + (c)); PLAN: download and count the same hour; members active after the cut use "upload on apply" |
| PA L3.5 / PC L1.3 / PD L2.5 / PX CEO3 | Standby extension asked too late (R11 "no full mitigation") | KEITH (c) asked this week (KE decision 3, block 7). If refused: RISK accepted, Cloudflare rollback (Worker/Pages versions, D1 time travel, drilled 4.4-11 s) is the only path after Fri 4 17:00 |
| PB L1.1 / PD L1.4 / PX CTO6 | Overnight run stalls on an emailed re-login code | CODE C8 (re-login checkpoint) + T1 (code fetcher on debanjan@prodcraft.fyi via Gmail API, sender learned at discover; wrapper re-runs on exit 2/5; dry run on first login). PLAN: session lifetime measured at discover; bot runs on the operator's own computer (DPA 8.2; PD L2.3 superseded); on-call named (section 3) |
| PB L1.2 | Rashieda asked to type addresses the data suggests | T6: recovery list scripted as "recruiter, proposed address (last live job `Email`), evidence"; Rashieda answers yes / no / other; attach only through the verified-recovery link (admin.js:93-121). Capped to recruiters with a live job or a post in 12 months (PC L3.4) |
| PB L1.3 | Email-trail forward needed, not asked | ASK Diana (DE 3): alert email now, application email after the DPA |
| PB L2.1 / PX CPO2 | Sign-in dead end for former username users | CODE C4 + PLAN: Rashieda's recovery list (T6) tells every active recruiter which address is on the account by Tue 1; metric M-S4 tracks unknown-address requests |
| PB L2.2 | Imported `Pending` recruiters cannot post | CODE C3 + PLAN: Sat 28 count of `Pending=1` with a job live or created in 90 days (go/no-go 7); correct CUTOVER_RUNBOOK:227 E6 |
| PB L2.4 | "Apply with my CV" disabled until CVs land | T7 (copy while `account_cvs` is empty for a `HasCV` holder: "Your CV from the old site is being moved and will appear here by Fri 4 Dec. You can upload one now to apply today.") |
| PB L3.2 / PC L3.5 / PX CPO6 | R6 self-rescue notice cannot work, alarms members | PLAN: dropped. CHM and Mattinson already have v2 notices |
| PB L3.3 / PA L2.6.1 / PD L2.6.1 / PX CEO5 | Two account deadlines to the client | PLAN: one date everywhere: "by Fri 27 Nov if you can, Mon 30 Nov at the latest" (DE 1 already says it) |
| PC L1.2 | Forward to Paul carries none of the free asks | ASK Strategies via Keith: attachments and concern uploads in the CV drop, count/size, stop old alert mails, suppression list (KE block 2, 3, 5, 6; deltas 4.1) |
| PC L1.4 | Keep / suppression / paid extract not presented as a decision | KEITH (c) covers keep-then-delete; suppression list is a free compliance ask in the block; paid extract dropped before 6 Dec (RISK: E11/E37 are N/A with workarounds, so nothing gating depends on it) |
| PC L2.4 / PD L3.6 | Two alert senders and a dead old unsubscribe link Thu 3 to Sun 6; Strategies can still send as GreenJobs via SPF | ASK Strategies via Keith: stop the old sites' alert and expiry mails at 17:00 Wed 2 (KE 5, add "and expiry"); T8 maps the old unsubscribe URL from the forwarded alert email and sends any unknown legacy URL with an unsubscribe-like path or query to a suppression page, never a 404; PLAN: remove `include:spf.strategiesuk.net` around Mon 14 Dec once DMARC reports show no Strategies traffic |
| PC L2.5 | CV transfer security is one phrase | PLAN step 22 checklist: link expiry ≤ 72 h, password by a separate message, files go from Strategies' link straight into GreenJobs R2 (bot on the operator's own computer streaming to R2, no local copy; DPA 8.1), sha256 manifest, Strategies deletes its copy after our receipt unless Keith (c) says keep |
| PC L3.1 / PX CEO4 | Diana handed ~10 asks while Keith is told she has nothing to do | PLAN: one combined Diana email (section 4.2), conditionals held until their trigger; invoices ask dropped; "Diana has nothing to do" deleted (KE already omits it) |
| PC L3.2 | Three same-day reversals sent piecemeal | PLAN: KE carries the one day-for-day correction; everything else in v1 section 7 goes once, in the Wed 25 status, as a short "What changed" block |
| PC L3.3 / PD L2.3 / PX CPO5 | One human on 2-4 Dec; rollback needs two checkers and Keith's speed | PLAN section 3: named second checker per step; rollback rule pre-approved by Keith inside decision (c) (silence by Fri 27 = approval, as for sign-off); rest block 03:00-06:00 Thu with the bot alerting on failure; Debanjan second responder on access tickets 3-4 Dec |
| PC L3.4 | Rashieda's Thu 3 cover unconfirmed; one day for an unknown list | ASK Rashieda (RE 1 and 2, deltas 4.4); list capped (T6) |
| PD L1.1 | "Full re-pull" in the same manifest downloads nothing old; alerts never refreshed | CODE C5 (`--refresh REPORTS`, `pull_id` in keys); offline test re-runs alerts and asserts a download |
| PD L1.2 | Overlapping windows duplicate applications | CODE C6 (drop exact-duplicate source rows before `assign_application_keys`); PLAN: every delta stays on the 3-month grid; 12-month pass only into a new manifest |
| PD L1.5 / PX CDO3 | CV join by bare file name can attach a stranger's CV | CODE C9 (site + CandidatePK; refuse on `CVName` collision without an index; `cv_name_collisions` reported; files > 5 MB listed as `cv_bad_file` and ticketed). ASK Strategies: index = site + CandidatePK + file name (KE 2 says "site and member ID": keep). Becomes a BLOCKER only if Sat 28 shows duplicate `CVName` and C9 is not merged |
| PD L2.1 | Go/no-go item 4 cannot be checked at 17:00 Wed | PLAN: Wed 17:00 gates on baseline + **Tue 1 night delta**; the Wed delta is checked at Thu 08:55 |
| PD L2.2 / PX CTO5 | Wed-night chain never timed; D1 apply time unknown | PLAN: Sat 28 baseline = Rehearsal 1 (time each stage); Tue 1 night = Rehearsal 2 (exact Wed sequence into production D1); if apply > 90 min, T10 emits SQL only for changed source hashes; go/no-go 15 |
| PD L2.4 | Rollback throws away what customers did on the new board | T12 + PLAN: rollback step exports new-board jobs, applications and sign-ups from D1 as CSV into R2 (`greenjobs-archive/rollback/`), sent to staff as a working list (DPA 8.4, deleted within 7 days), Rashieda re-keys jobs in the Strategies admin (applications were already mailed), freeze lifted, one plain notice to affected recruiters; rehearsed Tue 1 |
| PD L3.3 | DMARC missing on .ie; bulk-sender rules | PLAN step 8: `_dmarc.greenjobs.ie TXT "v=DMARC1; p=none; rua=mailto:<GreenJobs address>"` and `rua` added to .co.uk (p stays none; today's Hosting Ireland mail unaffected). Reports read in week 1 before any tightening |
| PD L3.5 | Sector domains go dark or break HTTPS after Sun 6 | PLAN: the 8 domains become free Cloudflare zones at step 8 with every record copied (their own MX/SPF at secureserver.net included); Diana moves their NS with the boards (guides/123reg.md Step 2 already written for this); Bulk Redirects with path-level 301s on Thu 3; 123 Reg forwarding only as fallback. Waste and water have no apex A today: `www.` and apex both get the redirect |
| PX CEO1 | Email bill may be 57 times the quote, learned Mon 30 | KEITH (a) asked this week with prices (KE decision 1: split recommended, Resend + SES); real counts from Diana's row counts and Sat 28 sharpen it |
| PX CTO1 | Watchers and backups on nobody's schedule | Corrected 25 Nov to match RUNBOOK section 2 and the code. Backups are D1 Time Travel (automatic, 30 days) plus the manual `d1_backup.py --live` export to R2 before a promote. Uptime runs on the production Worker's own cron (`platform_worker/src/uptime.js`), off until switched on (`UPTIME_ENABLED`, `UPTIME_TARGETS`, `OPS_ALERT_EMAIL`). `dns_watcher` and `metrics` are run by hand per RUNBOOK. First alert received (go/no-go 14) |
| PX CTO2 | GreenJobs does not own the code or pipeline on 3 Dec | RISK accepted to Mon 7 Dec: ProdCraft holds deploy access during support, and adding a GitHub organisation to Diana's list this week would break the one-email rule. Status says "handover partial". Ask (GitHub organisation via click guide) goes in the Mon 7 email; repo moved by Fri 11 Dec |
| PX CTO4 | Monthly quota shared, caps cannot reserve sign-in mail | CODE C11 (separate senders) + T5 quota guard; if Keith picks one Resend plan: `LIST_MAIL_DAILY_CAP` = (quota − projected transactional − 20%) ÷ 30 |
| PX CDO2 | Where data lands before GreenJobs storage exists | Superseded 24 Nov (DPA 8.1): no local volume and no cloud host. The bot runs on the operator's own computer; live pulls run only with `--r2` once GreenJobs' R2 is open, and nothing is downloaded before then. Same rule for CVs |
| PX CDO4 | Retention undecided, everyone back to 2005 imported | Keith decides retention in writing (DPA 7.1). Until he does, everything is imported as instructed, so nobody loses access; the dormant-account rule is asked in the week of 7 Dec |
| PX CPO3 | Alert subscribers stop silently | CODE C2 + T7 (banner on first sign-in when an alert is held); metric M-M5 counts held alerts; Keith told the count with (b) |
| PX CPO4 | First-contact plan contradicts itself | PLAN, decided once: at the switch, explain on the site only (home banner, sign-in page, old login URLs redirect, PLAN v1:177). No bulk notice before the switch. After 48 h of clean M-M1/M-M2, a service notice in batches, newest `LastLoggedIn` first, through /redteam with Keith's approval, only within the plan Keith picks in (a) |

MINOR findings are folded into section 5 tasks or ignored where a MAJOR above already covers them.

## 3. Critical path, day by day, 25 Nov to 6 Dec

UK time (= UTC). [DPA] = waits on the signed DPA. "Us" = Debanjan (D) and his agents. Second checker = **V** (a
fresh-context verifier agent re-running every scripted check from the run card; its output must match D's) plus the
named human for customer-side checks.

| Day | Time | Step | Owner | Second check | Fallback |
|---|---|---|---|---|---|
| Wed 25 | 09:00 | KE to Keith (3 decisions, Strategies block, DPA question); DE to Diana; RE to Rashieda; Wed status with one "What changed" block. All through /redteam | D sends | gate | Not sent by 12:00: status repeats the asks |
| Wed 25 | day | Keith forwards the block to Paul, cc Debanjan | Keith | | Thu status reminder |
| Wed 25 | day | Code worker merges C1-C12; we build T1-T12 offline with fixtures; full suite green | Code worker; us | V re-runs suite | Unmerged item stays a go/no-go fail |
| Wed 25 | 17:00 | Keith (c) answered (KE asks by Wed 25) | Keith | | No answer: asked again in Thu status; RISK R11 stays |
| Thu 26 | 12:00 | DPA signed (operator sends after checking flags 1-2) | Keith; operator | | Unsigned: nothing is downloaded; see Fri 27 |
| Thu 26 | 17:00 | Admin login (target); on login: `--discover` (structure and link map, no data), time one window per report, record date-filter field, session lifetime, code-fetcher dry run, `verified:true` | Strategies via Keith; us | V checks config diff | F-LOGIN Fri 27 09:00; hard latest Mon 30 12:00 |
| Thu 26 | day | Diana's row counts (Jobs By Email, Recruiters, one quarter of registration) | Diana | | Sat 28 counts from baseline |
| Thu 26 | day | Capture logos, banners, Company A-Z, CMS images from live public pages | Us | | Wed 2 and Sat 5 passes |
| Fri 27 | 09:00 | F-LOGIN trigger if no login (Diana adds a user, if the admin allows) | Diana | | Mon 30 12:00 latest |
| Fri 27 | day | Keith (b) answered; Keith sign-off on the test address (P27); rollback rule approved (silence = yes) | Keith | | (b) unanswered: subscriptions stay held (safe default) |
| Fri 27 | on invite | Accounts open (target); zones for 2 boards + 8 sector domains, every record copied (DNS only), DMARC p=none + rua, Resend `send.` and `alerts.` domains, R2 buckets; go-ahead email to Diana | Diana; us | V diffs zones vs inventory | Mon 30 09:00 latest (R1) |
| Fri 27 | 17:00 | Baseline pull = Rehearsal 1 [DPA], with `--r2` straight into GreenJobs R2, only once it is open | Us (bot, operator's computer) | V checks manifest (M-R8) | DPA or login late: Mon 30 night (zero float) |
| Sat 28 | day | Import + reconcile [DPA]; real counts: holders, `needs_recovery`, shared emails, alerts active/held, newsletter opt-ins, HasCV, `CVName` duplicates, `Pending=1` with recent jobs, feed posters, zero-credit recruiters with live jobs; `--mail-capacity`; stage timings recorded | Us | V re-runs reconcile | |
| Sun 29 | day | Recovery list scripted (T6); counts to Keith for (a) | Us | | |
| Mon 30 | 09:00 | Accounts open (latest) | Diana | | R1: switch still Thu 3 if NS by Tue 1 12:00 and Resend by Wed 2 12:00; else operator ruling, Keith (c) standby |
| Mon 30 | 12:00 | NS change, 2 boards + 8 sector domains (guides sent) | Diana | DNS watcher | Not dark (old NS still serve); hard latest Tue 1 12:00, else Path B |
| Mon 30 | day | Keith (a) decided; caps and streams set to it | Keith; us | V reads config | Undecided: transactional only, alerts held (safe default) |
| Mon 30 | day | Production provisioned: D1, Worker, Pages, Access (`STAFF_EMAILS`: Rashieda, Diana, Debanjan), secrets, R2, monitoring switched on (RUNBOOK 2.1); e2e gate on staging; recovery list to Rashieda | Us | V runs check-config | |
| Tue 1 | 12:00 | Resend verified on both streams; test sign-in to Gmail, Outlook, one company mailbox | Us | V probe | F-RESEND: Diana adds the records at the current host |
| Tue 1 | day | TTL 300; Universal SSL; staff console sign-in; rollback rehearsal incl. D1 export (T12); CV upload rehearsal; "pause list mail" test | Us; Rashieda (console) | V + Rashieda | |
| Tue 1 | 17:00 | Rashieda answers the recovery list | Rashieda | | Unanswered line = staff posts for them; access on first email |
| Tue 1 | night | Rehearsal 2: Tue-night delta into production D1, the exact Wed sequence, timed [DPA] | Us (bot) | V reconcile | Times exceed window: T10 hash-only apply |
| Wed 2 | 16:00 | Second-check run of the go/no-go list | V; Rashieda (items 6-8) | | |
| Wed 2 | 17:00 | **Go/no-go** (section 6); posting freeze; Strategies stops old alert and expiry mails | D decides; Strategies | V | Section 6 rule |
| Wed 2 | 17:00-03:00 | Re-pull with `--refresh` in priority order (jobs, applications, recruiters, alerts, registration, profiles), import, reconcile [DPA]; CV export at Strategies | Us (bot); on call D | Bot alerts on failure | Unfinished profiles: switch on Tue-night profiles, load the rest Thu (data, not access) |
| Thu 3 | 03:00-06:00 | Rest block; bot alerts by phone on failure | D | | |
| Thu 3 | 06:00-08:45 | Final delta; re-import; reconcile exit 0; two-way public-board diff | Us | V | Board diff catches any missed job; Rashieda re-posts |
| Thu 3 | afternoon | CV files delivered (secure link); Keith 25 Nov 15:21: Strategies runs it in hours on Thu 3, "probably ... the afternoon" (out-of-hours run is a significant charge, declined) | Strategies | | Up to Fri 4 12:00; candidates upload on apply |
| Thu 3 | 08:55 | Re-check: Wed-delta reconcile, go/no-go items 4-5 | V | D | Rollback trigger check |
| Thu 3 | 09:00-12:00 | Switch: 09:00 live vars, 09:10 IE, 10:15 UK, sector Bulk Redirects; 12:00 confirmation | D | V (scripted checks); Rashieda 09:30 (console, live jobs, test sign-in) | Rollback (pre-approved rule) |
| Thu 3-Fri 4 | from delivery, by Fri 4 | CVs from Strategies' link straight into R2 (operator's computer, no local copy), index on site + CandidatePK, `reconcile_accounts --cv-dir` exit 0 | Us | V (M-C1 to M-C4) | Continues Fri; CV gap is not an access gap |
| Thu 3 | from 09:30 | Freeze backlog posted; access emails answered | Rashieda; D second responder | | D posts from the job emails |
| Fri 4 | 07:00 | First digest on the ramp (consented rows, per Keith b) | Us | M-M5 | Pause list mail |
| Fri 4 | 09:00 | Step 24: delta of registration, profiles, recruiters, alerts, jobs, applications since Thu 06:00; reconcile (M-R6) [DPA] | Us | V | Sat 5 repeat |
| Fri 4 | 17:00 | Last rollback decision; tell Strategies whether the standby is needed (Keith c) | D (Keith's pre-approved rule) | V exit criteria (PX section 5) | Fix forward |
| Sat 5 | day | Step 24 again; final page capture; archive manifest in GreenJobs R2 (P16) | Us | V | |
| Sun 6 | early | Last delta while the old sites still answer; then Strategies off; watchers; old host records kept until Mon 7 | Us; Strategies | Watchers | Keith (c) standby if granted |

On-call: Debanjan Wed 17:00-03:00 and Thu 06:00-18:00. Accepted risk (reason: no second operator exists at ProdCraft):
if Debanjan is unavailable, the written run cards let a verifier agent run the scripted steps but not the switch; the
switch then waits, the old sites keep serving until Sun 6, and Keith (c) standby is the cover.

## 4. Asks per person (merged)

### 4.1 Keith (one email: KE) and Strategies via Keith (one block, inside KE)

Keith:
1. **Sign the DPA by Thu 26 Nov** (GreenJobs Ltd). The operator sends
   it after clearing DPA flags 1-2 (entity, SIRET).
2. **(a) Email sending, by Mon 30 Nov:** split (Resend for sign-in/application mail, SES for alerts, ramped;
   recommended) / one Resend plan / consented alerts only and ramp. Default until he answers: transactional only.
3. **(b) Alert subscribers with no recorded consent, by Fri 27 Nov:** keep as service mail with unsubscribe /
   consented only / take advice. Default until he answers: held, no mail.
4. **(c) By Wed 25 Nov:** ask Strategies for a standby of the old sites a few days past Sun 6 Dec if checks fail, and
   to keep GreenJobs' data until returned, then delete and confirm in writing; plus approval of our rollback rule
   (we roll back without waiting for him on CUTOVER_RUNBOOK:180 triggers, until Fri 4 17:00; silence by Fri 27 = yes).
   If Strategies says no: Cloudflare rollback only.
5. Forward the block below to Paul, copying Debanjan so Paul can answer him directly on the practical items.

Strategies via Keith (KE block, with the deltas its owner should add):
1. Admin login on both sites for debanjan@prodcraft.fyi by Thu 26 Nov.
2. One CV export per site after 17:00 Wed 2, delivered by 08:00 Thu 3 (latest Fri 4 12:00), indexed by site + member
   ID + file name; files attached to applications **and Report-a-Concern uploads** in the same drop (delta).
3. File count and total size per site before delivery, **and a sample index on Wed 2** (delta).
4. Secure link **to diana@greenjobs.ie and debanjan@prodcraft.fyi, expiring within 72 h, password in a separate
   message; keep the source files until we confirm receipt** (delta).
5. Stop the old sites' job-alert **and expiry** emails at 17:00 Wed 2 Dec (delta: expiry).
6. The list of people who unsubscribed or bounced.
7. Conditional standby a few days past Sun 6 Dec; **we tell you by 17:00 Fri 4 Dec** (delta: KE says Wed 2, but the
   last rollback decision is Fri 4 17:00).
8. Keep GreenJobs' data after switch-off until we confirm it is returned, then delete it and confirm in writing (delta:
   "and confirm in writing").

### 4.2 Diana (one combined email: DE, plus three deltas)

DE items kept: 1 accounts by Fri 27, Mon 30 latest; 2 R2 on, R2 role on the invite (check the exact role name on
Cloudflare's roles page before sending); 3 alert email forwarded now, application email after the DPA, both as
attachments; 4 row counts only by Thu 26; 5 default inbox and banner/sponsorship end dates by Mon 30.
Add, in the same email:
1. "Can the admin area add a user? If yes, would you add one for debanjan@prodcraft.fyi, but only if Strategies has not
   by Fri 27 Nov 09:00?" (F-LOGIN, PA L3.3).
2. "Do contact, Report-a-Concern and advertising form messages arrive in info@ or your inbox?" (yes / no; settles E41).
3. "Active sponsorship orders (Featured Employer, alert logo, Job of the week)" joins item 5 (E24).
Already covered elsewhere, not repeated: nameservers for the 2 boards and the 8 sector domains come in the go-ahead
email (guides sent). Held until their trigger fires, never pre-asked: F-RESEND (Tue 1 12:00), 123 Reg forwarding
(only if the sector zones fail). Dropped: invoices for credit history.

### 4.3 Strategies (direct)

Nothing direct. Paul answers Debanjan on the practical items once Keith copies him in (item 5 above).

### 4.4 Rashieda (one email: RE, plus two deltas)

RE items kept: 1 cover Thu 3 from 09:30 (freeze backlog, access emails; Debanjan answers with her Thu 3 and Fri 4);
2 recovery list Mon 30, yes / no answers by Tue 1.
Add:
1. "Could you also check three things on Wed 2 Dec between 16:00 and 17:00: sign in to the new console, see a test job
   on the new board, and confirm a test application reached your inbox? And who covers if you are out?" (second
   checker, PC L3.4).
2. "The list only covers recruiters with a live job or a post in the last 12 months; each line shows the address we
   propose, so a yes is enough." (PB L1.2, PC L3.4)

## 5. What we do ourselves (tasks not on the code worker's list)

| # | Task | Finding | By |
|---|---|---|---|
| T1 | Login-code fetcher (Gmail API on debanjan@prodcraft.fyi, sender filter from discover) + wrapper re-running the bot on exit 2/5 | PB L1.1, PD L1.4 | Wed 25, dry run on first login |
| T2 | `--discover` also writes the admin link map (link text + path, depth 2, no values) | PB L1.5, PD L1.6.2 | Wed 25 |
| T3 | Adaptive windows: try full range at discover, halve on timeout or short body; deltas on the 3-month grid | PB L1.4, PD L1.2 | Wed 25 |
| T4 | Two-way public-board diff (live on D1 but gone from the old board = close) | PA L1.3 | Wed 25 |
| T5 | Quota guard: list mail stops at 80% of the month; caps formula for a single plan | PX CTO4 | Fri 27 |
| T6 | Recovery list script: recruiter, proposed address, evidence; capped to active recruiters | PB L1.2 | Sat 28 |
| T7 | Copy: CV-in-transit line; "saved jobs did not move, save again"; banner when an alert is held | PB L2.4, L2.5, PX CPO3 | Fri 27 |
| T8 | Old unsubscribe URL mapped from the forwarded alert email; unknown unsubscribe-like legacy URLs go to a suppression page | PC L2.4 | on receipt, before Tue 1 |
| T9 | Newsletter CSV built from Registration `Marketing`/`Consent` = 1 and Profile `bnew_marketingVal` = 1 for `--newsletter-csv` | auditor (E42, P15) | Sat 28 |
| T10 | Hash-only D1 apply (rows whose source hash changed) if Rehearsal 1 apply > 90 min | PD L2.2 | Sun 29 if needed |
| T11 | Superseded 24 Nov (DPA 8.1): no local volume; `--r2` only once R2 is open | PX CDO2 | Thu 26 |
| T12 | Rollback export of new-board jobs, applications and sign-ups from D1 (CSV in `greenjobs-archive/rollback/`, to staff as a working list) + run card | PD L2.4 | Mon 30, rehearsed Tue 1 |

Plus: correct CUTOVER_RUNBOOK:227 (E6 `Pending`), drop `strategies_full_import.py` from the runbook path, record the
24 Nov rulings and Keith's answers in DECISION.md, and write the Wed 2 / Thu 3 run cards.

## 6. Go/no-go, Wed 2 Dec 17:00

Go only if all hold. V re-runs every scripted item at 16:00; Rashieda checks 6-8 from her side.

1. Operator go-ahead marker in place (ruling 25 Nov: signatures do not gate the work; the date is fixed).
2. Production provisioned (Q-PROD): D1, Worker, Pages, Access with staff emails, `ACCOUNT_SIGNING_KEY`, inboxes (P3), `CVS` binding.
3. Mail: both Resend streams verified (P4); sign-in link reached Gmail, Outlook and one company inbox (not spam);
   caps and streams match Keith (a); re-confirm mail off; bounce/complaint webhook writing `mail_suppression`;
   "pause list mail" tested; quota guard on; DMARC records live.
4. `reconcile_accounts.py` exit 0 on both sites on the baseline plus the **Tue 1 night delta**; missing 0; every
   `needs_recovery` holder has a ticket or Rashieda's answer.
5. `reconcile_jobs.py` exit 0 on both sites against admin-UI totals, or (if the page shows none) `--accept-no-total`
   recorded plus M-R7 cross-checks within 0.5% and the two-way board diff at 0.
6. One test candidate and one test recruiter per site sign in by link from an outside mailbox; old
   `candLogin.asp` / `clientLogin.asp` URLs land on `/{site}/account/`; production password sign-in off (E27 PASS).
7. A test recruiter posts, edits, closes and reopens on production; Rashieda signs in to the console; `Pending=1`
   recruiters with a recent job = 0 or imported as `pending=0` (C3).
8. One end-to-end application per site reaches the right inbox.
9. R2 buckets exist; CV upload rehearsed at a rate that clears the expected count by Thu 18:00; first D1 backup taken
   (P9); `CVName` collisions 0 or C9 merged.
10. Rollback values saved and diffed by D and V; rollback rehearsal incl. the D1 export (T12) timed.
11. Strategies confirmed the CV export date (Wed 2, or no later than Fri 4 12:00) and the index form. Date: DONE 25 Nov (Thu 3 Dec afternoon, per Keith); index form and per-site file count still asked (reply drafted 25 Nov).
12. All 10 zones active on Cloudflare from two public resolvers, records equal to the inventory (MX, SPF, DKIM
    byte-identical), Universal SSL active; sector Bulk Redirects ready; logos and banners captured twice.
13. Code worker items C1-C12 merged, suite green, staging smoke green.
14. Monitoring switched on in production: `UPTIME_ENABLED = "1"`, `UPTIME_TARGETS` (both boards), `OPS_ALERT_EMAIL`,
    `MAIL_PROVIDER = "resend"`, `MAIL_FROM` (a `send.` sender) and the `RESEND_API_KEY` secret
    set in `[env.production.vars]` and deployed (RUNBOOK 2.1). First alert received from a deliberately wrong target.
    `acceptance_check.py` precondition `PRE-MON` PASS. First manual `d1_backup.py --live` export taken. `dns_watcher`
    and `metrics` run by hand.
15. Wed-night sequence fits 17:00-03:00 and 06:00-08:45 on the Rehearsal 1 and 2 times.
16. Rashieda's Thu 3 cover confirmed, with a named backup; code fetcher (T1) worked on a real login.
17. Acceptance: every gradable counted item PASS (416 / 416; P1-DNS and E33 are Thursday gates, P10/P26/P28 phase 2);
    see `qa/ACCEPTANCE_CHECKLIST.md` "Result, 2026-11-24".
18. Restore drill: `python3 GJ/ops/d1_restore_drill.py --live` PASS on the newest backup export, once GreenJobs' R2 is
    open (RUNBOOK section 6, step 0). If R2 is not open, the item reads "waiting on the Client's storage" (DPA 8.6).

**Decision rule.** All pass: go. A failure with its fallback in force: go with the fallback, recorded in DECISION.md.
A failure of 1, 3, 4 or 6 means someone could lose access or data would be processed without a DPA: the switch still
happens Thu 3 (ruling 1) only with the named fallback in force (F-RESEND for 3, ticketed recovery for 4, transactional
only for 3); with no fallback, the operator rules in writing that evening and Keith (c) standby is invoked. Thu 08:55
re-checks 4-5 on the Wed delta; 12:00 confirms per CUTOVER_RUNBOOK section 3; E33 by Fri 4 17:00; exit criteria of
exec_panel.md section 5 at Fri 4 17:00.

## 7. Metrics for 2-4 Dec (kept as specified)

The exec panel's spec stands unchanged: `rethink_2026-11-24/exec_panel.md` section 5, rules 1-4, metrics M-R1 to M-R8
(reconciliation), M-C1 to M-C4 (CVs), M-S1 to M-S4 (sign-in), M-M1 to M-M6 (mail), M-P1 to M-P6 (posting and
availability), and its exit criteria. That is 28 metrics, not 33 (counted from the file). Script-graded, never by eye;
UNMEASURED is never a pass; machine output to the ops state directory and `status/status.html`; Keith's daily status
keeps its fixed form (no counts unless the operator says so). Wiring: C7 feeds M-R7/M-R8; C11 and the Resend webhook
feed M-M1/M-M2/M-M4; T4 feeds M-R3; C10 and step 24 feed M-R6.

## 8. Remaining BLOCKERs after this plan

1. **DPA unsigned** (operator drafts; Keith signs by Thu 26). Every data step waits on it.
2. **Mail lockout chain** (PA L1.1, L3.1, L3.2, PD L3.1): closed in design, open until C2 + C11 are merged and Keith
   decides (a). Safe default meanwhile: transactional stream only, alerts held.
3. Everything else is a plan change, an ask with a dated fallback, or an accepted risk named above (PX CTO2 code
   ownership to Mon 7; PX CDO4 retention to week of 7 Dec; single operator on 2-4 Dec; no Strategies standby if (c) is
   refused).
