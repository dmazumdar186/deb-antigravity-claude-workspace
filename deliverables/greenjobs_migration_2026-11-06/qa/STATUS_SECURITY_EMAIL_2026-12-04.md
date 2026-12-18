# GreenJobs production: email delivery and security audit (read-only), 4 Dec 2026

Scope: www.greenjobs.ie, www.greenjobs.co.uk (production). Read-only: DNS-over-HTTPS, unauthenticated HTTP(S) GETs,
Cloudflare API GETs, Gmail reads, repo reads. No writes, deploys, emails or drafts. Every line below cites a command
run in this session (~17:30Z). Live sign-in tokens/codes seen in Gmail are deliberately NOT reproduced here.

## Verdict table

| # | Item | Verdict |
|---|---|---|
| 1 | DNS: SPF / DKIM / DMARC / MX / return-path | PASS for sending (DKIM + SPF on return-path); DMARC p=none (no enforcement) |
| 2 | Inbox vs spam (real Gmail data) | PASS for 5 of 6 types (all INBOX); Cloudflare PIN FAIL (not delivered); SPF/DKIM/DMARC headers UNVERIFIED |
| 3 | Token links in emails | PASS (single-use, 15/10 min, hashed, not logged, Referrer-Policy) with one Medium leak: GA4 on the verify page |
| 4 | Coverage gap | Several types never seen in a real inbox (list below) |
| 5 | Headers / TLS-only / cookies | Headers PASS; TLS-only FAIL (http 200 still served); cookies PASS from code, partly observed live |
| 6 | Access control | PASS (Access on /admin + /api/admin both hosts; CV download 401 unauthenticated); employer B isolation proven on STAGING only |
| 7 | Data at rest / bucket privacy / secrets | PASS (vendor doc quoted; all 5 buckets r2.dev off, no custom domain; no secrets in tracked greenjobs files) |
| 8 | Open items | 9 items, below |

## 1. DNS (DoH, cloudflare-dns.com, application/dns-json)

| Name | Type | Answer |
|---|---|---|
| send.greenjobs.ie / send.greenjobs.co.uk | TXT, MX | none (Status 0, empty): no SPF on the From subdomain itself (normal for Resend) |
| send.send.greenjobs.ie / send.send.greenjobs.co.uk | TXT | `v=spf1 include:amazonses.com ~all` (return-path / MAIL FROM domain) |
| send.send.greenjobs.ie / .co.uk | MX | `10 feedback-smtp.eu-west-1.amazonses.com.` (bounce handling) |
| resend._domainkey.send.greenjobs.ie | TXT | `p=MIGfMA0GCSq...` RSA 1024 public key present |
| resend._domainkey.send.greenjobs.co.uk | TXT | `p=MIGfMA0GCSq...` RSA 1024 public key present |
| resend._domainkey.greenjobs.ie / .co.uk | TXT | NXDOMAIN (Status 3): DKIM signs as d=send.*, not the apex |
| _dmarc.send.greenjobs.ie / .co.uk | TXT | NXDOMAIN: DMARC falls back to the organisational domain |
| _dmarc.greenjobs.ie | TXT | `v=DMARC1; p=none;` (monitoring only, no rua) |
| _dmarc.greenjobs.co.uk | TXT | `v=DMARC1; p=none;` (monitoring only, no rua) |
| greenjobs.ie | TXT | `v=spf1 ip4:185.43.232.13 include:spf.webhostingireland.ie ip4:81.17.241.90 +mx +a +include:spf.strategiesuk.net -all` |
| greenjobs.ie | MX | `10 filter1.webhostingireland.ie.`, `20 filter2.webhostingireland.ie.` |
| greenjobs.co.uk | TXT | `v=spf1 +a +mx +include:spf.strategiesuk.net -all` |
| greenjobs.co.uk | MX | `0 mail.greenjobs.co.uk.` |

Reading: DKIM d=send.greenjobs.* aligns (relaxed) with From no-reply@send.greenjobs.*; SPF passes on
send.send.* but aligns only relaxed under greenjobs.*. DMARC policy is p=none on both apexes, so spoofed
greenjobs.* mail is not rejected and there is no aggregate reporting (no rua). Verdict: sending PASS, enforcement
open (item O5). DKIM keys are 1024-bit (Resend default); acceptable, 2048 preferred.

## 2. Inbox vs spam (Gmail connector, read-only)

