# GreenJobs: client feedback and commitments, status with evidence (4 Dec 2026, 17:35Z)

This was a read-only audit. Nothing was sent, drafted, labelled or written to production. Every status comes from evidence gathered during this run: a live GET, a D1 SELECT run through the Cloudflare API against the `greenjobs` database (80afd052), a git object, or a Gmail message id. Where the only evidence is code at the live sha (the admin console sits behind Access), the evidence column says "code @177d6b36".

## Live baseline (verified this run)

1. `GET https://www.greenjobs.co.uk/api/health` returned 200: release `177d6b3627b5` (it contains 8c2112cd; `git merge-base --is-ancestor` true), worker_version `cfb532f5-2881-4985-bc37-73b4ecb423d2`, D1 reachable.
2. Home pages return 200 after a 301 to /uk/ and /ie/. Their titles are "GreenJobs UK — 81 live green roles" and "GreenJobs IE — 106 live green roles". `/api/jobs` lists uk 81 and ie 106.
3. D1 has `status='live'` uk 84 and ie 107. The 4 extra rows are past their closing time (ie:strat:11509871, uk:strat:11512326, 11512310, 11509872). The public API hides them, and uk:strat:11512326 returns 410.
4. Production Worker bindings (CF API, settings): `UPTIME_ENABLED=1`, `OPS_CHECKS_ENABLED=1`, `CV_STORAGE=r2`, CVS bound to bucket `greenjobs-cvs`.
5. B5.5 `f5168311` (origin/greenjobs/commit-b55) is NOT in the live release. It has not been staged, and HANDOFF_2026-12-04_morning lists 2 must-fixes for it.
6. Sources: Gmail (debolshop mailbox; the prodcraft.fyi Sent folder is not connected, so our replies are visible only where a client quotes them), qa/CLIENT_EMAIL_LEDGER_2026-12-04.md (origin/claude/wonderful-dirac-f887yk), qa/CLIENT_REQUESTS_2026-12-04.md, qa/OPERATOR_DECISIONS_2026-12-04.md, outbound_2026-12-03/, HANDOFF_2026-12-04_morning.md, qa/PRIORITY_MATRIX_2026-12-03.md, outbound_2026-11-25/OBLIGATIONS_REGISTER.md.

## New in Gmail since the ledger (4 Dec, not in CLIENT_EMAIL_LEDGER)

1. Rashieda, 09:48Z, msg 1a24074d9acdc0da: she can sign in and has edited the RSSB job. She reports that the Gold Tap logo is missing, wants CVs on email applications, and asks whether a CV is visible in the account when the candidate did not attach one.
2. Rashieda, 11:36Z, msg 1a240d7b3301763c: how to register a new client. Our reply went out 14:59 (+1); she quotes it in 1a2412bd79e36479.
3. Rashieda, 13:08Z, msg 1a2412bd79e36479: ECIU logo and client. Rashieda, 13:53Z, msg 1a241555cd7fa60c: ELVES logo and client (ie).
4. Rashieda, 16:20Z, msg 1a241dba88b7d84e: 6-point website feedback.
5. **Keith, 16:23Z, msg 1a241de8575f0d24: "Thanks for this Rashieda. I agree on all. Deb can you make this happen?"** Corrected: CLIENT_REQUESTS_2026-12-04 item 5 says the footer "awaits Keith's OK", but Keith has now approved all 6 points.
6. Deb's reply went out 18:34 (+2): "I would iron out all the discrepancies" (quoted in 1a241ec3d058f45f). Rashieda, 16:38Z, msg 1a241ec3d058f45f: thanks, no new request.

## Item table

Releases: **8c2112cd** = the live release with Worker cfb532f5. **B5.5** = f5168311, not live. **NEXT** = not built in any branch found.

