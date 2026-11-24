# GreenJobs cutover plan after Strategies' refusal (continuity first), Tue 24 Nov 2026

Internal. Supersedes the Strategies-transfer parts of `rethink_2026-11-20/DECISION.md` (lines 78-97) and the "date moves
day for day" rule (HANDOFF_2026-11-23.md:19, DECISION.md:90) where they conflict with the operator invariant below.
Paths are relative to `deliverables/greenjobs_migration_2026-11-06/` (D); `W/` = `execution/gtm_client_workflows/greenjobs_redesign/`.
Nothing here was sent. "Us" = ProdCraft (Debanjan and his agents).

**Operator invariant (24 Nov, non-negotiable).** The switch is Thu 3 Dec. Recruiters keep posting, editing and closing;
candidates keep finding jobs and applying; every candidate and employer account holder is imported and keeps working
access (release gated on 100% reconciled, sign-in tested). The boards never go dark and nobody loses access; Strategies
switches the old sites off Sun 6 Dec. Any path where a customer loses access or a site is dark is a release blocker
with a named mitigation and fallback.

## 1. Where we stand (facts)

| # | Fact | Source |
|---|---|---|
| 1 | Strategies supplies no database copy, schema, site files or code | replies_2026-11-20/SOURCE_strategies_2026-11-24.txt:5 |
| 2 | Only 2 sites exist (greenjobs.ie, greenjobs.co.uk); the 8 sector domains are part of .co.uk and export from it | SOURCE_strategies:9 |
| 3 | Data comes only from the admin "Download Reports" CSVs (recruiters, candidate registration, profiles, jobs, applications), filtered by search and date, in small batches; anyone with admin access may run them at any time | SOURCE_strategies:12,14,16 |
| 4 | No schemas, row counts, file manifests; no passwords or hashes | SOURCE_strategies:18,20 |
| 5 | Pages and images: copied by us from the live sites; no export | SOURCE_strategies:23 |
| 6 | CV files: one manual export per site, on a date we choose, by a secure means to be agreed | SOURCE_strategies:25,27 |
| 7 | Keith (23 Nov) expected Strategies' answer Wed; items 2-4 of the 22 Nov email unanswered (defaults apply) | replies_2026-11-20/SOURCE_keith_2026-11-23.txt:5,10 |
| 8 | Sign-in is emailed one-time link only (15 min, single use); password sign-in off | qa/evidence/signin_link_only_2026-11-24.md:3-6 |
| 9 | The importer already reads the Download Reports CSVs: jobs, applications, recruiters, candidates, profiles | W/strategies_import.py:1-21 |
| 10 | Every holder is imported; absent/invalid email becomes `needs_recovery` (staff re-attach); same email across IE/UK or candidate/employer = one account | W/accounts_import.py:9-11, :883-905 |
| 11 | One email can hold several employers (key `email_norm, employer_id`), so a shared recruiter email still signs in | W/accounts_import.py:1278-1282 |
| 12 | Recruiters report carries one `email` + `contactName` per company; today recruiters sign in by **username** | build/import/REAL_HEADERS_2026-11-19.json (Recruiters); build/import/DATA_INVENTORY_2026-11-21.md:91 |
| 13 | REAL_HEADERS are header rows only, no data: missing/duplicate recruiter emails **cannot be counted yet** (first count from the Fri 27 baseline) | REAL_HEADERS_2026-11-19.json "source" |
| 14 | About 178k members (147,681 UK + 30,097 IE) | DATA_INVENTORY:162; W/deploy/ENVIRONMENTS.md:226 |
| 15 | Export bot: 3-month windows from 2005-01-01, header check vs REAL_HEADERS, profiles only outside 09:00-17:00 UTC, pace 3 s; config `verified:false` so live runs refuse until `--discover` | W/strategies_export_bot.py:1-10; W/strategies_export_config.json:3,5,48; bot:1198,1201,1317-1319 |
| 16 | Window count: 22 years x 4 x 5 dated reports x 2 sites = about 880 downloads (+2 undated alert reports); estimate 3-10 h | derived from config:5 and bot:1198 |
| 17 | Bot reconciliation total comes from `full_export_row_counts`, which will never exist: must switch to admin-UI totals (`--admin-totals` or a `total_regex` after discover) | W/strategies_export_config.json:42-43 |
| 18 | `reconcile_jobs.py` accepts report CSVs (`--jobs-csv`), so the full-export path (`strategies_full_import.py`) is dead | W/reconcile_jobs.py:4-5,13 |
| 19 | UK import must not pass `--expect-site-tag`: the 8 sector domains' rows live in the .co.uk reports | W/strategies_import.py:1582; SOURCE_strategies:9 |
| 20 | CVs ride on the mail only (`CV_STORAGE="attach"`); R2 not enabled on any account; production bucket `greenjobs-cvs` planned | W/platform_worker/wrangler.toml:53,188; handover/ACCOUNTS.md:18,56 |
| 21 | Cloudflare and Resend accounts do not exist; Diana asked 24 Nov, by Mon 30 Nov; that email says "if they open later, the switch moves day for day" | handover/ACCOUNTS.md:14-20; outbound_2026-11-24/EMAIL_DIANA_ACCOUNTS.txt:9 |
| 22 | Diana's Cloudflare guide grants Workers Platform Admin + Access only and has no R2 step | guides/cloudflare_account.md:26-45 |
| 23 | www of both boards is a CNAME to `*.cname.strategiesuk.net`; apex A 212.250.3.80 = `www-redirection.strategiesuk.net` (PTR, 24 Nov); same apex IP on the 8 sector domains. All of it goes dark Sun 6 Dec unless repointed | build/dns/ZONE_INVENTORY_2026-11-20.md:11-19; PTR lookup 24 Nov |
| 24 | Mailboxes are at Hosting Ireland: MX filter1/2.webhostingireland.ie (IE), mail.greenjobs.co.uk A 185.43.232.13 = `jade.webhostingireland.ie` (PTR, 24 Nov). Strategies' switch-off does not touch mail; SPF includes `spf.strategiesuk.net` | ZONE_INVENTORY:31-46 |
| 25 | NS TTL 86400 on both zones; www CNAME TTL 14400 | build/dns/zone_inventory_2026-11-20.json |
| 26 | Path A: NS move Mon 30 Nov with every record still pointing at Strategies; TTL 300 Tue 1; Resend records on `send.D` | build/CUTOVER_RUNBOOK.md:25,63-74 |
| 27 | Posting freeze 17:00 Wed 2 Dec; recruiters email new jobs to Rashieda until live (notice v2) | CUTOVER_RUNBOOK:134; outbound_2026-11-24b/NOTICE_CHM_v2.txt:5,9 |
| 28 | Last rollback decision Fri 4 Dec 17:00; after that fix forward | CUTOVER_RUNBOOK:182 |
| 29 | Alert volume is a guess from a 7-row fixture: 76,191 digests/day; Resend Pro = 50,000 emails/month; the covering plan is Scale 2.5M at $1,150/month; spend needs the operator's word | W/deploy/ENVIRONMENTS.md:223-248 |
| 30 | Production caps already sized to the guess (`MAIL_DAILY_CAP` 106,350; `LIST_MAIL_DAILY_CAP` 95,239); `STAFF_EMAILS`, `APPLY_INBOX_IE/UK` empty | W/platform_worker/wrangler.toml:329-350 |
| 31 | Logos: only jobs live on 21 Nov captured (58 files); Jobs report has `JobLogo` name only; Company A-Z is public | DATA_INVENTORY:44,80 |
| 32 | Acceptance 23 Nov: 101 PASS / 0 FAIL / 33 BLOCKED = 335/443 = 75.6% (100% of unblocked) | qa/ACCEPTANCE_CHECKLIST.md:214 |
| 33 | Gate rule today: holders with a CV are `cv_not_in_export` until files arrive, and the accounts gate cannot pass on tickets alone without the operator's word | CUTOVER_RUNBOOK:96-99 |
| 34 | Keith draft (another worker, not edited here) asks: admin login for debanjan@prodcraft.fyi on both sites, CV export after 17:00 Wed 2 delivered by 08:00 Thu 3, indexed by member ID or email, secure link; lists 6 items that do not move | outbound_2026-11-24b/EMAIL_KEITH_STRATEGIES.txt:9-24 |

