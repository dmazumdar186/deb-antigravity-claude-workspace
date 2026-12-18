"""cv_inbox_reprefix.py: uk/ -> ie/ by export evidence only; dry run changes nothing; execute verifies before delete.

Offline: an in-memory fake R2 (no network)."""

from __future__ import annotations

import csv

import cv_inbox_reprefix as rp


class Resp:
    def __init__(self, code, headers=None):
        self.status_code, self.headers = code, headers or {}


class FakeR2:
    bucket = "b"

    def __init__(self, objs, meta=None, corrupt_copy=False):
        self.objs = dict(objs)  # rel -> (size, etag)
        self.meta = meta or {}
        self.corrupt, self.calls = corrupt_copy, []

    def list_objects(self, pre=""):
        return [
            {"key": "cv_inbox/" + k, "rel": k, "size": s, "etag": e}
            for k, (s, e) in sorted(self.objs.items())
            if k.startswith(pre)
        ]

    def _call(self, method, rel, body=b"", headers=None):
        self.calls.append(method)
        if method == "HEAD":
            return Resp(
                200,
                {"x-amz-meta-source-site": self.meta[rel]} if rel in self.meta else {},
            )
        if method == "PUT":
            src = headers["x-amz-copy-source"].split("/cv_inbox/", 1)[1]
            s, e = self.objs[src]
            self.objs[rel] = (s + 1, e) if self.corrupt else (s, e)
            return Resp(200)
        if method == "DELETE":
            del self.objs[rel]
            return Resp(204)


OBJS = {
    "uk/111/cv.pdf": (10, "a"),  # map says ie -> move
    "uk/222/cv.pdf": (20, "b"),  # map says uk -> stay
    "uk/_unmatched/abc.pdf": (30, "c"),  # no member, no header -> no_evidence
    "uk/333/cv.pdf": (40, "d"),  # header ie, map uk -> conflict
    "uk/_unmatched/def.pdf": (50, "e"),  # header ie -> move
}


def _setup(tmp_path, monkeypatch, **kw):
    m = tmp_path / "map.csv"
    with m.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerows([["member", "site"], ["111", "ie"], ["222", "uk"], ["333", "uk"]])
    fake = FakeR2(OBJS, {"uk/333/cv.pdf": "ie", "uk/_unmatched/def.pdf": "ie"}, **kw)
    monkeypatch.setattr(rp.bot.R2, "from_env", classmethod(lambda cls, p, o: fake))
    return fake, m


def test_dry_run_plans_by_evidence_and_changes_nothing(tmp_path, monkeypatch, capsys):
    fake, m = _setup(tmp_path, monkeypatch)
    assert rp.main(["--site-map", str(m)]) == 0
    out = capsys.readouterr().out
    assert (
        "move: 2 (60 bytes)" in out
        and "stay: 1" in out
        and "no_evidence: 1" in out
        and "conflict: 1" in out
    )
    assert fake.objs == OBJS and not {"PUT", "DELETE"} & set(fake.calls)
    assert "111" not in out and "cv.pdf" not in out


def test_execute_copies_verifies_then_deletes_and_rerun_is_noop(
    tmp_path, monkeypatch, capsys
):
    fake, m = _setup(tmp_path, monkeypatch)
    assert rp.main(["--site-map", str(m), "--execute", "--confirm-count", "2"]) == 0
    assert "ie/111/cv.pdf" in fake.objs and "ie/_unmatched/def.pdf" in fake.objs
    assert (
        "uk/111/cv.pdf" not in fake.objs
        and "uk/_unmatched/abc.pdf" in fake.objs
        and "uk/333/cv.pdf" in fake.objs
    )
    fake.calls.clear()
    assert (
        rp.main(["--site-map", str(m), "--execute", "--confirm-count", "0"]) == 0
    )  # nothing left to move
    assert "PUT" not in fake.calls and "DELETE" not in fake.calls


def test_bad_copy_or_wrong_count_aborts_before_any_delete(tmp_path, monkeypatch):
    fake, m = _setup(tmp_path, monkeypatch, corrupt_copy=True)
    assert rp.main(["--site-map", str(m), "--execute", "--confirm-count", "2"]) == 3
    assert "DELETE" not in fake.calls and "uk/111/cv.pdf" in fake.objs
    fake2, m2 = _setup(tmp_path, monkeypatch)
    assert rp.main(["--site-map", str(m2), "--execute", "--confirm-count", "5"]) == 2
    assert fake2.objs == OBJS


def test_execute_never_overwrites_a_differing_ie_object(tmp_path, monkeypatch, capsys):
    fake, m = _setup(tmp_path, monkeypatch)
    fake.objs["ie/111/cv.pdf"] = (99, "zz")  # differing destination already exists
    assert rp.main(["--site-map", str(m), "--execute", "--confirm-count", "2"]) == 0
    assert fake.objs["ie/111/cv.pdf"] == (99, "zz") and "uk/111/cv.pdf" in fake.objs
    assert "ie/_unmatched/def.pdf" in fake.objs and "uk/_unmatched/def.pdf" not in fake.objs
    out = capsys.readouterr().out
    assert "moved 1 objects" in out and "1 conflict(s) skipped" in out


def test_execute_zero_confirm_with_zero_moves_returns_before_listing_ie(tmp_path, monkeypatch, capsys):
    fake, m = _setup(tmp_path, monkeypatch)
    fake.objs = {"uk/222/cv.pdf": (20, "b")}  # only a stay
    seen: list[str] = []
    real = fake.list_objects
    fake.list_objects = lambda pre="": (seen.append(pre), real(pre))[1]
    assert rp.main(["--site-map", str(m), "--execute", "--confirm-count", "0"]) == 0
    assert "nothing to move" in capsys.readouterr().out and "ie/" not in seen