| id | date (Z) | who | request (short quote) | status | evidence | release that fixes it |
|---|---|---|---|---|---|---|
| F01 | 4 Dec 16:20 | Rashieda (Keith agreed 16:23) | "keep the font consistent ... just two or three text sizes" | NOT-STARTED | no commit after 511d0f4f (which logged the request); msg 1a241dba88b7d84e | NEXT |
| F02 | 4 Dec 16:20 | Rashieda | editor "cursor jumps to the bottom of the description" on bold/italic/link | NOT-STARTED | no fix commit found; msg 1a241dba88b7d84e; P1 per CLIENT_REQUESTS | NEXT |
| F03 | 4 Dec 16:20 | Rashieda | "Paragraph spacing is inconsistent ... Headings ... without enough space" | NOT-STARTED | as F02 | NEXT |
| F04 | 4 Dec 16:20 + 09:48 | Rashieda | "CVs are attached to all application notification emails, including those sent directly to clients" | DONE-LIVE (on-site form) | live applications 1a241f9df66fe900, 1a242010539ac9ca and 1a24204710c38050 all read "CV attached."; D1: 3 applications since 14:40Z, 0 without cv_key; job pages ELVES and Aether: `type="file" ... required`; 6 live jobs are `apply_mode='link'` (external site, so no email from us) | 8c2112cd |
| F05 | 4 Dec 09:48 | Rashieda | "will the CV be available for the client ... in the applications section" | NEEDS-OPERATOR (reply owed) | the feature is live: CV stored in R2 and employer Download CV PASS (evidence/b541_cv_release/live_3d/run3_docx/RESULTS.md, commit b5a88e3f); no answer visible in Gmail; decision 6 holds the reply until fixes are live | 8c2112cd |
| F06 | 4 Dec 16:20 | Rashieda (Keith OK 16:23) | footer: "The GreenJobs Network of Websites: The specialist recruitment network ... since 2008" + B Corp text | NOT-STARTED | live footer still reads "job boards wholly dedicated to the green industry sector since 2008" on both home pages | NEXT |
| F07 | 4 Dec 16:20 | Rashieda | B Corp logo "slightly larger ... right-hand corner ... link through to our B Lab profile" | NEEDS-CLIENT (B Lab profile URL) + NOT-STARTED | live hero link goes to `https://www.bcorporation.net/` (generic site), header logo `width="96"` unchanged | NEXT |
| F08 | 4 Dec 16:20 | Rashieda | "revisit the GreenJobs logo ... consistent look across LinkedIn ... newsletters" | NEEDS-OPERATOR (new scope, price/decide) | msg 1a241dba88b7d84e; P3 in CLIENT_REQUESTS | none |
| F09 | 4 Dec 09:48 | Rashieda | "Gold Tap Training logo is still not showing" | DONE-LIVE | /uk/jobs/11517430/ 200 with `<img class="job__logo" src="/assets/logos/Logo_83526.png" alt="Gold Tap Training">`, PNG 200 (26,235 B) | 8c2112cd |
| F10 | 4 Dec 11:36 | Rashieda | "How do I register a client account?" | DONE-LIVE (answered) | reply quoted in 1a2412bd79e36479; D1 employer_registrations: 2 approved, 2 rejected, 0 pending | 8c2112cd |
| F11 | 4 Dec 13:08 | Rashieda | load ECIU and its logo | DONE-LIVE | /uk/jobs/gj-ffd0ee6d-.../ 200, logo Logo_eciu.jpg 200 (15,702 B); job live in /api/jobs | 8c2112cd |
| F12 | 4 Dec 13:53 | Rashieda | load ELVES (ie) and its logo | DONE-LIVE | /ie/jobs/gj-83ff6cd9-.../ 200, Logo_elves.jpg 200 (21,336 B); job live in /api/jobs (ie) | 8c2112cd |
| F13 | 3 Dec 19:54 | Rashieda | "not getting the verification code" | DONE-LIVE | Rashieda 09:48Z: "I've managed to log in this morning"; /api/health worker cfb532f5 (email-code IdP); allowlist of 6 per decision 1 | cfb532f5 |
| F14 | 3 Dec 19:54 | Rashieda | Aether: "How do I log in to view/manage these?" | DONE-LIVE (answered) | our reply of 3 Dec 23:33 (+2), quoted in 1a24074d9acdc0da; Aether job /uk/jobs/11518978/ 200 | n/a |
| F15 | 3 Dec 19:54 | Rashieda | answer A: "once the job expires it should be closed" | DONE-LIVE (display) | /api/jobs excludes the 4 past-closing rows; uk:strat:11512326 returns 410. Housekeeping: those 4 rows are still `status='live'` in D1 | 8c2112cd |
| F16 | 3 Dec 15:38 | Keith | "BCorp logo actually connect to the BCorp site on opening page" | DONE-LIVE | both home pages: `<a class="hero__bcorp-link" href="https://www.bcorporation.net/">` (superseded in part by F07) | live |
| F17 | 3 Dec 15:42 | Keith | "Under WHY Greenjobs ... change the text" | DONE-LIVE | both home pages, `#h-why`: "We are the longest running specialist jobsboard ... proud to be a Certified B Corporation." matches msg 1a23c92db644daff | live |
| F18 | 3 Dec 15:57 | Keith | "shift the ticker ... above the Latest Roles heading" | DONE-LIVE | both home pages: section #clients (line 73) comes before #latest (line 81) | live |
| F19 | 3 Dec 15:38 | Keith | "Why does it say zero for salary insights" | DONE-LIVE | /api/stats ie: n_disc 40, median €68.8k; D1 live jobs with sal_max > 1,000,000 = 0 | live |
| F20 | 3 Dec 16:47 | Keith | G: "can we set up a direct payment link?" | NEEDS-CLIENT | we asked for the payment provider (S5 point 8); no answer in Gmail | B5.5 (none built) |
| F21 | 3 Dec 16:47 | Keith | B: more sectors / key words | IN-PROGRESS | B5.5 f5168311 (5 sectors + keywords), not live | B5.5 |
| F22 | 3 Dec 16:47 | Keith | C: banners "just GJ site" | IN-PROGRESS | live banners still link off-site (thomsonec.com, facebook.com/GreenJobsUK) | B5.5 |
| F23 | 3 Dec 16:47 | Keith / Diana 16:38 | D: advert click stats; "stats for clients ... views and clicks" | IN-PROGRESS | D1 job_counters has views/searches, no clicks; `click` absent in code @177d6b36 | B5.5 |
| F24 | 3 Dec 16:47 | Keith / Rashieda 12:15 | E: documents attached to jobs | IN-PROGRESS | not in live code; B5.5 | B5.5 |
| F25 | 3 Dec 16:47 | Keith / Rashieda 12:15 | F: job reference field | IN-PROGRESS | D1 `jobs` has no reference column; B5.5 | B5.5 |
| F26 | 3 Dec 16:47 | Keith / Diana 12:10 | G: staff create a company + login | IN-PROGRESS | not live (only self-registration + approval); B5.5 | B5.5 |
| F27 | 3 Dec 16:47 | Keith / Diana 12:59 | H: "just the ones requested in the job" (multi-region) | IN-PROGRESS | multi-locations display live (D1 76 live rows hold "||"; job page ie/11518564 shows none); multi-region in B5.5 | B5.5 |
| F28 | 3 Dec 12:10 | Diana | "Is the company page gone?" (A) | IN-PROGRESS | company pages listing live jobs are in B5.5, not live | B5.5 |
| F29 | 3 Dec 16:38 | Diana | old client job "has no logo ... how can we add the logo?" | DONE-LIVE (RSSB) / IN-PROGRESS (upload) | RSSB job /uk/jobs/gj-d3de8c87-.../ 200 with Logo_80977.jpg 200; logo upload not in code @177d6b36 (B5.5) | live / B5.5 |
| F30 | 3 Dec 16:10 | Diana | "There is no filter on the names of the jobs" | DONE-LIVE | code @177d6b36 console.js: "Search job titles", "Close selected"; "Close selected" 200 on prod in run3 (b5a88e3f) | live |
| F31 | 3 Dec 10:29 | Diana | "option to copy a previous job and repost it?" | DONE-LIVE | code @177d6b36 console.js:229 `button('Copy', ...)` | live |
| F32 | 3 Dec 10:29 | Diana | "This job title looks strange" (&amp;) | DONE-LIVE | D1: live titles containing `&amp;` or `&#` = 0 | live |
| F33 | 3 Dec 10:34 | Diana | test job 10000250 | DONE-LIVE | /uk/jobs/10000250/ returns 410; D1 uk:strat:10000250 closed | live |
| F34 | 3 Dec 12:10 | Diana | Featured logos "should still stay on the GJ page" | DONE-LIVE | Featured employer hrefs are `../uk/jobs/index.html?q=...` and `../ie/jobs/index.html?q=...` | live |
| F35 | 3 Dec 14:33 / 16:29 | Diana | "Why GJ.ie have 168 live jobs?" | DONE-LIVE | titles show 106 and 81; /api/jobs 106 and 81 | live |
| F36 | 3 Dec 12:15 | Rashieda | "no conservation option" | DONE-LIVE (answered) | conservationjobsuk.com returns 301 to /uk/jobs/?sector=Ecology, nature recovery & biodiversity | live |
| F37 | 2 Dec 16:55 | Keith | "AWS Yes" (we promised Diana a step-by-step guide) | NOT-STARTED | no commit since 4 Dec mentions AWS; HANDOFF_2026-12-04_morning §5.2 lists it as UNANSWERED | n/a (document) |
| F38 | 3 Dec 13:54 | Keith | forward of the Strategies CV exports (deleted ~10 Dec) | NOT-STARTED (time-bound) | D1 account_cvs: 4 rows, all origin 'upload' (0 imported); no import commit | n/a (data import, before ~10 Dec) |
| F39 | 3 Dec 18:21 | us to all | ask: 12-month support-ticket CSV | NEEDS-CLIENT | no reply in Gmail | n/a |
| F40 | 4 Dec | operator, decision 8 | CV retention question to Keith | NEEDS-OPERATOR | no email to Keith visible; retention not built | NEXT |
| F41 | 4 Dec | operator, decision 10 | delete ZZ test data | NEEDS-OPERATOR | D1: 2 "ZZ Test" uk employers, 5 closed "ZZ TEST" uk jobs | n/a |

