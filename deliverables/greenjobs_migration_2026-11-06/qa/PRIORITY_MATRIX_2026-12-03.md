# GreenJobs: severity x priority matrix with cost/effort (internal, 3 Dec 2026, live release B4 07ec63d6; revised after independent peer review; rows 36-42 added on release branch B5.4)

Every row cites its evidence (paths under `qa/evidence/switch_2026-12-03/` unless stated). "Verified" = re-checked by an
independent auditor or by a live read today. Nothing here is sent to the client as is.

## Scales
1. **Severity** (user impact): S1 critical = a user group cannot do a core task, the site tells a user something false,
   or data can be lost; S2 major = a core task is degraded or a paid/revenue feature does not work as sold; S3 moderate =
   a workaround exists; S4 minor = cosmetic.
2. **Priority** (business urgency): P1 = before the team is told "all working" and before Strategies switches off
   (Sun 6 Dec); P2 = next release after that (target: week of 7 Dec); P3 = planned backlog, dated with the client.
3. **Effort** (ours): S < 1 h, M = half a day, L = a day or more. **Client cost**: EUR 0 for all rows: the agreement
   fixes EUR 600/month for 6 months, nothing charged above it except the one-off EUR 1,500 and DPA breach help
   (`outbound_2026-11-25/OBLIGATIONS_REGISTER.md:38`); faults are fixed "with reasonable efforts", new features "may be
   declined" (`:34`). **Running cost**: added monthly spend, if any.
4. Who feels it: **GJ** = GreenJobs staff (client), **Emp** = employers/advertisers, **Cand** = candidates (new or old).

