"""cv_duplicate_cleanup.py against a fake Cloudflare: what may be listed, what stops it, and re-runs."""

from __future__ import annotations

import hashlib
import json
import stat
import types

import cleanup_common as C
import cv_duplicate_cleanup as D
import pytest
from cleanup_fakes import FakeCloudflare

SCHEMA = """
CREATE TABLE account_sources (site TEXT, kind TEXT, source_id TEXT, PRIMARY KEY (site, kind, source_id));
CREATE TABLE account_cvs (id TEXT, store_key TEXT);
CREATE TABLE account_cv_blobs (store_key TEXT);
CREATE TABLE application_files (store_key TEXT, source_path TEXT);
CREATE TABLE applications (id TEXT, cv_key TEXT);
CREATE TABLE candidates (id TEXT, cv_key TEXT);
CREATE TABLE employers (id TEXT, logo_key TEXT);
"""
B = D.BUCKET
LATE = "2026-12-08T01:00:00.000Z"


def name(n: int, ext: str = "pdf") -> str:
    return hashlib.sha256(f"Cands/CV_{n}.{ext}".encode()).hexdigest()[:12] + "." + ext.lower()


@pytest.fixture
def world(tmp_path):
    f = FakeCloudflare(SCHEMA)
    for n in range(1, 9):  # Irish candidates 1-8, both copies
        f.db.execute("INSERT INTO account_sources VALUES ('ie', 'candidate', ?)", [str(n)])
        for p in (D.UK, D.IE):
            f.put(B, p + name(n, "DOC" if n == 8 else "pdf"), b"cv %d" % n)
    for n in range(100, 105):  # UK candidates, the UK export
        f.db.execute("INSERT INTO account_sources VALUES ('uk', 'candidate', ?)", [str(n)])
        f.put(B, D.UK + name(n), b"cv %d" % n, LATE)
    f.state = tmp_path / "s"

    def run(*argv, busy=lambda: [], live=None):
        cf = C.Cf(live="--execute" in argv if live is None else live, transport=f, sleep=f.sleep, clock=f.clock, token="fake")
        return D.main(["--state", str(f.state), *argv], cf=cf, busy=busy)

    f.run = run
    f.go = lambda n=8, **k: run("--execute", "--expect-count", str(n), "--accept-rebuilt-list", **k)
    f.plan = lambda: json.loads((f.state / "list.json").read_text())
    return f


def test_dry_run_lists_only_the_copies_and_writes_nothing(world, capsys):
    assert world.run() == 0
    p = world.plan()
    assert {x["name"] for x in p["items"]} == {name(n) for n in range(1, 8)} | {name(8, "DOC")}
    assert p["left_out"] == {"in_uk_export": 5} and world.writes() == []
    assert stat.S_IMODE((world.state / "list.json").stat().st_mode) == 0o600
    assert min(b - a for a, b in zip(world.d1_times, world.d1_times[1:])) >= 6
    out = capsys.readouterr().out
    assert "may be deleted: 8 objects" in out and name(1) not in out


@pytest.mark.parametrize("case,why", [
    ("no_ie", "no_ie_copy"), ("size", "size_differs"), ("sha", "sha256_differs"), ("etag", "etag_differs"),
    ("late", "in_uk_export"), ("unowned", "not_on_irish_list"), ("ref", "d1_reference"), ("path_ref", "d1_reference"),
    ("no_checksum", "no_checksum_match"), ("odd", "unexpected_name")])
def test_every_failed_check_leaves_the_object_out(world, case, why):
    uk, ie = D.UK + name(1), D.IE + name(1)
    if case == "no_ie":
        del world.r2[B, ie]
    elif case == "size":
        world.r2[B, ie]["size"] = 99
    elif case == "sha":
        world.r2[B, ie]["custom_metadata"]["sha256"] = "0" * 64
    elif case == "etag":
        world.r2[B, ie]["etag"] = "other"
    elif case == "late":
        world.r2[B, uk]["last_modified"] = LATE
    elif case == "unowned":
        world.db.execute("DELETE FROM account_sources WHERE site = 'ie' AND source_id = '1'")
    elif case == "ref":
        world.db.execute("INSERT INTO candidates VALUES ('c', ?)", [uk])
    elif case == "path_ref":
        world.db.execute("INSERT INTO application_files VALUES (NULL, ?)", ["uk/_unmatched/" + name(1)])
    elif case == "no_checksum":
        world.r2[B, ie].update(custom_metadata={}, etag=None)
    elif case == "odd":
        world.put(B, D.UK + "sub/dir.pdf")
    assert world.run() == 0
    p = world.plan()
    assert p["left_out"][why] == (6 if case == "late" else 1)
    assert p["count"] == (8 if case == "odd" else 7)


def test_unowned_files_only_with_the_flag_and_still_checked(world):
    world.db.execute("DELETE FROM account_sources WHERE site = 'ie' AND source_id IN ('1', '2')")
    world.r2[B, D.IE + name(2)]["size"] = 99
    assert world.run("--include-unowned") == 0
    assert world.plan()["count"] == 7 and world.plan()["left_out"]["size_differs"] == 1
    assert world.go(7) == 1  # options differ from the dry run
    assert world.writes() == []


