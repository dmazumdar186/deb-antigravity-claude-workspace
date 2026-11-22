"""Offline tests for ops/acceptance_score.py (scoring maths, check kinds, blocked handling, --write)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "acceptance_score",
    ROOT / "execution/gtm_client_workflows/greenjobs_redesign/ops/acceptance_score.py",
)
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

HEAD = "| ID | Requirement | Source | W | Check | Status | Evidence |\n|---|---|---|---|---|---|---|\n"


def write(tmp: Path, rows: list[str]) -> Path:
    p = tmp / "CHECK.md"
    p.write_text("# t\n\n" + HEAD + "\n".join(rows) + "\n", encoding="utf-8")
    return p


def test_scores_both_ways_and_blocked_never_passes(tmp_path, capsys):
    ev = tmp_path / "e.json"
    ev.write_text(json.dumps({"x": [1, 2]}), encoding="utf-8")
    rows = [
        "| A1 | grep hit | s | 3 | `grep execution/gtm_client_workflows/greenjobs_redesign/ops/acceptance_score.py ~ def main¦nothing` | | |",
        f"| A2 | json | s | 2 | `json {ev} ~ all(v > 0 for v in d['x'])` | | |",
        "| A3 | known gap | s | 5 | `fail ~ not built` | | |",
        "| B-1 | waits | s | 10 | `blocked ~ Keith ~ sign-off` | | |",
    ]
    p = write(tmp_path, rows)
    items = [S.grade(i, offline=True) for i in S.parse(p)]
    st = {i["id"]: i["status"] for i in items}
    assert st == {"A1": "PASS", "A2": "PASS", "A3": "FAIL", "B-1": "BLOCKED(Keith)"}
    total = sum(i["w"] for i in items)
    passed = sum(i["w"] for i in items if i["status"] == "PASS")
    assert (passed, total) == (5, 20)


def test_url_checks_block_offline_and_refuse_non_staging(tmp_path):
    st, _ = S.run_check(
        "url https://greenjobs-stg-uk.pages.dev/uk/ ~ 200", offline=True
    )
    assert st == "BLOCKED(offline)"
    assert S.http("https://www.greenjobs.co.uk/")[0] == -1  # production is never probed


def test_nogrep_and_missing_file(tmp_path):
    assert (
        S.run_check(
            "nogrep execution/gtm_client_workflows/greenjobs_redesign/ops/acceptance_score.py ~ zz_never_zz",
            False,
        )[0]
        == "PASS"
    )
    assert S.run_check("file does/not/exist.txt", False)[0] == "FAIL"
    assert S.run_check("json does/not/exist.json ~ True", False)[0] == "FAIL"


def test_bad_json_expression_fails_closed(tmp_path):
    ev = tmp_path / "e.json"
    ev.write_text("{}", encoding="utf-8")
    assert S.run_check(f"json {ev} ~ d['missing']['key'] > 1", False)[0] == "FAIL"
    assert (
        S.run_check(f"json {ev} ~ __import__('os')", False)[0] == "FAIL"
    )  # no builtins


def test_write_updates_status_column(tmp_path, monkeypatch):
    p = write(tmp_path, ["| A1 | x | s | 1 | `fail ~ gap` | old | ev |"])
    monkeypatch.setattr(
        "sys.argv",
        ["acceptance_score.py", "--checklist", str(p), "--offline", "--write"],
    )
    assert S.main() == 1
    line = [
        ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.startswith("| A1")
    ][0]
    assert "**FAIL**" in line and "old" not in line and "| ev |" in line


def test_real_checklist_parses_with_unique_ids():
    items = S.parse(S.CHECKLIST)
    ids = [i["id"] for i in items]
    assert len(items) >= 100 and len(ids) == len(set(ids))
    assert all(i["w"] in (1, 2, 3, 5) for i in items)
