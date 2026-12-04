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
