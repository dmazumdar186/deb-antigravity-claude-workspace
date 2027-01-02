# GreenJobs platform Worker

Cloudflare Worker for the go-live floor scope (Thu 3 Dec 2026): (a) boards on Keith's domains
with current jobs, (b) the staff posting console (post, edit, close), (c) applications routed to
an inbox. It sits beside the static Pages front end built by `../build_site.py` and uses
D1 (`DB`) + R2 (`CVS`). The D1 contract is
`deliverables/greenjobs_migration_2026-11-06/build/d1/schema.sql` + `upserts.sql`; the Worker
uses those exact statement shapes with bound parameters only.

**Dry by default.** No application email leaves unless `DRY_RUN="0"` **and**
`LIVE_CONFIRM="send-applications"` (and `MAIL_PROVIDER="resend"` with the `RESEND_API_KEY`
secret set). Otherwise the application is stored with `delivery_status='dry_run'` and the mail
transport is never called. Each live send writes one `audit_log` row `mail.send` (the cost
ledger); `MAIL_DAILY_CAP` is the budget guard.

## Layout

| File | Role |
|---|---|
| `src/index.js` | Router, `export default { fetch, scheduled }`, `createHandler(deps)` for tests |
| `src/auth.js` | Cloudflare Access JWT verification (RS256 / WebCrypto, aud, iss, exp, nbf) + `STAFF_EMAILS` |
| `src/validate.js` | Pure validation: lengths, control chars, email, header injection, `toCsvCell()`, prompt-injection flags, traversal-safe ids, https URLs, CV magic bytes |
| `src/ratelimit.js` | `APPLY_LIMITER` binding, else KV `RATE`, else in-isolate Map |
| `src/mail.js` | Mail adapter (dry-run gate, Resend transport, ledger row) |
| `src/site.js` | `HOST_SITE_MAP` host -> site, inbox per site, CORS |
| `src/routes/public.js` | `GET /api/jobs`, `GET /api/jobs/:id`, `GET /api/export/jobs?site=` |
| `src/routes/admin.js` | `GET/POST /api/admin/jobs`, `GET/PUT /api/admin/jobs/:id`, `POST /api/admin/jobs/:id/close` |
| `src/routes/apply.js` | `POST /api/apply` (multipart) + delivery used by the cron retry |
| `src/routes/console.js` | `GET /admin/` console HTML + `/admin/console.js`, `/admin/console.css` (strict CSP, no inline script) |
| `package.json` | `{"type":"module"}` only, so Node loads `src/*.js` as ES modules in tests. Nothing to install. |

## Routes

