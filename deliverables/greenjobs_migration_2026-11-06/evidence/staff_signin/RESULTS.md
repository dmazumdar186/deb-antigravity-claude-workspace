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
