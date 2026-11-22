"""GreenJobs staging rollback drill: deploy the previous staging version with deploy/rollback.sh, smoke, roll forward.

description: STAGING ONLY (hard-coded --env staging; GREENJOBS_RELEASE_TARGET=staging). Times each phase:
  (1) rollback.sh --execute with a record whose `previous` is the prior staging release (Worker + both Pages
  projects), (2) the UK extra Worker, which rollback.sh does not cover, rolled by `wrangler rollback --env
  staging-uk` (drill gap), (3) convergence: /api/health reports the target Worker version on both editions and
  the board hosts serve the target Pages deployment, (4) HTTP smoke (health, D1, job list API, board home, job
  list, a job page, per edition), then the same in reverse (roll forward). Writes a JSON log; never prints secrets
  (CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID come from the environment).
inputs: --back RECORD.json --forward RECORD.json --uk-back VERSION --uk-forward VERSION --expect-back SHA
  --expect-forward SHA [--ledger-dir DIR] [--out FILE] [--execute]
outputs: JSON drill log (--out); exit 1 if any phase fails. Without --execute: rollback.sh dry run only.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = "execution/gtm_client_workflows/greenjobs_redesign"
WORKER = {
    "ie": "https://greenjobs-platform-staging.debanjan186.workers.dev",
    "uk": "https://greenjobs-platform-staging-uk.debanjan186.workers.dev",
}
BOARD = {
    "ie": "https://greenjobs-stg-ie.pages.dev",
    "uk": "https://greenjobs-stg-uk.pages.dev",
}
WRANGLER = ["npx", "--no-install", f"--prefix={HERE}/platform_worker", "wrangler"]


def get(url: str) -> tuple[int, str]:
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "greenjobs-rollback-drill/1.0",
                "Cache-Control": "no-cache",
            },
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read(300_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(2000).decode("utf-8", "replace")
    except Exception as e:  # recorded as a failed probe, never swallowed
        return 0, type(e).__name__


def run(argv: list[str], env: dict[str, str]) -> tuple[int, str]:
    p = subprocess.run(
        argv,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return p.returncode, (p.stdout + p.stderr)[-3000:]


def health(site: str) -> dict:
    code, body = get(f"{WORKER[site]}/api/health?drill={time.time()}")
    try:
        return {"code": code, **json.loads(body)}
    except ValueError:
        return {"code": code}


def wait_versions(
    want: dict[str, str], timeout: float = 180
) -> tuple[bool, float, dict]:
    t0 = time.perf_counter()
    last = {}
    while time.perf_counter() - t0 < timeout:
        last = {s: (health(s).get("version") or {}).get("release") for s in WORKER}
        if all(last[s] == want[s] for s in want):
            return True, time.perf_counter() - t0, last
        time.sleep(3)
    return False, time.perf_counter() - t0, last


def pages_current(project: str) -> str | None:
    tok, acct = os.environ.get("CLOUDFLARE_API_TOKEN"), os.environ.get(
        "CLOUDFLARE_ACCOUNT_ID"
    )
    req = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{acct}/pages/projects/{project}",
        headers={"Authorization": f"Bearer {tok}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read())
        return ((d.get("result") or {}).get("canonical_deployment") or {}).get("id")
    except Exception as e:
        return f"error:{type(e).__name__}"


def smoke() -> dict:
    checks = {}
    for s in ("ie", "uk"):
        h = health(s)
        checks[f"health[{s}]"] = (
            h.get("code") == 200
            and h.get("ok") is True
            and (h.get("d1") or {}).get("reachable") is True
        )
        code, body = get(f"{WORKER[s]}/api/jobs?limit=500")
        try:
            jobs = json.loads(body).get("jobs", [])
        except ValueError:
            jobs = []
        checks[f"api_jobs[{s}]"] = code == 200 and len(jobs) > 0
        checks[f"board_home[{s}]"] = get(f"{BOARD[s]}/{s}/")[0] == 200
        code, body = get(f"{BOARD[s]}/{s}/jobs/")
        checks[f"board_list[{s}]"] = code == 200 and "/jobs/" in body
        if jobs:
            _, src, n = jobs[0]["id"].split(":", 2)
            pid = n if src == "strat" else f"{src}-{n}"
            code, body = get(f"{BOARD[s]}/{s}/jobs/{pid}/")
            checks[f"job_page[{s}]"] = code == 200 and "JobPosting" in body
    return {"pass": all(checks.values()), "checks": checks}


def phase(
    name: str,
    record: Path,
    uk_version: str,
    expect_sha: str,
    ledger: str,
    execute: bool,
    log: dict,
) -> bool:
    env = dict(os.environ)
    env["GREENJOBS_RELEASE_TARGET"] = "staging"
    env["GREENJOBS_LEDGER_DIR"] = ledger
    argv = [
        "bash",
        f"{HERE}/deploy/rollback.sh",
        "--env",
        "staging",
        "--record",
        str(record),
    ] + (["--execute"] if execute else [])
    p: dict = {}
    t0 = time.perf_counter()
    code, out = run(argv, env)
    p["rollback_sh_s"] = round(time.perf_counter() - t0, 1)
    p["rollback_sh_exit"] = code
    p["rollback_sh_tail"] = out[-1200:]
    if not execute:
        log[name] = p
        return code == 0
    t1 = time.perf_counter()
    c2, out2 = run(
        [
            *WRANGLER,
            "rollback",
            uk_version,
            "--message",
            f"drill {name}",
            "--yes",
            "--config",
            f"{HERE}/platform_worker/wrangler.toml",
            "--env",
            "staging-uk",
        ],
        env,
    )
    p["uk_worker_rollback_s"] = round(time.perf_counter() - t1, 1)
    p["uk_worker_rollback_exit"] = c2
    p["uk_worker_rollback_tail"] = out2[-600:]
    ok, waited, seen = wait_versions({"ie": expect_sha, "uk": expect_sha})
    p["converged"] = ok
    p["converge_wait_s"] = round(waited, 1)
    p["health_release_seen"] = seen
    p["pages_canonical"] = {
        s: pages_current(f"greenjobs-stg-{s}") for s in ("ie", "uk")
    }
    p["time_to_previous_s"] = round(time.perf_counter() - t0, 1)
    t2 = time.perf_counter()
    p["smoke"] = smoke()
    p["smoke_s"] = round(time.perf_counter() - t2, 1)
    p["total_s"] = round(time.perf_counter() - t0, 1)
    log[name] = p
    return code == 0 and c2 == 0 and ok and p["smoke"]["pass"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--back", type=Path, required=True)
    ap.add_argument("--forward", type=Path, required=True)
    ap.add_argument("--uk-back", required=True)
    ap.add_argument("--uk-forward", required=True)
    ap.add_argument("--expect-back", required=True)
    ap.add_argument("--expect-forward", required=True)
    ap.add_argument(
        "--ledger-dir", default=str(ROOT / ".tmp/greenjobs_release/staging-drill")
    )
    ap.add_argument("--out", type=Path)
    ap.add_argument("--execute", action="store_true")
    a = ap.parse_args()
    log: dict = {
        "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "execute": a.execute,
        "before": {s: health(s).get("version") for s in WORKER},
    }
    ok1 = phase(
        "rollback", a.back, a.uk_back, a.expect_back, a.ledger_dir, a.execute, log
    )
    ok2 = phase(
        "roll_forward",
        a.forward,
        a.uk_forward,
        a.expect_forward,
        a.ledger_dir,
        a.execute,
        log,
    )
    log["after"] = {s: health(s).get("version") for s in WORKER}
    log["ended"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    log["pass"] = ok1 and ok2
    txt = json.dumps(log, indent=2)
    print(txt)
    if a.out:
        a.out.write_text(txt + "\n", encoding="utf-8")
    return 0 if log["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
