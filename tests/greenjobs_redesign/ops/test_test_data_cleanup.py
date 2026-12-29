"""test_data_cleanup.py against a fake Cloudflare with real foreign keys: what is listed, held, asked, and re-runs."""

from __future__ import annotations

import base64
import json
import stat
from datetime import datetime, timezone

import cleanup_common as C
import pytest
import test_data_cleanup as T
from cleanup_fakes import FakeCloudflare

JOB_FK = ("job_facets", "job_flags", "job_promotions", "job_strategies_meta")
JOB_PLAIN = ("job_counters", "employer_disable_jobs", "job_expiry_reminders", "job_history", "job_review")
SCHEMA = """
CREATE TABLE employers (id TEXT PRIMARY KEY);
CREATE TABLE accounts (id TEXT PRIMARY KEY, email_norm TEXT);
CREATE TABLE candidates (id TEXT PRIMARY KEY, cv_key TEXT);
CREATE TABLE jobs (id TEXT PRIMARY KEY, employer_id TEXT REFERENCES employers (id), source TEXT, status TEXT, version INTEGER,
  updated_at TEXT);
CREATE TABLE applications (id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs (id), source TEXT, candidate_id TEXT,
  applicant_email TEXT, cv_key TEXT);
CREATE TABLE application_accounts (application_id TEXT REFERENCES applications (id) ON DELETE CASCADE, account_id TEXT);
CREATE TABLE application_answers (application_id TEXT REFERENCES applications (id) ON DELETE CASCADE);
CREATE TABLE application_files (application_id TEXT REFERENCES applications (id) ON DELETE CASCADE, store_key TEXT);
CREATE TABLE account_cvs (account_id TEXT, store_key TEXT);
CREATE TABLE account_cv_blobs (store_key TEXT);
CREATE TABLE account_saved_jobs (account_id TEXT, job_id TEXT);
CREATE TABLE job_links (board_job_id TEXT);
CREATE TABLE strategies_source_rows (target_id TEXT);
CREATE TABLE audit_log (entity_id TEXT);
CREATE TABLE employer_entitlement_ledger (employer_id TEXT, ref TEXT);
CREATE TABLE employer_credit_history (ref TEXT);
CREATE TABLE list_mail_ledger (key TEXT);
""" + "".join(f"CREATE TABLE {t} (job_id TEXT REFERENCES jobs (id));\n" for t in JOB_FK) \
    + "".join(f"CREATE TABLE {t} (job_id TEXT);\n" for t in JOB_PLAIN)
IE, UK, UK2, _ = T.COMPANIES
OURS = "Test.Account@example.org"
NOW = datetime(2026, 12, 29, 15, 0, tzinfo=timezone.utc)


def u(n: int) -> str:
    return f"{n:08x}-0000-4000-8000-{n:012x}"


def jid(n: int, site: str = "uk") -> str:
    return f"{site}:gj:{u(n)}"


def aid(n: int, site: str = "uk") -> str:
    return f"{site}:apply:{u(n)}"


def cv(n: int) -> str:
    return f"cv/uk/2026/12/{u(n)}.pdf"


@pytest.fixture
def world(tmp_path):
    f = FakeCloudflare(SCHEMA)
    x = f.db.execute
    for c in (*T.COMPANIES, "uk:real:1"):
        x("INSERT INTO employers VALUES (?)", [c])
    x("INSERT INTO accounts VALUES (?, ?)", [T.ACCOUNT, OURS.lower()])

    def job(n, company=UK, status="closed", at="2026-12-28T10:00:00Z", source="console"):
        x("INSERT INTO jobs VALUES (?, ?, ?, ?, 2, ?)", [jid(n), company, source, status, at])
        x("INSERT INTO job_facets VALUES (?)", [jid(n)])
        x("INSERT INTO job_counters VALUES (?)", [jid(n)])
        x("INSERT INTO audit_log VALUES (?)", [jid(n)])

    def app(n, job_n, email=OURS, key=True):
        x("INSERT INTO applications VALUES (?, ?, 'apply', NULL, ?, ?)", [aid(n), jid(job_n), email, cv(n) if key else None])
        x("INSERT INTO application_accounts VALUES (?, ?)", [aid(n), T.ACCOUNT])
        if key:
            f.put(T.BUCKET, cv(n), b"synthetic %d" % n)

    f.job, f.app, f.state = job, app, tmp_path / "s"
    job(1), job(2, UK2), job(3, UK)
    app(1, 1), app(2, 2), app(3, 2)
    job(50, "uk:real:1")  # a real customer's closed job, also applied to by our own account
    app(50, 50)
    x("INSERT INTO account_cvs VALUES (?, 'accounts/x/1.pdf')", [T.ACCOUNT])
    f.put(T.BUCKET, "accounts/x/1.pdf")

    def run(*argv, busy=lambda: [], live=None):
        cf = C.Cf(live="--execute" in argv if live is None else live, transport=f, sleep=f.sleep, clock=f.clock, token="fake")
        return T.main(["--state", str(f.state), *argv], cf=cf, busy=busy, now=NOW)

    f.run = run
    f.go = lambda n="3/3/3", *a, **k: run("--execute", "--expect-count", n, *a, **k)
    f.plan = lambda: json.loads((f.state / "list.json").read_text())
    f.n = lambda t: x(f"SELECT count(*) FROM {t}").fetchone()[0]
    return f


