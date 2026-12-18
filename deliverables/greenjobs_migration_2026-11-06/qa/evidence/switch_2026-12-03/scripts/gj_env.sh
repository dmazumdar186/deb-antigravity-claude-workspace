GJ=execution/gtm_client_workflows/greenjobs_redesign
# Two trees (panel round 2 R01). $MAIN = the release checkout: rows 1, 2, 3b, 8, 8b and any rollback run there after
# `git checkout <A>` / `<B>` (release.py --execute needs HEAD = the sha). $DATA = a worktree of origin/main: rows 5, 6, 9b,
# 9c run there (B3 lacks ops/d1_dump_to_sqlite.py and has an older export config and runbook; read THIS file from $DATA).
# Not the other way round: the repo's redteam hook refuses release.py (even check-config) from any tree other than the
# tracked workspace (tested 2 Dec 23:30 on a .tmp worktree and on one outside the repo). Ledger + build token stay in $MAIN.
MAIN=$(cd "$(git rev-parse --path-format=absolute --git-common-dir)/.." && pwd); DATA=$MAIN/.tmp/gj_data
# cloud sessions carry GREENJOBS_CF_TOKEN (+ backup _B), not GREENJOBS_PROD_*: release.py reads the PROD names
# (environments.json production), so set them from the session token when unset. GreenJobs' account id is not a secret.
export GREENJOBS_PROD_CLOUDFLARE_API_TOKEN="${GREENJOBS_PROD_CLOUDFLARE_API_TOKEN:-${GREENJOBS_CF_TOKEN:-$GREENJOBS_CF_TOKEN_B}}"
export GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID="${GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID:-6b0991735e0b119bf486ac8a99291402}"
[ -n "$GREENJOBS_PROD_CLOUDFLARE_API_TOKEN" ] || echo "STOP: no Cloudflare token in GREENJOBS_PROD_*, GREENJOBS_CF_TOKEN or _B"
export CLOUDFLARE_API_TOKEN="$GREENJOBS_PROD_CLOUDFLARE_API_TOKEN" CLOUDFLARE_ACCOUNT_ID="$GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID"
WR="npx --no-install --prefix=$GJ/platform_worker wrangler"     # pinned copy: run `npm ci` in $GJ/platform_worker once
WCFG="--config $GJ/platform_worker/wrangler.toml --env production"
LEDGER=$MAIN/.tmp/greenjobs_release/production
CF=https://api.cloudflare.com/client/v4; H="Authorization: Bearer $CLOUDFLARE_API_TOKEN"
doh()  { curl -fsS -H 'accept: application/dns-json' "https://cloudflare-dns.com/dns-query?name=$2&type=$1" | jq -r '.Answer[]?.data'; }
doh8() { curl -fsS "https://dns.google/resolve?name=$2&type=$1" | jq -r '.Answer[]?.data'; }
# BUILD_TOKEN (panel F11): the value lives in the cloud environment secret GREENJOBS_PROD_BUILD_TOKEN (same pattern as the
# session's GREENJOBS_STAGING_BUILD_TOKEN; name per deploy/ENVIRONMENTS.md and greenjobs_promote.yml). Row 3 puts it on the
# Worker; the smoke (row 8) and the section 3 item 2 count check read it here. No operator step (operator 2 Dec: we do it):
# unset -> reuse the session file, else generate once and keep it (0600, gitignored .tmp, never printed). Container lost
# after row 3 -> generate a new one and re-put it on the Worker (row 3's put command): builds read it only from the secret.
BT_FILE=$MAIN/.tmp/greenjobs_release/prod_build_token; mkdir -p $MAIN/.tmp/greenjobs_release
[ -n "$GREENJOBS_PROD_BUILD_TOKEN" ] || { [ -s "$BT_FILE" ] || (umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(48), end="")' > "$BT_FILE"); export GREENJOBS_PROD_BUILD_TOKEN="$(cat "$BT_FILE")"; }
export GREENJOBS_SMOKE_BUILD_TOKEN="$GREENJOBS_PROD_BUILD_TOKEN"
# r2keep FILE NAME (panel F05): the production ledger is container-local; copy each file to R2 right after it is written,
# read it back, compare bytes. release_ledger_r2.py push refuses non-staging records, so this uses its put/get commands.
r2keep() { local k=greenjobs-backups/release/$2; $WR r2 object put $k --file $1 --remote && $WR r2 object get $k --file $1.r2 --remote && cmp -s $1 $1.r2 && rm -f $1.r2 && echo "ok: $1 -> r2://$k" || echo "FAIL r2keep $1 (re-run)"; }
# restore after a container loss: $WR r2 object get greenjobs-backups/release/<NAME> --file $LEDGER/<file> --remote
A=7f0e452585a86c6dc13e3657298403b1c3018321; B=1d5fd927858ab7e8a506b694655cadb756431a39; B2=d6cde833643c6ca5a01526eaab9895fcf03a67eb