Query: `in:anywhere newer_than:2d (from:send.greenjobs.ie OR from:send.greenjobs.co.uk OR from:noreply@notify.cloudflare.com)`
-> 11 threads. Labels read with get_message / get_thread (labelIds). Note: viewUrl shows the mailbox is
authuser=debolshop@gmail.com receiving mail addressed to debanjan@prodcraft.fyi, so labels are that Gmail
mailbox's classification of forwarded/fetched mail, not necessarily what a direct recipient sees.

| Type | Sender | Message (UTC) | Labels | Verdict |
|---|---|---|---|---|
| Staff sign-in code | no-reply@send.greenjobs.ie | 1a2414efd586ec64 13:47:02; 1a241ffee7a295e6 17:00:18 (+5 more same subject 13:47-17:00) | INBOX, CATEGORY_UPDATES | PASS |
| Employer/account sign-in link (UK) | no-reply@send.greenjobs.co.uk | thread 1a240e9ee817b93b: 11:56:40 (TRASH, CATEGORY_UPDATES: trashed, not spam), 16:54:11, 17:02:34, 17:05:35 | INBOX, CATEGORY_PERSONAL | PASS |
| Company registration decision (UK) | no-reply@send.greenjobs.co.uk | 1a241241719c7a8b 13:00:09, "could not approve" (rejection) | INBOX, CATEGORY_UPDATES | PASS |
| Application notification with CV attached | no-reply@send.greenjobs.ie | thread 1a241f9df66fe900: 16:53:39 cv.pdf, 17:01:29 cv.docx, 17:05:13 cv.doc | INBOX; CATEGORY_UPDATES (1st), CATEGORY_PERSONAL (2nd, 3rd) | PASS |
| Registration confirm (finish-registering link) | - | not found in Gmail (all-time search of send.* returns only the 10 threads above) | - | UNVERIFIED (never seen) |
| Company approved | - | not found (only the rejection exists) | - | UNVERIFIED |
| Staff "new company waiting for approval" | - | not found | - | UNVERIFIED |
| Cloudflare Access PIN | noreply@notify.cloudflare.com | only 1a237f2961394e41, 2 Dec 18:09:30 (staging host), INBOX/IMPORTANT/CATEGORY_UPDATES. Nothing for today's 15:17Z / 15:19Z requests | - | FAIL (missing) |

- Spam: `in:spam newer_than:7d (greenjobs OR cloudflare)` returned `{}`; the connector filters spam, so "not in
  spam" cannot be proven. The 15:17Z/15:19Z Cloudflare PINs are either in spam or undelivered: operator must look
  in the Gmail spam folder by hand.
- Authentication-Results (SPF/DKIM/DMARC pass): UNVERIFIED. The connector returns no raw headers; calls with
  messageFormat (FULL_CONTENT/RAW/METADATA_ONLY) were blocked by the local redteam PreToolUse hook (it treats a
  read parameter as outward text). Operator check: Gmail "Show original" on 1a241ffee7a295e6.
- Observation: the application mail for a UK job (uk:gj:...) was sent From no-reply@send.greenjobs.ie, not
  .co.uk (cosmetic/brand, Low).

## 3. Token links (code: platform_worker/src)

- Sign-in link: `accounts/core.js:6-7` HMAC-SHA256 signed token `['si', nonce, exp]`; stored as sha256 only
  (`core.js:94`); TTL `TOKEN_TTL_MIN = 15` (`core.js:19`); single use `UPDATE ... SET used_at WHERE used_at IS NULL`
  (`core.js:113`), used/expired rejected (`core.js:111-112`). Email text matches: "It works once, for 15 minutes".
- Registration link: `accounts/register.js:34,62-70` same signing, sha256 at rest, 15 min, payload cleared after expiry.
- GET verify pages are a button page; the token is spent only on POST (`accounts/routes.js:11`, `register.js:14`),
  so mail scanners cannot burn it.
- Staff code: `staff_idp.js:11,26` single use, 10 min, 5 tries (`MAX_CODE_ATTEMPTS`, compare-and-set `:344`);
  stored as HMAC (`:294`), auth code sha256 + 2 min (`:27,358`); flows purged a day after expiry (`:291`).
- Logging: `grep console.(log|error|warn|info)` across src: only `staff_idp: provider refused <status>`, `send failed
  <error name>`, `daily cap reached`, `uptime: down`, `accounts: no staff address` -- no token, code or link logged.
  Mail idempotency keys use `sha256(token)` (`routes.js:220`, `register.js:195,201`).
