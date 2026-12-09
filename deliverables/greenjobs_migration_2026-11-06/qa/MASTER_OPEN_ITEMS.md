## HARD EXPECTATION (operator, 7 Dec 21:32 CET): Strategies CV import, 0 margin of error
1. No extension: Strategies deletes both exports about 7 days after their email. Import inside that window.
2. 0.00 failures: every CV in 5104.zip (.IE) and 5105.zip (.CO.UK) is in R2 and mapped to its account on the right site.
3. Proof before we confirm to Strategies: zip member count = R2 object count = mapped + listed-unmatched (each with reason), sizes match, re-run is a no-op.
4. Any failure blocks the confirmation email; fix and rerun before the deadline.

# GreenJobs master open-items tracker (single source of truth)

Created 4 Dec 2026 ~18:15Z. Branch: greenjobs/cv-storage-fix. Live: release 8c2112cd line + Worker cfb532f5 (staff email-code sign-in).
Rule: an item closes only with evidence gathered at close time (live URL + status, D1 SELECT, Gmail message id, test run output, commit sha) written in its row. "Done for now" to Keith, Diana and Rashieda is allowed only when every P0/P1 row is CLOSED.
Detailed sources: qa/STATUS_FEEDBACK_2026-12-04.md (51 client items), qa/STATUS_QUALITY_2026-12-04.md, qa/STATUS_SECURITY_EMAIL_2026-12-04.md, qa/CLIENT_REQUESTS_2026-12-04.md, qa/OPERATOR_DECISIONS_2026-12-04.md, qa/TEST_MATRIX.md (on origin/claude/modest-ride-cle439), qa/PRIORITY_MATRIX_2026-12-03.md.

Status values: OPEN, IN-PROGRESS, NEEDS-OPERATOR, NEEDS-CLIENT, CLOSED.

## A. Client feedback (from STATUS_FEEDBACK: 51 items, 26 not closed)
| ID | Item | Pri | Status | Done when |
|---|---|---|---|---|
| A1 | Import Strategies CV exports (deleted ~10 Dec; password in Gmail 1a23c2fc5a1a57f7) via dpa_guard, reconcile counts, confirm to Keith | P0 | OPEN (deadline); 7 Dec ~09:15Z R2 count: 6,314 objects (898 MB) in cv_inbox/uk/_unmatched/, last write 6 Dec 19:18Z (re-run died with the 5h usage limit, 19:55Z); resumed 7 Dec with sha skip, 2h cap; 6 Dec 18:45Z R2 check: 5104.zip fetch landed 3,442 files (394 MB) in greenjobs-archive cv_inbox/uk/_unmatched/, 0 matched; content sample 60 -> 36 IE / 6 UK / 18 unclear, so the zip is mostly IRISH but filed under uk/: re-prefix to ie/ before any import | account_cvs imported rows = export rows; Keith confirmation sent |
| A2 | Job description editor: cursor jumps to the end on bold/italic/link | P1 | OPEN | browser E2E test on staging + live edit by staff |
| A3 | Job description paragraph/heading spacing inconsistent | P1 | OPEN | render test + visual check, both boards |
| A4 | CV attached to every application email incl. direct-to-client | P1 | IN-PROGRESS (on-site form verified live 4 Dec; check every other apply path) | every apply path tested live with a CV |
| A5 | Reply to Rashieda 09:48 (Gold Tap logo, CV visibility): both now true live | P1 | OPEN | reply through /redteam, sent by operator |
| A6 | Footer wording (Keith approved 16:23, msg 1a241de8575f0d24) | P2 | OPEN | live footer matches her text, both boards |
| A7 | B Corp logo larger, right corner, link to B Lab profile | P2 | NEEDS-CLIENT (B Lab URL) | live check |
| A8 | One font family, 2-3 text sizes, consistent spacing | P2 | OPEN | design tokens + visual review, phone + laptop |
| A9 | Rebrand logo + consistent LinkedIn/signature/newsletter branding | P3 | NEEDS-OPERATOR (scope and price) | decision recorded |
| A10 | AWS guide for Diana (promised 2 Dec) | P1 | OPEN | guide reviewed, sent by operator |
| A11 | B5.5 build list A-H (picker, logo upload, clicks/reports, banners, attachments, reference, staff create company, sectors, regions); 2 must-fixes (media bucket, static boards) | P1 | OPEN | staged, reviewed, promoted, live-tested per item 8 Dec: logos item partly served by F16 (asset map, 4 employers); upload (F5) still open. |
| A12 | CV retention period (ask Keith) and payment provider (G) | P2 | NEEDS-CLIENT | answers recorded |
| A13 | Delete test data (ZZ Test company, closed test jobs, test applications, test CVs) | P3 | NEEDS-OPERATOR ("delete the test data") | rows gone, D1 counts recorded |
| A15 | Rashieda 7 Dec 08:58 (msg 1a24f8322b3d79c2, cc Keith, Diana; operator fwd 1a24fa2e4b936cfb): "How do I download the new sign-ups? (for both websites)" weekly every Monday for the newsletter, which goes out TODAY | P0 | IN-PROGRESS | 7 Dec ~11Z: operator SENT the corrected email: ADDITIONS (ie 1, uk 1: old-site newsletter tick box) + FULL (ie 10, uk 25), reason given; rule per operator: old-platform consent YES and (marketing yes or new_marketing 1); 3 independent methods identical. Remaining: button newsletter-box rule (branch greenjobs/signups-newsletter-optin 87993f25) audit, merge, staging, approve promote. Earlier 7 Dec ~12Z: DEFECT in sent files: 1 person (same email in both) wrongly included: profile fields joined without site, so the UK record's marketing=True was applied to an IE registration with marketing=False. Correct counts ie 8 / uk 24; corrected files + removal given to operator to forward to Rashieda. Button v2 (00a71647) joins per site. 7 Dec ~11Z: SENT by operator (from prodcraft.fyi; msg id not visible to the connected Gmail): week 30 Nov-6 Dec files ie 9 / uk 25 = union of migrated old-platform registrations (account_profile_fields registered, marketing=True AND consent=YES per R8a), new registrations with marketing_consent=1, newsletter_subscribers; deduped, suppression applied, read-only prod D1. First cut (newsletter_subscribers only: 5/14) was WRONG and replaced before sending. Remaining: console button v2 (all three sources) on branch greenjobs/signups-export-v2 -> CI -> staging 0 FAIL/0 SKIP -> operator approve promote; open question for operator/Keith: old practice may have added registrations without marketing opt-in (31 such last week), not included. Earlier: 7 Dec ~09:10Z: no staff download exists (code: only /api/admin/accounts lookup, registrations, newsletters). Build: GET /api/admin/signups.csv?site=&from=&to= (active, consented newsletter_subscribers only) + console card, branch greenjobs/signups-export, staging full smoke 0 SKIP, then promote on operator approval. Today's list: last week straddles cutover (~3 Dec): 30 Nov-~3 Dec on old Strategies admin, ~3-6 Dec in prod D1; one-off read-only prod export refused by the session classifier, needs operator OK. Reply to Rashieda: text given to operator (no drafts) | Rashieda has downloaded IE+UK files on prod via console; reply sent (msg id) |
| A14 | Remaining items in STATUS_FEEDBACK not listed above | - | see file | each row closed there |

