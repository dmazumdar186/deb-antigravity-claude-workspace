# Source map: EMAIL_DIANA_LOGIN.txt (2 Dec 2026)

Internal, never sent. Paths relative to the repo root. W = execution/gtm_client_workflows/greenjobs_redesign/platform_worker; D = deliverables/greenjobs_migration_2026-11-06. Irish time = UTC in December.

| Email sentence | Source |
|---|---|
| Header: To accounts@gaiatalent.com, Cc keith@, rashieda@ | D/outbound_2026-11-30/SOURCE_keith_thread_2026-11-30.txt:2 |
| Nothing needs setting up on your side | Zero Trust app + policy created live 30 Nov, re-run converges: D/qa/evidence/access_setup_live_2026-11-30.json; D/STATUS_2026-11-30.md:22; production ACCESS_TEAM_DOMAIN/ACCESS_AUD set W/wrangler.toml:563-564 |
| From about 09:40 Irish time Thu 3 Dec staff sign in and post | D/build/CUTOVER_RUNBOOK.md:205-206 ("From row 9b on, staff post on the new console (/admin/ on the live boards)"); row 9b time 09:40: D/build/CUTOVER_RUNBOOK.md:431 |
| Sign in with an emailed code, no password | ops/access_setup.py:6 ("login: the account's default one-time PIN"), full path execution/gtm_client_workflows/greenjobs_redesign/ops/access_setup.py |
| 1. Diana at diana@greenjobs.ie, Rashieda at rashieda@greenjobs.ie, plus operator | W/wrangler.toml:565 (STAFF_EMAILS, 3 addresses); Access policy built from that list: ops/access_setup.py:69-81, 105; live policy "3 emails": D/qa/evidence/access_setup_live_2026-11-30.json |
| Use those addresses, not accounts@gaiatalent.com | accounts@gaiatalent.com absent from W/wrangler.toml:565; both lists must match or the user is locked out: D/handover/RUNBOOK.md:101-102, 235-240 |
| 2. Keith is not on the list; I will add others | keith@gaiatalent.com absent from W/wrangler.toml:565; add procedure D/handover/RUNBOOK.md:235-240 |
| 3. Keep posting on old admin until ~09:30 switch | D/build/CUTOVER_RUNBOOK.md:203-204 (no freeze; staff keep using old boards until the DNS flip, row 7); row 7 at 09:30: D/build/CUTOVER_RUNBOOK.md:425 |
| 4. Morning posts copied automatically | D/build/CUTOVER_RUNBOOK.md:204-205 ("Everything written on Strategies after the 08:15 cut-off export is caught by row 9b"); row 9b pulls jobs over the full range: :431 |
| 4. May take until about midday | D/build/CUTOVER_RUNBOOK.md:350 (pulls 09:40 -> ~11:15, then import + reconcile ~15-25 min) |
| 4. Wait until midday before editing it there | D/handover/RUNBOOK.md:116-117 (Strategies jobs edited in the console are overwritten by the next import upsert) |
| 5. www.greenjobs.ie/admin or www.greenjobs.co.uk/admin | W/src/index.js:158-159 (/admin -> /admin/ console); Access app covers /admin on both www hosts: ops/access_setup.py:4-5, 34-35; HOST_SITE_MAP W/wrangler.toml:562 |
| 6. Emailed code | ops/access_setup.py:6 |
| 6. Signed in for 24 hours | ops/access_setup.py:106 (session_duration "24h") |
| 7. Form fields, apply by email (site form) or link | D/handover/RUNBOOK.md:105-107; W/src/routes/console.js:1-4 |
| 7. "Post to" greenjobs.ie / greenjobs.co.uk, Save | W/src/routes/console.js:34-36, 60 |
| 7. Live straight away | D/handover/RUNBOOK.md:106-107 (public once the Worker reads it; no rebuild) |
| 8. Edit, close with confirm, reopen with new closing date | D/handover/RUNBOOK.md:109-113; W/src/routes/console.js:2-4 |
| 9. Employers keep posting, existing allowances, accounts moved | W/wrangler.toml:640-641 (EMPLOYER_POSTING_ENABLED=1, ACCOUNTS_ENABLED=1 "nobody loses access"); allowances W/src/routes/employer.js:13 (entitlements, migration 0007); D/handover/RUNBOOK.md:242-244 |
| 10. Old employer login leads to sign-in page | W/src/accounts/routes.js:13 (clientLogin.asp 301 to /{site}/account/) |
| 10. Account email, not username; "Email me a sign-in link" | W/src/accounts/routes.js:145, 155; password sign-in off in production W/wrangler.toml:646 |
| 10. Link works once, 15 minutes | W/src/accounts/routes.js:55 |
| 10. Then their own employer page | W/src/accounts/routes.js:14; W/src/routes/employer.js:31-32 (account session authorised for own employer scope only) |
| 11. Request new link, check spam; lost address -> operator | W/src/accounts/routes.js:55, 57; D/handover/RUNBOOK.md:465 (staff recover route) |

## Unverified (kept out of the email)

1. That diana@greenjobs.ie is a mailbox Diana reads today. Evidence it exists: Cloudflare member list (D/outbound_2026-11-26/SOURCES_DIANA_STEP1_2026-11-25.md:43). Whether the 30 Nov email telling her to sign in with it was sent: not found.
2. Production staff sign-in end to end: never drilled (the Access app only sits in the path once DNS is proxied at row 7; staging-gj smoke skipped the admin write flow, D/STATUS_2026-11-30.md:31).
3. The sender name/address of Cloudflare's code email (to tell staff what to look for).
4. Exact public URL of the employer sign-in page (/ie/account/, /uk/account/ per W/src/accounts/routes.js:3) is not quoted in the email.
5. Sign-in links and codes depend on mail being live; RESEND_API_KEY goes in at row 7 (D/build/CUTOVER_RUNBOOK.md:425). If that step fails, employer links are not sent until it is re-run.
| 11. After signing in they click "Post and manage your jobs" | platform_worker/src/accounts/routes.js:349 (button on "Your account" to /employer/) |
| 7. "the job is on the site within 5 minutes" | platform_worker/src/routes/console.js:231 ("Saved. It is on the public board within 5 minutes.") |
| 9. Alerts consented only, nothing from Diana in Resend | qa/evidence/decision_switch_day_approvals_2026-12-02.md item 5; platform_worker/src/listmail/alerts.js:320 (ALERT_RECONFIRM_ENABLED) |
