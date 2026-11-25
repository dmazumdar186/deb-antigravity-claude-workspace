"""
referral_ledger.py
description: Append-only attribution ledger for a referral-partner outbound program, keyed on normalised company
             domain. Records which batch a company was in, when the list went to the partner (and the thread
             reference), partner strikes, coverage (+12 months from the list date), send dates, reply, call and
             outcome. Refuses mark-sent for any company whose list date is missing or that the partner struck.
             Pure local file work: no network, no spend.
inputs:  subcommand + args (see usage); --ledger <csv> (default .tmp/referral_ledger/ledger.csv; must stay outside
         the tracked tree, i.e. under .tmp/ or outside the repo)
outputs: appends event rows to the ledger CSV; status table on stdout or --csv file
usage:   python3 execution/gtm_icp_filters/referral_ledger.py add-batch --pack pack.csv --batch-id B1 [--list-date 2026-11-20 --thread-ref MSG]
         python3 execution/gtm_icp_filters/referral_ledger.py mark-listed --batch-id B1 --list-date 2026-11-20 --thread-ref MSG
         python3 execution/gtm_icp_filters/referral_ledger.py strike --domain acme.example --reason "existing client"
         python3 execution/gtm_icp_filters/referral_ledger.py mark-sent --domain acme.example --date 2026-11-25
         python3 execution/gtm_icp_filters/referral_ledger.py record --domain acme.example --field reply --value positive
         python3 execution/gtm_icp_filters/referral_ledger.py status [--domain acme.example] [--csv out.csv]
Directive: directives/gtm_icp_filters/referral_ledger.md
"""

from __future__ import annotations

import argparse
import calendar
import csv
import datetime as dt
import os
import sys
import urllib.parse

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_LEDGER = os.path.join(ROOT, ".tmp", "referral_ledger", "ledger.csv")
COLS = [
    "recorded_at",
    "event",
    "domain",
    "company",
    "batch_id",
    "date_list_sent_to_partner",
    "partner_thread_ref",
    "strike_status",
    "covered_until",
    "send_date",
    "reply",
    "call",
    "outcome",
    "note",
]
STATUS_COLS = [
    "domain",
    "company",
    "batch_id",
    "date_list_sent_to_partner",
    "partner_thread_ref",
    "strike_status",
    "covered_until",
    "send_dates",
    "reply",
    "call",
    "outcome",
]
QUALIFIED_TRUE = {"true", "1", "yes", "qualified"}


class Refused(Exception):
    pass


FORMULA_LEAD = ("=", "+", "-", "@", "\t", "\r")


def neutralise(v) -> str:
    """Spreadsheet-safety: prefix a single quote to a cell starting with = + - @ (or tab/CR, or a quote already)."""
    v = "" if v is None else str(v)
    return (
        "'" + v
        if v[:1] in FORMULA_LEAD or (v[:1] == "'" and v[1:2] in FORMULA_LEAD + ("'",))
        else v
    )


def unneutralise(v) -> str:
    v = "" if v is None else str(v)
    return v.removeprefix("'") if v[1:2] in FORMULA_LEAD + ("'",) else v


def norm_domain(value: str) -> str:
    v = (value or "").strip().lower()
    if not v:
        return ""
    if "@" in v and "/" not in v:
        v = v.rsplit("@", 1)[1]
    if "://" not in v:
        v = "http://" + v
    host = (urllib.parse.urlsplit(v).hostname or "").rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host if "." in host else ""


def plus_12_months(d: dt.date) -> dt.date:
    y = d.year + 1
    return dt.date(y, d.month, min(d.day, calendar.monthrange(y, d.month)[1]))


def parse_date(s: str, what: str) -> dt.date:
    try:
        return dt.date.fromisoformat((s or "").strip())
    except ValueError:
        raise Refused(f"{what} must be YYYY-MM-DD, got {s!r}") from None


