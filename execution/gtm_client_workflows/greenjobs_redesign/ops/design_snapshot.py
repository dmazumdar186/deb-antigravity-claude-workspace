"""Dated design screenshots for the Fri 27 Nov sign-off (Proposal: ProdCraft "keeps dated screenshots" of the test boards).

description: One command. Serves the built boards (the same build the test boards greenjobs-stg-ie / -uk show) on a
  local port, runs capture_states.mjs into <out-root>/greenjobs_design_signoff_<YYYY-MM-DD>/, writes manifest.json
  there (date, git sha of the build, test-board URLs, each PNG with bytes and sha256), and appends one line to
  <state>/design_snapshots.jsonl (date, folder, PNG count, git sha). The PNGs never go into the repo: --out-root
  must be outside the git checkout. Upload the folder to GreenJobs' R2 once storage is open, or keep it in the
  operator's archive until then (RUNBOOK).
inputs: --date YYYY-MM-DD (default today UTC), --out-root DIR (default ~/greenjobs_archive), --site DIR (built
  boards), --port N, --state-dir DIR
outputs: the dated folder with PNGs + manifest.json; one log line; exit 1 if any capture failed or no PNG was made
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from datetime import date
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common as C  # noqa: E402

GJ = Path(__file__).resolve().parents[1]
REPO = C.REPO
DEFAULT_SITE = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "site"
TEST_BOARDS = [
    "https://greenjobs-stg-ie.pages.dev/ie/",
    "https://greenjobs-stg-uk.pages.dev/uk/",
]

Capture = Callable[[Path, Path, int], int]


def folder_for(out_root: Path, day: date) -> Path:
    return out_root / f"greenjobs_design_signoff_{day.isoformat()}"


def capture_live(site: Path, out: Path, port: int) -> int:
    """Serve `site` on 127.0.0.1:port, run capture_states.mjs, stop the server. Returns node's exit code."""
    srv = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "http.server",
            str(port),
            "--bind",
            "127.0.0.1",
            "--directory",
            str(site),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        time.sleep(1.0)
        r = subprocess.run(
            ["node", str(GJ / "capture_states.mjs"), str(site), str(out), str(port)],
            stdin=subprocess.DEVNULL,
            check=False,
        )
        return r.returncode
    finally:
        srv.terminate()
        srv.wait(timeout=10)


def git_sha() -> str:
    r = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return r.stdout.strip() or "unknown"


def snapshot(
    day: date,
    out_root: Path,
    site: Path,
    port: int,
    state: Path,
    capture: Capture = capture_live,
) -> dict:
    root = out_root.expanduser().resolve()
    if root == REPO or REPO in root.parents:
        raise ValueError(
            "--out-root must be outside the git checkout (screenshots are never committed)"
        )
    out = folder_for(root, day)
    out.mkdir(parents=True, exist_ok=True)
    code = capture(site, out, port)
    pngs = sorted(out.glob("*.png"))
    sha = git_sha()
    manifest = {
        "date": day.isoformat(),
        "build_git_sha": sha,
        "test_boards": TEST_BOARDS,
        "files": [
            {
                "name": p.name,
                "bytes": p.stat().st_size,
                "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            }
            for p in pngs
        ],
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=1) + "\n", encoding="utf-8"
    )
    row = {
        "at": C.now_iso(),
        "date": day.isoformat(),
        "folder": out.name,
        "pngs": len(pngs),
        "build_git_sha": sha,
        "ok": code == 0 and bool(pngs),
    }
    C.append_jsonl(Path(state) / "design_snapshots.jsonl", row)
    return {**row, "path": str(out)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--date", default=C.now_iso()[:10])
    ap.add_argument("--out-root", type=Path, default=Path.home() / "greenjobs_archive")
    ap.add_argument("--site", type=Path, default=DEFAULT_SITE)
    ap.add_argument("--port", type=int, default=8743)
    ap.add_argument("--state-dir", type=Path, default=C.STATE_DIR)
    a = ap.parse_args(argv)
    try:
        r = snapshot(
            date.fromisoformat(a.date), a.out_root, a.site, a.port, a.state_dir
        )
    except ValueError as e:
        print(f"design_snapshot: {e}", file=sys.stderr)
        return 2
    print(
        f"design_snapshot {r['date']}: {r['pngs']} PNG(s) in {r['path']} (build {r['build_git_sha'][:12]}); "
        f"{'ok' if r['ok'] else 'FAILED'}"
    )
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
