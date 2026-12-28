"""Offline tests for deploy/staging_prepare.py (28 Dec: the 7th staging run of a day got HTTP 429 on its sign-in link).

Run: python3 -m pytest tests/greenjobs_redesign/smoke/test_staging_prepare.py -q
Inputs: the real schema.sql, staging_write_seed.sql, wrangler.toml and environments.json. A stand-in `npx` runs the SQL
on a local SQLite file and prints in wrangler's shape. No network, no Cloudflare. Outputs: pass / fail only.
"""

from __future__ import annotations

import copy
import json
import os
import sqlite3
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
G = ROOT / "execution/gtm_client_workflows/greenjobs_redesign"
sys.path.insert(0, str(G / "deploy"))
import release  # noqa: E402
import staging_prepare as sp  # noqa: E402

SCHEMA = ROOT / "deliverables/greenjobs_migration_2026-11-06/build/d1/schema.sql"
OLD_DB = "0fdfac64-cd0f-47f0-b59e-9ada16d6ec21"  # the account's older database of the same name
FAKE_TOKEN = "fake-token-for-tests"
OTHERS = ("someone@example.com", "matrix-candidate-ie@example.com")

NPX = """#!{py}
import json, os, sqlite3, sys
a = sys.argv[1:]
open(os.environ["FAKE_LOG"], "a").write(json.dumps(a) + "\\n")
if os.environ.get("FAKE_RC"):
    print("authentication failed for", os.environ["CLOUDFLARE_API_TOKEN"], file=sys.stderr)
    sys.exit(int(os.environ["FAKE_RC"]))
con = sqlite3.connect(os.environ["FAKE_DB"])
con.row_factory = sqlite3.Row
cur = con.execute(a[a.index("--command") + 1])
rows = [dict(r) for r in cur.fetchall()]
con.commit()
print(f"Executing on remote database greenjobs-staging ({{os.environ['FAKE_ID']}}):")
print("Executed 1 command in 1.00ms")
print(json.dumps([{{"results": rows, "success": True, "meta": {{"changes": max(cur.rowcount, 0)}}}}], indent=2))
"""


@pytest.fixture()
def cfg():
    return copy.deepcopy(release.load_config())


@pytest.fixture()
def toml():
    return tomllib.loads((G / "platform_worker/wrangler.toml").read_text(encoding="utf-8"))


def _staging_id(toml):
    return toml["env"]["staging-gj"]["d1_databases"][0]["database_id"]


@pytest.fixture()
def db(tmp_path):
    """The real schema and seed, the smoke account, 6 link rows (= the cap) per synthetic address, 6 for two others."""
    path = tmp_path / "staging.db"
    con = sqlite3.connect(path)
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    con.executescript((G / "deploy/staging_write_seed.sql").read_text(encoding="utf-8"))
    at = "2026-12-28T10:00:00Z"
    if not con.execute("SELECT 1 FROM accounts WHERE email_norm = ?", (sp.SMOKE_ACCOUNT,)).fetchone():
        have = {"id": "acct:smoke", "email_norm": sp.SMOKE_ACCOUNT}
        for _, name, typ, notnull, default, _pk in con.execute("PRAGMA table_info(accounts)").fetchall():
            if notnull and default is None and name not in have:
                have[name] = 0 if typ == "INTEGER" else at
        con.execute(f"INSERT INTO accounts ({','.join(have)}) VALUES ({','.join('?' * len(have))})", list(have.values()))
    for a in (*sp.ADDRESSES, *OTHERS):
        for n in range(6):  # account_id stays NULL, as for an address that has no account yet
            con.execute(
                "INSERT INTO account_login_tokens (token_hash, email_hash, purpose, site, expires_at, created_at) "
                "VALUES (?, ?, 'sign_in', 'ie', ?, ?)",
                (f"{a}-{n}", sp.email_hash(a), at, at),
            )
    con.commit()
    con.close()
    return path


