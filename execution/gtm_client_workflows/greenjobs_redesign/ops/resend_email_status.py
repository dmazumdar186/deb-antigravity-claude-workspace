"""GreenJobs Resend: read-only status of sent emails (staff sign-in code proof).

description: Read-only lookup in the GreenJobs Resend team: GET /emails/{id} for each --id, or GET /emails
  (newest first, --limit) filtered by --to. Prints id, created_at, last_event and recipients as JSON lines.
  Never prints the subject or body (a staff sign-in code is in the subject). Sends nothing, costs nothing.
inputs: [--id ID ...] [--to ADDRESS] [--limit N] [--out PATH]
  env: GREENJOBS_RESEND_TOKEN, else RESEND_API_KEY (in the cloud the proxy may inject the key)
outputs: stdout JSON lines; --out JSON file with the same rows; exit 0 ok, 1 API error (fail loud)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.resend.com"
FIELDS = ("id", "created_at", "last_event", "to", "from")


def get(path: str) -> dict:
    key = (
        os.environ.get("GREENJOBS_RESEND_TOKEN")
        or os.environ.get("RESEND_API_KEY")
        or "proxy-injected"
    )
    req = urllib.request.Request(
        API + path,
        method="GET",
        headers={"Authorization": f"Bearer {key}", "User-Agent": "greenjobs-ops/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise SystemExit(f"resend GET {path}: HTTP {exc.code} {detail}") from None
    except urllib.error.URLError as exc:
        raise SystemExit(f"resend GET {path}: {exc.reason}") from None


def slim(e: dict) -> dict:
    return {k: e.get(k) for k in FIELDS}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--id", action="append", default=[], help="email id (repeatable)")
    ap.add_argument("--to", help="only list emails to this address")
    ap.add_argument(
        "--limit", type=int, default=20, help="list size, 1..100 (default 20)"
    )
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    rows: list[dict] = []
    if a.id:
        rows = [slim(get("/emails/" + urllib.parse.quote(i, safe=""))) for i in a.id]
    else:
        lim = max(1, min(100, a.limit))
        data = get(f"/emails?limit={lim}").get("data", [])
        want = (a.to or "").lower()
        rows = [
            slim(e)
            for e in data
            if not want or want in [t.lower() for t in (e.get("to") or [])]
        ]
    for r in rows:
        print(json.dumps(r))
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
