"""GreenJobs per-release, impact-scoped release gate (directives/infrastructure/release_model.md, steps 4-9).

description: Judges a release's 97-case matrix against the live baseline, scoped by an impact map of changed files.
inputs:
  judge --changed <file|-> (one repo path per line, e.g. from presentation_lane_guard.changed)
        --release <matrix.json>... --baseline <matrix.json>... [--impact-map json] [--tickets json]
        [--all-cases ids.txt] [--minutes N] [--spend-usd X] [--rollback-minutes N] --out <record.json>
  plan  --repo <payload> --baseline <sha> --sha <sha> | --changed <file|->  [--cases cases.json] [--out plan.json]
        scoped lane (operator 22 Dec 2026): the case ids this change requires, grouped by runner; REFUSES (exit 1) on a
        changed file no glob maps, or an empty required set for a change under platform_worker/src.
  scoped (same change inputs) --release <matrix.json>... --out <record.json>
        every required case PASS on every listed site (SKIP / BLOCKED / anything else blocks); record lane=scoped.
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
import re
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


# --------------------------------------------------------------------------- scoped lane (operator 22 Dec 2026)
# "Scoped gate only": a release runs, and is blocked by, only the cases its own change can affect, plus the sign-in
# those cases need. Nothing here falls back to "all cases": a file the map does not know REFUSES the lane.
CASES = HERE.parents[2] / "tests" / "greenjobs_matrix" / "cases.json"
WORKER_SRC = "execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/"
NEEDS_ORDER = ("live_ro", "ci", "live_write", "staging_write", "live_signin")
SHA40 = re.compile(r"[0-9a-f]{40}")


APPLY_RUNNERS = HERE / "matrix_signin.py"


def apply_posting_cases(src: Path | None = None) -> set[str]:
    """Case ids whose runner reaches _apply() (POST /api/apply), read from the runner source, never a hand list.
    Staging smoke --mode full spends the whole apply budget (5 per 600 s per IP) just before the matrix."""
    import ast

    tree = ast.parse((src or APPLY_RUNNERS).read_text(encoding="utf-8"))
    calls = {
        f.name: {n.func.id for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        for f in ast.walk(tree)
        if isinstance(f, ast.FunctionDef)
    }
    hot, grew = {"_apply"}, True
    while grew:
        new = {f for f, c in calls.items() if c & hot} - hot
        hot, grew = hot | new, bool(new)
    out: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Dict):
            pairs = zip(n.keys, n.values)
        elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Subscript):
            pairs = [(n.targets[0].slice, n.value)]
        else:
            continue
        for k, v in pairs:
            if isinstance(k, ast.Constant) and isinstance(k.value, str) and isinstance(v, ast.Name) and v.id in hot:
                out.add(k.value)
    return out


def plan(changed: list[str], imap: dict, cases_doc: dict, apply_cases: set[str] | None = None) -> dict:
    """Required case ids of this change, grouped by runner. `ok` False = the scoped lane refuses."""
    reg = {c["id"]: c for c in cases_doc.get("cases") or []}
    req: set[str] = set()
    unmapped, hits, refusals = [], {}, []
    for path in changed:
        feats = [f for f, v in imap["features"].items() if any(fnmatch.fnmatch(path, g) for g in v["globs"])]
        hits[path] = feats
        if not feats:
            unmapped.append(path)
            refusals.append(f"[unmapped] {path}: no feature in the impact map covers it (add it to release_impact_map.json)")
        for f in feats:
            req |= set(imap["features"][f]["cases"])
    if not changed:
        refusals.append("[empty] empty diff: nothing to release")
    if changed and not req:
        refusals.append("[empty] the change requires no case: a scoped run with nothing to run proves nothing")
    try:
        hot = apply_posting_cases() if apply_cases is None else set(apply_cases)
    except (OSError, SyntaxError) as e:
        hot = set(req)
        refusals.append(f"[apply-limit] cannot read the matrix runners to rule out /api/apply posts: {e}")
    for cid in sorted(req & hot):
        refusals.append(
            f"[apply-limit] required case {cid} posts to /api/apply; staging smoke --mode full has just spent the "
            "5-per-600s apply budget of this runner IP, so the scoped lane refuses (use the full lane)"
        )
    by_needs: dict[str, list[str]] = {}
    for cid in sorted(req):
        c = reg.get(cid)
        if c is None:
            refusals.append(f"[registry] required case {cid} is not in cases.json")
        elif c.get("phase") != "pre_deploy" or c.get("needs") not in NEEDS_ORDER:
            refusals.append(f"[registry] required case {cid} cannot run on staging (phase {c.get('phase')!r}, needs {c.get('needs')!r})")
        else:
            by_needs.setdefault(c["needs"], []).append(cid)
    return {
        "gate": "greenjobs_release_impact_plan",
        "lane": "scoped",
        "impact_map_version": imap.get("version"),
        "files": changed,
        "file_features": hits,
        "unmapped_files": unmapped,
        "required_cases": sorted(req),
        "by_needs": by_needs,
        "sites": {cid: [s for s in reg[cid].get("sites") or [] if s != "-"] for cid in sorted(req) if cid in reg},
        "refusals": refusals,
        "ok": not refusals,
    }


def scoped_judge(pl: dict, release: list[dict], sha: str, baseline_sha: str | None = None) -> dict:
    """Scoped record: every required case PASS on every site it lists; nothing outside the required set was run."""
    blocking = list(pl["refusals"])
    rows: dict[str, dict[str, str]] = {}
    for d in release:
        for r in d.get("rows") or []:
            if not isinstance(r, dict) or not r.get("case_id"):
                blocking.append(f"[rows] a result row without a case id: {str(r)[:80]}")
                continue
            cid, site = r["case_id"], str(r.get("site"))
            if site in rows.get(cid, {}):
                # last-row-wins let a later PASS hide an earlier FAIL of the same case and site
                blocking.append(f"[rows] duplicate result row for {cid} on site {site!r}")
                if RANK.get(str(r.get("status")), RANK["FAIL"]) <= RANK.get(rows[cid][site], RANK["FAIL"]):
                    continue  # keep the worse of the two
            elif cid in pl["sites"] and site not in (pl["sites"][cid] or ["-"]):
                blocking.append(f"[rows] unexpected site {site!r} for {cid} (registered: {pl['sites'][cid]})")
            rows.setdefault(cid, {})[site] = str(r.get("status"))
    cases = {}
    for cid in pl["required_cases"]:
        got = rows.get(cid) or {}
        st = "SKIP" if not got else ("PASS" if all(v == "PASS" for v in got.values()) else
                                     max((v if v in RANK else "FAIL" for v in got.values()), key=RANK.get))
        gap = [s for s in pl["sites"].get(cid, []) if got.get(s) != "PASS"]
        cases[cid] = {"release": st, "sites": got}
        if st != "PASS":
            blocking.append(f"[required] {cid}: {st} (a required case must PASS; SKIP / BLOCKED is not PASS)")
        elif gap:
            blocking.append(f"[required] {cid}: no PASS row for site(s) {gap}")
    extra = sorted(set(rows) - set(pl["required_cases"]))
    if extra:
        blocking.append(f"[scope] case(s) outside the required set were run: {extra}")
    return {
        "gate": "greenjobs_release_impact",
        "lane": "scoped",
        "sha": sha,
        "baseline_sha": baseline_sha,
        "impact_map_version": pl["impact_map_version"],
        "files": pl["files"],
        "file_features": pl["file_features"],
        "unmapped_files": pl["unmapped_files"],
        "required_cases": pl["required_cases"],
        "executed_cases": sorted(rows),
        "cases": cases,
        "blocking": blocking,
        "verdict": "FAIL" if blocking else "PASS",
    }


def verify_scoped_record(rec, sha: str, imap: dict | None = None, cases_doc: dict | None = None) -> list[str]:
    """Why a scoped record cannot vouch for `sha` (empty = it can). Re-resolves the required set from the record's own
    file list with THIS tooling's map, so a record written under a looser map is refused."""
    if not isinstance(rec, dict) or rec.get("gate") != "greenjobs_release_impact" or rec.get("lane") != "scoped":
        return ["no scoped release-impact record (gate greenjobs_release_impact, lane scoped)"]
    why = []
    if rec.get("sha") != sha:
        why.append(f"record is for {str(rec.get('sha'))[:12]!r}, not {sha[:12]}")
    if rec.get("verdict") != "PASS" or rec.get("blocking"):
        why.append(f"record verdict {rec.get('verdict')!r} ({len(rec.get('blocking') or [])} blocking)")
    try:
        pl = plan(sorted(rec.get("files") or []), imap or _load(IMPACT_MAP), cases_doc or _load(CASES))
    except (OSError, ValueError, KeyError, TypeError) as e:
        return why + [f"required set cannot be re-resolved: {type(e).__name__}: {e}"]
    why += pl["refusals"]
    if pl["required_cases"] != sorted(rec.get("required_cases") or []):
        why.append(f"required set of the record {rec.get('required_cases')} != re-resolved {pl['required_cases']}")
    if sorted(rec.get("executed_cases") or []) != pl["required_cases"]:
        why.append(f"executed cases {rec.get('executed_cases')} != required {pl['required_cases']}")
    cs = rec.get("cases") if isinstance(rec.get("cases"), dict) else {}
    bad = [c for c in pl["required_cases"] if (cs.get(c) or {}).get("release") != "PASS"]
    if bad:
        why.append(f"required case(s) not PASS in the record: {bad}")
    return why