## B. Test coverage and user journeys
| ID | Item | Pri | Status | Done when |
|---|---|---|---|---|
| B1 | Run all 97 matrix cases (71 never run, including 26 of 43 P0) on staging AND live | P0 | OPEN | per-case PASS with evidence, 100% executed  9 Dec live_ro run (matrix_run.py, read-only, IE+UK): 26 of 186 rows executed, 21 PASS, 5 FAIL, 160 NOT_AUTOMATED (need sign-in, inbox, staging/live writes or CI). FAILs: employer page misses roles posted today (IE 86 of 91, UK 3 of 4; root cause fixed in 3bf05160, not deployed); job page has no link to the employer page (IE+UK); IE home 3032 ms vs 3000 ms budget (timed through proxy, UK passed). Evidence qa/evidence/matrix_live_ro_2026-12-09.json |
| B2 | Migrated candidate signs in by emailed link on live, sees migrated profile/CV | P0 | OPEN | real sign-in evidence |
| B3 | Migrated employer (e.g. Aether) signs in by link on live, sees jobs/applications | P0 | OPEN | real sign-in evidence. 9 Dec (live D1, thread 1a25aa405218dcb6): CHM Recruit login was mapped only to the expired .ie employer, so on .co.uk it saw a candidate page; audited upsert linked it to uk:strat:64739 (request_id ops:chm-uk-login-2026-12-09); scope query now returns ie+uk for CHM and Mattinson; sweep found no other active cross-site gap. Signed-in click-through NOT proven (needs client inbox). Reply to Rashieda blocked at redteam round cap, sha12 3233acdaa5b6. Evidence: qa/evidence_chm_login_2026-12-09.md. 9 Dec guardrails on branch (not yet staging): EMPLOYER_SCOPE_HINTS flag (on in staging only), recovery keeps expiry and skips staff-disabled links, importer cross-site gate on by default, migration 0017, monitor cross-site check; branch suites Python 1262 pass (18 old tmp_root fixture errors, not in CI), JS 572/572 |
| B4 | Candidate sees own applications in profile after applying | P1 | OPEN | live E2E |
| B5 | Every staff address signs in on live: keith@, accounts@, diana@, rashieda.ely@, rashieda@ (debanjan@ done) | P0 | NEEDS-CLIENT (they sign in once) | each sign-in observed |
| B6 | Cross-employer CV isolation proven on LIVE (staging only so far) | P1 | OPEN | live 404 evidence |
| B7 | Job alerts, registration confirm, approval, staff notice, expiry, newsletter: delivered to a real inbox | P1 | OPEN | Gmail message ids |
| B8 | Candidate confirmation/welcome email does not exist in code | P1 | OPEN | built, tested |
| B9 | Parity spec vs Indeed / Welcome to the Jungle and the old site, per role; tests for each behaviour | P1 | OPEN | spec file + tests mapped |
| B10 | Logo shown on a staff-posted job on LIVE for ECIU/ELVES once Rashieda posts | P1 | OPEN | live job page img 200 8 Dec: GRE-4 put logos live for Balfour Beatty, Egis, RES, JBA via the asset map (F16); ECIU/ELVES still need a staff-posted job. |
| B11 | UK compass/sectors/insights show 40 of 80 (Ireland-located UK jobs excluded) | P2 | OPEN | decision + fix |
| B12 | Search cache shows a closed job for up to 5 min after closing | P2 | OPEN | purge on close, test |
| B13 | Unexplained auto-press of the registration link at 11:51:57Z (duplicate pending company) | P2 | OPEN | cause found, guard added |

## C. Severity/priority list, staging/live parity, CI/CD, metrics
| ID | Item | Pri | Status | Done when |
|---|---|---|---|---|
| C1 | Update PRIORITY_MATRIX with every bug from 3-4 Dec | P1 | OPEN | file current, linked here |
| C2 | Staging made prod-like: same vars/bindings (about 31 differ), custom-domain-like hosts with apex->www, real mail to test inboxes, prod-shaped data | P0 | OPEN | parity diff = 0 except documented secrets |
| C3 | CI green: greenjobs-ci passing; CD-staging, promote, monitor, backup, audit workflows succeed | P0 | OPEN | Actions run ids |
| C4 | Release gate requires CI + full matrix on staging before promote | P0 | OPEN | gate test that blocks a failing build |
| C5 | Daily production E2E run of the matrix with alerts | P0 | OPEN | scheduled runs with recorded output |
| C6 | Merge greenjobs/cv-storage-fix (and monitor-fixes cfabed7d) to main (about 41 conflicts) so the Telegram DNS and cert alerts stop | P1 | OPEN | main contains them; alerts silent 24h |
| C7 | Metrics/OKRs: defined, measured on a schedule (uptime, apply success, email delivery, sign-in success, jobs live vs stats) | P1 | OPEN | dashboard + recorded runs |
| C8 | Restore drill (none since cutover) and continuity register current | P1 | OPEN | drill evidence |
| C9 | Migration numbering: renumber B5.5 0015 to 0016 before merge | P2 | OPEN (6 Dec: NOT renamed) | integration tree has one 0015 (0015_staff_idp.sql, applied on prod D1 by that name, read-only SELECT d1_migrations 6 Dec). B5.5 `0015_clicks_job_extras_attachments.sql` lives only on origin/greenjobs/commit-b55 and is already applied on staging D1 under that name, so a rename would re-run it there (tables exist). Renumber on commit-b55 only together with an UPDATE of staging d1_migrations.name, or keep the name (wrangler orders by filename; both apply) |

