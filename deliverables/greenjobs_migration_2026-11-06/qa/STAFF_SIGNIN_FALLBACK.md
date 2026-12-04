# Staff sign-in fallback: "GreenJobs email code" (staging runbook, 4 Dec 2026)

Branch `greenjobs/staff-signin-fallback` (from B5.4.1 `d1afccf6`). Nothing here has been deployed or applied. Every
Cloudflare Access change below is a proposal; production steps wait for the operator's word.

## 1. What it is

1. Cloudflare Access stays the gate in front of `/admin` and `/api/admin`. The Worker adds a small OpenID Connect
   identity provider (`platform_worker/src/staff_idp.js`) that Access lists as a second login method next to its
   One-time PIN. The staff member picks "GreenJobs email code", types their address, and gets a 6-digit code from our
   own mail (Resend, `no-reply@send.greenjobs.ie`), which delivers where `noreply@notify.cloudflare.com` did not.
2. Endpoints under `STAFF_IDP_ISSUER`: `/.well-known/openid-configuration`, `/authorize` (GET form, POST send),
   `/verify`, `/token`, `/jwks`.
3. Safety: codes go only to addresses on `STAFF_EMAILS` (any other address gets the identical page, nothing is sent,
   nothing stored); code single use, 10 minutes, 5 tries per code; rate limits per IP (10 starts, 30 verifies per
   10 min) and per address (3 codes per 10 min); daily cap `STAFF_IDP_MAIL_DAILY_CAP` (50); exact `redirect_uri`
   match; client secret at `/token`; state echoed; nonce and PKCE S256 honoured; id_token RS256, 5 minutes; codes,
   flow ids and auth codes stored only as hashes (D1 table `staff_idp_flows`, migration 0015, down file in
   `build/d1/migrations_down/`). The Worker still verifies the Access JWT and `STAFF_EMAILS` on every admin call.
4. Off by default (`STAFF_IDP_ENABLED = "0"`, 404). In this branch only `[env.staging-gj]` has it on, and it stays
   404 until its 3 secrets are set.
5. Staff list (operator, 4 Dec): exactly `accounts@gaiatalent.com, debanjan@prodcraft.fyi, diana@greenjobs.ie,
   keith@gaiatalent.com, rashieda.ely@greenjobs.ie, rashieda@greenjobs.ie` in production, staging-gj and staging-gj-uk
   `STAFF_EMAILS` (pinned by `tests/greenjobs_redesign/platform/staff_idp.test.mjs`). Note: the 4 Dec handoff §3 says
   `rashieda@greenjobs.ie` is not a mailbox; a code sent there will not arrive until that mailbox exists.

6. Accepted trade-off (security review 4 Dec, LOW): the code is in the email Subject, so it is also visible in the
   Resend dashboard's sent-mail log for 10 minutes of validity. Kept for deliverability and speed (staff read it from
   the notification). Exposure is bounded: single use, 10 minutes, bound to the browser flow that requested it, and
   Resend dashboard access is limited to the operator.
7. Rate limits must be shared across isolates: the limiter (`src/ratelimit.js`) uses the `RATE_COUNTER` Durable Object,
   else KV `RATE`, else per-isolate memory (best effort only). Checked 4 Dec: `wrangler.toml` binds `RATE_COUNTER`
   (class `RateCounter`, migration `v1-rate-counter`) in `[env.staging]`, `[env.staging-uk]`, `[env.staging-gj]`,
   `[env.staging-gj-uk]` and `[env.production]`, and `release.py check-config` refuses an env without it. No `RATE`
   KV is bound (not needed). Staging and production must keep that binding; do not deploy the IdP to an env without it.
8. Hardening (review round 1): a wrong `redirect_uri` or PKCE verifier at `/token` burns the auth code; the daily-cap
   ledger row is reserved in the request before the send (a failed send releases it); a malformed
   `STAFF_IDP_SIGNING_KEY` disables the IdP (404), never a 500.

## 2. Access as found (read-only API, 4 Dec 2026)

