# 07c Security: staff, admin and auth-bypass coverage, F2 staff-positive path

Date: 2026-12-11. Branch: `worktree-agent-a54d2113daba32bc5`. Base: d43e828. Suite: `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/` (vitest 5.1.2, workerd via @cloudflare/vitest-plugin 1.9.0). Production code was not changed. No production values were read or used. No push.

## Results

| Item | Result |
|---|---|
| F2 staff-positive path, `test/staff_positive.test.mjs` | 16 of 16 pass, GREEN |
| Admin and auth-bypass matrix, `test/admin_auth_bypass.test.mjs` | 227 of 227 pass, GREEN |
| Full suite `npx vitest run` (4 files: staff_positive, admin_auth_bypass, auth, bindings) | 255 of 255 pass, 3.74s run time |
| Route rows of 49 in `07_security.md` touched by these tests | 15 (7 fully, 8 partly) |

## F2: mechanism

The brief's premise was that the JWKS URL is hard-coded. It is not. `src/auth.js:22-24` builds `https://${host}/cdn-cgi/access/certs` from env `ACCESS_TEAM_DOMAIN`, so the claim in `07_security.md` that F2 is blocked is incorrect. No production change was needed.

- `vitest.config.mjs` (test-only bindings) sets synthetic `ACCESS_TEAM_DOMAIN=staff-test.example.invalid`, `ACCESS_AUD=staff-test-aud-0001` and `STAFF_EMAILS=staff.test@example.invalid`. It also sets `ACCOUNT_SIGNING_KEY` to 32 random bytes generated per run (never stored).
- `staff_positive.test.mjs` generates an RSA-2048 keypair in `beforeAll` (in memory only) and stubs `globalThis.fetch`. The stub serves the public JWK for the synthetic JWKS URL only, counts hits, and throws `TypeError` for any other URL, so no network is used.
- Observed: one JWKS fetch, URL equal to the synthetic JWKS URL. The 10-minute cache holds: a second request makes no refetch.
- Positive: a valid staff token gives 200 on `/api/admin/employer-logos`. The staff email match is case-insensitive.
- Refused: non-staff email (403); expired, wrong audience, wrong issuer, wrong key, payload swapped after signing, `alg: none`, HS256 keyed by the public JWK (algorithm confusion), future `nbf`, missing email, two-segment token, oversized token (9000 chars), missing header (all 401).

## RED then GREEN

- `staff_positive`, before the config change: 15 of 16 failed with 503 `auth_unavailable` (`not_configured`). The no-header test already passed at 401.
- `admin_auth_bypass`, verify rate limit, before the signing-key change: failed. All verify responses were 503 from `accountKey()` (`src/accounts/core.js:37-40`), so the 20-per-10-minute limiter (`src/accounts/routes.js:325-328`) was never reached. Fixed by the test-only `ACCOUNT_SIGNING_KEY` binding. The assertion is unchanged.
- Control assertion, tightened: the genuine-cookie control originally used `/ie/account/cv` with `not.toBe(401)`. That route returns 404 for a candidate with no CV, so the control proved nothing. It now GETs `/ie/account/` and asserts 200.

## Route coverage (rows of `07_security.md` inventory)

| Row | Route | Coverage by these tests |
|---|---|---|
| 12 | GET /ie/account/cv | Partial: flipped cookie gives 401 (tamper) |
| 18 | POST /ie/account/verify | Partial: 21st POST from one IP gives 429; first 20 never 429 or 5xx |
| 34 | /admin/* HTML and JS | Partial: GET /admin/, review, accounts, companies, entitlements (+ .js), newsletter; `/admin/newsletter.js` not |
| 35 | GET /api/admin/jobs | Full (refused for every non-staff caller) |
| 36 | POST /api/admin/jobs; PUT /api/admin/jobs/:id; POST close | Partial: POST and PUT tested; close not |
| 37 | GET employers, employer-logos | Full for non-staff; staff positive on employer-logos only |
| 38 | POST /api/admin/employers/:id/logo | Full |
| 39 | GET and PUT entitlements | Full |
| 40 | GET review; POST review/:id/approve | Full |
| 41 | accounts GET; add-colleague, create-company, smoke-link | Partial: recover and cv-manifest not tested |
| 42 | companies GET; POST companies/:id/disable | Partial: enable not tested |
| 43 | registrations GET; POST registrations/:id/approve | Partial: reject not tested |
| 44 | GET signups.csv | Full |
| 45 | newsletters GET and POST | Partial: preview, test, send not tested |
| 46 | GET list-measures | Full |

Rows 47 (staff IdP), 48 (POST /api/admin/import) and 49 (mail events) are not covered by these files. Other rows are out of scope for this brief.

All admin write paths in the matrix were checked against the source: `registrations/:id/approve` against `REGISTRATION_DECIDE` (`src/accounts/register.js:428`), and the others against the handler comments in `src/accounts/admin.js`, `companies.js` and `entitlements.js`. Admin auth runs before routing (`src/index.js:262`), so the matrix proves the gate, not each handler's own logic.

## CSRF and cookies

- Admin writes, using a valid staff token: evil Origin gives 403 `csrf`; missing Origin gives 403; `text/plain` gives 415; missing `Idempotency-Key` gives 400.
- Forged or expired tokens, anonymous, candidate, employer and service callers are refused on all 21 GET and 11 write admin paths (auth-first ordering, `src/index.js:262`, `:306-309`).
- Candidate cookie on `/api/admin/jobs` gives 401: a valid account session is never admin.

## Real defects

None confirmed in the code under test. F1 (`src/index.js:50`) and F3 (`src/util.js:75-77`) from `07_security.md` were not re-verified here.

## Gaps (not tested in this change)

- Session fixation.
- Sign-in and password-reset rate limits at route level. Sign-in sends mail, and the mail behaviour under `DRY_RUN` was not verified.
- Route-level legacy password rehash (`src/accounts/routes.js:300-307`). `verifyCredential` legacy handling is tested directly (sha256 refused unless listed in `LEGACY_PASSWORD_SCHEMES`).
- CSRF on candidate POSTs (`/ie/account/*`); only admin writes are covered.
- Staff access to admin routes other than employer-logos (positive path).
- `tests/greenjobs_redesign/security/` and `security_routes_part2.test.mjs` were not run or edited (outside the `test/**` include pattern and another worker's file).
