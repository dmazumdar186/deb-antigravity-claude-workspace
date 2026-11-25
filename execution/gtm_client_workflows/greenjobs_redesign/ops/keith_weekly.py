"""GreenJobs weekly update for Keith (Proposal: "a short weekly update ... listing the requests done that week").

description: Renders the five lines DECISION.md fixes (red items,
  applications, alerts sent, staff hours, next step) from status.json (red =
  FAIL grades, in the monthly report's plain words) and measures_ie.json +
  measures_uk.json (the object the dashboard reads via /api/stats). A null
  measure prints "not measured yet", never a number; a two-board total is
  printed only when both boards have a value. The monthly report is
  monthly_report.py; both are owed (engagement record P8). The draft is outward
  text: it goes through /redteam before a person sends it.
  Sixth line (2026-11-25): "Requests done this week", from a local JSONL log outside the repo
  (~/greenjobs_archive/requests_log.jsonl: date, request, status done|open). "No requests this week" when none.
  The log holds no member personal data: an entry with an email address is refused.
inputs: --next-step TEXT [--status-dir DIR] [--out FILE] [--week-ending YYYY-MM-DD] [--requests-log FILE];
  or `log "TEXT" [--date YYYY-MM-DD] [--status done|open] [--requests-log FILE]` to append one request
outputs: the 6 lines on stdout, or written to --out; `log` appends one line to the requests log; no network, no send
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common as C  # noqa: E402
from monthly_report import NM, PLAIN  # noqa: E402


REQUESTS_LOG = Path.home() / "greenjobs_archive" / "requests_log.jsonl"
EMAIL = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
MAX_REQUEST = 200
# Light check only (warn, not refuse): two capitalised words in a row look like a person's name. Common board words
# that are capitalised in requests are let through.
NAME_PAIR = re.compile(r"\b([A-Z][a-z]{1,20})\s+([A-Z][a-z]{1,20})\b")
NOT_NAMES = {"Green", "Jobs", "Google", "Cloudflare", "Resend", "Strategies", "Gaia", "Irish", "Ireland", "United",
             "Kingdom", "Northern", "Cork", "Dublin", "Galway", "Limerick", "London", "Belfast", "Monday", "Tuesday",
             "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "January", "February", "March", "April", "May",
             "June", "July", "August", "September", "October", "November", "December", "Job", "Alert", "Alerts",
             "Added", "Changed", "Fixed", "Removed", "Reopened", "Closed", "Updated", "Reset", "Moved", "The", "New"}


def name_warning(text: str) -> str | None:
    """A warning when the text looks like it names a person (First Last); None otherwise."""
    for a, b in NAME_PAIR.findall(text):
        if a not in NOT_NAMES and b not in NOT_NAMES:
            return f"warning: '{a[0]}. {b[0]}.' looks like a person's name; describe the request, never the member"
    return None


def log_request(text: str, day: date, status: str = "done", path: Path = REQUESTS_LOG) -> dict[str, str]:
    """Append one request. Refused: empty, too long, an email address (no member data in the log), or in the repo."""
    t = " ".join(text.split())
    if not t:
        raise ValueError("request text is required")
    if len(t) > MAX_REQUEST:
        raise ValueError(f"request text over {MAX_REQUEST} characters: say what was done, in a line")
    if EMAIL.search(t):
        raise ValueError("refused: the request text holds an email address; describe the request without personal data")
    if status not in ("done", "open"):
        raise ValueError("status must be done or open")
    target = path.expanduser().resolve()
    if target == C.REPO or C.REPO in target.parents:
        raise ValueError("refused: the requests log lives outside the git checkout")
    row = {"date": day.isoformat(), "request": t, "status": status}
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def requests_done(path: Path, week_ending: date) -> list[str]:
    """Requests marked done in the 7 days ending week_ending (inclusive), oldest first. Emails are masked anyway."""
    start = week_ending - timedelta(days=6)
    out: list[tuple[str, str]] = []
    for r in C.read_jsonl(path.expanduser()):
        try:
            d = date.fromisoformat(str(r.get("date")))
        except ValueError:
            continue
        if r.get("status") == "done" and start <= d <= week_ending and str(r.get("request") or "").strip():
            out.append((d.isoformat(), EMAIL.sub("[email removed]", str(r["request"]).strip())))
    return [t for _, t in sorted(out)]


def both(ms: dict[str, dict[str, Any]], key: str) -> int | None:
    vals = [ms[s]["measures"].get(key) for s in ("ie", "uk")]
    return None if any(v is None for v in vals) else sum(vals)


def render(
    status: dict[str, Any], ms: dict[str, dict[str, Any]], next_step: str, requests: list[str] | None = None
) -> str:
    if not next_step.strip():
        raise ValueError("next step is required")
    red = [
        PLAIN[m["id"]]
        for m in status["metrics"]
        if m["grade"] == "FAIL" and m["id"] in PLAIN
    ]
    apps, sent = both(ms, "applications_7d"), both(ms, "alerts_sent_7d")
    mins = ms["uk"]["measures"].get("staff_minutes_month")
    lines = [
        f"Red items: {'; '.join(red) if red else 'none'}",
        f"Applications this week: {NM if apps is None else apps}",
        f"Alerts sent this week: {NM if sent is None else sent}",
        f"Staff hours this month: {NM if mins is None else round(mins / 60, 1)}",
        f"Next step: {next_step.strip()}",
        f"Requests done this week: {'; '.join(requests)}" if requests else "No requests this week",
    ]
    return "\n".join(lines) + "\n"


def main_log(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="keith_weekly.py log", description="append one request to the requests log")
    ap.add_argument("text")
    ap.add_argument("--date", default=C.now_iso()[:10])
    ap.add_argument("--status", default="done", choices=["done", "open"])
    ap.add_argument("--requests-log", type=Path, default=REQUESTS_LOG)
    a = ap.parse_args(argv)
    try:
        row = log_request(a.text, date.fromisoformat(a.date), a.status, a.requests_log)
    except ValueError as e:
        print(f"FAIL  {e}", file=sys.stderr)
        return 2
    w = name_warning(row["request"])
    if w:
        print(w, file=sys.stderr)
    print(f"logged {row['date']} ({row['status']})")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["log"]:
        return main_log(argv[1:])
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--week-ending", default=C.now_iso()[:10])
    ap.add_argument("--requests-log", type=Path, default=REQUESTS_LOG)
    ap.add_argument("--status-dir", type=Path, default=C.STATE_DIR / "status")
    ap.add_argument("--next-step", required=True)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    status = C.read_json(a.status_dir / "status.json")
    ms = {s: C.read_json(a.status_dir / f"measures_{s}.json") for s in ("ie", "uk")}
    if not status or not all(ms.values()):
        print("FAIL  run metrics.py first (status.json / measures_*.json missing)")
        return 1
    reqs = requests_done(a.requests_log, date.fromisoformat(a.week_ending))
    text = render(status, ms, a.next_step, reqs)
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