| Item | Id | Facts |
|---|---|---|
| Team domain | | `misty-sea-a24f.cloudflareaccess.com` |
| Prod app "GreenJobs staff console" | `52d1469f-75f3-4574-b5e4-f5409c6b4470` | `/admin` + `/api/admin` on greenjobs.ie, www.greenjobs.ie, greenjobs.co.uk, www.greenjobs.co.uk; `allowed_idps: []` (= every IdP in the account); policy `e71223d0` "GreenJobs staff" |
| Prod policy "GreenJobs staff" | `e71223d0-3e07-4de6-9bc9-6c2840783643` | 5 emails: accounts@gaiatalent.com, debanjan@prodcraft.fyi, diana@greenjobs.ie, keith@gaiatalent.com, rashieda.ely@greenjobs.ie |
| Staging app "GreenJobs staff console STAGING-GJ (staging only)" | `e41ed8c2-2168-4feb-b476-99c37f7d604b` | AUD `7b57bd9b…5e55`; `/admin` + `/api/admin` on greenjobs-gj-stg-ie.pages.dev and greenjobs-gj-stg-uk.pages.dev; `allowed_idps: [b6ce61e6]`; app policy `fa4c9b9f-8109-49ff-b7a7-961a231eb9b1` "staging-gj staff (operator only)" |
| IdP One-time PIN | `b6ce61e6-3b13-4ce3-86f5-dbe5824d1d99` | |
| IdP Cloudflare (dashboard login) | `6458c713-308b-4c7e-9c67-a0c0d4c66d67` | staff have no Cloudflare accounts, so it is no route for them |

## 3. Staging Worker state (read-only, 4 Dec) and what real sends need

Deployed `greenjobs-platform-staging` vars now: `DRY_RUN=1`, `LIVE_CONFIRM=""`, `MAIL_PROVIDER=none`, `MAIL_FROM=""`,
`MAIL_DAILY_CAP=0`, `STAFF_EMAILS=debanjan@prodcraft.fyi`. Secrets: `ACCOUNT_SIGNING_KEY`, `BUILD_TOKEN`,
`LIST_MAIL_SIGNING_KEY` (no `RESEND_API_KEY`).

1. Sign-in codes have their own switch, so member mail stays off on staging (check-config requires `DRY_RUN=1` and
   `MAIL_PROVIDER=none` there and still passes): the branch sets `STAFF_IDP_MAIL_PROVIDER=resend`,
   `STAFF_IDP_MAIL_FROM="GreenJobs <no-reply@send.greenjobs.ie>"`, `STAFF_IDP_MAIL_DAILY_CAP=50`, and
   `STAFF_EMAILS` = the six. Do NOT change `DRY_RUN`, `LIVE_CONFIRM`, `MAIL_PROVIDER` or `MAIL_DAILY_CAP` on staging.
2. Secret `RESEND_API_KEY` (= the value of `GREENJOBS_RESEND_TOKEN`) must be set on staging: with `MAIL_PROVIDER=none`
   and `DRY_RUN=1`, `isLive()` and `isOpsLive()` stay false, so only the IdP can use it, and only for the six.

## 4. Secrets (staging-gj), from the MAIN checkout with the branch checked out

