# Incident report: sign-in returns HTTP 405 on UK/IE production (P0, 14 Dec 2026)

Status: fix and containment are on branch `claude/gj-signin-405-1214`. Nothing is deployed, and production is unchanged.
Release gate work is on the stacked branch `claude/gj-release-gate-signin-1214`.

## 1. What a user sees
1. A user opens the sign-in page of their own edition and clicks the country switch.
2. The switch sends them to the other country's path on the same domain.
3. That page shows a sign-in form that looks correct.
4. Submitting the form returns "This page isn't working ... HTTP ERROR 405".

## 2. Established chain
Read-only probes ran on 14 Dec at 07:58Z against both domains. The raw headers and bodies are kept in the session evidence folder.

| Step | Request | Response | Served by |
|---|---|---|---|
| 1 | GET https://www.greenjobs.ie/ie/account/ | 200, `no-store`, 19,440 bytes | Worker `greenjobs-platform` (account route) |
| 2 | Form on that page | `<form method="post" action="/ie/account/sign-in">` | Worker |
| 2a | Country switch on that page | `<a href="https://www.greenjobs.ie/uk/index.html" data-edswitch="uk">`: the IE host, not www.greenjobs.co.uk | Worker (`shellCtx` without edition origins) |
| 3 | GET https://www.greenjobs.ie/uk/index.html | 308 to `/uk/`. Likewise `/uk/account/index.html` 308s to `/uk/account/` | Cloudflare Pages |
| 4 | GET https://www.greenjobs.ie/uk/account/ | 200, `public, max-age=0, must-revalidate`, `cf-cache-status: DYNAMIC`. Stale static copy of the UK sign-in page with `<form method="post" action="sign-in">` | Cloudflare Pages (no Worker route matches `www.greenjobs.ie/uk/*`) |
| 5 | POST https://www.greenjobs.ie/uk/account/sign-in (the same for `verify`, `register`, `register-company`) | **405, content-length 0** | Cloudflare Pages (static hosting refuses POST) |
| control | POST https://www.greenjobs.ie/ie/account/sign-in (empty) | 403, the CSRF refusal: the route works | Worker |

www.greenjobs.co.uk mirrors the table exactly: the `/uk/account/` switch points to `https://www.greenjobs.co.uk/ie/index.html`, and POSTs under `/ie/account/*` on that host return 405.
Both domains were checked independently.

**Root cause (two defects that combine):**
1. The Worker-rendered pages (account, form result, applications) built the country switch and cross-edition links without the other edition's canonical origin. The link therefore stayed on the current host.
2. The production routes did not send `www.greenjobs.ie/uk/*` or `www.greenjobs.co.uk/ie/*` to the Worker. Pages served the stale copy of the other edition that is left in the Pages build, and Pages answers any POST with 405.

## 3. Impact
1. **Who is affected:** anyone who clicks the country switch, or a cross-edition link, from a Worker-rendered page and then submits a form there.
   Sign-in from the correct host, `/ie/account/` on .ie or `/uk/account/` on .co.uk, works. D1 shows sign-in links issued and sessions created on the correct hosts every day from 4 to 13 Dec.
2. **How many users: not established.** The 405s are served by Pages, so they never reach the Worker or D1. Workers observability returned error 10104, and the token has no permission for zone analytics. No count is claimed.
3. **Start time: not established.** The broken links and the stale Pages copies date from earlier releases. This report does not give a date for when the problem started.
4. **Disclosure:** the sign-in links in D1 at 14 Dec 07:51Z for `qa-405-probe@example.invalid` are our own probes. No real address was used and no real email was sent.

## 4. Fix (immediate, commit 83aaf77)
1. `src/accounts/routes.js`, `src/formpage.js` and `src/routes/applications.js` now pass `edOrigins` (from `boardOrigin(env, 'ie' | 'uk')`). The switch and cross-edition job links point to the other edition's own domain.
2. Test `tests/greenjobs_redesign/platform/signin_405_switch.test.mjs` (4 tests):
   1. Before the fix: 1 pass, 3 fail.
   2. After the fix: 4 pass, 0 fail.

