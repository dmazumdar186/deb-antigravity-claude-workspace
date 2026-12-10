"""staging_clone: resumable phases, no wipe without --fresh, backoff, lock lifecycle. Fully offline (fake HTTP/D1)."""

from __future__ import annotations

import argparse
import io
import urllib.error

import pytest

import staging_clone as sc


class FakeD1:
    def __init__(self, ledger=None, progress=None, fail_on=None):
        self.name, self.id, self.writable = "greenjobs-staging", "0fdfac64", True
        self.imports: list[str] = []
        self.ledger = ledger or {}
        self.progress = progress or set()
        self.fail_on = fail_on  # substring that raises once

    def import_sql(self, b):
        t = b.decode()
        if self.fail_on and self.fail_on in t:
            self.fail_on = None
            raise sc.CloneError("import failed: boom")
        self.imports.append(t)

    def query(self, sql, params=None):
        return []


def args(**kw):
    d = dict(env="staging-gj", execute=True, tables="", phase="d1", fresh=False, chunk_mb=4, r2_rps=1000, checkpoint=2, reseed=False)
    d.update(kw)
    return argparse.Namespace(**d)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "WORK", tmp_path / "work")
    monkeypatch.setattr(sc, "OVERLAY_FILE", tmp_path / "ov.json")
    monkeypatch.setattr(sc, "_sleep", lambda s: None)
    stg = FakeD1()
    state = {"stg": stg}
    monkeypatch.setattr(sc, "connect", lambda e: ("acct", "tok", {"r2": "b"}, state["stg"], sc.D1("a", "t", "p", "prod", False)))
    monkeypatch.setattr(sc, "get_key", lambda: b"k")
    monkeypatch.setattr(sc, "schema", lambda db: {"t1": [], "t2": []})
    monkeypatch.setattr(sc, "plan_tables", lambda ps, ss, only: ["t1", "t2"])
    monkeypatch.setattr(sc, "counts", lambda db, tabs: {})

    def fake_build(t, cols, prod, masker, out_dir, cv_keys, max_file=None):
        fs = []
        for i in range(3 if t == "t1" else 1):
            p = out_dir / f"{t}.{i}.sql"
            p.write_text(f"-- {t} chunk {i}\n")
            fs.append(p)
        return 10, f"dg_{t}", fs

    monkeypatch.setattr(sc, "build_table", fake_build)
    monkeypatch.setattr(sc, "read_ledger", lambda s: s.ledger)
    monkeypatch.setattr(sc, "read_progress", lambda s: s.progress)
    return state


def loaded(stg):
    return [i for i in stg.imports if "-- t" in i]


def test_no_wipe_without_fresh_and_lock_lifecycle(env):
    assert sc.cmd_run(args(), lambda m: None) == 0
    stg = env["stg"]
    assert not any("DELETE FROM \"t" in i for i in stg.imports)
    assert len(loaded(stg)) == 4
    lock_set = [n for n, i in enumerate(stg.imports) if "INSERT OR REPLACE INTO _staging_clone_lock" in i]
    lock_clr = [n for n, i in enumerate(stg.imports) if i.strip() == "DELETE FROM _staging_clone_lock;"]
    assert lock_set and lock_clr and lock_set[0] < lock_clr[-1] == len(stg.imports) - 1


def test_fresh_wipes_once_before_loading(env):
    sc.cmd_run(args(fresh=True), lambda m: None)
    imps = env["stg"].imports
    wipes = [n for n, i in enumerate(imps) if 'DELETE FROM "t1"' in i]
    assert len(wipes) == 1
    assert all(wipes[0] < n for n, i in enumerate(imps) if "-- t" in i)


def test_resume_skips_done_chunks(env):
    env["stg"].progress = {("t1", 0, "dg_t1"), ("t1", 1, "dg_t1")}
    sc.cmd_run(args(), lambda m: None)
    got = " ".join(loaded(env["stg"]))
    assert "t1 chunk 0" not in got and "t1 chunk 1" not in got
    assert "t1 chunk 2" in got and "t2 chunk 0" in got