```bash
cd execution/gtm_client_workflows/greenjobs_redesign/platform_worker
export CLOUDFLARE_API_TOKEN CLOUDFLARE_ACCOUNT_ID   # GreenJobs account (as the B5.4.1 staging deploy)
python3 -c "import secrets;print(secrets.token_urlsafe(48),end='')" > /tmp/idp_client_secret   # keep: Access needs it (step 6)
python3 -c "import secrets;print(secrets.token_urlsafe(48),end='')" | npx wrangler secret put STAFF_IDP_HMAC_KEY --env staging-gj
npx wrangler secret put STAFF_IDP_CLIENT_SECRET --env staging-gj < /tmp/idp_client_secret
node -e "crypto.subtle.generateKey({name:'RSASSA-PKCS1-v1_5',modulusLength:2048,publicExponent:new Uint8Array([1,0,1]),hash:'SHA-256'},true,['sign']).then(k=>crypto.subtle.exportKey('jwk',k.privateKey)).then(j=>process.stdout.write(JSON.stringify(j)))" | npx wrangler secret put STAFF_IDP_SIGNING_KEY --env staging-gj
printf '%s' "$GREENJOBS_RESEND_TOKEN" | npx wrangler secret put RESEND_API_KEY --env staging-gj
```
Never echo a secret; delete `/tmp/idp_client_secret` after step 6. Production uses fresh values (never staging's).

## 5. Migration + deploy (staging-gj only)

```bash
npx wrangler d1 migrations apply greenjobs-staging --env staging-gj --remote     # adds 0015_staff_idp.sql only
GREENJOBS_STAGING_ENV=staging-gj GREENJOBS_RELEASE_TARGET=staging-gj \
  bash execution/gtm_client_workflows/greenjobs_redesign/deploy/stage.sh --execute
```
Deploy from the main checkout (the redteam hook refuses wrangler deploys from worktrees). Then check, with no Access
change yet:
1. `curl -s https://greenjobs-platform-staging.greenjobs.workers.dev/api/staff-idp/.well-known/openid-configuration`
   gives `issuer` = `https://greenjobs-platform-staging.greenjobs.workers.dev/api/staff-idp`.
2. `.../api/staff-idp/jwks` gives one RSA key with no `d`.
3. `.../api/staff-idp/authorize?client_id=x&redirect_uri=https://evil.example/&response_type=code&scope=openid&state=s`
   answers 400 with no redirect.
Down: `STAFF_IDP_ENABLED="0"` and redeploy; `build/d1/migrations_down/0015_staff_idp.down.sql` drops the table.

## 6. Access change for staging (proposal; NOT applied)

1. Pre-requisite (touches the PRODUCTION app, operator's word): app `52d1469f` has `allowed_idps: []`, which shows
   every IdP in the account. A new staging IdP would then appear on the production login page. First set
   `52d1469f` `allowed_idps` to `["b6ce61e6-3b13-4ce3-86f5-dbe5824d1d99","6458c713-308b-4c7e-9c67-a0c0d4c66d67"]`
   (what it shows today; nobody gains or loses access). PUT the app with its full current body, only that field changed.
2. Create the IdP: `POST /accounts/$CLOUDFLARE_ACCOUNT_ID/access/identity_providers`
   ```json
   {"name": "GreenJobs email code (staging)", "type": "oidc",
    "config": {"client_id": "cloudflare-access-staging-gj", "client_secret": "<contents of /tmp/idp_client_secret>",
     "auth_url": "https://greenjobs-platform-staging.greenjobs.workers.dev/api/staff-idp/authorize",
     "token_url": "https://greenjobs-platform-staging.greenjobs.workers.dev/api/staff-idp/token",
     "certs_url": "https://greenjobs-platform-staging.greenjobs.workers.dev/api/staff-idp/jwks",
     "scopes": ["openid", "email"], "email_claim_name": "email", "pkce_enabled": true}}
   ```
   Callback it will use: `https://misty-sea-a24f.cloudflareaccess.com/cdn-cgi/access/callback` (= the committed
   `STAFF_IDP_REDIRECT_URIS`). Use the dashboard's "Test" button on the new IdP first.
3. Staging app `e41ed8c2`: `allowed_idps` = `["b6ce61e6-3b13-4ce3-86f5-dbe5824d1d99", "<new IdP id>"]`.
4. To prove each staff address on staging, staging app policy `fa4c9b9f` ("operator only") must include the six
   addresses; until then only debanjan@prodcraft.fyi can complete a staging sign-in (the Worker already allows six).

Production, later and only on the operator's word: a separate IdP "GreenJobs email code" with issuer
`https://www.greenjobs.ie/api/staff-idp`, client id `cloudflare-access-production`, fresh secrets, prod vars
`STAFF_IDP_ENABLED=1`, `STAFF_IDP_ISSUER`, `STAFF_IDP_CLIENT_ID`, `STAFF_IDP_REDIRECT_URIS`,
`STAFF_IDP_MAIL_PROVIDER=resend` (prod already has `RESEND_API_KEY` and `MAIL_FROM`); then app `52d1469f`
`allowed_idps` = `[b6ce61e6, <prod IdP id>]`. The prod policy `e71223d0` "GreenJobs staff" has 5 addresses and needs
`rashieda@greenjobs.ie` added to match the six (`ops/access_setup.py` syncs it from production `STAFF_EMAILS`).
Not applied.

## 7. Real sign-in proof, per staff address (staging, then again in production)

For each of the six addresses (private browser window each time):
1. Open `https://greenjobs-gj-stg-ie.pages.dev/admin/`. The Access page lists "One-time PIN" and
   "GreenJobs email code (staging)". Pick the second.
2. Type the address. The page says a code is on its way if the address is on the staff list.
3. In that real inbox, an email from `no-reply@send.greenjobs.ie`, subject "NNNNNN is your GreenJobs staff sign-in
   code", arrives within 1 minute. Record arrival time and the Resend message id (Resend dashboard, or
   `GET https://api.resend.com/emails/<id>` status `delivered`).
4. Enter the code. The browser returns through Access to `/admin/` and the console shows that address.
5. Evidence: `npx wrangler d1 execute greenjobs-staging --env staging-gj --remote --command "SELECT at, actor FROM audit_log WHERE action='idp.signin' ORDER BY at DESC LIMIT 6"` shows the address.
6. Negatives once: an unlisted address gets the same page and no email; a wrong code shows "tries left"; the same code
   a second time is refused; One-time PIN still works.
A staff address counts as proven only after steps 1 to 5 succeed in its own inbox.

## 8. Continuity

1. Backup 1: One-time PIN stays listed on the app (Cloudflare mail, separate provider from Resend).
2. Backup 2: D1 table holds only short-lived hashes; nothing to restore (re-run migration 0015 on a fresh D1).
3. Workaround 1: operator adds a staff member to a temporary Access policy with the Cloudflare IdP (operator's account).
4. Workaround 2: staff send the change to the operator, who makes it in the console (signs in with his own route).
5. Fallback 1: if Resend fails, codes fail loud (`idp.mail_failed` audit row) and staff use One-time PIN.
6. Fallback 2: `STAFF_IDP_ENABLED="0"` removes the route in one deploy; Access falls back to One-time PIN only.

## 9. Third route: Google sign-in (operator ask, 4 Dec 2026)

Checked 4 Dec (read-only): the GreenJobs Cloudflare account has only two Access IdPs (One-time PIN `b6ce61e6`,
Cloudflare `6458c713`); no Google / Google Workspace IdP, and no Google OAuth client id/secret in any environment
variable. Nothing was created. Google sign-in covers the four Google Workspace addresses (`gaiatalent.com`,
`prodcraft.fyi`); the two `greenjobs.ie` addresses (webhostingireland mail) can use it only if each has a Google
account on that address. The operator does, once, in Google Cloud console (any project he owns, e.g. a new
"greenjobs-access"):

1. APIs & Services > OAuth consent screen: User type **External**, app name "GreenJobs staff sign-in", support and
   developer email his own; scopes `openid`, `email`, `profile` only; Publishing status **In production** (no
   sensitive scopes, so no Google review; "Testing" would cap it at listed test users and expire tokens in 7 days).
2. APIs & Services > Credentials > Create credentials > OAuth client ID: type **Web application**, name
   "Cloudflare Access (GreenJobs)", Authorized JavaScript origin `https://misty-sea-a24f.cloudflareaccess.com`,
   Authorized redirect URI exactly `https://misty-sea-a24f.cloudflareaccess.com/cdn-cgi/access/callback`.
3. Copy the Client ID and Client secret into the session's environment as `GREENJOBS_GOOGLE_OAUTH_CLIENT_ID` and
   `GREENJOBS_GOOGLE_OAUTH_CLIENT_SECRET` (never into chat or a file).
4. Then (agent, ~5 min): `POST /accounts/$CLOUDFLARE_ACCOUNT_ID/access/identity_providers` with
   `{"name":"Google","type":"google","config":{"client_id":...,"client_secret":...}}`, dashboard "Test", add its id
   to staging app `e41ed8c2` `allowed_idps`, prove one Google sign-in on staging, then (operator's word) production
   app `52d1469f`. Access still applies the staff email policy, so a Google account outside the six is refused.