## A. Open items
| # | Item | Who | Sev | Pri | Status / evidence | Effort | Running cost |
|---|---|---|---|---|---|---|---|
| 1 | New candidates cannot create an account; sign-in for an unknown address says "we've emailed you" but sends nothing (false message) | Cand | S1 | P1 | B4 prod E2E journey 5 (`b4_prod_e2e.md`); panel (`panel_b5.md`); fixed in B5 09728b99, fix pass in progress; needs real-mail prod test | done in B5 (L, spent) | 0 (Resend 50k plan) |
| 2 | New companies cannot register; staff cannot create a company login | Emp, GJ | S1 | P1 | `staff_questions_audit.md` C2; B5 self-registration + staff approval; staff-direct creation not built | B5 done; staff-direct M | 0 |
| 3 | Applications in Strategies' admin counter but not in its downloads (ie 224, uk 1,211 on 27 Nov) may be lost on Sun 6 Dec | GJ, Emp | S1 | P1 | P16 diagnosis (commit 30eea53d, `HANDOFF_2026-12-03_switch.md` 1f); to check ourselves via the admin before Sun | M | 0 |
| 4 | Sector sites may hold their own sign-ups/CVs/alerts not in our archive | GJ, Cand | S1 (if any) | P1 | `qa/evidence/site_tags_2026-12-03.json` (no sector tag in exports); check ourselves via Strategies origin + admin before Sun | S | 0 |
| 6 | Featured logo tiles send visitors to the company's own site (lost tracking) | GJ, Emp | S2 | P1 | `staff_questions_audit.md` C4 (Power NI, Meath, EirGrid, Veolia live); fix in B5 fix pass | S | 0 |
| 7 | No ad-click counter / staff stats for advertisers (client decision: confirm wanted) | GJ, Emp | S2 | P2 | `staff_questions_audit.md` C4: no ad event; GA4 loads only after cookie consent, so GA4 stats can never be complete; a first-party click counter can be | M | 0 |
| 8 | No job reference field (console, job page, application email) | GJ, Emp, Cand | S2 | P1 | `staff_questions_audit.md` C5; old pages showed "Job Ref:" | M | 0 |
| 9 | Company profile pages are a stale snapshot / missing | Emp, Cand | S2 | P2 | `staff_questions_audit.md` C3 | M | 0 |
| 10 | Job description formatting needs typed tags (no toolbar) | GJ, Emp | S3 | P1 (S effort, already in B5; else P2) | `staff_questions_audit.md` C7 (tags render once typed); toolbar in B5 fix pass | S | 0 |
| 11 | Saved jobs stay on one device; home page promised "any device" (false) | Cand | S2 | P1 | panel item 4; sync built in B5, broken per gate (`b5_gate.md` MAJOR 1); fix pass | S | 0 |
| 12 | Account mails can be used to email any address (abuse, mail budget) | GJ | S2 | P1 | `b5_gate.md` MAJOR 2; fix pass | S | 0 |
| 13 | "Approved" company mail says "reply" from a no-reply sender; consent box promises alerts but only subscribes to the newsletter (false statement, consent/GDPR exposure) | Emp, Cand | S1 | P1 | `b5_gate.md` MAJOR 3-4; fix pass | S | 0 |
| 14 | Job attachments (person spec, forms) | GJ, Emp | S3 | P2 | `staff_questions_audit.md` C8: old platform had a job-documents slot; none used in captured jobs; workaround: link in description | M-L | ~0 (R2 free tier at expected size; not measured) |
| 15 | Sectors: max 3 per job; no "Conservation" label | GJ | S3 | P2 | `staff_questions_audit.md` C6 (15 sectors, cap 3 enforced; conservation under Ecology); client decision on cap/label | S (cap) / M (label) | 0 |
| 16 | Imported jobs on both boards are separate copies (edit one at a time) | GJ | S3 | P3 | `staff_questions_audit.md` C9 | M | 0 |
| 17 | Alert management in the account (frequency, edit, add) | Cand | S2 | P2 | panel item 5 (API supports frequency; no UI) | M | 0 |
| 18 | Imported alerts without recorded consent get nothing (per operator decision 2 Dec) and members are not told | Cand | S2 | P2 | `qa/evidence/decision_switch_day_approvals_2026-12-02.md`; panel item 5; client decision: re-confirm mail on/off | S (switch) | 0 |
| 20 | Old feature links (jobsbyemail, membership-cancellation, jobWishList, clientLogin, candregisteredit) land on the sign-in page | Cand, Emp | S3 | P2 | panel item 6; B5 sign-in page links registration | S | 0 |
| 21 | Employers cannot add their own colleagues (staff only) | Emp | S3 | P3 | panel minor | M | 0 |
| 22 | CV search shown but not part of most employers' accounts | Emp | S3 | P3 | panel minor | S (copy) | 0 |
| 23 | Members who don't know their email on file: manual recovery only | Cand | S3 | P2 | panel item 8; B5 "used GreenJobs before?" route | S | 0 |
| 24 | Privacy page still describes the old site (mentions passwords and "no CV database"): false and a GDPR exposure | All | S1 | P1 | live GET 3 Dec: /ie/privacy/ and /uk/privacy/ 200, "password" x4 and "CV database" x4 each; text must be rewritten (via /redteam + legal lens) | M | 0 |
| 25 | Restore drill on the post-cutover database (last drill 28 Nov, pre-migration data); no rollback to Strategies after Sun 6 Dec | GJ | S1 | P1 | peer review; `.claude/rules/continuity.md` | M | 0 |
| 26 | Monitoring gaps: account-mail failures only logged (fixed in B5); no Worker 5xx alert; no daily journey canary; Resend is a single provider | GJ | S2 | P1 | peer review; panel item 10; uptime + ops checks are ON (`UPTIME_ENABLED`/`OPS_CHECKS_ENABLED` = "1" at 07ec63d6) | M | 0 |
| 27 | Mail deliverability: confirm SPF/DKIM/DMARC pass on real mail from send./alerts. subdomains; bounce handling | GJ, Emp, Cand | S2 | P1 | Resend domains verified 3 Dec (resend_worker_keys --check); DMARC added 2 Dec; header check of a delivered mail not yet recorded | S | 0 |
| 28 | Support route: sign-in pages send members to rashieda@greenjobs.ie / info@greenjobs.co.uk; confirm both mailboxes exist and who reads them | Cand, Emp | S2 | P1 | peer review (round-2 note R10); to verify | S | 0 |
| 29 | Static home/landing snapshot: crawlers and no-JS visitors see 22 Sept job links (mostly 410) | Cand, GJ (SEO) | S3 | P2 | `b4_prod_e2e.md` FAIL 1; B5 fixes counts, not the snapshot job list | M | 0 |
| 30 | GDPR housekeeping: retention for applications/CVs/tokens, data-subject request path, consent records for imported alerts | GJ | S2 | P2 | peer review | M | 0 |
| 31 | Accessibility and performance baselines (none recorded for production) | Cand | S3 | P3 | peer review | M | 0 |