- Referrer-Policy live: `/uk/account/verify?t=invalid` and `/ie/account/register/verify?t=invalid` -> `referrer-policy:
  same-origin`, `cache-control: no-store`; staff IdP pages `no-referrer` (`staff_idp.js:142,378`).
- **Leak (Medium):** the verify page HTML carries `<meta name="gj-ga4" content="G-ZFW03XQE2N">` and loads
  `/js/analytics.js`, which runs `gtag('config', id, ...)` once analytics consent is granted. GA4's automatic
  page_view sends page_location = full URL including `?t=<token>` to Google before the user presses the button
  (token still valid for up to 15 min). Referrer-Policy does not stop this. Fix: omit the gj-ga4 meta on
  `/account/*verify*` pages or pass a query-stripped `page_location`.
- Low: staff code is in the subject line (`staff_idp.js:240`) -> visible in lock-screen/notification previews.
- CV exposure: the application email attaches the CV (no URL). Download URL
  `/api/employer/applications/<id>/files/1` unauthenticated -> `401` on both hosts (curl this session). No data-
  exposing link found in any email body read.

## 4. Coverage gap (types in code, never seen delivered to a real inbox)

From code (`accounts/core.js`, `accounts/register.js`, `mail.js`, `listmail/*`) vs Gmail all-time search:
1. Registration "finish registering" link (`registerEmail`), employer and candidate.
2. Company approved (`companyApprovedEmail`).
3. Staff "new company waiting for approval" (`register.js:401`).
4. No-account / account-help / existing-account emails (`noAccountEmail`, `accountHelpEmail`, `existingAccountEmail`).
5. Sign-in address change confirm (`signInEmail` recover).
6. Application-delivery-failed ops alert (`buildAlertEmail`) and account mail budget alert (`mail.js:208`).
7. Job alerts confirm + digest (`listmail/alerts.js`), job expiry notice (`listmail/expiry.js`), newsletter confirm/issue
   (`listmail/newsletter.js`). `LIST_FROM_IE = ""` in wrangler.toml means the list stream is not sent live at all.
8. Candidate application confirmation / profile created / CV list: no such candidate-facing email builder was found
   in mail.js or accounts; if the client expects them, they do not exist (not just unseen).

## 5. Headers, TLS-only, cookies

HTTPS headers (curl -D), all of `/`, `/ie/jobs/`, `/uk/`, `/api/jobs`, `/employer/sign-in`, account pages:
`strict-transport-security: max-age=31536000; includeSubDomains` (no preload), CSP with `frame-ancestors 'none'`,
`object-src 'none'`, `base-uri 'self'`, `x-content-type-options: nosniff`, Referrer-Policy
(`strict-origin-when-cross-origin` pages, `same-origin` account, `no-referrer` API), Permissions-Policy. PASS.
Minor: `style-src 'unsafe-inline'`; X-Frame-Options SAMEORIGIN on /ie/jobs/ vs DENY elsewhere (CSP wins; Low).

Plain HTTP (curl, Cloudflare-served, cf-ray present):
| URL | Result |
|---|---|
| http://www.greenjobs.ie/, http://www.greenjobs.co.uk/, http://greenjobs.ie/, http://www.greenjobs.ie/ie/, http://www.greenjobs.ie/admin | 301 -> https |
| http://www.greenjobs.ie/ie/jobs/ | **200 OK over http** (re-checked: still FAIL) |
| http://www.greenjobs.co.uk/uk/jobs/ | **200 OK over http** |
| http://www.greenjobs.ie/api/jobs | **200 OK over http** |
| http://www.greenjobs.ie/employer/sign-in | **401 over http** (served, not redirected) |

Cause (Cloudflare API GET `/zones/{id}/settings/*`): `always_use_https: off` on all 10 zones (greenjobs.ie,
greenjobs.co.uk and 8 *jobsuk.com), `min_tls_version: 1.0`, `ssl: full`. HSTS protects only returning browsers.
Verdict TLS-only: FAIL (High; fix is one toggle per zone, a write, so not done here).

Cookies:
- Account/employer/candidate session (code): `__Host-gj_acct=...; Path=/; Secure; HttpOnly; SameSite=Lax`
  (`accounts/core.js:21,131`), sha256 at rest, 30 days. Not observed live (no sign-in performed: read-only). PASS (code).
