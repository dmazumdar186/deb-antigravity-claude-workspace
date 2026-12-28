#!/usr/bin/env python3
"""Free the sign-in-link cap of the pipeline's own synthetic addresses on staging, before the smoke suite.

Every staging run asks for sign-in links for the same few @example.com addresses. The Worker allows 6 per address in a
rolling 24 h (platform_worker/src/accounts/core.js), so a 7th run in a day failed its smoke with HTTP 429. This step
deletes the `account_login_tokens` rows of exactly those addresses; the Worker's cap itself does not change. The cap is
counted by `email_hash` (not by account id), so that is the key used here. A read-only SELECT then verifies the result.

Inputs:  --env staging-gj (the only one accepted), --payload-dir (checkout of the release sha), --execute.
         environments.json and release.py beside this file; <payload>/<worker_dir>/wrangler.toml.
         With --execute: CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID, GREENJOBS_RELEASE_TARGET=staging-gj, and GitHub
         Actions on main or release/* (release.ci_deploy_problem).
Outputs: plain lines on stdout. Exit 0 = prepared and verified (or a clean dry run); 1 = a database call or the
         verification failed; 2 = refused by a guard, nothing was called.
Dry run is the default and calls nothing. Idempotent: a second run deletes 0 rows and verifies the same.

    python3 staging_prepare.py --env staging-gj --payload-dir .            # dry run
    python3 staging_prepare.py --env staging-gj --payload-dir . --execute  # in greenjobs_cd_staging.yml
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release  # noqa: E402

ONLY_ENV = "staging-gj"
# The exact addresses the pipeline signs in with, and nothing else. A new synthetic sign-in address is added here.
ADDRESSES = (
    "smoke-account@example.com",  # smoke.py ACCOUNT_SMOKE_EMAIL, matrix_signin.py SMOKE_ACCOUNT
    "smoke-browser-ie@example.com",  # smoke.py BROWSER_APPLY_EMAIL, typed by browser_smoke.mjs
    "smoke-browser-uk@example.com",
    "matrix-candidate-del-ie@example.com",  # matrix_signin.py J3-PROFILE-002, staging_write_seed.sql
    "matrix-candidate-del-uk@example.com",
)
SEEDED = {"del_ie": "acct:matrix-candidate-del-ie", "del_uk": "acct:matrix-candidate-del-uk"}
SMOKE_ACCOUNT = ADDRESSES[0]
ADDRESS_RE = re.compile(r"[a-z0-9-]+@example\.com")
UUID_RE = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
TIMEOUT_S = 180


class Refused(Exception):
    """A guard said no; nothing was called."""


class Failed(Exception):
    """A database call or the verification went wrong."""


def email_hash(address: str) -> str:
    """The Worker's cap key: core.js emailHash = sha256('gj-acct|' + trimmed lowercase address)."""
    return hashlib.sha256(f"gj-acct|{address.strip().lower()}".encode()).hexdigest()


def checked_addresses(addresses: tuple[str, ...] = ADDRESSES) -> tuple[str, ...]:
    bad = [a for a in addresses if not ADDRESS_RE.fullmatch(a)]
    if bad or not addresses:
        raise Refused(f"{len(bad)} address(es) on the list are not plain @example.com addresses, or the list is empty")
    return addresses


def _ids(section: dict) -> set[str]:
    return {str(d.get("database_id") or "") for d in section.get("d1_databases") or []}


def target(cfg: dict, env: str, toml: dict) -> tuple[str, str]:
    """(database name, database id) of the staging Worker, or Refused."""
    if env != ONLY_ENV:
        raise Refused(f"--env {env!r}: only {ONLY_ENV} is ever prepared")
    envs = cfg["envs"]
    ec = envs.get(env) or {}
    if ec.get("kind") == "production":
        raise Refused(f"environments.json calls {env} a production environment")
    sections = toml.get("env") or {}
    prod = [n for n, e in envs.items() if e.get("kind") == "production"]
    prod_sections = [sections.get(envs[n].get("wrangler_env") or n) or {} for n in prod]
    prod_ids = {i for s in prod_sections for i in _ids(s)} | {str(envs[n].get("d1_id") or "") for n in prod}
    prod_ids = {i for i in prod_ids if UUID_RE.fullmatch(i)}
    if not prod or not prod_ids:
        raise Refused("no production D1 id found in wrangler.toml, so staging cannot be told apart from production")
    prod_names = {envs[n].get("d1") for n in prod} | {
        d.get("database_name") for s in [toml, *prod_sections] for d in s.get("d1_databases") or []
    }
    name = ec.get("d1")
    bound = (sections.get(ec.get("wrangler_env") or "") or {}).get("d1_databases") or []
    if len(bound) != 1 or bound[0].get("binding") != "DB" or bound[0].get("database_name") != name:
        raise Refused(f"wrangler.toml [env.{ec.get('wrangler_env')}] does not bind exactly one DB named {name!r}")
    db_id = str(bound[0].get("database_id") or "")
    if not name or name in prod_names:
        raise Refused(f"database name {name!r} is a production name")
    if not UUID_RE.fullmatch(db_id):
        raise Refused(f"wrangler.toml has no usable database_id for {env}: {db_id!r}")
    if db_id in prod_ids | _ids(toml):
        raise Refused(f"{env} is bound to a production database id ({db_id})")
    if ec.get("d1_id") and ec["d1_id"] != db_id:
        raise Refused(f"wrangler.toml binds {env} to {db_id}, environments.json d1_id says {ec['d1_id']}")
    return name, db_id