## 2. Critical path to Thu 3 Dec

Times are UK time (= UTC in December).

| # | When (deadline) | Step | Owner | Depends on | Fallback if missed |
|---|---|---|---|---|---|
| 1 | Tue 24 Nov | Keith email (admin login, CV date, index, secure link, what does not move) | Operator sends | gate pass | Status Wed 25 repeats the ask |
| 2 | Wed 25 Nov | Keith forwards block to Paul | Keith | 1 | Reminder in Wed status; Thu 26 fallback F-LOGIN (risk R3) starts |
| 3 | Wed 25 Nov | Diana domain guides email (gated 3b36ef00879b) + accounts addendum (R2 enable, R2 role, "earlier is better") | Us -> Diana | gate | Same addendum folded into Fri go-ahead email |
| 4 | Thu 26 Nov 17:00 (target) / Mon 30 Nov 12:00 (latest) | Admin login works on both sites; bot `--live --discover`; config fixed; `verified:true`; admin totals source switched to admin UI | Strategies via Keith; then us | 2 | F-LOGIN: Diana adds an admin user herself if the admin area allows it; else a dedicated login via one-time link plus a mail rule forwarding the login code (DECISION.md:47 pattern) |
| 5 | Thu 26 Nov | Capture logos and banners from live public pages (job pages, Company A-Z, home banners), 2nd pass Wed 2 Dec, last Sat 5 Dec | Us | none | Employer re-uploads in console; Rashieda list |
| 6 | Fri 27 Nov (target) / Mon 30 Nov 09:00 (latest) | Cloudflare (Workers Paid, R2 enabled) and Resend (Pro) accounts open, ProdCraft invited | Diana | 3 | Day-for-day slip is no longer allowed: every day after Fri 27 eats margin from steps 8-10; after Mon 30 09:00 see R1 fallback |
| 7 | Fri 27 Nov 17:00 -> Sat 28 | Baseline: full pull of all 6 reports both sites (profiles at night), CSVs to GreenJobs storage | Us (bot) | 4 | If login only by Mon 30: baseline Mon night; Wed night becomes a full re-pull |
| 8 | Fri 27 Nov (same day as 6) | Zones created in Cloudflare, every record copied exactly (DNS only, grey), MX/SPF/DKIM checked against Cloudflare NS; Diana's zone-file downloads compared; Resend `send.D` records added in the zone; go-ahead email to Diana | Us | 6, Diana zone files | If zone files missing: public inventory (ZONE_INVENTORY) plus Diana screenshot of host record list |
| 9 | Sat 28 Nov | Baseline into production D1; `reconcile_accounts`, `reconcile_jobs`; real counts: holders, needs_recovery (absent/invalid email), shared emails, alert subscribers, HasCV; `--mail-capacity` | Us | 6, 7 | Into a scratch D1 on our account if 6 is late (no customer data on staging: delete after) |
| 10 | Mon 30 Nov 12:00 (within one working day of go-ahead) | Diana changes nameservers at both registrars | Diana | 8 | Not dark: resolvers on the old NS still see Strategies, so a late NS only delays; hard latest Tue 1 Dec 12:00, else Path B (records at current hosts) |
| 11 | Mon 30 Nov | Recruiter recovery list (no/invalid email, role mailboxes) to Rashieda; Diana's default inbox + banner/sponsor dates; Resend plan decision on the real alert count | Us -> Rashieda; Diana; operator + Keith | 9 | Inbox missing: a job with no apply email or link cannot be published until staff add one (P3); plan undecided: Pro with alert digests capped to fit it, sign-in and application mail reserved (R6) |
| 12 | Mon 30 Nov | Production provisioned: D1, Worker, Pages, Access (staff emails), secrets incl. `ACCOUNT_SIGNING_KEY`, R2 buckets `greenjobs-cvs` + `greenjobs-backups`; e2e gate on staging (DECISION.md:30) | Us | 6 | See R1 |
| 13 | Tue 1 Dec 12:00 | Resend domain verified on `send.greenjobs.ie` and `send.greenjobs.co.uk`; test sign-in link to Gmail, Outlook and one company mailbox lands in the inbox | Us | 10 | F-RESEND: Diana adds the same 3 Resend records at the current DNS host (Hosting Ireland / Team Blue), so verification works whichever NS a resolver uses |
| 14 | Tue 1 Dec | TTL 300 on apex + www; Universal SSL active on both zones; staff (Rashieda, Diana, Keith) sign in to the console through Access; rollback rehearsal with saved Strategies values | Us | 10, 12 | Access fallback: service email allowlist widened to one staff address the same day |
| 15 | Tue 1 Dec | Rashieda answers the recovery list (correct address per flagged recruiter) | Rashieda | 11 | Unanswered = ticket "staff posts for them", access restored on first email from them |
| 16 | Wed 2 Dec 17:00 | Posting freeze on Strategies; new jobs go to Rashieda by email (notice v2) | Recruiters / Rashieda | notices sent | Jobs posted on Strategies after 17:00 are caught by step 19 |
| 17 | Wed 2 Dec 17:00 | Go/no-go (section 6) | Debanjan | 1-15 | Section 6 decision rule |
| 18 | Wed 2 Dec 17:00 -> Thu 3 Dec 03:00 | Re-pull in priority order: jobs, applications, recruiters, alerts, registration (all full), profiles (delta since 27 Nov); old years in 12-month windows to cut downloads; import; reconcile both sites; CV export runs at Strategies | Us (bot); Strategies | 4, 17 | Unfinished profiles at 03:00: switch on baseline profiles, load the rest Thu (profile data, not access) |
| 19 | Thu 3 Dec 06:00-08:45 | Final delta: current + previous quarter of jobs, applications, registration; recruiters + alerts full; re-import; reconcile exit 0; diff D1 live jobs against the public live board list | Us | 18 | Public-board diff catches any missed live job; Rashieda re-posts |
| 20 | Thu 3 Dec 08:00 | CV files delivered (secure link) | Strategies | 1 | Any date up to Fri 4 Dec 12:00; candidates still apply by uploading a CV meanwhile |
| 21 | Thu 3 Dec 08:30-12:00 | Runbook switch day: 09:00 live vars, 09:10 IE web records, 10:15 UK, checks, 12:00 confirmation | Us + Keith | 19 | Rollback (section 3 R10) |
| 22 | Thu 3 Dec by 18:00 | CVs indexed to CandidatePK, bulk upload to R2 (S3 API, parallel), `reconcile_accounts --cv-dir` exit 0 | Us | 12, 20 | Upload continues Fri; CV gap is not an access gap (operator ruling needed, R7) |
| 23 | Thu 3 Dec | 8 sector-domain forwards live (Bulk Redirects or registrar forwards) | Us + Diana | Keith default (forward) | Registrar forwarding at 123 Reg by Diana (guides/123reg.md) by Sat 5 |
| 24 | Fri 4 Dec 09:00 | Re-pull applications made on Strategies during DNS propagation; load | Us | 21 | Strategies still mails those applications to employers until Sun 6 |
| 25 | Fri 4 Dec 17:00 | Last rollback decision | Debanjan + Keith | 21 | Fix forward (Cloudflare Worker/Pages/D1 rollback drilled 4.4-11 s) |
| 26 | Sat 5 Dec | Final page/image capture; archive manifest in GreenJobs R2 (P16) | Us | 12 | |
| 27 | Sun 6 Dec | Strategies off; uptime and DNS watchers; no old host records deleted until Mon 7 | Us | | |

