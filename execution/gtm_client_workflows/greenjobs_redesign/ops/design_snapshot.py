"""Dated design screenshots for the Fri 27 Nov sign-off (Proposal: ProdCraft "keeps dated screenshots" of the test boards).

description: One command. By default it captures the two test boards Keith was given (keith_pack_2026-11-20/
  QUESTIONS_FOR_KEITH.txt: https://greenjobs-stg-ie.pages.dev/ie/ and https://greenjobs-stg-uk.pages.dev/uk/) with
  ops/capture_boards.mjs (1440 light, 1440 dark, 390; full page) into
  <out-root>/greenjobs_design_signoff_<YYYY-MM-DD>/. For each board, manifest.json records the deployed version: the
  boards expose no version header or file, so it records the fetch time, HTTP status, ETag, Last-Modified, CF-Ray
  and the sha256 of the page HTML. It also records each PNG's bytes and sha256. One line goes to
  <state>/design_snapshots.jsonl. --local captures the local build with capture_states.mjs instead (fallback when
  the test boards are unreachable; the manifest then records the git sha). The PNGs never go into the repo:
  --out-root must be outside the git checkout. Upload the folder to GreenJobs' R2 once storage is open (RUNBOOK 2.2).
inputs: --date YYYY-MM-DD (default today UTC), --out-root DIR (default ~/greenjobs_archive), --local [--site DIR
  --port N], --state-dir DIR
outputs: the dated folder with PNGs + manifest.json; one log line; exit 1 if any capture failed or no PNG was made
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common as C  # noqa: E402

GJ = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
REPO = C.REPO
DEFAULT_SITE = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "site"
TEST_BOARDS = [
    "https://greenjobs-stg-ie.pages.dev/ie/",
    "https://greenjobs-stg-uk.pages.dev/uk/",
]

Capture = Callable[[Path], int]
Fetch = Callable[[str], dict[str, Any]]


def folder_for(out_root: Path, day: date) -> Path:
    return out_root / f"greenjobs_design_signoff_{day.isoformat()}"


def fetch_meta(url: str) -> dict[str, Any]:
    """What identifies the deployed version: the boards expose none, so headers + a hash of the HTML, with the time."""
    at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    req = urllib.request.Request(
        url, headers={"User-Agent": "GreenJobs-signoff-snapshot/1.0"}
    )
    try:
        with urllib.request.urlopen(
            req, timeout=30
        ) as r:  # noqa: S310 (https test-board URLs only)
            body = r.read()
            h = r.headers
            return {
                "url": url,
                "fetched_at": at,
                "status": r.status,
                "version": h.get("X-GJ-Version"),
                "etag": h.get("ETag"),
                "last_modified": h.get("Last-Modified"),
                "cf_ray": h.get("CF-Ray"),
                "html_sha256": hashlib.sha256(body).hexdigest(),
            }
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return {"url": url, "fetched_at": at, "status": None, "error": type(e).__name__}


def capture_remote(out: Path, urls: list[str] = TEST_BOARDS) -> int:
    r = subprocess.run(
        ["node", str(HERE / "capture_boards.mjs"), str(out), *urls],
        stdin=subprocess.DEVNULL,
        check=False,
    )
    return r.returncode


def capture_local(out: Path, site: Path = DEFAULT_SITE, port: int = 8743) -> int:
    """--local fallback: serve the build on 127.0.0.1:port and run capture_states.mjs."""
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
    state: Path,
    capture: Capture | None = None,
    *,
    local: bool = False,
    fetch: Fetch = fetch_meta,
) -> dict:
    root = out_root.expanduser().resolve()
    if root == REPO or REPO in root.parents:
        raise ValueError(
            "--out-root must be outside the git checkout (screenshots are never committed)"
        )
    out = folder_for(root, day)
    out.mkdir(parents=True, exist_ok=True)
    capture = capture or (capture_local if local else capture_remote)
    boards = [] if local else [fetch(u) for u in TEST_BOARDS]
    code = capture(out)
    pngs = sorted(out.glob("*.png"))
    manifest = {
        "date": day.isoformat(),
        "source": "local build (--local fallback)" if local else "test boards",
        "test_boards": TEST_BOARDS,
        "deployed": boards,  # per board: fetch time, status, ETag / Last-Modified / CF-Ray, html sha256
        "build_git_sha": git_sha() if local else None,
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
    reached = local or all(b.get("status") == 200 for b in boards)
    row = {
        "at": C.now_iso(),
        "date": day.isoformat(),
        "folder": out.name,
        "pngs": len(pngs),
        "source": manifest["source"],
        "ok": code == 0 and bool(pngs) and reached,
    }
    C.append_jsonl(Path(state) / "design_snapshots.jsonl", row)
    return {**row, "path": str(out)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--date", default=C.now_iso()[:10])
    ap.add_argument("--out-root", type=Path, default=Path.home() / "greenjobs_archive")
    ap.add_argument(
        "--local",
        action="store_true",
        help="fallback: capture the local build, not the test boards",
    )
    ap.add_argument("--site", type=Path, default=DEFAULT_SITE)
    ap.add_argument("--port", type=int, default=8743)
    ap.add_argument("--state-dir", type=Path, default=C.STATE_DIR)
    a = ap.parse_args(argv)
    cap = (lambda out: capture_local(out, a.site, a.port)) if a.local else None
    try:
        r = snapshot(
            date.fromisoformat(a.date), a.out_root, a.state_dir, cap, local=a.local
        )
    except ValueError as e:
        print(f"design_snapshot: {e}", file=sys.stderr)
        return 2
    print(
        f"design_snapshot {r['date']} ({r['source']}): {r['pngs']} PNG(s) in {r['path']}; "
        f"{'ok' if r['ok'] else 'FAILED'}"
    )
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
