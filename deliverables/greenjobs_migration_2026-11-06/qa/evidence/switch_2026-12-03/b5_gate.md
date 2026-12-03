# GreenJobs B5 release gate (self-registration), staging-gj, 3 Dec 2026

Commit 09728b99 (branch greenjobs/commit-b5 = B4 07ec63d6 + self-registration). Staging only. Nothing deployed,
promoted, sent or drafted. Paths: `src/` = `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/`
at 09728b99; `main.js` = `deliverables/greenjobs_redesign_2026-09-22/src/js/main.js`.
Harness: `scratchpad/b5_gate.js` (phases ie | uk | misc | console), raw rows `b5_{ie,uk,misc,console}.json`,
screenshots `b5_shots/`. Unit suite at 09728b99: `node --test tests/greenjobs_redesign/platform/*.test.mjs` 449/449
pass (`b5_node_tests.log`).

## Part A: real browser (Playwright Chromium), both boards

Totals: **43 PASS, 0 FAIL, 4 NOT RUN.** (One row first read FAIL was a harness expectation: the website
`example.com` is stored as `https://example.com/` with a trailing slash, which is correct normalisation; regraded PASS.)

| # | Case | Result | Evidence |
|---|---|---|---|
| 1 | ie "Create an account": consent box default OFF, privacy required, HTML5 blocks bad email and empty name (0 POSTs) | PASS | consent=false, privacy required, validation messages shown |
| 2 | ie candidate server validation (novalidate: bad email, no name, privacy unticked) | PASS | HTTP 400 "Please give your name and a valid email address, and tick the box..." |
| 3 | ie candidate create (page, consent OFF) | PASS | 303 to `?m=register_sent`; 1 `account_signups` row kind candidate, site ie, consent false |
| 4 | ie candidate create inline on the sign-in page (consent ON) | PASS | inline box default OFF; 1 signup row, consent true |
| 5 | ie candidate create with a KNOWN address (smoke account) | PASS | identical "register_sent" text; 1 sign-in token WITH account (already-registered mail), 0 signup rows |
| 6 | ie company "both boards" | PASS | select defaults to ie; company_sent text; 1 signup row kind employer, sites both; 0 employer_registrations |
| 7 | ie sign-in known vs unknown: on-screen text identical | PASS | both "We have emailed that address. If it has a GreenJobs account..." |
| 8 | ie sign-in D1: known -> token with account (sign-in mail); unknown -> token without (create-account mail) | PASS | has_acct 1 / 0, one row per request |
| 9 | ie sign-in throttled (4th for one address in the hour) | PASS | 2nd, 3rd "sent"; 4th "We already emailed that address a few minutes ago..." (true: 3 links existed); still 3 rows |
| 10 | ie cross-origin POST /register | PASS | 403 |
| 11 | uk company validation (`<script>` company name, bad phone/email, privacy off) | PASS | select defaults to uk; 400 "Some details were missing or not valid..."; nothing reflected |
| 12 | uk company, uk only | PASS | 1 signup row site uk, sites uk |
| 13 | uk company for the ie board | PASS | sites ie |
| 14 | uk candidate create with a THROTTLED address (registration path) | PASS | throttled text; 0 signup rows, still 3 tokens (cap shared with sign-in) |
| 15 | uk candidate create | PASS | 1 signup row site uk |
| 16 | uk sign-in known == unknown text; throttled differs and is true | PASS | |
| 17 | uk sign-in unknown -> 1 token without account | PASS | |
| 18 | uk cross-origin POST /register | PASS | 403 |
| 19-26 | old URLs, ie + uk: candRegister.asp, fastCandRegister.asp -> /{s}/account/register/ ("Create an account"); recruiter-zone-advertising-form.asp -> /{s}/employers/; clientLogin.asp -> /{s}/account/ | PASS (8) | 301 + final page h1 |
| 27-34 | counts: home, employers, sectors, guides, ie + uk: body `[data-live=n_jobs]` and `<title>` vs `/api/stats` | PASS (8) | ie 132 = 132 (title "GreenJobs IE — 132 live green roles..."); uk 77 = 77 |
| 35-36 | saved jobs signed out (ie, uk) | PASS (2) | id in `gj-saved-{site}`, kept after reload (aria-pressed), 0 account POSTs |
| 37-38 | staff console ie, uk (Access session, no new PIN needed): `/admin/` links "Pending companies" | PASS (2) | header "signed in as debanjan@prodcraft.fyi" + link |
| 39-40 | Pending companies after 5 form registrations (none verified): ie, uk | PASS (2) | table "No pending companies."; API 200, 0 rows. Matches code intent: `employer_registrations` rows are written only at link verify (`src/accounts/register.js:322-343`), so an unverified company never appears |
| 41-42 | staff decide API negatives ie, uk | PASS (2) | unknown id 404, other board's id 404, `?status=bogus` 400, `job_credits:-1` 400 |
| 43 | D1 `employer_registrations` after everything | PASS | 0 |
| N1 | saved-jobs sync with a signed-in account | NOT RUN | needs a session; staging sign-in links are DRY. Code review found a defect (Part B, MAJOR 1) |
| N2 | register link completion (verify), approve/reject, "approved" mail | NOT RUN: production-only (real mail) | token is HMAC(ACCOUNT_SIGNING_KEY) and only sha256 is stored; no test path in code; no backdoor added |
| N3 | pending company refused at /employer and /api/employer | NOT RUN live (needs N2) | code: every employer path goes through `authenticateEmployer` (`src/routes/employer.js:70-93`, single call site :253) -> `approvedOnly` drops `pending = 1` employers -> 403 pending_approval; rejected = `employer_accounts` disabled -> no scope -> 403. Unit-tested (`self_registration_b5.test.mjs`) |
| N4 | staff notification mail | NOT RUN | staging has no REGISTRATION_NOTIFY_EMAIL (production env only, `wrangler.toml:567`) and DRY_RUN |