def listed(w):
    return {i["job"] for i in w.plan()["items"]}


def test_dry_run_lists_exact_companies_only_and_prints_no_personal_data(world, capsys):
    assert world.run() == 0
    assert listed(world) == {jid(1), jid(2), jid(3)} and world.writes() == []
    out = capsys.readouterr().out
    assert "3 jobs, 3 applications, 3 CV files" in out and "@" not in out and "cv/" not in out
    assert "@" not in (world.state / "list.json").read_text()
    assert min(b - a for a, b in zip(world.d1_times, world.d1_times[1:])) >= 6


def test_undo_export_holds_rows_and_files_and_is_private(world):
    world.run()
    (p,) = world.state.glob("export_*.json")
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    e = json.loads(p.read_text())
    assert e["jobs"][jid(2)]["rows"]["applications"][0]["applicant_email"] == OURS
    assert base64.b64decode(e["files"][cv(1)]) == b"synthetic 1"


def test_execute_removes_the_rows_and_files_and_nothing_else(world):
    world.run()
    assert world.go() == 0
    assert [world.n(t) for t in ("jobs", "applications", "application_accounts", "job_facets")] == [1, 1, 1, 1]
    assert [world.n(t) for t in ("employers", "accounts", "account_cvs", "audit_log", "job_counters")] == [5, 1, 1, 4, 4]
    assert world.keys() == {cv(50), "accounts/x/1.pdf"}
    n = len(world.log)
    assert world.go() == 0 and len(world.log) == n  # second run: nothing to do


def test_rows_without_a_foreign_key_go_only_with_the_flag(world):
    world.db.execute("INSERT INTO account_saved_jobs VALUES (?, ?)", [T.ACCOUNT, jid(1)])
    world.run("--include-orphans")
    assert world.go("3/3/3", "--include-orphans") == 0
    assert world.n("job_counters") == 1 and world.n("account_saved_jobs") == 0 and world.n("audit_log") == 4


def test_a_foreign_applicant_is_asked_about_and_holds_the_job(world, capsys):
    world.app(9, 1, "someone@else.example")
    assert world.run() == 0
    p = world.plan()
    assert set(p["ask"]) == {aid(9)} and jid(1) in p["held"] and listed(world) == {jid(2), jid(3)}
    out = capsys.readouterr().out
    assert f"ASK, do not delete {aid(9)}" in out and "someone" not in out
    assert world.go("2/2/2") == 0
    assert world.db.execute("SELECT count(*) FROM applications WHERE job_id = ?", [jid(1)]).fetchone()[0] == 2
    assert {cv(1), cv(9)} <= world.keys()


def test_the_owner_can_release_an_asked_application_by_its_id(world):
    world.app(9, 1, "someone@else.example")
    assert world.run("--include-application", aid(77)) == 1
    assert world.run("--include-application", aid(9)) == 0
    assert world.go("3/4/4") == 1 and world.writes() == []  # the option must be repeated
    assert world.go("3/4/4", "--include-application", aid(9)) == 0
    assert world.n("applications") == 1


@pytest.mark.parametrize("case,why", [
    ("live", "not closed"), ("import", "not made in the console"), ("recent", "changed too recently"),
    ("link", "linked to an imported job"), ("saved", "saved by another account"), ("shared", "used elsewhere"),
    ("other_app", "used elsewhere"), ("odd_key", "used elsewhere"), ("big", "too big")])
