"""GreenJobs release ledger off the container: staging_A.json / staging_B.json to and from R2 (dry-run by default).

description: The staging records `.tmp/greenjobs_release/staging_{A,B}.json` are container-local (floor walk 1 Dec), and
    Thursday's promote (§2 rows 1, 2, 11) needs them. `push` uploads each present record to R2
    `greenjobs-backups/release/<name>` and reads it back (sha256 must match); `pull` fetches them into
    `.tmp/greenjobs_release/` and checks each is a staging record. Uses the pinned wrangler
    (`wrangler r2 object put/get --remote`), the same route as ops/d1_backup.py. Re-runs converge (same key, same
    bytes); a pull never overwrites a local file whose bytes differ unless --force.
inputs: push | pull; --names (default staging_A.json staging_B.json); --execute (else prints the commands);
    --force (pull only); env CLOUDFLARE_API_TOKEN (fallback GREENJOBS_CF_TOKEN, GREENJOBS_CF_TOKEN_B) and
    CLOUDFLARE_ACCOUNT_ID (unset = GreenJobs' pinned account), never printed.
outputs: R2 objects greenjobs-backups/release/<name> (push), local .tmp/greenjobs_release/<name> (pull), stdout lines,
    `spend: 0.00` (R2 class A/B operations inside the free tier). Exit 0 ok, 1 a command or the read-back failed,
    2 input refused (missing file on push, not a staging record).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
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
WORKER_DIR = ROOT / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker"
WRANGLER = ["npx", "--no-install", f"--prefix={WORKER_DIR}", "wrangler"]
NAMES = ("staging_A.json", "staging_B.json")

Runner = Callable[[list[str], dict], int]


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
        tail = (p.stderr or p.stdout or "").strip().splitlines()[-3:]
        print("  " + " | ".join(tail))
    return p.returncode


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def staging_record_ok(p: Path) -> bool:
    try:
        r = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(r, dict) and str(r.get("env", "")).startswith("staging")


def main(
    argv: list[str] | None = None,
    runner: Runner = run_cmd,
    local: Path = LOCAL,
    environ: dict | None = None,
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=("push", "pull"))
    ap.add_argument("--names", nargs="+", default=list(NAMES))
    ap.add_argument("--execute", action="store_true")
    ap.add_argument(
        "--force",
        action="store_true",
        help="pull: overwrite a local file whose bytes differ",
    )
    a = ap.parse_args(argv)
    if any("/" in n or "\\" in n or not n.endswith(".json") for n in a.names):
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
    rc = 0
    with tempfile.TemporaryDirectory() as td:
        for n in a.names:
            key, path, back = f"{BUCKET_PREFIX}/{n}", local / n, Path(td) / n
            get = WRANGLER + [
                "r2",
                "object",
                "get",
                key,
                "--file",
                str(back),
                "--remote",
            ]
            if a.action == "push":
                if not path.is_file() or not staging_record_ok(path):
                    print(
                        f"GATE: {path} is missing or not a staging record",
                        file=sys.stderr,
                    )
                    return 2
                put = WRANGLER + [
                    "r2",
                    "object",
                    "put",
                    key,
                    "--file",
                    str(path),
                    "--content-type",
                    "application/json",
                    "--remote",
                ]
                if not a.execute:
                    print("  " + " ".join(put) + "\n  " + " ".join(get))
                    continue
                ok = (
                    runner(put, env) == 0
                    and runner(get, env) == 0
                    and back.is_file()
                    and sha(back) == sha(path)
                )
                print(
                    f"  {'ok' if ok else 'FAIL'}: {path.name} -> r2://{key}"
                    + (f" (sha256 {sha(path)[:12]})" if ok else "")
                )
            else:
                if not a.execute:
                    print("  " + " ".join(get) + f"\n  then -> {path}")
                    continue
                ok = (
                    runner(get, env) == 0 and back.is_file() and staging_record_ok(back)
                )
                if ok and path.is_file() and sha(path) != sha(back) and not a.force:
                    print(
                        f"  FAIL: {path} exists with different bytes (re-run with --force to take R2's copy)"
                    )
                    ok = False
                elif ok:
                    local.mkdir(parents=True, exist_ok=True)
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
