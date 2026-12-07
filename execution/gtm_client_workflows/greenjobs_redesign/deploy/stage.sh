#!/usr/bin/env bash
# GreenJobs: deploy the current commit to STAGING, then smoke it. Dry-run by default.
#   bash execution/gtm_client_workflows/greenjobs_redesign/deploy/stage.sh            # print the exact commands
#   GREENJOBS_RELEASE_TARGET=staging bash .../deploy/stage.sh --execute              # run them
#   GREENJOBS_STAGING_ENV=staging-gj ...  # staging in GreenJobs' own account (default: staging, ours); the
#                                         # release target must then be staging-gj too
# --execute is CI-only (operator 7 Dec): release.py refuses it outside GitHub Actions on main / release/*; the
# workflow greenjobs-cd-staging is the deploy path. Locally this prints the plan (dry run).
# Needs (execute only): CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID, and for the smoke write checks
# GREENJOBS_SMOKE_ACCESS_CLIENT_ID / _SECRET and GREENJOBS_SMOKE_BUILD_TOKEN (ENVIRONMENTS.md).
set -euo pipefail
ROOT="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
cd "$ROOT"
HERE="execution/gtm_client_workflows/greenjobs_redesign/deploy"
SHA="$(git rev-parse HEAD)"
STAGE_ENV="${GREENJOBS_STAGING_ENV:-staging}"
LEDGER="${GREENJOBS_LEDGER_DIR:-.tmp/greenjobs_release/$STAGE_ENV}"
EXECUTE=0
for a in "$@"; do [ "$a" = "--execute" ] && EXECUTE=1; done

if [ "$EXECUTE" -eq 1 ] && [ -n "$(git status --porcelain)" ]; then
  echo "refusing: working tree is dirty; staging deploys only committed content" >&2; exit 3
fi

python3 "$HERE/release.py" stage --env "$STAGE_ENV" --sha "$SHA" --ledger-dir "$LEDGER" "$@"

if [ "$EXECUTE" -eq 1 ]; then
  set +e
  python3 "$HERE/smoke.py" --env "$STAGE_ENV" --sha "$SHA" --out "$LEDGER/smoke.json"
  rc=$?
  [ -f "$LEDGER/smoke.json" ] || echo '{"status":"fail","checks":[{"name":"smoke_did_not_run","status":"fail"}]}' > "$LEDGER/smoke.json"
  python3 "$HERE/release.py" record-smoke --ledger-dir "$LEDGER" --smoke "$LEDGER/smoke.json"
  src=$?
  set -e
  # failure (c) 7 Dec: non-zero on any FAIL, any SKIP in mode full (smoke.py), or a recorded smoke that is not a pass
  [ "$rc" -ne 0 ] && exit "$rc"
  exit "$src"
else
  echo
  echo "then: python3 $HERE/smoke.py --env $STAGE_ENV --sha $SHA --out $LEDGER/smoke.json"
  echo "then: python3 $HERE/release.py record-smoke --ledger-dir $LEDGER --smoke $LEDGER/smoke.json"
fi
