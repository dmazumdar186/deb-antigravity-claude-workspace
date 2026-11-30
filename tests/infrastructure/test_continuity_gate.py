"""continuity_gate: 2 ready per kind passes; missing register, shared domain, stale drill and too few all fail."""
import importlib.util, json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("cg", ROOT / "execution/infrastructure/continuity_gate.py")
G = importlib.util.module_from_spec(spec); spec.loader.exec_module(G)
T = date(2026, 11, 30)


def L(dom, status="ready", drill="2026-11-29"):
    return {"failure_domain": dom, "status": status, "last_drill": drill}


def full():
    return {"primary": L("p"), "backups": [L("b1"), L("b2")], "workarounds": [L("w1"), L("w2")], "fallbacks": [L("f1"), L("f2")]}


def test_full_function_passes():
    c, gaps = G.check_function("x", full(), T, 90)
    assert gaps == [] and c == {"backups": 2, "workarounds": 2, "fallbacks": 2}


def test_shared_domain_stale_and_missing_fail():
    fn = full(); fn["backups"][1] = L("b1"); fn["workarounds"][0] = L("w1", drill="2026-01-01"); fn["fallbacks"][1] = L("f2", "missing")
    _, gaps = G.check_function("x", fn, T, 90)
    assert any("shares failure domain" in g for g in gaps) and any("stale" in g for g in gaps) and any("fallbacks 1/2" in g for g in gaps)


def test_primary_domain_counts_as_taken():
    fn = full(); fn["backups"][0] = L("p")
    _, gaps = G.check_function("x", fn, T, 90)
    assert any("backups[0] shares" in g for g in gaps)


def test_missing_register_exits_1(tmp_path):
    d = tmp_path / "docs/continuity"; d.mkdir(parents=True)
    (d / "systems.json").write_text(json.dumps({"systems": [{"id": "a"}, {"id": "b"}]}))
    (d / "a.json").write_text(json.dumps({"functions": {"f": full()}}))
    code, rows = G.run(tmp_path, None, 90, T)
    assert code == 1 and rows[-1]["gaps"] == ["no register"] and rows[0]["gaps"] == []


def test_malformed_register_exits_2(tmp_path):
    d = tmp_path / "docs/continuity"; d.mkdir(parents=True)
    (d / "systems.json").write_text(json.dumps({"systems": [{"id": "a"}]}))
    (d / "a.json").write_text("{")
    assert G.run(tmp_path, None, 90, T)[0] == 2