| 32 | Multiple locations: console has one free-text location + one region per board; 75 of 167 live .ie jobs show imported multi-locations as "Dublin|| Louth|| Cork|| Limerick" (raw "||" on job pages) | GJ, Cand | S2 | P1 (display) / P2 (multi-region) | live API + job page 3 Dec 14:3x; console.js:87,104 at fb108b21; Diana 14:00 question | S (display) / M (multi-region) | 0 |
| 33 | Saved jobs: a job unsaved on one device comes back from another device | Cand | S2 | P1 | `b5_prod_e2e.md` journey 4; fix in B5.1 | S | 0 |
| 34 | Employer with 0 credits sees "Someone else edited this job" (false); pending/rejected company sees raw JSON at /employer/ (dead end) | Emp | S2 | P1 | `b5_prod_e2e.md` minors; fix in B5.1 | S | 0 |
| 35 | Banner (leaderboard) ads link off-site (Facebook, Thomson, CV-Writers): Diana asked about Featured logos (fixed); banners are paid ads (client decision: keep or track) | GJ | S3 | P2 | `b5_prod_e2e.md` journey 6 | S | 0 |
| 36 | S1 fixed: 89 dead imported jobs (Strategies DELETED/EXPIRED) shown live: 70 ie, 19 uk | Cand, GJ | S1 | P1 | FIXED (data) 3 Dec 16:00Z, audit request_id `fix-close-nonlive-strategies-2026-12-03`, before-rows R2 `greenjobs-backups/release/prod_close_nonlive_before.json`; importer rule `b15c78fc` (work branch); prod D1 read 3 Dec: 69 of the 89 were Gaia Talent ie, 16 Gaia uk | S | 0 |
| 37 | Sign-in links (one-time code in the URL) recorded by Cloudflare Workers Logs | Cand, Emp | S2 | P2 | OPEN (next release; not in B5.4) | S | 0 |
| 38 | live.js compared closing dates as calendar days: a job closing 02:00 stayed live until midnight | Cand | S3 | P1 | FIXED in B5.4 `2c26620` (full-timestamp compare, date-only closing keeps its day; `platform/b54_release.test.mjs`, `live_consistency.test.mjs`) | S | 0 |
| 39 | Company pages stale (client question A) | Cand, GJ | S2 | P2 | OPEN (awaits client answer A) | M | 0 |
| 40 | Banner (leaderboard) ads link off-site (client question C; see row 35) | GJ | S3 | P2 | OPEN (client decision) | S | 0 |
| 41 | No filter on job names in the employer console: Gaia cannot find similar titles among its jobs to close them (Diana Lupu 3 Dec 17:11) | Emp | S2 | P1 | FIXED in B5.4 `2c26620`: server-side ?q= title search + ?status= filter, every page loaded, Close selected (employer and admin lists; `platform/b54_release.test.mjs`) | S | 0 |
| 42 | Static page title said 168 / 92 live while the list showed 106 / 84 (production boards built without --stats-json) | Cand, GJ | S2 | P1 | FIXED in B5.4 `2c26620` (production `board_stats_from_api` + `stats_base` www; `smoke/test_release.py`) | S | 0 |

