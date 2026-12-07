#!/usr/bin/env bash
# Runs every Prodcraft Tickets e2e suite, each against its own throwaway local D1 (wrangler dev --local). No remote calls.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$ROOT/execution/crm_and_pm/prodcraft_tickets"
PORT="${PORT:-8799}"
cd "$APP"
rc=0
for s in prodcraft_tickets_e2e prodcraft_tickets_files_e2e prodcraft_tickets_internal_e2e prodcraft_tickets_board_e2e; do
  P="$(mktemp -d)"
  npx wrangler d1 execute prodcraft-tickets --local --persist-to "$P" --file schema.sql >/dev/null 2>&1
  python3 "$ROOT/execution/crm_and_pm/prodcraft_tickets_bootstrap.py" --staff-email staff@e2e.test --out "$P/boot.sql" > "$P/boot.txt"
  npx wrangler d1 execute prodcraft-tickets --local --persist-to "$P" --file "$P/boot.sql" >/dev/null 2>&1
  PW="$(sed -n 's/.*: \([^ ]*\)$/\1/p' "$P/boot.txt" | tail -1)"
  npx wrangler dev --local --persist-to "$P" --port "$PORT" >"$P/dev.log" 2>&1 &
  DEV=$!
  for _ in $(seq 60); do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; sleep 1; done
  echo "== $s"
  BASE="http://127.0.0.1:$PORT" STAFF_EMAIL=staff@e2e.test STAFF_PW="$PW" PERSIST="$P" APP="$APP" node "$ROOT/tests/$s.mjs" > "$P/out.txt" 2>&1 || rc=1
  grep -E "FAIL|passed" "$P/out.txt"
  kill $DEV 2>/dev/null; pkill -f "wrangler dev --local --persist-to $P" 2>/dev/null; pkill -f workerd 2>/dev/null; wait $DEV 2>/dev/null; sleep 2
done
exit $rc