### Older commitments (Sept to Dec; from the existing ledgers, checked live where possible)

| id | date | who | commitment | status | evidence | release |
|---|---|---|---|---|---|---|
| O01 | 25 Nov register | ProdCraft | both boards live, staff post/edit/close | DONE-LIVE | baseline 1-2; Close selected 200 in run3 | live |
| O02 | 25 Nov register | ProdCraft | monitoring with alerts | DONE-LIVE | prod bindings UPTIME_ENABLED=1, OPS_CHECKS_ENABLED=1, OPS_ALERT_EMAIL set | live |
| O03 | 25 Nov register / matrix row 25 | ProdCraft | restore test before switch-over and quarterly; post-cutover drill | NOT-STARTED | docs/continuity/greenjobs.json newest last_drill 2026-11-30 (before the 3 Dec cutover) | n/a |
| O04 | 25 Nov register | ProdCraft | Google for Jobs data and sitemaps | DONE-LIVE | sitemap.xml 200 on both; JobPosting present on /uk/jobs/11517430/ | live |
| O05 | 25 Nov register | ProdCraft | forward the 8 network domains | DONE-LIVE (sample) | conservationjobsuk.com and windjobsuk.com return 301 to sector lists | live |
| O06 | 25 Nov register | ProdCraft | daily switch-over checks + access help for 10 working days | IN-PROGRESS | runs to ~17 Dec | n/a |
| O07 | 25 Nov register | ProdCraft | short weekly update to Keith | NOT-STARTED (first due ~10 Dec) | no keith_weekly commit since the switch | n/a |
| O08 | matrix row 24 | ProdCraft | privacy page described the old site | DONE-LIVE | /uk/privacy/ and /ie/privacy/ 200; "password" 0, "CV database" 0 | live |
| O09 | S5 pt 7A (3 Dec) | ProdCraft | "Rashieda, I will go through this with you tomorrow" | NEEDS-OPERATOR | Rashieda answered A in writing; no call or email on A visible 4 Dec | n/a |
| O10 | 2 Dec S1 | ProdCraft | "I will email you when that copy is done" (old-admin jobs) / "reply ... that it is ready" | NEEDS-OPERATOR (confirm sent) | no such message visible (Sent folder not connected) | n/a |