| 43 | AWS backup step-by-step guide for Diana (promised 1 Dec, Keith agreed 2 Dec) | GJ | S3 | P1 | OPEN, not sent (tracker A10) | S | 0 |
| 44 | How jobs reach the 9 sector websites (criteria) | GJ | S4 | P3 | ANSWERED S4 pt 1; no defect | - | 0 |
| 45 | Job titles showing "&amp;" | Cand, GJ | S3 | P1 | FIXED (section B.1) | S | 0 |
| 46 | Copy a previous job and repost | GJ | S3 | P1 | FIXED B4 (section B.4) | S | 0 |
| 47 | Copied test job 10000250 live | Cand | S3 | P1 | FIXED, 410 (section B.2) | S | 0 |
| 48 | How to edit a job after posting | GJ | S4 | P3 | ANSWERED S4 pt 11; no defect | - | 0 |
| 49 | Strategies CV exports: download, import, confirm to Keith before deletion ~10 Dec | GJ, Cand | S1 | P1 | OPEN (tracker A1, F12). URGENT 7 Dec: exports deleted ~10 Dec; 5104.zip fully in R2: 13,484/13,484 files, 1,680,399,071 bytes (R2 list 7 Dec); 0 imported; content mostly IE but under uk/, re-prefix first; second-site link owed by Keith (G49, G50) | L | 0 |
| 50 | Salary insights showed zero (stored x100) | Cand, GJ | S2 | P1 | Reported fixed in S5 pt 1; no re-check recorded here | S | 0 |
| 51 | B Corp logo: bigger, right corner, link to B Lab profile (Keith 3 Dec + Rashieda 4 Dec) | GJ | S4 | P2 | NEEDS-CLIENT (B Lab URL); tracker A7 | S | 0 |
| 52 | "Why GreenJobs" text replaced with Keith's wording | GJ | S4 | P2 | promised S4; not reported live | S | 0 |
| 53 | Advertiser ticker moved above "Latest Roles" | GJ, Emp | S4 | P2 | promised S4; not reported live | S | 0 |
| 54 | Logos on staff-posted/old-client jobs (Gold Tap, ECIU, ELVES); staff choose existing company + logo upload not built | GJ, Emp | S2 | P1 | Gold Tap 200 (6 Dec); ECIU/ELVES live check pending (B10); upload NOT BUILT (F5) | M | 0 |
| 55 | Keith's B-H build list (picker, logo upload, clicks/reports, banners, attachments, reference, staff create company, sectors, regions) | GJ | S2 | P2 | OPEN (tracker A11) | L | 0 |
| 56 | Direct payment link | GJ, Emp | S3 | P3 | NEEDS-CLIENT (provider) | M | tbd |
| 57 | Staff sign-in verification code not received (Rashieda 3 Dec) | GJ | S1 | P1 | email-code route live (D2); reply unanswered per ledger; staff sign-ins B5 | S | 0 |
| 58 | CV attached to every application email incl direct-to-client | GJ, Emp | S2 | P1 | IN-PROGRESS: on-site form verified 4 Dec; other paths untested (A4) | M | 0 |
| 59 | Migrated employer (Aether) cannot tell how to sign in | Emp | S2 | P1 | UNANSWERED; live sign-in test B3 | S | 0 |
| 60 | One font family, 2-3 sizes, consistent spacing | All | S4 | P2 | OPEN (A8) | M | 0 |
| 61 | JD editor cursor jumps to end on bold/italic/link | GJ, Emp | S2 | P1 | OPEN (A2) | S | 0 |
| 62 | JD paragraph/heading spacing inconsistent | All | S3 | P1 | OPEN (A3) | S | 0 |
| 63 | Footer text per Rashieda (Keith approved) | GJ | S4 | P2 | OPEN (A6) | S | 0 |
| 64 | Logo/branding refresh across channels | GJ | S4 | P3 | NEEDS-OPERATOR scope/price (A9) | L | tbd |
| 65 | CV visibility in account when candidate attached none (Rashieda 09:48 4 Dec) | GJ, Emp | S3 | P1 | OPEN; reply wording failed redteam (F14) | S | 0 |
| 66 | Staff download of new sign-ups, both sites, weekly for Monday newsletter (Rashieda 7 Dec) | GJ | S1 | P1 | IN-PROGRESS: files sent 7 Dec; button v2 not promoted (A15) | M | 0 |
| 67 | 12-month support-ticket CSV export (F39) | Admin | S4 | P2 | OPEN (G53) | S | 0 |
| 68 | CV retention period policy (F40) | All | S3 | P2 | WAITING client (G54) | S | 0 |
| 69 | Delete ZZ test data (F41) | All | S3 | P2 | OPEN (G55) | S | 0 |
| 70 | Ticket attachments (logs, video, screenshots) | Ticketing | S3 | P2 | CLAIMED live, untested (G52) | S | 0 |
| 71 | Invoices: GAIA company details, cc Diana, invoice for the €600 received 30 Nov | Billing | S3 | P1 | OPEN, no invoice evidence (G56) | S | 0 |
| 72 | Resend as newsletter vs Constant Contact: answer Diana | Email | S4 | P2 | OPEN (G57) | S | 0 |
| 73 | 1% for the Planet removed from new site | GJ | S4 | P2 | CLAIMED, unverified (G58) | S | 0 |
| 74 | Apply-email fallback to company-profile email; forms to Rashieda | GJ, Emp | S2 | P1 | Unverified (G59) | S | 0 |
| 75 | Banners/sponsorships run to end Dec 2027 | GJ | S3 | P2 | Unverified (G60) | S | 0 |
| 76 | Staff can edit jobs after posting (how-to answer) | Emp | S3 | P1 | OPEN (G61) | S | 0 |
| 77 | Sector domains forward after switch | Sector sites | S3 | P2 | CLAIMED, unverified (G63) | S | 0 |

