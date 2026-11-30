"""GreenJobs read-only boards mirror on Vercel (continuity layer public_boards.backups[1]); dry run by default.

description: Builds the static boards with build_site.py (noindex), injects a "Temporary read-only copy" banner with
  mailto contact text only, drops _headers/_redirects (Cloudflare-only), and deploys the tree to the Vercel project
  greenjobs-mirror through the Vercel REST API (vercel.app URL only, no domain). Idempotent: files upload by sha1
  (Vercel dedupes) and the project is created only when absent. Dry run builds and lists; --live uploads + deploys.
inputs: [--live] [--project greenjobs-mirror] [--out .tmp/mirror_site] [--evidence PATH]; env (live): VERCEL_GREENJOBS_MIRROR_TOKEN, else VERCEL_TOKEN (a proxy-injected api.vercel.com secret overrides either)
outputs: <out>/ static tree; Vercel deployment (live); evidence JSON (live, with --evidence): statuses and counts only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BUILD = HERE.parent / "build_site.py"
API = "https://api.vercel.com"
BANNER = (
    '<div id="gj-mirror-banner" style="position:sticky;top:0;z-index:99999;background:#fff3cd;color:#333;'
    'padding:10px 16px;text-align:center;font:600 15px/1.4 system-ui,sans-serif;border-bottom:2px solid #e0a800">'
    "Temporary read-only copy. To apply or get in touch, email "
    '<a href="mailto:info@greenjobs.ie">info@greenjobs.ie</a> (Ireland) or '
    '<a href="mailto:info@greenjobs.co.uk">info@greenjobs.co.uk</a> (UK).</div>'
)
SKIP = {"_headers", "_redirects", ".greenjobs-build-ok"}


def build(out: Path) -> None:
    r = subprocess.run(
        [
            sys.executable,
            str(BUILD),
            "--edition",
            "both",
            "--out",
            str(out),
            "--board-site",
            "ie",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
        cwd=ROOT,
    )
    if r.returncode:
        raise SystemExit(f"build failed: {r.stdout[-300:]}{r.stderr[-300:]}")


def inject(out: Path) -> int:
    n = 0
    for p in out.rglob("*.html"):
        t = p.read_text(encoding="utf-8")
        if "gj-mirror-banner" in t:
            continue
        t2 = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + BANNER, t, count=1)
        if t2 != t:
            p.write_text(t2, encoding="utf-8")
            n += 1
    return n


def files(out: Path) -> list[Path]:
    return sorted(p for p in out.rglob("*") if p.is_file() and p.name not in SKIP)


def call(
    tok: str,
    method: str,
    path: str,
    body: bytes | None = None,
    headers: dict | None = None,
) -> tuple[int, dict]:
    h = {"Authorization": f"Bearer {tok}", **(headers or {})}
    if body is not None and "Content-Type" not in h:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(API + path, data=body, method=method, headers=h)
    # bounded retry: timeouts, connection drops and 5xx (uploads are sha-deduped, so a resend is safe)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            raw = e.read()
            if e.code >= 500 and attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, {"error": raw[:200].decode("utf-8", "replace")}
        except (TimeoutError, urllib.error.URLError, ConnectionError) as e:
            if attempt == 2:
                raise SystemExit(
                    f"{method} {path.split('?')[0]} failed after 3 tries: {type(e).__name__}"
                )
            time.sleep(5 * (attempt + 1))
    raise SystemExit("unreachable")


def deploy(tok: str, project: str, out: Path) -> dict:
    code, _ = call(tok, "GET", f"/v9/projects/{project}")
    if code == 404:
        code, js = call(
            tok, "POST", "/v10/projects", json.dumps({"name": project}).encode()
        )
        if code >= 300:
            raise SystemExit(f"project create failed: {code} {js.get('error')}")
    elif code >= 300:
        raise SystemExit(f"project lookup failed: {code}")
    # a vercel.json header keeps the mirror noindex even if a page lost its meta
    manifest, cfg = [], {
        "headers": [
            {
                "source": "/(.*)",
                "headers": [{"key": "X-Robots-Tag", "value": "noindex, nofollow"}],
            }
        ]
    }
    blobs = {}
    for p in files(out):
        data = p.read_bytes()
        sha = hashlib.sha1(
            data
        ).hexdigest()  # noqa: S324  (Vercel's file digest, not security)
        blobs[sha] = data
        manifest.append(
            {"file": p.relative_to(out).as_posix(), "sha": sha, "size": len(data)}
        )
    for sha, data in blobs.items():
        c, js = call(
            tok,
            "POST",
            "/v2/files",
            data,
            {
                "Content-Type": "application/octet-stream",
                "x-vercel-digest": sha,
                "Content-Length": str(len(data)),
            },
        )
        if c >= 300:
            raise SystemExit(f"file upload failed: {c} {js.get('error')}")
    body = {
        "name": project,
        "project": project,
        "target": "production",
        "files": manifest,
        "projectSettings": {"framework": None},
        "meta": {"purpose": "greenjobs read-only mirror"},
    }
    body["files"].append(
        {
            "file": "vercel.json",
            "sha": hashlib.sha1(json.dumps(cfg).encode()).hexdigest(),
            "size": len(json.dumps(cfg)),
        }
    )  # noqa: S324
    call(
        tok,
        "POST",
        "/v2/files",
        json.dumps(cfg).encode(),
        {
            "Content-Type": "application/octet-stream",
            "x-vercel-digest": body["files"][-1]["sha"],
        },
    )
    c, js = call(tok, "POST", "/v13/deployments?forceNew=1", json.dumps(body).encode())
    if c >= 300:
        raise SystemExit(f"deploy failed: {c} {js.get('error')}")
    return js


def probe(url: str) -> dict:
    res = {}
    for ed in ("ie", "uk"):
        try:
            with urllib.request.urlopen(f"{url}/{ed}/", timeout=60) as r:
                res[ed] = {
                    "status": r.status,
                    "banner": "Temporary read-only copy"
                    in r.read().decode("utf-8", "replace"),
                }
        except urllib.error.HTTPError as e:
            res[ed] = {"status": e.code, "banner": False}
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--project", default="greenjobs-mirror")
    ap.add_argument("--out", type=Path, default=ROOT / ".tmp" / "mirror_site")
    ap.add_argument("--evidence", type=Path)
    a = ap.parse_args(argv)
    build(a.out)
    n = inject(a.out)
    fl = files(a.out)
    print(
        f"built {len(fl)} files, banner on {n} pages (dry run)"
        if not a.live
        else f"built {len(fl)} files, banner on {n} pages"
    )
    if not a.live:
        return 0
    tok = os.environ.get("VERCEL_GREENJOBS_MIRROR_TOKEN") or os.environ.get("VERCEL_TOKEN")
    if not tok:
        print("VERCEL_GREENJOBS_MIRROR_TOKEN or VERCEL_TOKEN not set", file=sys.stderr)
        return 1
    d = deploy(tok, a.project, a.out)
    import time  # noqa: PLC0415

    host = f"{a.project}.vercel.app"
    state = d.get("readyState")
    for _ in range(60):
        c, js = call(tok, "GET", f"/v13/deployments/{d['id']}")
        state = js.get("readyState")
        if state in ("READY", "ERROR", "CANCELED"):
            break
        time.sleep(5)
    res = probe(f"https://{host}") if state == "READY" else {}
    ok = (
        state == "READY"
        and all(v["status"] == 200 and v["banner"] for v in res.values())
        and len(res) == 2
    )
    ev = {
        "date": "2026-11-30",
        "project": a.project,
        "url": f"https://{host}",
        "deployment_id": d.get("id"),
        "state": state,
        "files": len(fl),
        "banner_pages": n,
        "probe": res,
        "pass": ok,
    }
    if a.evidence:
        a.evidence.write_text(json.dumps(ev, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: ev[k] for k in ("url", "state", "probe", "pass")}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