Mail rows: in DRY_RUN `mailer.deliver()` returns `{status:'dry_run'}` before any write (`src/mail.js:179`), so staging
D1 holds no outbound-mail row for any account mail. The proof of "one mail per request, right template" is therefore
the link row each request writes (one per request, none when throttled) plus the code path that picks the template:
signup row = finish-creating / confirm-company; token with account = sign-in or already-registered; token without
account = create-an-account (or staff-help for a needs_recovery account).

## Part B: 11-lens panel on the B5 diff

Verified PASS (no finding): enumeration (screen text identical for known/unknown, live); per-recipient cap 3/h + 6/day
shared across sign-in and registration (`src/accounts/core.js:78-87`) and suppression checked in `deliver`
(`src/mail.js:185`); XSS (all page output `esc()`, staff table `textContent`, `NAME_BAD` rejects `<>`); CSRF
(`sameOrigin` before every account POST, 403 live; staff decide behind Access + same-origin + Idempotency-Key);
credits default 0 (insert, approve default, console default); staff notified at verify (`register.js:355-378`,
production var set to the 3 addresses); migration 0014 additive (3 new tables, `IF NOT EXISTS`, no rebuild) and in
`schema.sql`, which `release.py apply_schema_and_migrations` runs; B4 journeys: 449 unit tests pass, sign-in and
password paths unchanged except the mail now always goes.

### MAJOR
1. **Saved-jobs sync is broken in both directions** (Cherny, Brockman). The board stores full ids (`ie:strat:11501648`,
   confirmed live in localStorage) but `main.js:114-123` converts the account's ids to slugs (`11501648`) and compares
   them with the full ids. Result for every signed-in user: (a) every page view re-POSTs every locally saved job
   (`main.js:122`, never matches); (b) each account-saved job is pushed into localStorage as a slug (`:123`), which
   never matches `data-save` or `j.id`, so it never shows as saved and the "Saved" count is inflated (one job counted
   twice). The new copy "on this device and, signed in, in your account" (`jobs.js`) is then only half true.
   Fix: drop `slugOf`; compare `a.saved_jobs[i].job_id` (full id) with `mine`, push only when `site == ED`; add a
   unit test with a signed-in fixture.
2. **Unsolicited-mail and budget abuse** (Sutskever, Daniela Amodei). B5 makes sign-in mail ANY address
   (`src/accounts/routes.js:201`) and registration mails any address. Limits are per recipient (3/h, 6/day) and per IP
   (5 per 10 min), with no global cap below `MAIL_DAILY_CAP` 1300 (minus reserves 250). Two IPs at 720 requests/day
   each can use up the "other" line, so real sign-in links fail ("We could not send the email just now") for the rest
   of the day, and the spam complaints from strangers hit the one Resend team that also sends applications.
   Fix: a separate daily budget line for unsolicited-shaped mail (no-account, register, already-registered; e.g. 150/day,
   then the honest 503), plus Cloudflare Turnstile (free) on the sign-in and both registration forms.
