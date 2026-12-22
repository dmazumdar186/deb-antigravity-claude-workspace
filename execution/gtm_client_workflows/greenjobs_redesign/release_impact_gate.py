"""GreenJobs per-release, impact-scoped release gate (directives/infrastructure/release_model.md, steps 4-9).

description: Judges a release's 97-case matrix against the live baseline, scoped by an impact map of changed files.
inputs:
  judge --changed <file|-> (one repo path per line, e.g. from presentation_lane_guard.changed)
        --release <matrix.json>... --baseline <matrix.json>... [--impact-map json] [--tickets json]
        [--all-cases ids.txt] [--minutes N] [--spend-usd X] [--rollback-minutes N] --out <record.json>
outputs: the release record JSON (files, cases, verdict, minutes, spend, rollback time); exit 0 PASS, 1 FAIL, 2 bad input.
Rules: unmapped changed file -> every case required; a required case must PASS (SKIP = not PASS); a case that is PASS on
the live baseline and not PASS on the release always blocks; a non-PASS case that is also non-PASS on the baseline and
is in the dated tickets file is reported, not blocking; an untracked pre-existing failure or a ticket count above the
ceiling blocks. Read-only; no network, no secrets.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMPACT_MAP = HERE / "deploy" / "release_impact_map.json"
TICKETS = HERE / "deploy" / "release_preexisting_failures.json"
RANK = {"FAIL": 3, "BLOCKED": 2, "NOT_AUTOMATED": 1, "PASS": 0}


def case_status(docs: list[dict]) -> dict[str, str]:
    """Worst status per case across sites/files; any unknown status counts as FAIL (never PASS)."""
    out: dict[str, str] = {}
    for d in docs:
        for r in d.get("rows") or []:
            cid, st = r.get("case_id"), r.get("status")
            if not cid:
                continue
            st = st if st in RANK else "FAIL"
            if cid not in out or RANK[st] > RANK[out[cid]]:
                out[cid] = st
    return out


def required_cases(changed: list[str], imap: dict, all_cases: set[str]) -> tuple[set[str], list[str], dict]:
    req: set[str] = set()
    unmapped, hits = [], {}
    for path in changed:
        feats = [f for f, v in imap["features"].items() if any(fnmatch.fnmatch(path, g) for g in v["globs"])]
        if not feats:
            unmapped.append(path)
        hits[path] = feats
        for f in feats:
            req |= set(imap["features"][f]["cases"])
    if unmapped:
        req = set(all_cases) | req
    return req, unmapped, hits


def judge(changed, release, baseline, imap, tickets, all_cases=None) -> dict:
    rel, base = case_status(release), case_status(baseline)
    universe = set(all_cases or ()) | set(rel) | set(base)
    req, unmapped, hits = required_cases(changed, imap, universe)
    ticketed = tickets.get("tickets") or {}
    ceiling = int(tickets.get("ceiling", 0))
    blocking, preexisting, cases = [], [], {}
    if len(ticketed) > ceiling:
        blocking.append(f"[ceiling] {len(ticketed)} ticketed pre-existing failures > ceiling {ceiling}")
    for cid in sorted(req):
        r, b = rel.get(cid, "SKIP"), base.get(cid, "SKIP")
        cases[cid] = {"release": r, "baseline": b}
        if r == "PASS":
            continue
        if b == "PASS":
            blocking.append(f"[regression] {cid}: PASS on live baseline, {r} on release")
        elif cid in ticketed:
            preexisting.append(cid)
        else:
            blocking.append(f"[preexisting:untracked] {cid}: {r} on release, {b} on baseline, no ticket (ceiling {ceiling})")
    return {
        "gate": "greenjobs_release_impact",
        "impact_map_version": imap.get("version"),
        "tickets_dated": tickets.get("dated"),
        "files": changed,
        "file_features": hits,
        "unmapped_files": unmapped,
        "all_cases_required": bool(unmapped),
        "required_cases": sorted(req),
        "cases": cases,
        "preexisting_not_blocking": preexisting,
        "blocking": blocking,
        "verdict": "FAIL" if blocking else "PASS",
    }


def _load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _cli(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    j = sub.add_parser("judge")
    j.add_argument("--changed", required=True)
    j.add_argument("--release", nargs="+", required=True)
    j.add_argument("--baseline", nargs="+", required=True)
    j.add_argument("--impact-map", default=str(IMPACT_MAP))
    j.add_argument("--tickets", default=str(TICKETS))
    j.add_argument("--all-cases")
    j.add_argument("--minutes", type=float)
    j.add_argument("--spend-usd", type=float, default=0.0)
    j.add_argument("--rollback-minutes", type=float)
    j.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        text = sys.stdin.read() if a.changed == "-" else Path(a.changed).read_text(encoding="utf-8")
        changed = sorted({x.strip() for x in text.splitlines() if x.strip()})
        allc = Path(a.all_cases).read_text(encoding="utf-8").split() if a.all_cases else None
        rec = judge(changed, [_load(p) for p in a.release], [_load(p) for p in a.baseline],
                    _load(a.impact_map), _load(a.tickets), allc)
    except (OSError, ValueError, KeyError) as e:
        print(f"::error::[input] {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    rec.update(evaluated_at=dt.datetime.now(dt.timezone.utc).isoformat(), minutes=a.minutes,
               spend_usd=a.spend_usd, rollback_minutes=a.rollback_minutes)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
    for w in rec["blocking"]:
        print(f"::error::{w}")
    for c in rec["preexisting_not_blocking"]:
        print(f"::warning::[pre-existing, ticketed, not passed] {c}")
    print("release-impact judge:", rec["verdict"], f"({len(rec['blocking'])} blocking)")
    return 0 if rec["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(_cli())
