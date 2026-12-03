# Row 12: end-to-end tests on production (3 Dec 2026, 10:25-11:00 UTC, release B3 1d5fd927)

Real Chromium via Playwright on the live pages; mail read from the connected Gmail; D1 read-only SELECTs.
Test jobs: staff twin `ie:gj:d9628d39-c6ce-44a1-afcf-3272a0187389` + `uk:gj:d9628d39-…` ("TEST – please ignore – row12 staff 0c97");
employer job `ie:gj:8fd650c5-56c6-4d14-aa52-cf522eee925f` ("TEST – please ignore – row12 employer 1dad").

| # | Journey | Case | Expected | Actual | Result | Evidence |
|---|---|---|---|---|---|---|
| 1 | Staff | Unauthenticated /admin/, /api/admin/jobs (GET, POST) | Access login, no console | 302 to misty-sea-a24f.cloudflareaccess.com login | PASS | curl + browser, both hosts |
| 2 | Staff | PIN request debanjan@prodcraft.fyi on www.greenjobs.ie/admin/ | code emailed | "Cloudflare Access login code for www.greenjobs.ie" 10:26:03 (245509) and 10:39:41 (691246) | PASS | Gmail thread 1a23b70b21faa3ff |
| 3 | Staff | Wrong PIN 000000 | refused | "That account does not have access", back to email step | PASS | row12_shots/staff_ie_wrong_pin.png |
| 4 | Staff | Correct PIN | console | /admin/ "GreenJobs posting console Site ie · signed in as debanjan@prodcraft.fyi" | PASS | 10:40 |
| 5 | Staff | UK console www.greenjobs.co.uk/admin/ | signed in | same Access session (SSO cookie for both hosts), "Site uk · signed in as debanjan@prodcraft.fyi", no second PIN | PASS | 10:40 |
| 6 | Staff | Non-staff debanjan+gjnotstaff@prodcraft.fyi asks for a PIN | no PIN | Access page says "code emailed", none ever arrived (Gmail search to: = 0 by 10:56) | PASS | Gmail |
| 7 | Staff | Note: 2nd/3rd PIN requests within ~1 min (10:26:35 UK, 10:27:12 IE+UK) never arrived; a request 12 min later did | - | Cloudflare OTP mails throttled per address | NOTE | Gmail thread shows only 10:26:03 and 10:39:41 |
| 8 | Staff | Sector dropdowns | sector1 required + 2 optional | 15 sectors; sector1 required, 2/3 optional; job saved with 3 sectors | PASS | D1 sectors_json ["Wind energy","Solar energy","Renewable energy & storage"] |
| 9 | Staff | Save empty form | blocked | invalid: title, employer, location, sector1, description; no API call | PASS | |
| 10 | Staff | Description 10 chars | refused | browser minlength blocks, no API call | PASS | |
| 11 | Staff | Apply email "not-an-email@" | refused | blocked (type=email) | PASS | |
| 12 | Staff | No first sector | refused | blocked (required) | PASS | |
| 13 | Staff | No site ticked | refused | "Choose at least one site to post to." | PASS | |
| 14 | Staff | Post Live, both sites, apply email debanjan@prodcraft.fyi | 201, two rows | POST /api/admin/jobs 201 ids ie:gj:d9628d39…, uk:gj:d9628d39…, both live v1 | PASS | D1 jobs, 10:41 |
| 15 | Staff | On both public boards | listed + job page 200 | /ie/jobs/?q=row12 and /uk/jobs/?q=row12 list it; both job pages 200 with title | PASS | row12_shots/j1_jobpage_{ie,uk}.png |
| 16 | Staff | Edit (IE console) | saved, version bump | PUT 200 v2; both twins v2 with edited sal_text/summary | PASS | D1 |
| 17 | Staff | Close from IE console | Closed | POST …/close 200 status closed v3; UK twin closed too (closed_at 10:53:14 both) | PASS | D1 |
| 18 | Staff | Close from UK console | close or already closed | UK row shows "closed / Edit Reopen" (no Close button: closed by the IE close) | PASS | |
| 19 | Staff | 410 on both sites | 410 | ie + uk job URLs ?cb= -> 410 at 10:53; without cache-buster 200 until edge cache expiry (see row 20) | PASS | curl |
| 20 | Staff | 410 without cache-buster after 5 min | 410 | 10:58:42: ie 410, uk 410, employer job 410 | PASS | curl |
| 21 | Staff | Apply to the closed job (page opened while live, submitted after close) | refused | POST /api/apply 404 job_not_found, "This role is no longer open for applications." (ie + uk) | PASS | 10:53:34 |
| 22 | Staff | Closed job page | no apply form | 410 "This role has closed", no form | PASS | |
| 23 | Imported candidate | Find acct:4fd84945cebf5502234875b0 in /admin/accounts (UK) | found | test@greenjobs.co.uk, "test test", uk candidate 5865198, never signed in | PASS | |
| 24 | Imported candidate | Recover with ticket "x" | refused | 400 invalid_input fields [ticket] (browser pattern did not block; server did) | PASS | |
| 25 | Imported candidate | Recover with new_email "nope@" | refused | blocked (type=email) | PASS | |
| 26 | Imported candidate | Recover unknown acct:000…0 | refused | 404 "Not done: not_found" | PASS | |
| 27 | Imported candidate | Recover kind email, ticket golive-signin-test, new debanjan@prodcraft.fyi | 201 kind email mail sent | 201 rcv:89db8cc2-36c6-4fec-b762-80313c0b5410 "link: sent" | PASS | 10:42:23; mail "Confirm your new GreenJobs sign-in address" 10:42:22 |
| 28 | Imported candidate | Open link | moves + signed in | "Signed in as debanjan@prodcraft.fyi", imported data shown (test test, member since 04/01/2021, site GJUK) | PASS | D1 email_norm moved, rcv verified 10:42:37 |
| 29 | Imported candidate | Re-use the recovery link | refused | 400 "sign-in link is not valid" | PASS | |
| 30 | Imported candidate | Tampered token | refused | 400 | PASS | |
| 31 | Imported candidate | CV .txt / text named .pdf | refused | 415 "Please upload a PDF or Word document." (both) | PASS | |
| 32 | Imported candidate | CV oversize (>5 MB) | refused | NOT RUN: the session's guard blocked generating a >2 MB test file | NOT RUN | |
| 33 | Imported candidate | CV small PDF upload, then delete | saved, deleted | "Your CV is saved." / "No CV stored." | PASS | |
| 34 | Imported candidate | Profile edit + revert (headline) | saved | 200 ?m=profile, set then cleared | PASS | |
| 35 | Imported candidate | Sign out, sign in by link /uk/account/ | link mail, signed in | mail 10:45:10 send.greenjobs.co.uk; signed in | PASS | Gmail 1a23b822024a2393 |
| 36 | Imported candidate | Sign in by link /ie/account/ | signed in | mail 10:45:32 send.greenjobs.ie; signed in, same account data | PASS | Gmail 1a23b8274d95998e |
| 37 | Imported candidate | Re-attach to original test@greenjobs.co.uk | 201 | 201 rcv:c93c5f26-3283-48cb-ae87-57ecfd530536 pending, link sent to test@greenjobs.co.uk (valid 15 min) | PASS (restore incomplete, see cleanup) | 10:53:53 |
| 38 | Imported employer | Pick by D1 SELECT | imported, never signed in, unmetered/not pending | acct:5ae4809dda56e41098ff8612 "Strategies Test Account DO NOT REMOVE" (ie:strat:18037 + uk:strat:8685), jobboard@strategies.co.uk | PASS | |
| 39 | Imported employer | Recover ticket golive-signin-test-employer to debanjan+gjimpemp@prodcraft.fyi (debanjan@ was held by the candidate account) | 201 + link | 201 rcv:c6e120ca-89ac-49e9-9066-b7beb492c3e3, link opened, signed in | PASS | 10:49 |
| 40 | Imported employer | "Post and manage your jobs" | shown | "Post and manage your jobs (Strategies Test Account DO NOT REMOVE)" | PASS | |
| 41 | Imported employer | Existing jobs + allowance | listed | 5 imported (closed) jobs; tools: job credits 8996 -> 8995 after post | PASS | |
| 42 | Imported employer | Form negatives (empty, desc<20, bad email, no sector) | refused | all blocked, no API call | PASS | |
| 43 | Imported employer | Post TEST job | 201 | POST /api/employer/jobs 201 ie:gj:8fd650c5… | PASS | |
| 44 | Imported employer | Close/edit another employer's job (our staff test job) | 403 | 403 forbidden both; applications of it 404 | PASS | |
| 45 | Imported employer | /admin/, /admin/accounts as employer | refused | Access login | PASS | |
| 46 | Imported employer | Close TEST job | Closed + 410 | 200 closed 10:51:38; job URL 410 | PASS | |
| 47 | Imported employer | Re-attach to jobboard@strategies.co.uk | 201 | 201 rcv:12627343-c17e-4bce-9861-440322a29136 pending (link to vendor address, 15 min) | PASS (restore incomplete) | 10:54:00 |
| 48 | Imported employer | Imported job titles | readable | FAIL: raw HTML entities shown, e.g. "t&#x0151;ke …" in console; see row 60 | FAIL | |
| 49 | New company | "Post a job" | per code | /uk/employers/#post: "Posting is done for you", mailto info@greenjobs.co.uk; no self-registration in B3 | PASS (by design) | |
| 50 | New company | Sign-in form accepts debanjan+gjemp2a5810@prodcraft.fyi | accepted, neutral answer | valid; "If that address has a GreenJobs account, we have emailed it a sign-in link."; no mail, no account row | PASS | Gmail 0, D1 0 |
| 51 | New company | /employer/ without account | sign-in | -> /uk/account/ | PASS | |
| 52 | New candidate | Invalid email on sign-in / alert forms | blocked | validity false | PASS | |
| 53 | New candidate | Sign in with fresh debanjan+gjcand61432d@prodcraft.fyi | neutral answer | ?m=sent, no mail, no account (no candidate self-registration in B3) | PASS (by design) | |
| 54 | New candidate | Job alert sign-up (home form, sector) | 202 + confirm mail | 202; "Confirm your GreenJobs.co.uk job alert" 10:33:21 | PASS | Gmail 1a23b774e1f3e7c8 |
| 55 | New candidate | Press "Yes, send me job alerts" on the confirm page | alert active | FAIL: 403 {"error":"origin_not_allowed"}. Page sends Referrer-Policy: no-referrer, so Chromium posts Origin: null; corsHeaders() refuses it | FAIL | repro below |
| 56 | New candidate | Save a job | saved | board Save button is browser-local only; account "Saved jobs" has no add path from the UI | NOTE | |
| 57 | New candidate | Apply form negatives (empty, bad email, no consent, .txt CV, text-as-.pdf) | refused | client errors; CV 415 cv_type | PASS | |
| 58 | New candidate | Apply to staff TEST job with PDF | mail with CV, delivery sent | 201 delivery sent; mail "Application: TEST – please ignore – row12 staff 0c97 - Row12 Test Candidate" 10:47:52 with cv.pdf; D1 uk:apply:a8bbf957-1a04-4243-aab3-dfb32909bd12 delivery_status='sent' | PASS | Gmail 1a23b849b5bf6d8f |
| 59 | New candidate | Same application again | no second mail | 200 already_received "nothing was sent twice" | PASS | |
| 60 | New candidate | Unsubscribe via mail link | unsubscribed | "You are unsubscribed"; alert_subscriptions status unsubscribed + list_suppression alerts_unsubscribed 10:52:44 | PASS | |
| 61 | Anonymous | Home ie / uk | 200 | 200 both | PASS | |
| 62 | Anonymous | Keyword search from home | results | /ie/jobs/?q=ecolog 14, /uk/ 16 | PASS | |
| 63 | Anonymous | Sector filter | narrows | ie 163->48, uk 88->22 | PASS | |
| 64 | Anonymous | Region/place filter | narrows | Dublin 101/163, London 25/88 | PASS | |
| 65 | Anonymous | Job page + apply without sign-in | form, no sign-in wall | 200, apply form; apply run in row 58 | PASS | |
| 66 | Anonymous | Legacy /jobs/11417081/x.asp, /for-employers.asp (ie+uk), /jobboard/cands/candLogin.asp | 301 to new pages | all 301 -> 200 targets | PASS | |
| 67 | Anonymous | www.windjobsuk.com and windjobsuk.com | -> greenjobs.co.uk | 301 -> /uk/jobs/?sector=Wind%20energy (200; "0 roles of 88" because no live UK job carries Wind energy) | PASS (note) | |
| 68 | Anonymous | Unknown job / old /candLogin.asp at root | 404 | 404 | PASS | |
| 69 | Anonymous | Live job titles | readable | FAIL: 52 live jobs (ie 32, uk 20) show raw "&amp;" in title, e.g. https://www.greenjobs.ie/ie/jobs/11513687/ "Energy Practice Lead – Water &amp; Utilities" (page, <title> and list) | FAIL | D1 title stored entity-encoded |

