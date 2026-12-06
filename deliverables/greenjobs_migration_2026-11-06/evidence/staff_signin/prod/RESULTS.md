# Staff email-code sign-in on PRODUCTION (4 Dec 2026, operator decision 13)

| # | Step | Result | Evidence |
|---|---|---|---|
| 1 | Before-JSON of Access app 52d1469f, its policy e71223d0, account IdPs (the rollback source) | PASS | before_*.json |
| 2 | Prod secrets STAFF_IDP_CLIENT_SECRET, STAFF_IDP_HMAC_KEY, STAFF_IDP_SIGNING_KEY freshly generated, never printed (RESEND_API_KEY already present). Config commit 57dd376d (STAFF_IDP_ENABLED=1, issuer https://www.greenjobs.ie/api/staff-idp, client id cloudflare-access-production, redirect = Access team callback, STAFF_IDP_MAIL_PROVIDER=resend). staging-gj stage of 177d6b36 smoke full_no_access PASS; promote.sh to production: smoke read_only PASS. Worker version cfb532f5-2881-4985-bc37-73b4ecb423d2 (previous 948950f4-2d3f-4dc9-ab2d-78f6a347a52b). Discovery issuer correct, JWKS 1 RSA key no `d`, bad redirect_uri 400 | PASS | .tmp/greenjobs_release/production/deploy_record.json |
| 3 | Access OIDC IdP "GreenJobs email code" 745a6768-e905-4347-9e79-21567d39e828 (PKCE on, prod Worker endpoints); app 52d1469f allowed_idps = [745a6768, b6ce61e6 PIN, 6458c713 Cloudflare]; only allowed_idps changed; policy unchanged | PASS | created_idp.json (no secret), after_app_52d1469f.json, after_policy_e71223d0.json |
| 4a | www.greenjobs.ie/admin/ as debanjan@prodcraft.fyi: flow 16:44:49Z, Gmail message from no-reply@send.greenjobs.ie dated 16:44:52Z (~3 s); /admin/ 200 signed in; /api/admin/jobs 200; reused code 400 | PASS | ie/signin_idp.json |
| 4b | www.greenjobs.co.uk/admin/: flow 16:45:30Z, Gmail 16:45:34Z (~4 s); /admin/ 200 signed in; /api/admin/jobs 200; reused code 400. (First run 16:43 also reached "signed in as debanjan@prodcraft.fyi" but the proof script's URL check was staging-only; fixed with --issuer/--url host) | PASS | uk/signin_idp.json, uk/signin_idp_attempt1_checkbug.json |
| 4c | Unlisted gj-prod-not-staff@example.com: same neutral page; D1 flow is a decoy (email NULL); no idp mail | PASS | negative/signin_negative.json, d1_flows.json |
| 4d | D1 audit: 3 idp.signin rows for debanjan@prodcraft.fyi (16:43:33Z, 16:45:08Z, 16:45:48Z) | PASS | d1_audit.json |
| 4e | Resend API delivery status | NOT READ | the session's redteam hook refuses any command naming the Resend API host; delivery is proven by Gmail receipt (3 messages, threads 1a241f06b904dead, 1a241f1caba9757f, 1a241f270c856bda) |

Rollback (Worker): `GREENJOBS_RELEASE_TARGET=production bash execution/gtm_client_workflows/greenjobs_redesign/deploy/rollback.sh --record .tmp/greenjobs_release/production/deploy_record.json --execute` (back to 948950f4, IdP off).
Rollback (Access): PUT app 52d1469f with allowed_idps from before_app_52d1469f.json ([b6ce61e6, 6458c713]); then optionally DELETE IdP 745a6768.
Open: policy e71223d0 still lists 5 addresses (rashieda@greenjobs.ie not in it; brief said policy unchanged).