def check_path(path: str) -> str:
    p = os.path.abspath(path)
    tmp = os.path.join(ROOT, ".tmp")

    def under(child: str, parent: str) -> bool:
        try:
            return os.path.commonpath([child, parent]) == parent
        except ValueError:  # Windows: different drives (or mixed abs/rel) => not inside
            return False

    if under(p, ROOT) and not under(p, tmp):
        raise Refused(
            f"ledger must live under .tmp/ or outside the repo (never committed): {p}"
        )
    return p


def read_events(path: str) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        rdr = csv.DictReader(fh)
        if rdr.fieldnames != COLS:
            raise Refused(f"ledger header mismatch in {path}: {rdr.fieldnames}")
        return [{k: unneutralise(v) for k, v in r.items()} for r in rdr]


def append(path: str, events: list[dict]) -> None:
    if not events:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path) or os.path.getsize(path) == 0
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(path, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, extrasaction="raise")
        if new:
            w.writeheader()
        for e in events:
            row = {c: "" for c in COLS} | {"recorded_at": now} | e
            w.writerow({k: neutralise(v) for k, v in row.items()})


def fold(events: list[dict]) -> dict[str, dict]:
    st: dict[str, dict] = {}
    for e in events:
        s = st.setdefault(
            e["domain"],
            {c: "" for c in STATUS_COLS} | {"domain": e["domain"], "send_dates": []},
        )
        ev = e["event"]
        if ev == "added":
            # a new batch after coverage lapsed resets the attribution window
            s.update(
                company=e["company"] or s["company"],
                batch_id=e["batch_id"],
                date_list_sent_to_partner="",
                partner_thread_ref="",
                covered_until="",
            )
        elif ev == "listed":
            s.update(
                date_list_sent_to_partner=e["date_list_sent_to_partner"],
                partner_thread_ref=e["partner_thread_ref"],
                covered_until=e["covered_until"],
            )
        elif ev == "struck":
            s["strike_status"] = e["strike_status"] or "struck"
            s["company"] = s["company"] or e["company"]
        elif ev == "sent":
            if e["send_date"] not in s["send_dates"]:
                s["send_dates"].append(e["send_date"])
        elif ev in ("reply", "call", "outcome"):
            s[ev] = e[ev]
    return st


def covered(s: dict, today: dt.date) -> bool:
    if not s.get("date_list_sent_to_partner"):
        return True  # added, list not yet sent: still reserved for its batch
    return (
        bool(s.get("covered_until"))
        and dt.date.fromisoformat(s["covered_until"]) >= today
    )


def listed_event(domain: str, batch: str, list_date: dt.date, ref: str) -> dict:
    return {
        "event": "listed",
        "domain": domain,
        "batch_id": batch,
        "date_list_sent_to_partner": list_date.isoformat(),
        "partner_thread_ref": ref,
        "covered_until": plus_12_months(list_date).isoformat(),
    }


