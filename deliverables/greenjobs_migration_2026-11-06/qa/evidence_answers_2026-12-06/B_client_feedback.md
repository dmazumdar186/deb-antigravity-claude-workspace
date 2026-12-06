# B. Client feedback since 3 Dec 2026: every ask, with status (read-only, 6 Dec 2026)

Internal QA file. Nothing sent, drafted, labelled or modified in Gmail. Not committed.

## Method and coverage
1. Mailbox connected: debolshop@gmail.com. Client mail reaches it as a copy of debanjan@prodcraft.fyi. The prodcraft.fyi Sent folder is NOT connected: `in:sent after:2026/12/03 greenjobs` = 0 results, `in:sent after:2026/12/03` = 9 threads, all non-client. Our replies are known only where a client quotes them, plus repo records (outbound_2026-12-03/*, OPERATOR_DECISIONS_2026-12-04 decisions 10 and 12, CLIENT_EMAIL_LEDGER_2026-12-04 on origin/claude/wonderful-dirac-f887yk).
2. Searches (all single page, no nextPageToken returned): `after:2026/12/03 (greenjobs OR from/to/cc greenjobs.ie OR greenjobs.co.uk)` 28 threads; `after:2026/12/03 (gaiatalent OR from/to/cc:gaiatalent.com OR "green jobs" OR strategies)` 12; `after:2026/12/03 from:debanjan@prodcraft.fyi` 3 (operator forwards); `after:2026/12/03 (Keith OR Rashieda OR Diana OR ECIU OR ELVES OR employer OR logo)` 24; `after:2026/12/02 ("Item shared with you" OR strategies.co.uk OR pbowers OR ".zip")` 2.
3. Identities: Keith Molony = keith@gaiatalent.com. Diana Maria Lupu = accounts@gaiatalent.com (also diana@greenjobs.ie). Rashieda Ely = rashieda.ely@greenjobs.ie.
4. Client threads read in full (11): 1a237af6e268d1c0 (14 msgs), 1a23cbd77fe7fbff (4), 1a241dba88b7d84e (3), 1a240d7b3301763c (2), 1a241555cd7fa60c (1, snippet + repo), 1a23c2fc5a1a57f7 (1), 1a23c92db644daff (2), 1a23ca06df696b75 (1, snippet is the full ask), 1a23cc5c28287731 (1), 1a23caca108027c1 (1), 1a24b905e7fbf78e (1, operator forward on 6 Dec 13:34Z of Keith's 3 Dec 17:08 forward).
5. Client messages in window (>= 3 Dec 00:00Z): 25 (Diana 10, Keith 8 incl. the 5104.zip forward, Rashieda 10 minus overlap; see table). Out of window but in thread: Keith 2 Dec 16:55Z "AWS Yes", Diana 2 Dec 16:57Z (login details).
6. Automated platform mail excluded: 19 threads (no-reply@send.greenjobs.ie: 12 staff sign-in codes, 2 "Worker cron alive", 2 "Application: ZZ TEST"; no-reply@send.greenjobs.co.uk: 2 sign-in links, 1 company registration).
7. Repo checked at origin/main a945b9c8 and origin/greenjobs/cv-storage-fix: MASTER_OPEN_ITEMS.md (main copy is newer, 6 Dec; only C9 differs), STATUS_FEEDBACK_2026-12-04.md (F01-F41, O01-O10), SWEEP_2026-12-06.md, HANDOFF_2026-12-06.md, evidence/apply_cv_live_2026-12-06, health_2026-12-06, promote_2026-12-06, a1_cv_import, `git log --since=2026-12-03 --all | grep -i greenjobs`.

Status key: ANSWERED (our reply) / FIXED-LIVE (evidence) / FIXED-NOT-LIVE (built, not on production) / OPEN / NOT-IN-TRACKER.

## Diana (accounts@gaiatalent.com): 16 items
| # | Date (Z) | Msg id | Ask (verbatim, <=20 words) | Status | Evidence / our reply | Tracker |
|---|---|---|---|---|---|---|
| D1 | 3 Dec 09:17 | 1a23b321f7049605 | "When we post jobs, will we still choose job categories and sectors?" | ANSWERED | S2 3 Dec 10:10Z "Sectors, yes ... Job categories, no" (quoted in 1a23b68cfbfcec01) | SWEEP G02 only |
| D2 | 3 Dec 10:17 | 1a23b68cfbfcec01 | "how will the relevant jobs go on the relevant jobs from our 9 websites? If we choose the sector?" | ANSWERED | S4 3 Dec 16:13Z point 1 (quoted in 1a23cbd77fe7fbff) | SWEEP G03 only |
| D3 | 3 Dec 10:29 | 1a23b7430aa9855a | "This job title looks strange" | FIXED-LIVE | S3 11:28Z; D1 live titles with &amp; = 0 (4 Dec) | F32 |
| D4 | 3 Dec 10:29 | 1a23b7430aa9855a | "is there still the option to copy a previous job and repost it?" | FIXED-LIVE | Copy in console.js @177d6b36; promise to confirm in thread NOT kept (see promises P2) | F31 |
| D5 | 3 Dec 10:34 | 1a23b7872cbfd034 | "also noticed this copied https://www.greenjobs.co.uk/uk/jobs/10000250/" | FIXED-LIVE | /uk/jobs/10000250/ 410 (4 Dec); S3 point 3 | F33 |
| D6 | 3 Dec 12:10 | 1a23bd063ab655f8 | "how will the relevant jobs go on the relevant jobs from our 9 websites? What the criteria?" | ANSWERED | S4 point 1 | ledger item 8 |
| D7 | 3 Dec 12:10 | 1a23bd063ab655f8 | "How do we create new clients?" | ANSWERED | S4 point 2; staff-create-company is F26 (B5.5, not live) | F26 / A11 |
| D8 | 3 Dec 12:10 | 1a23bd063ab655f8 | "Is the company page gone? (We used to have a company profile)" | FIXED-NOT-LIVE | company pages with live jobs only in B5.5 f5168311; promote a8f794d4 rolled back 6 Dec 16:26Z | F28 / A11 |
| D9 | 3 Dec 12:10 | 1a23bd063ab655f8 | "Featured Logos ... it should still stay on the GJ page" | FIXED-LIVE | featured hrefs ../uk/jobs/index.html?q=... (4 Dec) | F34 |
| D10 | 3 Dec 12:59 | 1a23bfdd672bc1e4 | "can we still choose multiple locations?" | ANSWERED | S4 point 5 (text yes; multi-region in B5.5, not live) | F27 / A11 |
| D11 | 3 Dec 14:33 | 1a23c53c9d3b50be | "Why GJ.ie have 168 live jobs? In the morning it was under 90?" | FIXED-LIVE | S4 point 6; titles 106/81, /api/jobs 106/81 (4 Dec) | F35 |
| D12 | 3 Dec 16:10 | 1a23caca108027c1 | "There is no filter on the names of the jobs" | FIXED-LIVE | console "Search job titles" @177d6b36; Close selected 200 (b5a88e3f) | F30 |
| D13 | 3 Dec 16:10 | 1a23caca108027c1 | "Gaia has over 100 jobs - I actually don't know why, as they had not so many" | NOT-IN-TRACKER | no reply visible; F30 covers only the filter; no D1 count of Gaia jobs recorded | none |
| D14 | 3 Dec 16:29 | 1a23cbd77fe7fbff | "I can still see 168 jobs" | FIXED-LIVE | S5 ~18:21Z point 2 reported done; titles 106/81 (4 Dec) | F35 |
| D15 | 3 Dec 16:38 | 1a23cc5c28287731 | "has no logo, it is an old client, Why and how can we add the logo?" | FIXED-LIVE (that job) / upload FIXED-NOT-LIVE | RSSB Logo_80977.jpg 200; S5 point 5 promised logo upload "next update" (B5.5) | F29 / A11 |
| D16 | 3 Dec 16:38 | 1a23cc5c28287731 | "how can we get stats for clients with how many views and clicks they had on jobs" | FIXED-NOT-LIVE | S5 point 6; clicks only in B5.5 | F23 / A11 |

## Keith (keith@gaiatalent.com): 16 items
| # | Date (Z) | Msg id | Ask (verbatim, <=20 words) | Status | Evidence / our reply | Tracker |
|---|---|---|---|---|---|---|
| K1 | 3 Dec 13:54 | 1a23c2fc5a1a57f7 | Fwd Strategies: "Please confirm once you've successfully downloaded ... we will permanently delete the exports in 1 week" | OPEN (deadline ~10 Dec) | 72e70038: prod account_cvs 5, 0 imported; no confirmation to Keith | A1 / F38 |
| K2 | 3 Dec 17:08 (seen via 1a24b905e7fbf78e, 6 Dec 13:34Z) | Keith original id not in mailbox | Fwd Drive share from pbowers@strategies.co.uk: "5104.zip" | NOT-IN-TRACKER (new info) | A1 RESULTS (72e70038, 10:14Z) says links "not in our mailbox"; this link arrived 3h later. Only ONE link found; Strategies said one per site (.UK and .IE). Second link still missing | A1 needs update |
| K3 | 3 Dec 15:38 | 1a23c8efa9c0fff1 | "Why does it say zero for salary insights on all jobs?" | FIXED-LIVE | /api/stats ie n_disc 40, median EUR 68.8k (4 Dec) | F19 |
| K4 | 3 Dec 15:38 | 1a23c8efa9c0fff1 | "have the BCorp logo actually connect to the BCorp site on opening page" | FIXED-LIVE | hero__bcorp-link -> bcorporation.net (4 Dec); superseded by R21 | F16 |
| K5 | 3 Dec 15:42 | 1a23c92db644daff | "Under WHY Greenjobs can you change the text to the following" | FIXED-LIVE | #h-why text matches (4 Dec) | F17 |
| K6 | 3 Dec 15:57 | 1a23ca06df696b75 | "shift the ticker with the clients advertising further up the home page above the Latest Roles heading" | FIXED-LIVE | #clients before #latest (4 Dec) | F18 |
| K7 | 3 Dec 16:47 | 1a23cceb8498f5c9 | "A - not sure what you mean - please clarify with Rashieda tomorrow morning" | ANSWERED | Rashieda answered A at 19:54Z; ack in 23:33 reply point 4; our "go through this with you tomorrow" not kept (P7) | O09 |
| K8 | 3 Dec 16:47 | 1a23cceb8498f5c9 | "B - yes - more key words from jobs" | FIXED-NOT-LIVE | B5.5 (5 sectors + keywords) | F21 / A11 |
| K9 | 3 Dec 16:47 | 1a23cceb8498f5c9 | "C - Yes - just GJ site" (banners) | FIXED-NOT-LIVE | live banners still off-site (4 Dec); B5.5 | F22 / A11 |
| K10 | 3 Dec 16:47 | 1a23cceb8498f5c9 | "D - yes" (advert click stats) | FIXED-NOT-LIVE | B5.5 | F23 / A11 |
| K11 | 3 Dec 16:47 | 1a23cceb8498f5c9 | "E - yes, some clients ask for this" (documents on jobs) | FIXED-NOT-LIVE | B5.5 | F24 / A11 |
| K12 | 3 Dec 16:47 | 1a23cceb8498f5c9 | "F - yes" (job reference field) | FIXED-NOT-LIVE | B5.5 | F25 / A11 |
| K13 | 3 Dec 16:47 | 1a23cceb8498f5c9 | "G - yes ... staff to create a company page and post a job" | FIXED-NOT-LIVE | B5.5 | F26 / A11 |
| K14 | 3 Dec 16:47 | 1a23cceb8498f5c9 | "can we set up a direct payment link?" | OPEN (NEEDS-CLIENT: provider) | we asked provider (S5 point 8); no answer | F20 / A12 |
| K15 | 3 Dec 16:47 | 1a23cceb8498f5c9 | "H - just the ones requested in the job" (multi-region) | FIXED-NOT-LIVE | B5.5 | F27 / A11 |
| K16 | 4 Dec 16:23 | 1a241de8575f0d24 | "I agree on all. Deb can you make this happen?" (Rashieda's 6 points) | OPEN | only point 3 (CV attach) is live; see R16-R22 | A2-A9 |

## Rashieda (rashieda.ely@greenjobs.ie): 22 items
| # | Date (Z) | Msg id | Ask (verbatim, <=20 words) | Status | Evidence / our reply | Tracker |
|---|---|---|---|---|---|---|
| R1 | 3 Dec 12:15 | 1a23bd4a1e5af961 | "Job Reference numbers - some clients have references on their jobs" | FIXED-NOT-LIVE | S4 point 7 (workaround); field in B5.5 | F25 / A11 |
| R2 | 3 Dec 12:15 | 1a23bd4a1e5af961 | "3 options is very minimal + I noticed there is no conservation option" | ANSWERED | S4 point 8; conservationjobsuk.com 301 to Ecology sector; >3 sectors in B5.5 | F36 / F21 |
| R3 | 3 Dec 12:15 | 1a23bd4a1e5af961 | "Bullet points+ Bold/Italics + links in job description - how do I insert, add?" | ANSWERED | S4 point 9 | ledger |
| R4 | 3 Dec 12:15 | 1a23bd4a1e5af961 | "How do we attach documents like person specification" | FIXED-NOT-LIVE | S4 point 10 (not available); B5.5 | F24 / A11 |
| R5 | 3 Dec 12:15 | 1a23bd4a1e5af961 | "How do I make edits/changes to jobs after they are posted?" | ANSWERED | S4 point 11 | ledger |
| R6 | 3 Dec 19:54 | 1a23d798708e1aed | "I'm trying to log into the GreenJobs UK admin but I'm not getting the verification code" | FIXED-LIVE | she signed in 4 Dec 09:48Z; 6 Dec staff email-code sign-in IE+UK PASS (a2adcbca); 23:33Z reply | F13 / D2 |
| R7 | 3 Dec 19:54 | 1a23d798708e1aed | "whether ... their CVs are automatically delivered to that email inbox" | FIXED-LIVE | 23:33Z reply said yes "when they upload one (the CV is optional)"; 6 Dec live E2E: employer mail with cv.pdf, Gmail 1a24b079f14381d5 (6b92a0e2) | F04 / A4 |
| R8 | 3 Dec 19:54 | 1a23d798708e1aed | Aether: "How do I log in to view/manage these? Am I already registered?" | ANSWERED | 23:33Z reply point 3; live migrated-employer sign-in still unproven | F14 / B3 |
| R9 | 3 Dec 19:54 | 1a23d798708e1aed | "the closed jobs should not show on the website - once the job expires it should be closed" | FIXED-LIVE | /api/jobs hides past-closing rows; 11512326 410; 4 rows still status live in D1 | F15 |
| R10 | 4 Dec 09:48 | 1a24074d9acdc0da | "the client Gold Tap Training logo is still not showing" | FIXED-LIVE (not told) | /uk/jobs/11517430/ Logo_83526.png 200 (4 Dec); no reply sent | F09 / A5 |
| R11 | 4 Dec 09:48 | 1a24074d9acdc0da | "it would be beneficial for them to attach their CV" | FIXED-LIVE (not told) | CV required: 6 Dec no-CV POST 400 cv_required (apply_cv_live_2026-12-06) | F04 / A5 |
| R12 | 4 Dec 09:48 | 1a24074d9acdc0da | "will the CV be available for the client to view when they log into the applications section" | OPEN (reply owed) | feature live (dashboard CV 200, 6 Dec E2E); no answer sent | F05 / A5 |
| R13 | 4 Dec 11:36 | 1a240d7b3301763c | "How do I register a client account?" | ANSWERED | our reply 4 Dec ~12:59Z, quoted in 1a2412bd79e36479 (decision 10) | F10 |
| R14 | 4 Dec 13:08 | 1a2412bd79e36479 | "Let me know once you have loaded the client and their logo" (ECIU) | FIXED-LIVE | Logo_eciu.jpg 200, job live (4 Dec); reply sent (decision 12) | F11 / B10 |
| R15 | 4 Dec 13:53 | 1a241555cd7fa60c | ELVES: "Can you please let me know when the..." (new account + logo, IE) | FIXED-LIVE | Logo_elves.jpg 200, ie job live (4 Dec); reply sent (decision 12) | F12 / B10 |
| R16 | 4 Dec 16:20 | 1a241dba88b7d84e | "Could we keep the font consistent throughout and use just two or three text sizes?" | OPEN | no commit since 4 Dec | A8 / F01 |
| R17 | 4 Dec 16:20 | 1a241dba88b7d84e | "the cursor jumps to the bottom of the description instead of staying where I'm working" | OPEN (P1) | no fix commit on any branch | A2 / F02 |
| R18 | 4 Dec 16:20 | 1a241dba88b7d84e | "Paragraph spacing is inconsistent ... Headings can also end up without enough space" | OPEN (P1) | no fix commit | A3 / F03 |
| R19 | 4 Dec 16:20 | 1a241dba88b7d84e | "make sure CVs are attached to all application notification emails, including those sent directly to clients" | FIXED-LIVE (on-site email apply) | 6 Dec E2E: apply_email job, cv.pdf attached in ~2 s (Gmail 1a24b079f14381d5); link-mode jobs go off-site (N/A); tracker A4 still IN-PROGRESS | A4 / F04 |
| R20 | 4 Dec 16:20 | 1a241dba88b7d84e | "I'd like to change the current to the following information at the bottom of the page" | OPEN | Keith approved 16:23Z; footer text not in code on any branch | A6 / F06 |
| R21 | 4 Dec 16:20 | 1a241dba88b7d84e | "make the B Corp logo slightly larger and move it to the right-hand corner ... link ... B Lab profile" | OPEN (NEEDS-CLIENT: B Lab URL) | no code change; her signature links greenjobs.co.uk/b-lab-united-kingdom-...cms.asp (old site page, not a B Lab profile) | A7 / F07 |
| R22 | 4 Dec 16:20 | 1a241dba88b7d84e | "revisit the GreenJobs logo ... consistent look across our LinkedIn pages, email signatures and newsletters" | OPEN (NEEDS-OPERATOR scope/price) | no decision recorded | A9 / F08 |
| - | 4 Dec 16:38 | 1a241ec3d058f45f | "Thanks Deb, really appreciate your assistance" | no ask | - | - |

## Counts
| Person | Items | ANSWERED | FIXED-LIVE | FIXED-NOT-LIVE | OPEN | NOT-IN-TRACKER |
|---|---|---|---|---|---|---|
| Diana | 16 | 5 | 8 | 2 | 0 | 1 |
| Keith | 16 | 1 | 4 | 7 | 3 | 1 |
| Rashieda | 22 | 5 | 8 | 2 | 7 | 0 |
| Total | 54 | 11 | 20 | 11 | 10 | 2 |
Status is the item's primary status; D15 counted FIXED-LIVE (that job's logo), D7/D10/R2 counted ANSWERED although their follow-on builds are FIXED-NOT-LIVE.

## Promises we made in sent mail since 3 Dec (reconstructed from client quotes + repo records)
| # | Sent (Z) | Source | Promise (verbatim) | Kept? | Evidence |
|---|---|---|---|---|---|
| P1 | 3 Dec 11:28 (S3) | quoted in 1a23bd063ab655f8 | "Some job titles came across ... This is now being fixed on every job." | KEPT | F32 |
| P2 | 3 Dec 11:28 (S3) | same | "A Copy button is built and tested; I will confirm in this thread when it is live." | NOT KEPT (partial) | Copy live; no confirmation in that thread (S4 point 11 mentions Copy elsewhere); outbound_2026-12-03/EMAIL_DIANA_TITLES_COPY_SENT.txt still lists it OPEN |
| P3 | 3 Dec 11:28 (S3) | same | "If you spot anything else ... forward it to me and I will fix it." | ONGOING | R16-R22 still open |
| P4 | 3 Dec 16:13 (S4) | quoted in 1a23cbd77fe7fbff | "The title ... still says 168 ... we are correcting that." | KEPT | F35 |
| P5 | 3 Dec 16:13 (S4) | same | "We are correcting the summary" (salary insights) | KEPT | F19 |
| P6 | 3 Dec 16:13 (S4) | same | "We are making all three changes" (B Corp link, Why text, ticker) | KEPT in product; live state not reported to Keith | F16-F18 |
| P7 | 3 Dec ~18:21 (S5) | ledger S5 point 7A | "Rashieda, I will go through this with you tomorrow" | NOT KEPT | no call/email on 4 Dec visible (O09) |
| P8 | 3 Dec ~18:21 (S5) | ledger S5 points 5-7 | "In the next update, staff will choose an existing company ... upload a logo"; click counts + report; A-H list | NOT YET (B5.5 not live) | A11; promote a8f794d4 rolled back 6 Dec |
| P9 | 3 Dec 23:33 | quoted in 1a24074d9acdc0da | CV "attached when they upload one" (statement of fact) | ACCURACY RISK | new-site CVs were not stored until P0 fix 58b39d27 on 4 Dec ("so employers see them again"); true now |
| P10 | 4 Dec ~12:59 | quoted in 1a2412bd79e36479 | "send us the client's logo with the company name and we add it" | KEPT | ECIU, ELVES logos live |
| P11 | 4 Dec ~12:59 | same | "we will remove the test row" | KEPT | pending ZZ Test row rejected (decision 10); approved ZZ Test company remains (A13) |
| P12 | 4 Dec (operator, decision 4) | OPERATOR_DECISIONS | CV required: "tell her when live" | NOT KEPT | live (6 Dec E2E) but no reply to Rashieda (A5) |
| P13 | 4 Dec ~16:34 | quoted in 1a241ec3d058f45f | "I would iron out all the discrepancies" | NOT YET | 1 of 6 points live (CV attach); fonts, editor, spacing, footer, B Corp, branding: no commits |
| P14 | 1 Dec (pre-window; Keith "AWS Yes" 2 Dec) | ledger commitment 1 | "I'll send Diana a step-by-step guide" (AWS backup) | NOT KEPT | no guide in repo or mail (A10) |
| P15 | 2 Dec 17:48 (S1, due 3 Dec) | quoted in 1a23b321f7049605 | "I will reply to this thread that it is ready" / "I will email you when that copy is done" | UNVERIFIED | not visible (Sent folder not connected) (O10) |
