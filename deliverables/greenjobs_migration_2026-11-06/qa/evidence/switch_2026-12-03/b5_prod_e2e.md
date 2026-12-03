# B5 production E2E (3 Dec 2026, 13:31-13:42 UTC, release fb108b21)

Real Chromium (Playwright) on www.greenjobs.ie and www.greenjobs.co.uk. Mail read from the connected Gmail (get_message
shows the real plus-address recipient). D1 production read-only SELECTs (`scratchpad/d1p.py`). Scripts:
`scratchpad/b5p/*.js`; screenshots `scratchpad/b5p/shots/`. Random tag `cd9ee5`. Nothing was sent or drafted by us.

## Summary

| # | Journey | Result |
|---|---|---|
| 1 | New candidate (ie) | PASS |
| 2 | Unknown-address sign-in + throttle (uk) | PASS |
| 3 | New company: verify, pending refused, staff mail, approve, post, close; second company rejected | PASS (2 minor defects, below) |
| 4 | Saved jobs sync (ie) | PASS on the asked steps; FAIL on a cross-device unsave (below) |
| 5 | Staff toolbar on production console | PASS |
| 6 | Featured tiles on /ie/ and /uk/ stay on-site | PASS (note on banner ads) |

## 1. New candidate (www.greenjobs.ie/ie/account/register)

| Case | Actual | Result |
|---|---|---|
| Create debanjan+gjnewccd9ee5@prodcraft.fyi, newsletter box default OFF, left OFF | box unchecked by default; POST 303 -> `?m=register_sent` | PASS |
| Real mail | "Finish creating your GreenJobs account" 13:31:39Z to the plus address (Gmail 1a23c1a8d8be667a), link `/ie/account/register/verify?t=` | PASS |
| Link -> signed in | GET 200 button page; POST 303 -> `?m=registered`, "Your account is ready", "Signed in as debanjan+gjnewccd9ee5@..." | PASS |
| Account row | accounts `acct:ea92ac3051dd4378c1cbf0ca` active, origin signup; account_registrations site ie, kind candidate, marketing_consent 0 | PASS |
| Newsletter NOT subscribed | newsletter_subscribers rows for the address: 0 | PASS |
| Profile + PDF CV | profile POST 303 "Your profile is saved" (values kept); CV POST 303 "CV is saved"; account_cvs 1; page "Stored: PDF, 1 KB" | PASS |
| Reuse the link | POST 400 "Link not valid ... already used" | PASS |
| Register same address again | identical `register_sent` screen; mail "You already have a GreenJobs account" 13:32:50Z with a working sign-in link (used in journey 4) | PASS |

## 2. Unknown-address sign-in (www.greenjobs.co.uk/uk/account/, debanjan+gjunkcd9ee5@prodcraft.fyi)

| Case | Actual | Result |
|---|---|---|
| Requests 1-3 | each `?m=sent` ("If we can deliver to that address, an email ... is on its way"); 3 real mails "Create your GreenJobs account" 13:33:00/04/09Z (thread 1a23c1bc7e8161c0), each with `/uk/account/register` and `/uk/account/register-company` links | PASS |
| 4th within the hour | `?m=throttled` "already asked ... within the last hour, so we did not send another one"; no 4th mail; D1 account_login_tokens 3 rows, all without account | PASS |

## 3. New company (www.greenjobs.ie/ie/account/register-company, board ie)

| Case | Actual | Result |
|---|---|---|
| Register "TEST – please ignore – B5 co cd9ee5" (debanjan+gjnewcocd9ee5@) and "... B5 co cd9ee5 reject" (debanjan+gjnewco2cd9ee5@) | 303 `?m=company_sent`; 2 mails "Confirm your GreenJobs company registration" 13:34:37/40Z | PASS |
| Verify both | 303 `?m=company_registered`; employer_registrations pending: `ie:gj:42179a84-c0c1-463c-8454-7a3fd6782631` (acct:5f3bb86efab1168d7d0cae96), `ie:gj:8bb9137b-8a96-47dd-898e-d2f39e2a2e9d` (acct:33ed94c25c0e0c21ff951a1c), sites ie | PASS |
| Pending: console UI | GET /employer/ -> 403, body `{"error":"pending_approval"}` | PASS (refused) / MINOR UX: raw JSON shown to a person |
| Pending: direct API | POST /api/employer/jobs -> 403 pending_approval; GET list 403 | PASS |
| Staff notification | "GreenJobs: new company waiting for approval (...)" 13:34:59Z (Gmail 1a23c1d993dfb32e) and 13:35 for the 2nd. **To (as received): diana@greenjobs.ie, rashieda.ely@greenjobs.ie, debanjan@prodcraft.fyi.** Body has company, contact, email, phone, website, board, console link + employer id. Not contacted. | PASS |
| Staff approve (prod console /admin/accounts, Access session), 1 credit | 200 `{"status":"approved","job_credits":1,"mail":"sent"}`; D1 pending 0, job_credits 1, decided_by debanjan@prodcraft.fyi | PASS |
| "Approved" mail | "Your GreenJobs company account is approved" 13:35:54Z: "Your company has 1 job credit ... Reply to this email or write to rashieda.ely@greenjobs.ie" | PASS |
| Reply-To | Header NOT directly observed: Gmail RAW and a Resend API read are both blocked by the workspace redteam hook. Code: `core.js:274` sets `reply_to = staffAddress(site)` = rashieda.ely@greenjobs.ie for every B5 mail | PASS on code + body; header unverified |
| Company posts one TEST job (UI) | /employer/ 200, ie ticked, uk disabled; POST 201 `ie:gj:cb2a1a7e-0f60-476d-af74-ed60ee21887d`; public page 200 within 1 min; credits 1 -> 0 | PASS |
| Second post with 0 credits | API 409 `no_job_credits` (refused, correct) but the console says **"Someone else edited this job. Reload and try again."** | MINOR FAIL (wrong message) |
| Close the job (UI Close) | 200 closed; public page 410 | PASS |
| Reject 2nd company | 200 rejected, mail "Your GreenJobs company registration" 13:36:04Z ("could not approve ... reply to this email or write to rashieda.ely@greenjobs.ie"); employer_accounts disabled | PASS |
| Rejected cannot post | /employer/ 403 forbidden; POST /api/employer/jobs 403; account page shows "could not approve" | PASS |