def cmd_add_batch(a, path, today) -> int:
    if not a.batch_id.strip():
        raise Refused("--batch-id is empty")
    list_date = parse_date(a.list_date, "--list-date") if a.list_date else None
    if list_date and not a.thread_ref:
        raise Refused(
            "--list-date needs --thread-ref (the message that carried the list)"
        )
    state = fold(read_events(path))
    with open(a.pack, newline="", encoding="utf-8-sig") as fh:
        rows = [
            {k: unneutralise(v) for k, v in r.items() if k is not None}
            for r in csv.DictReader(fh)
        ]
    new, conflicts, counts, seen = (
        [],
        [],
        {
            "added": 0,
            "already": 0,
            "covered_elsewhere": 0,
            "struck": 0,
            "unqualified": 0,
            "no_domain": 0,
        },
        set(),
    )
    for r in rows:
        if str(r.get("qualified", "")).strip().lower() not in QUALIFIED_TRUE:
            counts["unqualified"] += 1
            continue
        d = norm_domain(r.get("domain") or r.get("url") or "")
        if not d:
            counts["no_domain"] += 1
            print(f"skip (no domain): {r.get('company', '')}", file=sys.stderr)
            continue
        if d in seen:
            continue
        seen.add(d)
        s = state.get(d)
        if s and s["strike_status"]:
            counts["struck"] += 1
            continue
        if s and s["batch_id"] == a.batch_id:
            counts["already"] += 1
            if list_date and not s["date_list_sent_to_partner"]:
                new.append(listed_event(d, a.batch_id, list_date, a.thread_ref))
            elif list_date and s["date_list_sent_to_partner"] != list_date.isoformat():
                conflicts.append(
                    f"{d} already listed on {s['date_list_sent_to_partner']}"
                )
            continue
        if s and s["batch_id"] and covered(s, today):
            counts["covered_elsewhere"] += 1
            print(
                f"skip (covered by batch {s['batch_id']} until {s['covered_until'] or 'list pending'}): {d}",
                file=sys.stderr,
            )
            continue
        new.append(
            {
                "event": "added",
                "domain": d,
                "company": (r.get("company") or "").strip(),
                "batch_id": a.batch_id,
            }
        )
        if list_date:
            new.append(listed_event(d, a.batch_id, list_date, a.thread_ref))
        counts["added"] += 1
    append(path, new)
    print(
        "add-batch "
        + " ".join(f"{k}={v}" for k, v in counts.items())
        + f" conflicts={len(conflicts)} ledger={path}"
    )
    for c in conflicts:
        print(f"REFUSED: {c}", file=sys.stderr)
    return 1 if conflicts else 0


def cmd_mark_listed(a, path, today) -> int:
    list_date = parse_date(a.list_date, "--list-date")
    if not a.thread_ref.strip():
        raise Refused("--thread-ref is empty")
    state = fold(read_events(path))
    members = [s for s in state.values() if s["batch_id"] == a.batch_id]
    if not members:
        raise Refused(f"no companies in batch {a.batch_id!r}")
    new, conflicts = [], []
    for s in members:
        if s["date_list_sent_to_partner"]:
            if s["date_list_sent_to_partner"] != list_date.isoformat():
                conflicts.append(
                    f"{s['domain']} already listed on {s['date_list_sent_to_partner']}"
                )
            continue
        new.append(listed_event(s["domain"], a.batch_id, list_date, a.thread_ref))
    append(path, new)
    print(
        f"mark-listed batch={a.batch_id} listed={len(new)} already={len(members) - len(new) - len(conflicts)} conflicts={len(conflicts)}"
    )
    for c in conflicts:
        print(f"REFUSED: {c}", file=sys.stderr)
    return 1 if conflicts else 0


def cmd_strike(a, path, today) -> int:
    d = norm_domain(a.domain)
    if not d:
        raise Refused(f"bad domain {a.domain!r}")
    s = fold(read_events(path)).get(d)
    if s and s["strike_status"]:
        print(f"strike {d}: already {s['strike_status']}")
        return 0
    append(
        path,
        [
            {
                "event": "struck",
                "domain": d,
                "company": a.company or "",
                "strike_status": "struck",
                "partner_thread_ref": a.thread_ref or "",
                "note": a.reason,
            }
        ],
    )
    print(f"strike {d}: struck")
    return 0