## D. Email and security
| ID | Item | Pri | Status | Done when |
|---|---|---|---|---|
| D1 | HTTPS-only on all zones | P0 | CLOSED 4 Dec ~18:00Z | http -> 301 https verified on jobs, API, apex |
| D2 | Cloudflare PIN codes missing (15:17Z, 15:19Z); our email-code route is live as the fix | P1 | IN-PROGRESS | cause found or PIN route removed by decision |
| D3 | Google Analytics on verify page can leak the one-time token | P1 | OPEN | GA removed from token pages, test |
| D4 | DMARC p=none, no reporting | P2 | OPEN | rua set, then quarantine after reports |
| D5 | SPF/DKIM/DMARC pass not verified from message headers | P2 | OPEN | Authentication-Results recorded |
| D6 | Spam check for client mailboxes (greenjobs.ie via webhostingireland) | P1 | NEEDS-CLIENT | their admin allowlists senders, test delivered |

## E. Honesty log (claims made without proof on 4 Dec; never repeat)
1. Said old-site applications show CVs: false (0 application_files).
2. Said all companies after 21 Nov lack logos: actually 5 jobs.
3. Said one test email to Diana/Rashieda: they got two.
4. Said the footer awaited Keith: he approved at 16:23.
5. Treated the Cloudflare PIN as a working route: PINs went missing on live.
6. Cited "3,151 checks pass" as coverage: 3,092 test only the static build.
7. Time estimate of 30-45 min: took three failed promotes.

