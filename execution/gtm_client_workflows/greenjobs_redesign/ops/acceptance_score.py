"""Score the GreenJobs go-live acceptance checklist (qa/ACCEPTANCE_CHECKLIST.md) against the 97% ship bar.

description: Parses every line item of the checklist table (ID | Requirement | Source | W | Check | Status |
  Evidence), runs its Check spec, sets Status to PASS / FAIL / BLOCKED(<who>), and scores
  weighted PASS / total weight, both over every item and over the items not blocked by an external party.
  Check specs (several joined by " ; ", all must hold):
    grep PATH ~ REGEX     the file matches REGEX (evidence: file:line)
    nogrep PATH ~ REGEX   the file does not match
    test PATH ~ REGEX     the test file names it AND the last full suite run was green (qa/evidence/run_tests_*.log)
    file PATH             the file exists
    json PATH ~ EXPR      EXPR (Python expression over `d`, the parsed JSON; no builtins) is true
    url URL ~ CODE [~ REGEX]  live GET (no redirect follow) answers CODE and REGEX matches the response headers
                          (one "name: value" line each, names lower-cased, e.g. location: /uk/jobs/) or the body;
                          staging only
    fail ~ REASON         a known, evidenced defect (FAIL)
    blocked ~ WHO ~ WHY   waits on an external party (BLOCKED(WHO)); a blocked item never counts as PASS
  "¦" in a REGEX means "|" (a literal pipe would split the Markdown table). Path shorthands: $W (Worker/ops code
  root), $PW (platform_worker), $M (migration deliverable), $T (tests), $S (board source), $QA (qa dir).
inputs: [--checklist FILE] [--offline] (url checks become BLOCKED(offline)) [--write] (rewrite the Status column)
  [--json OUT] [--bar 97]
outputs: stdout table + score lines; --json writes per-item results; --write updates the checklist's Status
  column in place; exit 0 when the all-items score >= --bar, else 1.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[4]
SHORT = {
    "$PW": "execution/gtm_client_workflows/greenjobs_redesign/platform_worker",
    "$W": "execution/gtm_client_workflows/greenjobs_redesign",
    "$M": "deliverables/greenjobs_migration_2026-11-06",
    "$QA": "deliverables/greenjobs_migration_2026-11-06/qa",
    "$T": "tests/greenjobs_redesign",
    "$S": "deliverables/greenjobs_redesign_2026-09-22/src",
}
CHECKLIST = ROOT / SHORT["$QA"] / "ACCEPTANCE_CHECKLIST.md"
ROW = re.compile(r"^\|\s*([A-Z][A-Za-z0-9.-]*)\s*\|")  # U-A5b, U-J14b: lower-case suffixes count


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def expand(p: str) -> str:
    for k in sorted(SHORT, key=len, reverse=True):
        p = p.replace(k, SHORT[k])
    return p.strip()


def rx(s: str) -> re.Pattern:
    return re.compile(s.strip().replace("¦", "|"), re.M)


def suite_green() -> tuple[bool, str]:
    logs = sorted((ROOT / SHORT["$QA"] / "evidence").glob("run_tests_*.log"))
    if not logs:
        return False, "no run_tests log in qa/evidence"
    t = logs[-1].read_text(encoding="utf-8", errors="replace")
    green, exit0 = "ALL GREEN" in t, "EXIT=0" in t
    why = (
        "ALL GREEN, EXIT=0"
        if green and exit0
        else ("no EXIT=0 line" if green else "not green")
    )
    return green and exit0, f"{logs[-1].relative_to(ROOT)}: {why}"


def grep(path: str, pattern: str) -> tuple[bool, str]:
    f = ROOT / expand(path)
    if not f.is_file():
        return False, f"{expand(path)} missing"
    text = f.read_text(encoding="utf-8", errors="replace")
    m = rx(pattern).search(text)
    if not m:
        return False, f"{expand(path)}: no match for /{pattern.strip()}/"
    line = text.count("\n", 0, m.start()) + 1
    return True, f"{expand(path)}:{line}"


def _fold(headers, body: str) -> str:
    """Headers as 'name: value' lines (lower-cased names), a blank line, then the body: one text for the REGEX."""
    lines = "\n".join(f"{k.lower()}: {v}" for k, v in headers.items())
    return lines + "\n\n" + body


def http(url: str) -> tuple[int, str]:
    host = urlparse(url).hostname or ""
    if not (host.endswith(".pages.dev") or host.endswith(".workers.dev")):
        return -1, "refused: not a staging host"
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) greenjobs-acceptance-score/1.1"
            },
        )
        with urllib.request.build_opener(NoRedirect).open(req, timeout=20) as r:
            return r.status, _fold(r.headers, r.read(500_000).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, _fold(e.headers, e.read(50_000).decode("utf-8", "replace"))
    except (
        Exception
    ) as e:  # network failure: reported as status 0, the item FAILs with the reason
        return 0, type(e).__name__


def run_check(spec: str, offline: bool) -> tuple[str, str]:
    """-> (PASS|FAIL|BLOCKED(who), evidence) for one check."""
    parts = [p.strip() for p in spec.split(" ~ ")]
    head = parts[0].split(None, 1)
    kind, arg = head[0], (head[1] if len(head) > 1 else "")
    if kind == "grep":
        ok, ev = grep(arg, parts[1])
        return ("PASS" if ok else "FAIL"), ev
    if kind == "nogrep":
        ok, ev = grep(arg, parts[1])
        return ("FAIL" if ok else "PASS"), (
            f"unexpected match {ev}" if ok else f"{expand(arg)}: absent as required"
        )
    if kind == "test":
        ok, ev = grep(arg, parts[1])
        green, gev = suite_green()
        return ("PASS" if ok and green else "FAIL"), f"{ev}; {gev}"
    if kind == "file":
        f = ROOT / expand(arg)
        return (
            "PASS" if f.exists() else "FAIL"
        ), f"{expand(arg)} {'exists' if f.exists() else 'missing'}"
    if kind == "json":
        f = ROOT / expand(arg)
        if not f.is_file():
            return "FAIL", f"{expand(arg)} missing"
        d = json.loads(f.read_text(encoding="utf-8"))
        try:
            ok = bool(
                eval(
                    parts[1],
                    # d in globals: generator expressions in EXPR cannot see eval's locals
                    {
                        "__builtins__": {
                            "len": len,
                            "all": all,
                            "any": any,
                            "max": max,
                        },
                        "d": d,
                    },
                )
            )  # noqa: S307 (own checklist file)
        except (
            Exception
        ) as e:  # a bad path in the expression is a FAIL with the reason, never a pass
            return "FAIL", f"{expand(arg)}: {parts[1]} -> {type(e).__name__}"
        return ("PASS" if ok else "FAIL"), f"{expand(arg)}: {parts[1]} is {ok}"
    if kind == "url":
        if offline:
            return "BLOCKED(offline)", f"{arg} not probed (--offline)"
        code, body = http(arg)
        want = int(parts[1])
        matched = len(parts) < 3 or bool(rx(parts[2]).search(body))
        ok = code == want and matched
        loc = re.search(r"^location: (\S+)", body, re.M)
        return ("PASS" if ok else "FAIL"), f"GET {arg} -> {code}" + (
            f" -> {loc.group(1)}" if loc else ""
        ) + ("" if len(parts) < 3 else f", /{parts[2]}/ {'found' if matched else 'not found'}")
    if kind == "fail":
        return "FAIL", parts[1] if len(parts) > 1 else "known defect"
    if kind == "blocked":
        return f"BLOCKED({parts[1]})", parts[2] if len(parts) > 2 else ""
    return "FAIL", f"unknown check kind {kind!r}"


def parse(path: Path) -> list[dict]:
    items = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not ROW.match(line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 7 or cells[0] == "ID":
            continue
        try:
            w = float(cells[3])
        except ValueError:
            continue
        items.append(
            {
                "line": i,
                "id": cells[0],
                "req": cells[1],
                "source": cells[2],
                "w": w,
                "check": cells[4].strip("`"),
                "status_cell": cells[5],
                "evidence_cell": cells[6],
            }
        )
    return items


def grade(item: dict, offline: bool) -> dict:
    statuses, evs = [], []
    for spec in [s for s in item["check"].split(" ; ") if s.strip()]:
        st, ev = run_check(spec.strip("` "), offline)
        statuses.append(st)
        evs.append(ev)
    if any(s == "FAIL" for s in statuses):
        st = "FAIL"
    elif any(s.startswith("BLOCKED") for s in statuses):
        st = next(s for s in statuses if s.startswith("BLOCKED"))
    else:
        st = "PASS"
    return {**item, "status": st, "auto_evidence": "; ".join(evs)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--checklist", type=Path, default=CHECKLIST)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--bar", type=float, default=97.0)
    a = ap.parse_args()
    items = [grade(it, a.offline) for it in parse(a.checklist)]
    if not items:
        print("no checklist items parsed", file=sys.stderr)
        return 2
    ids = [it["id"] for it in items]
    dupes = sorted({x for x in ids if ids.count(x) > 1})
    if dupes:
        print(f"duplicate ids: {dupes}", file=sys.stderr)
        return 2
    tot = sum(it["w"] for it in items)
    passed = sum(it["w"] for it in items if it["status"] == "PASS")
    ext = [it for it in items if it["status"].startswith("BLOCKED")]
    tot_ex = tot - sum(it["w"] for it in ext)
    score_all = 100 * passed / tot
    score_ex = 100 * passed / tot_ex if tot_ex else 0.0
    for it in items:
        print(f"{it['id']:<8} {it['w']:>3g} {it['status']:<34} {it['req'][:70]}")
    print(
        f"\nitems {len(items)}: PASS {sum(1 for i in items if i['status'] == 'PASS')}, "
        f"FAIL {sum(1 for i in items if i['status'] == 'FAIL')}, BLOCKED {len(ext)}"
    )
    print(f"score (all items)              = {passed:g} / {tot:g} = {score_all:.1f}%")
    print(
        f"score (excl. externally blocked) = {passed:g} / {tot_ex:g} = {score_ex:.1f}%"
    )
    print(f"ship bar {a.bar:g}%: {'MET' if score_all >= a.bar else 'NOT MET'}")
    fails = sorted([i for i in items if i["status"] == "FAIL"], key=lambda i: -i["w"])
    print(
        "\ntop FAIL by weight: "
        + ", ".join(f"{i['id']}({i['w']:g})" for i in fails[:10])
    )
    if a.json:
        a.json.write_text(
            json.dumps(
                {
                    "score_all": round(score_all, 2),
                    "score_excl_blocked": round(score_ex, 2),
                    "total_weight": tot,
                    "pass_weight": passed,
                    "blocked_weight": tot - tot_ex,
                    "items": [
                        {k: v for k, v in i.items() if k != "line"} for i in items
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    if a.write:
        lines = a.checklist.read_text(encoding="utf-8").splitlines()
        for it in items:
            cells = lines[it["line"]].strip().strip("|").split("|")
            cells[5] = f" **{it['status']}** "
            lines[it["line"]] = "|" + "|".join(cells) + "|"
        a.checklist.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if score_all >= a.bar else 1


if __name__ == "__main__":
    sys.exit(main())
