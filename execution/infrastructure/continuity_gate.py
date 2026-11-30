"""Continuity gate: every running system keeps 2 backups, 2 workarounds, 2 fallbacks per critical function.

description: Reads docs/continuity/systems.json (the running systems) and docs/continuity/<id>.json (one register per
  system, .claude/rules/continuity.md). Per function it counts layers of each kind that are `ready` (status "ready",
  a failure_domain different from the primary's and from the other layers of that function, a last_drill within
  --max-drill-days). Prints one line per system/function with the counts and every gap. Read-only, no network.
inputs: [--max-drill-days 90] [--system ID] [--json] [--root PATH]
outputs: stdout lines "<system>/<function>: backups r/2, workarounds r/2, fallbacks r/2 [gaps...]"; exit 0 when every
  function of every running system has 2 ready of each kind, 1 when any gap (missing register, too few, shared
  failure domain, stale or absent drill, pending_spend), 2 on an unreadable or malformed register
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KINDS = ("backups", "workarounds", "fallbacks")
NEED = 2


def check_function(
    name: str, fn: dict, today: date, max_days: int
) -> tuple[dict, list[str]]:
    primary_dom = (fn.get("primary") or {}).get("failure_domain", "")
    counts, gaps, seen = {}, [], {primary_dom} if primary_dom else set()
    for kind in KINDS:
        ready = 0
        for i, layer in enumerate(fn.get(kind) or []):
            tag = f"{kind}[{i}]"
            status, dom = layer.get("status", "missing"), layer.get(
                "failure_domain", ""
            )
            if status != "ready":
                gaps.append(f"{tag} {status}")
                continue
            if not dom or dom in seen:
                gaps.append(f"{tag} shares failure domain '{dom or '?'}'")
                continue
            drill = layer.get("last_drill")
            try:
                stale = drill is None or date.fromisoformat(drill) < today - timedelta(
                    days=max_days
                )
            except ValueError:
                stale = True
            if stale:
                gaps.append(
                    f"{tag} drill {'missing' if drill is None else 'stale ' + str(drill)}"
                )
                continue
            seen.add(dom)
            ready += 1
        if ready < NEED:
            gaps.append(f"{kind} {ready}/{NEED} ready")
        counts[kind] = ready
    return counts, gaps


def run(
    root: Path, only: str | None, max_days: int, today: date
) -> tuple[int, list[dict]]:
    cdir = root / "docs" / "continuity"
    systems = json.loads((cdir / "systems.json").read_text(encoding="utf-8"))["systems"]
    rows, worst = [], 0
    for sysd in systems:
        sid = sysd["id"]
        if only and sid != only:
            continue
        reg_path = cdir / f"{sid}.json"
        if not reg_path.is_file():
            rows.append({"system": sid, "function": "*", "gaps": ["no register"]})
            worst = max(worst, 1)
            continue
        try:
            reg = json.loads(reg_path.read_text(encoding="utf-8"))
            fns = reg["functions"]
        except (json.JSONDecodeError, KeyError) as e:
            rows.append(
                {"system": sid, "function": "*", "gaps": [f"malformed register: {e}"]}
            )
            worst = 2
            continue
        for name, fn in fns.items():
            counts, gaps = check_function(name, fn, today, max_days)
            rows.append(
                {"system": sid, "function": name, "counts": counts, "gaps": gaps}
            )
            if gaps:
                worst = max(worst, 1)
    return worst, rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--max-drill-days", type=int, default=90)
    ap.add_argument("--system")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--root", type=Path, default=ROOT)
    a = ap.parse_args(argv)
    try:
        code, rows = run(a.root, a.system, a.max_drill_days, date.today())
    except (OSError, json.JSONDecodeError, KeyError) as e:
        print(f"continuity_gate: cannot read registers: {e}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps({"exit": code, "rows": rows}, indent=1))
    else:
        for r in rows:
            c = r.get("counts")
            cs = ", ".join(f"{k} {c[k]}/{NEED}" for k in KINDS) if c else ""
            print(
                f"{r['system']}/{r['function']}: {cs}{' | ' if cs and r['gaps'] else ''}{'; '.join(r['gaps']) or 'OK'}"
            )
        print(
            f"continuity: {'OK' if code == 0 else 'GAPS'} ({sum(1 for r in rows if r['gaps'])} of {len(rows)} with gaps)"
        )
    return code


if __name__ == "__main__":
    sys.exit(main())
