# D. Live journeys, email and security: evidence (6 Dec 2026)

Method: read-only GETs on production (www.greenjobs.ie, www.greenjobs.co.uk), DoH DNS lookups (dns.google),
read-only Cloudflare API GETs and read-only D1 SELECTs (prod DB 80afd052-...), Gmail read of platform mail already
received, repo code and evidence files. No POST, sign-up, apply, mail send or deploy was made.
Raw outputs and the scripts that produced them: `D_raw/` (board_search.json, ssr_search.json, logo_check.json,
cf_settings.json; board.py, ssr_search.py, d1q.py (refuses non-SELECT), cf.py).

## 1. Candidate find (search, open jobs, pagination): PROVEN

Search: the board page takes `?q=` server-side (`/{site}/jobs/?q=`, form field `f-q` "Title, employer, skill"),
and the static board can also read the live set from `GET /api/jobs?view=board&site=ie|uk` (`routes/board.js`
boardJobsRoute, keyset `next` cursor). Two independent counts agree.

| Keyword | IE server-rendered rows | IE API any-field matches | UK server-rendered rows | UK API any-field matches |
|---|---|---|---|---|
| solar | 5 (1 page) | 5 | 5 (1 page) | 5 |
| engineer | 66 (3 pages of 25) | 66 | 43 (2 pages) | 43 |
| ecology | 12 (1 page) | 12 | 15 (1 page) | 15 |
| (none) | 106 total, 25 per page, `?page=2` link | 106 | 81 total, `?page=2` | 81 |

Note: no keyword matched a job title for "solar"/"ecology"; matches come from description/sector text (e.g.
"Principal Ecologist", "Senior / Principal Civil Engineer - Renewables").

Open jobs only: both lists are built on `liveWhere()` (`src/live.js`: `status = 'live' AND closing_at >= now`).
Earliest closing date in the whole live set on 6 Dec: 2026-12-07 (IE and UK). Pagination: board pages 25 rows with
`?page=N` (search keeps `q`: `?q=engineer&page=2`); paging engineer to the end gives 66 / 43 distinct ids, equal to
the API. API pagination: `limit=100` + `next` walked to null (IE 2 pages, UK 1).

## 2. Employer posting and staff posting with logo: posting PROVEN live; logo upload NOT BUILT

Code paths:
1. Staff: `POST /api/admin/jobs` -> `routes/admin.js createJob` (behind Cloudflare Access; one form posts IE, UK or both).
2. Employer self-serve: `POST /api/employer/jobs` -> `routes/employer.js createOwn` (flag `EMPLOYER_POSTING_ENABLED = "1"` in `[env.production.vars]`, wrangler.toml:714; scope check to own employer rows).
3. Logo: there is NO logo upload path. `admin.js:244` creates console employers with `logo_key = null`; no R2 put for logos exists in `src/`. Logos shown are static files `/assets/logos/<file>` picked by `render/brand.js logoFor()` from build-time maps (Strategies job id, then employer name); otherwise a letter tile. `employers.logo_key` counts as "has_logo" but is never rendered (`qa/evidence/golive_flow_coverage_2026-12-02.md` row 22).

Tests: `tests/greenjobs_redesign/platform/admin_jobs_prod_p0.test.mjs`, `employer_0010.test.mjs`,
`employer_applications.test.mjs` run now: 15 tests, 15 pass, 0 fail. 14 test files reference `/api/admin/jobs`.

Live evidence:
1. `evidence/client_answers_2026-12-04/live_test_results.md` (4 Dec, prod): employer `POST /api/employer/jobs` 201 at 11:57:38Z (job uk:gj:4e2cefe1-...), staff `POST /api/admin/jobs` 201 at 11:58:36Z (uk:gj:8b8113cc-...), both visible in `/api/jobs` and search, both closed after. Logo on the employer job: letter tile "Z" (no logo).
2. `evidence/apply_cv_live_2026-12-06/RESULTS.md`: employer `PUT /api/employer/jobs/:id` 200 (reopen) on prod, 11:05:07Z.
3. Smoke `write_flow` (deploy/smoke.py:941) evidence exists for staging only (`qa/evidence/staging_rehearsal_2026-12-02.json`, `admin_e2e_staging_2026-12-02.json`, `evidence/b541_cv_release/staging_gj_smoke_060cc0ef.json`). NO EVIDENCE of write_flow against production.