@pytest.fixture()
def run(tmp_path, db, cfg, toml):
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "npx").write_text(NPX.format(py=sys.executable), encoding="utf-8")
    (fake / "npx").chmod(0o755)
    log = tmp_path / "calls"

    def go(*args, **over):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "GITHUB", "CLOUDFLARE", "GREENJOBS"))}
        env |= {"PATH": f"{fake}:{os.environ['PATH']}", "FAKE_DB": str(db), "FAKE_LOG": str(log)}
        env |= {"FAKE_ID": _staging_id(toml), "GITHUB_ACTIONS": "true", "GITHUB_REF": "refs/heads/main"}
        env |= {"GREENJOBS_RELEASE_TARGET": "staging-gj", "CLOUDFLARE_API_TOKEN": FAKE_TOKEN}
        env |= {"CLOUDFLARE_ACCOUNT_ID": cfg["envs"]["staging-gj"]["account_id"], **over}
        r = subprocess.run(
            [sys.executable, str(G / "deploy/staging_prepare.py"), "--payload-dir", str(ROOT), *(args or ("--env", "staging-gj", "--execute"))],
            env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=60,
        )  # fmt: skip
        r.calls = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
        return r

    return go


def _links(db) -> dict:
    con = sqlite3.connect(db)
    n = {a: con.execute("SELECT count(*) FROM account_login_tokens WHERE email_hash = ?", (sp.email_hash(a),)).fetchone()[0]
         for a in (*sp.ADDRESSES, *OTHERS)}  # fmt: skip
    con.close()
    return n


def _sql(db, statement):
    con = sqlite3.connect(db)
    con.execute(statement)
    con.commit()
    con.close()


# ── what is reset is what the Worker counts ─────────────────────────────────


def test_the_key_is_the_one_the_worker_counts():
    core = (G / "platform_worker/src/accounts/core.js").read_text(encoding="utf-8")
    assert "sha256Hex(`gj-acct|${String(email).trim().toLowerCase()}`)" in core
    assert sp.email_hash(" Smoke-Account@Example.com ") == sp.email_hash("smoke-account@example.com")


def test_the_list_is_exactly_the_five_addresses_the_pipeline_signs_in_with():
    assert len(sp.ADDRESSES) == 5 and all(a.endswith("@example.com") for a in sp.ADDRESSES)
    smoke = (G / "deploy/smoke.py").read_text(encoding="utf-8")
    seed = (G / "deploy/staging_write_seed.sql").read_text(encoding="utf-8")
    assert sp.SMOKE_ACCOUNT in smoke and "smoke-browser-" in smoke
    for site in ("ie", "uk"):
        assert f"matrix-candidate-del-{site}@example.com" in seed and sp.SEEDED[f"del_{site}"] in seed


@pytest.mark.parametrize("bad", ["a@greenjobs.ie", "a@example.com.evil.ie", "a'@example.com", "%@example.com", ""])
def test_any_other_address_is_refused(bad):
    with pytest.raises(sp.Refused):
        sp.delete_sql((*sp.ADDRESSES, bad))


def test_an_empty_list_is_refused():
    with pytest.raises(sp.Refused):
        sp.delete_sql(())


# ── the run ─────────────────────────────────────────────────────────────────


def test_execute_clears_only_the_synthetic_addresses_and_verifies(run, db):
    r = run()
    assert r.returncode == 0, r.stdout + r.stderr
    n = _links(db)
    assert [n[a] for a in sp.ADDRESSES] == [0] * 5 and [n[a] for a in OTHERS] == [6, 6]
    assert "deleted sign-in link rows: 30" in r.stdout and len(r.calls) == 2
    for c in r.calls:
        assert c[:4] == ["wrangler", "d1", "execute", "greenjobs-staging"] and "--remote" in c and "--json" not in c
        assert c[c.index("--env") + 1] == "staging-gj" and c[c.index("--config") + 1].endswith("platform_worker/wrangler.toml")
    assert r.calls[1][-1].startswith("SELECT ")
    assert "@" not in r.stdout and FAKE_TOKEN not in r.stdout + r.stderr


def test_a_second_run_is_a_clean_no_op(run):
    assert run().returncode == 0
    r = run()
    assert r.returncode == 0 and "deleted sign-in link rows: 0" in r.stdout


def test_dry_run_is_the_default_and_calls_nothing(run, db):
    r = run("--env", "staging-gj")
    assert r.returncode == 0 and "DRY RUN" in r.stdout and not r.calls and set(_links(db).values()) == {6}


