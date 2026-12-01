"""Watchdog for the GreenJobs go-live monitor: alert when the monitor itself has stopped running.

description: The hourly go-live monitor (ops/go_live_monitor.py --state-r2 ...) writes `last_run` to its state object
  in R2 on every run. This reads that object from a DIFFERENT scheduled session and pushes one Telegram line when
  `last_run` is older than --max-age-min (default 150 min, i.e. two missed hourly runs + slack), or when the state
  cannot be read. It is the outside dead-man for the monitor (panel finding 28 Nov: the monitor's own heartbeat lived
  inside the box it watched). Read-only on R2; dry run unless --send.
inputs: --state-r2 BUCKET/KEY (default greenjobs-backups/monitor/state.json), --max-age-min N, --now ISO (tests),
  --send; env GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID, a Cloudflare token (first usable of GREENJOBS_CF_TOKEN,
  CLOUDFLARE_API_TOKEN, GREENJOBS_CF_TOKEN_B; placeholders skipped, common.cf_token), TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID (via ops/telegram_alert.py)
outputs: stdout one JSON line {ok, age_min, last_run, sent}; exit 0 fresh, 1 stale or unreadable (alert), 2 usage
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402  (cf_token: placeholder-safe Cloudflare token resolution)
R2_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/r2/buckets/{bucket}/objects/{key}"


def read_state(
    account: str, bucket: str, key: str, token: str, timeout: float = 30
) -> dict:
    req = urllib.request.Request(
        R2_URL.format(account=account, bucket=bucket, key=key),
        headers={"Authorization": f"Bearer {token}", "User-Agent": "greenjobs-ops/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def judge(
    state: dict | None, now: datetime, max_age_min: float
) -> tuple[bool, float | None, str]:
    if not state or not isinstance(state.get("last_run"), str):
        return False, None, "monitor state has no last_run"
    age = (now - parse_iso(state["last_run"])).total_seconds() / 60
    if age > max_age_min:
        return (
            False,
            age,
            f"monitor last ran {int(age)} min ago (limit {int(max_age_min)})",
        )
    return True, age, "fresh"


def alert(message: str) -> bool:
    p = subprocess.run(
        [
            sys.executable,
            str(HERE / "telegram_alert.py"),
            "--send",
            "--message",
            message,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    return p.returncode == 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--state-r2", default="greenjobs-backups/monitor/state.json")
    ap.add_argument("--max-age-min", type=float, default=150)
    ap.add_argument("--now")
    ap.add_argument("--send", action="store_true")
    a = ap.parse_args(argv)
    if "/" not in a.state_r2:
        print("usage: --state-r2 BUCKET/KEY", file=sys.stderr)
        return 2
    bucket, key = a.state_r2.split("/", 1)
    account = os.environ.get("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID", "")
    try:
        token = C.cf_token(("GREENJOBS_CF_TOKEN", "CLOUDFLARE_API_TOKEN", "GREENJOBS_CF_TOKEN_B"))
    except C.CfTokenError:
        token = ""
    if not account or not token:
        print(
            "usage: needs GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID and a Cloudflare token",
            file=sys.stderr,
        )
        return 2
    now = parse_iso(a.now) if a.now else datetime.now(timezone.utc)
    try:
        state = read_state(account, bucket, key, token)
        ok, age, why = judge(state, now, a.max_age_min)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        ok, age, why, state = (
            False,
            None,
            f"monitor state unreadable ({type(exc).__name__})",
            None,
        )
    sent = None
    if not ok:
        msg = f"GreenJobs WATCHDOG: {why}. The hourly monitor may be down (runner session)."
        sent = alert(msg) if a.send else False
        if not a.send:
            print(f"dry-run: {msg}", file=sys.stderr)
    print(
        json.dumps(
            {
                "ok": ok,
                "age_min": None if age is None else round(age, 1),
                "last_run": (state or {}).get("last_run"),
                "sent": sent,
            }
        )
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
