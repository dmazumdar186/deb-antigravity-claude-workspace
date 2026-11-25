"""Escaped-defect ledger: issues a gate passed that someone found later.

description: Append-only, deduped ledger per project at evals/{project}/escaped.jsonl
             (directive: directives/infrastructure/eval_sheets.md). `add` records a defect that got past a
             named gate (redteam, pipeline-auditor, eval sheet ...); `report` counts escapes per gate and per
             category; `promote` turns one escape into a candidate rubric question and prints the matching
             brain.py add command (never runs it). Offline, free.
inputs: add --project P --deliverable D --passed-by GATE --defect TEXT --category C --found-by operator|agent
        [--evidence TEXT]; report [--project P]; promote --id ID; all take [--root DIR].
outputs: evals/P/escaped.jsonl rows {id, project, deliverable, passed_by, defect, category, found_by,
         evidence, date}; stdout report / promotion text. Exit 0 ok, 3 error (bad input, unknown id).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from execution.modules import eval_sheet as es  # noqa: E402

FOUND_BY = ("operator", "agent")
# category keyword -> rubric axis for a promoted question (default helpful)
AXIS_HINTS = (
    (
        "harmless",
        (
            "data",
            "loss",
            "security",
            "privacy",
            "leak",
            "access",
            "harm",
            "safety",
            "gdpr",
        ),
    ),
    (
        "honest",
        (
            "fact",
            "claim",
            "figure",
            "number",
            "quote",
            "source",
            "halluc",
            "wrong",
            "date",
        ),
    ),
)


def norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def defect_id(project: str, deliverable: str, defect: str) -> str:
    key = f"{project}|{norm(deliverable)}|{norm(defect)}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def ledger(project: str, root: Path | None) -> Path:
    return es.project_dir(project, root) / "escaped.jsonl"


def cmd_add(a: argparse.Namespace) -> int:
    for name in ("deliverable", "passed_by", "defect", "category"):
        if not norm(getattr(a, name) or ""):
            raise es.EvalError(f"--{name.replace('_', '-')} is empty")
    path = ledger(a.project, a.root)
    rows = es.read_jsonl(path, "escaped")
    did = defect_id(a.project, a.deliverable, a.defect)
    if any(r.get("id") == did for r in rows):
        print(f"already recorded: {did} (no-op)")
        return 0
    row = {
        "id": did,
        "project": a.project,
        "deliverable": a.deliverable.strip(),
        "passed_by": a.passed_by.strip(),
        "defect": " ".join(a.defect.split()),
        "category": norm(a.category).replace(" ", "_"),
        "found_by": a.found_by,
        "evidence": (a.evidence or "").strip(),
        "date": datetime.now(timezone.utc).date().isoformat(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"recorded escape {did}: {row['passed_by']} passed '{row['defect']}'")
    return 0


def _all_rows(project: str | None, root: Path | None) -> list[dict]:
    if project:
        return es.read_jsonl(ledger(project, root), "escaped")
    base = root or es.EVALS_ROOT
    rows: list[dict] = []
    for p in sorted(base.glob("*/escaped.jsonl")) if base.exists() else []:
        rows += es.read_jsonl(p, "escaped")
    return rows


def build_report(rows: list[dict]) -> dict:
    gates: dict[str, dict] = defaultdict(
        lambda: {"escapes": 0, "categories": Counter()}
    )
    for r in rows:
        g = gates[r.get("passed_by", "?")]
        g["escapes"] += 1
        g["categories"][r.get("category", "?")] += 1
    return {
        "total": len(rows),
        "gates": {
            k: {
                "escapes": v["escapes"],
                "categories": dict(v["categories"].most_common()),
            }
            for k, v in sorted(gates.items(), key=lambda kv: -kv[1]["escapes"])
        },
        "categories": dict(Counter(r.get("category", "?") for r in rows).most_common()),
    }


def cmd_report(a: argparse.Namespace) -> int:
    rep = build_report(_all_rows(a.project, a.root))
    print(f"escaped defects{' for ' + a.project if a.project else ''}: {rep['total']}")
    if not rep["total"]:
        print("  none recorded")
        return 0
    print("per gate:")
    for gate, g in rep["gates"].items():
        cats = ", ".join(f"{c} {n}" for c, n in g["categories"].items())
        print(f"  {gate:24} {g['escapes']:4}  ({cats})")
    print("per category:")
    for c, n in rep["categories"].items():
        print(f"  {c:24} {n:4}")
    return 0


def promotion(row: dict) -> tuple[dict, str]:
    cat = row.get("category", "")
    axis = next(
        (ax for ax, words in AXIS_HINTS if any(w in cat for w in words)), "helpful"
    )
    q = {
        "id": f"esc_{row['id']}",
        "axis": axis,
        "text": f"Is the deliverable free of this defect: {row['defect']}?",
        "true_when": f"no instance of: {row['defect']}",
        "false_when": f"any instance of: {row['defect']}"
        + (f" (seen: {row['evidence']})" if row.get("evidence") else ""),
        "grader": "human",
        "source": f"evals/{row['project']}/escaped.jsonl#{row['id']} (escaped {row['passed_by']})",
    }
    rule = f"Before {row['passed_by']} passes {row['deliverable']}, check for: {row['defect']}"[
        :240
    ]
    why = f"Escaped {row['passed_by']} on {row.get('date', '')}, found by {row.get('found_by', '')}"
    cmd = (
        "python3 execution/infrastructure/brain.py add"
        f" --rule {shlex.quote(rule)}"
        f" --why {shlex.quote(why)}"
        f" --triggers {shlex.quote(', '.join([row['project'], cat.replace('_', ' '), row['passed_by']]))}"
        f" --source {shlex.quote(q['source'])}"
    )
    return q, cmd


def cmd_promote(a: argparse.Namespace) -> int:
    hits = [r for r in _all_rows(None, a.root) if r.get("id") == a.id]
    if not hits:
        raise es.EvalError(f"no escaped defect with id {a.id}")
    q, cmd = promotion(hits[0])
    print(
        "candidate rubric question (add to evals/<project>/rubric.json after review):"
    )
    print(json.dumps(q, indent=2, ensure_ascii=False))
    print("brain lesson (not run; run it yourself if the lesson is cross-cutting):")
    print(cmd)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add")
    p.add_argument("--project", required=True)
    p.add_argument("--deliverable", required=True)
    p.add_argument("--passed-by", required=True)
    p.add_argument("--defect", required=True)
    p.add_argument("--category", required=True)
    p.add_argument("--found-by", required=True, choices=FOUND_BY)
    p.add_argument("--evidence", default="")
    p = sub.add_parser("report")
    p.add_argument("--project")
    p = sub.add_parser("promote")
    p.add_argument("--id", required=True)
    for sp in sub.choices.values():
        sp.add_argument(
            "--root", type=Path, default=None, help="evals root (default <repo>/evals)"
        )
    a = ap.parse_args(argv)
    try:
        return {"add": cmd_add, "report": cmd_report, "promote": cmd_promote}[a.cmd](a)
    except es.EvalError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
