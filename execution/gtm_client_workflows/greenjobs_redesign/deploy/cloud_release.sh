#!/usr/bin/env bash
# GreenJobs cloud release runner (operator 8 Dec, "option 2"): the same steps as greenjobs_cd_staging.yml and
# greenjobs_promote.yml, run from a Claude cloud session whose env vars hold the Cloudflare tokens.
# release.py refuses --execute unless HEAD == origin/main (live) and the tracked tree is clean.
#
# Usage: cloud_release.sh stage      # staging deploy + full smoke + verify-promotable + R2 ledger
#        cloud_release.sh promote    # production promote from the staging record (rollback on smoke failure)
# Hotfix lane (10 Dec): GJ_HOTFIX_MANIFEST=<manifest.json> [GJ_LIVE_SHA=<live sha>] cloud_release.sh stage|promote
# ships a checked-out hotfix sha that is not origin/main's tip (release.py apply_hotfix_gate; directive "Hotfix lane").
# Rollback only when this run's production record shows a write started (release.py needs-rollback); a refused
# gate, preflight or lock exits non-zero and leaves production alone.
# Inputs (env names only, values never printed): CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID, GREENJOBS_CF_TOKEN
# (R2 ledger + production), GREENJOBS_STAGING_BUILD_TOKEN, GH_TOKEN; staging-gj smoke pair is rotated per run
# (or GREENJOBS_SMOKE_ACCESS_CLIENT_ID/SECRET_STAGING_GJ if set).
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
# The production record of the live build (hotfix base; no-revert fallback when /api/health does not answer).
# GJ_LIVE_SHA pins the per-sha copy; without it, the latest production record. Required for a hotfix.
LIVE=()
pull_live() {
  rm -rf prod_live
  for w in 30 60 0; do
    ledger pull --env production ${GJ_LIVE_SHA:+--sha "$GJ_LIVE_SHA"} --local-dir prod_live --names deploy_record.json \
      --execute && break
    [ "$w" = 0 ] || sleep "$w"
  done
  if [ -f prod_live/deploy_record.json ]; then LIVE=(--live-record prod_live/deploy_record.json)
  elif [ -n "${GJ_HOTFIX_MANIFEST:-}" ]; then echo "refusing: hotfix needs the live production record"; exit 3
  else echo "WARNING: production record not pulled; the no-revert gate relies on /api/health"; fi
}
HOTFIX=(); [ -n "${GJ_HOTFIX_MANIFEST:-}" ] && HOTFIX=(--hotfix "$GJ_HOTFIX_MANIFEST")
if [ -n "${GJ_HOTFIX_MANIFEST:-}" ] && [ -n "${GJ_GATE_OVERRIDE:-}" ]; then
  echo "refusing: GJ_HOTFIX_MANIFEST and GJ_GATE_OVERRIDE are exclusive"; exit 2
fi