## 4. Saved jobs sync (signed in as acct:ea92ac3051dd4378c1cbf0ca, www.greenjobs.ie)

| Case | Actual | Result |
|---|---|---|
| Save 2 jobs on /ie/jobs/, reload | local + account both `ie:gj:32fff697-...`, `ie:gj:bc2bdb93-...`; 2 buttons aria-pressed; count 2; account page lists them | PASS |
| Fresh browser context (signed in via the already-registered mail link) | account and local both the same 2; 2 pressed; count 2 | PASS |
| Unsave one (`ie:gj:32fff697-...`) on the fresh context | POST saved-jobs 200; local 1; account page 1 | PASS |
| Then open the FIRST context (its local list still has both) | page load re-POSTs the unsaved job: account back to 2 | **FAIL (MAJOR-ish)** |

Repro: sign in on device A and device B; save job X on A; open the board on B (X syncs); unsave X on B; open any board
page on A -> X is saved again in the account and on B at its next load. Cause: `main.js mergeSaves` pushes every
local id missing from the account (no removal record), so a stale device resurrects removals. Final state after
unsaving on both contexts: 1 saved job.

## 5. Staff toolbar (www.greenjobs.ie/admin/, Access session)

Console signed in as debanjan@prodcraft.fyi with the "Pending companies" link. Toolbar: bold, 2-line bullet list,
https link inserted; `javascript:` link refused with "A link must start with https://..."; save 201
`ie:gj:7ffef9d2-f405-488b-91e3-debd1d6a5026`; public page renders `<b>`, 2 `<li>`, link with rel "noopener nofollow";
hand-typed `javascript:` href and `onclick` stripped. Closed: 200, public page 410. PASS. Shot `shots/J5_job.png`.

## 6. Featured tiles

ie: 6 `a.ad--fea` tiles, all `https://www.greenjobs.ie/ie/jobs/index.html?q=<employer>`; click lands on the board.
uk: 4 tiles, all `https://www.greenjobs.co.uk/uk/jobs/...`; click lands on the board. PASS.
Note: the banner ads (`a.ad--ban`) in the same `aside.ads--fea` and in `aside.ads--top` link off-site
(facebook.com/GreenJobsIreland, facebook.com/GreenJobsUK, thomsonec.com, cv-writers.org.uk); these are banners, not
tiles. Flag only if "never off-site" was meant to cover banners too.

## Test records (not deleted)

Candidate account: acct:ea92ac3051dd4378c1cbf0ca (debanjan+gjnewccd9ee5@prodcraft.fyi; 1 CV, 1 saved job).
Companies: ie:gj:42179a84-c0c1-463c-8454-7a3fd6782631 approved, 0 credits left, account acct:5f3bb86efab1168d7d0cae96;
ie:gj:8bb9137b-8a96-47dd-898e-d2f39e2a2e9d rejected, account acct:33ed94c25c0e0c21ff951a1c (login disabled for employer).
Unknown address debanjan+gjunkcd9ee5@: 3 login tokens, no account.
Jobs: ie:gj:cb2a1a7e-0f60-476d-af74-ed60ee21887d and ie:gj:7ffef9d2-f405-488b-91e3-debd1d6a5026, both closed (410).

## Defects found

1. MAJOR-ish: saved-jobs unsave is undone by any other signed-in device that still holds the job locally (journey 4).
2. MINOR: employer console maps every 409 to "Someone else edited this job" (`src/routes/console.js:327`), so a
   company out of job credits gets a false message instead of "no job credits left".
3. MINOR: a pending or rejected company opening /employer/ (header "Post a job") sees raw JSON
   `{"error":"pending_approval"}` / `{"error":"forbidden"}` instead of a page that explains the state.
4. Unverified: Reply-To header of the approved/rejected mails (code sets it; reading headers is blocked by the hook).
