"""Send one red-teamed email to one lead through a dedicated one-step Instantly campaign.

description: For a follow-up to a lead who never replied and is no longer in any campaign (so neither
             a sequence step nor /emails/reply can reach them): creates (or reuses, by exact name) a
             one-step campaign that copies the sending inbox, schedule and tracking settings of a
             source campaign, adds the single lead, and activates it. Dry run by default. Refuses
             unless the draft passed the red-team gate, the lead's domain is not blocklisted, the lead
             has not replied, and this exact email has not already gone out (idempotent).
inputs: --name, --source-campaign-id, --lead-email, --first-name, --company, --subject, --draft (.txt),
        --live, --activate; env INSTANTLY_API_KEY (or .env).
outputs: stdout JSON summary. --live: POST /api/v2/campaigns (if absent), POST /api/v2/leads.
         --activate: POST /api/v2/campaigns/{id}/activate, then GET to confirm status 1.

Usage:
    python3 execution/infrastructure/instantly_oneoff_send.py --name "JT - Alfa followup - 231126" \
        --source-campaign-id <id> --lead-email a@b.com --first-name X --company Y \
        --subject "..." --draft .tmp/redteam/drafts/x.txt [--live] [--activate]

See also: directives/infrastructure/instantly_oneoff_send.md
"""

from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
from pathlib import Path

import requests

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # dotenv is optional in cloud; env vars are already set there
    pass

ROOT = Path(__file__).resolve().parents[2]
API = "https://api.instantly.ai/api/v2"
UA = "Mozilla/5.0 (X11; Linux x86_64) instantly-oneoff-send/1.0"
COPY_KEYS = (
    "campaign_schedule",
    "email_list",
    "stop_on_reply",
    "link_tracking",
    "open_tracking",
    "text_only",
    "insert_unsubscribe_header",
)


def to_html(text: str) -> str:
    parts = []
    for line in text.strip("\n").split("\n"):
        parts.append(
            f"<div>{html.escape(line, quote=False)}</div>"
            if line.strip()
            else "<div><br /></div>"
        )
    return "".join(parts)


def call(s: requests.Session, method: str, path: str, **kw) -> dict:
    try:
        r = s.request(method, f"{API}{path}", timeout=60, **kw)
        r.raise_for_status()
    except requests.RequestException as e:
        body = getattr(getattr(e, "response", None), "text", "")[:300]
        sys.exit(f"Instantly {method} {path} failed: {e} {body}")
    return r.json() if r.content else {}


def main() -> int:
    ap = argparse.ArgumentParser(
        description="One red-teamed email to one lead via a one-step campaign"
    )
    for flag in (
        "--name",
        "--source-campaign-id",
        "--lead-email",
        "--first-name",
        "--company",
        "--subject",
    ):
        ap.add_argument(flag, required=True)
    ap.add_argument("--draft", required=True, type=Path)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--activate", action="store_true")
    a = ap.parse_args()
    lead = a.lead_email.strip().lower()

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
    out: dict = {"lead": lead, "subject": a.subject}

    domain = lead.split("@")[-1]
    bl = call(
        s, "GET", "/block-lists-entries", params={"search": domain, "limit": 50}
    ).get("items", [])
    if any((b.get("bl_value") or "").lower() in (domain, lead) for b in bl):
        sys.exit(f"REFUSED: {domain} or {lead} is on the workspace blocklist")

    mails = call(s, "GET", "/emails", params={"search": lead, "limit": 100}).get(
        "items", []
    )
    if any((m.get("from_address_email") or "").lower() == lead for m in mails):
        sys.exit("REFUSED: the lead has replied; answer in the thread instead")
    first_body = " ".join(text.split())[:60].lower()
    if any(
        first_body
        in " ".join(
            html.unescape((m.get("body") or {}).get("html") or "").split()
        ).lower()
        and (m.get("to_address_email_list") or "").lower().find(lead) >= 0
        for m in mails
    ):
        out["result"] = "already sent to the lead (no-op)"
        print(json.dumps(out, indent=1))
        return 0

    src = call(s, "GET", f"/campaigns/{a.source_campaign_id}")
    found = [
        c
        for c in call(
            s, "GET", "/campaigns", params={"search": a.name, "limit": 20}
        ).get("items", [])
        if c.get("name") == a.name
    ]
    if found:
        camp = found[0]
        out["campaign"] = f"reused {camp['id']} (status {camp['status']})"
    else:
        body = {k: src[k] for k in COPY_KEYS if src.get(k) is not None}
        body.update(
            {
                "name": a.name,
                "daily_limit": 1,
                "sequences": [
                    {
                        "steps": [
                            {
                                "type": "email",
                                "delay": 0,
                                "variants": [
                                    {"subject": a.subject, "body": to_html(text)}
                                ],
                            }
                        ]
                    }
                ],
            }
        )
        out["campaign"] = (
            f"would create '{a.name}' from {src['name']} inboxes {src.get('email_list')}"
        )
        if not a.live:
            print(json.dumps(out, indent=1))
            return 0
        camp = call(s, "POST", "/campaigns", json=body)
        out["campaign"] = f"created {camp['id']}"

    in_camp = call(
        s, "POST", "/leads/list", json={"campaign": camp["id"], "limit": 10}
    ).get("items", [])
    if any((l.get("email") or "").lower() == lead for l in in_camp):
        out["lead_add"] = "already in campaign"
    elif a.live:
        call(
            s,
            "POST",
            "/leads",
            json={
                "campaign": camp["id"],
                "email": lead,
                "first_name": a.first_name,
                "company_name": a.company,
                "skip_if_in_workspace": False,
            },
        )
        out["lead_add"] = "added"
    else:
        out["lead_add"] = "would add"
    if len(in_camp) > 1:
        sys.exit(
            f"REFUSED: campaign holds {len(in_camp)} leads; a one-off campaign must hold exactly one"
        )

    if a.activate and a.live:
        call(s, "POST", f"/campaigns/{camp['id']}/activate")
        out["status"] = call(s, "GET", f"/campaigns/{camp['id']}").get("status")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