## 5. Containment (commit 14c3cb6)
1. `wrangler.toml [env.production]` adds two routes: `www.greenjobs.ie/uk/*` and `www.greenjobs.co.uk/ie/*`.
2. `src/index.js wrongEditionRedirect` runs after the existing apex-to-www redirect:
   1. GET or HEAD: 301 to the same path on the other edition's host.
   2. Any other method: 303 to that edition's account page (for account form paths) or its home page.
   3. Effect: an old tab, a cached page or a bookmark can no longer reach the stale Pages copy on www, and a stale form never re-posts or sends mail.
3. Test `wrong_edition_redirect.test.mjs` (6 tests):
   1. Before the fix: 2 pass, 4 fail.
   2. After the fix: 6 pass, 0 fail.
4. Combined targeted run (this test, signin_405_switch, routes, live_stamp, worker): 50 pass, 0 fail.
5. Full pack on commit d822f51: node 801 pass, 1 fail. The failure was `eye_review_r3.test.mjs` R3-2: the redirect also fired on the staging workers.dev host, which must keep its own 301 to its edition's board. The targeted run in item 4 did not include that test.
6. Narrowing (follow-up commit): `wrongEditionRedirect` now acts only on a board host (`isBoardHost`: www.greenjobs.ie, www.greenjobs.co.uk and the staging Pages hosts). Re-run: node 802 pass, 0 fail; pytest 306 pass, 1 fail (`test_release_first_deploy.py`, unroute count 68 vs 66, which is the 2 new production routes).
7. Route count updated to 68 = 66 + 2 in that test; every other assertion is unchanged.
8. Final run on the follow-up commit (14 Dec, session worktree): `run_tests.sh` ALL GREEN, exit 0; vitest 255 of 255, exit 0.

### Cases covered by the tests (Worker harness, offline)
| Requirement | Test |
|---|---|
| Switch IE to UK, and UK to IE | signin_405_switch: the switch href is on the other domain, in both directions |
| Sign-in page renders, form submits to the actual Worker route | wrong_edition_redirect: the own edition's page is 200 with a POST sign-in form. The existing account tests cover the POST route. |
| Direct navigation to the wrong edition's path | 301 to the other host, 7 paths × GET and HEAD × both hosts |
| Redirects | The apex makes 2 hops (301 to www, then 301 to the other host); POST makes 308, then 303 |
| Stale assets or cached HTML posting to the wrong host | POST to sign-in, verify, register or register-company gives 303 to the right account page and never 405. No mail is sent. |
| No site shows the other country's sign-in page | The own page contains no `/<other>/account/sign-in` form. The other edition's path never renders on the wrong host. |
| No loop or overreach | No redirect without a canonical origin or when the target is the same host. `/ukraine/`, the own edition and the API are untouched. |

## 6. Why release controls failed (control: gap)
1. `golive_audit_2026_12_01.test.mjs:246-263` checks the switch on `/{ed}/jobs/` only. It never checks the Worker-rendered account, form result or applications pages.
2. `routes.test.mjs` has no check that every link a page emits resolves to a Worker route, and no check that every POST form action is routed.
3. The accounts and UX tests run without CANONICAL_ORIGIN, so the fallback to the same host never fails.
4. The journey harness has no canonical origin, and journey_03 never clicks the switch.
5. Smoke and monitoring:
   1. `smoke.py:586-590` checks account sign-in on staging only.
   2. The production smoke hits the apex domains, not www, and sends GETs only.
   3. `browser_smoke.mjs:94-113` never follows `data-edswitch`.
   4. Uptime and the monitor are GET-only.
