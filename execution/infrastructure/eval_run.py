"""Run a project's eval sheet, or calibrate a judge against its human-graded golden rows.

description: CLI over execution/modules/eval_sheet.py (directive: directives/infrastructure/eval_sheets.md).
             `run` grades evals/{project}/golden.jsonl against rubric.json, prints the scorecard and
             verdict, and appends a hash-chained row to history.jsonl (same rubric/golden/evidence/grader
             as the last row = no new row). `calibrate` scores a judge's verdict jsonl against the human
             answers and writes calibration.json. Offline by default; Jev only with --grader jev --live.
inputs: run --project P [--grader offline|jev] [--live] [--max-usd 0.50] [--root DIR] [--no-history];
        calibrate --project P --judge NAME --verdicts FILE.jsonl [--root DIR];
        env OPENROUTER_API_KEY only for --live.
outputs: stdout scorecard; evals/P/history.jsonl row; evals/P/calibration.json; Jev cost row in
         .tmp/jev_ledger.jsonl when --live. Exit 0 PASS / TOO_EASY / TRUSTED, 1 FAIL, 2 INSUFFICIENT /
         UNCALIBRATED, 3 error (malformed input, budget refusal, broken history chain).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from execution.modules import eval_sheet as es  # noqa: E402

EXIT = {
    "PASS": 0,
    "FAIL": 1,
    "INSUFFICIENT": 2,
    "TOO_EASY": 0,  # passes the bar; a signal to add harder rows, not a release block
    "TRUSTED": 0,
    "UNCALIBRATED": 2,
}


def cmd_run(a: argparse.Namespace) -> int:
    pdir = es.project_dir(a.project, a.root)
    rubric = es.load_rubric(pdir)
    rows = es.load_golden(pdir, rubric)
    g = es.grade(
        rubric,
        rows,
        grader=a.grader,
        live=a.live,
        max_usd=a.max_usd,
        base=es.ROOT,
        project=a.project,
    )
    card = es.score(rubric, g["answers"])
    v = es.verdict(rubric, card)
    print(es.scorecard_text(a.project, rubric, card, v, g["jev"]))
    if not a.no_history:
        entry = {
            "project": a.project,
            "rubric_sha": es.file_sha(pdir / "rubric.json"),
            "golden_sha": es.file_sha(pdir / "golden.jsonl"),
            "refs_sha": es.refs_sha(rows, es.ROOT),
            "grader": a.grader + ("+live" if a.live and a.grader == "jev" else ""),
            "stage": v["stage"],
            "verdict": v["verdict"],
            "scores": card["scores"],
            "harmful_rate": card["harmful_rate"],
            "n_rows": card["n_rows"],
            "n_human": card["n_human"],
            "fails": len(card["fails"]),
            "needs_review": len(card["needs_review"]),
        }
        added, row = es.append_history(pdir, entry)
        print(
            f"history: {'appended ' + row['row_hash'] if added else 'unchanged (same run key as last row)'}"
        )
    return EXIT[v["verdict"]]


def cmd_calibrate(a: argparse.Namespace) -> int:
    pdir = es.project_dir(a.project, a.root)
    rubric = es.load_rubric(pdir)
    golden = es.load_golden(pdir, rubric)
    vpath = Path(a.verdicts)
    if not vpath.is_file():
        raise es.EvalError(f"verdicts file not found: {vpath}")
    res = es.calibrate(golden, es.read_jsonl(vpath, "verdicts"))
    res.update(
        judge=a.judge,
        golden_sha=es.file_sha(pdir / "golden.jsonl"),
        verdicts_sha=es.file_sha(vpath),
    )
    out = pdir / "calibration.json"
    try:
        cur = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    except json.JSONDecodeError as exc:
        raise es.EvalError(f"calibration.json malformed: {exc.msg}") from exc
    cur[a.judge] = res
    text = json.dumps(dict(sorted(cur.items())), indent=2, sort_keys=True) + "\n"
    if (
        not out.exists() or out.read_text(encoding="utf-8") != text
    ):  # idempotent: rewrite only on change
        out.write_text(text, encoding="utf-8")

    def f(x: object) -> str:
        return "n/a" if x is None else f"{x:.2%}"  # type: ignore[str-format]

    print(
        f"calibration {a.project} judge={a.judge}: n={res['n']} agreement={f(res['agreement'])} "
        f"precision(no)={f(res['precision'])} recall(no)={f(res['recall'])} abstained={res['abstained']} "
        f"unmatched={res['unmatched']}"
    )
    print(f"STATUS: {res['status']}  ({res['rule']})")
    return EXIT[res["status"]]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--project", required=True)
    p.add_argument("--grader", choices=["offline", "jev"], default="offline")
    p.add_argument(
        "--live",
        action="store_true",
        help="actually call Jev (paid); default is a dry run",
    )
    p.add_argument("--max-usd", type=float, default=0.50)
    p.add_argument(
        "--root", type=Path, default=None, help="evals root (default <repo>/evals)"
    )
    p.add_argument("--no-history", action="store_true")
    p = sub.add_parser("calibrate")
    p.add_argument("--project", required=True)
    p.add_argument("--judge", required=True)
    p.add_argument("--verdicts", required=True)
    p.add_argument("--root", type=Path, default=None)
    a = ap.parse_args(argv)
    try:
        return cmd_run(a) if a.cmd == "run" else cmd_calibrate(a)
    except es.EvalError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
