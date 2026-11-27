"""Tests for execution/infrastructure/brain_eval.py and the brain's evidence path (offline: no Jev, no judge)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from execution.infrastructure import brain  # noqa: E402
from execution.infrastructure import brain_eval as ev  # noqa: E402


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv("BRAIN_DIR", str(tmp_path / "brain"))
    monkeypatch.setenv("BRAIN_TMP", str(tmp_path / "tmp"))
    monkeypatch.setenv("BRAIN_TODAY", "2026-11-12")
    monkeypatch.setenv("BRAIN_HOLDOUT_RATE", "0")  # these tests assert injection; the holdout has its own file
    monkeypatch.setenv("BRAIN_GRADE_OFF", "1")
    for k in ("OPENROUTER_API_KEY", "OPENROUTER_API_TOKEN", "OPENROUTER_API_TOEKN"):
        monkeypatch.delenv(k, raising=False)

    # A fake independent judge: a lesson is relevant iff its first trigger word is in the prompt.
    def fake_judge(prompt, chunk):
        return (
            {
                ev.label_key(prompt, x): (
                    1.0 if x.triggers and x.triggers[0] in prompt.lower() else 0.0
                )
                for x in chunk
            },
            0.0,
            "",
        )

    monkeypatch.setattr(ev, "_judge_prompt", fake_judge)
    return tmp_path


def lesson(lid, rule, triggers, strength=2, created="2026-11-01"):
    brain.save(
        brain.Lesson(
            id=lid,
            rule=rule,
            why="w",
            triggers=brain._split_list(triggers),
            strength=strength,
            created=created,
            confirmed=created,
            source="CLAUDE.md",
        )
    )


def bench(rows):
    d = ev.eval_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / "benchmark.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
    )


def setup_world():
    lesson(
        "deploy", "Deploy client pages to Cloudflare Pages only.", "deploy, client page"
    )
    lesson(
        "cold",
        "Never claim prospect intent in cold email copy.",
        "cold email, campaign",
    )
    lesson("logo", "Keep the client's real logo in a redesign.", "logo, redesign")
    bench(
        [
            {"id": "b1", "prompt": "deploy the client page tonight", "kind": "task"},
            {
                "id": "b2",
                "prompt": "write cold email copy for the campaign",
                "kind": "task",
            },
            {
                "id": "b3",
                "prompt": "the logo looks off on the new hero",
                "kind": "task",
            },
            {"id": "b4", "prompt": "what time is it in paris", "kind": "negative"},
        ]
    )


def test_unlabelled_is_unmeasured_not_pass():
    setup_world()
    report, row = ev.run(label=False, dry_run=True)
    assert row["verdict"] != "PASS"
    assert "kw_precision" in row["kpis"] and row["kpis"]["precision"] is None
    assert "unmeasured" in report


def test_labelled_run_scores_and_writes_only_eval_dir(sandbox):
    setup_world()
    before = {
        p.name: p.read_text(encoding="utf-8")
        for p in (sandbox / "brain" / "lessons").glob("*.md")
    }
    report, row = ev.run(label=True, dry_run=False)
    k = row["kpis"]
    assert (
        k["kw_recall"] is not None
        and k["judge_sanity"] == 1.0
        and k["label_coverage_gap"] == 0.0
    )
    # hybrid unmeasured without Jev -> stated, never silently copied from keyword scores
    assert k["precision"] is None and "hybrid unmeasured" in report
    after = {
        p.name: p.read_text(encoding="utf-8")
        for p in (sandbox / "brain" / "lessons").glob("*.md")
    }
    assert before == after, "the evaluator must never write lessons"
    written = {
        p.relative_to(sandbox / "brain").parts[0]
        for p in (sandbox / "brain").rglob("*")
        if p.is_file()
    }
    assert written <= {"lessons", "eval"}


def test_history_chain_detects_edit_and_fails():
    setup_world()
    ev.run(label=True, dry_run=False)
    hp = ev.history_path()
    row = json.loads(hp.read_text(encoding="utf-8").splitlines()[0])
    row["verdict"] = "PASS"
    row["kpis"]["kw_recall"] = 1.0  # cover-up attempt
    hp.write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert ev.verify_chain(ev.read_jsonl(hp))
    _, row2 = ev.run(label=True, dry_run=True)
    assert row2["verdict"] == "FAIL" and "history_tampered" in row2["codes"]


def test_deleted_evidence_fails():
    setup_world()
    od = brain.obs_dir()
    od.mkdir(parents=True)
    (od / "2026-11-12-a.jsonl").write_text(
        json.dumps({"date": "2026-11-12", "injected": ["deploy"]}) + "\n",
        encoding="utf-8",
    )
    ev.run(label=True, dry_run=False)
    (od / "2026-11-12-a.jsonl").unlink()
    _, row = ev.run(label=True, dry_run=True)
    assert row["verdict"] == "FAIL" and "evidence_deleted" in row["codes"]


def test_goalposts_moved_is_flagged_and_blocks_benchmark_deltas():
    setup_world()
    ev.run(label=True, dry_run=False)
    (ev.eval_dir() / "thresholds.json").write_text(
        json.dumps({**ev.DEFAULT_THRESHOLDS, "floors": {}}), encoding="utf-8"
    )
    report, row = ev.run(label=True, dry_run=True)
    assert "goalposts_moved" in row["codes"] and "thresholds changed" in report


def test_regression_beyond_tolerance_fails(monkeypatch):
    setup_world()
    ev.run(label=True, dry_run=False)
    th = {
        **ev.DEFAULT_THRESHOLDS,
        "regression": {"kw_recall": 0.05},
        "fail_on": ["kw_recall_regression"],
    }
    monkeypatch.setattr(ev, "thresholds", lambda: th)
    monkeypatch.setattr(ev, "tolerance", lambda m, base, k, ref: base)  # tiny fixture: bypass the 2-SE widening
    brain.save(
        brain.Lesson(
            id="deploy",
            rule="Deploy client pages to Cloudflare Pages only.",
            why="w",
            triggers=["zzz"],
            strength=2,
            created="2026-11-01",
            confirmed="2026-11-01",
        )
    )
    _, row = ev.run(label=True, dry_run=True)
    assert "kw_recall_regression" in row["codes"] and row["verdict"] == "FAIL"


def test_judge_cannot_be_the_retriever(monkeypatch):
    monkeypatch.setattr(ev, "JUDGE_MODEL", "typesafe/jev-1.13")
    with pytest.raises(SystemExit):
        ev.assert_independent()


def test_live_metrics_split_repeat_mistakes():
    obs = [
        {
            "date": "2026-11-11",
            "sid": "a",
            "injected": ["deploy"],
            "relevance": {"deploy": 0.9},
            "correction": False,
        },
        {
            "date": "2026-11-11",
            "sid": "a",
            "injected": [],
            "correction": True,
            "covered_by": "cold",
            "covered_p": 0.8,
            "covered_was_shown": False,
        },
        {
            "date": "2026-11-12",
            "sid": "b",
            "injected": ["logo"],
            "relevance": {"logo": 0.2},
            "correction": True,
            "covered_by": "logo",
            "covered_p": 0.9,
            "covered_was_shown": True,
            "admitted": True,
            "recorded": False,
        },
        {
            "date": "2026-10-01",
            "sid": "c",
            "correction": True,
            "covered_by": "old",
            "covered_p": 0.9,
        },
    ]
    m = ev.live_metrics(obs, "2026-11-05")
    assert m["repeat_mistakes_week"] == 2 and m["repeat_never_shown"] == ["cold"]
    assert (
        m["repeat_shown_ignored"] == ["logo"]
        and m["live_precision_kw"] == 0.5
        and m["capture_leak"] == 1.0
    )
    verdict, faults, codes = ev.judge(
        {**m, "core_chars": 10},
        [],
        ev.DEFAULT_THRESHOLDS,
        {
            "chain_problems": [],
            "obs_total": 4,
            "prev_obs_total": 0,
            "moved": [],
            "benchmark_moved": False,
        },
    )
    assert (
        "repeat_missed_retrieval" in codes
        and "repeat_ignored" in codes
        and verdict in ("WARN", "FAIL")
    )


def test_hybrid_merges_sources_and_respects_cap():
    setup_world()
    lessons, _ = brain.load()
    out = brain.retrieve_hybrid(
        "deploy the client page", lessons, picks={"logo": 0.9, "deploy": 0.8}
    )
    assert out[0] == ("both", next(x for x in lessons if x.id == "deploy"))
    assert ("jev", next(x for x in lessons if x.id == "logo")) in out and len(
        out
    ) <= brain.PROMPT_TOP_K
    assert (
        brain.retrieve_hybrid("deploy the client page", lessons, use_jev=False)[0][0]
        == "kw"
    )


def test_jev_pick_off_when_jev_disabled_or_capped(monkeypatch):
    setup_world()
    lessons, _ = brain.load()
    monkeypatch.setattr(brain, "_jev_enabled", lambda: False)
    assert brain.jev_pick("deploy", lessons, set()) == {}
    monkeypatch.setattr(brain, "_jev_enabled", lambda: True)
    monkeypatch.setattr(brain, "_spent_today", lambda: 1.0)
    assert brain.jev_pick("deploy", lessons, set()) == {}


def _transcript(path: Path, text: str) -> Path:
    rows = [
        {"type": "user", "message": {"role": "user", "content": "go"}},
        {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": text}],
            },
        },
    ]
    path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return path


def test_observation_row_is_text_free_and_logged_once(sandbox):
    setup_world()
    secret = "deploy the client page using token sk-SECRET-123 tonight"
    brain.hook_prompt({"session_id": "s1", "prompt": secret})
    tp = _transcript(sandbox / "t.jsonl", "Deployed.")
    brain.hook_stop({"session_id": "s1", "transcript_path": str(tp)})
    brain.hook_stop({"session_id": "s1", "transcript_path": str(tp)})
    files = list(brain.obs_dir().glob("*.jsonl"))
    rows = [
        json.loads(ln)
        for f in files
        for ln in f.read_text(encoding="utf-8").splitlines()
    ]
    assert (
        len(rows) == 1
        and rows[0]["injected"] == ["deploy"]
        and rows[0]["sources"] == {"deploy": "kw"}
    )
    assert "SECRET" not in json.dumps(rows) and "client page" not in json.dumps(rows)


def test_lesson_added_this_turn_is_not_a_repeat(sandbox, monkeypatch):
    setup_world()
    brain.hook_prompt(
        {"session_id": "s2", "prompt": "why did you skip the logo again?"}
    )
    lesson("fresh", "A lesson written during this turn.", "logo")
    seen = {}

    def fake_judge(prompt, injected, known, correction):
        seen["known"] = [x.id for x in known]
        return {}

    monkeypatch.setattr(brain, "judge_turn", fake_judge)
    tp = _transcript(sandbox / "u.jsonl", "Fixed.")
    brain.hook_stop({"session_id": "s2", "transcript_path": str(tp)})
    assert "fresh" not in seen["known"] and "logo" in seen["known"]


def test_session_start_surfaces_non_pass_and_overdue(monkeypatch):
    setup_world()
    d = ev.eval_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / "history.jsonl").write_text(
        json.dumps({"date": "2026-10-20", "verdict": "WARN", "codes": ["f1_floor"]})
        + "\n",
        encoding="utf-8",
    )
    out = json.loads(brain.hook_start({"session_id": "z"}))["hookSpecificOutput"][
        "additionalContext"
    ]
    assert "OVERDUE" in out and "WARN (f1_floor)" in out and "Tell the operator" in out


# ---- regressions for the 2026-11-12 evaluator audit ------------------------------------------------
def test_one_edited_rule_does_not_blank_the_benchmark():
    setup_world()
    ev.run(label=True, dry_run=False)
    lesson("deploy", "Deploy client pages to Cloudflare Pages only, never github.io.", "deploy, client page")
    _, row = ev.run(label=False, dry_run=True)
    k = row["kpis"]
    assert k["kw_recall"] is not None and k["unlabelled_pairs"] > 0
    assert "label_coverage_gap_ceiling" in row["codes"] and row["verdict"] != "PASS"


def test_unmeasured_week_cannot_reset_regression_baseline(monkeypatch):
    setup_world()
    monkeypatch.setenv("BRAIN_TODAY", "2026-11-01")
    ev.run(label=True, dry_run=False)
    monkeypatch.setenv("BRAIN_TODAY", "2026-11-08")
    lesson("deploy", "Deploy client pages to Cloudflare Pages only.", "zzz")  # breaks recall
    ev.run(label=False, dry_run=False)  # an offline run in between
    monkeypatch.setenv("BRAIN_TODAY", "2026-11-15")
    monkeypatch.setattr(ev, "tolerance", lambda m, base, k, ref: base)
    th = {**ev.DEFAULT_THRESHOLDS, "regression": {"kw_recall": 0.05}, "fail_on": ["kw_recall_regression"]}
    monkeypatch.setattr(ev, "thresholds", lambda: th)
    _, row = ev.run(label=True, dry_run=True)
    assert "kw_recall_regression" in row["codes"] or "kw_recall_drift" in row["codes"]


def test_goalposts_moved_fails_until_acknowledged():
    setup_world()
    ev.run(label=True, dry_run=False)
    p = ev.eval_dir() / "thresholds.json"
    p.write_text(json.dumps({**ev.DEFAULT_THRESHOLDS, "floors": {}}), encoding="utf-8")
    _, row = ev.run(label=True, dry_run=True)
    assert row["verdict"] == "FAIL" and "goalposts_moved" in row["codes"]
    report, row = ev.run(label=True, dry_run=True, acks=["goalposts_moved: loosened floors on purpose"])
    assert row["verdict"] != "FAIL" and "(acknowledged)" in report
    assert row["acks"][0]["reason"] == "loosened floors on purpose"


def test_deleting_history_with_reports_left_is_flagged():
    setup_world()
    ev.run(label=True, dry_run=False)
    ev.history_path().unlink()
    _, row = ev.run(label=True, dry_run=True)
    assert row["verdict"] == "FAIL" and "evidence_deleted" in row["codes"]


def test_retired_without_supersede_warns():
    setup_world()
    ev.run(label=True, dry_run=False)
    (brain.brain_dir() / "lessons" / "logo.md").unlink()
    _, row = ev.run(label=True, dry_run=True)
    assert "retired_without_supersede" in row["codes"] and row["verdict"] in ("WARN", "FAIL")


def test_edited_report_is_detected_by_status():
    setup_world()
    ev.run(label=True, dry_run=False)
    rp = next((ev.eval_dir() / "reports").glob("*.md"))
    rp.write_text(rp.read_text(encoding="utf-8").replace("Fault lines", "All good"), encoding="utf-8")
    assert "edited after the run" in ev.status()


def test_judge_errors_reach_the_verdict(monkeypatch):
    setup_world()
    monkeypatch.setattr(ev, "_judge_prompt", lambda p, c: ({}, 0.0, "judge returned no JSON"))
    _, row = ev.run(label=True, dry_run=True)
    assert "judge_errors" in row["codes"] and row["verdict"] != "PASS"


def test_tolerance_widens_on_small_samples():
    ref = {"kpis": {"recall": 0.5, "n_rel": 20}}
    assert ev.tolerance("recall", 0.05, {"n_rel": 20}, ref) > 0.2
    assert ev.tolerance("recall", 0.05, {"n_rel": 10000}, {"kpis": {"recall": 0.5, "n_rel": 10000}}) == 0.05


def test_same_prompt_twice_is_two_turns(sandbox):
    setup_world()
    tp = sandbox / "t2.jsonl"
    tp.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": "go"}}), encoding="utf-8")
    for _ in range(2):
        brain.hook_prompt({"session_id": "dup", "prompt": "why did you skip the checklist again?"})
        brain.hook_stop({"session_id": "dup", "transcript_path": str(tp)})
    rows = [ln for f in brain.obs_dir().glob("*.jsonl") for ln in f.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2 and len({json.loads(r)["turn"] for r in rows}) == 2


def test_spend_counter_is_thread_safe():
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: brain._add_spend(0.001), range(200)))
    assert abs(brain._spent_today() - 0.2) < 1e-9


def test_benchmark_scores_retrieval_as_deployed_core_excluded():
    """The live hook excludes core lessons (injected at session start); the eval must too (2026-11-13)."""
    lesson("corelesson", "Always check the deploy log before claiming success.", "deploy, log", strength=5)
    lesson("plain", "Scrub the client logo from concept covers.", "deploy, cover", strength=1)
    lessons, _ = brain.load()
    core_ids = {x.id for x in brain.core(lessons)}
    assert core_ids == {"corelesson"}
    prompt = "deploy the cover page and read the log"
    labels = {ev.label_key(prompt, x): 1.0 for x in lessons}
    rows = [{"id": "b1", "prompt": prompt, "kind": "task"}]
    for picks in (None, {prompt: {"corelesson": 0.95, "plain": 0.9}}):
        m = ev.benchmark_metrics(rows, lessons, labels, picks)
        # the core lesson is relevant and keyword/Jev-matched, yet never retrieved and never a miss
        assert m["recall"] == 1.0 and m["precision"] == 1.0, m
        assert m["effective_recall"] == 1.0
        assert "corelesson" in m["_relevant_any"]
    # retrieve_hybrid drops excluded ids even when replayed picks contain them
    out = brain.retrieve_hybrid(prompt, lessons, exclude={"corelesson"}, picks={"corelesson": 0.95})
    assert all(x.id != "corelesson" for _, x in out)


def _judge_moved(history, acks, msg_new="benchmark"):
    ctx = {"chain_problems": [], "obs_total": 0, "prev_obs_total": 0,
           "moved": [(msg_new, "new1", "old1")], "acks": acks}
    return ev.judge({"core_chars": 10}, history, ev.DEFAULT_THRESHOLDS, ctx)


def test_old_ack_does_not_cover_a_different_later_change():
    """2026-11-17: an evaluator ack from 11-13 made the 11-13 benchmark rewording print 'acknowledged'."""
    old_msg = "evaluator changed since last run (oldE -> newE); acknowledge with --ack if intended"
    history = [{"acks": [{"code": "goalposts_moved", "reason": "evaluator fix", "keys": [old_msg]}]}]
    verdict, faults, _ = _judge_moved(history, [])
    assert verdict == "FAIL" and not any("(acknowledged)" in f for f in faults)


def test_legacy_ack_without_keys_does_not_carry_over():
    history = [{"acks": [{"code": "goalposts_moved", "reason": "old style"}]}]
    verdict, _, _ = _judge_moved(history, [])
    assert verdict == "FAIL"


def test_ack_carries_over_for_the_identical_fault_line():
    msg = "benchmark changed since last run (old1 -> new1); acknowledge with --ack if intended"
    history = [{"acks": [{"code": "goalposts_moved", "reason": "x", "keys": [msg]}]}]
    verdict, faults, _ = _judge_moved(history, [])
    assert verdict != "FAIL" and any("(acknowledged)" in f for f in faults)


def test_this_run_ack_covers_its_code_and_is_bound_to_lines():
    setup_world()
    ev.run(label=True, dry_run=False)
    p = ev.eval_dir() / "thresholds.json"
    p.write_text(json.dumps({**ev.DEFAULT_THRESHOLDS, "floors": {}}), encoding="utf-8")
    _, row = ev.run(label=True, dry_run=True, acks=["goalposts_moved: loosened floors"])
    assert row["verdict"] != "FAIL"
    assert row["acks"][0]["keys"] and all("thresholds changed" in k for k in row["acks"][0]["keys"])


def test_live_precision_counts_only_the_current_scorer():
    obs = [
        {"date": "2026-11-10", "injected": ["a"], "sources": {"a": "kw"}, "relevance": {"a": 0.1}},  # old scorer
        {"date": "2026-11-10", "injected": ["b"], "sources": {"b": "kw"}, "relevance": {"b": 0.2}, "scorer": "old"},
        {"date": "2026-11-17", "injected": ["c"], "sources": {"c": "kw"}, "relevance": {"c": 0.9}, "scorer": "cur"},
    ]
    m = ev.live_metrics(obs, "2026-11-05", "cur")
    assert m["live_precision_kw"] == 1.0 and m["judged_injections"] == 1
    assert m["live_precision_kw_prior"] == 0.0 and m["judged_injections_prior"] == 2
    m2 = ev.live_metrics(obs[:2], "2026-11-05", "cur")
    assert m2["live_precision_kw"] is None and m2["live_precision_kw_prior"] == 0.0


def test_observation_rows_carry_the_scorer_id():
    assert len(brain.SCORER_ID) == 10
    import inspect as _i
    assert '"scorer": SCORER_ID' in _i.getsource(brain.log_observation)


def test_core_lesson_is_never_dead_but_orphan_still_is(sandbox):
    setup_world()
    # Neither lesson matches any benchmark prompt or live row; only strength differs.
    lesson("corecase", "Demo exactly the platform the client named.", "zzqplatform", strength=3)
    lesson("orphan", "Pull container images via a mirror in cloud sessions.", "zzqdocker", strength=1,
           created="2026-10-01")
    _, row = ev.run(label=True, dry_run=True)
    dead = row["kpis"]["dead_lessons"]
    assert "corecase" in {x.id for x in brain.core(brain.load()[0])}
    assert "corecase" not in dead, "core lessons load every session; never dead"
    assert "orphan" in dead, "the dead-lesson check must still fire on a real orphan"


def test_young_unexercised_lesson_is_not_dead_until_grace_ends(sandbox, monkeypatch):
    setup_world()  # BRAIN_TODAY 2026-11-12
    lesson("young", "Hold the cache key per tenant.", "zzqtenant", strength=1, created="2026-11-10")
    lesson("old", "Mirror container pulls.", "zzqmirror", strength=1, created="2026-10-01")
    _, row = ev.run(label=True, dry_run=True)
    k = row["kpis"]
    assert "young" not in k["dead_lessons"] and "young" in k["unexercised_young"]
    assert "old" in k["dead_lessons"] and "old" not in k["unexercised_young"]
    monkeypatch.setenv("BRAIN_TODAY", "2026-11-24")  # 14 days after creation: grace over
    _, row2 = ev.run(label=True, dry_run=True)
    assert "young" in row2["kpis"]["dead_lessons"]


# --- Jev replay budget (2026-11-25: eval replays hit the live 0.25 cap mid-run; recall 0.309 recorded as measured) ---
class _SerialPool:
    """Deterministic stand-in for ThreadPoolExecutor so the cap is crossed at a known prompt."""

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def map(self, fn, it):
        return [fn(x) for x in it]


def _fake_jev(monkeypatch, cost=0.0002):
    from execution.modules import jev_client as jc

    calls = []

    def decide(state, qs, **kw):
        calls.append(state)
        return jc.JevResult(answers={q: {"noul": 0.9} for q in qs}, cost_usd=cost)

    monkeypatch.setattr(brain, "_jev_enabled", lambda: True)
    monkeypatch.setattr(jc, "available", lambda: True)
    monkeypatch.setattr(jc, "decide", decide)
    monkeypatch.setattr(jc, "append_ledger", lambda *a, **k: None)
    monkeypatch.setattr(ev, "ThreadPoolExecutor", _SerialPool)
    return calls


def _seed_live_spend(usd):
    p = brain._spend_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"{usd:.6f}", encoding="utf-8")
    return p


def test_replay_cap_mid_run_marks_hybrid_unmeasured_with_fault_line(monkeypatch):
    setup_world()
    calls = _fake_jev(monkeypatch, cost=0.06)  # run cap 0.10: call 2 crosses it, the rest are skipped
    report, row = ev.run(label=True, dry_run=False)
    k = row["kpis"]
    n = len(ev.read_jsonl(ev.eval_dir() / "benchmark.jsonl"))
    assert n > 2 and len(calls) == 2
    for m in ("precision", "recall", "f1", "effective_recall"):
        assert k[m] is None, m
    assert "jev_replay_incomplete" in row["codes"] and "recall_floor" not in row["codes"]
    assert row["verdict"] not in ("PASS", "PASS-PARTIAL")
    assert f"Jev replay skipped/failed for {n - 2} of {n} benchmark prompts (cap {n - 2})" in report
    assert "[WARN] Jev replay skipped" in report or "[FAIL] Jev replay skipped" in report
    assert k["kw_recall"] is not None  # the keyword baseline is still measured


def test_replay_not_blocked_by_live_cap_and_does_not_consume_it(monkeypatch):
    setup_world()
    live = _seed_live_spend(brain.JEV_DAILY_USD_CAP + 1)
    calls = _fake_jev(monkeypatch)
    report, row = ev.run(label=True, dry_run=False)
    n = len(ev.read_jsonl(ev.eval_dir() / "benchmark.jsonl"))
    assert len(calls) == n
    assert float(live.read_text(encoding="utf-8")) == pytest.approx(brain.JEV_DAILY_USD_CAP + 1)
    assert brain._spent_today(ev.eval_spend_file()) == pytest.approx(0.0002 * n)
    assert "jev_replay_incomplete" not in row["codes"] and row["kpis"]["recall"] is not None


def test_replay_eval_daily_cap_skips_whole_run_without_spending(monkeypatch):
    setup_world()
    calls = _fake_jev(monkeypatch)
    sf = ev.eval_spend_file()
    sf.parent.mkdir(parents=True, exist_ok=True)
    sf.write_text(f"{ev.EVAL_JEV_DAILY_USD_CAP:.6f}", encoding="utf-8")
    report, row = ev.run(label=True, dry_run=False)
    assert calls == [] and row["kpis"]["recall"] is None and "jev_replay_incomplete" in row["codes"]


def test_live_cap_still_enforced_on_live_path(monkeypatch):
    setup_world()
    lessons, _ = brain.load()
    calls = _fake_jev(monkeypatch)
    _seed_live_spend(brain.JEV_DAILY_USD_CAP)
    st: dict = {}
    assert brain.jev_pick("deploy the client page", lessons, set(), status=st) == {}
    assert st["reason"] == "cap" and calls == []
    assert [s for s, _ in brain.retrieve_hybrid("deploy the client page", lessons)] == ["kw"] and calls == []
    _seed_live_spend(0.0)
    assert brain.jev_pick("deploy the client page", lessons, set(), status=st) and st["reason"] == "ok"
    assert brain._spent_today() == pytest.approx(0.0002)


def test_full_replay_reports_numbers(monkeypatch):
    setup_world()
    _fake_jev(monkeypatch)
    report, row = ev.run(label=True, dry_run=False)
    k = row["kpis"]
    assert all(isinstance(k[m], float) for m in ("precision", "recall", "f1", "effective_recall"))
    assert (
        "jev_replay_incomplete" not in row["codes"]
        and "Jev replay skipped" not in report
    )


def test_same_day_rerun_reuses_replay_at_zero_spend(monkeypatch):
    # 2026-11-26: five same-day relabel passes each re-bought the full replay, drained the eval day cap, and the
    # next runs skipped every prompt ("cap 144"). Same question + same lessons + same day must re-cut at $0.
    setup_world()
    calls = _fake_jev(monkeypatch)
    _, first = ev.run(label=True, dry_run=False)
    n = len(calls)
    spent = brain._spent_today(ev.eval_spend_file())
    report, row = ev.run(label=True, dry_run=False)
    assert len(calls) == n and brain._spent_today(
        ev.eval_spend_file()
    ) == pytest.approx(spent)
    assert (
        row["kpis"]["recall"] == first["kpis"]["recall"]
        and row["kpis"]["f1"] is not None
    )
    assert "jev_replay_incomplete" not in row["codes"] and "re-cut at $0" in report


def test_rerun_after_lesson_change_buys_a_fresh_replay(monkeypatch):
    setup_world()
    calls = _fake_jev(monkeypatch)
    ev.run(label=True, dry_run=False)
    n = len(calls)
    lesson("fresh1", "A brand new rule about invoices.", "invoice")
    ev.run(label=True, dry_run=False)
    assert (
        len(calls) == 2 * n
    )  # raw key changed: the saved replay is stale, never reused


def test_replay_failing_for_every_prompt_is_loud_with_its_cause(monkeypatch):
    from execution.modules import jev_client as jc

    setup_world()
    _fake_jev(monkeypatch)
    monkeypatch.setattr(
        jc,
        "decide",
        lambda *a, **k: jc.JevResult(answers={}, cost_usd=0, error="HTTP 401 no key"),
    )
    report, row = ev.run(label=True, dry_run=False)
    n = len(ev.read_jsonl(ev.eval_dir() / "benchmark.jsonl"))
    assert row["verdict"] not in ("PASS", "PASS-PARTIAL")
    assert all(
        row["kpis"][m] is None
        for m in ("precision", "recall", "f1", "effective_recall")
    )
    assert (
        f"Jev replay skipped/failed for {n} of {n} benchmark prompts (error {n})"
        in report
    )
    assert "error: HTTP 401 no key" in report  # the cause is printed, not just a count


# ---- sweep: several per-prompt caps from one Jev replay ----
def _sweep_world():
    setup_world()
    for i in range(4):  # extra lessons matching b1 so k=4/5 surface more than k=3
        lesson(f"dep{i}", f"Deploy rule number {i} for client pages.", f"deploy, client page {i}")


def test_sweep_does_one_replay_for_three_caps_and_writes_nothing(monkeypatch):
    _sweep_world()
    ev.label_missing([str(b["prompt"]) for b in ev.read_jsonl(ev.eval_dir() / "benchmark.jsonl")],
                     brain.active(brain.load()[0]), labels := {}, {})
    (ev.eval_dir() / "labels.json").write_text(json.dumps(labels), encoding="utf-8")
    calls = _fake_jev(monkeypatch)
    before = sorted(p.name for p in ev.eval_dir().rglob("*"))
    ks = sorted({3, 4, 5, brain.PROMPT_TOP_K})  # the live cap must be among them for the (live) marker
    text, res = ev.sweep(ks)
    n = len(ev.read_jsonl(ev.eval_dir() / "benchmark.jsonl"))
    assert len(calls) == n  # one replay, not one per cap
    assert res["measured"] and set(res["rows"]) == set(ks)
    assert sorted(p.name for p in ev.eval_dir().rglob("*")) == before and not ev.history_path().exists()
    assert res["rows"][5]["avg_inject_chars"] >= res["rows"][3]["avg_inject_chars"]
    assert f"| {brain.PROMPT_TOP_K} (live) | {brain.PROMPT_MAX_CHARS} |" in text


def test_sweep_k3_equals_run_on_same_picks(monkeypatch):
    _sweep_world()
    _fake_jev(monkeypatch)
    _, row = ev.run(label=True, dry_run=True)  # labels every pair (fake judge), same deterministic fake picks
    labels = {}
    ev.label_missing([str(b["prompt"]) for b in ev.read_jsonl(ev.eval_dir() / "benchmark.jsonl")],
                     brain.active(brain.load()[0]), labels, {})
    (ev.eval_dir() / "labels.json").write_text(json.dumps(labels), encoding="utf-8")
    _, res = ev.sweep(sorted({3, brain.PROMPT_TOP_K}))
    k3 = res["rows"][brain.PROMPT_TOP_K]  # the live cap row equals run() on the same picks
    for m in ("precision", "recall", "f1", "effective_recall", "noise_rate", "avg_inject_chars"):
        assert k3[m] == row["kpis"][m], m
    assert all(k3[c] == row["kpis"][c] for c in k3 if c.startswith("recall_"))


def test_sweep_label_gap_unmeasured_without_spend_then_labels_only_gap(monkeypatch):
    _sweep_world()
    _fake_jev(monkeypatch)
    judged = []
    real = ev._judge_prompt
    monkeypatch.setattr(ev, "_judge_prompt", lambda p, chunk: (judged.append((p, [x.id for x in chunk])), real(p, chunk))[1])
    _, res = ev.sweep([3, 4, 5])  # nothing labelled: every retrieved pair is a gap, no judge call
    assert judged == [] and res["rows"][5]["label_gap"] >= res["rows"][3]["label_gap"] > 0
    assert res["rows"][3]["precision"] is None
    _, res2 = ev.sweep([3, 4, 5], label=True)
    assert judged and all(len(ids) <= 5 for _, ids in judged)  # only surfaced pairs, never the full lesson menu
    assert res2["rows"][5]["label_gap"] == 0 and res2["labelled_now"] == res["rows"][5]["label_gap"]
    assert not (ev.eval_dir() / "labels.json").exists()


def test_sweep_incomplete_replay_is_unmeasured(monkeypatch):
    _sweep_world()
    _fake_jev(monkeypatch, cost=0.06)
    text, res = ev.sweep([3, 4, 5])
    assert not res["measured"] and res["rows"] == {} and "unmeasured" in text


def test_live_retrieve_hybrid_unchanged_default_cap(monkeypatch):
    _sweep_world()
    for i in range(brain.PROMPT_TOP_K):  # more candidates than the live cap, so the cap is what binds
        lesson(f"cap{i}", f"Client page rule number {i}.", f"deploy, client page cap {i}")
    lessons, _ = brain.load()
    picks = {x.id: 0.9 for x in brain.active(lessons)}
    live = brain.retrieve_hybrid("deploy the client page tonight", lessons, picks=picks)
    assert len(live) == brain.PROMPT_TOP_K
    assert live == brain.retrieve_hybrid("deploy the client page tonight", lessons, picks=picks, top_k=brain.PROMPT_TOP_K)
    assert len(brain.retrieve_hybrid("deploy the client page tonight", lessons, picks=picks, top_k=5)) == 5


def test_parse_top_k_bounds():
    assert ev.parse_top_k("5,3,4,3") == [3, 4, 5]
    for bad in ("", "0", "11", "a"):
        with pytest.raises(SystemExit):
            ev.parse_top_k(bad)


def test_cap_chars_stops_at_first_overflow():
    _sweep_world()
    lessons, _ = brain.load()
    hits = [("kw", x) for x in brain.active(lessons)][:4]
    sizes = [len(brain.bullet(x)) for _, x in hits]
    assert brain.cap_chars(hits, sizes[0] + sizes[1]) == hits[:2]
    assert brain.cap_chars(hits, sizes[0] - 1) == []
    assert brain.cap_chars(hits, 10_000) == hits


def test_eval_cut_equals_live_injection_on_same_hits(monkeypatch):
    _sweep_world()
    _fake_jev(monkeypatch)
    lessons, _ = brain.load()
    prompt = "deploy the client page tonight please"
    full = brain.retrieve_hybrid(prompt, lessons)
    cap = sum(len(brain.bullet(x)) for _, x in full[:2]) + 1  # live budget fits exactly two bullets
    monkeypatch.setattr(brain, "PROMPT_MAX_CHARS", cap)
    out = brain.hook_prompt({"prompt": prompt, "session_id": "s-cap"})
    ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    live_ids = [ln.rsplit("[", 1)[1].rstrip("]") for ln in ctx.splitlines() if ln.startswith("- ")]
    eval_ids = [x.id for _, x in brain.cap_chars(brain.retrieve_hybrid(prompt, lessons))]
    assert live_ids == eval_ids and len(eval_ids) == 2


def test_benchmark_metrics_applies_the_char_cap(monkeypatch):
    _sweep_world()
    _fake_jev(monkeypatch)
    prompts = [str(b["prompt"]) for b in ev.read_jsonl(ev.eval_dir() / "benchmark.jsonl")]
    lessons, _ = brain.load()
    picks, _ = ev.jev_picks(prompts, lessons)
    bench_rows = ev.read_jsonl(ev.eval_dir() / "benchmark.jsonl")
    small = ev.benchmark_metrics(bench_rows, lessons, {}, picks, top_k=5, max_chars=150)
    big = ev.benchmark_metrics(bench_rows, lessons, {}, picks, top_k=5, max_chars=5000)
    assert small["avg_inject_chars"] <= 150 < big["avg_inject_chars"]


# ---- raw Jev probabilities: offline cut / merge sweeps at $0 (2026-11-25) ----
def _graded_jev(monkeypatch):
    """Fake Jev whose probability falls with the question index, so cuts select different pick sets."""
    calls = _fake_jev(monkeypatch)
    from execution.modules import jev_client as jc

    def decide(state, qs, **kw):
        calls.append(state)
        return jc.JevResult(answers={q: {"noul": round(0.95 - 0.1 * int(q[1:]), 3)} for q in qs}, cost_usd=0.0002)

    monkeypatch.setattr(jc, "decide", decide)
    return calls


def test_jev_pick_raw_keeps_every_probability_and_returns_only_the_cut(monkeypatch):
    _sweep_world()
    _graded_jev(monkeypatch)
    lessons, _ = brain.load()
    raw: dict = {}
    got = brain.jev_pick("deploy the client page", lessons, set(), raw=raw)
    assert len(raw) == len(brain.active(lessons)) and got == brain.jev_cut(raw)
    assert all(p >= brain.JEV_PICK_CUT for p in got.values()) and len(got) < len(raw)
    assert brain.jev_cut(raw, 0.0) == raw


def test_sweep_from_raw_costs_nothing_and_matches_the_replay(monkeypatch):
    _sweep_world()
    labels: dict = {}
    ev.label_missing([str(b["prompt"]) for b in ev.read_jsonl(ev.eval_dir() / "benchmark.jsonl")],
                     brain.active(brain.load()[0]), labels, {})
    (ev.eval_dir() / "labels.json").write_text(json.dumps(labels), encoding="utf-8")
    calls = _graded_jev(monkeypatch)
    _, live = ev.sweep([5])
    n = len(calls)
    assert live["measured"] and ev.raw_path().exists()
    _, off = ev.sweep([5], from_raw=True)
    assert len(calls) == n and off["rows"] == live["rows"]  # no Jev call, identical scores at the live cut
    _, many = ev.sweep([5], from_raw=True, cuts=[0.3, 0.9])
    assert len(calls) == n and set(many["rows"]) == {(5, brain.PROMPT_MAX_CHARS, 0.3), (5, brain.PROMPT_MAX_CHARS, 0.9)}
    lo, hi = many["rows"][(5, brain.PROMPT_MAX_CHARS, 0.3)], many["rows"][(5, brain.PROMPT_MAX_CHARS, 0.9)]
    assert lo["avg_inject_chars"] >= hi["avg_inject_chars"]


def test_sweep_from_raw_refuses_stale_or_missing_raw(monkeypatch):
    _sweep_world()
    calls = _graded_jev(monkeypatch)
    text, res = ev.sweep([5], from_raw=True)  # nothing saved yet
    assert not res["measured"] and "no_saved_raw" in text and calls == []
    ev.sweep([5])
    lesson("dep0", "Deploy rule number 0, reworded.", "deploy, client page 0")  # lesson text changed -> stale
    _, res = ev.sweep([5], from_raw=True)
    assert not res["measured"]
    monkeypatch.setattr(brain, "pick_question", lambda x: ("other wording", "y", "n"))
    assert ev.load_raw([], brain.load()[0]) is None  # question wording changed -> stale


def test_parse_cuts_bounds():
    assert ev.parse_cuts("0.6,0.5,0.5") == [0.5, 0.6]
    for bad in ("", "0", "1", "x"):
        with pytest.raises(SystemExit):
            ev.parse_cuts(bad)