def execute_guard(cfg: dict, env: str, environ: dict) -> None:
    """Refuse to write from anywhere but this pipeline, on this account."""
    if environ.get("CLAUDE_CODE_REMOTE") == "true":
        raise Refused("--execute runs only in GitHub Actions")
    if why := release.ci_deploy_problem(environ):
        raise Refused(why)
    if environ.get("GREENJOBS_RELEASE_TARGET") != env:
        raise Refused(f"GREENJOBS_RELEASE_TARGET must be {env}")
    if not environ.get("CLOUDFLARE_API_TOKEN"):
        raise Refused("CLOUDFLARE_API_TOKEN is not set")
    want = cfg["envs"][env].get("account_id")
    if not want or environ.get("CLOUDFLARE_ACCOUNT_ID") != want:
        raise Refused(f"CLOUDFLARE_ACCOUNT_ID is not environments.json account_id for {env}")


def delete_sql(addresses: tuple[str, ...]) -> str:
    return f"DELETE FROM account_login_tokens WHERE email_hash IN ({_hash_list(addresses)})"


def _hash_list(addresses: tuple[str, ...]) -> str:
    return ", ".join(f"'{email_hash(a)}'" for a in checked_addresses(addresses))


def verify_sql(addresses: tuple[str, ...]) -> str:
    cols = [f"(SELECT count(*) FROM account_login_tokens WHERE email_hash IN ({_hash_list(addresses)})) AS tokens"]
    cols += [f"(SELECT status FROM accounts WHERE id = '{i}') AS {k}" for k, i in SEEDED.items()]
    cols += [f"(SELECT count(*) FROM accounts WHERE email_norm = '{SMOKE_ACCOUNT}') AS smoke"]
    return "SELECT " + ", ".join(cols)


def problems(row: dict) -> list[str]:
    """What the read-back says is wrong (empty = prepared). An absent column is a problem, never a pass."""
    out = []
    if row.get("tokens") != 0:
        out.append(f"{row.get('tokens')!r} sign-in link rows remain for the synthetic addresses, expected 0")
    for key, acct in SEEDED.items():
        if row.get(key) != "active":
            out.append(f"seeded account {acct} is {row.get(key) or 'missing'}, expected active")
    if row.get("smoke") != 1:
        out.append(f"the smoke account exists {row.get('smoke')!r} times, expected 1")
    return out


def d1(name: str, db_id: str, env: str, toml_path: Path, sql: str) -> list[dict]:
    """Run one statement through the Worker's own wrangler config; Failed unless `db_id` is what answered."""
    cmd = ["npx", "wrangler", "d1", "execute", name, "--env", env, "--config", str(toml_path), "--remote", "--command", sql]
    try:
        r = subprocess.run(
            cmd, cwd=toml_path.parent, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=TIMEOUT_S,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Failed(f"wrangler did not run to its end ({type(e).__name__})") from e
    out = f"{r.stdout}\n{r.stderr}"
    if r.returncode != 0:
        tail = " / ".join(x.strip() for x in out.splitlines() if x.strip())[-600:]
        token = os.environ.get("CLOUDFLARE_API_TOKEN")
        raise Failed(f"wrangler exit {r.returncode}: {tail.replace(token, '***') if token else tail}")
    if f"({db_id})" not in out:
        raise Failed(f"wrangler did not report database {db_id}: another database of that name may have answered")
    # without a terminal wrangler prints its own lines first, then the API answer as an indented JSON array
    start = re.search(r"^\[\s*$", r.stdout, re.M)
    try:
        doc = json.JSONDecoder().raw_decode(r.stdout[start.start() :])[0] if start else None
    except ValueError as e:
        raise Failed(f"wrangler's answer is not readable JSON: {e}") from e
    if not isinstance(doc, list) or len(doc) != 1 or not isinstance(doc[0], dict) or doc[0].get("success") is not True:
        raise Failed("wrangler's answer is not one successful result")
    return doc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--env", required=True)
    ap.add_argument("--payload-dir", type=Path, default=Path("."))
    ap.add_argument("--execute", action="store_true", help="write to staging (default: dry run, nothing is called)")
    a = ap.parse_args(argv)
    try:
        cfg = release.load_config()
        toml_path = (a.payload_dir / cfg["worker_dir"] / "wrangler.toml").resolve()
        try:
            toml = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as e:
            raise Refused(f"cannot read the payload's wrangler.toml: {e}") from e
        addresses = checked_addresses()
        name, db_id = target(cfg, a.env, toml)
        print(f"staging prepare: {name} ({db_id}), {len(addresses)} synthetic addresses")
        if not a.execute:
            print(f"DRY RUN: nothing is called. Would run:\n  {delete_sql(addresses)}\n  {verify_sql(addresses)}")
            return 0
        execute_guard(cfg, a.env, dict(os.environ))
        doc = d1(name, db_id, a.env, toml_path, delete_sql(addresses))
        print(f"  deleted sign-in link rows: {(doc[0].get('meta') or {}).get('changes', 'not reported')}")
        rows = d1(name, db_id, a.env, toml_path, verify_sql(addresses))[0].get("results")
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise Failed("the read-back did not return exactly one row")
        if bad := problems(rows[0]):
            raise Failed("; ".join(bad))
    except (Refused, release.GateError) as e:
        print(f"::error::staging prepare refused: {e}")
        return 2
    except Failed as e:
        print(f"::error::staging prepare failed: {e}")
        return 1
    print("  ok: 0 sign-in link rows left, both J3-PROFILE-002 accounts active, smoke account present")
    return 0


if __name__ == "__main__":
    sys.exit(main())