def test_failure_keeps_lock_and_progress_rows(env):
    env["stg"].fail_on = "t1 chunk 1"
    with pytest.raises(sc.CloneError):
        sc.cmd_run(args(), lambda m: None)
    imps = env["stg"].imports
    assert any("_staging_clone_progress VALUES ('d1','t1',0" in i for i in imps)
    assert not any(i.strip() == "DELETE FROM _staging_clone_lock;" for i in imps)


def http_err(code, retry_after=None):
    h = {"Retry-After": retry_after} if retry_after else {}
    return urllib.error.HTTPError("u", code, "x", h, io.BytesIO(b""))


def test_429_backoff_honours_retry_after(monkeypatch):
    sleeps, calls = [], [0]
    monkeypatch.setattr(sc, "_sleep", sleeps.append)

    class R:
        def __enter__(s): return s
        def __exit__(s, *a): return False
        def read(s): return b'{"ok":1}'

    def op(req, timeout=0):
        calls[0] += 1
        if calls[0] < 3:
            raise http_err(429, "30")
        return R()

    monkeypatch.setattr(sc.urllib.request, "urlopen", op)
    assert sc._req("PUT", "https://x/accounts/a/b", "t", b"x") == {"ok": 1}
    assert sleeps == [30.0, 30.0]


def test_import_retries_overload_then_succeeds(monkeypatch):
    d = sc.D1("a", "t", "id", "n", True)
    seq = [sc.CloneError("import failed: isOverloaded"), sc.CloneError("HTTP 400 7400"), "ok"]
    sleeps = []
    monkeypatch.setattr(sc, "_sleep", sleeps.append)

    def once(text):
        v = seq.pop(0)
        if isinstance(v, Exception):
            raise v
        return v

    monkeypatch.setattr(d, "_import_once", once)
    assert d.import_sql(b"x") == "ok" and len(sleeps) == 2 and sleeps[1] > sleeps[0]


def test_import_does_not_retry_real_errors(monkeypatch):
    d = sc.D1("a", "t", "id", "n", True)
    monkeypatch.setattr(sc, "_sleep", lambda s: None)
    n = [0]

    def once(text):
        n[0] += 1
        raise sc.CloneError("import failed: syntax error")

    monkeypatch.setattr(d, "_import_once", once)
    with pytest.raises(sc.CloneError):
        d.import_sql(b"x")
    assert n[0] == 1


def test_r2_resume_skips_present_and_throttles(monkeypatch):
    keys = {f"k{i}": "application/pdf" for i in range(6)}
    have = {f"k{i}": ("application/pdf", len(sc.PLACEHOLDER_PDF)) for i in range(2)}
    monkeypatch.setattr(sc, "r2_list", lambda *a: have)
    puts, cps = [], []
    monkeypatch.setattr(sc, "_req", lambda m, u, *a, **k: puts.append(u))
    sleeps = []
    monkeypatch.setattr(sc, "_sleep", sleeps.append)
    r = sc.r2_put_all("a", "t", "b", keys, lambda m: None, rps=10, checkpoint=2, on_checkpoint=cps.append)
    assert r["put"] == 4 and len(puts) == 4 and cps == [2, 4]
    assert sleeps and abs(sum(sleeps) - 0.1 * 6) < 0.5  # throttled to ~10 rps


def test_readonly_prod_refuses_writes():
    p = sc.D1("a", "t", "id", "prod", False)
    with pytest.raises(sc.CloneError):
        p.import_sql(b"DELETE FROM x")
    with pytest.raises(sc.CloneError):
        p.query("DELETE FROM x")


def test_target_must_be_staging():
    with pytest.raises(sc.CloneError):
        sc.connect("production")
