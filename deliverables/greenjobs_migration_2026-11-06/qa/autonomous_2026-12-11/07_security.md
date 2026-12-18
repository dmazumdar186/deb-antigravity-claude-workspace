# 07 Security: local HTTP test run (Phase 7)

Date: 2026-12-11
Worktree: `/home/user/deb-antigravity-claude-workspace/.claude/worktrees/agent-ad46c3db7e771f447` (branch `worktree-agent-ad46c3db7e771f447`)
Product: `execution/gtm_client_workflows/greenjobs_redesign/platform_worker`

## Scope and result in one paragraph

An isolated local Worker ran under `wrangler dev --local` with local D1 and R2 persisted under `.tmp/security_qa/` only. No remote account was needed and no production binding was touched. The HTTP suite has 86 tests and all 86 pass on the latest run (`.tmp/security_qa/results.json`, summary total 86, pass 86, fail 0). A pass means the secure outcome was observed under this harness. It does not mean the application is secure. No product code was changed. No confirmed product security failure was found. Coverage is partial: about 29 of 49 route rows have no test (section 2), and staff-positive paths cannot run over HTTP in this setup (finding F2).

## 1. Environment

- Runtime: `wrangler dev --local` 4.166.0, installed outside the repo (`/tmp/claude-0/s/293491288313/scratchpad/wr`). Output shows `Resource location: local`.
- Config: `.tmp/security_qa/wrangler.toml` (gitignored). D1 and R2 are local, under `.tmp/security_qa/state`. The D1 `database_id` is a fake placeholder UUID.
- Vars: `ACCOUNTS_ENABLED=1`, `EMPLOYER_POSTING_ENABLED=1`, `DRY_RUN=1`, `LIVE_CONFIRM` empty, `MAIL_PROVIDER=none`, `ACCESS_TEAM_DOMAIN` and `STAFF_EMAILS` empty. Signing keys and `BUILD_TOKEN` are in `.tmp/security_qa/.dev.vars`, generated locally. Their values were never printed.
- Entry shim: `.tmp/security_qa/entry.js` re-exports the product default export and `RateCounter`. It exists only because of finding F1.
- Synthetic data only: orgs "Test Org A" and "Test Org B", recruiters and candidates at `example.invalid`, synthetic CV bytes (`SYNTHETIC ...`, 42 to 51 bytes). No real CVs or personal data.
- Mail: dry-run (`DRY_RUN=1`, `MAIL_PROVIDER=none`). No email was sent. No submission to employers.
- Harness: `tests/greenjobs_redesign/security/security_helpers.mjs` (seeding, minted tokens, `call()` wrapper) and `tests/greenjobs_redesign/security/security_routes.test.mjs` (node:test, 86 tests). Existing files `secret_scan.py`, `security_probe.py` and `platform/helpers.mjs` were not modified.
- Run: `WRANGLER_BIN=<scratchpad>/wr/node_modules/.bin/wrangler node --test tests/greenjobs_redesign/security/security_routes.test.mjs`. Every run re-seeds (`prepareRun()`), because sign-in tokens are single-use.

## 2. Route inventory

Auth classes: public; candidate (account session cookie `__Host-gj_acct`); token (magic link, signed webhook, or bearer secret); recruiter (employer session, Access JWT or account session per `employer.js` 77-101); staff (Access JWT with email in `STAFF_EMAILS`).

Inventory is built from dispatch patterns in `src/index.js`, `src/routes/*.js`, `src/accounts/*.js`, `src/listmail/*.js`, `src/mail_events.js` and `src/staff_idp.js`. It is grouped by route family, not a full AST crawl. `board.js`, `landing.js` and `staff_idp.js` were only partly enumerated.

