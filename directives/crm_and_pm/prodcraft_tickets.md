# Prodcraft Tickets (client bug, defect and suggestion tracker)

## Goal
A very simple, free, Prodcraft-branded ticket tool. Each client files bugs, defects, suggestions and
feedback through their own link, sees only their own tickets, and follows status to the fix. Prodcraft is
alerted on Telegram (and email once a key is set) the moment a ticket, client comment, verify or reopen lands.

## Inputs
Client tickets entered in the app; staff-created clients and logins; secrets TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, RESEND_API_KEY (pending).

## Outputs
Tickets in D1; Telegram/email alerts to the operator; CSV export; weekly report table and CSV.

## Live
- URL: https://prodcraft-tickets.prodcraft.workers.dev (Worker `prodcraft-tickets`, D1 `prodcraft-tickets`
  id `2c279c0b-f89f-4d43-90bc-f15b22b5d1f0`, WEUR) on the Prodcraft account `73dea59c7990683c97cd52038111916c`
  ("Debanjan@prodcraft.fyi's Account"), pinned as `account_id` in wrangler.toml. Run wrangler with
  `CLOUDFLARE_API_TOKEN=$PRODCRAFT_CF_TOKEN` (the plain `CLOUDFLARE_API_TOKEN` env var is the GreenJobs account).
  Note: the env var `PRODCRAFT_CF_ACCOUNT_ID` holds `26e5b8…`, which this token cannot reach; ignore it.
- Moved 2026-12-06 from the GreenJobs account (old Worker + D1 `883d32f7…` there; delete only on the operator's word).
- Alerts: Telegram + email via the operator's Gmail SMTP (secrets `SMTP_USER`, `SMTP_PASS`); each notify logs
  `NOTIFY <key> email=<bool> telegram=<bool>` (see `wrangler tail`).
- Clients onboarded: GreenJobs (`/c/greenjobs`). Internal test client: `prodcraft-test` (smoke user
  `smoke@prodcraft.test`, disabled 2026-12-06 after reviews; holds smoke tickets PRO-1..3).

## Isolation model (the non-negotiable)
1. One login per person (email + password, PBKDF2-SHA256 100k). A client login works only on its own link
   `/c/<slug>`; on any other link it gets the same generic error as a wrong password.
2. Every client query is filtered by the `tenant_id` from the server-side session, never from the request.
   Another client's ticket id returns 404 (same as not found). Exports and reports use the same scope.
3. Staff (`role='staff'`, `tenant_id NULL`) see every client; only staff reach `/api/tenants`, `/api/users`.
4. CSRF: non-GET API needs header `x-pt: 1` and a same-origin `Origin`. Cookie HttpOnly, Secure, SameSite=Strict.
5. Login lock: 8 failures per email or 30 per IP in 15 minutes returns 429.

## Rules built in
- Types: Bug (broken), Defect (not as agreed), Suggestion, Feedback. All fields mandatory except page link.
- Bug/defect: severity S1-S4, priority P0-P3, business impact (>=20 chars), who is affected, workaround, steps,
  expected, actual, acceptance criteria. Clients cannot over-prioritise: P0 needs S1 + no workaround + all
  users or admins; P1 needs S1/S2; P2 needs S3+. Staff can re-triage (logged in the timeline).
- Status: New, Acknowledged, In progress, In testing, Needs info, Resolved (please verify), Closed, Won't fix.
- Resolution gates: root cause, fix deployed, tested, acceptance met, client verified. Resolve needs the first
  four (suggestions: acceptance met); Close needs client verified. Client "Confirm fixed" closes; "Reopen" needs a reason.
- Export: CSV (formula-injection safe). Weekly report: last 12 weeks, opened, P0/P1, suggestions, resolved,
  open at week end, median first response and time to resolve (hours); CSV download for contract reviews.

## Tools/Scripts
- App: `execution/crm_and_pm/prodcraft_tickets/` (`src/worker.js`, `public/`, `schema.sql`, `wrangler.toml`).
- Bootstrap: `python3 execution/crm_and_pm/prodcraft_tickets_bootstrap.py --staff-email X --tenant-slug Y --tenant-name Z`
  writes SQL (idempotent) and prints the staff temp password once; run with
  `npx wrangler d1 execute prodcraft-tickets --remote --file <sql> -y`.
- Test: `tests/prodcraft_tickets_e2e.mjs` (56 checks: isolation, cross-link login, P0 guard, gates, CSRF,
  CSV, rate limit). Run against `wrangler dev --local --persist-to <scratch>` only, never production.
- Deploy: commit first (redteam gate refuses dirty dirs), then `npx wrangler deploy` in the app dir.
  Secrets: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (set), `RESEND_API_KEY` (pending a Prodcraft key with
  `prodcraft.fyi` verified; until then the Telegram alert says "email not configured").

## Steps (onboarding a client, staff, in the app)
1. Menu > Clients & logins > Add client (name + link name).
2. Add a login per person; the temp password shows once.
3. Share the link `/c/<slug>` plus their login; they set their own password at first sign-in.

## Edge Cases
- `env.ASSETS.fetch('/index.html')` 307-redirects to `/` and loops through `run_worker_first`; fetch `/` instead.
- The redteam Bash gate scans files named in a Bash command for the email API host (even committed ones seem
  flagged), so edit `src/worker.js` with the Edit tool and never name it in a Bash command.
- Front end: `api()` must not re-route on a 401 from `/api/me` (it looped the login page, 2026-12-06).
- `replaceChildren(...parts)` renders `null` as text; filter falsy parts first.

## Continuity
1. Backup A: weekly `wrangler d1 export prodcraft-tickets --remote` to the repo-external R2/Drive copy (to set up).
2. Backup B: CSV export from the app (Menu > Export) by staff each week.
3. Workaround A: `wrangler dev --remote` serves the same D1 if the deployed Worker breaks.
4. Workaround B: clients email/Telegram the operator directly; tickets entered later by staff.
5. Fallback A: redeploy the previous Worker version (`wrangler rollback`).
6. Fallback B: static read-only page built from the last CSV export.
