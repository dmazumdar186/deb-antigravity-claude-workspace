"""Send one red-teamed follow-up as a reply in a lead's existing Instantly thread.

description: Replies inside an existing Instantly thread (Unibox /emails/reply) with a draft that has
             passed the red-team gate. Dry run by default. Refuses unless `redteam_gate.py check`
             passes for the exact draft file. Idempotent: a ledger keyed on (campaign, lead, draft sha)
             plus a live thread check means a re-run never sends twice.
inputs: --campaign-id, --lead-email, --draft (.txt, sent as-is), --subject (exact, as recorded at
        red-team), --live; env INSTANTLY_API_KEY (or .env).
outputs: dry run: the payload on stdout. --live: one POST /api/v2/emails/reply, then a thread re-read
         to confirm; ledger row in .tmp/instantly_followups/sent.jsonl only after confirmation.

Usage:
    python3 execution/infrastructure/instantly_send_followup.py --campaign-id <id> \
        --lead-email a@b.com --draft .tmp/redteam/drafts/x.txt --subject "Re: ..." [--live]

See also: directives/infrastructure/instantly_send_followup.md
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import subprocess
import sys
import time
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
LEDGER = ROOT / ".tmp" / "instantly_followups" / "sent.jsonl"
UA = "Mozilla/5.0 (X11; Linux x86_64) instantly-send-followup/1.0"


def session() -> requests.Session:
    key = os.environ.get("INSTANTLY_API_KEY")
    if not key:
        sys.exit("INSTANTLY_API_KEY is not set")
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {key}", "User-Agent": UA})
    return s


def thread(s: requests.Session, campaign_id: str, lead: str) -> list[dict]:
    """All emails for this lead in this campaign, oldest first (GET only)."""
    out, after = [], None
    for _ in range(20):
        params = {"campaign_id": campaign_id, "search": lead, "limit": 100}
        if after:
            params["starting_after"] = after
        try:
            r = s.get(f"{API}/emails", params=params, timeout=60)
            r.raise_for_status()
        except requests.RequestException as e:
            sys.exit(f"Instantly /emails read failed: {e}")
        d = r.json()
        out += d.get("items", [])
        after = d.get("next_starting_after")
        if not after or not d.get("items"):
            break
        time.sleep(3.2)  # /emails is limited to 20 req/min
    out = [
        e
        for e in out
        if lead.lower() in json.dumps(e.get("to_address_email_list", "")).lower()
        or lead.lower() == (e.get("from_address_email") or "").lower()
    ]
    return sorted(
        out, key=lambda e: e.get("timestamp_email") or e.get("timestamp_created") or ""
    )


def to_html(text: str) -> str:
    """Mirror the original email's <div> layout: one div per line, blank div between paragraphs."""
    parts = []
    for line in text.strip("\n").split("\n"):
        parts.append(
            f"<div>{html.escape(line)}</div>" if line.strip() else "<div><br /></div>"
        )
    return "".join(parts)


def norm(t: str) -> str:
    return " ".join((t or "").split()).lower()


def already_sent(emails: list[dict], text: str) -> bool:
    first_line = norm(text.strip().split("\n")[2] if text.count("\n") >= 2 else text)[
        :60
    ]
    for e in emails:
        body = e.get("body") or {}
        blob = norm(body.get("text") or "") + " " + norm(body.get("html") or "")
        if first_line and first_line in blob and e.get("ue_type") != 2:
            return True
    return False


def ledger_has(key: str) -> bool:
    if not LEDGER.exists():
        return False
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        try:
            if json.loads(line).get("key") == key:
                return True
        except json.JSONDecodeError:
            print(
                f"warning: unreadable ledger line skipped: {line[:80]}", file=sys.stderr
            )
    return False


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Send a red-teamed follow-up in an Instantly thread"
    )
    ap.add_argument("--campaign-id", required=True)
    ap.add_argument("--lead-email", required=True)
    ap.add_argument("--draft", required=True, type=Path)
    ap.add_argument("--subject", required=True)
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()

    text = a.draft.read_text(encoding="utf-8")
    if not text.strip():
        sys.exit("draft is empty")
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    key = f"{a.campaign_id}|{a.lead_email.lower()}|{sha}"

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
        print(gate.stdout + gate.stderr, file=sys.stderr)
        sys.exit(
            f"REFUSED: draft {sha} has not passed the red-team gate (/redteam or operator waiver)"
        )

    if ledger_has(key):
        print(f"skip: already sent ({key})")
        return 0

    s = session()
    emails = thread(s, a.campaign_id, a.lead_email)
    if already_sent(emails, text):
        print("skip: this follow-up is already in the thread")
        return 0
    # Instantly /emails/reply addresses the reply to the SENDER of reply_to_uuid. Replying to our
    # own outbound email sends the follow-up to ourselves (incident 2026-11-23, JT/Alfa). So the
    # anchor must be an email the lead sent us; with no reply from the lead, this path cannot work.
    theirs = [
        e
        for e in emails
        if (e.get("from_address_email") or "").lower() == a.lead_email.lower()
    ]
    if not theirs:
        sys.exit(
            "REFUSED: the lead has not replied, so /emails/reply would address our own inbox. "
            "Use a campaign follow-up step instead (see directive)."
        )
    last = theirs[-1]
    payload = {
        "reply_to_uuid": last["id"],
        "eaccount": last.get("eaccount") or last.get("from_address_email"),
        "subject": a.subject,
        "body": {"html": to_html(text), "text": text},
    }
    print(
        json.dumps(
            {
                "mode": "live" if a.live else "dry-run",
                "draft_sha": sha,
                "to": a.lead_email,
                **payload,
            },
            indent=1,
        )
    )
    if not a.live:
        return 0

    try:
        r = s.post(f"{API}/emails/reply", json=payload, timeout=60)
        r.raise_for_status()
    except requests.RequestException as e:
        body = getattr(getattr(e, "response", None), "text", "")[:300]
        sys.exit(f"SEND FAILED: {e} {body}")
    sent = r.json()

    for _ in range(5):  # confirm delivery into the thread before marking sent
        time.sleep(4)
        if already_sent(thread(s, a.campaign_id, a.lead_email), text):
            break
    else:
        sys.exit(
            f"SENT but not yet visible in thread; reply id {sent.get('id')}. Not marking ledger."
        )

    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {
                    "key": key,
                    "reply_id": sent.get("id"),
                    "subject": a.subject,
                    "ts": datetime.now(timezone.utc).isoformat(),
                }
            )
            + "\n"
        )
    print(f"sent and confirmed: reply id {sent.get('id')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