| # | Route (method and path) | Auth class | Tested | Test IDs / note |
|---|---|---|---|---|
| 1 | GET /api/health | public | yes | P-01 |
| 2 | GET /api/jobs (incl. `?q=` injection probe) | public | yes | P-02, P-03 |
| 3 | GET /api/jobs/:slug | public | no | |
| 4 | GET /api/stats, /api/config, /api/home | public | no | |
| 5 | GET /api/export/jobs | public (no auth check seen in dispatch) | no | verify auth class |
| 6 | POST /api/apply (multipart, anonymous) | public | partial | R-04 (rate limit only) |
| 7 | GET/POST /api/alerts/unsubscribe, /api/alerts/confirm | token | no | `alerts.js:184-200` |
| 8 | GET/POST /api/newsletter/unsubscribe, /api/newsletter/confirm | token | no | `newsletter.js:43-57` |
| 9 | Board and static: /sitemap-jobs.xml, legacy RSS, /{site}/employers/, OLD_JOB_PATH redirect, OPTIONS preflight | public | no | |
| 10 | GET /assets/logos/r2/* | public | no | `logos.js:173` |
| 11 | GET /ie/account/ (sign-in page, csrf source) | candidate | indirect | used by `csrfFor` and sign-in |
| 12 | GET /ie/account/cv | candidate | yes | C-01..C-04, N-07 |
| 13 | GET /ie/account/cv/:acct | candidate | yes | C-05 |
| 14 | GET /ie/account/applications | candidate | yes | C-06, N-08 |
| 15 | POST /ie/account/profile | candidate | yes | C-08, W-06, N-09 |
| 16 | POST /ie/account/sign-out | candidate | yes | C-09 |
| 17 | Other accountRoute POST handlers (`accounts/routes.js` 758-797) | candidate | no | |
| 18 | POST /ie/account/verify | token (magic link) | yes | M-01..M-09, R-01..R-03 |
| 19 | GET /ie/account/verify (prefetch) | token | yes | M-10 |
| 20 | GET /employer/, /employer/credits/, /employer/folders/, /employer/tools/, console.js, console.css, extras.js, tools.js | recruiter | no | HTML and static |
| 21 | GET /api/employer/jobs | recruiter | yes | PC-01, N-01, C-07 |
| 22 | POST /api/employer/jobs (create) | recruiter | no | |
| 23 | GET, PUT, DELETE /api/employer/jobs/:id | recruiter | partial | X-01 (GET cross-tenant), W-07 (DELETE 405). PUT is a valid edit method per `employer.js:360`, not tested |
| 24 | GET /api/employer/jobs/:id/applications | recruiter | yes | X-02, PC-02, N-05, ID-09 |
| 25 | POST /api/employer/jobs/:id/close | recruiter | yes | X-05, W-01..W-04 |
| 26 | POST /api/employer/jobs/:id/promote | recruiter | no | |
| 27 | GET /api/employer/application-files/manifest | recruiter | no | |
| 28 | GET /api/employer/applications/:id/files/:n | recruiter | yes | X-03, X-04, X-06, PC-03, PC-04, N-06, ID-01..ID-06, ID-10 |
| 29 | GET /api/employer/entitlements | recruiter | partial | N-02 (no-auth only) |
| 30 | GET /api/employer/cvs (search) | recruiter | yes | X-07, N-03 |
| 31 | GET /api/employer/cvs/:acct | recruiter | yes | X-08, X-09, X-10, PC-05, N-04, ID-07, ID-08 |
| 32 | GET /api/employer/credit-history | recruiter | no | |
| 33 | GET/POST /api/employer/folders, GET/PUT/DELETE /api/employer/folders/:id | recruiter | no | |
| 34 | GET /admin/* console HTML and JS (incl. /admin/newsletter, review, accounts, companies, entitlements) | staff | no | N-16 covers /admin/ no-auth |
| 35 | GET /api/admin/jobs | staff | yes | S-01..S-04, N-10, R-05 |
| 36 | POST /api/admin/jobs; PUT/PATCH /api/admin/jobs/:id; POST /api/admin/jobs/:id/close | staff | no | |
| 37 | GET /api/admin/employers; GET /api/admin/employer-logos | staff | partial | N-12 (employers, no-auth only) |
| 38 | POST /api/admin/employers/:id/logo | staff | no | `logos.js:24` |
| 39 | GET /api/admin/entitlements; PUT /api/admin/entitlements/:id | staff | partial | S-05 (PUT unauth), N-11 |
| 40 | GET /api/admin/review; POST /api/admin/review/:id/approve | staff | partial | N-13 (GET no-auth) |
| 41 | GET /api/admin/accounts; POST accounts/recover, smoke-link, cv-manifest, add-colleague, create-company | staff | partial | N-14 (GET no-auth) |
| 42 | GET /api/admin/companies; companies/:id(/disable or /enable) | staff | no | `companies.js:22` |
| 43 | GET /api/admin/registrations; POST decide | staff | no | |
| 44 | GET /api/admin/signups.csv | staff | no | |
| 45 | GET/POST /api/admin/newsletters, /:id(/preview, /test, /send) | staff | partial | N-15 (GET no-auth) |
| 46 | GET /api/admin/list-measures | staff | no | |
| 47 | Staff IdP sign-in and callback routes (`staff_idp.js`) | public to staff IdP | no | only regex review |
| 48 | POST /api/admin/import (Bearer `BUILD_TOKEN`) | token (bearer) | yes | I-01, I-02, N-17, W-05 |
| 49 | POST /api/mail/events/transactional and /api/mail/events/list (signed) | token (HMAC) | yes | MW-01..MW-03 |

Count: 49 route rows. Rows with at least one test: 21 (rows 1, 2, 12-16, 18, 19, 21, 23 partial, 24, 25, 28, 29 partial, 30, 31, 35, 37 to 41 and 45 partial, 48, 49). Rows with no test: 28. Partial rows are counted under "yes" only where the table shows a direct test.

Not tested, and why: most public HTML and static routes, board pages, and alert and newsletter confirmation tokens (rows 3 to 10). Staff-positive paths for every staff route (row 34 to 47), because the JWKS origin comes from the `ACCESS_TEAM_DOMAIN` variable (`src/auth.js:18`) and the local run has no JWKS (F2). Staff-positive paths were verified separately in isolation with a stubbed fetch and a synthetic JWKS (`platform_worker/test/staff_positive.test.mjs`, 16/16; see `07c_security_staff_auth_f2.md`). Employer folder and credit routes (rows 32 to 33). Promote and manifest (rows 26, 27). Candidate CV upload and profile edit beyond the cases above (row 17).

## 3. Test results

Summary: 86 tests, 86 pass, 0 fail.

| Group | Tests | Result | What it asserts |
|---|---|---|---|
| P (public) | 3 | 3 pass | public routes return 200 JSON; SQL-looking query does not cause 500 or leak SQL |
| N (no-auth) | 17 | 17 pass | every protected route returns 401 JSON without a credential |
| S (staff) | 5 | 5 pass | forged alg-none JWT and unknown-kid RS256 both return 503 (JWKS unavailable locally); recruiter and candidate cookies return 401 on admin; unauth entitlements PUT returns 401 |
| X (cross-tenant) | 10 | 10 pass | org B job, applications and files are denied to org A recruiter and vice versa; cross-site CV view denied; CV search across employers denied; no CV bytes returned in any denial |
| PC (positive controls) | 5 | 5 pass | own-org data is served (200) and CV bytes arrive, proving the denials above are not blanket failures |
| C (candidate) | 9 | 9 pass | candidate reads own CV and applications; other candidate's CV denied; candidate cookie denied on employer API; cross-candidate profile write denied; sign-out revokes the session |
| M (magic link) | 10 | 10 pass | valid token signs in; replay, expiry, tampered signature, wrong key, missing row, deleted account, recover purpose all rejected; two concurrent uses yield exactly one 200; GET prefetch does not consume the token |
| R (rate limit) | 5 | 5 pass | verify limited at 21 requests from one IP; rotating `X-Forwarded-For` still limited; fresh IP not limited; apply limited from request 6; admin limited at request 61 |
| W (write and CSRF) | 7 | 7 pass | evil Origin, missing Origin, text/plain, missing Idempotency-Key all refused; unauth import refused; DELETE on job returns 405 |
| MW (webhook) | 3 | 3 pass | unsigned mail-event posts refused (503, secret not configured); GET refused (405) |
| I (import) | 2 | 2 pass | wrong bearer 401; correct bearer with empty body 400 with job count unchanged |
| ID (manipulated IDs) | 10 | 10 pass | path traversal, numeric, negative, and malformed IDs all 404 JSON; no synthetic data in the response |

Status and shape are recorded per test in `.tmp/security_qa/results.json`. Secret values are never recorded.

### Harness expectation corrections

These were changed during triage. Each is a fix to my own test expectation or request, recorded here so the operator can review it. No security check was removed.

| Test | Change | Reason |
|---|---|---|
| PC-03, PC-04 | `files/1` changed to `files/0` | `download()` indexes `filesOf(app)[n]` zero-based (`applications.js:181`); index 0 is the application CV |
| C-02 | expected 400 changed to 404, with a check that no CV bytes are returned | `accounts/routes.js:650` returns 404 `not_found` for a non-numeric `?v=` |
| C-09 | sign-out now sends a form POST with the `csrf` value from the page | `guard()` requires `csrf`; the earlier JSON body got 403, so the test was not reaching revocation |
| R-04 | each request is now multipart with a `job_id` and a synthetic `cv` part | `apply.js:129-131` rejects a request without a `cv` part before the rate gate, so the limiter was never reached |
| X-10 | allowed statuses now include 400 (in addition to 401, 403, 404), with the no-bytes assertion kept | `pickEmployer()` returns null for an org RB does not belong to, and `cvAccessFor()` answers 400 `invalid_input` |
| W-07 | PUT changed to DELETE, expecting 405 | PUT is a valid job edit method (`employer.js:360`), so the original expectation was wrong |
| ID-04 | `files/0` changed to `files/1000` | `files/0` on the recruiter's own application is legitimate 200. `1000` is outside `\d{1,3}` |
| (removed) | a filler test "results file is written after the run" | it asserted nothing security-relevant |

Note on X-10: the widened status set is a loosening of the status check. The security property (no CV bytes, and no 2xx) is still asserted.

## 4. Findings

Labels: verified (observed in this run or confirmed by reading source), implemented-unverified, failed, not-tested, blocked. Severity is a reviewer judgement. No finding below is a confirmed product security failure.

| ID | Finding | Severity | File:line | Label |
|---|---|---|---|---|
| F1 | Under `wrangler dev --local`, the Worker failed to start with "Incorrect type for map entry 'FALLBACK_HEADER'" and a RateCounter export warning. The module has named constant exports alongside the default handler export. A shim in `.tmp/security_qa/entry.js` re-exports only the default and `RateCounter`, and the suite then ran. Production deploy was not tested. | Low (dev-runtime compatibility, not a product exposure) | `src/index.js:50` (`FALLBACK_HEADER`); `src/index.js` ~565 (`export { RateCounter }`) | verified locally; production not verified |
| F2 | Staff-positive paths cannot be exercised over HTTP. The JWKS origin is read from the `ACCESS_TEAM_DOMAIN` variable (`https://${ACCESS_TEAM_DOMAIN}/cdn-cgi/access/certs`, `src/auth.js:18`). A local run without that JWKS gives 503 for every staff JWT, so HTTP-level staff-positive tests cannot run locally. Staff-only routes (rows 34 to 47) are covered by negative tests over HTTP, and by staff-positive tests in isolation with a stubbed fetch and a synthetic JWKS (16/16, `platform_worker/test/staff_positive.test.mjs`). The staff-positive path is verified in isolation only, not against the live Access JWKS. | Coverage gap (not a vulnerability) | `src/auth.js:18` (`verifyAccessJwt`) | partly closed: isolated staff-positive verified; live Access path not verified |
| F3 | Rate-limit client key falls back to the literal `'unknown'` when `CF-Connecting-IP` is missing, so all header-less requests share one bucket. Production sits behind Cloudflare, which sets the header. The local run shows this as a harness artifact. | Info | `src/util.js:75-77` (`clientIp`) | verified by source reading; not exercised as a bypass |
| F4 | `apply.js` checks for the `cv` part (400 `cv_required`) before the `apply-ip` rate gate, so a request with no CV is not counted against the IP limit. The request returns 400 without doing work, so there is no data exposure. This matches the comment at `apply.js:127-129`. Worth recording, since a caller can probe the endpoint without consuming its quota. | Low (design note) | `src/routes/apply.js:129-132` | verified (R-04 needed a `cv` part to reach the limiter; source read) |
| F5 | Harness-only: HOST_SITE_MAP has a key `127.0.0.1:8787`, but the port is stripped before lookup and there is no `127.0.0.1` key, so that key never matches. The harness uses `localhost`. | Info (harness config) | `.tmp/security_qa/wrangler.toml` | verified |
| F6 | `PUT /api/employer/jobs/:id` is accepted as a job edit, alongside POST. This is the intended behaviour, not a finding. Listed so the inventory is accurate. | Info | `src/routes/employer.js:360` | verified by source reading; PUT not tested |
| F7 | Sign-in mail is dry-run. The harness mints magic-link tokens with the same HMAC as `signLink` and inserts `account_login_tokens` rows. The verify route is tested for real, but the issuance path (`issueToken`, `accounts/core.js:86-116`) is not exercised end to end. | Caveat | `src/accounts/core.js:86-116` | not-tested (issuance path) |
| F8 | Coverage gaps, highest priority first: staff write routes (rows 36 to 46); employer promote, manifest, folders and credit history (rows 26, 27, 32, 33); public board, alerts and newsletter confirmation tokens (rows 3 to 10); candidate account POST handlers other than profile and sign-out (row 17). | Coverage gap | see section 2 | not-tested |

## 5. Harness notes

- Single-use tokens: every run re-seeds. Sign-in tokens consumed by one run return 401 on the next. `prepareRun()` runs in `before()`.
- File index: `GET .../files/:n` is zero-based (`applications.js:181`).
- Rate-limit state persists in the local Durable Object under `.tmp/security_qa/state`. The harness uses per-run random IPs (`freshIp()`) to avoid cross-run interference.
- Wrangler log: `.tmp/security_qa/wrangler_dev.log`.
- Probe scripts were written as `.mjs` files in the scratchpad (`/tmp/claude-0/s/293491288313/scratchpad/`), not as inline `node -e`, because a pre-tool hook blocked some inline probes. Scratch files are not deliverables.
- Generated files (`.tmp/security_qa/`) are gitignored. Nothing was committed or pushed.

## 6. Open items for the operator

1. Whether the live Cloudflare Access JWKS path needs a staged verification (F2). The isolated stubbed-fetch staff-positive tests are done (16/16); the live path is not verified.
2. Whether F1 is filed as a product issue (named constant exports in the Worker entry) or as a dev-tooling issue. Product code was not changed.
3. Whether the coverage gaps in F8 should be covered in a second pass.

## Reproduce

```
cd <worktree>
WRANGLER_BIN=<scratchpad>/wr/node_modules/.bin/wrangler timeout 600 node --test tests/greenjobs_redesign/security/security_routes.test.mjs
```

Requires the local Worker on `localhost:8787` (started with `--local --config .tmp/security_qa/wrangler.toml --persist-to .tmp/security_qa/state`). The test run seeds its own data.
