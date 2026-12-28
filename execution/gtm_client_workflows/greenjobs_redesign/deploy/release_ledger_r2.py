"""GreenJobs release ledger off the container: deploy records + smoke results to and from R2, and a per-env deploy lock.

description: Deploy records are container-local (`.tmp/greenjobs_release/`) and were lost with the container on 7 Dec
    (failure d), so the pipeline pushes them to R2 `greenjobs-backups/release/` as a step and promote pulls them back.
    Two shapes:
    1. `--env <env>` (the pipeline, 7 Dec): `push` uploads `<local>/deploy_record.json` and `<local>/smoke.json` to
       `release/<env>/<name>` (latest) and, with `--sha`, also `release/<env>/<sha>/<name>` (history); `pull --sha`
       fetches the per-sha copies (else the latest) into `<local>`. Each object is read back (sha256 must match).
    2. legacy bare names (`--names staging_A.json ...`): `release/<name>`, staging records only (CUTOVER runbook).
       `--env <env> --names gaia_feed_last_good.json` keeps release.py's last good Gaia feed between CI runs.
    `lock` / `unlock` (with `--env`, `--holder`): an R2 object `release/<env>/deploy.lock` held by one CI run; a lock
    held by another holder and younger than --ttl-min refuses (exit 3). GitHub Actions `concurrency:` per env is the
    primary serialiser (failure b); this lock is only a secondary guard against deploys started outside that group
    (another workflow, a session). It is NOT a mutex: R2 has no compare-and-swap here, so get -> put -> read-back
    leaves a small window in which two writers can both see the lock free; the read-back catches most such races,
    not all. Lock state that cannot be read (any GET failure other than "object not found") fails closed: lock
    refuses (exit 3) and unlock exits 1 without deleting (the --ttl-min expiry still bounds a stuck lock).
    Uses the pinned wrangler (`wrangler r2 object put/get/delete --remote`), the same route as ops/d1_backup.py.
    Re-runs converge (same key, same bytes); a pull never overwrites a local file whose bytes differ unless --force.
inputs: push | pull | lock | unlock; --env; --sha; --local-dir; --names; --holder; --ttl-min; --execute (else prints
    the commands); --force (pull only); env CLOUDFLARE_API_TOKEN (fallback GREENJOBS_CF_TOKEN, GREENJOBS_CF_TOKEN_B)
    and CLOUDFLARE_ACCOUNT_ID (unset = GreenJobs' pinned account), never printed.
outputs: R2 objects greenjobs-backups/release/..., local files, stdout lines, `spend: 0.00` (R2 class A/B operations
    inside the free tier). Exit 0 ok, 1 a command or the read-back failed, 2 input refused, 3 lock held by another run.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dns_flip as F  # noqa: E402

ROOT = Path(__file__).resolve().parents[4]
LOCAL = ROOT / ".tmp/greenjobs_release"
BUCKET_PREFIX = "greenjobs-backups/release"
# The pinned wrangler lives in the PAYLOAD checkout (the workflows `npm ci` there and run this file from main's
# _gate checkout, 15 Dec), so resolve it from GREENJOBS_PAYLOAD_DIR like release.py payload_root(); unset = this repo.
PAYLOAD_ENV = "GREENJOBS_PAYLOAD_DIR"
PAYLOAD_ROOT = Path(os.environ[PAYLOAD_ENV]).resolve() if os.environ.get(PAYLOAD_ENV) else ROOT
WORKER_DIR = PAYLOAD_ROOT / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker"
WRANGLER = ["npx", "--no-install", f"--prefix={WORKER_DIR}", "wrangler"]
NAMES = ("staging_A.json", "staging_B.json")
ENV_NAMES = ("deploy_record.json", "smoke.json")
GAIA_SNAPSHOT = "gaia_feed_last_good.json"  # release.py GAIA_LAST_GOOD: only by --names, latest copy only (no --sha)
LOCK_NAME = "deploy.lock"
ENV_RE = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")

Runner = Callable[[list[str], dict], int]
NOT_FOUND = 44  # runner exit code for "R2 object does not exist" (any other non-zero rc = read failure)
NOT_FOUND_RE = re.compile(r"specified key does not exist|NoSuchKey|object not found|\b10007\b", re.I)


def run_cmd(argv: list[str], env: dict) -> int:
    p = subprocess.run(
        argv,
        env=env,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if p.returncode:
        out = (p.stderr or "") + "\n" + (p.stdout or "")
        if "object" in argv and argv[argv.index("object") + 1] == "get" and NOT_FOUND_RE.search(out):
            return NOT_FOUND
        tail = (p.stderr or p.stdout or "").strip().splitlines()[-3:]
        print("  " + " | ".join(tail))
    return p.returncode


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _json(p: Path) -> dict | None:
    try:
        r = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return r if isinstance(r, dict) else None


def staging_record_ok(p: Path) -> bool:
    r = _json(p)
    return r is not None and str(r.get("env", "")).startswith("staging")


def env_file_ok(p: Path, name: str, env: str, want_sha: str | None) -> bool:
    """deploy_record.json: a record of this env (and sha); smoke.json: a smoke result of this env (and sha)."""
    r = _json(p)
    if r is None or r.get("env") != env:
        return False
    if want_sha and r.get("sha") != want_sha:
        return False
    if name == "smoke.json":
        return "status" in r and isinstance(r.get("checks"), list)
    if name == GAIA_SNAPSHOT:
        return bool(r.get("fetched_at")) and isinstance(r.get("jobs"), list) and bool(r["jobs"])
    return True


def obj(op: str, key: str, path: Path) -> list[str]:
    argv = WRANGLER + ["r2", "object", op, key]
    if op != "delete":
        # absolute: wrangler runs with cwd=ROOT (main's _gate checkout in CI) while --local-dir is relative to the
        # caller's cwd (15 Dec staging run 49534887086: every push FAILed, the lock's tempdir path worked)
        argv += ["--file", str(Path(path).resolve())]
    if op == "put":
        argv += ["--content-type", "application/json"]
    return argv + ["--remote"]


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def lock_verdict(existing: dict | None, holder: str, now: dt.datetime, ttl_min: int) -> str | None:
    """None = this holder may take (or already holds) the lock; else why not. A lock older than ttl_min is stale
    (a runner killed mid-deploy) and is taken over, with the old holder printed."""
    if not existing:
        return None
    if existing.get("holder") == holder:
        return None
    try:
        at = dt.datetime.fromisoformat(str(existing.get("at")).replace("Z", "+00:00"))
    except ValueError:
        return None  # unreadable lock body: treated as stale, the take-over is printed
    age = (now - at).total_seconds() / 60
    if age >= ttl_min:
        return None
    return (
        f"held by {existing.get('holder')!r} (sha {str(existing.get('sha'))[:12]}, {age:.0f} min ago, "
        f"ttl {ttl_min} min): another deploy of this environment is running"
    )


def do_lock(a: argparse.Namespace, runner: Runner, env: dict, td: Path, now: dt.datetime) -> int:
    key = f"{BUCKET_PREFIX}/{a.env}/{LOCK_NAME}"
    back, mine = td / "lock.back", td / "lock.mine"
    if not a.execute:
        print("  " + " ".join(obj("get", key, back)))
        print("  " + " ".join(obj("put" if a.action == "lock" else "delete", key, mine)))
        return 0
    rc_get = runner(obj("get", key, back), env)
    if rc_get == NOT_FOUND:
        existing = None
    elif rc_get == 0 and back.is_file():
        existing = _json(back) or {"holder": None, "at": None}  # present but unparseable: stale, take-over printed
    else:
        msg = f"deploy lock {a.env}: could not read r2://{key} (rc {rc_get}); lock state unknown"
        if a.action == "unlock":
            print(f"ERROR: {msg}; not released. It expires after the {a.ttl_min}-min ttl, or delete it by hand "
                  f"once no deploy of {a.env} is running", file=sys.stderr)
            return 1
        print(f"GATE: {msg}; refusing to deploy (fail closed)", file=sys.stderr)
        return 3
    if a.action == "unlock":
        if existing and existing.get("holder") != a.holder:
            print(f"  lock {a.env}: held by {existing.get('holder')!r}, not ours; left in place")
            return 0
        if existing is None:
            print(f"  lock {a.env}: none held")
            return 0
        ok = runner(obj("delete", key, back), env) == 0
        print(f"  {'ok' if ok else 'FAIL'}: unlock {a.env}")
        return 0 if ok else 1
    why = lock_verdict(existing, a.holder, now, a.ttl_min)
    if why:
        print(f"GATE: deploy lock {a.env} {why}", file=sys.stderr)
        return 3
    if existing and existing.get("holder") != a.holder:
        print(f"  lock {a.env}: stale lock of {existing.get('holder')!r} taken over")
    body = {"env": a.env, "holder": a.holder, "sha": a.sha or "", "at": now.isoformat().replace("+00:00", "Z")}
    mine.write_text(json.dumps(body), encoding="utf-8")
    back.unlink(missing_ok=True)
    ok = (
        runner(obj("put", key, mine), env) == 0
        and runner(obj("get", key, back), env) == 0
        and (_json(back) or {}).get("holder") == a.holder  # read-back: a concurrent writer that won keeps it
    )
    if not ok:
        print(f"GATE: deploy lock {a.env}: could not take it (put/read-back failed or another run won)", file=sys.stderr)
        return 3
    print(f"  ok: lock {a.env} held by {a.holder}")
    return 0


def main(
    argv: list[str] | None = None,
    runner: Runner = run_cmd,
    local: Path = LOCAL,
    environ: dict | None = None,
    now: dt.datetime | None = None,
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=("push", "pull", "lock", "unlock"))
    ap.add_argument("--env", default=None, help="pipeline shape: release/<env>/{deploy_record,smoke}.json")
    ap.add_argument("--sha", default=None, help="with --env: also/only the per-sha copy release/<env>/<sha>/")
    ap.add_argument("--local-dir", type=Path, default=None, help="with --env: default .tmp/greenjobs_release/<env>")
    ap.add_argument("--names", nargs="+", default=None)
    ap.add_argument("--holder", default="", help="lock/unlock: this run's id (e.g. <run_id>-<attempt>)")
    ap.add_argument("--ttl-min", type=int, default=120, help="lock: an older lock is stale")
    ap.add_argument("--execute", action="store_true")
    ap.add_argument(
        "--force",
        action="store_true",
        help="pull: overwrite a local file whose bytes differ",
    )
    ap.add_argument(
        "--allow-absent",
        action="store_true",
        help="pull: an object that R2 reports as NOT FOUND is reported as absent (exit 0) instead of failing; "
        "any other read error still fails",
    )
    a = ap.parse_args(argv)
    if a.env is not None and not ENV_RE.match(a.env):
        print("GATE: --env is a bare environment name", file=sys.stderr)
        return 2
    if a.sha is not None and not SHA_RE.match(a.sha):
        print("GATE: --sha is a full 40-char lowercase sha", file=sys.stderr)
        return 2
    if a.action in ("lock", "unlock") and (not a.env or not a.holder.strip()):
        print("GATE: lock/unlock need --env and --holder", file=sys.stderr)
        return 2
    names = a.names or list(ENV_NAMES if a.env else NAMES)
    if any("/" in n or "\\" in n or not n.endswith(".json") for n in names):
        print("GATE: --names are bare *.json file names", file=sys.stderr)
        return 2
    env = dict(os.environ if environ is None else environ)
    try:
        if a.execute:
            env["CLOUDFLARE_API_TOKEN"] = F.token(env)
            env["CLOUDFLARE_ACCOUNT_ID"] = F.account(env)
    except F.Gate as e:
        print(f"GATE: {e}", file=sys.stderr)
        return 2
    if not a.execute:
        print("DRY RUN: nothing is called. Add --execute to run.")
    with tempfile.TemporaryDirectory() as td_:
        td = Path(td_)
        if a.action in ("lock", "unlock"):
            rc = do_lock(a, runner, env, td, now or utc_now())
            print("spend: 0.00")
            return rc
        ldir = a.local_dir or (local / a.env if a.env else local)
        rc = 0
        for n in names:
            path, back = ldir / n, td / n
            if a.env:
                latest = f"{BUCKET_PREFIX}/{a.env}/{n}"
                per_sha = f"{BUCKET_PREFIX}/{a.env}/{a.sha}/{n}" if a.sha else None
                keys = [k for k in (per_sha, latest) if k] if a.action == "push" else [per_sha or latest]
                valid = lambda p, n=n: env_file_ok(p, n, a.env, a.sha)  # noqa: E731
            else:
                keys = [f"{BUCKET_PREFIX}/{n}"]
                valid = staging_record_ok
            if a.action == "push":
                if not path.is_file() or not valid(path):
                    print(f"GATE: {path} is missing or not a record of the expected env/sha", file=sys.stderr)
                    return 2
                for key in keys:
                    if not a.execute:
                        print("  " + " ".join(obj("put", key, path)) + "\n  " + " ".join(obj("get", key, back)))
                        continue
                    back.unlink(missing_ok=True)
                    ok = (
                        runner(obj("put", key, path), env) == 0
                        and runner(obj("get", key, back), env) == 0
                        and back.is_file()
                        and sha(back) == sha(path)
                    )
                    print(
                        f"  {'ok' if ok else 'FAIL'}: {path.name} -> r2://{key}"
                        + (f" (sha256 {sha(path)[:12]})" if ok else "")
                    )
                    rc = rc or (0 if ok else 1)
            else:
                key = keys[0]
                if not a.execute:
                    print("  " + " ".join(obj("get", key, back)) + f"\n  then -> {path}")
                    continue
                got = runner(obj("get", key, back), env)
                if got == NOT_FOUND and a.allow_absent:
                    # R5: only a typed NotFound is "absent"; a transient read error is never reported as absent
                    back.unlink(missing_ok=True)
                    print(f"  absent: r2://{key} (allow-absent; no local file written)")
                    continue
                ok = got == 0 and back.is_file() and valid(back)
                if ok and path.is_file() and sha(path) != sha(back) and not a.force:
                    print(
                        f"  FAIL: {path} exists with different bytes (re-run with --force to take R2's copy)"
                    )
                    ok = False
                elif ok:
                    ldir.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(back.read_bytes())
                print(
                    f"  {'ok' if ok else 'FAIL'}: r2://{key} -> {path}"
                    + (f" (sha256 {sha(path)[:12]})" if ok else "")
                )
                rc = rc or (0 if ok else 1)
    print("spend: 0.00")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
