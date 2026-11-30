# GreenJobs: Cloudflare API token rotation runbook

Register entry: `docs/continuity/greenjobs.json` `credentials.fallbacks[1]`. Use it when the current token is
expiring (`ops/continuity_check.py` WARN, `go_live_monitor` `cf_token_expiry`), leaked, revoked or rejected (401 / 1000).
Never paste a token value into chat, a commit, a log or a file in the repo.

## Permissions the token needs (derived from the code, 30 Nov 2026)

Copy the current token's permission list exactly (Cloudflare dashboard, GreenJobs' account: My Profile > API Tokens,
or Manage Account > Account API Tokens > the token > Edit shows it). It must cover at least:

1. Account: Workers Scripts Edit (`wrangler deploy`, both Workers), D1 Edit (schema, migrations, export, restore
   drill), Cloudflare Pages Edit (both boards), Workers R2 Storage Edit (`greenjobs-backups`, `greenjobs-archive`,
   `greenjobs-cvs`), Account Settings Read.
2. Zone (greenjobs.ie, greenjobs.co.uk): Workers Routes Edit (`release.py promote` / `unroute`), DNS Read
   (`dns_watcher.py`, `cf_zone_copy.py`; DNS Edit only if a zone copy or record change is planned).
3. Access, once Zero Trust is enabled: Access: Organizations, Identity Providers, and Groups Read and Access: Apps and
   Policies Edit (`ops/access_setup.py`).
4. Expiry: none, or set a date and a calendar reminder 30 days earlier.

## Steps

1. In GreenJobs' Cloudflare account, create the replacement token with the permission list above (same account and
   zone scope as the current one). Do not revoke the old token yet.
2. Verify it (GET only): `curl -s -H "Authorization: Bearer $NEW" https://api.cloudflare.com/client/v4/user/tokens/verify`
   must answer `"status": "active"` (an account-owned token: `GET /accounts/<account id>/tokens/verify`).
3. Store it in the claude.ai Default Cloud Environment as the environment variable `GREENJOBS_CF_TOKEN` (and the
   names `deploy/environments.json` reads: `GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN`,
   `GREENJOBS_PROD_CLOUDFLARE_API_TOKEN`, same value). Never save it as a network secret on api.cloudflare.com:
   the proxy then overwrites the Pages upload credential and every Pages deploy fails with error 8000013.
4. Start a NEW cloud session (variables load at container start; a running container keeps the old value) and
   confirm the new value is live: step 2 again from that session, and `ops/continuity_check.py --only cf_token`
   reports OK.
5. Run the staging deploy drill: `GREENJOBS_STAGING_ENV=staging-gj GREENJOBS_RELEASE_TARGET=staging-gj bash
   execution/gtm_client_workflows/greenjobs_redesign/deploy/stage.sh --execute`. Pass = both Workers and both
   Pages boards deployed, smoke `full_no_access` 0 fail. Commit the deploy record's counts as evidence.
6. Only after step 5 passes, revoke the old token in the dashboard, then repeat step 2 with the old token (must
   fail) and with the new one (must stay active).
7. Record the drill: set `credentials.fallbacks[1]` `status` "ready", `last_drill` to today and `evidence` to the
   commit holding the step 5 record; update the token name and expiry in `credentials.primary`.