Read-only D1, jobs created since 1 Dec with `source = 'console'` (staff + employer path):
1. 53 jobs (IE 27, UK 26), newest 2026-12-04T17:04:24Z. 33 by @greenjobs.ie staff (all still live), 20 by the operator's @prodcraft.fyi test identity via the employer path (`audit_log.detail_json.via = 'employer'`; all 20 closed). Zero by real employers since 1 Dec.
2. Logo set (`employers.logo_key`): 0 of 53; 0 employers in the whole table have a `logo_key`.
3. Rendered logos: all 106 IE and 81 UK live board rows carry a static logo file; for the live console jobs, every distinct logo file returns 200 (IE 2/2, UK 4/4; all files on board IE 4/4, UK 10/10). Source: `D_raw/logo_check.json`.

## 3. Candidate profile reflects applications: code + unit test PROVEN; live view NOT PROVEN

1. Code: `GET /{site}/account/applications` -> `routes/applications.js candidateApplications`; query lists applications linked in `application_accounts` OR with `applicant_email` = the account's email (`applications.js:248-250`). Account page links to it (`accounts/routes.js:406`). Anonymous GET -> 303 to `/ie/account/` (checked now).
2. Test: `employer_applications.test.mjs` "candidate: own application history" (passes, see item 2).
3. Live: `evidence/apply_cv_live_2026-12-06/RESULTS.md` proves apply-with-CV end to end on prod (POST /api/apply 201, D1 row delivery `sent`, R2 object, employer mail with CV, employer dashboard + CV download). It does NOT view the candidate's own history page. `golive_flow_coverage_2026-12-02.md` row 21: "Never viewed on a deployed env for a real account". NO EVIDENCE of a live view.
4. Read-only D1: 20 applications via `/api/apply` since 3 Dec (IE 6, UK 14), all `delivery_status = sent`; 0 linked in `application_accounts`; 7 of 20 have an email that matches an account, so they would show by the email branch.

## 4. Email: PROVEN (auth passes, inbox, signed single-use links); two gaps

DNS (dns.google DoH, 6 Dec):

| Name | SPF | DKIM (resend._domainkey) | DMARC | MX |
|---|---|---|---|---|
| greenjobs.ie | `v=spf1 ip4:185.43.232.13 include:spf.webhostingireland.ie ip4:81.17.241.90 +mx +a +include:spf.strategiesuk.net -all` | none at apex (not needed) | `v=DMARC1; p=none;` | filter1/2.webhostingireland.ie |
| send.greenjobs.ie | none at send.; bounce domain `send.send.greenjobs.ie`: `v=spf1 include:amazonses.com ~all`, MX feedback-smtp.eu-west-1.amazonses.com | present (RSA key `p=MIGfMA0...`) | no own record: inherits greenjobs.ie p=none | n/a |
| greenjobs.co.uk | `v=spf1 +a +mx +include:spf.strategiesuk.net -all` | none at apex | `v=DMARC1; p=none;` | mail.greenjobs.co.uk |
| send.greenjobs.co.uk | bounce `send.send.greenjobs.co.uk`: `v=spf1 include:amazonses.com ~all`, SES MX | present (RSA key `p=MIGfMA0...`) | inherits greenjobs.co.uk p=none | n/a |

Gmail (operator inbox), platform mail from send.greenjobs.ie / send.greenjobs.co.uk since 3 Dec: 19 threads; 19 in
INBOX (`in:inbox` query returns the same 19), 0 in SPAM (`in:spam from:(greenjobs.ie OR greenjobs.co.uk)` = 0).
Authentication-Results (RAW headers):
1. Msg 1a24b1190319c90e (UK employer sign-in link, 6 Dec 11:16Z, From no-reply@send.greenjobs.co.uk): `dkim=pass header.i=@send.greenjobs.co.uk header.s=resend`, `spf=pass smtp.mailfrom=...@send.send.greenjobs.co.uk`, `dmarc=pass (p=NONE) header.from=greenjobs.co.uk`; received TLS1_3. Labels INBOX, CATEGORY_PERSONAL.
2. Msg 1a24c2d93c2139dd (IE staff sign-in code, 6 Dec 16:26Z, From no-reply@send.greenjobs.ie): `dkim=pass header.i=@send.greenjobs.ie header.s=resend`, `spf=pass ...@send.send.greenjobs.ie`, `dmarc=pass (p=NONE) header.from=greenjobs.ie`; TLS1_3. Labels INBOX, CATEGORY_UPDATES.
3. Msg 1a24b079f14381d5 (application notification to employer, 6 Dec 11:05Z): From no-reply@send.greenjobs.ie, INBOX, CATEGORY_UPDATES.

Sender domain for UK: production vars set `MAIL_FROM_UK = "GreenJobs <no-reply@send.greenjobs.co.uk>"` (wrangler.toml:638) and UK sign-in mail uses it (msg 1). The UK application notification on 6 Dec came From no-reply@send.greenjobs.ie (apply_cv_live RESULTS observation 1, msg 3): GAP, UK application mail uses the IE sender.