def test_execute_deletes_exactly_the_list_and_a_second_run_does_nothing(world):
    world.run()
    before_ie, uk_export = world.keys(D.IE), {D.UK + name(n) for n in range(100, 105)}
    assert world.go() == 0
    assert world.keys(D.IE) == before_ie and world.keys(D.UK) == uk_export
    n = len(world.log)
    assert world.go() == 0 and len(world.log) == n
    assert all(k.startswith(D.UK) for _, k in world.writes())


@pytest.mark.parametrize("argv", [
    ["--execute"], ["--execute", "--expect-count", "8"], ["--execute", "--expect-count", "7", "--accept-rebuilt-list"]])
def test_execute_refuses_without_the_count_or_the_acceptance(world, argv):
    world.run()
    assert world.run(*argv) == 1 and world.writes() == []


def test_execute_refuses_without_a_dry_run_or_with_an_edited_list(world):
    assert world.go() == 1
    world.run()
    p = world.plan()
    p["items"][0]["name"] = name(100)
    (world.state / "list.json").write_text(json.dumps(p))
    assert world.go() == 1 and world.writes() == []


def test_refuses_above_the_limit(world, monkeypatch):
    monkeypatch.setattr(D, "MAX", 7)
    assert world.run() == 1 and not (world.state / "list.json").exists()


def test_refuses_while_a_backup_runs_or_when_that_is_unknown(world):
    world.run()

    def unknown():
        raise C.Stop("cannot tell")

    assert world.go(busy=lambda: ["backup run 1"]) == 1 and world.go(busy=unknown) == 1
    assert world.writes() == []
    calls = iter([[], [], ["backup run 1"]])  # starts in the middle of the run
    assert world.go(busy=lambda: next(calls)) == 1
    assert 0 < len(world.writes()) < 8
    assert world.go() == 0 and len(world.writes()) == 8


@pytest.mark.parametrize("change", ["ie_gone", "ie_changed", "ref", "uk_changed", "vanished"])
def test_a_change_after_the_dry_run_stops_before_any_delete(world, change):
    world.run()
    uk, ie = D.UK + name(3), D.IE + name(3)
    if change == "ie_gone":
        del world.r2[B, ie]
    elif change == "ie_changed":
        world.put(B, ie, b"new")
    elif change == "ref":
        world.db.execute("INSERT INTO account_cvs VALUES ('a', ?)", [uk])
    elif change == "uk_changed":
        world.put(B, uk, b"new")
        world.put(B, ie, b"new")
    else:
        del world.r2[B, uk]
    assert world.go() == 1 and world.writes() == []


def test_batch_recheck_catches_a_kept_copy_lost_during_the_run(world):
    world.run()
    order = sorted(x["name"] for x in world.plan()["items"])
    world.before_delete = lambda key: world.r2.pop((B, D.IE + order[-1]), None)
    assert world.go() == 1
    assert (B, D.UK + order[-1]) in world.r2  # the only copy left is not deleted


def test_429_is_waited_out_and_other_answers_stop_at_once(world):
    world.run()
    world.faults = [{"method": "DELETE", "match": "", "answer": 429, "times": 2, "headers": {"Retry-After": "7"}},
                    {"method": "POST", "match": "account_sources", "answer": 429, "times": 1}]
    assert world.go() == 0 and world.sleeps.count(7) == 2 and len(world.writes()) == 8


@pytest.mark.parametrize("answer,after", [(500, False), (403, False), (ConnectionError("x"), True)])
def test_partial_failure_stops_and_the_next_run_finishes(world, answer, after):
    world.run()
    world.faults = [{"method": "DELETE", "match": "", "answer": answer, "times": 1, "skip": 3, "after": after}]
    assert world.go() == 1
    tried = len(world.writes())
    assert tried == (4 if after else 3)
    assert world.run() == 1  # no new dry run over a half-done list
    assert world.go() == 0
    assert len(world.writes()) == 8 and world.keys(D.UK) == {D.UK + name(n) for n in range(100, 105)}


def test_a_lost_page_cursor_stops(world):
    real = world._answer

    def cut(method, path, params, body):
        code, h, c = real(method, path, params, body)
        if path.endswith("/objects"):
            j = json.loads(c)
            j["result_info"].pop("cursor", None)
            c = json.dumps(j).encode()
        return code, h, c

    world._answer = cut
    assert world.run() == 1


def test_a_read_only_client_cannot_delete(world):
    world.run()
    assert world.go(live=False) == 1 and world.writes() == []
    cf = C.Cf(transport=world, sleep=world.sleep, clock=world.clock, token="fake")
    for sql in ("DELETE FROM candidates", "SELECT 1; DELETE FROM candidates"):
        with pytest.raises(C.Stop):
            cf.select(sql)


def test_active_runs_reads_gh_and_treats_no_answer_as_a_stop():
    def gh(out, code=0):
        return lambda *a, **k: types.SimpleNamespace(stdout=out, returncode=code)

    assert C.active_runs(gh('[{"status": "completed", "databaseId": 1}]')) == []
    assert len(C.active_runs(gh('[{"status": "in_progress", "databaseId": 2}]'))) == len(C.WORKFLOWS)
    for bad in (gh("", 1), gh("no json"), gh("[]")):
        with pytest.raises(C.Stop):
            C.active_runs(bad)


def test_two_runs_at_once_are_refused(world):
    C.private_dir(world.state)
    with C.Lock(world.state / "lock"):
        assert world.run() == 1