def _changed_from(a) -> list[str]:
    if a.changed:
        text = sys.stdin.read() if a.changed == "-" else Path(a.changed).read_text(encoding="utf-8")
        return sorted({x.strip() for x in text.splitlines() if x.strip()})
    if not (a.baseline_sha and a.sha and SHA40.fullmatch(a.baseline_sha) and SHA40.fullmatch(a.sha)):
        raise ValueError("--baseline-sha and --sha must be full 40-hex shas (or pass --changed)")
    import subprocess

    out = subprocess.run(["git", "-C", a.repo, "diff", "--name-only", f"{a.baseline_sha}..{a.sha}"],
                         check=True, capture_output=True, text=True).stdout
    return sorted(p for p in out.splitlines() if p.strip())


def _scoped_cli(a) -> int:
    try:
        pl = plan(_changed_from(a), _load(a.impact_map), _load(a.cases))
        rec = pl if a.cmd == "plan" else scoped_judge(pl, [_load(p) for p in a.release], a.sha or "", a.baseline_sha)
    except Exception as e:  # noqa: BLE001 - any unreadable input refuses the lane (git, files, map shape)
        print(f"::error title=Scoped lane refused::[input] {type(e).__name__}: {e}")
        return 2
    rec["evaluated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
    for w in rec["refusals"] if a.cmd == "plan" else rec["blocking"]:
        print(f"::error title=Scoped lane {'refused' if a.cmd == 'plan' else 'blocked'}::{w}")
    if a.cmd == "plan":
        print(f"scoped plan: {len(pl['files'])} file(s) -> required {pl['required_cases']} ok={pl['ok']}")
        return 0 if pl["ok"] else 1
    print("scoped release-impact judge:", rec["verdict"], f"required {rec['required_cases']} ({len(rec['blocking'])} blocking)")
    return 0 if rec["verdict"] == "PASS" else 1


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
    for name in ("plan", "scoped"):
        sp = sub.add_parser(name)
        sp.add_argument("--changed")
        sp.add_argument("--repo", default=".")
        sp.add_argument("--baseline-sha")
        sp.add_argument("--sha")
        sp.add_argument("--impact-map", default=str(IMPACT_MAP))
        sp.add_argument("--cases", default=str(CASES))
        sp.add_argument("--out", required=name == "scoped")
        if name == "scoped":
            sp.add_argument("--release", nargs="*", default=[])
    a = ap.parse_args(argv)
    if a.cmd in ("plan", "scoped"):
        return _scoped_cli(a)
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
