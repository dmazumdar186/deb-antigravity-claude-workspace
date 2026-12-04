# Staff sign-in fallback on staging: results (4 Dec 2026)

| # | Case | Result | Evidence |
|---|---|---|---|
| 1 | Prod app 52d1469f allowed_idps pinned to [One-time PIN b6ce61e6, Cloudflare 6458c713]; login page unchanged | PASS | before_52d1469f.json, after_52d1469f.json, prod_login_before.html, prod_login_after.html, step1_prod_pin.md |
| 2 | staging-gj secrets STAFF_IDP_CLIENT_SECRET, STAFF_IDP_HMAC_KEY, STAFF_IDP_SIGNING_KEY (fresh), RESEND_API_KEY set (names only listed) | PASS | `wrangler secret list --env staging-gj` shows all 4 plus the 3 existing |
| 3 | Migration 0015_staff_idp.sql on staging D1 greenjobs-staging (0fdfac64): was pending (D1 already had B5.5's differently named `0015_clicks_job_extras_attachments.sql`; no table clash), applied; staff_idp_flows + 2 indexes exist | PASS | wrangler d1 migrations list/apply output (this run) |
| 4 | Deploy staging-gj from main checkout (stage.sh --execute), smoke full_no_access PASS; OIDC discovery 200 with correct issuer, JWKS 1 RSA key without `d`, bad redirect_uri 400 no redirect, anon /admin/ 302 to Access | PASS | step4_stage_smoke.log, step4_idp_smoke.txt |
| 5 | Create Access OIDC IdP "GreenJobs email code" | FAIL (blocked) | POST /access/identity_providers with CLOUDFLARE_API_TOKEN: `1010 auth.forbidden` (token lacks Access: Identity Providers edit). Nothing created; staging app e41ed8c2 and policy fa4c9b9f NOT changed (before_e41ed8c2.json, before_fa4c9b9f.json, before_identity_providers.json are the current state) |
| 6 | Google route: no Google IdP in Access, no Google OAuth client in env | OPERATOR ASK | qa/STAFF_SIGNIN_FALLBACK.md §9 |
| 7 | Real sign-in debanjan@prodcraft.fyi; negatives (unlisted address, reused code) | NOT RUN | blocked by case 5 |

Prod Access app 52d1469f after this run lists only its 2 IdPs (after_52d1469f.json).

Production note (coordinator, 4 Dec): rashieda.ely@greenjobs.ie wrote at 10:48 that she signed in this morning and
edited the RSSB job: production evidence that the Cloudflare One-time PIN route reached her.

Retry of case 5 with GREENJOBS_CF_TOKEN_B (relayed operator authorisation): refused again by the session's permission
classifier before any request was sent; still nothing created. Needs a permission rule for that token in this
session, or the Access edit scope on CLOUDFLARE_API_TOKEN.

## Step 7 run (4 Dec, 11:20 UTC), after the coordinator created IdP fefccece and set e41ed8c2 / fa4c9b9f

| # | Case | Result | Evidence |
|---|---|---|---|
| 7a | debanjan@prodcraft.fyi via "GreenJobs email code" | **FAIL (P0)** | signin_idp.json, idp_err.png: Access login page -> OIDC button -> back at `misty-sea-a24f.cloudflareaccess.com/cdn-cgi/access/callback?error=invalid_request` ("Failed to get your identity"). No code sent. |
| 7a-cause | Access sends `state` of 1,385 chars (plus `scope=openid email profile`, extra `domain=`); `STATE_RE` in `staff_idp.js` capped state at 512, so `/authorize` redirects every Access request back with invalid_request | ROOT CAUSE | authorize URL parsed from the live Access login page |
| 7a-fix | `STATE_RE` cap 512 -> 4096 + test pinning an Access-sized state with `profile` scope (staff_idp tests 24/24 pass) | COMMITTED, NOT DEPLOYED | branch greenjobs/staff-signin-fallback `cf8ec928`; needs a staging deploy, then re-run 7a/7b/7c |
| 7b | Unlisted address gets the neutral page, no Resend send | NOT RUN | blocked by 7a (same /authorize path) |
| 7c | Reused code refused | NOT RUN | blocked by 7a |
| 7d | Same sign-in via One-time PIN (comparison) | PASS | signin_pin.json: code requested 11:21:05Z; Cloudflare email (noreply@notify.cloudflare.com, Gmail thread 1a240c96042ec9b3) dated 11:21:04Z, i.e. within seconds; code entered; `/admin/` HTTP 200 "signed in as debanjan@prodcraft.fyi"; `/api/admin/jobs` 200 with the session |
| 7e | Resend id/status for the IdP code | NOT RUN | no IdP send happened (7a) |

Production note: rashieda.ely@greenjobs.ie wrote at 10:48 on 4 Dec that she signed in this morning and edited the RSSB
job: production evidence that the Cloudflare One-time PIN route reached her.
Proof tool: `ops/staff_signin_proof.mjs` (committed `63d4e773`; modes idp | pin | negative).

## Run 2 (4 Dec, 11:54-12:01 UTC), staging-gj, cv-storage-fix with staff-signin-fallback merged

Deployed `e05de1d9` (smoke full_no_access PASS). Code mail only to debanjan@prodcraft.fyi; codes read from Gmail (read-only).

| # | Case | Result | Evidence |
|---|---|---|---|
| 7a-1 | After cf8ec928 (state 4096, deployed bbc89d3d): Access sends the 1,385-char state; IdP form and code page reached; code sent (Resend `01a240e7-d21c-7d44-bc6c-268f4460e5df`, delivered 11:54:24Z) and received in Gmail; code accepted; Access redeemed it at /token (D1 flow `redeemed`) | PARTIAL | run2/signin_idp_attempt1.json, attempt2.json |
| 7a-cause | The browser stopped on the last redirect (net::ERR_ABORTED): `/verify` answered 302, and CSP `form-action` on the code form applies to every redirect of that POST, so Access's redirect to `greenjobs-gj-stg-ie.pages.dev` was blocked | ROOT CAUSE 2 | navigations in run2/signin_idp.json |
| 7a-fix | `/verify` now answers a 200 page that moves on by meta refresh (fresh navigation, outside form-action); tests 24/24; platform suite 520/520 | COMMITTED + DEPLOYED | `e05de1d9` |
| 7a | debanjan@prodcraft.fyi via "GreenJobs email code": code requested 12:00:09.953Z, Resend `01a240ed-18bd-74fd-92f8-aff647644aea` created 12:00:10.102Z, last_event `delivered`; Gmail thread 1a240ed2a4cbe7f5 from no-reply@send.greenjobs.ie; chain 200 /verify -> 302 Access callback -> 302 /cdn-cgi/access/authorized (uk, ie) -> 200 `/admin/`; `/api/admin/jobs` 200; `/admin/` 200 with the session | **PASS** | run2/signin_idp.json, run2/resend_debanjan.json |
| 7b | Unlisted gj-stg-not-staff@example.com: the same neutral "If this address is on the GreenJobs staff list..." page; Resend has no mail to it; D1 holds only a decoy flow with email NULL | **PASS** | run2/signin_negative.json, run2/resend_unlisted.json (`[]`) |
| 7c | The used code (149169) posted again to /verify: HTTP 400 "Sign-in did not work", no redirect | **PASS** | run2/signin_idp.json `reuse_code` |
| 7d | Operator saw the run-2 code mail arrive in the real inbox ("Your GreenJobs staff sign-in code is 134610", pasted to the coordinator 4 Dec ~11:55; that code was already used from Gmail at 11:54) | NOTED | coordinator relay |

DRY_RUN=1 on staging did not block the codes: STAFF_IDP_MAIL_PROVIDER=resend is the separate switch, and member mail stayed off.
