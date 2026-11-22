# GreenJobs staging security test, 2026-11-22

Target: staging release 461e25c8 (`greenjobs-stg-{ie,uk}.pages.dev`, `greenjobs-platform-staging[-uk].debanjan186.workers.dev`).
Production was not touched. Staging pins `DRY_RUN=1` and `MAIL_PROVIDER=none`, so no probe sent mail; every
identity was synthetic on example.com.

| Tool | What it does | Evidence |
|---|---|---|
| `tests/greenjobs_redesign/security/security_probe.py` | ~330 paced requests: headers, XSS, SQLi, auth bypass, enumeration, CSRF/CORS, rate limits, open redirects | `qa/evidence/security_2026-11-22.json` (70 checks; run 2 primary, enumeration / rate-limit / session checks from run 1, see `note`) |
| `npm audit` (platform_worker) + `pip-audit 2.10.1` (requirements-greenjobs.txt) | dependency advisories | `qa/evidence/dependency_audit_2026-11-22.json` |
| `tests/greenjobs_redesign/security/secret_scan.py` | 4,413 tracked files through release.py's secret patterns + extra shapes; the real staging secret values against the tree and the full git history of the GreenJobs paths (values never printed) | `qa/evidence/secret_scan_2026-11-22.json` |

## Findings by severity

**Critical: 0. High: 2. Medium: 9 (8 header checks + 1 dependency). Low: 4.** (Two harness false positives from run 1 were triaged out: the SQLi
"filter bypass" was `/api/jobs` ignoring `q`/`sector`, which it does for any value since filtering is client-side; and
the admin "bypass" entries were fail-closed 503s.)

### High

| ID | Finding | Evidence | Fix |
|---|---|---|---|
| SEC-RL-1 | **Rate limits are per isolate only, in every env including production.** `wrangler.toml` binds no `RATE` KV namespace and no `APPLY_LIMITER` (both commented out at lines 93-101), so `src/ratelimit.js` falls back to an in-memory Map per isolate. One address made 7 applications to 7 jobs in a row, all 201 (per-email limit is 5 / 10 min); 8 perf applies all 201; 12 alert sign-ups all 202. | security S070, S068; perf apply_post | Bind a KV namespace (or a Durable Object counter) as `RATE` in staging and production; keep the Rate Limiting binding as the burst guard. |
| SEC-RL-2 | **Sign-in link requests are not capped per address across isolates.** Same address 5 times: 200 x5. The answer is identical by design, so a silent cap cannot be seen from outside, but with the same per-isolate store the 3-per-address-per-hour cap cannot hold. In production each accepted request sends a real mail (mail-bombing a member, Resend spend). | S067 | Same as SEC-RL-1. |

### Medium

| ID | Finding | Evidence |
|---|---|---|
| SEC-HDR-1 | **No Content-Security-Policy on Worker-rendered HTML** (job list, job page, account page), while the static Pages pages carry one. These pages render employer-supplied job text and the account forms. | S014, S019, S024 |
| SEC-HDR-2 | **No HSTS on Worker responses** (job list, job page, account, employer, API). Static Pages responses carry it. On production custom domains this can be set zone-wide (Cloudflare SSL/TLS > Edge > HSTS); not yet in the runbook. | S013, S018, S023, S029, S032 |
| SEC-DEP-1 | **pillow 12.3.0 has 42 advisories** (fixed in 13.0.0). Build-time only (`build_site.py`, `scrape_greenjobs.py` process captured logos/banners), not in the Worker. npm (wrangler 4.166.0): 0. | dependency_audit |

### Low

| ID | Finding | Evidence |
|---|---|---|
| SEC-AUTH-1 | A forged `Cf-Access-Jwt-Assertion` on the UK edition (and `/api/export/jobs` without a token there) answers **503 auth_unavailable** instead of 401: the staging-uk Worker has no Access config. Fail-closed, no bypass, but each forged header is a 5xx (uptime-alert noise). | S043, S045 |
| SEC-RL-3 | Alert sign-ups from one runner: 12 accepted (202). Covered by SEC-RL-1; partly the runner's rotating egress (4 IPs in 6 calls). | S068 |
| SEC-SCAN-1 | Secret-pattern hit `execution/infrastructure/instantly_reply_notifier/.dev.vars.example:7`: a placeholder-shaped example value outside GreenJobs. | secret_scan |

### Passed

| Area | Result |
|---|---|
| Headers on static pages | CSP (no `unsafe-inline` script), HSTS, X-Frame-Options, Referrer-Policy, nosniff on both board homes |
| XSS | 40 query-param probes (10 params x 2 payloads x 2 editions), API params, path segments, account params, and 5 form posts (sign-in, password, alerts, newsletter, apply) with `Accept: text/html`: no raw reflection, no 5xx |
| SQL injection | 81 probes (plus 4 nonsense baselines) on `/api/jobs` params, board filter params and the job-id path: no 5xx, no SQL error text, no payload returned more rows than a nonsense literal |
| Auth bypass | `/admin/`, `/api/admin/*`, `/employer/`, `/api/employer/*`, `/employer/tools/`, `/api/export/jobs` on board + Worker hosts with no token, alg=none JWT, bad-signature RS256 JWT, fake service token, forged cookies, junk bearer: all 401/403/404, Access login redirect, or fail-closed 503 (120 requests) |
| Account | forged session cookie not signed in; profile write, delete, CV download refused without a session; random token refused; **sign-in link works once** (2nd use 400, no cookie); cookie `__Host-`, Secure, HttpOnly, SameSite=Lax; session dead after sign-out (cookie replay) |
| Enumeration | sign-in link and password answers identical for known and unknown addresses; timing gap within 300 ms; alert sign-up identical |
| CSRF / CORS | `/api/alerts`, `/api/newsletter`, `/api/apply`, account sign-in and account writes from `Origin: evil.example` refused (403); account write without csrf token or without Origin refused; CORS does not reflect a foreign Origin |
| Password lockout | 5 failures per login: 401 x4 then 429 (`password_locked`): D1-backed, holds across isolates |
| Open redirects | 45 probes (`//evil`, `/\evil`, encoded, `?r=`, `?next=`, `?url=`, adredirect, legacy login, feeds) on 3 hosts: no Location off-site |
| Secrets | the real staging secret values occur nowhere in the tree or in the git history of the GreenJobs paths; Access app id / aud / client id in `environments.json` are public identifiers by design |

Not covered: authenticated staff-console XSS (needs a staff Access login), Cloudflare WAF / DDoS settings on the
production zones (zones not on Cloudflare yet), and a stored-XSS round trip through a real employer posting (the
offline suites `test_sanitise_xss.py` and `platform/sanitise.test.mjs` cover the sanitiser).

Re-run: `python3 tests/greenjobs_redesign/security/security_probe.py --secrets-dir <dir> --out qa/evidence/security_<date>.json`
(wait 15 min after a run: the password lockout and the smoke-link limit carry over) and
`python3 tests/greenjobs_redesign/security/secret_scan.py --secrets-dir <dir>`.
