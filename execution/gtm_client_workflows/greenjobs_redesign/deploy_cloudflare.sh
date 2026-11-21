#!/usr/bin/env bash
# Deploy the rendered GreenJobs redesign to Cloudflare Pages (free tier).
# Usage: bash execution/gtm_client_workflows/greenjobs_redesign/deploy_cloudflare.sh [site_dir] [project_name]
# Needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID in the environment or in the
# workspace .env (gitignored). Token permissions: Account > Cloudflare Pages > Edit.
# Result URL: https://<project_name>.pages.dev/
set -euo pipefail
ROOT="$(git rev-parse --show-toplevel)"
SITE="${1:-$ROOT/deliverables/greenjobs_redesign_2026-09-22/site}"
PROJECT="${2:-greenjobs-redesign}"
# Optional 3rd arg (staging board proxy, deploy/release.py board_proxy_overlay): a directory holding exactly
# _worker.js and _routes.json, copied into the upload after the build tree.
OVERLAY="${3:-}"
[[ "$PROJECT" =~ ^[a-z0-9][a-z0-9-]{0,57}$ ]] || { echo "invalid project name: $PROJECT" >&2; exit 1; }
if [ -n "$OVERLAY" ]; then
  [ "$(cd "$OVERLAY" && ls -A | sort | tr '\n' ' ')" = "_routes.json _worker.js " ] \
    || { echo "overlay $OVERLAY must hold exactly _routes.json and _worker.js" >&2; exit 1; }
fi
[ -f "$SITE/index.html" ] || { echo "no index.html in $SITE" >&2; exit 1; }

# Deploy gate (round 4): build_site.py writes .greenjobs-build-ok (sha of the
# tree) only after its validator passes; refuse anything else and re-run the
# validator here so a hand-edited or stale tree never ships.
OK="$SITE/.greenjobs-build-ok"
[ -f "$OK" ] || { echo "refusing to deploy: $OK is missing (run build_site.py; it writes the marker only after validation passes)" >&2; exit 1; }
if [ -n "$(find "$SITE" -type f -newer "$OK" ! -name '.greenjobs-build-ok' ! -name '_shot-*' | head -1)" ]; then
  echo "refusing to deploy: files in $SITE are newer than $OK (rebuild)" >&2; exit 1
fi
python3 "$ROOT/execution/gtm_client_workflows/greenjobs_redesign/validate_site.py" "$SITE" || { echo "refusing to deploy: validate_site.py failed" >&2; exit 1; }

# Load .env without exporting anything else and without echoing values.
if [ -z "${CLOUDFLARE_API_TOKEN:-}" ] && [ -f "$ROOT/.env" ]; then
  CLOUDFLARE_API_TOKEN="$(grep -E '^CLOUDFLARE_API_TOKEN=' "$ROOT/.env" | tail -1 | cut -d= -f2- | tr -d '"' | tr -d "'")"
fi
if [ -z "${CLOUDFLARE_ACCOUNT_ID:-}" ] && [ -f "$ROOT/.env" ]; then
  CLOUDFLARE_ACCOUNT_ID="$(grep -E '^CLOUDFLARE_ACCOUNT_ID=' "$ROOT/.env" | tail -1 | cut -d= -f2- | tr -d '"' | tr -d "'")"
fi
[ -n "${CLOUDFLARE_API_TOKEN:-}" ] || { echo "CLOUDFLARE_API_TOKEN is not set (env or .env)" >&2; exit 1; }
[ -n "${CLOUDFLARE_ACCOUNT_ID:-}" ] || { echo "CLOUDFLARE_ACCOUNT_ID is not set (env or .env)" >&2; exit 1; }
export CLOUDFLARE_API_TOKEN CLOUDFLARE_ACCOUNT_ID

WRANGLER="npx --no-install --prefix $(dirname "$0")/platform_worker wrangler"   # pinned; run `npm ci` in platform_worker first
$WRANGLER whoami >/dev/null 2>&1 || { echo "wrangler could not authenticate with the token" >&2; exit 1; }

# Create the project on first run; ignore "already exists" on reruns (the
# `project list` grep is not a reliable existence check, so tolerate the
# create error itself instead of gating on the list).
if ! $WRANGLER pages project list 2>/dev/null | grep -qE "(^|[[:space:]])$PROJECT([[:space:]]|$)"; then
  CREATE_OUT="$($WRANGLER pages project create "$PROJECT" --production-branch main --force 2>&1)" \
    || { grep -qi "already exist" <<<"$CREATE_OUT" \
         || { printf '%s\n' "${CREATE_OUT//$CLOUDFLARE_API_TOKEN/***}" >&2; exit 1; }; }
fi

# Stage a copy with build/scratch artifacts excluded (the build marker and
# any leftover screenshot-scratch token file must never ship) rather than
# deploying $SITE directly.
STAGE="$ROOT/.tmp/cloudflare-deploy-stage"
rm -rf "$STAGE"
mkdir -p "$STAGE"
if command -v rsync >/dev/null 2>&1; then
  rsync -a --exclude='.greenjobs-build' --exclude='.greenjobs-build-ok' --exclude='.greenjobs-dataset.json' --exclude='_shot-*' "$SITE"/ "$STAGE"/
else
  cp -R "$SITE"/. "$STAGE"/
  find "$STAGE" \( -name '.greenjobs-build' -o -name '.greenjobs-build-ok' -o -name '.greenjobs-dataset.json' -o -name '_shot-*' \) -print0 | xargs -0 -r rm -f
fi

if [ -n "$OVERLAY" ]; then
  for f in _worker.js _routes.json; do
    [ ! -e "$STAGE/$f" ] || { echo "refusing: the build already has $f; the overlay would replace it" >&2; exit 1; }
  done
  cp "$OVERLAY/_worker.js" "$OVERLAY/_routes.json" "$STAGE"/
fi

$WRANGLER pages deploy "$STAGE" --project-name "$PROJECT" --branch main --commit-dirty=true
rm -rf "$STAGE"
echo "deployed: https://$PROJECT.pages.dev/"
