# Staging verification of Release A candidate c7dc2403 (17 Dec 2026)

Scope: the 17 Dec operator approval (sign-in 405 fix plus A6 typography in one candidate; candidate preparation and staging verification only). No production request, deploy, routing change, email or secret handling happened.

Evidence classes used below: **CUR** = current execution against deployed c7dc2403 on staging, 17 Dec; **OFF** = current offline execution against the candidate commits; **SRC** = source reading only; **HIST** = earlier execution on a different candidate; **N/V** = not verified.

## 1. Identities

| Item | SHA |
|---|---|
| Production baseline | 78e6043442f9cbf7f1006c4da947539b3171d960 |
| Previous candidate | e1dedc33a18ce14dab0d729b308dfe1377094fd9 |
| Final candidate (release-branch tip, merge of PR #89; tree = 48666255) | c7dc24036881aaf09e2dd50b17e4233006941054 |
| Candidate commits | S1 456891bb (sign-in 405 fix + 2 www routes), S2 2435e0c7 (wrong-edition redirect drops `?t=`), T 48666255 (A6 typography) |
| Trusted tooling (main) | e15aa5360df469d8ef71fd2aa19d5797ad230c0e |
| Staging run | 50099600852 (greenjobs-cd-staging) |

## 2. Changed-file inventory, e1dedc33 to c7dc2403 (10 files, +290 / -10)

| File | Commit | Why |
|---|---|---|
| `platform_worker/src/index.js` (+33) | S1, S2 | `wrongEditionRedirect`: sends a request for the other edition's path to that edition's board; token URLs get 302 `no-store` without the token |
| `platform_worker/wrangler.toml` (+6) | S1 | 2 routes: `www.greenjobs.ie/uk/*`, `www.greenjobs.co.uk/ie/*`, so the Worker sees those paths on production |
| `platform_worker/src/accounts/routes.js` | S1 | sign-in/register forms post to the current edition (the 405 cause) |
| `platform_worker/src/formpage.js` | S1 | same, shared form page |
| `platform_worker/src/routes/applications.js` | S1 | application-history links use the current edition prefix |
| `src/css/styles.css` | T | A6 small-text sizes onto the 3 recorded sizes |
| `tests/platform/signin_405_switch.test.mjs` | S1 | regression test, RED on e1dedc33 (2/10), GREEN on S1 (10/10) |
| `tests/platform/wrong_edition_redirect.test.mjs` | S1 | redirect status, host and path matrix |
| `tests/platform/wrong_edition_token.test.mjs` | S2 | token dropped, `no-store`, `no-referrer` (12/12) |
| `tests/smoke/test_release_first_deploy.py` | S1 | first-deploy path with the 2 new routes |

No migration, no gate file and no acceptance test is changed. Baseline-to-candidate (78e6043 to c7dc2403) = the e1dedc33 range already recorded (44 commits, 66 files) plus these 10 files.

## 3. Run 50099600852 (CUR)

| Step | Result |
|---|---|
| authorize | success |
| trusted-ci | success |
| deploy-staging | success (`deployed`, partial False, rolled_back False) |
| full smoke | PASS, recorded for c7dc2403. Includes `browser_account_signin[ie]` and `[uk]` (POST sign-in 303, Referrer-Policy same-origin), account_sign_in_link 201, account_sign_in 200, account_page signed_in=True, save_job, cv_upload, apply_stored_cv (delivery `dry_run`), sign_out |
| matrix + gate (step 20) | FAIL: rows 186, executed 23, PASS 13, FAIL 10, BLOCKED 54, NOT_AUTOMATED 109 |
| gate, 97 cases | PASS 35, COVERED_BY_TEST 28, FAIL 25, PROTECTED_NOT_VERIFIED 3, SCHEDULED_POST_DEPLOY 1, trend 5 |

Smoke sign-in is same-country and DRY_RUN; it is not real-inbox proof and not cross-country proof.

## 4. The 25 failing gate cases, one by one (CUR, run 50099600852)

Delta against run 50059881117 on e1dedc33: same 25 IDs, 0 closed, 0 new. The 10 candidate files contain 0 of the cause files below.

| # | Case | Gate status | Cause | Changed by this candidate? |
|---|---|---|---|---|
| 1 | J1-SIGNIN-007 | FAIL (ie, uk) | staff sign-out leg needs a staff Access identity on staging; anonymous half passed | no |
| 2 | J1-SIGNIN-012 | FAIL (ie, uk) | an Access JWT for a non-staff address cannot be minted | no |
| 3 | J1-ACCOUNTS-007 | FAIL (ie, uk) | review queue as staff: staff identity | no |
| 4 | J1-PERM-001 | FAIL (ie, uk) | every admin tab: staff identity | no |
| 5 | J1-COMPANY-004 | NOT-BUILT | feature not built | no |
| 6 | J1-ACCOUNTS-003 | NOT-BUILT | feature not built | no |
| 7 | J1-ACCOUNTS-004 | NOT-BUILT | feature not built | no |
| 8 | J1-ACCOUNTS-005 | NOT-BUILT | feature not built | no |
| 9 | J1-ACCOUNTS-006 | NOT-BUILT | feature not built | no |
| 10 | J1-POST-003 | BLOCKED | employer_console tests changed in 78e6043..e1dedc33, so COVERED_BY_TEST is void | no |
| 11 | J1-POST-004 | BLOCKED | same | no |
| 12 | J2-JOBS-001 | BLOCKED | same | no |
| 13 | J2-JOBS-002 | BLOCKED | same | no |
| 14 | J4-ONBOARD-002 | BLOCKED | same | no |
| 15 | J4-NEG-004 | BLOCKED | same | no |
| 16 | J1-COMPANY-001 | NOT_AUTOMATED | mail tests changed (delivery_alert_label_h20); real-inbox path blocked | no |
| 17 | J3-ALERTS-001 | NOT_AUTOMATED | same | no |
| 18 | J4-ONBOARD-001 | NOT_AUTOMATED | same | no |
| 19 | J3-ALERTS-003 | BLOCKED | same | no |
| 20 | J6-EMAIL-002 | BLOCKED | same | no |
| 21 | J6-EMAIL-001 | NOT_AUTOMATED | same | no |
| 22 | J3-ALERTS-002 | NOT_AUTOMATED | apply tests changed (application_email_ticket176) | no |
| 23 | J5-REGISTER-002 | BLOCKED | same | no |
| 24 | J3-SEARCH-003 | BLOCKED | rendering_sanitisation tests changed (sanitise.test.mjs) | no |
| 25 | J5-NEG-005 | BLOCKED | same | no |

J1-SIGNIN-011 passed on ie and uk. No case was deleted, weakened, reclassified or waived.

## 5. Routing on deployed staging (CUR, unauthenticated, no sends, 17 Dec)

Staging Pages `_routes.json` includes exactly the production-routed paths (`release.py` lines 527-562, 1795-1810), so pages.dev emulates the 2 new zone routes. This is Pages routing, not Cloudflare zone-route execution.

| Host | Request (both directions: `/uk/…` on IE, `/ie/…` on UK) | Result |
|---|---|---|
| pages.dev | GET `account/`, `account`, `account/sign-in`, `jobs/`, `jobs`, `guides/`, bare `/uk`, `/uk/`, `jobs/?q=solar`, `api/jobs` | 301 to other board, same path, query kept; `cache-control: public, max-age=3600`; `referrer-policy: strict-origin-when-cross-origin` |
| pages.dev | GET `account/verify?t=abc123`, `account/?t=abc123` | 302 to `/<ed>/account/`, token dropped; `no-store`; `no-referrer` |
| pages.dev | HEAD `account/` | 301 |
| pages.dev | POST `account/sign-in`, `account/register` | 303 to `/<ed>/account/`, `no-store` (no 405) |
| pages.dev, same country | `/ie/account/`, `/uk/account/`, `/ie/jobs/`, `/uk/jobs/` | 200 (unchanged) |
| pages.dev, same country | GET `/<ed>/account/sign-in` | 404 (POST-only endpoint); a wrong-edition GET of sign-in therefore ends in 404 |
| workers.dev (2 staging hosts) | `/uk/account/`, `/uk/account/verify?t=abc`, `/ie/jobs/` | 301 to board host, `public, max-age=300`, **keeps `?t=`** (pre-existing R3-2 path; production has `workers_dev = false`, wrangler.toml line 584) |

Trailing-slash and bare paths both matched on pages.dev. Legacy-domain redirects and apex hosts were not probed on staging (no staging equivalent).

## 6. A6 typography on deployed staging (CUR, Chromium computed styles)

Matrix: IE and UK, 1440 and 390 px, light and dark (16 states per page).

| Page | Measured (rem) | Off-size left | Classification |
|---|---|---|---|
| `/<ed>/jobs/` | inline hints 0.85; `.count small` 0.90; `.check small` 0.85; nav 0.95; buttons 0.98 / 0.90 | `.kbd` 0.72 (1440); body 1.01 (390) | `.kbd` exempt (keyboard hint); 1.01 = `--body` clamp, intentional |
| `/<ed>/` | `.sect .n small` 0.85 in all states | `.search .field label` 0.72; hero eyebrow 1.10; body 1.01 (390) | exempt; intentional; intentional |

Light and dark are identical. No horizontal overflow in any state. Every remaining off-size matches the classification table in `candidate_a2_construction.md` §7. Not measured on deployed staging: open search-suggestion state (offline only), job detail and ask pages, an accessibility (axe) run, clipping checks beyond overflow.

## 7. Recovery (SRC; not executed)

1. `release.py rollback` (line 2462) restores the recorded previous Worker version(s) and Pages deployments and checks the domain. It does not touch Cloudflare routes. It defaults to `--env production` and is a production-mutating command.
2. On a first deploy of the 2 routes it reports `rollback_impossible` and points to `release.py unroute`, which takes the Worker routes off both zones.
3. After a production Worker rollback to 78e6043, the 2 routes would still send `/uk/*` (IE) and `/ie/*` (UK) to the 78e6043 Worker. Its behaviour on those paths is N/V. A deterministic return to baseline routing needs the 2 routes removed: a production routing change that needs operator authorisation.
4. No supported staging rollback / roll-forward workflow exists (`greenjobs_cd_staging.yml` and the nightly have none; only `greenjobs_promote.yml` has automatic production rollback). The staging drill was NOT executed.
5. Cached 301s (inference): `max-age=3600` 301s point to a valid page on the baseline too; worst case a browser keeps the redirect for 1 h after rollback. Worker responses are not edge-cached without the Cache API.
6. LKG: production `lkg.json` holds `sha: null`, `release_id: "bootstrap"` (earlier read-only evidence, not re-read today). No supported command registers 78e6043.
7. The split-format backup restore proof stays separate and open (register K.29).

## 8. Sign-in verification matrix (newest directive §2)

| Requirement | UK to IE | IE to UK | Class |
|---|---|---|---|
| Anonymous account navigation | 301 / 303, no 405 | same | CUR |
| Real-inbox sign-in and verification | N/V | N/V | real-inbox path BLOCKED |
| Registration and company registration (POST) | 303 to correct edition | same | CUR (status only; whether a write occurs N/V) |
| Signed-in account navigation | N/V | N/V | needs a session |
| Saved jobs, application-history links | N/V live | N/V live | SRC (`applications.js` prefix change) |
| Same-country authentication | PASS (smoke, DRY_RUN) | PASS | CUR |
| Expired / invalid / consumed tokens | token dropped on wrong edition | same | CUR (redirect); validation path N/V live |
| Session and cookie isolation | N/V | N/V | not examined this stretch |
| CSRF | N/V | N/V | not examined this stretch |
| Stale cross-country form submissions | 303 | same | CUR (status only; writes N/V) |
| No unintended emails, duplicate submissions, DB writes | N/V | N/V | DRY_RUN stays on; writes not audited |

RED: offline `signin_405_switch.test.mjs` on e1dedc33 2/10, two-way probe 8 FAIL (OFF). GREEN: 10/10 and 8 PASS on the candidate (OFF), plus the CUR rows above. An HTTP status other than 405 is not counted as proof of authentication.

## 9. Residual risks (none counted as PASS)

1. Zone routes not executed before production: staging uses Pages `_routes.json` emulation.
2. 78e6043 Worker behaviour on the 2 routes after a Worker-only rollback: unverified.
3. Deterministic rollback needs the 2 routes removed (production routing change, operator-authorised).
4. 301s are `public, max-age=3600` and keep non-token query strings (for example `?q=`); token URLs are handled by the 302 `no-store` branch.
5. workers.dev R3-2 301 keeps `?t=` (staging only; production `workers_dev = false`).
6. Pre-existing apex to www 301 keeps `?t=` and is cacheable 1 h (defect record in register L.4).
7. Wrong-edition GET of `account/sign-in` ends in 404.
8. Real-inbox sign-in, signed-in cross-country navigation, session isolation, CSRF and write audit not verified live.
9. No staging rollback / roll-forward drill.