def test_another_database_of_the_same_name_fails(run):
    r = run(FAKE_ID=OLD_DB)
    assert r.returncode == 1 and "did not report database" in r.stdout and len(r.calls) == 1


def test_a_wrangler_failure_fails_without_printing_the_token(run):
    r = run(FAKE_RC="3")
    assert r.returncode == 1 and "wrangler exit 3" in r.stdout and FAKE_TOKEN not in r.stdout + r.stderr


@pytest.mark.parametrize(
    ("statement", "says"),
    [
        ("DELETE FROM accounts WHERE id = 'acct:matrix-candidate-del-ie'", "acct:matrix-candidate-del-ie is missing"),
        ("UPDATE accounts SET status = 'deleted' WHERE id = 'acct:matrix-candidate-del-uk'", "del-uk is deleted"),
        ("DELETE FROM accounts WHERE email_norm = 'smoke-account@example.com'", "the smoke account exists 0 times"),
        (
            "CREATE TRIGGER t BEFORE DELETE ON account_login_tokens BEGIN SELECT RAISE(IGNORE); END",
            "30 sign-in link rows remain",
        ),
    ],
)
def test_a_wrong_read_back_fails(run, db, statement, says):
    _sql(db, "PRAGMA foreign_keys = OFF")
    _sql(db, statement)
    r = run()
    assert r.returncode == 1 and says in r.stdout, r.stdout + r.stderr


def test_an_absent_column_is_never_a_pass():
    assert len(sp.problems({})) == 4


# ── guards ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("env", ["production", "staging", "staging-gj-uk", ""])
def test_every_other_environment_is_refused(run, env):
    r = run("--env", env, "--execute")
    assert r.returncode == 2 and not r.calls


@pytest.mark.parametrize(
    "over",
    [
        {"GITHUB_ACTIONS": "false"},
        {"GITHUB_REF": "refs/heads/claude/x"},
        {"CLAUDE_CODE_REMOTE": "true"},
        {"GREENJOBS_RELEASE_TARGET": "production"},
        {"CLOUDFLARE_ACCOUNT_ID": "0" * 32},
        {"CLOUDFLARE_API_TOKEN": ""},
    ],
)
def test_execute_is_refused_outside_the_staging_job(run, over):
    r = run(**over)
    assert r.returncode == 2 and not r.calls, r.stdout


@pytest.mark.parametrize("env", ["production", "staging"])
def test_target_accepts_no_other_environment_even_with_a_valid_binding(cfg, toml, env):
    with pytest.raises(sp.Refused, match="only staging-gj"):
        sp.target(cfg, env, toml)


def _prod_id(toml):
    return toml["env"]["production"]["d1_databases"][0]["database_id"]


def _set(toml, **kw):
    toml["env"]["staging-gj"]["d1_databases"][0].update(kw)


@pytest.mark.parametrize(
    "break_it",
    [
        lambda c, t: _set(t, database_id=_prod_id(t)),
        lambda c, t: _set(t, database_id="REPLACE_WITH_D1_ID"),
        lambda c, t: _set(t, database_name="greenjobs"),
        lambda c, t: c["envs"]["staging-gj"].update(d1="greenjobs") or _set(t, database_name="greenjobs"),
        lambda c, t: t["env"]["staging-gj"]["d1_databases"].append({"binding": "DB2"}),
        lambda c, t: t["env"].pop("production") and c["envs"]["production"].pop("d1_id", None),
        lambda c, t: c["envs"]["staging-gj"].update(d1_id=OLD_DB),
        lambda c, t: c["envs"]["production"].update(d1_id=_staging_id(t)),
        lambda c, t: c["envs"]["staging-gj"].update(kind="production"),
    ],
    ids=["prod-id", "placeholder", "toml-prod-name", "both-prod-name", "two-dbs", "prod-unknown", "d1_id-differs",
         "d1_id-is-prod", "kind-prod"],
)  # fmt: skip
def test_target_refuses(cfg, toml, break_it):
    assert sp.target(cfg, "staging-gj", toml) == ("greenjobs-staging", _staging_id(toml))
    break_it(cfg, toml)
    with pytest.raises(sp.Refused):
        sp.target(cfg, "staging-gj", toml)
