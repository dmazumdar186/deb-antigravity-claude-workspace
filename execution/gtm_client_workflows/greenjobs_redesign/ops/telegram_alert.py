"""GreenJobs operator alert to Telegram (operator's own chat only).
description: Sends one short monitor line to the operator's Telegram chat
  (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID). Operator order 2026-11-26: GreenJobs
  monitor alerts go to Telegram (phone push did not reach him). Only messages
  starting with "GreenJobs " are allowed; nothing else, never a client. Dry-run
  by default; --send posts. Idempotent per message within 30 min (dedupe file),
  so a re-run of the same alert does not double-notify.
inputs: --message TEXT [--send] [--state-dir DIR]; env TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
outputs: stdout "sent"/"dry-run"/"duplicate"; exit 0 ok, 1 send failed, 2 refused
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "execution"))

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # cloud has env vars only; .env is optional
    pass

PREFIX = "GreenJobs "
MAX_LEN = 400
DEDUPE_S = 30 * 60


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--message", required=True)
    ap.add_argument(
        "--send", action="store_true", help="post to Telegram (default: dry-run)"
    )
    ap.add_argument("--state-dir", default=str(ROOT / ".tmp" / "greenjobs_guard"))
    a = ap.parse_args(argv)

    msg = " ".join(a.message.split())[:MAX_LEN]
    if not msg.startswith(PREFIX):
        print(f"refused: message must start with '{PREFIX}'", file=sys.stderr)
        return 2
    if not a.send:
        print(f"dry-run: {msg}")
        return 0

    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get(
        "TELEGRAM_CHAT_ID"
    )
    if not token or not chat:
        print("refused: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set", file=sys.stderr)
        return 2

    state = Path(a.state_dir)
    state.mkdir(parents=True, exist_ok=True)
    ledger = state / "telegram_sent.json"
    try:
        seen = json.loads(ledger.read_text())
    except (OSError, ValueError):
        seen = {}
    key = hashlib.sha256(msg.encode()).hexdigest()[:16]
    now = time.time()
    if now - seen.get(key, 0) < DEDUPE_S:
        print("duplicate: same alert sent within 30 min")
        return 0

    from modules.outputs.telegram import send_message

    try:
        ok = send_message(token, chat, msg, parse_mode="")
    except Exception as exc:  # report, never print the token
        print(f"send failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    if not ok:
        print("send failed", file=sys.stderr)
        return 1
    seen = {k: v for k, v in seen.items() if now - v < 86400}
    seen[key] = now
    ledger.write_text(json.dumps(seen))
    print("sent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