def cmd_mark_sent(a, path, today) -> int:
    send = parse_date(a.date, "--date")
    state = fold(read_events(path))
    new, refused = [], []
    for raw in a.domain:
        d = norm_domain(raw)
        s = state.get(d)
        if not d or not s or not s["batch_id"]:
            refused.append(f"{raw}: not in ledger")
        elif s["strike_status"]:
            refused.append(f"{d}: struck by partner")
        elif not s["date_list_sent_to_partner"]:
            refused.append(
                f"{d}: no date_list_sent_to_partner (list must reach the partner before any send)"
            )
        elif send < dt.date.fromisoformat(s["date_list_sent_to_partner"]):
            refused.append(
                f"{d}: send date {send} before list date {s['date_list_sent_to_partner']}"
            )
        elif send > dt.date.fromisoformat(s["covered_until"]):
            refused.append(
                f"{d}: send date {send} after coverage ended {s['covered_until']}"
            )
        elif send.isoformat() in s["send_dates"]:
            continue
        else:
            new.append(
                {
                    "event": "sent",
                    "domain": d,
                    "batch_id": s["batch_id"],
                    "send_date": send.isoformat(),
                }
            )
            s["send_dates"].append(send.isoformat())
    append(path, new)
    print(f"mark-sent recorded={len(new)} refused={len(refused)}")
    for r in refused:
        print(f"REFUSED: {r}", file=sys.stderr)
    return 1 if refused else 0


def cmd_record(a, path, today) -> int:
    d = norm_domain(a.domain)
    s = fold(read_events(path)).get(d)
    if not s or not s["batch_id"]:
        raise Refused(f"{a.domain}: not in ledger")
    if s[a.field] == a.value:
        print(f"record {d} {a.field}: unchanged")
        return 0
    append(
        path,
        [{"event": a.field, "domain": d, "batch_id": s["batch_id"], a.field: a.value}],
    )
    print(f"record {d} {a.field}={a.value}")
    return 0


def cmd_status(a, path, today) -> int:
    rows = sorted(
        fold(read_events(path)).values(), key=lambda s: (s["batch_id"], s["domain"])
    )
    if a.domain:
        rows = [s for s in rows if s["domain"] == norm_domain(a.domain)]
    rows = [s | {"send_dates": "; ".join(s["send_dates"])} for s in rows]
    out_rows = [{k: neutralise(v) for k, v in s.items()} for s in rows]
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=STATUS_COLS)
            w.writeheader()
            w.writerows(out_rows)
    else:
        w = csv.DictWriter(sys.stdout, fieldnames=STATUS_COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(out_rows)
    print(
        f"companies={len(rows)} listed={sum(bool(s['date_list_sent_to_partner']) for s in rows)} "
        f"struck={sum(bool(s['strike_status']) for s in rows)} sent={sum(bool(s['send_dates']) for s in rows)}",
        file=sys.stderr,
    )
    return 0


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(
            stream, "reconfigure"
        ):  # cp1252 consoles: never crash on a company name
            stream.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="Append-only referral attribution ledger.")
    ap.add_argument("--ledger", default=DEFAULT_LEDGER)
    ap.add_argument("--today", help=argparse.SUPPRESS)  # test hook
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add-batch")
    p.add_argument("--pack", required=True)
    p.add_argument("--batch-id", required=True)
    p.add_argument("--list-date")
    p.add_argument("--thread-ref", default="")
    p = sub.add_parser("mark-listed")
    p.add_argument("--batch-id", required=True)
    p.add_argument("--list-date", required=True)
    p.add_argument("--thread-ref", required=True)
    p = sub.add_parser("strike")
    p.add_argument("--domain", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--company", default="")
    p.add_argument("--thread-ref", default="")
    p = sub.add_parser("mark-sent")
    p.add_argument("--domain", required=True, nargs="+")
    p.add_argument("--date", required=True)
    p = sub.add_parser("record")
    p.add_argument("--domain", required=True)
    p.add_argument("--field", required=True, choices=["reply", "call", "outcome"])
    p.add_argument("--value", required=True)
    p = sub.add_parser("status")
    p.add_argument("--domain")
    p.add_argument("--csv")
    a = ap.parse_args(argv)
    try:
        path = check_path(a.ledger)
        today = parse_date(a.today, "--today") if a.today else dt.date.today()
        fn = {
            "add-batch": cmd_add_batch,
            "mark-listed": cmd_mark_listed,
            "strike": cmd_strike,
            "mark-sent": cmd_mark_sent,
            "record": cmd_record,
            "status": cmd_status,
        }[a.cmd]
        return fn(a, path, today)
    except (Refused, OSError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