- Cloudflare Access pre-login cookie observed live on /admin: `CF_AppSession=...; Secure; HttpOnly` (no SameSite).
  The staff `CF_Authorization` cookie was not observed (no staff sign-in). UNVERIFIED live.

## 6. Access control

- Cloudflare API GET `/access/apps`: "GreenJobs staff console" covers greenjobs.ie, www.greenjobs.ie,
  greenjobs.co.uk, www.greenjobs.co.uk each `/admin` and `/api/admin`, session 24h. Live: GET `/admin` and
  `/api/admin/companies` on .ie and `/admin` on .co.uk -> 302 to `misty-sea-a24f.cloudflareaccess.com`. PASS.
- Worker check behind Access: not re-tested live this session (needs a bypass of Access); rely on code + earlier
  SECURITY_TEST_2026-11-22.md. UNVERIFIED this session.
- Employer isolation: code `routes/applications.js:12-13,49-51,180` scopes every application/file to
  `j.employer_id IN who.employers`, else 404. Evidence `evidence/cv_storage/README.txt` item 5: employer B got 404 on
  employer A's CV URL and applicants page, signed-out 401 -- this was **STAGING** (greenjobs-gj-stg-ie.pages.dev).
  `evidence/b541_cv_release/live_3d/RESULTS.md` (live) stopped at step 1 (Cloudflare PIN) and contains no
  cross-employer test; run3_docx has none either. Live today: unauthenticated download 401 on both hosts.
  Verdict: PASS staging, UNVERIFIED cross-employer on production.
- Candidate isolation: CV read keyed by session account (`accounts/routes.js:608 ... WHERE account_id = ?1`).
  Code only; no live two-candidate test. UNVERIFIED live.

## 7. Data at rest, bucket privacy, secrets

- R2: developers.cloudflare.com/r2/reference/data-security/ (fetched): "Objects are encrypted using AES-256",
  GCM preferred; TLS in transit. D1: developers.cloudflare.com/d1/reference/data-security/ (fetched): "encrypted
  using AES-256", GCM. Vendor claim, cited. PASS.
- Buckets (GET `/r2/buckets`, `/domains/managed`, `/domains/custom`): greenjobs-archive, greenjobs-backups,
  greenjobs-cvs, greenjobs-cvs-staging, greenjobs-media-staging -- all `r2.dev enabled: False`, `custom domains: []`.
  CV bucket private. PASS.
- Secrets: regex scan (Resend `re_`, `sk-`, AWS `AKIA`, PEM private keys, `ghp_`, Slack, Google `AIza`, JWK `"d"`) over
  1,565 tracked files matching greenjobs: one hit, `tests/greenjobs_redesign/test_strategies_export_bot.py:546`
  `AKIAIOSFODNN7EXAMPLE` (AWS's public documentation example, false positive). No tracked `.env`/`.dev.vars`.
  wrangler.toml holds key NAMES only (`MAIL_KEY_NAME = "RESEND_API_KEY"`). PASS.

## 8. Open items

| # | Item | Severity |
|---|---|---|
| O1 | Plain HTTP served (200) on /ie/jobs/, /uk/jobs/, /api/jobs, /employer/sign-in; `always_use_https: off` on all 10 zones; min TLS 1.0. Fix: Always Use HTTPS on, min TLS 1.2 | High |
| O2 | Cloudflare Access PINs (15:17Z, 15:19Z) not delivered/visible; staff sign-in depends on them unless the email-code IdP fallback is on | High |
| O3 | GA4 loads on token verify pages; page_location carries the live sign-in/registration token to Google (consented users) | Medium |
| O4 | Cross-employer and cross-candidate CV isolation never proven on production (staging only) | Medium |
| O5 | DMARC p=none, no rua on greenjobs.ie and greenjobs.co.uk: no spoofing protection or reporting. Move to p=quarantine with rua after a reporting window | Medium |
| O6 | Most email types never seen in a real inbox (section 4), incl. registration confirm, approval, staff new-company notice, job alerts | Medium |
| O7 | SPF/DKIM/DMARC pass results not verified from headers (connector + local hook limits); operator "Show original" | Low |
| O8 | Staff code in subject line; UK application mail From send.greenjobs.ie; X-Frame-Options inconsistency; 1024-bit DKIM | Low |
| O9 | Local redteam hook blocks read-only Gmail get_message(messageFormat=...) calls (false positive) | Low (tooling) |