## Summary counts (51 items: F01-F41 + O01-O10; F07 counted as NEEDS-CLIENT, F29 as DONE-LIVE)

By status:

1. DONE-LIVE: 25 (F04, F09-F19, F29-F36, O01, O02, O04, O05, O08). F04, F15 and F29 are partial-scope DONE, flagged in the table.
2. DONE-STAGING: 0.
3. IN-PROGRESS: 9 (F21-F28, O06). All are in B5.5, which is not live, except O06.
4. NOT-STARTED: 8 (F01-F03, F06, F37, F38, O03, O07).
5. NEEDS-CLIENT: 3 (F07, F20, F39).
6. NEEDS-OPERATOR: 6 (F05, F08, F40, F41, O09, O10).

By person (F01-F41, counted under the "who" column's first name):

1. Rashieda: 16 (F01-F15, F36). Open: 7 (F01, F02, F03, F05, F06, F07, F08).
2. Keith: 14 (F16-F27, F37, F38). Open: 10 (F20-F27, F37, F38).
3. Diana: 8 (F28-F35). Open: 1 (F28). The logo upload in F29 is tracked under B5.5.
4. Operator/us: 3 (F39-F41), all open. Older commitments O01-O10: 5 done, 5 open.

## Top 10 open items (priority order)

1. F38: the Strategies CV exports are deleted ~10 Dec, and 0 have been imported. Download, check, import and confirm to Keith.
2. F02 + F03: editor cursor jump and spacing. P1, because they block staff editing.
3. F05: reply to Rashieda that CVs are now required, stored and downloadable in the account (decision 6 hold now cleared: F04 and F09 are live).
4. F06 + F07: footer wording (Keith approved) and the B Corp logo size, position and B Lab profile link. Ask Rashieda for the B Lab profile URL.
5. F37: the AWS step-by-step guide for Diana promised 1 Dec, still not sent.
6. B5.5 (F21-F29): fix its 2 must-fixes (separate media bucket, static boards from the live export), then stage, review and promote. This clears 9 client items.
7. O03: restore drill on the post-cutover D1. The last drill was 30 Nov, before the 3 Dec cutover.
8. F01: one font family with 2-3 text sizes, site-wide.
9. F40 + F20: ask Keith the CV-retention question and chase the payment provider name.
10. F08: rebrand. Operator to scope and price it, or decline it as new scope.
