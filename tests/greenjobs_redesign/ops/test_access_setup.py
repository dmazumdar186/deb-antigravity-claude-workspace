"""Offline tests for ops/access_setup.py: dry run never writes, --live converges, blocked exits 2."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "access_setup",
    ROOT / "execution/gtm_client_workflows/greenjobs_redesign/ops/access_setup.py",
)
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)

WR = '[env.production.vars]\nSTAFF_EMAILS = "b@x.ie, a@x.ie"\n'


class FakeCF:
    def __init__(self, enabled=True):
        self.enabled, self.apps, self.pols, self.writes = enabled, [], [], []

    def __call__(self, token, method, path, body=None):
        if path == "accounts":
            return {"result": [{"id": "acc"}]}
        if not self.enabled:
            raise A.Blocked("Access is not enabled")
        if method != "GET":
            self.writes.append((method, path))
        if path.endswith("access/organizations"):
            return {"result": {"auth_domain": "greenjobs.cloudflareaccess.com"}}
        if "access/apps" in path and method == "GET":
            return {"result": self.apps}
        if "access/policies" in path and method == "GET":
            return {"result": self.pols}
        if "access/policies" in path:
            p = dict(body, id="pol1")
            self.pols = [p]
            return {"result": p}
        a = dict(body, id="app1", aud="AUD123")
        self.apps = [a]
        return {"result": a}


@pytest.fixture
def wrangler(tmp_path, monkeypatch):
    monkeypatch.setenv("GREENJOBS_CF_TOKEN", "t")
    p = tmp_path / "wrangler.toml"
    p.write_text(WR, encoding="utf-8")
    return p


def test_dry_run_writes_nothing_and_exits_1(wrangler, monkeypatch, capsys):
    cf = FakeCF()
    monkeypatch.setattr(A, "call", cf)
    assert A.main(["--wrangler", str(wrangler)]) == 1
    assert cf.writes == []
    assert "2 change(s) needed" in capsys.readouterr().out


def test_live_creates_then_rerun_is_noop(wrangler, monkeypatch, capsys):
    cf = FakeCF()
    monkeypatch.setattr(A, "call", cf)
    assert A.main(["--live", "--wrangler", str(wrangler)]) == 0
    out = capsys.readouterr().out
    assert (
        "ACCESS_AUD=AUD123" in out
        and "ACCESS_TEAM_DOMAIN=greenjobs.cloudflareaccess.com" in out
    )
    assert sorted(i["email"]["email"] for i in cf.pols[0]["include"]) == [
        "a@x.ie",
        "b@x.ie",
    ]
    assert len(cf.apps[0]["destinations"]) == 8
    n = len(cf.writes)
    assert A.main(["--live", "--wrangler", str(wrangler)]) == 0
    assert len(cf.writes) == n  # converged: no second write


def test_staff_change_updates_policy(wrangler, monkeypatch):
    cf = FakeCF()
    monkeypatch.setattr(A, "call", cf)
    A.main(["--live", "--wrangler", str(wrangler)])
    wrangler.write_text(WR.replace("b@x.ie, a@x.ie", "a@x.ie"), encoding="utf-8")
    assert A.main(["--live", "--wrangler", str(wrangler)]) == 0
    assert ("PUT", "accounts/acc/access/policies/pol1") in cf.writes


def test_blocked_exits_2(wrangler, monkeypatch, capsys):
    monkeypatch.setattr(A, "call", FakeCF(enabled=False))
    assert A.main(["--wrangler", str(wrangler)]) == 2
    assert "Zero Trust must be enabled" in capsys.readouterr().err


def test_empty_staff_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("GREENJOBS_CF_TOKEN", "t")
    p = tmp_path / "w.toml"
    p.write_text('[env.production.vars]\nSTAFF_EMAILS = ""\n', encoding="utf-8")
    monkeypatch.setattr(A, "call", FakeCF())
    with pytest.raises(SystemExit):
        A.main(["--wrangler", str(p)])
