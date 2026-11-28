#!/usr/bin/env bash
# GreenJobs: roll an environment back to the previous Worker version + Pages deployments recorded in a
# deploy record (deploy_record.json from the ledger). Dry-run by default: prints the exact commands.
#   bash .../deploy/rollback.sh --record path/to/deploy_record.json [--env production|staging]
#   GREENJOBS_RELEASE_TARGET=production bash .../deploy/rollback.sh --record ... --execute
# First deploy (the record says previous.first_deploy = true): there is no previous Worker version, so this runs
# `release.py unroute` instead: it removes the Worker routes on both zones and every path falls through to the
# Pages sites. Same dry-run / --execute rules.
# D1 is never restored automatically (that would discard writes made since the deploy); the D1 Time Travel
# restore command is printed for a human to run when the schema change itself is the cause.
set -euo pipefail
ROOT="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
cd "$ROOT"
HERE="execution/gtm_client_workflows/greenjobs_redesign/deploy"
ENV_NAME="production"
RECORD=""
ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --env) ENV_NAME="$2"; shift 2 ;;
    --record) RECORD="$2"; ARGS+=("$1" "$2"); shift 2 ;;
    *) ARGS+=("$1"); shift ;;
  esac
done
LEDGER="${GREENJOBS_LEDGER_DIR:-.tmp/greenjobs_release/$ENV_NAME}"
FIRST="no"
if [ -n "$RECORD" ] && [ -f "$RECORD" ]; then
  FIRST="$(python3 -c 'import json,sys; r=json.load(open(sys.argv[1],encoding="utf-8")); print("yes" if (r.get("previous") or {}).get("first_deploy") is True else "no")' "$RECORD")"
fi
if [ "$FIRST" = "yes" ]; then
  echo "first deploy: no previous Worker version; removing the Worker routes instead (release.py unroute)"
  exec python3 "$HERE/release.py" unroute --env "$ENV_NAME" --ledger-dir "$LEDGER" "${ARGS[@]}"
fi
python3 "$HERE/release.py" rollback --env "$ENV_NAME" --ledger-dir "$LEDGER" "${ARGS[@]}"