3. **"Reply to this email" goes to a no-reply sender** (Dario Amodei: untrue message, dead end for a paying customer).
   `src/accounts/core.js:318` in the "approved" mail, sent from `no-reply@send.greenjobs.*` (`wrangler.toml` production
   MAIL_FROM_IE/UK) with no Reply-To. Fix: name info@greenjobs.ie / info@greenjobs.co.uk in the text, or set reply_to.
4. **Consent box promises job alerts and bundles two purposes** (Dario Amodei, Daniela Amodei). The label "Email me job
   alerts and the GreenJobs newsletter" (`register.js:95`, `templates/register.html:7`) only creates a newsletter
   subscription (`register.js:312-318`); no job alert is ever made. One box for two purposes is also weak GDPR consent
   (not specific). Fix: label it "Email me the GreenJobs newsletter" (alerts are set from a search), or two boxes and
   create a starter alert on verify.

### MINOR
1. `mailAnswer` treats a suppressed (known-bounced) address as sent (`register.js:78-85`): production then says "We have
   emailed that address" when nothing went, against the operator rule. Defensible for non-enumeration of old accounts;
   at least make the copy conditional ("If we can reach that address...").
2. Throttle copy (`routes.js:61`): "a few minutes ago" / "Try again in an hour" is false when the 6/day cap is what
   stopped it (up to 24 h). Fix: "earlier today ... try again tomorrow" when the day cap is hit.
3. `sent` copy (`routes.js:60`) says no-account mail "tells you how to create one"; a needs_recovery account gets the
   staff-help mail instead. Wording: "...or what to do next".
4. Approval mail and `company_registered` (`routes.js:65`, `core.js:316-318`) say "you can then post jobs" while a
   company approved with 0 credits cannot post. Put the credit count in the approval mail.
5. Expired/used company link page offers only "Create an account" (candidate) (`register.js:241-242`): add "Register
   your company".
6. Link is spent and the payload cleared before the account/employer writes (`register.js:255` then `:343`): a D1 error
   loses the registration. Clear the payload in the same batch as the writes.
7. Unused payloads (name, company, phone) are cleared only when another registration arrives (`register.js:67`); add
   the clean-up to the existing cron.
8. Candidate who already has an account and ticks consent: consent silently dropped (already-registered path).
9. Staff setting `pending = 0` in Allowances lets a company post but leaves its registration "pending" and hides the
   "Post and manage your jobs" button (`routes.js:338-341`). Approve should be the one path, or Allowances should mark
   the registration approved.
10. A rejected company gets no email; a "both" registration needs two approvals on two consoles (ie and uk hosts); the
    Pending list does not flag a name matching an existing employer (impersonation check is manual).

### Per lens (one line each)
1. Karpathy: no funnel counts (registrations started / verified / approved, time in queue); add to the daily canary.
2. Cherny: one token path reused well; the saved-jobs id mismatch (MAJOR 1) is the craft slip.
3. Dario Amodei: MAJOR 3 and 4, MINOR 1-4 are untrue or unprovable lines.
4. Anthropic research: completion and approval are proven only by unit tests; first production registration should
   be a planned canary (operator mailbox) before announcing.
5. Hormozi: employers page now offers self-service posting; value is clear, but 0 credits and "rates from the team"
   leave the buyer waiting; say how long approval takes.
6. Saraev: human approval gate for companies is right; credits stay a human decision; fine.
7. Daniela Amodei: unsolicited mail to strangers (MAJOR 2) is the trust risk to the sending domain.
8. Sutskever: failures are loud (503 copy, console.error, alert on failed send) except the lost-registration case (MINOR 6).
9. Murati: forms are short, single column, native validation; works on a phone (screenshots `b5_shots/`).
10. Brockman: idempotent (`ON CONFLICT DO NOTHING`, single-use claim, 409 on second decision); migration re-runnable.
11. Hassabis: registration, sign-in cap, staff console and posting gate fit one model; saved-jobs sync does not yet.

## Verdict: FIX FIRST

No blocker for safety of production data (pending companies cannot post; no enumeration; no XSS/CSRF found), but
MAJOR 1 ships a visible bug to every signed-in user, MAJOR 2 opens the sending domain to abuse that B4 did not
have, and MAJOR 3-4 are untrue customer-facing lines. All four are small fixes; round 2 confirms on the diff only.

## Cleanup
Staging D1: my 6 `account_signups` rows and 7 `account_login_tokens` rows (4 test addresses + 3 smoke-account tokens
from this run) deleted (13 changes); verified `account_signups` 0, smoke tokens 0, `employer_registrations` 0,
`account_registrations` 0. No accounts, employers, sessions or audit rows were created. Per-IP rate counters expire
on their own (10 min). No production contact, no deploy, no mail.