## 3. Continuity risk register

L = likelihood (H/M/L). RB = release-blocking.

| # | Risk | Customers affected | L | Mitigation | Fallback | RB |
|---|---|---|---|---|---|---|
| R1 | Cloudflare/Resend accounts open late; no zone, no Resend, no production | Everyone | M | Ask for Fri 27, not Mon 30; addendum removes the "day for day" line; we provision the same hour the invite lands | After Mon 30 09:00: switch still Thu 3 only if NS moved by Tue 1 12:00 and Resend verified by Wed 2 12:00; else operator decision: switch Fri 4 09:00 (Strategies live 2 more days) and ask Keith for a Strategies extension | yes |
| R2 | Resend not verified before the switch: no sign-in links, no application mail, no alerts | Every account holder; every employer receiving applications | M | Records in the Cloudflare zone at step 8; NS by Mon 30 gives 72 h; check Tue 1 12:00 | F-RESEND: same records at the current DNS host (step 13) | yes |
| R3 | No admin login from Strategies, or late | Everyone (no import = no accounts) | M | Ask via Keith Tue 24; target Thu 26 | F-LOGIN (step 4); latest workable Mon 30 12:00 | yes |
| R4 | Recruiter cannot get a sign-in link: no/invalid email, role mailbox nobody reads, extra users of a company (today username sign-in) | Recruiters (count unknown until Sat 28: headers only) | H | `needs_recovery` + ticket; list to Rashieda Mon 30; notice v2 already says reply from the account address and Rashieda sorts access or posts the job | Rashieda re-attaches to a verified address in `/admin/accounts` or posts for them the same day | yes (mitigated) |
| R5 | Alert/confirm mails from a new domain bounce (stale 2005-era addresses) or land in spam; Resend reputation or suspension takes sign-in links down with it | Every account holder | M | No bulk confirm mails at the switch; transactional mail first (separate cap); alerts ramp from the most recently active subscribers; watch bounce rate daily | Pause alerts (flag) to protect sign-in mail; ask Resend to lift limits | yes |
| R6 | Monthly volume exceeds the plan (guess 2.29M/month vs Pro 50k) | Alert subscribers; then everyone if quota also stops sign-in mail | H (if the guess holds) | Real count Sat 28; operator + Keith pick the plan Mon 30; caps fitted to the chosen plan with sign-in/application mail reserved | Pro with alert digests capped to fit; subscribers miss days, not access | yes until the plan is decided |
| R7 | CVs: one export only; files at 08:00 Thu; upload of many files slow; CVs changed after the cut never exported | Candidates with CVs; employers viewing past applicants | H | R2 enabled by Mon 30; S3-API parallel upload rehearsed Tue 1 at measured rate; index CandidatePK -> file; list of members with `LastLoggedIn` after the cut | Access gate counts the account, CV gap is ticketed and closed by Fri 4 (needs operator word, CUTOVER_RUNBOOK:96-99); candidate re-uploads on apply | no (data, not access) once ruled |
| R8 | Export pull does not finish in the window (Strategies warns of timeouts; ~880 downloads, 3-10 h) | Everyone if baseline missing; recent records if delta missing | M | Baseline Fri 27; Wed night priority order; 12-month windows for old years; idempotent re-runs; header check | Public board diff for live jobs; Strategies still serves until 6 Dec, so a late delta loads Fri 4 | no |
| R9 | DNS: dark window or broken mail during NS move or web switch | Everyone; GreenJobs staff mail | L | Records copied exactly, DNS only, before NS move; MX/SPF/DKIM untouched and byte-checked; TTL 300 from Tue 1; Universal SSL active before switch; old host records kept until Mon 7 | Restore saved web records (300 s) | yes (mitigated) |
| R10 | 3 Dec checks fail | Everyone | L | Section 6 gates; rehearsal Tue 1 | Rollback to Strategies until Fri 4 17:00 (triggers: CUTOVER_RUNBOOK:180 plus sign-in link failure on the test accounts, or reconcile exit 1 after the delta); after that fix forward | yes |
| R11 | **No rollback target after Sun 6 Dec** | Everyone | L | Cloudflare rollback drilled (Worker/Pages versions, D1 time travel), daily D1 backup to R2, 10-day daily checks | Only partial: conditional ask to Keith for Strategies to keep the sites up a few more days if Wed 2 go/no-go fails. If Strategies refuses, there is no second fallback | yes, **no full mitigation** |
| R12 | 8 sector domains point at Strategies' redirect server and go dark Sun 6 | Visitors via old sector links | H (certain if nothing done) | Forwards generated (build/dns/NETWORK_FORWARDS.md); Keith's default "forward" lapsed Wed 25 | Diana sets forwarding at 123 Reg by Sat 5 | yes (cheap) |
| R13 | Posting freeze 17:00 Wed -> live Thu ~09:20 | Recruiters posting overnight | M | Notice v2 route: email Rashieda; Strategies still accepts posts and the 06:00 delta catches them | Rashieda posts at 09:30 | no |
| R14 | Recruiters posting through multiposter feeds (Broadbean, idibu, LogicMelon) stop silently on 6 Dec (P10 is phase 2) | Feed-posting recruiters | M | Identify them from `RemotePostID` / `EditedBy` in the baseline (E12); Rashieda tells them to post in the console | Rashieda posts for them | no (named) |
| R15 | Imported allowances block a recruiter who could post today (credit rules E1-E6 unknown) | Recruiters | M | Runbook defaults: blank = not metered (CUTOVER_RUNBOOK:222-227); review recruiters with 0 credits but live jobs in the baseline | Staff top-up in console the same day | no |
| R16 | Logos/banners of employers with no live job lost after 6 Dec | Employers | M | Capture from public pages Thu 26, Wed 2, Sat 5 | Employer uploads in console | no |
| R17 | Staff locked out of console (Access policy empty) | Rashieda, so frozen jobs are not posted | L | `STAFF_EMAILS` + Access policy set Mon 30; tested Tue 1 | Debanjan posts from the job emails | no |
| R18 | Member email changed on Strategies after baseline | Members who changed address | L | Wed night full registration re-pull; Thu delta | Staff re-attach on request | no |

