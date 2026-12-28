"""check-config environment parity (C2): every production/staging difference in wrangler.toml is on the documented list.

Run: python3 -m pytest tests/greenjobs_redesign/smoke/test_env_parity.py -q
Offline. Positive proofs: an added unlisted difference and a stale entry must both fail the command.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

import pytest
import tomllib

ROOT = Path(__file__).resolve().parents[3]
APP = "execution/gtm_client_workflows/greenjobs_redesign"
sys.path.insert(0, str(ROOT / APP / "deploy"))
import release  # noqa: E402

TOML = f"{APP}/platform_worker/wrangler.toml"
LIST = f"{APP}/deploy/env_exceptions.json"


@pytest.fixture()
def payload(tmp_path, monkeypatch):
    """A payload checkout holding copies of the two files the check reads; check-config reads it like the workflows do."""
    for rel in (TOML, LIST):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    monkeypatch.setenv(release.PAYLOAD_ENV, str(tmp_path))
    return tmp_path


def add_var(root, env, line):
    p = root / TOML
    s = p.read_text(encoding="utf-8")
    head = f"[env.{env}.vars]"
    assert s.count(head) == 1
    i = s.index("\n", s.index(head)) + 1
    p.write_text(s[:i] + line + "\n" + s[i:], encoding="utf-8")


def edit_list(root, fn):
    p = root / LIST
    doc = json.loads(p.read_text(encoding="utf-8"))
    fn(doc["exceptions"])
    p.write_text(json.dumps(doc), encoding="utf-8")


def run(capsys, *args):
    rc = release.main(["check-config", *args])
    return rc, capsys.readouterr().out


def test_repo_list_matches_wrangler_toml(capsys, monkeypatch):
    monkeypatch.delenv(release.PAYLOAD_ENV, raising=False)
    rc, out = run(capsys)
    assert rc == 0, out
    assert "env parity: ok" in out


def test_difference_count_matches_an_independent_count_of_the_vars():
    """Recount without the release.py helpers, so a silent no-op in env_differences cannot pass."""
    data = tomllib.loads((ROOT / TOML).read_text(encoding="utf-8"))
    prod, none = data["env"]["production"]["vars"], object()
    want = {
        ("var", k, e)
        for e, sec in data["env"].items()
        for k in {*prod, *sec["vars"]}
        if prod.get(k, none) != sec["vars"].get(k, none)
    }
    got = {d for d in release.env_differences(data) if d[0] == "var"}
    assert got == want and len({k for _, k, _ in got}) >= 40


def test_unlisted_difference_fails_and_prints_no_value(payload, capsys):
    add_var(payload, "staging-gj", 'BRAND_NEW_SWITCH = "s3cret-looking-value"')
    rc, out = run(capsys)
    assert rc == 2
    assert "unlisted difference: var BRAND_NEW_SWITCH (staging-gj vs production)" in out
    assert "s3cret-looking-value" not in out


def test_changed_value_of_an_aligned_var_fails(payload, capsys):
    p = payload / TOML
    s = p.read_text(encoding="utf-8")
    i = s.index("[env.staging-gj.vars]")
    tail, n = re.subn(
        r'(?m)^RATE_ADMIN_PER_MIN = "\d+"',
        'RATE_ADMIN_PER_MIN = "987654"',
        s[i:],
        count=1,
    )
    assert n == 1
    p.write_text(s[:i] + tail, encoding="utf-8")
    rc, out = run(capsys)
    assert (
        rc == 2
        and "unlisted difference: var RATE_ADMIN_PER_MIN (staging-gj vs production)"
        in out
    )
    assert "987654" not in out


def test_unlisted_binding_and_top_level_setting_fail(payload, capsys):
    p = payload / TOML
    p.write_text(
        p.read_text(encoding="utf-8")
        + '\n[[env.staging-gj.kv_namespaces]]\nbinding = "NEWKV"\nid = "x"\n'
        "\n[env.staging-gj.limits]\ncpu_ms = 50\n",
        encoding="utf-8",
    )
    rc, out = run(capsys)
    assert rc == 2
    assert "unlisted difference: binding NEWKV (staging-gj vs production)" in out
    assert "unlisted difference: setting limits (staging-gj vs production)" in out


def test_stale_entry_fails(payload, capsys):
    edit_list(
        payload,
        lambda x: x.append(
            {
                "name": "RATE_ADMIN_PER_MIN",
                "kind": "var",
                "envs": ["staging"],
                "reason": "was different once",
                "source": "x:1",
            }
        ),
    )
    rc, out = run(capsys)
    assert (
        rc == 2
        and "stale entry: var RATE_ADMIN_PER_MIN no longer differs on staging" in out
    )


def test_removed_entry_fails(payload, capsys):
    edit_list(payload, lambda x: x.remove(next(e for e in x if e["name"] == "DRY_RUN")))
    rc, out = run(capsys)
    assert rc == 2 and "unlisted difference: var DRY_RUN (staging vs production)" in out


@pytest.mark.parametrize("field", ["reason", "source"])
def test_entry_without_reason_or_source_fails(payload, capsys, field):
    edit_list(payload, lambda x: x[0].update({field: " "}))
    rc, out = run(capsys)
    assert rc == 2 and f"has no {field}" in out


def test_duplicate_entry_fails(payload, capsys):
    edit_list(payload, lambda x: x.append(dict(x[0])))
    rc, out = run(capsys)
    assert rc == 2 and "is listed twice for staging" in out


def test_unexplained_only_warns(payload, capsys):
    def mark(x):
        for e in x:
            e["reason"] = "documented"
        next(e for e in x if e["name"] == "DRY_RUN")["reason"] = release.UNEXPLAINED

    edit_list(payload, mark)
    rc, out = run(capsys)
    assert rc == 0, out
    assert (
        out.count("WARNING") == 1
        and "env parity: WARNING UNEXPLAINED var DRY_RUN (" in out
    )


def test_payload_sha_without_the_list_is_a_notice(payload, capsys):
    """Main's release.py is the pinned tooling for older shas: their tree has no list and must still stage."""
    (payload / LIST).unlink()
    add_var(payload, "staging-gj", 'BRAND_NEW_SWITCH = "1"')
    rc, out = run(capsys)
    assert rc == 0, out
    assert "env parity: skipped" in out


def test_own_tree_without_the_list_fails(payload, capsys, monkeypatch):
    """Deleting the list must not switch the check off in the pull request's own CI run."""
    (payload / LIST).unlink()
    monkeypatch.setattr(release, "ROOT", payload.resolve())
    rc, out = run(capsys)
    assert rc == 2 and "env_exceptions.json is missing" in out


def test_unreadable_list_fails(payload, capsys):
    (payload / LIST).write_text("{", encoding="utf-8")
    rc, out = run(capsys)
    assert rc == 2 and "is unreadable" in out


def test_env_filter_covers_the_env_and_its_extra_worker_only(payload, capsys):
    add_var(payload, "staging-gj-uk", 'BRAND_NEW_SWITCH = "1"')
    assert run(capsys, "--env", "staging")[0] == 0
    for env in ("staging-gj", "production"):
        rc, out = run(capsys, "--env", env)
        assert rc == 2 and "BRAND_NEW_SWITCH (staging-gj-uk vs production)" in out


def test_list_holds_no_address_id_or_host():
    text = (ROOT / LIST).read_text(encoding="utf-8")
    assert not re.search(
        r"[\w.+-]+@[\w-]+\.\w+|[0-9a-f]{32}|[0-9a-f]{8}-[0-9a-f]{4}-", text
    )
