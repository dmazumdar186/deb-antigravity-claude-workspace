"""Tests for execution/infrastructure/prefix_budget.py (run: python3 -m pytest tests/test_prefix_budget.py)."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "execution" / "infrastructure"))
import prefix_budget as pb  # noqa: E402

SCRIPT = ROOT / "execution" / "infrastructure" / "prefix_budget.py"
CFG = {
    "claude_md_max_chars": 100,
    "unscoped_rules_max_chars": 100,
    "description_max_chars": 50,
    "max_enabled_mcp_servers": 0,
    "max_enabled_plugins": 1,
    "repo_total_max_tokens": 200,
}


def _repo(
    tmp_path,
    claude="hello",
    rule="short rule",
    desc="small skill",
    mirror=None,
    plugins=None,
    mcp=None,
):
    for f in pb.MIRRORS:
        (tmp_path / f).write_text(
            mirror if (mirror is not None and f != "CLAUDE.md") else claude,
            encoding="utf-8",
        )
    (tmp_path / ".claude" / "rules").mkdir(parents=True)
    (tmp_path / ".claude" / "rules" / "a.md").write_text(rule, encoding="utf-8")
    (tmp_path / ".claude" / "rules" / "scoped.md").write_text(
        '---\npaths:\n  - "x/**"\n---\n' + "z" * 5000, encoding="utf-8"
    )
    sk = tmp_path / ".claude" / "skills"
    (sk / "s1").mkdir(parents=True)
    (sk / "s1" / "SKILL.md").write_text(
        f"---\nname: s1\ndescription: {desc}\n---\nbody", encoding="utf-8"
    )
    (sk / "off").mkdir()
    (sk / "off" / "SKILL.md").write_text(
        "---\nname: off\ndescription: "
        + "y" * 900
        + "\ndisable-model-invocation: true\n---\n",
        encoding="utf-8",
    )
    (tmp_path / ".claude" / "settings.json").write_text(
        json.dumps(
            {"enabledPlugins": plugins or {}, "disabledMcpjsonServers": ["dis"]}
        ),
        encoding="utf-8",
    )
    (tmp_path / ".mcp.json").write_text(
        json.dumps({"mcpServers": mcp or {"dis": {}}}), encoding="utf-8"
    )
    cfg = tmp_path / "budget.json"
    cfg.write_text(json.dumps(CFG), encoding="utf-8")
    return cfg


def _check(tmp_path, cfg):
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "check",
            "--root",
            str(tmp_path),
            "--config",
            str(cfg),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def test_within_budget_passes_and_ignores_scoped_and_disabled(tmp_path):
    cfg = _repo(tmp_path)
    r = _check(tmp_path, cfg)
    assert r.returncode == 0, r.stderr
    m = pb.measure(tmp_path)
    assert m.chars("rule") == len("short rule")  # paths:-scoped rule not counted
    assert m.chars("skill") == len(
        "small skill"
    )  # disable-model-invocation skill not counted
    assert m.mcp_servers == []  # disabledMcpjsonServers honoured


def test_over_budget_fixture_fails(tmp_path):
    """POSITIVE test: the gate must fire on every kind of breach."""
    cfg = _repo(
        tmp_path,
        claude="c" * 101,
        rule="r" * 101,
        desc="d" * 51,
        mirror="different",
        plugins={"a@x": True, "b@y": True},
        mcp={"live": {}},
    )
    r = _check(tmp_path, cfg)
    assert r.returncode == 1
    for needle in (
        "CLAUDE.md is 101 chars",
        "not byte-identical",
        "unscoped rules total 101",
        "skill s1 description 51",
        "enabled .mcp.json servers",
        "enabledPlugins",
    ):
        assert needle in r.stderr, needle


def test_total_token_budget_fires(tmp_path):
    cfg = _repo(tmp_path)
    data = json.loads(cfg.read_text()) | {"repo_total_max_tokens": 1}
    cfg.write_text(json.dumps(data))
    r = _check(tmp_path, cfg)
    assert r.returncode == 1 and "repo-controlled prefix" in r.stderr


def test_missing_config_fails_loud(tmp_path):
    _repo(tmp_path)
    r = _check(tmp_path, tmp_path / "nope.json")
    assert r.returncode == 1 and "cannot read budget config" in r.stderr


def test_hostile_frontmatter_never_raises(tmp_path):
    assert pb.frontmatter("---\n: : [unclosed\n---\n") in ({},) or isinstance(
        pb.frontmatter("---\n: : [\n---"), dict
    )
    assert pb.frontmatter("no frontmatter") == {}
    assert pb.frontmatter("") == {}


def test_folded_description_measured_as_one_line(tmp_path):
    p = tmp_path / "SKILL.md"
    p.write_text(
        "---\nname: f\ndescription: >\n  one two\n  three\n---\n", encoding="utf-8"
    )
    assert pb._listing("skill", p, "f").chars == len("one two three")


def test_report_json_and_live_repo_within_budget():
    r = subprocess.run(
        [sys.executable, str(SCRIPT), "report", "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert r.returncode == 0
    s = json.loads(r.stdout)["summary"]
    assert s["repo_controlled_tokens_est"] > 0 and "chars/4" in s["token_estimate"]
    live = subprocess.run(
        [sys.executable, str(SCRIPT), "check"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert live.returncode == 0, live.stderr
