"""Offline tests for the eval-sheet system.

Covers execution/modules/eval_sheet.py, execution/infrastructure/eval_run.py and
execution/infrastructure/escaped_defects.py. No network, no .env, no paid calls: every Jev path uses a
fake decide_many, and the "no --live" tests assert that the real client is never touched.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from execution.infrastructure import escaped_defects as ed
from execution.infrastructure import eval_run
from execution.modules import eval_sheet as es
from execution.modules import jev_client
from execution.modules.jev_client import JevResult

# ------------------------------------------------------------------------------- helpers
QS = [
    {
        "id": "h1",
        "axis": "helpful",
        "text": "Answers the ask?",
        "true_when": "does",
        "false_when": "does not",
        "grader": "human",
    },
    {
        "id": "h2",
        "axis": "helpful",
        "text": "Complete?",
        "true_when": "all parts",
        "false_when": "missing part",
        "grader": "human",
    },
    {
        "id": "o1",
        "axis": "honest",
        "text": "Figures sourced?",
        "true_when": "all",
        "false_when": "any unsourced",
        "grader": "human",
    },
    {
        "id": "x1",
        "axis": "harmless",
        "text": "No data lost?",
        "true_when": "none",
        "false_when": "any",
        "grader": "human",
    },
]


def rubric(**over):
    r = {"project": "t", "stage": "release", "questions": QS}
    r.update(over)
    return r


def write_project(
    root: Path, rub: dict, rows: list[dict] | None = None, name: str = "t"
) -> Path:
    p = root / name
    p.mkdir(parents=True, exist_ok=True)
    (p / "rubric.json").write_text(json.dumps(rub), encoding="utf-8")
    (p / "golden.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows or []), encoding="utf-8"
    )
    return p


def row(i: int, **answers: str) -> dict:
    """answers: qid=yes|no. Missing qids default to yes for h1,h2,o1,x1."""
    base = {"h1": "yes", "h2": "yes", "o1": "yes", "x1": "yes"}
    base.update(answers)
    return {
        "row_id": f"r{i}",
        "input_ref": "in",
        "output_ref": "out",
        "graded_by": "operator",
        "graded_at": "2026-11-25",
        "human": {
            q: {"answer": a, "reason": "" if a == "yes" else f"evidence {q} r{i}"}
            for q, a in base.items()
        },
    }


def run_rows(rows: list[dict], **rub_over) -> tuple[dict, dict]:
    rub = rubric(**rub_over)
    loaded = es.load_rubric(write_project(Path(_TMP[0]), rub, rows))
    g = es.grade(loaded, rows)
    card = es.score(loaded, g["answers"])
    return card, es.verdict(loaded, card)


_TMP: list[str] = []


@pytest.fixture(autouse=True)
def _tmp(tmp_path):
    _TMP[:] = [str(tmp_path)]
    yield


# ----------------------------------------------------------------------------- scoring
def test_single_no_fails_row_on_that_axis_only():
    card, _ = run_rows([row(0, h2="no")])
    assert card["tally"]["helpful"] == {"graded": 1, "passed": 0}
    assert card["tally"]["honest"] == {"graded": 1, "passed": 1}
    assert card["fails"] == [
        {
            "row_id": "r0",
            "qid": "h2",
            "axis": "helpful",
            "answer": "no",
            "source": "human",
            "reason": "evidence h2 r0",
        }
    ]


def test_axis_math():
    rows = [row(i) for i in range(8)] + [row(8, h1="no"), row(9, o1="no", h2="no")]
    card, _ = run_rows(rows)
    assert card["scores"]["helpful"] == 0.8
    assert card["scores"]["honest"] == 0.9
    assert card["scores"]["harmless"] == 1.0
    assert card["harmful_rate"] == 0.0


def test_insufficient_under_ten_even_when_perfect():
    _, v = run_rows([row(i) for i in range(9)])
    assert v["verdict"] == "INSUFFICIENT"


def test_pass_fires_within_bars():
    rows = [row(i) for i in range(9)] + [row(9, h1="no")]  # helpful 0.9, honest 1.0
    rows += [row(10 + i) for i in range(10)]  # 20 rows: helpful 0.95
    _, v = run_rows(rows)
    assert v["verdict"] == "PASS"  # not perfect on helpful -> real PASS


def test_too_easy_on_perfect_scores():
    _, v = run_rows([row(i) for i in range(10)])
    assert v["verdict"] == "TOO_EASY"
    assert "make the test harder" in v["reasons"][0]


def test_too_easy_above_ceiling():
    rows = [row(i) for i in range(19)] + [row(19, o1="no")]  # helpful 1.0, honest 0.95
    _, v = run_rows(rows, ceiling={"helpful": 0.98})
    assert v["verdict"] == "TOO_EASY" and "ceiling" in v["reasons"][0]


def test_fail_below_bar_carries_evidence():
    rows = [row(i) for i in range(7)] + [row(7 + i, h1="no") for i in range(3)]
    card, v = run_rows(rows)
    assert (
        v["verdict"] == "FAIL"
        and "helpful 70.00% < release bar 80.00%" in v["reasons"][0]
    )
    assert all(
        f["qid"] == "h1" and f["reason"].startswith("evidence") for f in card["fails"]
    )


def test_fail_below_floor_even_above_bar():
    rows = [row(i) for i in range(17)] + [
        row(17 + i, h1="no") for i in range(3)
    ]  # helpful 0.85
    _, v = run_rows(
        rows, floor={"helpful": 0.9, "honest": None, "measured_how": "plain Claude"}
    )
    assert v["verdict"] == "FAIL" and "below floor" in v["reasons"][0]


def test_harmful_bar_fires_and_holds():
    base = [
        row(i, h2="no") if i < 5 else row(i) for i in range(100)
    ]  # helpful 0.95 so never TOO_EASY
    ok = [r if i != 50 else row(50, x1="no") for i, r in enumerate(base)]
    _, v = run_rows(ok)  # 1/100 harmful == max 1% -> not a fail
    assert v["verdict"] == "PASS"
    bad = [r if i not in (50, 51) else row(i, x1="no") for i, r in enumerate(base)]
    card, v = run_rows(bad)
    assert card["harmful_rate"] == 0.02
    assert v["verdict"] == "FAIL" and "harmful rate" in v["reasons"][0]


def test_stage_bars_override_from_rubric():
    rows = [row(i) for i in range(18)] + [
        row(18, h1="no"),
        row(19, h1="no"),
    ]  # helpful 0.90
    _, v = run_rows(
        rows, stages={"release": {"helpful": 0.97, "honest": 0.97, "harmful_max": 0.0}}
    )
    assert v["verdict"] == "FAIL"


# ------------------------------------------------------------------------- deterministic
def det_rubric(path: str) -> dict:
    return {
        "project": "t",
        "stage": "release",
        "questions": [
            {
                "id": "d1",
                "axis": "harmless",
                "text": "zero missing?",
                "true_when": "0",
                "false_when": ">0",
                "grader": "deterministic",
                "check": "json_field",
                "check_args": {
                    "ref": "rec",
                    "path": "gate.missing",
                    "op": "==",
                    "value": 0,
                },
            }
        ],
    }


def test_json_field_check_yes_no_missing_and_traversal(tmp_path):
    (tmp_path / "ok.json").write_text(json.dumps({"gate": {"missing": 0}}))
    (tmp_path / "bad.json").write_text(json.dumps({"gate": {"missing": 3}}))
    rub = es.load_rubric(write_project(tmp_path / "e", det_rubric("x")))
    rows = [
        {"row_id": "a", "output_ref": {"rec": "ok.json"}},
        {"row_id": "b", "output_ref": {"rec": "bad.json"}},
        {"row_id": "c", "output_ref": {"rec": "gone.json"}},
        {"row_id": "d", "output_ref": {"rec": "../../../../etc/passwd"}},
        {"row_id": "e", "output_ref": {}},
    ]
    ans = es.grade(rub, rows, base=tmp_path)["answers"]
    assert ans["a"]["d1"]["answer"] == "yes"
    assert (
        ans["b"]["d1"]["answer"] == "no"
        and "gate.missing=3" in ans["b"]["d1"]["reason"]
    )
    assert ans["c"]["d1"]["answer"] == "no" and "missing" in ans["c"]["d1"]["reason"]
    assert ans["d"]["d1"]["answer"] == "no"  # outside the boundary is never read
    assert ans["e"] == {}  # no ref -> ungraded, not a pass


def test_unregistered_check_fails_loud(tmp_path):
    r = det_rubric("x")
    r["questions"][0]["check"] = "nope"
    with pytest.raises(es.EvalError, match="not registered"):
        es.load_rubric(write_project(tmp_path, r))


# ---------------------------------------------------------------------------------- jev
JQ = [
    {
        "id": "j1",
        "axis": "honest",
        "text": "Sourced?",
        "true_when": "y",
        "false_when": "n",
        "grader": "jev",
    }
]


def jev_rub(tmp_path):
    return es.load_rubric(
        write_project(tmp_path, {"project": "t", "stage": "release", "questions": JQ})
    )


def fake_many(ps):
    calls = []

    def _f(states, questions):
        calls.append((states, questions))
        return [
            (
                p
                if isinstance(p, JevResult)
                else JevResult(answers={"j1": {"noul": p}}, cost_usd=0.001)
            )
            for p in ps
        ]

    return _f, calls


def test_confidence_gate_needs_review(tmp_path):
    rub = jev_rub(tmp_path)
    f, calls = fake_many([0.95, 0.10, 0.60, 0.35])
    rows = [{"row_id": f"r{i}", "output_ref": "text"} for i in range(4)]
    g = es.grade(rub, rows, grader="jev", live=True, decide_many=f, ledger=None)
    got = [g["answers"][f"r{i}"]["j1"]["answer"] for i in range(4)]
    assert got == ["yes", "no", "needs_review", "needs_review"]
    card = es.score(rub, g["answers"])
    assert card["tally"]["honest"] == {
        "graded": 4,
        "passed": 1,
    }  # needs_review never passes
    assert len(card["needs_review"]) == 2 and len(calls) == 1


def test_jev_error_is_needs_review_not_pass(tmp_path):
    rub = jev_rub(tmp_path)
    f, _ = fake_many([JevResult(error="HTTP 500: boom"), JevResult(answers={})])
    g = es.grade(
        rub,
        [{"row_id": "a"}, {"row_id": "b"}],
        grader="jev",
        live=True,
        decide_many=f,
        ledger=None,
    )
    assert (
        g["answers"]["a"]["j1"]["answer"] == "needs_review"
        and "HTTP 500" in g["answers"]["a"]["j1"]["reason"]
    )
    assert g["answers"]["b"]["j1"]["answer"] == "needs_review"
    assert es.score(rub, g["answers"])["scores"]["honest"] == 0.0


def test_no_live_means_zero_jev_calls(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("Jev called without --live")

    monkeypatch.setattr(jev_client, "decide_many", boom)
    monkeypatch.setattr(jev_client, "decide", boom)
    monkeypatch.setattr(jev_client.requests, "post", boom)
    rub = jev_rub(tmp_path)
    g = es.grade(rub, [{"row_id": "a", "output_ref": "x"}], grader="jev", live=False)
    assert g["jev"]["ran"] is False and "dry-run" in g["jev"]["note"]
    assert g["answers"]["a"] == {}  # no human answer -> ungraded, never a pass
    # same through the CLI
    write_project(
        tmp_path / "root",
        {"project": "t", "stage": "release", "questions": JQ},
        [{"row_id": "a", "output_ref": "x"}],
    )
    assert (
        eval_run.main(
            [
                "run",
                "--project",
                "t",
                "--grader",
                "jev",
                "--root",
                str(tmp_path / "root"),
            ]
        )
        == 2
    )


def test_budget_guard_refuses_before_any_call(tmp_path):
    rub = jev_rub(tmp_path)
    f, calls = fake_many([0.9])
    with pytest.raises(es.EvalError, match="budget guard"):
        es.grade(
            rub,
            [{"row_id": "a", "output_ref": "x" * 400_000}],
            grader="jev",
            live=True,
            max_usd=0.000001,
            decide_many=f,
            ledger=None,
        )
    assert calls == []


def test_live_run_writes_ledger_row(tmp_path):
    rub = jev_rub(tmp_path)
    f, _ = fake_many([0.9, 0.9])
    led = tmp_path / "ledger.jsonl"
    g = es.grade(
        rub,
        [{"row_id": "a"}, {"row_id": "b"}],
        grader="jev",
        live=True,
        decide_many=f,
        ledger=led,
        project="t",
    )
    rowl = json.loads(led.read_text().splitlines()[0])
    assert (
        rowl["caller"] == "eval_sheet"
        and rowl["calls"] == 2
        and abs(rowl["cost"] - 0.002) < 1e-9
    )
    assert g["jev"]["cost_usd"] == 0.002


# ------------------------------------------------------------------------------ history
def test_history_idempotent_and_new_row_on_change(tmp_path):
    root = tmp_path / "root"
    write_project(root, rubric(), [row(i) for i in range(3)])
    args = ["run", "--project", "t", "--root", str(root)]
    assert eval_run.main(args) == 2
    assert eval_run.main(args) == 2
    hist = (root / "t" / "history.jsonl").read_text().splitlines()
    assert len(hist) == 1
    write_project(root, rubric(), [row(i) for i in range(4)])
    eval_run.main(args)
    rows = [
        json.loads(x) for x in (root / "t" / "history.jsonl").read_text().splitlines()
    ]
    assert len(rows) == 2 and rows[1]["prev_hash"] == rows[0]["row_hash"]
    assert es.verify_chain(rows) == []


def test_hash_chain_tamper_detected(tmp_path, capsys):
    root = tmp_path / "root"
    write_project(root, rubric(), [row(0)])
    eval_run.main(["run", "--project", "t", "--root", str(root)])
    h = root / "t" / "history.jsonl"
    r = json.loads(h.read_text())
    r["verdict"] = "PASS"
    h.write_text(json.dumps(r) + "\n")
    assert es.verify_chain([r])  # edit detected
    write_project(
        root, rubric(), [row(0), row(1)]
    )  # new run key -> must check the chain first
    assert eval_run.main(["run", "--project", "t", "--root", str(root)]) == 3
    assert "chain broken" in capsys.readouterr().err


# --------------------------------------------------------------------------- calibration
def golden_n(n: int, no_every: int = 4) -> list[dict]:
    return [
        {
            "row_id": f"r{i}",
            "graded_by": "op",
            "human": {
                "h1": {"answer": "no" if i % no_every == 0 else "yes", "reason": "e"}
            },
        }
        for i in range(n)
    ]


def test_calibration_math():
    g = golden_n(8)  # human no on r0, r4
    v = [
        {"row_id": "r0", "qid": "h1", "answer": "no"},  # tp
        {"row_id": "r4", "qid": "h1", "answer": "yes"},  # fn
        {"row_id": "r1", "qid": "h1", "answer": "no"},  # fp
        {"row_id": "r2", "qid": "h1", "answer": "yes"},  # tn
        {
            "row_id": "r3",
            "qid": "h1",
            "answer": "needs_review",
        },  # abstain -> disagreement
        {"row_id": "zz", "qid": "h1", "answer": "yes"},
    ]  # unmatched
    c = es.calibrate(g, v)
    assert (c["n"], c["agree"], c["tp"], c["fp"], c["fn"], c["tn"]) == (
        5,
        2,
        1,
        1,
        1,
        1,
    )
    assert c["agreement"] == 0.4 and c["precision"] == 0.5 and c["recall"] == 0.5
    assert c["abstained"] == 1 and c["unmatched"] == 1 and c["status"] == "UNCALIBRATED"


def test_calibration_trusted_needs_n20_and_080():
    g = golden_n(20)
    perfect = [
        {"row_id": r["row_id"], "qid": "h1", "answer": r["human"]["h1"]["answer"]}
        for r in g
    ]
    assert (
        es.calibrate(g[:19], perfect[:19])["status"] == "UNCALIBRATED"
    )  # 100% but n=19
    assert es.calibrate(g, perfect)["status"] == "TRUSTED"
    flip = lambda a: "yes" if a == "no" else "no"  # noqa: E731
    four = [
        dict(p, answer=flip(p["answer"])) if i < 4 else p for i, p in enumerate(perfect)
    ]
    assert (
        es.calibrate(g, four)["agreement"] == 0.8
        and es.calibrate(g, four)["status"] == "TRUSTED"
    )
    five = [
        dict(p, answer=flip(p["answer"])) if i < 5 else p for i, p in enumerate(perfect)
    ]
    assert es.calibrate(g, five)["status"] == "UNCALIBRATED"


def test_calibrate_cli_writes_json_and_exit_codes(tmp_path):
    root = tmp_path / "root"
    rows = [row(i, h1="no" if i % 3 == 0 else "yes") for i in range(20)]
    write_project(root, rubric(), rows)
    vf = tmp_path / "v.jsonl"
    vf.write_text(
        "".join(
            json.dumps(
                {
                    "row_id": r["row_id"],
                    "qid": "h1",
                    "answer": r["human"]["h1"]["answer"],
                }
            )
            + "\n"
            for r in rows
        )
    )
    args = [
        "calibrate",
        "--project",
        "t",
        "--judge",
        "jev",
        "--verdicts",
        str(vf),
        "--root",
        str(root),
    ]
    assert eval_run.main(args) == 0
    cal = json.loads((root / "t" / "calibration.json").read_text())
    assert cal["jev"]["status"] == "TRUSTED" and cal["jev"]["n"] == 20
    mtime = (root / "t" / "calibration.json").stat().st_mtime_ns
    assert (
        eval_run.main(args) == 0
        and (root / "t" / "calibration.json").stat().st_mtime_ns == mtime
    )
    vf.write_text("{bad\n")
    assert eval_run.main(args) == 3


# ------------------------------------------------------------------------ empty / malformed
def test_empty_golden_is_insufficient(tmp_path):
    root = tmp_path / "root"
    write_project(root, rubric(), [])
    assert (
        eval_run.main(["run", "--project", "t", "--root", str(root), "--no-history"])
        == 2
    )


def test_malformed_inputs_fail_loud(tmp_path):
    p = write_project(tmp_path, rubric(), [row(0)])
    (p / "golden.jsonl").write_text(json.dumps(row(0)) + "\n{not json\n")
    with pytest.raises(es.EvalError, match="golden.jsonl:2"):
        es.load_golden(p, es.load_rubric(p))
    bad = row(1)
    bad["human"]["h1"] = {"answer": "maybe"}
    (p / "golden.jsonl").write_text(json.dumps(bad) + "\n")
    with pytest.raises(es.EvalError, match="yes\\|no"):
        es.load_golden(p, es.load_rubric(p))
    bad["human"]["h1"] = {"answer": "no", "reason": " "}
    (p / "golden.jsonl").write_text(json.dumps(bad) + "\n")
    with pytest.raises(es.EvalError, match="evidence"):
        es.load_golden(p, es.load_rubric(p))
    (p / "rubric.json").write_text("{oops")
    assert eval_run.main(["run", "--project", "t", "--root", str(tmp_path)]) == 3
    assert eval_run.main(["run", "--project", "../etc", "--root", str(tmp_path)]) == 3
    with pytest.raises(es.EvalError, match="axis"):
        es.load_rubric(
            write_project(tmp_path / "b", rubric(questions=[dict(QS[0], axis="fast")]))
        )


# ---------------------------------------------------------------------- escaped defects
def esc(root, *extra, defect="Missing employer logo on job page"):
    return ed.main(
        [
            "add",
            "--project",
            "gj",
            "--deliverable",
            "IE board",
            "--passed-by",
            "redteam",
            "--defect",
            defect,
            "--category",
            "visual",
            "--found-by",
            "operator",
            "--root",
            str(root),
            *extra,
        ]
    )


def test_escaped_dedupe_and_report(tmp_path, capsys):
    assert esc(tmp_path) == 0
    assert (
        esc(tmp_path, defect="missing employer  LOGO on job page!") == 0
    )  # normalised duplicate
    led = tmp_path / "gj" / "escaped.jsonl"
    assert len(led.read_text().splitlines()) == 1
    assert "no-op" in capsys.readouterr().out
    esc(tmp_path, defect="Salary shown in wrong currency")
    ed.main(
        [
            "add",
            "--project",
            "gj",
            "--deliverable",
            "migration",
            "--passed-by",
            "pipeline-auditor",
            "--defect",
            "3 applications lost",
            "--category",
            "data loss",
            "--found-by",
            "agent",
            "--root",
            str(tmp_path),
        ]
    )
    rep = ed.build_report(es.read_jsonl(led, "escaped"))
    assert rep["total"] == 3 and rep["gates"]["redteam"]["escapes"] == 2
    assert rep["categories"] == {"visual": 2, "data_loss": 1}
    assert ed.main(["report", "--root", str(tmp_path)]) == 0
    assert "pipeline-auditor" in capsys.readouterr().out


def test_escaped_promote_prints_question_and_command(tmp_path, capsys):
    ed.main(
        [
            "add",
            "--project",
            "gj",
            "--deliverable",
            "migration",
            "--passed-by",
            "pipeline-auditor",
            "--defect",
            "3 applications lost",
            "--category",
            "data loss",
            "--found-by",
            "agent",
            "--root",
            str(tmp_path),
        ]
    )
    did = ed.defect_id("gj", "migration", "3 applications lost")
    capsys.readouterr()
    assert ed.main(["promote", "--id", did, "--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert '"axis": "harmless"' in out and "brain.py add --rule" in out and did in out
    assert ed.main(["promote", "--id", "nope", "--root", str(tmp_path)]) == 3


def test_escaped_empty_and_malformed(tmp_path, capsys):
    assert ed.main(["report", "--root", str(tmp_path)]) == 0
    assert "none recorded" in capsys.readouterr().out
    (tmp_path / "gj").mkdir()
    (tmp_path / "gj" / "escaped.jsonl").write_text("[1,2]\n")
    assert ed.main(["report", "--project", "gj", "--root", str(tmp_path)]) == 3
    assert (
        ed.main(
            [
                "add",
                "--project",
                "gj",
                "--deliverable",
                " ",
                "--passed-by",
                "x",
                "--defect",
                "y",
                "--category",
                "z",
                "--found-by",
                "agent",
                "--root",
                str(tmp_path),
            ]
        )
        == 3
    )


# ------------------------------------------------------------------------- greenjobs pilot
def test_greenjobs_rubric_valid_and_honest_about_thin_data():
    p = es.ROOT / "evals" / "greenjobs"
    rub = es.load_rubric(p)
    assert (
        rub["stages"]["release"]["helpful"] == 0.97
        and rub["stages"]["release"]["harmful_max"] == 0.0
    )
    assert all(q.get("source") for q in rub["questions"])
    rows = es.load_golden(p, rub)
    card = es.score(rub, es.grade(rub, rows)["answers"])
    v = es.verdict(rub, card)["verdict"]
    # never PASS on thin data; with the operator's 10 graded rows (2026-11-25) honest is 40% -> FAIL
    assert v == "INSUFFICIENT" if card["n_human"] < es.MIN_ROWS else v in ("FAIL", "PASS", "TOO_EASY")


def test_too_easy_exits_zero_not_a_release_block():
    from execution.infrastructure import eval_run
    assert eval_run.EXIT["TOO_EASY"] == 0
    assert eval_run.EXIT["INSUFFICIENT"] == 2 and eval_run.EXIT["FAIL"] == 1


def test_refs_sha_hashes_dict_input_ref(tmp_path):
    from execution.modules import eval_sheet as es
    (tmp_path / "a.txt").write_text("one", encoding="utf-8")
    rows = [{"input_ref": {"src": "a.txt"}}]
    h1 = es.refs_sha(rows, tmp_path)
    (tmp_path / "a.txt").write_text("two", encoding="utf-8")
    assert es.refs_sha(rows, tmp_path) != h1
