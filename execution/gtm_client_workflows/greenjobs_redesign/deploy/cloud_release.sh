#!/usr/bin/env bash
# GreenJobs cloud release runner (operator 8 Dec, "option 2"): the same steps as greenjobs_cd_staging.yml and
# greenjobs_promote.yml, run from a Claude cloud session whose env vars hold the Cloudflare tokens.
# release.py refuses --execute unless HEAD == origin/main (live) and the tracked tree is clean.
#
# Usage: cloud_release.sh stage      # staging deploy + full smoke + verify-promotable + R2 ledger
#        cloud_release.sh promote    # production promote from the staging record (rollback on smoke failure)
# Inputs (env names only, values never printed): CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID, GREENJOBS_CF_TOKEN
# (R2 ledger + production), GREENJOBS_STAGING_BUILD_TOKEN, GREENJOBS_SMOKE_ACCESS_CLIENT_ID/SECRET, GH_TOKEN.
set -euo pipefail
MODE="${1:?stage|promote}"
ROOT="$(git rev-parse --show-toplevel)"; cd "$ROOT"
GJ=execution/gtm_client_workflows/greenjobs_redesign/deploy
PROD_ACCOUNT=6b0991735e0b119bf486ac8a99291402
SHA="$(git rev-parse HEAD)"
HOLDER="cloud-${MODE}-$(date -u +%Y%m%dT%H%M%SZ)"
# Staging target is staging-gj (GreenJobs' own account; operator standing order). Its token/account are the
# session's CLOUDFLARE_* (verified 8 Dec: that token reaches account 6b0991.., the one release.py pins).
STAGE_ENV=staging-gj
export GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN="${CLOUDFLARE_API_TOKEN:-}" \
       GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID="${CLOUDFLARE_ACCOUNT_ID:-}"
[ "${CLAUDE_CODE_REMOTE:-}" = "true" ] || { echo "refusing: not a Claude cloud session"; exit 2; }
for n in CLOUDFLARE_API_TOKEN CLOUDFLARE_ACCOUNT_ID GREENJOBS_CF_TOKEN GH_TOKEN; do
  [ -n "${!n:-}" ] || { echo "refusing: $n is not set"; exit 2; }
done

# Hook-written session observations are not deployed code; park them so the clean-tree gate measures the code.
OBS=.claude/brain/eval/observations
stashed=0
if [ -n "$(git status --porcelain --untracked-files=no -- "$OBS")" ]; then git stash push -q -- "$OBS"; stashed=1; fi
restore() { [ "$stashed" = 1 ] || return 0; stashed=0; git stash pop -q || echo "WARNING: git stash pop failed; see git stash list"; }
trap restore EXIT

ledger() { CLOUDFLARE_API_TOKEN="$GREENJOBS_CF_TOKEN" CLOUDFLARE_ACCOUNT_ID="" python3 "$GJ/release_ledger_r2.py" "$@"; }