## B. Fixed today (verified)
1. Job titles showing "&amp;": 0 left (D1 count after the 9b re-fix); importer decodes entities (c8d8ef49).
2. Strategies' "jvjhhb" test job: closed, 410.
3. Job-alert confirmation 403: fixed in B4, real-mail confirm PASS on production (`b4_prod_e2e.md` journey 5).
4. Copy a previous job: B4, PASS on production (journey 1).
5. Old staff admin bookmark /jobboard/admin/: 301 to /admin/ (B4).
6. Sector domains open the live board: 16/16 hosts OK (`sector_forwards_check_*.txt`).
7. Imported alert frequency: all 113 imported subscriptions are `daily` (D1 GROUP BY 3 Dec: ie 7 active + 10 pending, uk 54 active + 40 pending + 2 unsubscribed); the panel's "weekly" claim (from the 21 Nov inventory E39) is refuted.

## C. Release plan (proposed)
1. **B5** (today, after the fix pass, gate round 2, staging, your word): rows 1, 2 (self-registration), 6, 10, 11, 12, 13, 20 (partly), 23.
2. **Before Sun 6 Dec** (ours, no release; data-loss checks first): rows 3, 4, then 24, 25, 26; tonight runbook row 9c (profile changes since 08:15, 18:05 UTC).
3. **B6** (week of 7 Dec): rows 7, 8, 9, 14, 17, 2 (staff-direct), and 15/18 per client decision.
4. **Backlog** (dated with the client): rows 16, 21, 22.

## D. Questions only the client can answer (to relay, batched)
1. Row 15: keep 3 sectors per job or raise it (to 5)? Name a "Conservation" sector or keep it under Ecology?
2. Row 18: send imported alert subscribers without recorded consent one re-confirmation email, or leave them off?
3. Rows 7/9/14: confirm these old-site features are wanted back (stats, company pages, attachments) so they are planned, not declined.

## E. Reconciliation: client asks (MASTER_OPEN_ITEMS section G) -> matrix row (7 Dec)
| Ask | Row | Ask | Row | Ask | Row | Ask | Row |
|---|---|---|---|---|---|---|---|
| G1 | 43 | G13 | 15 | G25 | 36 | G37 | 61 |
| G2 | 2 | G14 | 10 | G26 | 42 | G38 | 62 |
| G3 | 15 | G15 | 14 | G27 | 54 | G39 | 58 |
| G4 | 44 | G16 | 48 | G28 | 7 | G40 | 63 |
| G5 | 45 | G17 | 32 | G29 | 39 | G41 | 51 |
| G6 | 46 | G18 | 49 | G30 | 55 | G42 | 64 |
| G7 | 47 | G19 | 36 | G31 | 56 | G43 | 54 |
| G8 | 44 | G20 | 50 | G32 | 57 | G44 | 58 |
| G9 | 2 | G21 | 51 | G33 | 58 | G45 | 65 |
| G10 | 9 | G22 | 52 | G34 | 59 | G46 | 2 |
| G11 | 6 | G23 | 53 | G35 | 38 | G47 | 54 |
| G12 | 8 | G24 | 41 | G36 | 60 | G48 | 66 |

Merge 7 Dec: G49 49 | G50 49 | G51 2 | G52 70 | G53 67 | G54 68 | G55 69 | G56 71 | G57 72 | G58 73 | G59 74 | G60 75 | G61 76 | G62 18 | G63 77 | G64 2. F01-F41 all mapped (MASTER_OPEN_ITEMS section G). Row 18 now has a client source (G62).

Rows with no client source (our own findings; kept): 1, 3, 4, 11, 12, 13, 16, 17, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 33, 34, 35, 37, 40 (40 duplicates 35).