## Repro of FAILs
1. Alert confirm (row 55): open the Confirm link from "Confirm your GreenJobs.co.uk job alert" (https://www.greenjobs.co.uk/api/alerts/confirm?t=…), press "Yes, send me job alerts" in Chromium -> POST /api/alerts/confirm with Origin: null -> 403 {"error":"origin_not_allowed"}. Response header on the confirm page: referrer-policy: no-referrer (index.js:268 + site.js corsHeaders). Same pattern probably hits the newsletter confirm page.
2. Entity titles (rows 48, 69): `SELECT COUNT(id) FROM jobs WHERE status='live' AND (title LIKE '%&#%' OR title LIKE '%&amp;%')` = 52; pages render the stored entities escaped again.

## Cleanup state
1. Test jobs: all three rows closed (D1 status closed: ie:gj:d9628d39…, uk:gj:d9628d39… 10:53:14; ie:gj:8fd650c5… 10:51:38).
2. acct:4fd84945cebf5502234875b0 still on debanjan@prodcraft.fyi: restore recovery rcv:c93c5f26… pending, link sent to test@greenjobs.co.uk (expires 15 min after 10:53:53). Completes only if that mailbox opens it.
3. acct:5ae4809dda56e41098ff8612 still on debanjan+gjimpemp@prodcraft.fyi; its employer logins for jobboard@strategies.co.uk are disabled (recovery moved them); restore rcv:12627343… pending, link sent to jobboard@strategies.co.uk (15 min). One job credit used (8996 -> 8995).
4. Alert uk:gj:alert-362949a98eb54ee528b98eae unsubscribed; an unconfirmed newsletter sign-up for debanjan+gjcand61432d@prodcraft.fyi stays pending (expires 30 days).
5. All candidate/employer sessions signed out.
