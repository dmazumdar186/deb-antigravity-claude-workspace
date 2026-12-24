#!/usr/bin/env bash
# GreenJobs migration build pack: every offline test tier in one command.
# No network, no secrets, no .env needed. Exit 0 only if every tier is green.
set -euo pipefail
ROOT="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
cd "$ROOT"
mkdir -p .tmp
PY="${PYTHON:-python3}"
fail=0

echo "== 1/6 D1 schema: applies twice (idempotent), all upserts compile, migrations 0001..000N apply twice on a fresh DB and on the old schema"
"$PY" - <<'EOF' || fail=1
import re, sqlite3, sys
base = "deliverables/greenjobs_migration_2026-11-06/build/d1/"
c = sqlite3.connect(":memory:")
schema = open(base + "schema.sql", encoding="utf-8").read()
c.executescript(schema); c.executescript(schema)
ups = re.sub(r"--[^\n]*", "", open(base + "upserts.sql", encoding="utf-8").read())
stmts = [s.strip() for s in ups.split(";") if s.strip()]
for s in stmts:
    n = max([int(x) for x in re.findall(r"\?(\d+)", s)] or [0])
    c.execute("EXPLAIN " + s, [None] * n)
import glob
migs = sorted(glob.glob(base + "migrations/*.sql"))
c.isolation_level = None
for m in migs:
    sql = open(m, encoding="utf-8").read()
    for _ in range(2):  # each migration is idempotent and runs as one transaction, as D1 runs a --file
        c.executescript("BEGIN;\n" + sql + "\nCOMMIT;")
c.executescript(schema)
assert c.execute("PRAGMA foreign_key_check").fetchall() == []
# statements for the migration-0002/0003 tables (upserts_0003.sql) compile against the migrated schema
parts = re.split(r"^-- name: (\w+)\s*$", open(base + "upserts_0003.sql", encoding="utf-8").read(), flags=re.M)
named = 0
for name, body in zip(parts[1::2], parts[2::2]):
    s = re.sub(r"--[^\n]*", "", body).strip().rstrip(";")
    n = max([int(x) for x in re.findall(r"\?(\d+)", s)] or [0])
    c.execute("EXPLAIN " + s, [None] * n); named += 1
assert named >= 13, named
# migration-0009 statements (upserts_0009.sql: verbatim source rows, job meta + history, application files / answers / links)
parts8 = re.split(r"^-- name: (\w+)\s*$", open(base + "upserts_0009.sql", encoding="utf-8").read(), flags=re.M)
for name, body in zip(parts8[1::2], parts8[2::2]):
    s = re.sub(r"--[^\n]*", "", body).strip().rstrip(";")
    n = max([int(x) for x in re.findall(r"\?(\d+)", s)] or [0])
    c.execute("EXPLAIN " + s, [None] * n); named += 1
assert named >= 20, named
# the OLD schema (as deployed before 2026-11-20): every migration in order 0001 -> 000N, twice, keeps the data
old = sqlite3.connect(":memory:"); old.isolation_level = None
old.executescript(open("tests/greenjobs_redesign/fixtures/d1/schema_pre_2026-11-20.sql", encoding="utf-8").read())
old.execute("PRAGMA foreign_keys = ON")
old.execute("INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES ('ie:strat:emp-1','ie','strategies','1','Acme','acme','t','t')")
old.execute("""INSERT INTO jobs (id, site, source, source_id, employer_id, title, location, description, status, created_by, created_at, updated_at)
               VALUES ('ie:strat:1','ie','strategies','1','ie:strat:emp-1','Ecologist','Cork','Lead habitat surveys across Munster.','live','import','t','t')""")
names = [m.rsplit("/", 1)[-1] for m in migs]
assert names == sorted(names) and [n[:4] for n in names] == [f"{i:04d}" for i in range(1, len(names) + 1)], names
for _ in range(2):
    for m in migs:
        old.executescript("BEGIN;\n" + open(m, encoding="utf-8").read() + "\nCOMMIT;")
