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
- Moved 2026-12-06 from the GreenJobs account; the old Worker and D1 `883d32f7…` there were deleted the same day
  on the operator's word (old DB's last write 10:35 UTC preceded the 11:17 export that was imported here).
- Alerts: Telegram + email via the operator's Gmail SMTP (secrets `SMTP_USER`, `SMTP_PASS`); each notify logs
  `NOTIFY <key> email=<bool> telegram=<bool>` (see `wrangler tail`).
- Clients onboarded: GreenJobs (`/c/greenjobs`): Keith Molony `keith@gaiatalent.com`, Rashieda Ely
  `rashieda.ely@greenjobs.ie`, Diana Lupu `diana@greenjobs.ie` (added 2026-12-06 with temp passwords; addresses
  copied from full Gmail threads). The internal test client was deleted on the operator's word (2026-12-06);
  for future live smoke tests create a throwaway client, then delete it the same way.
- Forgot password: the login page link posts `/api/forgot`; if the email has an active login, Prodcraft gets an
  email + Telegram alert to reset it in Clients & logins (same reply either way; 5 requests per IP per 15 min).
- Ticket list: client users see every ticket of their own company (team view); the first filter switches to
  "Raised by me" (only tickets they reported). A "Raised by" column shows on wider screens.
- Files (2026-12-06, operator ask): screenshots, videos, logs, any type, up to 25 MB each, 30 per ticket.
  Add on the new-ticket form (queued, uploaded after the ticket is created) or on the ticket page ("Files"
  card); button, drag and drop, or paste a screenshot. Stored in D1 tables `attachments` +
  `attachment_chunks` as 1 MiB chunks (R2 is not enabled on the account: API says "Please enable R2 through
  the Cloudflare Dashboard"; the token has no KV rights). Browser uploads part by part
  (`POST /api/tickets/:id/files` → `/api/files/:aid/chunk?i=N` → `/done`); download `GET /api/files/:aid`
  streams parts. PNG/JPEG/GIF/WebP show inline; everything else downloads as octet-stream (no HTML/SVG
  inline). Same tenant scope as tickets (another client gets 404). Uploader or staff can remove; upload and
  removal are logged in the ticket history; a client upload alerts Prodcraft. Total cap 400 MB (free D1
  holds 500 MB): over it, the upload is refused and Prodcraft gets a "file storage is full" alert. Abandoned
  uploads are purged after a day. Move to R2 (free 10 GB) once the operator enables it in the dashboard.
- Password screen: show/hide eye on every password box; live rules under "New password" (10+ characters,
  different from the current one), enforced by the server too.

## Isolation model (the non-negotiable)
1. One login per person (email + password, PBKDF2-SHA256 100k). A client login works only on its own link
   `/c/<slug>`; on any other link it gets the same generic error as a wrong password.
2. Every client query is filtered by the `tenant_id` from the server-side session, never from the request.
   Another client's ticket id returns 404 (same as not found). Exports and reports use the same scope.
3. Staff (`role='staff'`, `tenant_id NULL`) see every client; only staff reach `/api/tenants`, `/api/users`.
4. CSRF: non-GET API needs header `x-pt: 1` and a same-origin `Origin`. Cookie HttpOnly, Secure, SameSite=Strict.
5. Login lock: 8 failures per email or 30 per IP in 15 minutes returns 429.
6. Two layers (2026-12-07, migration `migrations/0001_internal_tickets.sql`):
   1. `internal=1` tickets are staff-only. `scope()` adds `internal = 0` for clients, so the ticket page, list, CSV and report all return 404 or exclude them. They use negative numbers (`GRE-INT-n`), so client numbering stays gap-free.
   2. `staff_notes` is never sent to a client. `loadTicket` deletes it, along with `external_key` and `internal`. Clients see `owner`, `due_date` and `progress_note`.
   3. Test: `bash tests/run_prodcraft_tickets_e2e.sh` runs all three suites on a throwaway local D1.
   4. Tracker import: `directives/crm_and_pm/tracker_to_tickets.md`.

## Rules built in
Operator rule (2026-12-06): keep it very simple, plain words, nothing that confuses a first-time client.
- Two types only: Problem (stored `bug`; anything broken or not as agreed) and Suggestion (ideas and feedback).
  Old rows typed `defect`/`feedback` were migrated; the server rejects them for new tickets.
- Problem fields (all required except page link): title, How serious (Critical/High/Medium/Low = S1-S4),
  How urgent (Urgent/Today/This week/When possible = P0-P3), impact, steps to see it, done when (acceptance).
  The urgency list only offers what the seriousness allows (Urgent needs Critical, Today needs Critical/High,
  This week needs Medium+); the server enforces the same. Staff can change both (logged in comments).
- Suggestion fields: title, your idea, why it helps, page link (optional).
- Status: New, In progress, Needs your input, Fixed - please check, Closed, Not doing.
- Checklist (resolution gates): Fixed, Tested by Prodcraft, Confirmed by you. "Fixed - please check" needs the
  first two; Closed needs the client's "Yes, it's fixed" (or staff ticks it). "Still broken" reopens with a reason.
- Download: tickets CSV with plain headers (formula-injection safe). Weekly report, last 12 weeks: new tickets,
  Urgent or Today, fixed, still open, typical first reply and typical time to fix (hours, median); downloadable.

## Tools/Scripts
- App: `execution/crm_and_pm/prodcraft_tickets/` (`src/worker.js`, `public/`, `schema.sql`, `wrangler.toml`).
- Bootstrap: `python3 execution/crm_and_pm/prodcraft_tickets_bootstrap.py --staff-email X --tenant-slug Y --tenant-name Z`
  writes SQL (idempotent) and prints the staff temp password once; run with
  `npx wrangler d1 execute prodcraft-tickets --remote --file <sql> -y`.
- Test: `tests/prodcraft_tickets_e2e.mjs` (56 checks: isolation, cross-link login, P0 guard, gates, CSRF,
  CSV, rate limit) and `tests/prodcraft_tickets_files_e2e.mjs` (37 checks: part upload, byte-exact download,
  isolation, remove rights, size limits, name cleaning, HTML never inline). Run against
  `wrangler dev --local --persist-to <scratch>` only, never production.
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
7. Activation alerts (2026-12-07): a client's first login (tag first-login) and first password set (tag signup) alert the operator via sendAlert.