if [ "$MODE" = stage ]; then
  ENV=$STAGE_ENV; LEDGER=.tmp/greenjobs_release/$ENV; mkdir -p "$LEDGER"
  export GREENJOBS_RELEASE_TARGET=$ENV GREENJOBS_SMOKE_BUILD_TOKEN="${GREENJOBS_STAGING_BUILD_TOKEN:-}"
  npm ci --silent --prefix execution/gtm_client_workflows/greenjobs_redesign/platform_worker
  python3 "$GJ/release.py" preflight --env $ENV
  ledger lock --env $ENV --holder "$HOLDER" --sha "$SHA" --execute
  unlock() { ledger unlock --env $ENV --holder "$HOLDER" --execute || true; restore; }
  trap unlock EXIT
  rc=0; python3 "$GJ/release.py" stage --env $ENV --execute --sha "$SHA" --ledger-dir "$LEDGER" || rc=$?
  if [ "$rc" = 0 ]; then
    python3 "$GJ/smoke.py" --env $ENV --mode full --sha "$SHA" --out "$LEDGER/smoke.json" || rc=$?
    [ -f "$LEDGER/smoke.json" ] && { python3 "$GJ/release.py" record-smoke --ledger-dir "$LEDGER" \
      --smoke "$LEDGER/smoke.json" || rc=${rc/#0/1}; }
    [ "$rc" = 0 ] && { python3 "$GJ/release.py" verify-promotable --record "$LEDGER/deploy_record.json" \
      --sha "$SHA" || rc=$?; }
  fi
  # The record goes to R2 whatever happened (workflow parity: if: always()).
  names=(); for f in deploy_record.json smoke.json; do [ -f "$LEDGER/$f" ] && names+=("$f"); done
  [ ${#names[@]} = 0 ] || ledger push --env $ENV --sha "$SHA" --local-dir "$LEDGER" --names "${names[@]}" --execute \
    || echo "R2 LEDGER PUSH FAILED"
  [ "$rc" = 0 ] || { echo "STAGING FAILED (rc=$rc)"; exit "$rc"; }
  echo "STAGE OK $SHA"
elif [ "$MODE" = promote ]; then
  ENV=production; LEDGER=.tmp/greenjobs_release/$ENV; mkdir -p "$LEDGER"; rm -rf staging_ledger
  export GREENJOBS_RELEASE_TARGET=$ENV GREENJOBS_PROD_CLOUDFLARE_API_TOKEN="$GREENJOBS_CF_TOKEN" \
         GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID=$PROD_ACCOUNT GREENJOBS_SMOKE_BUILD_TOKEN="${GREENJOBS_PROD_BUILD_TOKEN:-}"
  ledger pull --env "$STAGE_ENV" --sha "$SHA" --local-dir staging_ledger --execute
  python3 "$GJ/release.py" verify-promotable --record staging_ledger/deploy_record.json --sha "$SHA"
  npm ci --silent --prefix execution/gtm_client_workflows/greenjobs_redesign/platform_worker
  python3 "$GJ/release.py" preflight --env $ENV
  ledger lock --env $ENV --holder "$HOLDER" --sha "$SHA" --execute
  unlock() { ledger unlock --env $ENV --holder "$HOLDER" --execute || true; restore; }
  trap unlock EXIT
  rc=0; python3 "$GJ/release.py" promote --execute --sha "$SHA" --ledger-dir "$LEDGER" \
    --staging-record staging_ledger/deploy_record.json || rc=$?
  if [ "$rc" = 0 ]; then
    python3 "$GJ/smoke.py" --env $ENV --mode read_only --sha "$SHA" --out "$LEDGER/smoke.json" || rc=$?
    python3 "$GJ/release.py" record-smoke --ledger-dir "$LEDGER" --smoke "$LEDGER/smoke.json" || rc=${rc/#0/1}
  fi
  rec="$LEDGER/deploy_record.json"
  if [ "$rc" != 0 ] && [ -f "$rec" ] && \
     jq -e '.worker_version_id != null or ((.pages_deployments // {}) | length > 0)' "$rec" >/dev/null; then
    echo "PRODUCTION PROMOTE/SMOKE FAILED (rc=$rc): rolling back"
    cp "$rec" "$LEDGER/failed_deploy_record.json"
    python3 "$GJ/release.py" rollback --execute --env $ENV --record "$LEDGER/failed_deploy_record.json" \
      --ledger-dir "$LEDGER" || echo "ROLLBACK FAILED"
    python3 "$GJ/smoke.py" --env $ENV --mode read_only --sha "$SHA" --out "$LEDGER/smoke_after_rollback.json" \
      || echo "PRODUCTION STILL FAILING SMOKE AFTER ROLLBACK"
  fi
  names=(deploy_record.json); [ -f "$LEDGER/smoke.json" ] && names+=(smoke.json)
  ledger push --env $ENV --sha "$SHA" --local-dir "$LEDGER" --names "${names[@]}" --execute || true
  [ "$rc" = 0 ] || exit "$rc"
  echo "PROMOTE OK $SHA"
else
  echo "usage: $0 stage|promote"; exit 2
fi