assert old.execute("SELECT id, title FROM jobs").fetchall() == [("ie:strat:1", "Ecologist")]
assert old.execute("PRAGMA foreign_key_check").fetchall() == []
tables = {r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
assert {"job_facets", "job_review", "job_links", "employer_accounts", "alert_meta", "newsletter_subscribers", "accounts", "account_sources", "account_cvs", "account_login_tokens", "account_recoveries", "account_profile_fields", "employer_entitlements", "employer_entitlement_ledger", "employer_source_fields", "job_promotions", "strategies_source_rows", "job_strategies_meta", "job_history", "application_files", "application_answers", "application_accounts"} <= tables, tables
assert "taxonomy_terms" not in tables  # the vocabulary is taxonomy.json only
fcols = [r[1] for r in old.execute("PRAGMA table_info(job_facets)")]
assert {"level", "search_text", "sector_confidence", "sector_method", "source_sectors_json"} <= set(fcols), fcols
print(f"ok: schema x2, {len(stmts)} upserts, {len(migs)} migration(s) x2 + schema again, {named} 0002/0003 statements; "
      f"old schema + {names[0]}..{names[-1]} x2 keeps data")
EOF

echo "== 2/6 import validator + accounts import + reconciliation gate + apply mode + Gaia feed sync + classifier / D1 import + frozen taxonomy + export bot (pytest)"
"$PY" -m pytest -q tests/greenjobs_redesign/test_strategies_import.py tests/greenjobs_redesign/test_strategies_real_headers.py tests/greenjobs_redesign/test_apply_mode_site.py tests/greenjobs_redesign/test_gaia_feed_sync.py tests/greenjobs_redesign/test_d1_classifier_import.py tests/greenjobs_redesign/test_platform_taxonomy.py tests/greenjobs_redesign/test_strategies_export_bot.py tests/greenjobs_redesign/test_strategies_export_bdd.py tests/greenjobs_redesign/test_analytics.py tests/greenjobs_redesign/test_eye_review_fixes.py tests/greenjobs_redesign/test_eye_review_r2.py tests/greenjobs_redesign/test_eye_review_r3.py tests/greenjobs_redesign/test_brand_live.py tests/greenjobs_redesign/test_eye_review_r5.py tests/greenjobs_redesign/test_accounts_import.py tests/greenjobs_redesign/test_parity_gaps.py tests/greenjobs_redesign/test_jobs_applications_history.py || fail=1

echo "== 2b/6 DPA guards: run folder + stale sweep + deletion log, member-data paths, masking, signed marker, CV link -> R2, no member data in the repo (pytest)"
"$PY" -m pytest -q tests/greenjobs_redesign/test_dpa_guards.py tests/greenjobs_redesign/test_strategies_cv_fetch.py tests/greenjobs_redesign/test_repo_member_data.py || fail=1

echo "== 3/6 Worker unit tests + BDD features + D1-rendered board: parity with build_site.py and the E2E deploy gate (node --test)"
node --no-warnings --test 'tests/greenjobs_redesign/platform/*.test.mjs' || fail=1
# js-suites begin
# Every browser-script suite in src/js runs (a new *.test.js is picked up without editing this file), and a suite
# on the required list that has gone missing fails the run instead of being skipped silently.
JS_DIR=deliverables/greenjobs_redesign_2026-09-22/src/js
JS_REQUIRED="live.test.js dashboard.test.js api.test.js main.test.js adbuilder.test.js lib.test.js"
for f in $JS_REQUIRED; do
  [ -f "$JS_DIR/$f" ] || { echo "::error::[js-suites] required suite missing: $f"; fail=1; }
done
(cd "$JS_DIR" && node --test ./*.test.js) || fail=1
# js-suites end

echo "== 4/6 ops: redirects, DNS watcher, probe + incidents, metrics + status page, backups, acceptance, reports"
"$PY" -m pytest -q tests/greenjobs_redesign/ops || fail=1
node --no-warnings --test tests/greenjobs_redesign/ops/redirect_rules.test.mjs || fail=1

echo "== 5/6 static boards + release pipeline: build + validator, sanitiser XSS port, Pages _redirects/_headers/robots, dashboard DOM, release + smoke client"
"$PY" tests/greenjobs_redesign/test_build.py > .tmp/greenjobs_test_build.log 2>&1 && grep "Unit+Integration" .tmp/greenjobs_test_build.log || { tail -20 .tmp/greenjobs_test_build.log; fail=1; }
"$PY" -m pytest -q tests/greenjobs_redesign/test_sanitise_xss.py tests/greenjobs_redesign/test_pages_files.py tests/greenjobs_redesign/test_release_scope_gate.py tests/greenjobs_redesign/smoke || fail=1
node --no-warnings --test tests/greenjobs_redesign/dashboard_dom.test.mjs || fail=1
# Quick match privacy (mandatory): a fresh build from src/ in headless Chromium; the CV text never leaves the device,
# never reaches the URL, and the removed share link stays removed. Missing playwright fails in CI.
"$PY" execution/gtm_client_workflows/greenjobs_redesign/build_site.py --src deliverables/greenjobs_redesign_2026-09-22/src \
  --out .tmp/qjm_privacy_site --edition both \
  --data-fixture deliverables/greenjobs_redesign_2026-09-22/src/data/_fixture.json > .tmp/qjm_privacy_build.log 2>&1 \
  && GREENJOBS_REQUIRE_BROWSER=1 node --no-warnings tests/greenjobs_redesign/quick_match_privacy.test.mjs .tmp/qjm_privacy_site \
  || { tail -20 .tmp/qjm_privacy_build.log; fail=1; }

echo "== 6/6 no candidate data staged"
if git ls-files --cached --others --exclude-standard | grep -E '^deliverables/greenjobs_migration_2026-11-06/.*\.csv$'; then
  echo "FAIL: CSV under the migration deliverable"; fail=1
else echo "ok: no CSV in the migration deliverable"; fi

[ "$fail" -eq 0 ] && echo "ALL GREEN" || { echo "RED"; exit 1; }