## F. 6 Dec evening (session_01MJWNLjP5SFXSHLu1LJLApE, checks run ~19:40-19:50 CET)
| ID | Item | Pri | Status | Evidence |
|---|---|---|---|---|
| F1 | Staging full smoke blocked: staging-gj Access app has no Service Auth policy; smoke token secret unavailable | P0 | DONE | Service Auth policy + token bf831f2c added 6 Dec evening; full smoke green, see F15 |
| F2 | 5104.zip = .IE export (site 5104) stored under R2 cv_inbox/uk/; must be re-prefixed to ie/ and matched against IE accounts only | P0 | IN PROGRESS 8 Dec: re-imported to cv_inbox/ie/ (13,484 of 13,484, 1,680,399,071 bytes, 0 failed, rerun no-op). The 13,484 old copies under uk/ are byte-identical to ie/ (key+size) and kept until the operator says delete; IE account matching still to do | see A1 |
| F4 | Gmail sweep 6 Dec 18:50Z->7 Dec ~09:10Z | - | DONE | 11 threads: 1 client ask (A15, 1a24f8322b3d79c2); rest system mail (cron alive, staff codes, QA apply) + operator fwd 1a24b905e7fbf78e (A1) |
| F3 | Gmail sweep 6 Dec 18:40Z->18:50Z | - | DONE | 9 threads, all system mail + operator forward 1a24b905e7fbf78e (5104.zip, already A1); no new client asks |
| F4 | Admin console returns 500 | P0 | OPEN | evening handoff 6 Dec §5 (A_tracker_matrix_stories.md). 9 Dec re-check (worker, read-only live): cause was the unindexed admin jobs query; fix in code (platform_worker/src/routes/admin.js listAdminJobs 182-213 + migration 0016_admin_jobs_index.sql), live since release 8ce1cb92; prod D1 has the 0016 index (read-only query). NOT PROVEN: /admin and /api/admin/jobs 200 need a staff Access sign-in (anon gets 302 to login); B5 |
| F5 | Logo upload for employers/staff NOT BUILT | P1 | OPEN | same source; Q6 8 Dec: GRE-4 (F16) shipped 4 logos by asset map in code; self-service upload still not built. |
| F6 | Monitoring never ran | P1 | OPEN | same source; Q12 |
| F7 | DMARC p=none on sending domains | P1 | OPEN | same source; Q9 |
| F8 | Cloudflare TLS min 1.0 and SSL mode "full" (not strict) | P1 | OPEN | same source; Q10 |
| F9 | UK application mail sent from send.greenjobs.ie | P1 | OPEN | same source |
| F10 | B8: no candidate confirmation email after apply | P1 | OPEN | same source; Q7 |
| F11 | XXE risk in gaia_feed_sync.py:756 (XML parse) | P1 | OPEN | same source; Q10 |
| F12 | A1 re-prefix uk/ -> ie/: per-file classify dry run, then copy, verify counts, delete source; plan reported before any delete | P1 | IN PROGRESS | Dry run 6 Dec (cv_inbox_site_classify.py, read-only) over 4,044 objects: ie 2,186 / uk 697 / unclear 1,117 / unreadable 44. Fetch STILL RUNNING (4,343 objects, latest 18:51Z at recount; 35 duplicate ETags): re-run the dry run after the fetch ends, then hand-check ie/unclear samples (UK postcode regex can hit Eircodes) before --execute |
| F13 | PRIORITY_MATRIX_2026-12-03.md stale since 3 Dec 16:40Z (40 rows); TEST_MATRIX 71/97 never run (26 P0) | P2 | OPEN | evening handoff §5 |
| F14 | §9.4 client replies (redteam, 6 Dec evening) | P1 | OPEN | Drafts in .tmp/redteam/drafts (not committed, not sent). Copy-button (Diana) 4/4 PASS round 2; Keith 5104/second link/payment 4/4 PASS round 2 (asks Keith NOT to confirm download to Strategies yet); ledger record refused (verdict files not byte-identical to logged lens output; Keith "Irish" ungrounded token) -> re-run lenses + record next session. Rashieda FAILED at round-2 cap: "applications since 4 Dec can download the CV" overclaims (CV optional until required-CV change, storage fix 58b39d27 mid-4 Dec) -> operator decides wording. Diana "100 jobs" dropped: already answered in our 3 Dec 20:21 reply point 4 (msg 1a24074d9acdc0da). Gold Tap logo rechecked live 6 Dec: Logo_83526.png 200. |
| F15 | staging-gj smoke in FULL mode (access board_service_token, admin flow via board hosts) | P0 | DONE | 6 Dec 20:08 CET, stage.sh --execute at 8f248ab (code 61124c5): smoke staging-gj (full) PASS, 63 PASS / 0 SKIP / 0 FAIL; admin_list_concurrency 10/10 200 burst 0.7s; record .tmp/greenjobs_release/staging-gj/deploy_record.json. Mail still DRY_RUN: apply checks pass on delivery=dry_run (no inbox proof) |
| F16 | GRE-4 logos (Balfour Beatty, Egis, RES, plus JBA Consulting) released 8 Dec: staging-gj full smoke 64/0 FAIL/0 SKIP, promoted 33dc73c2 ~19:38Z, PNGs 200 + sha256 match, Playwright naturalWidth>0 on 4 live job pages | P1 | DONE | qa/evidence_gre4_2026-12-08.md (release section). NOT PROVEN: real apply with CV (7d), staff sign-in, prod export_auth (SKIP) |
| F18 | Live job page: "Apply on ..." button label overflows the green button (Balfour Beatty, JBA Consulting pages; screenshot review 8 Dec) | P2 | OPEN | live screenshot after fix |
| F19 | Post-release real apply with CV needs a safe live job routed to our inbox (needs prod admin/Access credential, out of scope 8 Dec) | P1 | OPEN | apply + inbox message id |
| F20 | Gmail sweep 8 Dec 19:00Z->~19:55Z (greenjobs.ie/.co.uk, gaiatalent.com, strategies.co.uk, tickets) | - | DONE | 3 threads, no new client ask: GRE-4 ticket notice 1a2564b5e35255e2 (= F16), Worker cron alive 1a254b01e5edbcbf (system), Cloudflare R2 pricing notice 1a256350f67357e1 (vendor) |
| F17 | Gmail sweep 7 Dec 00:00Z->8 Dec 19:00Z (greenjobs.ie/.co.uk, gaiatalent.com, strategies.co.uk) | - | DONE | 3 threads: Rashieda 1a251e1960dc124a (G65, G66); 2x Worker cron alive (system) |
| F21 | JBA Consulting logo replaced with Rashieda's file (msg 1a2598715c1c5708, 9 Dec 06:39Z) | P1 | DONE | staging-gj full smoke PASS 0 SKIP, CI 48276843937 success, PROMOTE OK 8ce1cb92; live .co.uk and .ie Logo_64129.png 200, sha256 30918d4ebb2cb0d1 = repo; JBA job page renders 200x200. Staff sign-in + /api/admin/jobs 200 NOT PROVEN (needs human). Evidence: evidence_gre4_2026-12-08.md |
| F22 | Gmail sweep 9 Dec: Diana activated her Tickets login (msg 1a25a0e966690b66, 09:07Z, diana@greenjobs.ie) | - | LOGGED | B5 staff sign-in: diana@ Tickets account active; site staff sign-in still to prove |
| F23 | GRE-5 [Critical] job description editor (Rashieda, ticket 149, 9 Dec 13:58 CET): caret jumps to end after bold/list/any edit; no undo; raw codes visible while editing; spacing lost | P0 | IN_PROGRESS | ticket https://prodcraft-tickets.prodcraft.workers.dev/t/149; 9 Dec: fixed on branch claude/clever-gates-ojqtcb (merge 5bb241a1): rich-text editor keeps caret and undo (Undo/Redo buttons), no raw tags, spacing kept; public API sanitises editor HTML; 20k limit checked client-side. Checked in this container: platform JS suite 572/572 pass incl. 7 real-Chromium editor tests. Staging-gj 9 Dec ~14:45 CET (cloud runner, CD-staging GitHub secrets empty): sha ce64f478 deployed, D1 migration 0017 applied, full smoke 68 PASS / 0 SKIP / 0 FAIL incl. admin write flow, STAGE OK, promotable; gj-build.txt on staging serves ce64f478. Editor UI itself not exercised by the staging smoke (covered by the 7 browser tests on the same sha). Production promote started; FAILED ~13:50Z on stats_parity (home salary.n_jobs 105 vs stats 109 on ie, 110 vs 118 on uk, 3/3 attempts each), auto-rolled back (Pages ie bebc7111, uk 1d77e6e5); read-only smoke after rollback still FAILS the same check, so it is the stale home salary snapshot vs live count, not the release (scratchpad promote_ce64.log lines 429-485). NOT live. |
| F24 | GRE-6 [Critical] "No jobs on ConservationJobs even though there are roles that should show on that page" (Rashieda, ticket 150, 9 Dec) | P0 | IN_PROGRESS | ticket https://prodcraft-tickets.prodcraft.workers.dev/t/150; live read-only sweep 9 Dec (evidence/live_sweep_2026-12-09.md F1, F3): (1) all 30 sector pages re-render the whole board after JS runs; (2) client search haystack omits the description: server vs client IE conservation 3 vs 0, renewable 30 vs 11; UK conservation 6 vs 1, renewable 32 vs 18. ConservationJobs landing showed 22/22 in 4 of 5 runs; 1 run blocked same-origin CSS/logos as csp (lead, not reproduced). Fix in progress on a worker branch; ships via staging full smoke 0 SKIP |
| F25 | Employer pages /{ie,uk}/employers/* served from a stale static Pages snapshot: no Worker route, so employerRoute never runs (found by the 9 Dec live sweep, F2) | P0 | IN_PROGRESS | live 9 Dec: uk/chm-recruit 404 with 1 live job; uk/gaia-talent shows 1 of 43; NRW 3 of 5; RES 3 of 4; ie/gaia 86 of 88. Fix (route to Worker, snapshot as D1-failure fallback, per-employer count == D1 test) on a worker branch; ships via staging full smoke 0 SKIP. Evidence: evidence/live_sweep_2026-12-09.md F2 |
| F26 | Keyword landing pages are static and drift from D1 (9 Dec live sweep, F4) | P1 | IN_PROGRESS | live 9 Dec: /uk/sustainability-jobs-uk/ 5 vs D1 8; /uk/ecology-jobs-uk/ 16 vs 19; /ie/renewable-energy-jobs-ireland/ 6 vs 7. Fixed together with F25 |
| F27 | 4 Dec prod FAILs re-run live 9 Dec ~13:30Z (worker, read-only) | P0 | DONE | (1) J3-SEARCH-004 home stats: Playwright 8/8 pages PASS (www, apex, /ie/, /uk/ both boards), /api/stats 200, all figures + 9 sector cards match, 0 mismatches; (2) J6-SEC-002 plain HTTP: GET/HEAD/POST on jobs, /api/jobs, sign-in, job, sector, account, admin, sitemap all 301 to https on both boards and all 8 other jobsuk zones (Always Use HTTPS on since ~4 Dec 18:00Z); (3) LINKS: crawl .ie 130 pages / 216 job links, .co.uk 139 pages / 234 job links, 0 non-200. Worker JS 578/578, Python run_all 3151 checks pass on ce64f478 |
| F28 | Found by the 9 Dec re-check, not yet fixed: (1) static home 'Latest roles' can link to jobs staff closed since the last build (same static-snapshot class as F25/F26); (2) www.greenjobs.ie/sitemap.xml lists bare-domain URLs incl. /uk/ paths; (3) CSP blocks the Cloudflare Insights beacon | P1 | OPEN | (1) folded into the F25/F26 fix scope check; (2) and (3) after the P0s |
| F29 | Cross-posted job (IE+UK) with Salary from/to shows the same number as EUR on ie and GBP on uk: console has no currency field, validate.js:213-214 defaults GBP on uk / EUR on ie per site (admin.js:266-281 validates each site). Diana 9 Dec 13:54Z (msgs 1a25b162e515f83e, 1a25b198161bc6da): 4 Gaia cross-posts 13:26-13:43Z created with sal_min/max; she moved salaries to the Salary text box 13:51-13:59Z (audit_log). Salary text renders verbatim (pages.js:177; live uk gj-61f7a8a0 shows '55000€ - 90000€', 9 Dec ~14:00Z) | P1 | OPEN | fix + test: cross-post keeps the entered currency on both sites |
| F30 | Job page salary insight says "This employer hasn't published a salary" with a £/€ sector range when only the Salary text box is filled (render/lib.js:412; live on all 4 Gaia uk pages 9 Dec ~14:00Z) | P2 | OPEN | live page with sal_text shows no 'hasn't published' line |
| F31 | Edit in the posting console fills the form at the top of the page, above the jobs table, with no scroll (live 8ce1cb92 console.js form line 114, table line 154, 0 scrollTo/scrollIntoView; same in ce64f478). Kirsty (CHM) 9 Dec 15:45 via Rashieda msg 1a25b142deac2d2e: 'When I click edit, I have to scroll back up'. Keith 9 Dec 15:36 CET on the same thread (operator chat paste; not in the connected inbox): 'We need to prioritise this asap' | P1 | FIXED IN CODE, NOT LIVE: console.js fill() and copyJob() call form.scrollIntoView; tests/greenjobs_redesign/platform/console_desc_editor_browser.test.mjs 'Edit/Copy from the bottom of the jobs table scrolls the form into view' failed before the fix (form top -1762.6 / -1803.6 px) and pass after; editor browser + toolbar suites 14 pass 0 fail 0 skip (9 Dec, cloud container). Ships in tonight's GRE-5 release | Playwright on live after release: Edit scrolls the form into view |
| F32 | Rashieda's 9 Dec 12:47 job link for CHM had 'Hi ' inside the path (/Hi%20uk/jobs/gj-befa6515...) = 404; correct /uk/jobs/gj-befa6515-1e03-4780-9c4c-70267266b981/ = 200 (curl 9 Dec ~14:05Z). Kirsty's 4 edits of befa6515 13:37-13:59Z succeeded (audit_log, actor domain chmrecruit.co.uk) | P2 | DONE (reply drafted) | corrected link in reply |

## G. Client asks register: every recommendation/ask from Keith, Diana, Rashieda (7 Dec reconciliation)
Sources: CLIENT_EMAIL_LEDGER_2026-12-04.md items 1-35 (origin/claude/wonderful-dirac-f887yk), Rashieda's 6 points 4 Dec (msg 1a241dba88b7d84e, Keith agreed 1a241de8575f0d24) = "the 41 points"; plus a Gmail sweep 7 Dec of greenjobs.ie / greenjobs.co.uk / gaiatalent.com / strategies.co.uk since 4 Dec (25 threads, 1 page; 6 client threads, rest system mail) adding G42-G48. "Answered" = our reply is quoted in a client mail; it is NOT "done" unless the status says so with evidence. Matrix row = PRIORITY_MATRIX_2026-12-03.md section A.
| ID | Who, date (UTC) | Msg id | Ask | Status | Matrix row | Tracker |
|---|---|---|---|---|---|---|
| G1 | Keith 2 Dec 16:55 | 1a237af6e268d1c0 | AWS yes: step-by-step backup guide for Diana | OPEN (promised 1 Dec, not sent) | 43 | A10 |
| G2 | Diana 2 Dec 16:57 | 1a237b1353284455 | Details to log in and post jobs | ANSWERED S1 2 Dec | 2 | - |
| G3 | Diana 3 Dec 09:17 | 1a23b321f7049605 | Still choose categories and sectors? | ANSWERED S2 | 15 | - |
| G4 | Diana 3 Dec 10:17 | 1a23b68cfbfcec01 | How jobs reach the 9 sector websites | ANSWERED S4 pt 1 | 44 | - |
| G5 | Diana 3 Dec 10:29 | 1a23b7430aa9855a | Job title looks strange (&amp;) | ANSWERED S3; fixed (matrix B.1) | 45 | - |
| G6 | Diana 3 Dec 10:29 | 1a23b7430aa9855a | Copy a previous job and repost | ANSWERED S3/S4; live B4 (matrix B.4) | 46 | - |
| G7 | Diana 3 Dec 10:34 | 1a23b7872cbfd034 | Copied test job 10000250 visible | ANSWERED S3; closed 410 (matrix B.2) | 47 | - |
| G8 | Diana 3 Dec 12:10 | 1a23bd063ab655f8 | Criteria for jobs on the 9 websites | ANSWERED S4 pt 1 | 44 | - |
| G9 | Diana 3 Dec 12:10 | 1a23bd063ab655f8 | How do we create new clients? | ANSWERED S4 pt 2; staff-direct create not built | 2 | A11 |
| G10 | Diana 3 Dec 12:10 | 1a23bd063ab655f8 | Company profile page gone? | ANSWERED S4 pt 3 (our defect); OPEN | 9 | - |
| G11 | Diana 3 Dec 12:10 | 1a23bd063ab655f8 | Featured logos must stay on GJ | ANSWERED S4 pt 4 "done" | 6 | - |
| G12 | Rashieda 3 Dec 12:15 | 1a23bd4a1e5af961 | Job reference numbers | ANSWERED S4 pt 7 (workaround); OPEN build | 8 | A11 |
| G13 | Rashieda 3 Dec 12:15 | 1a23bd4a1e5af961 | 3 sectors too few; no Conservation | ANSWERED S4 pt 8; OPEN decision | 15 | A11 |
| G14 | Rashieda 3 Dec 12:15 | 1a23bd4a1e5af961 | Bullets/bold/italic/links in description | ANSWERED S4 pt 9 (toolbar) | 10 | - |
| G15 | Rashieda 3 Dec 12:15 | 1a23bd4a1e5af961 | Attach documents (person spec) | ANSWERED S4 pt 10 (not available); OPEN | 14 | A11 |
| G16 | Rashieda 3 Dec 12:15 | 1a23bd4a1e5af961 | Edit jobs after posting | ANSWERED S4 pt 11 | 48 | - |
| G17 | Diana 3 Dec 12:59 | 1a23bfdd672bc1e4 | Multiple locations | ANSWERED S4 pt 5; "||" display OPEN | 32 | - |
| G18 | Keith 3 Dec 13:54 | 1a23c2fc5a1a57f7 | Strategies CV exports: download + confirm before ~10 Dec | OPEN (deadline) | 49 | A1 |
| G19 | Diana 3 Dec 14:33 | 1a23c53c9d3b50be | Why GJ.ie 168 live jobs? | ANSWERED S4 pt 6; fixed (row 36) | 36 | - |
| G20 | Keith 3 Dec 15:38 | 1a23c8efa9c0fff1 | Salary insights show zero | ANSWERED S4/S5 pt 1 "fixed" | 50 | - |
| G21 | Keith 3 Dec 15:38 | 1a23c8efa9c0fff1 | B Corp logo links to B Corp site | IN PROGRESS per S4; not reported live | 51 | A7 |
| G22 | Keith 3 Dec 15:42 | 1a23c92db644daff | "Why GreenJobs" text replaced | IN PROGRESS per S4; not reported live | 52 | - |
| G23 | Keith 3 Dec 15:57 | 1a23ca06df696b75 | Advertiser ticker above "Latest Roles" | IN PROGRESS per S4; not reported live | 53 | - |
| G24 | Diana 3 Dec 16:10 | 1a23caca108027c1 | Filter on job names | ANSWERED S5 pt 3; fixed B5.4 (row 41) | 41 | - |
| G25 | Diana 3 Dec 16:10 | 1a23caca108027c1 | Why Gaia has 100+ jobs | ANSWERED S5 pt 4 | 36 | - |
| G26 | Diana 3 Dec 16:29 | 1a23cbd77fe7fbff | Still see 168 jobs | ANSWERED S5 pt 2; fixed (row 42) | 42 | - |
| G27 | Diana 3 Dec 16:38 | 1a23cc5c28287731 | Old client job has no logo; how to add | ANSWERED S5 pt 5 (moved); logo upload NOT BUILT | 54 | F5 |
| G28 | Diana 3 Dec 16:38 | 1a23cc5c28287731 | Stats: views and clicks per client | ANSWERED S5 pt 6; clicks/report OPEN | 7 | A11 |
| G29 | Keith 3 Dec 16:47 | 1a23cceb8498f5c9 | Clarify question A with Rashieda | ANSWERED S5 7A; see G35 | 39 | - |
| G30 | Keith 3 Dec 16:47 | 1a23cceb8498f5c9 | Answers B-H (build list) | ACKNOWLEDGED S5 pt 7; OPEN | 55 | A11 |
| G31 | Keith 3 Dec 16:47 | 1a23cceb8498f5c9 | Direct payment link | NEEDS-CLIENT (provider question S5 pt 8) | 56 | A12 |
| G32 | Rashieda 3 Dec 19:54 | 1a23d798708e1aed | No verification code for UK admin sign-in | UNANSWERED per ledger; email-code route live (D2) | 57 | D2, B5 |
| G33 | Rashieda 3 Dec 19:54 | 1a23d798708e1aed | CVs delivered to client email inbox | UNANSWERED per ledger | 58 | A4 |
| G34 | Rashieda 3 Dec 19:54 | 1a23d798708e1aed | Aether: how to log in / details | UNANSWERED per ledger | 59 | B3 |
| G35 | Rashieda 3 Dec 19:54 | 1a23d798708e1aed | Answer A: expired jobs must close | UNANSWERED (decision not acknowledged); row 38 fixed closing time | 38 | - |
| G36 | Rashieda 4 Dec | 1a241dba88b7d84e | One font family, 2-3 sizes, spacing | OPEN | 60 | A8 |
| G37 | Rashieda 4 Dec | 1a241dba88b7d84e | JD editor cursor jumps to end | OPEN | 61 | A2 |
| G38 | Rashieda 4 Dec | 1a241dba88b7d84e | JD paragraph/heading spacing | OPEN | 62 | A3 |
| G39 | Rashieda 4 Dec | 1a241dba88b7d84e | CV attached to all application emails incl client | IN-PROGRESS (on-site form verified 4 Dec) | 58 | A4 |
| G40 | Rashieda 4 Dec (Keith OK 1a241de8575f0d24) | 1a241dba88b7d84e | New footer text | OPEN | 63 | A6 |
| G41 | Rashieda 4 Dec | 1a241dba88b7d84e | Bigger B Corp logo, right corner, link to B Lab | NEEDS-CLIENT (B Lab URL) | 51 | A7 |
| G42 | Rashieda 4 Dec | 1a241dba88b7d84e | Logo/branding refresh (LinkedIn, signature, newsletter) | NEEDS-OPERATOR | 64 | A9 |
| G43 | Rashieda 4 Dec 09:48 | 1a24074d9acdc0da | Gold Tap logo missing | Logo_83526.png 200 rechecked 6 Dec; reply NOT sent | 54 | A5 |
| G44 | Rashieda 4 Dec 09:48 | 1a24074d9acdc0da | CVs on email applications | see G39; reply NOT sent | 58 | A5 |
| G45 | Rashieda 4 Dec 09:48 | 1a24074d9acdc0da | Is a CV visible in account if candidate attached none? | OPEN; reply NOT sent (F14 wording failed redteam) | 65 | A5, F14 |
| G46 | Rashieda 4 Dec 11:36 | 1a240d7b3301763c | How do I register a client account (create accounts, upload logos) | ANSWERED 4 Dec 14:59 (quoted in 1a2412bd79e36479); staff create + logo upload not built | 2 | A11 |
| G47 | Rashieda 4 Dec 13:08 / 13:53 | 1a2412bd79e36479, 1a241555cd7fa60c | Load ECIU (UK) and ELVES (IE) accounts + logos so she can post | NOT VERIFIED here (no confirmation reply found); live logo check pending | 54 | B10 |
| G48 | Rashieda 7 Dec 08:58 | 1a24f8322b3d79c2 | How do I download new sign-ups (both websites), weekly for Monday newsletter | IN-PROGRESS: files sent by operator 7 Dec; staff download button not yet promoted | 66 | A15 |
| G49 | Keith 3 Dec 13:54 / 17:08 (Paul Bowers, Strategies) | 1a23c2fc5a1a57f7, 1a24b905e7fbf78e | **URGENT: Strategies CV exports are deleted around 10 Dec.** 5104.zip downloaded in full: 13,484 of 13,484 files in R2 greenjobs-archive cv_inbox/uk/_unmatched (1,680,399,071 bytes, R2 list 7 Dec). 0 CVs imported yet; content mostly IE, re-prefix before import. Second-site link still owed | OPEN, urgent, deadline about 10 Dec | 49 | A1 |
| G50 | Keith (owes), 7 Dec | session-only (VJ44) | CORRECTED 7 Dec 21:00 CET: the MISSING export is .CO.UK (site 5105), not .IE. 5104.zip IS the .IE export (site_tags_2026-12-03.json: ie jobs site 5104, uk 5105). Ask for the UK link, before about 10 Dec | SUPERSEDED 8 Dec: 5105.zip fetched from an operator-held Drive copy (8,252,078,790 bytes, 80,059 CVs), no ask to Keith or Strategies needed; import to cv_inbox/uk/ running | 49 | A1 |
| G51 | Keith, Rashieda, Diana, 6 Dec | session-only (mLm2) | The GreenJobs logins email to all three | SENT 7 Dec 09:00 Irish time from the operator's own mailbox, not debolshop (operator-reported; not visible in the connected Gmail) | 2 | A11 |
| G52 | Staff, 6 Dec 12:37 | session-only (mLm2) | ProdCraft ticketing: "I don't see an option to attach files like logs, video, screenshot" | CLAIMED live; upload untested on the live site | 70 | - |
| G53 | Keith/staff (F39) | session-only (asks_C) | 12-month support-ticket CSV | OPEN | 67 | - |
| G54 | Keith (question to him, F40) | session-only (asks_C A12) | CV retention period | WAITING on client | 68 | A12 |
| G55 | Operator promise (F41) | session-only (asks_C A13) | Delete the ZZ test data | OPEN, NEEDS-OPERATOR | 69 | A13 |
| G56 | Diana 26 Nov | 1a2175b40bb44728 | Company details on invoices (GAIA TALENT LTD T/A GREENJOBS, Ennis address, VAT number); cc Diana on monthly invoices; invoice for the 600 payment | €600 RECEIVED 30 Nov (Revolut 1a22b4ae4f3729fe, Wise 1a22b4ae8980b519); invoice sent: no evidence | 71 | - |
| G57 | Diana 26 Nov | 1a217392d4d49c89 | What will Resend do; can it be a newsletter so Constant Contact can be cancelled? | OPEN, no answer found | 72 | - |
| G58 | Diana 26 Nov | 1a218b4301a9e57d | "1% for planet has to be taken out from the new website" | CLAIMED in the 26 Nov status email; not verified live | 73 | - |
| G59 | Diana 26 Nov (Q8, Q10) | quoted in Admin login thread | Apply-email fallback = company-profile email; forms redirected to Rashieda | Recorded as instruction; implementation not verified | 74 | - |
| G60 | Diana 26 Nov (Q9) | quoted in Admin login thread | Banners/sponsorships set up until end of December 2027 | Not verified | 75 | - |
| G61 | Rashieda 3 Dec | 1a23bd4a1e5af961 | "How do I make edits/changes to jobs after they are posted?" | OPEN, no reply found | 76 | - |
| G62 | Keith 1 Dec | session-only (kVn) | Job alerts: "all" or "consented"; decide on the 198 accounts with no email | WAITING on Keith; alerts held | 18 | - |
| G63 | Keith (promise to him) 1 Dec | session-only (kVn, jqX) | Sector domains forward from switch day | CLAIMED; not verified | 77 | - |
| G64 | Keith 26 Nov | 1a21a0417e70107c | "Can you send me the link for the test site again" | No evidence of resend; superseded by go-live 3 Dec | 2 | - |
| G65 | Rashieda 7 Dec 19:00Z | 1a251e1960dc124a | Signed into the bug reporting tool and logged a few; "Do I need to log the ones I flagged on Friday?" | OPEN: reply owed | - | - |
| G66 | Rashieda 7 Dec 19:00Z | 1a251e1960dc124a | Video call: she will agree a time with Diana for Thursday (10 Dec) morning, Keith to join | WAITING on client invite | - | - |
| G67 | Diana 9 Dec 13:54Z, 13:58Z, 14:02Z | 1a25b162e515f83e, 1a25b198161bc6da, 1a25b1cf49d499f5 | Salary shown in £ on UK for € jobs; is salary in the wording OK; IRL jobs show International on UK; 14:02 screenshot of 'This employer hasn't published a salary ... £45k–£75k (3)' (= F30, direct client evidence) | Holding reply sent by operator 9 Dec 15:16 CET ('I will patch a fix soon'). Full reply gated 795024d3e0e1 (4/4 PASS, 2 rounds), given to operator, not sent. PROMISE: fix F29 + F30; operator 9 Dec 15:25 CET: 'NEEDS TO GO OUT NOW' = ship today in the GRE-5 release (F29 currency field, F30 insight line), then email Diana only after live checks | - | F29, F30 |
| G68 | Rashieda 9 Dec 13:58 CET + 15:45 CET (Kirsty notes) | ticket 149, 1a25b142deac2d2e | GRE-5 editor (cursor, undo, codes, spacing); 'Will the site always be html editor?'; Edit button looks like nothing happens | Holding reply sent by operator 9 Dec 15:16 CET ('I will patch a fix soon'). Full reply gated 736d73538818 (4/4 PASS, 2 rounds), given to operator, not sent. PROMISE: GRE-5 editor live and email Rashieda when live; target 10 Dec. Rashieda 14:52 CET asked 'Can we please have this fixed today'; Keith 15:36 CET (operator chat paste): 'We need to prioritise this asap. The whole idea is that things are easier for the client.' = ship 9 Dec with F31. ce64f478 promote failed 9 Dec ~13:50Z on stats_parity (unrelated to editor), auto-rolled back | - | F23, F31, F32 |
| G69 | Keith (promise to him) 9 Dec 15:16 CET | operator holding email (not in connected Gmail; text from operator's chat paste) | 'The data import is almost finished; I will keep you posted' | OPEN: UK CV chain 52000/74688 accounts at 12166s (9 Dec), 0 FAILED lines; PROMISE: send import completion report when the chain ends, target 9 Dec ~17:00 CET | - | A1, G49 |
| G70 | Rashieda 9 Dec (cc Keith) | 1a25aa405218dcb6 | 'Cannot login - Urgent' (CHM); Keith: 'confirm when fixed' | ANSWERED by operator 12:21Z (1a25ac0d97fac9e1) with the CHM fix and sign-in steps; no client confirmation yet | - | - |
| G71 | Rashieda 9 Dec 14:22Z (cc Keith, Diana) | 1a25b2ef3695ab5e (operator fwd 1a25b3049522f72d) | 'Please see attached new logo. Can you please update the website.' (attachment 'GreenJobs network logo (002).jpg') | IN_PROGRESS: operator 9 Dec 15:25 CET: do it now; ships in the GRE-5 release; reply folded into the Rashieda email after live check | - | - |
| G72 | GreenJobs no-reply 9 Dec 14:04 CET (pending-company alert to Diana, Rashieda, operator) | n/a (operator chat paste) | CHM self-registered a 2nd UK company uk:gj:7efbea8d-79d9-44d5-bf08-d272d335404f; approved 13:41Z, 0 credits | OPEN P0: D1 read 9 Dec ~15:40Z: login acct:8631ce2e8354b9abd96b21e9 has 2 active, usable UK employers (7efbea8d 0 credits, uk:strat:64739 22 credits), 0 jobs under 7efbea8d; routes/employer.js:205-208 createOwn returns 400 employer_id for a non-staff login with >1 employer, so CHM cannot post a NEW job (edits unaffected). Fix ready: scratchpad unlink_chm_dup.py (disables 1 employer_accounts link + 1 audit row, reversible). --apply was refused by the session's auto-mode permission check; needs the operator's go or a permission rule. Miss: seen earlier 9 Dec and parked, never logged here. Root cause: self-registration does not detect an existing employer for the same login/domain. | - | - |

Merge 7 Dec (asks_A-D, 164 raw items from 13 sessions and Gmail 15 Oct-3 Dec): 16 new asks G49-G64. All others duplicate G1-G48, are info/answered, or are ProdCraft commitments (monitoring, restore drill, sitemaps, weekly Keith update, privacy page), which are tracked in the tracker, not here. The 7 unread threads (1a2134dc44cbae38, 1a217146ddf933b7, 1a217343f34effa7, 1a2173442b31c230, 1a237f2961394e41, 1a22b4ae8980b519, 1a22b4ae4f3729fe) are system notices (invites, revocation, login code, payment): no asks. Plaintext credentials emailed 25 Nov and 3 Dec are not copied anywhere.

F01-F41 ("41 points") -> G: F01 G36, F02 G37, F03 G38, F04 G39/G33/G44, F05 G45, F06 G40, F07 G41, F08 G42, F09 G43, F10 G46, F11-F12 G47, F13 G32, F14 G34, F15 G35, F16 G21, F17 G22, F18 G23, F19 G20, F20 G31, F21 G13, F22 G30, F23 G28, F24 G15, F25 G12, F26 G9, F27 G17, F28 G10, F29 G27, F30 G24, F31 G6, F32 G5, F33 G7, F34 G11, F35 G19/G26, F36 G13, F37 G1, F38 G18/G49, F39 G53, F40 G54, F41 G55. All 41 mapped.
Total: 48 asks. "41 points" = ledger 35 (G1-G35) + Rashieda 4 Dec 6 points (G36-G42; her editor point is split into cursor G37 and spacing G38, so 7 rows). G43-G48 are asks outside the 41, found in the ledger addendum and the 7 Dec sweep. Every G row maps to one matrix row.