## 4. Asks, by person (async only, only what we cannot find or decide)

**Keith / Strategies via Keith**

1. By Wed 25 Nov: forward the numbered block in `outbound_2026-11-24b/EMAIL_KEITH_STRATEGIES.txt` to Paul. Why: without the admin login nothing is imported (R3).
2. Additions to that block, if it is not yet sent (else in the Wed 25 status): roughly how many CV files and how large per site, the delivery form (one archive per site), and whether CVs attached to applications from people without an account are included. Why: sizes the Thursday upload (R7).
3. By Thu 26 Nov noon: Strategies' confirmation of the admin login and the CV date; if Wed 2 Dec is not possible, the nearest date up to Fri 4 Dec 12:00. Why: steps 4 and 20.
4. Conditional, only if the Wed 2 Dec go/no-go fails: ask Strategies whether the old sites can stay up for a few more days after Sun 6 Dec. Why: the only fallback for R11.
5. Mon 30 Nov, through the operator (payment is the operator's): the Resend plan, once the real alert count is known. Why: R6.

**Diana**

1. By Wed 25 Nov (one addendum email, gated): open the accounts as early as possible, ideally Fri 27 Nov; when opening Cloudflare, enable R2 and add the R2 role to my invite (exact role name checked on Cloudflare's roles page before sending). Why: R1, R7; the 24 Nov guide has no R2 step and its "day for day" line conflicts with the fixed date.
2. By Mon 30 Nov (already asked): default application inbox; current banner and sponsorship end dates.
3. Within one working day of the go-ahead (target Mon 30 Nov): nameserver change at both registrars (guides already sent).
4. Conditional, only if Resend is not verified by Tue 1 Dec 12:00: add the 3 Resend records at the current DNS host (F-RESEND).
5. Conditional, only if Strategies has not created the login by Thu 26 Nov: whether the admin area lets her add a user for debanjan@prodcraft.fyi (F-LOGIN).
6. By Sat 5 Dec: forwarding of the 8 sector domains at 123 Reg if Cloudflare Bulk Redirects cannot be used for them (R12).

**Rashieda**

1. By Tue 1 Dec: for each recruiter on the recovery list (sent Mon 30), the address they use today, or "post for them". Why: R4.
2. Thu 3 Dec from 09:30: post the jobs emailed to her during the freeze, and answer access emails (route already in notice v2:7,9). Confirm by reply that she can cover the morning.

## 5. What we do ourselves

1. Tue 24 Nov: operator sends the Keith email and the Rashieda correction (both gated).
2. Wed 25 Nov: gate and send the Diana addendum (Diana ask 1) and the Wed status carrying the corrections in section 7.
3. Wed 25 Nov: switch the bot's admin totals to the admin UI (`--admin-totals` typed from the page, or `total_regex` after discover); remove the `full_export_row_counts` default (W/strategies_export_config.json:42-43); drop `strategies_full_import.py` from the runbook path.
4. Wed 25 Nov: add a two-pass window plan to the bot run (12-month windows before 2020, 3-month after) and a priority order for the Wed night re-pull; dry-run offline.
5. Wed 25 Nov: CV index loader: map Strategies' index (CandidatePK or email -> file) into `accounts_import --cv-dir`; S3-API parallel uploader to R2 with a resume manifest; test on fixtures.
6. Wed 25 Nov: draft the operator ruling for the accounts gate: access reconciled 100% blocks release; CV files reconciled by Fri 4 Dec 17:00, ticketed until then.
7. Thu 26 Nov: capture logos, banners, Company A-Z and CMS images from the live sites (repeat Wed 2, Sat 5).
8. Thu 26 Nov (on login): `--live --discover` both sites, fix config, `verified:true`; no `--expect-site-tag` on UK.
9. Fri 27 Nov: zones, records, Resend domain, go-ahead email, as soon as the accounts open.
10. Fri 27 -> Sat 28 Nov: baseline pull; import; reconcile; real counts; `--mail-capacity`; recovery list; feed-poster list (E12); zero-credit recruiters with live jobs (R15).
11. Mon 30 Nov: production provisioning, Access, secrets, R2 buckets, caps set to the decided plan; e2e gate.
12. Tue 1 Dec: TTL 300, Universal SSL check, Resend check (12:00), test sign-in to three mailbox providers, staff console access, rollback rehearsal, CV upload rehearsal.
13. Wed 2 Dec: go/no-go at 17:00; overnight re-pull and reconcile.
14. Thu 3 Dec: final delta, CV upload, switch day runbook, sector forwards.
15. Fri 4 Dec: application re-pull; rollback decision 17:00.
16. Sat 5 to Mon 7 Dec: last capture, archive manifest (P16), watchers; restore original TTLs Mon 7.

## 6. Acceptance re-score and go/no-go for Wed 2 Dec

**The 33 BLOCKED items (23 Nov: 101 PASS, 0 FAIL, 33 BLOCKED = 335/443 = 75.6%), re-classified:**

| Category | Items | Count | Weight |
|---|---|---|---|
| Strategies-dependent, doable now with the admin login or public pages | P5a, E54, E12, E50 | 4 | 11 |
| Strategies-dependent, re-scope to reports + CV export | E-REC (admin-UI totals), P16 (report CSVs + CVs in GreenJobs R2), E10 (public logos), E23 (captured banners + Diana's dates), E27 (link sign-in tested, no passwords), E33 (Strategies CV export, indexed), E35 (name, email, CV; no answers), E43 (Consent/Marketing flags + Resend suppression from day 1), E45 (templates rewritten from live mails), E31 (derived from `bAnon`/`bActive`) | 10 | 41 |
| Strategies-dependent, impossible (in the "does not move" list) | E11 answers, E16 extra recruiter users, E34 cover letters, E37 saved jobs, E41 form messages | 5 | 14 |
| GreenJobs / Keith / Diana / operator | P1-DNS, P3, P4, P9, P12, P15, P19, P27, U-O2, Q-PROD, E24 | 11 | 39 |
| Contract / phase 2 | P10, P26, P28 | 3 | 3 |
| **Total** | | **33** | **108** |

Score arithmetic: if the operator rules the 5 impossible items N/A once Keith has been told (otherwise the 97% bar can never be met: max 429/443 = 96.8%), the base is 429. 97% = 416.2, so at most 12.8 weight may stay unpassed. The 3 phase-2 items (3) stay blocked. P1-DNS (5) and E33 (5) can only pass on Thu 3 Dec, so on Wed 2 they are scored as Thursday gates, not counted: Wed target = every other item PASS = 416 of 419 counted = 99.3%.

**Go/no-go, Wed 2 Dec 17:00.** Go only if all hold:

1. Production provisioned (Q-PROD): D1, Worker, Pages, Access with staff emails, `ACCOUNT_SIGNING_KEY`, inboxes set (P3).
2. Both zones active on Cloudflare from two public resolvers; every record matches the inventory; MX, SPF, DKIM byte-identical; Universal SSL active.
3. Resend verified on both `send.` domains (P4); a sign-in link reached Gmail, Outlook and one company inbox (not spam); caps match the decided plan with sign-in/application mail reserved.
4. `reconcile_accounts.py` exit 0 on both sites on the baseline plus Wed delta: missing 0; every `needs_recovery` holder has a ticket or Rashieda's address.
5. `reconcile_jobs.py` exit 0 on both sites; totals equal the admin-UI totals.
6. One test candidate and one test recruiter per site sign in by link from an outside mailbox; old `candLogin.asp` / `clientLogin.asp` URLs land on `/{site}/account/`.
7. A test recruiter posts, edits, closes and reopens on production; Rashieda signs in to the console.
8. One end-to-end application per site reaches the right inbox.
9. R2 enabled; `greenjobs-cvs` and `greenjobs-backups` exist; CV upload rehearsed at a rate that clears the expected count by 18:00 Thu; first D1 backup taken (P9).
10. Rollback values saved and checked by two people; rehearsal times recorded.
11. Strategies confirmed the CV export date (Wed 2 or no later than Fri 4).
12. Sector forwards ready to flip; logos and banners captured twice.
13. Acceptance at least 97% on the counted set; no weight-5 item open except P1-DNS and E33.

**Decision rule.** All pass: go. A failure whose fallback is in force (sections 2-3): go with that fallback, recorded in DECISION.md. A failure of item 2, 3, 4 or 6 means switching would lock people out, which breaks the stronger half of the invariant: the operator decides between switching Thu 3 with the fallback or Fri 4 09:00 (Strategies still live until Sun 6), and Keith ask 4 goes out the same evening. Thu 3 Dec 08:55 re-checks items 4 and 5 after the delta, 12:00 confirms per CUTOVER_RUNBOOK §3, and E33 must pass by Fri 4 Dec 17:00.

## 7. Corrections needed to text already sent

| # | Sent text | Now wrong | Correction (where it goes) |
|---|---|---|---|
| 1 | keith_pack_2026-11-20/NOTICE_CHM.txt, NOTICE_MATTINSON.txt (username + password) | No passwords | Rashieda correction + v2 notices, gate-passed, being sent 24 Nov (outbound_2026-11-24b) |
| 2 | QUESTIONS_FOR_KEITH.txt:9 (full copy of every table and stored file, three dates) | Only report CSVs (run by us) and one CV export | Keith email 24 Nov |
| 3 | QUESTIONS_FOR_KEITH.txt:32 (same email or employer username + current password) | Emailed link only, by the account's email address | Keith email gap 6 |
| 4 | QUESTIONS_FOR_KEITH.txt:33 (checked against Strategies' counts and file list) | Checked against the admin report totals; files are CVs only; images copied from the live sites | Wed 25 status, one line |
| 5 | STATUS_2026-11-23.txt:10 (logos, banners carried across) | Only logos/banners on public pages; employers without one re-upload | Wed 25 status |
| 6 | STATUS_2026-11-23.txt:11 (password carried over else link) | Link only | Wed 25 status (Keith email already says it) |
| 7 | STATUS_2026-11-23.txt:16 (full copy from Strategies) | No full copy | Wed 25 status |
| 8 | STATUS_2026-11-24.txt:7 (first full copy Fri 27 Nov) | Our own export Fri 27, once the admin login exists | Wed 25 status |
| 9 | STATUS_2026-11-24.txt:14 (Strategies' answer and first full copy) | Answer received; open items are the admin login and the CV date | Wed 25 status |
| 10 | STATUS_2026-11-24.txt:22 (I check Strategies' answer with Keith) | Done 24 Nov | Wed 25 status |
| 11 | outbound_2026-11-24/EMAIL_DIANA_ACCOUNTS.txt:9 ("If they open later, the switch moves day for day") | 3 Dec is fixed; earlier opening is the mitigation | Diana addendum (ask 1) |
| 12 | guides/cloudflare_account.md:26-45 (no R2; roles exclude R2) | CVs and backups need R2 on the GreenJobs account | Diana addendum (ask 1) |
| 13 | Internal: DECISION.md:90 and HANDOFF_2026-11-23.md:19 (day-for-day slip); CUTOVER_RUNBOOK T-1 full-export branch | Superseded by the 24 Nov invariant and the report-only path | Record in DECISION.md next session |

Notes on the Keith draft (not edited, for its owner): it omits the CV count/size and the application-attached CVs (Keith ask 2); its line 24 says the account must be open by Mon 30 Nov, while this plan asks Diana for Fri 27.