def test_held_jobs(world, case, why):
    x = world.db.execute
    if case in ("live", "import", "recent"):
        col, v = {"live": ("status", "live"), "import": ("source", "strategies"), "recent": ("updated_at", "2026-12-29T14:30:00Z")}[case]
        x(f"UPDATE jobs SET {col} = ? WHERE id = ?", [v, jid(1)])
    elif case == "link":
        x("INSERT INTO job_links VALUES (?)", [jid(1)])
    elif case == "saved":
        x("INSERT INTO account_saved_jobs VALUES ('acct:real', ?)", [jid(1)])
    elif case == "shared":
        x("INSERT INTO account_cvs VALUES ('acct:real', ?)", [cv(1)])
    elif case == "other_app":
        x("UPDATE applications SET cv_key = ? WHERE id = ?", [cv(1), aid(50)])
    elif case == "odd_key":
        x("UPDATE applications SET cv_key = 'accounts/x/1.pdf' WHERE id = ?", [aid(1)])
    else:
        world.r2[T.BUCKET, cv(1)]["size"] = 5_000_000
    assert world.run() == 0
    assert why in world.plan()["held"][jid(1)] and listed(world) == {jid(2), jid(3)}


def test_a_missing_file_is_counted_and_does_not_block(world, capsys):
    del world.r2[T.BUCKET, cv(1)]
    assert world.run() == 0 and "1 CV files are already absent" in capsys.readouterr().out
    assert world.go("3/3/2") == 0


@pytest.mark.parametrize("sql", ["CREATE TABLE new_thing (job_id TEXT)", "CREATE TABLE n2 (x TEXT REFERENCES applications (id))",
                                 "CREATE TRIGGER t AFTER DELETE ON jobs BEGIN DELETE FROM employers; END"])
def test_an_unknown_reference_or_trigger_stops(world, sql):
    world.db.execute(sql)
    assert world.run() == 1 and not (world.state / "list.json").exists()


def test_missing_company_or_account_stops(world):
    world.db.execute("DELETE FROM accounts")
    assert world.run() == 1


def test_execute_refusals(world):
    assert world.go() == 1  # no list yet
    world.run()
    assert world.run("--execute") == 1 and world.go("3/3/2") == 1
    assert world.go(busy=lambda: ["backup run 1"]) == 1 and world.go(live=False) == 1
    p = world.plan()
    p["items"][0]["job"] = jid(50)
    (world.state / "list.json").write_text(json.dumps(p))
    assert world.go() == 1 and world.writes() == []


@pytest.mark.parametrize("change", ["reopened", "new_application", "row_changed"])
def test_a_change_after_the_dry_run_stops_before_any_delete(world, change):
    world.run()
    if change == "reopened":
        world.db.execute("UPDATE jobs SET status = 'live', version = 3 WHERE id = ?", [jid(2)])
    elif change == "new_application":
        world.app(10, 2, key=False)
    else:
        world.db.execute("UPDATE applications SET source = 'apply', cv_key = NULL WHERE id = ?", [aid(1)])
    assert world.go() == 1 and world.writes() == []


@pytest.mark.parametrize("change", ["reopened", "new_application"])
def test_a_change_at_the_last_moment_undoes_the_whole_batch(world, change):
    world.run()

    def busy():
        busy.n += 1
        if busy.n == 2:  # after the checks, just before the first job's delete
            if change == "reopened":
                world.db.execute("UPDATE jobs SET status = 'live', version = 3")
            else:
                world.app(11, 1, "someone@else.example")
        return []

    busy.n = 0
    assert world.go(busy=busy) == 1
    assert world.n("jobs") == 4 and world.n("job_facets") == 4 and world.n("applications") == (5 if change == "new_application" else 4)
    assert len(world.keys()) >= 5


def test_429_is_waited_out(world):
    world.run()
    world.faults = [{"method": "POST", "match": "DELETE FROM", "answer": 429, "times": 2},
                    {"method": "DELETE", "match": "", "answer": 429, "times": 1}]
    assert world.go() == 0 and world.n("jobs") == 1


@pytest.mark.parametrize("fault", [
    {"method": "POST", "match": "DELETE FROM", "answer": 500, "times": 1, "skip": 1},
    {"method": "POST", "match": "DELETE FROM", "answer": ConnectionError("x"), "times": 1, "after": True},
    {"method": "DELETE", "match": "", "answer": 500, "times": 1, "skip": 1},
    {"method": "DELETE", "match": "", "answer": ConnectionError("x"), "times": 1, "after": True}])
def test_partial_failure_stops_and_the_next_run_finishes(world, fault):
    world.run()
    world.faults = [fault]
    assert world.go() == 1
    assert world.run() == 1  # no new dry run over a half-done list
    assert world.go() == 0
    assert world.n("jobs") == 1 and world.n("applications") == 1 and world.keys() == {cv(50), "accounts/x/1.pdf"}


def test_show_kept_only_counts(world, capsys):
    assert world.run("--show-kept") == 0
    assert "kept, account_id in account_cvs: 1" in capsys.readouterr().out and world.writes() == []
