#!/usr/bin/env bash
# AFV D1 restore rehearsal: export afv-enquiries to SQL, import it into a scratch SQLite file, and compare row counts per
# table with the source. READ-ONLY on the source: `wrangler d1 export` and `wrangler d1 execute --command "SELECT ..."` only
# read. (Cloudflare: an export can hold other queries on that database until it finishes; seconds at AFV's size.)
# It never writes to D1; the scratch copy is a local file that is deleted at the end (it holds personal data).
#
# usage: bash qa/restore_rehearsal.sh [--remote | --local] [--persist-to <dir>] [--keep]
#   --local (default)  the wrangler dev database (site/.wrangler/state, or --persist-to <dir>)
#   --remote           the production D1 database (needs CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID, D1 read)
#   --keep             keep the scratch export + SQLite file (default: delete both)
# Prints counts only, never row contents. Exit 0 = every table's restored count equals the source count; 1 = mismatch or error.
#
# Real restore (HANDOFF.md "Restore D1"): the same export, then `wrangler d1 create afv-restore-test` and
# `wrangler d1 execute afv-restore-test --remote --file <export.sql>`, compare counts, then delete the scratch DB and the file.
# D1 Time Travel (`wrangler d1 time-travel restore`) restores IN PLACE only, so it is not a rehearsal tool.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SITE="$HERE/../site"
DB=afv-enquiries
MODE=--local; PERSIST=(); KEEP=0
while [ $# -gt 0 ]; do
  case "$1" in
    --remote) MODE=--remote ;;
    --local) MODE=--local ;;
    --persist-to) PERSIST=(--persist-to "$2"); shift ;;
    --keep) KEEP=1 ;;
    *) echo "unknown argument: $1" >&2; exit 1 ;;
  esac
  shift
done
[ "$MODE" = --remote ] && PERSIST=()
WORK="$(mktemp -d "${TMPDIR:-/tmp}/afv-restore.XXXXXX")"
cleanup() { if [ "$KEEP" = 0 ]; then rm -f "$WORK/export.sql" "$WORK/restore.sqlite" "$WORK"/*.log "$WORK"/*.json; rmdir "$WORK" 2>/dev/null || true; else echo "kept: $WORK"; fi; }
trap cleanup EXIT
cd "$SITE"

echo "== export ($MODE) -> scratch file"
npx wrangler d1 export "$DB" "$MODE" "${PERSIST[@]}" --output "$WORK/export.sql" -y >"$WORK/export.log" 2>&1 || { tail -5 "$WORK/export.log" >&2; exit 1; }
echo "   export.sql: $(wc -c <"$WORK/export.sql") bytes"

echo "== import into a scratch SQLite file, then count"
node --no-warnings - "$WORK/export.sql" "$WORK/restore.sqlite" >"$WORK/restored.json" <<'JS'
const { DatabaseSync } = require('node:sqlite');
const fs = require('node:fs');
const [sqlFile, dbFile] = process.argv.slice(2);
const db = new DatabaseSync(dbFile);
db.exec(fs.readFileSync(sqlFile, 'utf8'));
const tables = db.prepare("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '_cf_%' ORDER BY name").all().map((r) => r.name);
const out = {}; for (const t of tables) out[t] = db.prepare(`SELECT COUNT(*) AS n FROM "${t}"`).get().n;
process.stdout.write(JSON.stringify(out));
JS

echo "== source counts ($MODE, SELECT only)"
TABLES="$(node -e 'process.stdout.write(Object.keys(JSON.parse(require("fs").readFileSync(process.argv[1],"utf8"))).join(" "))' "$WORK/restored.json")"
# one row of scalar subqueries (D1 rejects long UNION ALL chains: "too many terms in compound SELECT")
Q=""; for t in $TABLES; do Q="${Q:+$Q, }(SELECT COUNT(*) FROM \"$t\") AS \"$t\""; done; Q="SELECT $Q"
npx wrangler d1 execute "$DB" "$MODE" "${PERSIST[@]}" --json --command "$Q" >"$WORK/source.json" 2>"$WORK/source.log" || { tail -5 "$WORK/source.log" >&2; exit 1; }

node -e '
const fs = require("fs");
const restored = JSON.parse(fs.readFileSync(process.argv[1], "utf8"));
const src = JSON.parse(fs.readFileSync(process.argv[2], "utf8"))[0].results[0];
let bad = 0; console.log("table".padEnd(16), "source".padStart(7), "restored".padStart(9));
for (const t of Object.keys(restored)) { const ok = src[t] === restored[t]; if (!ok) bad++; console.log(t.padEnd(16), String(src[t]).padStart(7), String(restored[t]).padStart(9), ok ? "" : "MISMATCH"); }
console.log(bad ? `RESTORE REHEARSAL FAILED: ${bad} table(s) differ` : `RESTORE REHEARSAL PASSED: ${Object.keys(restored).length} tables, counts match`);
process.exit(bad ? 1 : 0);
' "$WORK/restored.json" "$WORK/source.json"
rm -f "$WORK/export.log" "$WORK/source.log" "$WORK/restored.json" "$WORK/source.json"