| Route | Auth | Notes |
|---|---|---|
| `GET /api/jobs[?limit=&after=]` | public, site from Host | live and `closing_at >= today`; `{today, jobs:[{id,title,employer,location,type,sal_text,sectors,posted,closing,summary}], next}`. Keyset paged: `limit` default 500, clamped 1..1000; `after` = the previous page's `next` (a job id, `safeParam`-validated, bad/unknown -> 400 `invalid_cursor`); `next` is null on the last page |
| `GET /api/jobs/:id` | public | 404 unless live on this site; `description_html` is escaped |
| `GET /api/export/jobs?site=ie\|uk[&limit=&after=]` | `Authorization: Bearer $BUILD_TOKEN` (constant-time) | for the static rebuild; same keyset paging (ordered by id) and `next` cursor. The rebuild must follow `next` until it is null, or jobs past page 1 are dropped |
| `POST /api/apply` | public, `ALLOWED_ORIGINS` CORS | multipart: `job_id, name, email, phone?, cover_note?, cv?, consent=yes, website=""` (honeypot), `ts` (render ms, >= 3 s, <= 24 h old) |
| `GET /admin/` | Access + JWT + allow-list | console |
| `GET /api/admin/jobs[?status=&limit=&offset=]` | staff | paginated (limit <= 200, `next_offset`) |
| `POST /api/admin/jobs` | staff, same-origin `Origin`, `application/json`, `Idempotency-Key: <uuid>` | id `{site}:gj:{uuid}` |
| `PUT /api/admin/jobs/:id` | as above, body carries `version` | stale version -> 409 |
| `POST /api/admin/jobs/:id/close` | as above | idempotent (`already_closed: true`) |
| `POST /api/alerts`, `/api/newsletter` | public | 404 unless `ALERTS_ENABLED` / `NEWSLETTER_ENABLED` = "1" (then a 501 stub) |
| `GET /api/admin/signups.csv?site=ie\|uk&from=YYYY-MM-DD&to=YYYY-MM-DD` | staff only (service token 403) | weekly new-sign-ups CSV for the newsletter (`routes/signups.js`): union, one row per lowercased address, of old-platform registrations (`account_profile_fields` `registered` DD/MM/YYYY in the local range, `site_tag` GRJ2/GJUK, only `marketing`='True' AND `consent`='YES', R8a), new registrations (`account_registrations` `marketing_consent`=1) and `newsletter_subscribers` `active`, `consent_at` in the inclusive Irish/UK local range, that board only, active accounts, minus newsletter-suppressed addresses (`suppression.js suppressedSet`, fails closed 503). Columns `email,name,site,signed_up_at` (`YYYY-MM-DD HH:MM` local time, sorted; name from an active `accounts` row; no `source`). Default = previous Monday..Sunday; bad site/date 400; range <= 92 days; `toCsvCell` (injection-safe); attachment `greenjobs-<site>-signups-<from>_<to>.csv`, `no-store`; logs counts only. The staff `/admin/` page carries a "Download new sign-ups" card (not the employer page) |
| `POST /api/count?site=ie\|uk` `{kind, ref}` | our own pages only (Origin check) | click totals (`clicks.js`): `ad_click` on a banner or featured logo, `apply_click` on a job that applies on the employer's own site. Always 204 (foreign page 403), written after the answer. Nothing about the visitor is stored; bots, prefetches, unknown adverts and jobs that are not live are ignored |
| `GET /admin/report`, `GET /api/admin/report?company=&from=&to=[&format=csv]`, `GET /api/admin/report/companies?q=` | staff only | views, Apply clicks, applications and advert clicks of one company on one board (`routes/report.js`), at most 366 days. A service token gets 403, except on staging with the test hook on, where it may read the smoke's own company |
| `GET /admin/review`, `GET /api/admin/review[?status=]` | staff | sector review queue: queued jobs, suggested sectors, active vocabulary (`taxonomy_terms`) |
| `POST /api/admin/review/:id/approve` | staff, CSRF + JSON + `Idempotency-Key` | `{}` = accept the suggestion (`approved`); `{sectors:[1..3 active terms]}` = `changed`. A held (draft) job goes live; a closed job is 409; a decided review answers `already_decided` |
| `POST /api/admin/import` | `Authorization: Bearer $BUILD_TOKEN` (NOT the Access JWT: a cron caller) | classified feed batch from `gaia_d1_sync.py --post`. Dry run unless body `dry_run:false` AND `FEED_IMPORT_ENABLED="1"`; 409 on an empty batch or a close above `IMPORT_MAX_CLOSE_SHARE` |
| `GET /employer/`, `GET/POST /api/employer/jobs`, `PUT /api/employer/jobs/:id`, `POST .../:id/close` | Access JWT + `employer_accounts` (staff: everything) | phase 2, 404 unless `EMPLOYER_POSTING_ENABLED="1"`. Own jobs only (another employer's job: 403); only on boards where the email maps to an employer row of that site; expired or disabled account: 403 |

Unknown Host -> 404 `unknown_host`. Errors are always `{"error": code}`; no stack traces, no PII
in responses or `console.*`. Audit rows carry field NAMES only (plus prompt-injection `flags`,
also names).

## Config (wrangler.toml `[vars]`, secrets via `wrangler secret put`)

`DRY_RUN`, `LIVE_CONFIRM`, `HOST_SITE_MAP`, `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`, `STAFF_EMAILS`,
`APPLY_ROUTING` (`inbox|consultant|advertiser`), `APPLY_INBOX_IE`, `APPLY_INBOX_UK`,
`MAIL_PROVIDER` (`resend|none`), `MAIL_FROM`, `MAIL_DAILY_CAP`, `RATE_APPLY_PER_10MIN`,
`RATE_ADMIN_PER_MIN`, `MAX_CV_BYTES`, `ALERTS_ENABLED`, `NEWSLETTER_ENABLED`, `ALLOWED_ORIGINS`,
`OPS_ALERT_EMAIL` (empty = no alert mail), `FEED_IMPORT_ENABLED`, `IMPORT_MAX_CLOSE_SHARE`, `EMPLOYER_POSTING_ENABLED`.
Delivery failures: the Resend call times out after 10 s (`delivery_status='failed'`, cron retries). Any live
failure writes one `audit_log` `delivery.failed` row per application (id + reason, no PII) and, on the first
failure only, sends one alert to `OPS_ALERT_EMAIL` when set (never in dry run; counts against `MAIL_DAILY_CAP`).
Secrets: `RESEND_API_KEY`, `BUILD_TOKEN`. Bindings: `DB` (D1), `CVS` (R2, optional), optional `RATE` (KV),
optional `APPLY_LIMITER` (Rate Limiting).

CVs (eye review r3 R3-1): `CV_STORAGE` = `attach` (default, every env): the CV is validated (size, `MAX_CV_BYTES`,
magic bytes) and attached to the application mail only; nothing is stored, and a live send that fails answers 502
`delivery_failed` (the row is dropped so the candidate can resend; the cron cannot re-attach a CV it never kept).
`r2` also stores it in `CVS` when that binding exists. Logs carry CV metadata (type, size) only, never content.
Board host (R3-2): with `CANONICAL_ORIGIN_IE/UK` set, an HTML page asked on any other host (staging `*.workers.dev`)
answers 301 to the same path on the board; `/api/*` keeps working. A browser form post without JS
(`Accept: text/html`) to `/api/apply`, `/api/alerts` or `/api/newsletter` gets the site's HTML result page.

Apply mode is per job (client answer Q8): `jobs.apply_mode` is `email` (on-site form) or `link`
(external ATS at the https `apply_url`; `POST /api/apply` answers 409 `apply_externally` with the
URL). Email-mode routing: the job's own `apply_email` when set and valid; otherwise the employer's
company-profile email (`employers.contact_email`, Diana 26 Nov; route_fallback reason
`company_profile_email`); otherwise the `APPLY_ROUTING` default (`inbox` -> the site inbox; `consultant`/`advertiser` -> the site inbox
plus an `application.route_fallback` audit row). A missing site inbox is a loud 503
(`routing_not_configured`), never a silent drop. `apply_email` is never in any public JSON.
A D1 created before 2026-11-20 runs `d1/migrations/0001_apply_mode_consent_alerts.sql` once.

### Migration numbers: the two 0015 files (decision, 28 Dec 2026, tracker row C9)

Keep the applied names; a rebase of the B5.5 build takes the next free number.

- `0015_staff_idp.sql` is in this tree and applied on staging (4 Dec 2026 09:53:58) and production (4 Dec 2026
  12:15:21), read from `d1_migrations` on 28 Dec 2026. `0015_clicks_job_extras_attachments.sql`
  exists only on the unmerged branch `greenjobs/commit-b55` (f5168311) and is applied on staging only. wrangler records
  migrations by file name, so the shared number is harmless: neither file nor any `d1_migrations` row is renamed.
- Next free number: **0023** (this tree runs to `0022_job_auto_closures.sql`, applied on staging 13 Dec 2026 and
  not yet on production, where the last one is 0021). Check the folder again at the rebase and
  take the first number not used there.
- At that rebase staging already has the B5.5 tables under the old name and will run the renumbered file as new: its
  statements must stay `CREATE ... IF NOT EXISTS`, as they are at f5168311, so the second run changes nothing.

### Feed import, review queue, employer posting (2026-11-20)

- Run `d1/migrations/0003_classifier_feed_review_employers.sql` once (additive: `job_facets`, `job_review`,
  `job_links`, `employer_accounts`, `taxonomy_terms`; no FK to `jobs`). Statements: `d1/upserts_0003.sql`, mirrored in
  `src/sql_0003.js` (a test keeps them equal).
- `FEED_IMPORT_ENABLED="0"` (default): `/api/admin/import` answers dry runs only. Cloudflare Access gates `/api/admin/*`
  at the edge, so before turning the feed on add an Access **service token** (or a bypass policy for exactly
  `/api/admin/import`); the Worker still demands the bearer `BUILD_TOKEN`.
- Review queue: `/admin/review`. Feed jobs the classifier is unsure of arrive as `draft` (`hold=1`) and go live on approval;
  Strategies jobs stay live (`hold=0`) and only their sector is confirmed.
- `EMPLOYER_POSTING_ENABLED="0"` (default, phase 2). Grant a login (staff, after adding the email to the Access
  application): `npx wrangler d1 execute greenjobs --command "INSERT INTO employer_accounts (email_norm, employer_id,
  status, expires_at, created_by, created_at, updated_at) VALUES ('jobs@chm.example', 'ie:strat:123', 'active',
  '2027-01-31T23:59:59Z', 'keith@greenjobs.ie', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')"` (shape:
  `employer_account_upsert` in `upserts_0003.sql`). Set `status='disabled'` to revoke; access also stops at `expires_at`.

## Tests (offline, no installs)

```bash
node --no-warnings --test 'tests/greenjobs_redesign/platform/*.test.mjs'
```

(Node 22's `--test` does not take a bare directory; pass the glob, quoted so Node expands it.
`--no-warnings` hides the `node:sqlite` ExperimentalWarning.) The D1 fake runs the real
`schema.sql` on `node:sqlite`; R2 is a Map; the mail transport and the Access JWKS are injected
(`createHandler({ jwksFetcher, mailTransport, now })`). BDD features live in
`deliverables/greenjobs_migration_2026-11-06/build/features/` and run through
`tests/greenjobs_redesign/platform/bdd_runner.test.mjs`; an undefined step fails the run.

## Deploy (all dry by default)

```bash
cd execution/gtm_client_workflows/greenjobs_redesign/platform_worker
npx wrangler d1 create greenjobs                       # paste database_id into wrangler.toml
npx wrangler d1 execute greenjobs --remote \
  --file=../../../../deliverables/greenjobs_migration_2026-11-06/build/d1/schema.sql   # idempotent
npx wrangler r2 bucket create greenjobs-cvs            # private bucket, no public access
npx wrangler secret put BUILD_TOKEN                    # long random string; also set in the Pages build
npx wrangler secret put RESEND_API_KEY                 # only when going live; never in wrangler.toml
npx wrangler deploy                                    # DRY_RUN="1": applications stored, nothing sent
```

Cloudflare Access (Zero Trust -> Access -> Applications -> Self-hosted):
1. One application covering `greenjobs.ie/admin*`, `greenjobs.ie/api/admin/*`,
   `greenjobs.co.uk/admin*`, `greenjobs.co.uk/api/admin/*` (plus the staging hosts).
2. Policy: allow the staff emails (same list as `STAFF_EMAILS`).
3. Copy the application's **AUD tag** to `ACCESS_AUD` and the team domain
   (`<team>.cloudflareaccess.com`) to `ACCESS_TEAM_DOMAIN`. The Worker re-verifies the
   `Cf-Access-Jwt-Assertion` JWT against `https://<team>/cdn-cgi/access/certs`; with either var
   empty it fails closed (503).
4. Add the Worker routes (commented in `wrangler.toml`) for `/api/*` and `/admin*` on both zones.

Going live with email (operator decision, not part of a default deploy): verify the sending
domain in Resend, set `MAIL_FROM`, `MAIL_PROVIDER="resend"`, `APPLY_INBOX_IE/UK`, then
`DRY_RUN="0"` and `LIVE_CONFIRM="send-applications"`. The cron (`*/10 * * * *`) retries
`pending`/`failed` deliveries from the last 48 h with the application id as the provider
Idempotency-Key, so a retry cannot double-send.

## Known limits

- The `ts` render timestamp is unsigned: a speed bump for naive bots, not a proof.
- The Rate Limiting binding's period is 10 or 60 s, so it is a burst guard; the 10-minute window
  is enforced by KV `RATE` (eventually consistent) or the per-isolate Map (best effort).
- Console edits cover the canonical edit statement's fields (title, location, description,
  closing, apply mode/email/url, salary, status); employer is fixed after creation. A job with
  `source='strategies'` edited in the console is overwritten by the next import upsert.