if [ "$MODE" = stage ]; then
  ENV=$STAGE_ENV; LEDGER=.tmp/greenjobs_release/$ENV; mkdir -p "$LEDGER"
  export GREENJOBS_RELEASE_TARGET=$ENV GREENJOBS_SMOKE_BUILD_TOKEN="${GREENJOBS_STAGING_BUILD_TOKEN:-}"
  # staging-gj smoke credential (operator 8 Dec, MISTAKES_LEDGER): its secret is stored nowhere (the cloud proxy
  # blocks the GitHub secrets API, and env vars are plain text), so each stage run rotates the staging-only Access
  # service token and keeps the new pair in this process's memory. Production tokens and Access are not touched.
  STG_TOKEN_ID=89e14512-6005-4bfa-8f6e-3b243db08595
  if [ -z "${GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET_STAGING_GJ:-}" ]; then
    # Cloudflare error 971 (account-wide throttle, 8 Dec) is transient: back off and retry, never stop for a human.
    for w in 60 120 240 480 0; do
      resp="$(curl -sS -X POST -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
        "https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID/access/service_tokens/$STG_TOKEN_ID/rotate")" \
        || resp='{"errors":[{"code":971}]}'  # network error: treat as transient
      jq -e . >/dev/null 2>&1 <<<"$resp" || resp='{"errors":[{"code":971}]}'  # HTML 5xx: transient
      [ "$(jq -r '[.errors[]?.code] | index(971)' <<<"$resp")" = null ] && break
      [ "$w" = 0 ] || { echo "Cloudflare throttle (971); retrying rotate in ${w}s"; sleep "$w"; }
    done
    GREENJOBS_SMOKE_ACCESS_CLIENT_ID="$(jq -r '.result.client_id // empty' <<<"$resp")"
    GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET="$(jq -r '.result.client_secret // empty' <<<"$resp")"
    unset resp
    [ -n "$GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET" ] || { echo "refusing: staging-gj service token rotate failed"; exit 5; }
    export GREENJOBS_SMOKE_ACCESS_CLIENT_ID GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET
    ok=0; for i in $(seq 1 12); do
      a=$(curl -s -o /dev/null -w '%{http_code}' -H "CF-Access-Client-Id: $GREENJOBS_SMOKE_ACCESS_CLIENT_ID" \
        -H "CF-Access-Client-Secret: $GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET" https://greenjobs-gj-stg-ie.pages.dev/api/admin/jobs) || a=000
      b=$(curl -s -o /dev/null -w '%{http_code}' -H "CF-Access-Client-Id: $GREENJOBS_SMOKE_ACCESS_CLIENT_ID" \
        -H "CF-Access-Client-Secret: $GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET" https://greenjobs-gj-stg-uk.pages.dev/api/admin/jobs) || b=000
      [ "$a" = 200 ] && [ "$b" = 200 ] && { ok=1; break; }; sleep 8
    done
    [ "$ok" = 1 ] || { echo "refusing: rotated staging-gj token not accepted (IE $a, UK $b)"; exit 5; }
    echo "staging-gj smoke token rotated; IE/UK admin 200"
  else
    export GREENJOBS_SMOKE_ACCESS_CLIENT_ID="${GREENJOBS_SMOKE_ACCESS_CLIENT_ID_STAGING_GJ:?set both _STAGING_GJ vars}" \
           GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET="$GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET_STAGING_GJ"
  fi
  npm ci --silent --prefix execution/gtm_client_workflows/greenjobs_redesign/platform_worker
  python3 "$GJ/release.py" preflight --env $ENV
  ledger lock --env $ENV --holder "$HOLDER" --sha "$SHA" --execute
  unlock() { ledger unlock --env $ENV --holder "$HOLDER" --execute || true; restore; }
  trap unlock EXIT
  [ -n "${GJ_HOTFIX_MANIFEST:-}" ] && pull_live
  rc=0; python3 "$GJ/release.py" stage --env $ENV --execute --sha "$SHA" --ledger-dir "$LEDGER" \
    "${HOTFIX[@]}" "${LIVE[@]}" || rc=$?
  if [ "$rc" = 0 ]; then
    python3 "$GJ/smoke.py" --env $ENV --mode full --sha "$SHA" --out "$LEDGER/smoke.json" || rc=$?
    [ -f "$LEDGER/smoke.json" ] && { python3 "$GJ/release.py" record-smoke --ledger-dir "$LEDGER" \
      --smoke "$LEDGER/smoke.json" || rc=${rc/#0/1}; }
    [ "$rc" = 0 ] && { python3 "$GJ/release.py" verify-promotable --record "$LEDGER/deploy_record.json" \
      --sha "$SHA" || rc=$?; }
  fi
  # The record goes to R2 whatever happened (workflow parity: if: always()).
  names=(); for f in deploy_record.json smoke.json; do [ -f "$LEDGER/$f" ] && names+=("$f"); done
  # promote pulls this record; a throttled push (8 Dec) blocked the promote, so retry with backoff.
  if [ ${#names[@]} != 0 ]; then
    for w in 60 120 240 480 0; do
      ledger push --env $ENV --sha "$SHA" --local-dir "$LEDGER" --names "${names[@]}" --execute && break
      [ "$w" = 0 ] && { echo "R2 LEDGER PUSH FAILED"; break; }; sleep "$w"
    done
  fi
  [ "$rc" = 0 ] || { echo "STAGING FAILED (rc=$rc)"; exit "$rc"; }
  echo "STAGE OK $SHA"
elif [ "$MODE" = promote ]; then
  ENV=production; LEDGER=.tmp/greenjobs_release/$ENV; mkdir -p "$LEDGER"; rm -rf staging_ledger
  export GREENJOBS_RELEASE_TARGET=$ENV GREENJOBS_PROD_CLOUDFLARE_API_TOKEN="$GREENJOBS_CF_TOKEN" \
         GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID=$PROD_ACCOUNT GREENJOBS_SMOKE_BUILD_TOKEN="${GREENJOBS_PROD_BUILD_TOKEN:-}"
  for w in 60 120 240 480 0; do  # transient R2/Cloudflare throttle (8 Dec): retry, never wait for a human
    ledger pull --env "$STAGE_ENV" --sha "$SHA" --local-dir staging_ledger --execute && break
    [ "$w" = 0 ] && { echo "refusing: staging record pull failed"; exit 3; }; sleep "$w"
  done
  python3 "$GJ/release.py" verify-promotable --record staging_ledger/deploy_record.json --sha "$SHA"
  pull_live
  npm ci --silent --prefix execution/gtm_client_workflows/greenjobs_redesign/platform_worker
  python3 "$GJ/release.py" preflight --env $ENV
  ledger lock --env $ENV --holder "$HOLDER" --sha "$SHA" --execute
  unlock() { ledger unlock --env $ENV --holder "$HOLDER" --execute || true; restore; }
  trap unlock EXIT
  rec="$LEDGER/deploy_record.json"
  # incident 10 Dec: a record left by an earlier run made a refused gate roll production back. Park it, so the
  # record present after promote is this run's own.
  [ -f "$rec" ] && mv "$rec" "$LEDGER/stale_deploy_record.json"
  rc=0; python3 "$GJ/release.py" promote --execute --sha "$SHA" --ledger-dir "$LEDGER" \
    --staging-record staging_ledger/deploy_record.json "${HOTFIX[@]}" "${LIVE[@]}" \
    ${GJ_HOTFIX_MANIFEST:+--smoke-result staging_ledger/smoke.json} \
    ${GJ_GATE_OVERRIDE:+--gate-override "$GJ_GATE_OVERRIDE" --smoke-result staging_ledger/smoke.json} || rc=$?
  if [ "$rc" = 0 ]; then
    python3 "$GJ/smoke.py" --env $ENV --mode read_only --sha "$SHA" --out "$LEDGER/smoke.json" || rc=$?
    python3 "$GJ/release.py" record-smoke --ledger-dir "$LEDGER" --smoke "$LEDGER/smoke.json" || rc=${rc/#0/1}
  fi
  if [ "$rc" != 0 ] && python3 "$GJ/release.py" needs-rollback --record "$rec" --sha "$SHA"; then
    echo "PRODUCTION PROMOTE/SMOKE FAILED (rc=$rc): rolling back"
    cp "$rec" "$LEDGER/failed_deploy_record.json"
    python3 "$GJ/release.py" rollback --execute --env $ENV --record "$LEDGER/failed_deploy_record.json" \
      --ledger-dir "$LEDGER" || echo "ROLLBACK FAILED"
    python3 "$GJ/smoke.py" --env $ENV --mode read_only --sha "$SHA" --out "$LEDGER/smoke_after_rollback.json" \
      || echo "PRODUCTION STILL FAILING SMOKE AFTER ROLLBACK"
  fi
  [ "$rc" = 0 ] || [ -f "$rec" ] || echo "PROMOTE REFUSED BEFORE ANY PRODUCTION WRITE (rc=$rc): no rollback"
  names=(); for f in deploy_record.json smoke.json; do [ -f "$LEDGER/$f" ] && names+=("$f"); done
  [ ${#names[@]} = 0 ] || ledger push --env $ENV --sha "$SHA" --local-dir "$LEDGER" --names "${names[@]}" --execute || true
  [ "$rc" = 0 ] || exit "$rc"
  echo "PROMOTE OK $SHA"
else
  echo "usage: $0 stage|promote"; exit 2
fi