6. The test matrix:
   1. Case J6-UX-001 checks the switch label, not its target.
   2. Case J6-SANITY-001 is NOT_AUTOMATED.
   3. Case J6-REGR-001 has never run in CI.
   4. TEST_CASES.md:9, test_eye_review_r3.py and smoke/test_release.py:1012-1050 cover only the static switch.
   5. ACCEPTANCE_CHECKLIST.md:29-30 has no account-page row.
7. Staging serves both editions from one host, so the switch staying on the same host is correct there. The defect exists only on the two production domains, and no check runs there.

## 7. Same pattern in other journeys
| Journey | Status |
|---|---|
| Registration (candidate and company) | Same cause, fixed by 83aaf77 and contained by 14c3cb6 |
| Candidate applications (the result page and the applications switch) | Same cause, fixed |
| Employer sign-in and the employer "refused" page | Same cause, fixed |
| CV upload and download pages | Same cause, fixed (switch and links) |
| Cross-edition job links on dashboards | Same cause, fixed |
| Country switch on the static board pages | Not affected (already uses the canonical origin) |
| Staff sign-in | Not affected (staff host, IdP route) |
| Admin staff-recover links (`admin.js:113/208`) | Minor: the edition is taken from the admin host. Not changed (out of scope), logged as an idea |

## 8. Prevention (separate branch `claude/gj-release-gate-signin-1214`)
1. Live critical-journey checks run on both www domains:
   1. The account page form action resolves to this host's own route.
   2. The switch points to the other domain.
   3. Empty POSTs to each account form (with no address, or `@example.invalid`, refused by CSRF before any mail) never return 404, 405 or 5xx.
   4. The wrong-edition path 301s or 303s to the other host.
2. The browser journey clicks the switch on both domains.
3. The promote workflow runs these checks after the existing smoke test, and a failure triggers the existing automatic rollback. No existing step, approval or rollback condition is removed or weakened.
4. Offline tests show the gate rejects a deliberately broken sign-in route (405), a switch pointing at the wrong host, and a stale static page.
Results are recorded in MASTER_OPEN_ITEMS.

## 9. Remaining risks
1. The stale copies of the other edition remain in the Pages build. Once the new routes are live they cannot be reached on www, but the Pages project's own pages.dev host has not been checked.
2. Today's production fails the new live checks until the fix is deployed, by design. The gate must not be loosened to pass.
3. The `shellCtx` fallback to the same host is still the default when origins are missing. New pages that forget `edOrigins` would repeat the defect, though the new routes tests and live checks would catch it.
4. The number of users affected cannot be measured with the current token permissions.

## 10. Production release blockers (exact)
1. The operator's explicit approval to deploy the Worker and the route change (wrangler routes are part of the deploy).
2. GitHub Actions billing is blocked, so CI cannot run.
3. Production environment and release approvals.
4. `GREENJOBS_PROD_BUILD_TOKEN` and the Cloudflare-token issue in the promote workflow (a separate blocker, already documented).
5. A deploy from a committed, clean worktree after the branch is merged. Merging needs the operator.

## 11. Continuity
1. **Backup 1:** the current production Worker version e8e2b26b stays in Cloudflare's version history for instant rollback.
2. **Backup 2:** the pre-fix main commit 14c5e73 in git (GitHub), so the previous Worker and routes can be rebuilt and redeployed from source.
3. **Workaround 1:** users sign in from their own edition's address (www.greenjobs.ie/ie/account/, www.greenjobs.co.uk/uk/account/). This works on production now (control row in section 2).
4. **Workaround 2:** the apex address (greenjobs.ie/ie/account/) 301s to the correct www sign-in page (checked live 14 Dec). The static board's own switch already points to the other domain (checked live on /ie/jobs/).
5. **Fallback 1:** if the redirect misbehaves, roll back to e8e2b26b. Users are back on today's state, where sign-in from the correct host works.
6. **Fallback 2:** remove the two new route patterns, so Pages serves those paths as it does today. This is a separate failure domain from the Worker code.