Links:
1. Account / employer sign-in and recovery links: HMAC-SHA256 signed (`signLink(ACCOUNT_SIGNING_KEY, ['si'|'rc', nonce, exp])`, `accounts/core.js:6,55,91`), 15-minute TTL (`TOKEN_TTL_MIN = 15`, core.js:19), single use (`UPDATE ... SET used_at WHERE used_at IS NULL`, core.js:109-113), only sha256(token) stored. The live mail body says "It works once, for 15 minutes" (msg 1).
2. Staff sign-in code (fallback IdP): 10-minute TTL (`staff_idp.js:26 CODE_TTL_MS`), HMAC key `STAFF_IDP_HMAC_KEY`; live mail says "It works once and expires in 10 minutes" (msg 2).
3. Registration and alert/newsletter confirm links: signed with expiry + nonce (`accounts/register.js:34`, `listmail/alerts.js:250,358`, `listmail/newsletter.js:98`); unsubscribe links signed, no expiry (by design).
4. CVs in employer mail: sent as an attachment (`mail.js:138 payload.attachments`), no CV URL in the mail. Dashboard download `GET /api/employer/applications/:id/files/:n` needs an employer session: anonymous GET now returns 401. No public CV URL.

## 5. Security: mostly PROVEN; TLS minimum is 1.0 (finding)

Headers (curl -I, 6 Dec):
1. HTML pages (`/`): `strict-transport-security: max-age=31536000; includeSubDomains`, CSP (`default-src 'self'`, hashed scripts, `frame-ancestors 'none'`, `object-src 'none'`, `form-action 'self'`), `x-frame-options: DENY`, `referrer-policy: strict-origin-when-cross-origin`, `x-content-type-options: nosniff`, `permissions-policy: camera=(), microphone=(), geolocation=(), payment=()`. Same on IE and UK. HSTS has no `preload`.
2. API (`/api/health`): HSTS, `content-security-policy: default-src 'none'; frame-ancestors 'none'`, `x-frame-options: DENY`, `referrer-policy: no-referrer`, nosniff.
3. Cookies: no cookie set on anonymous GETs. Session cookie in code: `__Host-gj_acct`, `HttpOnly; Secure; SameSite=Lax` (`accounts/core.js:9,21,131`). Live cookie flags on a signed-in session: NO EVIDENCE (sign-in not performed).

Anonymous access:
1. `/admin`, `/admin/`, `/api/admin/jobs`, `/api/admin/health` on both hosts: 302 to Cloudflare Access login (misty-sea-a24f.cloudflareaccess.com), not 401/403; the Worker is never reached.
2. `/employer/`, `/api/employer/jobs`, `/api/employer/applications/x/files/0`, `/api/export/jobs`: 401.
3. `/ie/account/applications`: 303 to sign-in page.

TLS (Cloudflare zone settings GET): both zones `min_tls_version = 1.0`, `tls_1_3 = on`, `ssl = full` (not strict), `always_use_https = on`. Finding: TLS 1.0/1.1 still accepted and origin cert not strictly validated. (Handshake not probed directly: the session's egress proxy terminates TLS.)

R2: bucket `greenjobs-cvs` (prod, WEUR): public r2.dev access `enabled: false`, custom domains `[]`. Same for `greenjobs-cvs-staging`. CVs are not publicly reachable.

Encryption at rest (Cloudflare docs, fetched 6 Dec): R2 "All objects stored in R2, including their metadata, are encrypted at rest ... using AES-256" (developers.cloudflare.com/r2/reference/data-security/); D1 "All objects stored in D1, including metadata, live databases, and inactive databases are encrypted at rest ... AES-256" (developers.cloudflare.com/d1/reference/data-security/).

Secrets:
1. wrangler.toml holds no secrets ("Secrets (never in this file)"; RESEND_API_KEY, BUILD_TOKEN etc. via `wrangler secret put`).
2. Regex scan of tracked GreenJobs code, tests and deliverables (Resend `re_...`, private keys, `sk-ant-`, `sk-or-v1-`, AKIA, ghp_, xox): 0 real hits; only AWS's documented example key and test-only dummy values (`dummy-not-a-real-key`, `test-account-signing-key-...`). No `.env`, credentials.json or token.json tracked.
3. `workspace_sast.py --files` on the GreenJobs Python (Python only; the Worker is JS): 3 high, 10 medium; highs are 2 style rules (SIM114, SIM102) and 1 semgrep XXE warning on stdlib `xml` parsing in `gaia_feed_sync.py:756` (feed input). No secret findings.
