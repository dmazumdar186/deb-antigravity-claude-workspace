"""Append a red-teamed follow-up step to an Instantly campaign, then resume it only if the lead will get it.

description: Adds one follow-up step (blank subject, so it threads under the first email) to a paused
             Instantly campaign, re-reads the live sequence to confirm the text landed intact, checks
             every lead's status, and activates the campaign only when --activate is given AND each
             lead is still in sequence (not completed/bounced/unsubscribed). Dry run by default.
             Idempotent: a step whose body already contains the draft is never added twice.
inputs: --campaign-id, --draft (.txt, red-team passed), --delay (days after the previous step, default 1),
        --live, --activate; env INSTANTLY_API_KEY (or .env).
outputs: stdout JSON summary. --live: PATCH /api/v2/campaigns/{id} (sequence). --activate: POST
         /api/v2/campaigns/{id}/activate when the lead check passes. Backup of the old sequence in
         .tmp/instantly_followup_step/<campaign>_<ts>.json before any PATCH.

Usage:
    python3 execution/infrastructure/instantly_add_followup_step.py --campaign-id <id> \
        --draft .tmp/redteam/drafts/x.txt [--delay 1] [--live] [--activate]

See also: directives/infrastructure/instantly_add_followup_step.md
"""

from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # dotenv is optional in cloud; env vars are already set there
    pass

ROOT = Path(__file__).resolve().parents[2]
API = "https://api.instantly.ai/api/v2"
BACKUP = ROOT / ".tmp" / "instantly_followup_step"
UA = "Mozilla/5.0 (X11; Linux x86_64) instantly-add-followup-step/1.0"
# Instantly lead status: 1 active, 2 paused, 3 completed, -1 bounced, -2 unsubscribed, -3 skipped
IN_SEQUENCE = {1, 2}


def to_html(text: str) -> str:
    parts = []
    for line in text.strip("\n").split("\n"):
        parts.append(
            f"<div>{html.escape(line, quote=False)}</div>"
            if line.strip()
            else "<div><br /></div>"
        )
    return "".join(parts)


def norm(t: str) -> str:
    return " ".join(html.unescape(t or "").replace("<", " <").split()).lower()


def call(s: requests.Session, method: str, path: str, **kw) -> dict:
    try:
        r = s.request(method, f"{API}{path}", timeout=60, **kw)
        r.raise_for_status()
    except requests.RequestException as e:
        body = getattr(getattr(e, "response", None), "text", "")[:300]
        sys.exit(f"Instantly {method} {path} failed: {e} {body}")
    return r.json() if r.content else {}


def has_step(campaign: dict, body_html: str) -> bool:
    key = norm(body_html)[:120]
    for st in campaign["sequences"][0]["steps"]:
        for v in st.get("variants", []):
            if key and key in norm(v.get("body") or ""):
                return True
    return False


def leads(s: requests.Session, campaign_id: str) -> list[dict]:
    out, after = [], None
    for _ in range(50):
        body = {"campaign": campaign_id, "limit": 100}
        if after:
            body["starting_after"] = after
        d = call(s, "POST", "/leads/list", json=body)
        out += d.get("items", [])
        after = d.get("next_starting_after")
        if not after or not d.get("items"):
            break
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Append a follow-up step and resume only if leads will get it"
    )
    ap.add_argument("--campaign-id", required=True)
    ap.add_argument("--draft", required=True, type=Path)
    ap.add_argument("--delay", type=int, default=1)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--activate", action="store_true")
    a = ap.parse_args()

    text = a.draft.read_text(encoding="utf-8")
    if not text.strip():
        sys.exit("draft is empty")
    gate = subprocess.run(
        [
            sys.executable,
            str(ROOT / "execution/infrastructure/redteam_gate.py"),
            "check",
            "--file",
            str(a.draft),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=ROOT,
    )
    if gate.returncode != 0:
        sys.exit(
            f"REFUSED: draft has not passed the red-team gate. {gate.stdout.strip()}"
        )

    key = os.environ.get("INSTANTLY_API_KEY")
    if not key:
        sys.exit("INSTANTLY_API_KEY is not set")
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {key}", "User-Agent": UA})

    c = call(s, "GET", f"/campaigns/{a.campaign_id}")
    body_html = to_html(text)
    summary: dict = {
        "campaign": c["name"],
        "status": c["status"],
        "steps_before": len(c["sequences"][0]["steps"]),
    }

    if has_step(c, body_html):
        summary["step"] = "already present (no-op)"
    else:
        if c["status"] == 1:
            sys.exit(
                "REFUSED: campaign is active; pause it before editing the sequence"
            )
        seq = json.loads(json.dumps(c["sequences"]))
        seq[0]["steps"].append(
            {
                "type": "email",
                "delay": a.delay,
                "variants": [{"subject": "", "body": body_html}],
            }
        )
        summary["step"] = (
            f"would add step {len(seq[0]['steps'])} (delay {a.delay} d, blank subject)"
        )
        if a.live:
            BACKUP.mkdir(parents=True, exist_ok=True)
            ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            (BACKUP / f"{a.campaign_id}_{ts}.json").write_text(
                json.dumps(c["sequences"], indent=1), encoding="utf-8"
            )
            call(s, "PATCH", f"/campaigns/{a.campaign_id}", json={"sequences": seq})
            c = call(s, "GET", f"/campaigns/{a.campaign_id}")
            first_ok = (
                norm(c["sequences"][0]["steps"][0]["variants"][0]["body"])[:80]
                == norm(
                    json.loads(
                        (BACKUP / f"{a.campaign_id}_{ts}.json").read_text(
                            encoding="utf-8"
                        )
                    )[0]["steps"][0]["variants"][0]["body"]
                )[:80]
            )
            if not has_step(c, body_html) or not first_ok:
                sys.exit(
                    "PATCH verify FAILED: new step missing or first email changed; restore from backup"
                )
            summary["step"] = (
                f"added and verified (steps now {len(c['sequences'][0]['steps'])})"
            )

    ls = leads(s, a.campaign_id)
    summary["leads"] = [
        {"email": l.get("email"), "status": l.get("status")} for l in ls
    ]
    ready = bool(ls) and all(l.get("status") in IN_SEQUENCE for l in ls)
    summary["leads_will_receive_step"] = ready

    if a.activate:
        if not (a.live or has_step(c, body_html)):
            summary["activate"] = "skipped: step not in the live sequence"
        elif not ready:
            summary["activate"] = (
                "REFUSED: a lead is not in sequence (completed/bounced/unsubscribed); campaign left paused"
            )
        else:
            call(s, "POST", f"/campaigns/{a.campaign_id}/activate")
            c = call(s, "GET", f"/campaigns/{a.campaign_id}")
            summary["activate"] = f"activated, status now {c['status']}"
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