- Applications do not create `candidates` rows (no extra PII copy); `candidate_id` stays NULL.

## Job alerts and newsletter (src/listmail/, 2026-11-20)

Behind `ALERTS_ENABLED` / `NEWSLETTER_ENABLED` (both `"0"`). Needs migration `d1/migrations/0004_job_alerts_newsletter.sql`
and the secret `LIST_MAIL_SIGNING_KEY`; without the key both channels answer 503 and the cron does nothing. Live mail uses
the same switch as applications (`DRY_RUN="0"` + `LIVE_CONFIRM="send-applications"` + Resend key) plus the channel flag
and a `LIST_FROM_{IE,UK}` sender; anything less records `dry_run` in `list_mail_ledger` and sends nothing.

- Alerts: double opt-in sign-up (`POST /api/alerts`), confirm page + POST, one-click unsubscribe (permanent, suppressed by
  email hash). Imported Jobs By Email rows get ONE re-confirmation per person, only when the matching `candidates` row
  has `consent_marketing = 1` and `strategies_consent <> 0` (no candidate row = no mail); no reply in 30 days = deleted
  and suppressed. Weekly digest from Monday 07:00 UTC, drained by the existing `*/10` cron under the caps.
- Newsletter: separate consent (`POST /api/newsletter`); staff compose at `/admin/newsletter`, preview, test-to-self
  (required per version), send with the subject typed back; the cron sends it once per subscriber.
- Guards: `LIST_MAIL_RUN_CAP`, `LIST_MAIL_DAILY_CAP`, the shared `MAIL_DAILY_CAP`; one retry per provider failure,
  then `list.mail_failed` in `audit_log`; retried on later ticks up to 4 attempts.
- Metrics: `GET /api/admin/list-measures` and the D1 table `list_measures`; keys and null rules in `src/listmail/measures.js`.
- Open: the job link in mails is `{base}/jobs/?id={id}` until the static site's job URL scheme is final.
