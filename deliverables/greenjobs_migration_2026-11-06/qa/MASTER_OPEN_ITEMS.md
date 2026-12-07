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
| A11 | B5.5 build list A-H (picker, logo upload, clicks/reports, banners, attachments, reference, staff create company, sectors, regions); 2 must-fixes (media bucket, static boards) | P1 | OPEN | staged, reviewed, promoted, live-tested per item |
| A12 | CV retention period (ask Keith) and payment provider (G) | P2 | NEEDS-CLIENT | answers recorded |
| A13 | Delete test data (ZZ Test company, closed test jobs, test applications, test CVs) | P3 | NEEDS-OPERATOR ("delete the test data") | rows gone, D1 counts recorded |
| A15 | Rashieda 7 Dec 08:58 (msg 1a24f8322b3d79c2, cc Keith, Diana; operator fwd 1a24fa2e4b936cfb): "How do I download the new sign-ups? (for both websites)" weekly every Monday for the newsletter, which goes out TODAY | P0 | IN-PROGRESS | 7 Dec ~11Z: operator SENT the corrected email: ADDITIONS (ie 1, uk 1: old-site newsletter tick box) + FULL (ie 10, uk 25), reason given; rule per operator: old-platform consent YES and (marketing yes or new_marketing 1); 3 independent methods identical. Remaining: button newsletter-box rule (branch greenjobs/signups-newsletter-optin 87993f25) audit, merge, staging, approve promote. Earlier 7 Dec ~12Z: DEFECT in sent files: 1 person (same email in both) wrongly included: profile fields joined without site, so the UK record's marketing=True was applied to an IE registration with marketing=False. Correct counts ie 8 / uk 24; corrected files + removal given to operator to forward to Rashieda. Button v2 (00a71647) joins per site. 7 Dec ~11Z: SENT by operator (from prodcraft.fyi; msg id not visible to the connected Gmail): week 30 Nov-6 Dec files ie 9 / uk 25 = union of migrated old-platform registrations (account_profile_fields registered, marketing=True AND consent=YES per R8a), new registrations with marketing_consent=1, newsletter_subscribers; deduped, suppression applied, read-only prod D1. First cut (newsletter_subscribers only: 5/14) was WRONG and replaced before sending. Remaining: console button v2 (all three sources) on branch greenjobs/signups-export-v2 -> CI -> staging 0 FAIL/0 SKIP -> operator approve promote; open question for operator/Keith: old practice may have added registrations without marketing opt-in (31 such last week), not included. Earlier: 7 Dec ~09:10Z: no staff download exists (code: only /api/admin/accounts lookup, registrations, newsletters). Build: GET /api/admin/signups.csv?site=&from=&to= (active, consented newsletter_subscribers only) + console card, branch greenjobs/signups-export, staging full smoke 0 SKIP, then promote on operator approval. Today's list: last week straddles cutover (~3 Dec): 30 Nov-~3 Dec on old Strategies admin, ~3-6 Dec in prod D1; one-off read-only prod export refused by the session classifier, needs operator OK. Reply to Rashieda: text given to operator (no drafts) | Rashieda has downloaded IE+UK files on prod via console; reply sent (msg id) |
| A14 | Remaining items in STATUS_FEEDBACK not listed above | - | see file | each row closed there |

## B. Test coverage and user journeys
| ID | Item | Pri | Status | Done when |
|---|---|---|---|---|
| B1 | Run all 97 matrix cases (71 never run, including 26 of 43 P0) on staging AND live | P0 | OPEN | per-case PASS with evidence, 100% executed |
| B2 | Migrated candidate signs in by emailed link on live, sees migrated profile/CV | P0 | OPEN | real sign-in evidence |
| B3 | Migrated employer (e.g. Aether) signs in by link on live, sees jobs/applications | P0 | OPEN | real sign-in evidence |
| B4 | Candidate sees own applications in profile after applying | P1 | OPEN | live E2E |
| B5 | Every staff address signs in on live: keith@, accounts@, diana@, rashieda.ely@, rashieda@ (debanjan@ done) | P0 | NEEDS-CLIENT (they sign in once) | each sign-in observed |
| B6 | Cross-employer CV isolation proven on LIVE (staging only so far) | P1 | OPEN | live 404 evidence |
| B7 | Job alerts, registration confirm, approval, staff notice, expiry, newsletter: delivered to a real inbox | P1 | OPEN | Gmail message ids |
| B8 | Candidate confirmation/welcome email does not exist in code | P1 | OPEN | built, tested |
| B9 | Parity spec vs Indeed / Welcome to the Jungle and the old site, per role; tests for each behaviour | P1 | OPEN | spec file + tests mapped |
| B10 | Logo shown on a staff-posted job on LIVE for ECIU/ELVES once Rashieda posts | P1 | OPEN | live job page img 200 |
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
| F2 | 5104.zip site misfiled (IE content under uk/) | P1 | OPEN | see A1 |
| F4 | Gmail sweep 6 Dec 18:50Z->7 Dec ~09:10Z | - | DONE | 11 threads: 1 client ask (A15, 1a24f8322b3d79c2); rest system mail (cron alive, staff codes, QA apply) + operator fwd 1a24b905e7fbf78e (A1) |
| F3 | Gmail sweep 6 Dec 18:40Z->18:50Z | - | DONE | 9 threads, all system mail + operator forward 1a24b905e7fbf78e (5104.zip, already A1); no new client asks |
| F4 | Admin console returns 500 | P0 | OPEN | evening handoff 6 Dec §5 (A_tracker_matrix_stories.md); not re-checked this session |
| F5 | Logo upload for employers/staff NOT BUILT | P1 | OPEN | same source; Q6 |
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

## Gmail sweep 2026-12-07

Window: 7 Dec ~09:10Z (end of F4) to 7 Dec sweep time. Queries: to/from greenjobs.ie, greenjobs.co.uk, gaiatalent.com, strategies.co.uk, plus newer_than:2d keywords (strategies, CV export, greenjobs, gaia, csv) for operator forwards. 1 page each, no further pages. Read-only.

| Msg id | From / date | Ask / link / promise | Status |
|---|---|---|---|
| 1a24f8322b3d79c2 | Rashieda, 7 Dec 07:58Z (cc Keith, Diana) | Ask: how to download weekly new sign-ups for both sites (newsletter goes out today) | already tracked as A15 |
| 1a24fa2e4b936cfb | operator forward of the above, 7 Dec 08:33Z | No new ask | already tracked as A15 |
| 1a24f89d81b212f9 | no-reply@send.greenjobs.ie | Worker cron alive (system mail) | no action (as F4) |
| 1a24b905e7fbf78e | operator forward "5104.zip" (Strategies share) | CV export link | already tracked as A1 |
| 1a24ad9cc9255851 / 1a24cd4cac1c71a2 | sign-in link, Cloudflare Access code | System mail | no action |

No new Strategies CV export link, no member-to-site CSV, no new client ask. A1 deadline (Strategies export deletion ~10 Dec) unchanged.
