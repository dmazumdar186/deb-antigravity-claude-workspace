"""Daily D1 backup (dry-run default, idempotent), restore drill (counts verified), 10-day acceptance checks."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import acceptance_check as A
import common as C
import d1_backup as BK
import d1_restore_drill as RD
import pytest


def make_dump(path: Path, extra_job: bool = False) -> dict[str, int]:
    """A D1-style SQL dump from the real schema with a few rows (the shape `wrangler d1 export` writes)."""
    con = sqlite3.connect(":memory:")
    con.executescript(BK.SCHEMA.read_text(encoding="utf-8"))
    now = "2026-12-01T00:00:00Z"
    con.execute(
        "INSERT INTO employers (id, site, source, name, name_norm, created_at, updated_at) VALUES ('e1','uk','console','Acme','acme',?,?)",
        (now, now),
    )
    for n in range(2 + extra_job):
        con.execute(
            "INSERT INTO jobs (id, site, source, employer_id, title, location, description, apply_mode, apply_email, status, created_by, created_at, updated_at) "
            "VALUES (?, 'uk', 'console', 'e1', 'Ecologist', 'Leeds', 'A role with enough words in it.', 'email', 'jobs@acme.example', 'live', 'staff@x', ?, ?)",
            (f"j{n}", now, now),
        )
    con.commit()
    path.write_text("\n".join(con.iterdump()), encoding="utf-8")
    return {
        # table names come from the repo schema (BK.tables()), never from input; in-memory test DB
        t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # nosemgrep
        for t in BK.tables()
    }


def test_tables_come_from_the_schema():
    assert {"jobs", "employers", "applications", "audit_log"} <= set(BK.tables())


def test_backup_dry_run_is_default_and_spends_nothing(tmp_path):
    calls = []
    r = BK.backup(
        tmp_path,
        "2026-12-04",
        "greenjobs",
        "greenjobs-backups",
        live=False,
        runner=lambda c: calls.append(c) or (0, ""),
    )
    assert r["status"] == "dry_run" and calls == [] and r["spend_usd"] == 0.0
    assert any(
        "r2 object put greenjobs-backups/d1/2026-12-04.sql" in c for c in r["commands"]
    )
    assert BK.main(["--state-dir", str(tmp_path), "--date", "2026-12-04"]) == 0


def test_backup_live_without_credentials_fails_loud(tmp_path, monkeypatch):
    for v in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"):  # independent of the machine's env
        monkeypatch.delenv(v, raising=False)
    r = BK.backup(
        tmp_path, "2026-12-04", "greenjobs", "b", live=True, runner=lambda c: (0, "")
    )
    assert r["status"] == "failed" and "CLOUDFLARE_API_TOKEN" in r["error"]


def tables_json(names) -> str:
    return "noise\n" + json.dumps([{"results": [{"name": n} for n in names], "success": True}])


PROD_ID = "80afd052-3b92-419e-8ad9-b5b3d8fc445b"
STAGING_ID = "d7358cab-85f3-45cd-b926-24b58f59c991"


def is_identity(cmd) -> bool:
    return cmd[4:6] == ["d1", "list"]


def d1_list(*rows) -> str:
    """`wrangler d1 list --json`: every database of the account."""
    return json.dumps([{"uuid": u, "name": n, "created_at": "2026-12-01T00:00:00Z"} for n, u in rows])


D1_LIST = d1_list(("greenjobs-staging", STAGING_ID), ("greenjobs", PROD_ID))


def answers_identity(run):
    """`run` behind the production identity check every live backup makes first (28 Dec)."""
    return lambda cmd: (0, D1_LIST) if is_identity(cmd) else run(cmd)


def is_table_list(cmd) -> bool:
    return "--command" in cmd and cmd[cmd.index("--command") + 1] == BK.LIST_TABLES_SQL


@pytest.mark.parametrize("output", ["", "wrangler noise, no json", "[not json", '[{"results": []}]'])
def test_backup_counts_exit_0_with_empty_or_unparseable_output_fails_loud(tmp_path, monkeypatch, output):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "y")
    calls = []

    def run(cmd):
        calls.append(cmd)
        if is_table_list(cmd):
            return 0, tables_json(BK.tables())
        return 0, output  # the counts query "succeeds" but prints nothing usable

    r = BK.backup(tmp_path, "2026-12-04", "greenjobs", "b", live=True, runner=answers_identity(run))
    assert r["status"] == "failed" and r["ok"] is False and "row counts" in r["error"]
    assert len(calls) == 2, "no export and no upload after a failed count"
    log = [json.loads(x) for x in (tmp_path / "backup_log.jsonl").read_text().splitlines()]
    assert log[-1]["ok"] is False and "row counts" in log[-1]["error"]


def fake_wrangler(src_dump: Path, counts: dict[str, int], uploads: list, live_tables=None, bodies=None):
    """Fake wrangler over a live database that has `live_tables` (default: the counted tables): the table list
    answers from it and a count of any table it lacks fails the way D1 does ("no such table")."""
    live = list(counts) if live_tables is None else list(live_tables)

    def run(cmd):
        if is_identity(cmd):
            return 0, D1_LIST
        if cmd[4:6] == ["d1", "export"]:
            Path(cmd[cmd.index("--output") + 1]).write_text(src_dump.read_text())
            return 0, ""
        if is_table_list(cmd):
            return 0, tables_json(live)
        if cmd[4:6] == ["d1", "execute"]:
            sql = cmd[cmd.index("--command") + 1]
            asked = re.findall(r"FROM (\w+)", sql)
            gone = [t for t in asked if t not in live]
            if gone:
                return 1, f"no such table: {gone[0]}: SQLITE_ERROR"
            return 0, "wrangler noise\n" + json.dumps(
                [{"results": [{"t": t, "n": counts.get(t, 0)} for t in asked], "success": True}]
            )
        if cmd[4:7] == ["r2", "object", "put"]:
            uploads.append(cmd[7])
            if bodies is not None:
                bodies.append(Path(cmd[cmd.index("--file") + 1]).read_bytes())
            return 0, ""
        return 1, "unexpected"

    return run


def test_backup_live_records_counts_once_per_day(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    dump = tmp_path / "src.sql"
    counts = make_dump(dump)
    uploads = []
    r1 = BK.backup(
        tmp_path,
        "2026-12-04",
        "greenjobs",
        "b",
        True,
        fake_wrangler(dump, counts, uploads),
    )
    r2 = BK.backup(
        tmp_path,
        "2026-12-04",
        "greenjobs",
        "b",
        True,
        fake_wrangler(dump, counts, uploads),
    )
    assert (
        r1["status"] == "ok" and r1["counts"]["jobs"] == 2 and len(r1["sha256"]) == 64
    )
    assert r2["status"] == "skipped" and uploads == ["b/d1/2026-12-04.sql.gz"]
    assert len(C.read_jsonl(tmp_path / "cost_ledger.jsonl")) == 1


LIVE_EXTRA = ["employer_accounts", "job_facets"]  # migration-created tables prod has and schema.sql does not


def live_tables_without_auto_closures():
    """Prod on 14 Dec: every schema table except job_auto_closures, plus migration tables and D1/SQLite internals."""
    return [t for t in BK.tables() if t != "job_auto_closures"] + LIVE_EXTRA + ["_cf_KV", "sqlite_sequence",
                                                                                "d1_migrations"]


def test_backup_counts_the_tables_that_exist_live_not_the_schema_list(tmp_path, monkeypatch):
    """2-13 Dec: schema.sql had job_auto_closures, prod did not; the count query failed and no backup was taken."""
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    assert "job_auto_closures" in BK.tables(), "precondition: the schema defines the table prod lacks"
    dump = tmp_path / "src.sql"
    counts = make_dump(dump)
    uploads = []
    run = fake_wrangler(dump, counts, uploads, live_tables=live_tables_without_auto_closures())
    r = BK.backup(tmp_path, "2026-12-14", "greenjobs", "b", True, run)
    assert r["status"] == "ok", r.get("error")
    assert "job_auto_closures" not in r["counts"] and set(LIVE_EXTRA) <= set(r["counts"])
    assert not {"_cf_KV", "sqlite_sequence", "d1_migrations"} & set(r["counts"])
    assert r["schema_tables_absent"] == ["job_auto_closures"] and r["counts"]["jobs"] == 2
    assert uploads == ["b/d1/2026-12-14.sql.gz"]


@pytest.mark.parametrize(
    "output",
    ["", "no json", "[broken", '[{"results": []}]', tables_json(["_cf_KV", "sqlite_sequence"]),
     tables_json(["jobs", "unrelated"])],  # last: < 50% of the schema's tables -> wrong database
)
def test_backup_table_list_empty_unparseable_or_below_floor_fails_loud(tmp_path, monkeypatch, output):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    calls = []
    r = BK.backup(tmp_path, "2026-12-14", "greenjobs", "b", True, answers_identity(lambda c: calls.append(c) or (0, output)))
    assert r["status"] == "failed" and "table list" in r["error"] and len(calls) == 1


def test_backup_uploads_a_gzip_whose_sha256_and_bytes_are_recorded(tmp_path, monkeypatch):
    """A 1.87 GB raw export is over wrangler's 300 MiB r2 object put limit: the upload is the gzipped dump."""
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    dump = tmp_path / "src.sql"
    counts = make_dump(dump)
    uploads, bodies = [], []
    r = BK.backup(tmp_path, "2026-12-14", "greenjobs", "b", True, fake_wrangler(dump, counts, uploads, bodies=bodies))
    assert r["status"] == "ok" and r["key"] == "d1/2026-12-14.sql.gz" and len(bodies) == 1
    body = bodies[0]
    assert gzip.decompress(body) == dump.read_bytes()
    assert r["bytes"] == len(body) and r["raw_bytes"] == dump.stat().st_size
    assert r["sha256"] == hashlib.sha256(body).hexdigest() and r["compression"] == "gzip"


# 16 Dec: the over-limit, near-limit and annotation tests moved to test_backup_parts.py with the split upload
# (from 85% of the put limit the dump is uploaded as parts; the alert is the split capacity's margin).


def test_size_warning_bounds():
    lim = BK.R2_PUT_MAX_BYTES
    assert BK.size_warning(int(lim * 0.84)) is None and BK.size_warning(lim + 1) is None
    assert BK.size_warning(288_266_373)["percent"] == 91.6  # the 14 Dec live .gz
    assert BK.size_warning(lim)["percent"] == 100.0


def test_live_table_count_ceiling_fails_loud_with_evidence(tmp_path, monkeypatch):
    schema = BK.tables()
    at_ceiling = schema + [f"extra_{i:03d}" for i in range((BK.SCHEMA_CEILING - 1) * len(schema))]
    live, absent = BK.parse_live_tables(tables_json(at_ceiling), schema)
    assert len(live) == BK.SCHEMA_CEILING * len(schema) and absent == []
    with pytest.raises(BK.CountsError, match=r"over 3x .*ceiling .*extra_000"):
        BK.parse_live_tables(tables_json(at_ceiling + ["extra_zzz"]), schema)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    calls = []
    out = tables_json(at_ceiling + ["extra_zzz"])
    r = BK.backup(tmp_path, "2026-12-14", "greenjobs", "b", True, answers_identity(lambda c: calls.append(c) or (0, out)))
    assert r["status"] == "failed" and "table list" in r["error"] and str(len(at_ceiling) + 1) in r["error"]
    assert len(calls) == 1, "no counts, no export, no upload above the ceiling"


@pytest.mark.parametrize("stage", ["gzip", "unlink"])
def test_backup_gzip_or_cleanup_oserror_logs_a_scrubbed_failure_row_and_exits_1(tmp_path, monkeypatch, stage):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    dump = tmp_path / "src.sql"
    counts = make_dump(dump)
    uploads = []
    msg = "No space left on device: '/tmp/gj_run_x/jane.doe@example.com.sql'"
    if stage == "gzip":
        def boom(src, dst):
            raise OSError(28, msg)
        monkeypatch.setattr(BK, "gzip_file", boom)
    else:
        real_unlink = Path.unlink

        def boom(self, *a, **k):
            if self.suffix == ".sql" and self.parent.name.startswith("gj_run_"):
                raise PermissionError(13, msg)
            return real_unlink(self, *a, **k)
        monkeypatch.setattr(Path, "unlink", boom)
    real_backup = BK.backup
    monkeypatch.setattr(BK, "backup", lambda *a, **k: real_backup(*a, runner=fake_wrangler(dump, counts, uploads), **k))
    assert BK.main(["--live", "--state-dir", str(tmp_path), "--date", "2026-12-14"]) == 1
    row = C.read_jsonl(tmp_path / "backup_log.jsonl")[-1]
    assert row["ok"] is False and row["mode"] == "live" and "gzip/cleanup" in row["error"]
    assert ("OSError" if stage == "gzip" else "PermissionError") in row["error"]
    assert "jane.doe@example.com" not in row["error"] and uploads == []
    assert not (tmp_path / "cost_ledger.jsonl").exists()


def test_backup_skips_a_day_with_a_good_legacy_uncompressed_backup(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    C.append_jsonl(tmp_path / "backup_log.jsonl", {"at": "2026-12-01T03:00:00Z", "mode": "live", "key": "d1/2026-12-01.sql", "ok": True})
    calls = []
    r = BK.backup(tmp_path, "2026-12-01", "greenjobs", "b", True, lambda c: calls.append(c) or (0, ""))
    assert r["status"] == "skipped" and calls == []


def test_restore_drill_reads_a_gzipped_dump_and_counts_the_recorded_tables(tmp_path):
    dump = tmp_path / "d.sql"
    counts = make_dump(dump)
    gz = tmp_path / "d.sql.gz"
    gz.write_bytes(gzip.compress(dump.read_bytes()))
    recorded = {t: n for t, n in counts.items() if t != "job_auto_closures"}
    ok = RD.drill(tmp_path, "b", False, sqlite_dump=gz, recorded=recorded)
    assert ok["ok"] is True and "job_auto_closures" not in ok["detail"]
    assert sorted(p.name for p in tmp_path.iterdir() if p.name.startswith("d.sql")) == ["d.sql", "d.sql.gz"]


def test_restore_drill_passes_on_a_good_dump_and_fails_on_a_short_one(tmp_path):
    dump = tmp_path / "d.sql"
    counts = make_dump(dump)
    ok = RD.drill(tmp_path, "b", False, sqlite_dump=dump, recorded=counts)
    assert ok["ok"] is True
    bad = RD.drill(
        tmp_path,
        "b",
        False,
        sqlite_dump=dump,
        recorded={**counts, "jobs": counts["jobs"] + 5},
    )
    assert bad["ok"] is False and "jobs" in bad["detail"]
    assert RD.drill(tmp_path, "b", False, sqlite_dump=dump, recorded={})["ok"] is False


def test_restore_drill_live_restores_into_scratch_and_deletes_only_scratch(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    dump = tmp_path / "src.sql"
    counts = make_dump(dump)
    bodies = []
    BK.backup(
        tmp_path, "2026-12-04", "greenjobs", "b", True, fake_wrangler(dump, counts, [], bodies=bodies)
    )
    seen = []

    def run(cmd):
        seen.append(cmd)
        if cmd[4:7] == ["r2", "object", "get"]:  # the uploaded bytes: the drill checks the recorded sha256
            Path(cmd[cmd.index("--file") + 1]).write_bytes(bodies[0])
            return 0, ""
        if "--command" in cmd:
            return 0, json.dumps(
                [{"results": [{"t": t, "n": n} for t, n in counts.items()]}]
            )
        return 0, ""

    row = RD.drill(tmp_path, "b", True, runner=run)
    assert row["ok"] is True and row["mode"] == "live"
    deletes = [c for c in seen if c[4:6] == ["d1", "delete"]]
    assert len(deletes) == 1 and deletes[0][6].startswith("greenjobs-drill-")
    assert not any(c[4:6] == ["d1", "delete"] and c[6] == "greenjobs" for c in seen)


def test_restore_drill_live_gunzips_the_backup_and_counts_recorded_live_tables(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    dump = tmp_path / "src.sql"
    counts = make_dump(dump)
    bodies = []
    live = live_tables_without_auto_closures()
    b = BK.backup(tmp_path, "2026-12-14", "greenjobs", "b", True, fake_wrangler(dump, counts, [], live, bodies))
    assert b["status"] == "ok"
    seen, executed = [], []

    def run(cmd):
        seen.append(cmd)
        if cmd[4:7] == ["r2", "object", "get"]:
            Path(cmd[cmd.index("--file") + 1]).write_bytes(bodies[0])
            return 0, ""
        if cmd[:3] == [sys.executable, "-m", "gzip"]:  # really run the decompress step
            p = subprocess.run(cmd, capture_output=True, text=True, check=False)
            return p.returncode, p.stderr
        if cmd[4:6] == ["d1", "execute"] and "--file" in cmd:
            executed.append(Path(cmd[cmd.index("--file") + 1]).name)
            return 0, ""
        if "--command" in cmd:
            sql = cmd[cmd.index("--command") + 1]
            return 0, json.dumps([{"results": [{"t": t, "n": b["counts"][t]} for t in b["counts"] if f"FROM {t}" in sql]}])
        if cmd[1:2] and str(cmd[1]).endswith("d1_dump_order.py"):
            Path(cmd[cmd.index("--out") + 1]).write_text(Path(cmd[cmd.index("--in") + 1]).read_text())
            return 0, ""
        return 0, ""

    row = RD.drill(tmp_path, "b", True, runner=run)
    assert row["ok"] is True, row["detail"]
    assert any(c[4:7] == ["r2", "object", "get"] and c[7] == "b/d1/2026-12-14.sql.gz" for c in seen)
    assert executed == ["restore.ordered.sql"]
    count_sql = next(c for c in seen if "--command" in c)[-1]
    assert "job_auto_closures" not in count_sql and "FROM job_facets" in count_sql
    assert sum(c[4:6] == ["d1", "delete"] for c in seen) == 1


def test_acceptance_window_is_ten_working_days_from_3_dec():
    w = A.window("2026-12-03", 10)
    assert (
        w[0] == "2026-12-03"
        and w[-1] == "2026-12-16"
        and "2026-12-05" not in w
        and len(w) == 10
    )


def test_acceptance_outside_window_is_a_no_op(tmp_path):
    assert A.run("2026-11-30", A.LIST, tmp_path, tmp_path, tmp_path / "e.json") is None
    assert not (tmp_path / "acceptance_history.json").exists()


def test_acceptance_grades_from_evidence_only_and_keeps_dated_history(tmp_path):
    status_dir = tmp_path / "status"
    status_dir.mkdir()
    day = "2026-12-04"
    (status_dir / "status.json").write_text(
        json.dumps(
            {
                "generated_at": day + "T06:00:00Z",
                "metrics": [
                    {"id": "M2", "grade": "PASS", "display": "99.5%"},
                    {"id": "M10", "grade": "FAIL", "display": "90%"},
                    {"id": "M4", "grade": "UNMEASURED", "display": "not measured"},
                    {"id": "B1", "grade": "PASS", "display": "5 h"},
                ],
            }
        )
    )
    for s, n in (("ie", 4), ("uk", 0)):
        (status_dir / f"measures_{s}.json").write_text(
            json.dumps({"as_of": day + "T06:00:00Z", "measures": {"live_jobs": n}})
        )
    ev = tmp_path / "ev.json"
    ev.write_text(
        json.dumps(
            {
                "A3": {day: {"ok": True, "note": "job 1 posted, edited, closed"}},
                "A5": {day: {"ok": True, "note": ""}},
                "A6": {"2026-12-03": {"ok": True, "note": "alert received"}},
            }
        )
    )
    e = A.run(day, A.LIST, tmp_path, status_dir, ev)
    g = {k: v["grade"] for k, v in e["items"].items()}
    assert (
        g["A3"] == "PASS" and g["A5"] == "UNMEASURED" and g["A6"] == "UNMEASURED"
    )  # no note / wrong day: not PASS
    assert g["A8"] == "PASS" and g["A9"] == "FAIL"
    assert "A10" not in g and "A11" not in g  # maintenance checks, not section 02
    assert g["A2-ie"] == "PASS" and g["A2-uk"] == "FAIL" and g["A1"] == "UNMEASURED"
    assert e["verdict"] == "FAIL" and e["day"] == 2
    A.run(
        day, A.LIST, tmp_path, status_dir, ev
    )  # same day again: replaced, not duplicated
    A.run("2026-12-07", A.LIST, tmp_path, status_dir, ev)
    hist = C.read_json(tmp_path / "acceptance_history.json")
    assert list(hist) == ["2026-12-04", "2026-12-07"]
    assert all(
        v["grade"] == "UNMEASURED"
        for k, v in hist["2026-12-07"]["items"].items()
        if k not in ()
    )  # stale status: nothing graded


def test_acceptance_list_matches_proposal_section_02_item_by_item():
    spec = json.loads(A.LIST.read_text())
    keys = set(range(1, 10)) | {"what_moves"}  # the 9 numbered switch-over items and "What moves"
    covered = {it["section02"] for it in spec["items"]}
    labels = {int(k) if k.isdigit() else k for k in spec["section02_items"]}
    assert covered == keys == labels  # every deliverable has a check
    assert all(it.get("section02") in keys for it in spec["items"])  # every check has a deliverable
    assert all(it["source"].startswith("Proposal and Agreement, section 02") for it in spec["items"])
    text = json.dumps(spec)
    assert "Services Agreement" not in text and "Schedule 1" not in text and "schedule1" not in text
    assert len({it["id"] for it in spec["items"]}) == len(spec["items"])


NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


def _alert_ev(alive_h_ago=2.0, forced=True, alive_note="daily alive line seen in Telegram"):
    ev = {"alive_alert": {"at": (NOW - timedelta(hours=alive_h_ago)).isoformat(), "note": alive_note}}
    if forced:
        ev["forced_failure_alert"] = {"at": "2026-11-26T18:41:00+00:00", "note": "Telegram alert seen after wrong-baseline run"}
    return {"PRE-MON": ev}


def test_pre_mon_tests_the_alert_channel_not_alert_email(tmp_path):
    (pre,) = json.loads(A.LIST.read_text())["preconditions"]
    assert pre["check"]["type"] == "alert_channel" and "OPS_ALERT_EMAIL" in pre["check"]["forbid_nonempty"]
    # the shipped wrangler.toml (approved alert address only) passes with alert evidence
    assert A.grade_precondition(pre, evidence=_alert_ev(), now=NOW)["grade"] == "PASS"
    assert A.grade_precondition(pre, evidence=_alert_ev(25.9), now=NOW)["grade"] == "PASS"
    g = A.grade_precondition(pre, evidence={}, now=NOW)
    assert g["grade"] == "FAIL" and "forced_failure_alert" in g["why"] and "alive_alert" in g["why"]
    g = A.grade_precondition(pre, evidence=_alert_ev(27), now=NOW)
    assert g["grade"] == "FAIL" and "27.0 h old" in g["why"]
    g = A.grade_precondition(pre, evidence=_alert_ev(-1), now=NOW)
    assert g["grade"] == "FAIL" and "future" in g["why"]
    assert "forced_failure_alert" in A.grade_precondition(pre, evidence=_alert_ev(forced=False), now=NOW)["why"]
    assert A.grade_precondition(pre, evidence=_alert_ev(alive_note=" "), now=NOW)["grade"] == "FAIL"
    assert A.grade_precondition(pre, evidence={"PRE-MON": "yes"}, now=NOW)["grade"] == "FAIL"


def test_pre_mon_fails_when_code_would_send_alert_email(tmp_path):
    (pre,) = json.loads(A.LIST.read_text())["preconditions"]
    f = tmp_path / "wrangler.toml"
    f.write_text('[env.production.vars]\nUPTIME_ENABLED = "1"\nOPS_ALERT_EMAIL = "ops@greenjobs.ie"\n', encoding="utf-8")
    g = A.grade_precondition(pre, f, _alert_ev(), NOW)
    assert g["grade"] == "FAIL" and "OPS_ALERT_EMAIL" in g["why"]
    bad = tmp_path / "bad.toml"
    bad.write_text("[env.production.vars\n", encoding="utf-8")
    assert A.grade_precondition(pre, bad, _alert_ev(), NOW)["grade"] == "FAIL"


def test_acceptance_day_fails_without_alert_evidence(tmp_path):
    spec = json.loads(A.LIST.read_text())
    entry = A.run(spec["start"], A.LIST, tmp_path, tmp_path, tmp_path / "ev.json", force=True, now=NOW)
    assert entry["verdict"] == "FAIL" and entry["preconditions"]["PRE-MON"]["grade"] == "FAIL"
    ev = tmp_path / "ev2.json"
    ev.write_text(json.dumps(_alert_ev()), encoding="utf-8")
    entry = A.run(spec["start"], A.LIST, tmp_path, tmp_path, ev, force=True, now=NOW)
    assert entry["preconditions"]["PRE-MON"]["grade"] == "PASS"


def test_count_sql_stays_under_the_d1_compound_limit_and_counts_every_table():
    """28 Nov: the first live backup failed: D1 refused one 35-term UNION ALL ("too many terms in compound SELECT")."""
    root = Path(__file__).resolve().parents[3] / "deliverables" / "greenjobs_migration_2026-11-06" / "build" / "d1"
    con = sqlite3.connect(":memory:")
    con.executescript((root / "schema.sql").read_text(encoding="utf-8"))
    for m in sorted((root / "migrations").glob("*.sql")):
        con.executescript(m.read_text(encoding="utf-8"))
    names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    sql = BK.count_sql(names)
    stmts = [s for s in sql.split("; ") if s]
    assert all(s.count("UNION ALL") < BK.COUNT_TERMS_PER_SELECT for s in stmts)
    got = {}
    for s in stmts:
        got.update({t: n for t, n in con.execute(s)})
    assert set(got) == set(names) and all(v == 0 for v in got.values())
    blocks = json.dumps([{"results": [{"t": t, "n": n} for t, n in con.execute(s)]} for s in stmts])
    assert BK.parse_counts(blocks) == got


def _fake_d1(dump_gz: bytes, tamper: bool = False):
    """A runner whose 'remote D1' is a real SQLite database; d1_dump_order and gzip really run."""
    remote = sqlite3.connect(":memory:")
    seen: list[list[str]] = []

    def run(cmd):
        seen.append(cmd)
        if cmd[4:7] == ["r2", "object", "get"]:
            Path(cmd[cmd.index("--file") + 1]).write_bytes(dump_gz)
            return 0, ""
        if cmd[:3] == [sys.executable, "-m", "gzip"] or (cmd[1:2] and str(cmd[1]).endswith("d1_dump_order.py")):
            p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
            return p.returncode, p.stdout + p.stderr
        if cmd[4:6] == ["d1", "execute"] and "--file" in cmd:
            remote.executescript(Path(cmd[cmd.index("--file") + 1]).read_text(encoding="utf-8"))
            if tamper:
                remote.execute("UPDATE jobs SET title = 'Changed' WHERE rowid = (SELECT max(rowid) FROM jobs)")
            return 0, ""
        if "--command" in cmd:
            blocks = []
            for stmt in (s for s in cmd[cmd.index("--command") + 1].split(";") if s.strip()):
                cur = remote.execute(stmt)
                cols = [d[0] for d in cur.description or []]
                rows = [{c: (list(v) if isinstance(v, bytes) else v) for c, v in zip(cols, r)} for r in cur]
                blocks.append({"results": rows, "success": True})
            return 0, "☕ wrangler banner\n" + json.dumps(blocks)
        return 0, ""

    return run, seen


def test_restore_drill_key_verify_matches_schema_integrity_counts_and_rows(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    dump = tmp_path / "src.sql"
    make_dump(dump)
    run, seen = _fake_d1(gzip.compress(dump.read_bytes()))
    row = RD.drill(tmp_path, "b", True, runner=run, key="d1/2026-12-14.sql.gz")
    assert row["ok"] is True, row["detail"]
    v = row["verify"]
    assert v["quick_check"] == ["ok"] and v["fk_violations"] == 0 and v["rows"] == v["dump_rows"] == 3
    assert v["tables"] >= 41 and v["samples_matched"].split("/")[0] == v["samples_matched"].split("/")[1]
    assert "Ecologist" not in json.dumps(row) and "Acme" not in json.dumps(row)  # hashes and counts only
    create = next(c for c in seen if c[4:6] == ["d1", "create"])
    assert create[6].startswith("greenjobs-drill-") and create[7:] == ["--jurisdiction", "eu"]
    deletes = [c for c in seen if c[4:6] == ["d1", "delete"]]
    assert len(deletes) == 1 and deletes[0][6].startswith("greenjobs-drill-")
    assert not any(c[4:6] == ["d1", "execute"] and c[6] == "greenjobs" for c in seen)


def test_restore_drill_verify_fails_on_a_changed_row_and_still_deletes_scratch(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    dump = tmp_path / "src.sql"
    make_dump(dump)
    run, seen = _fake_d1(gzip.compress(dump.read_bytes()), tamper=True)
    row = RD.drill(tmp_path, "b", True, runner=run, key="d1/2026-12-14.sql.gz")
    assert row["ok"] is False and "jobs: first/last row differs from the dump" in row["detail"]
    assert sum(c[4:6] == ["d1", "delete"] for c in seen) == 1


def test_restore_drill_rejects_a_key_outside_the_backup_layout(tmp_path):
    with pytest.raises(ValueError):
        RD.drill(tmp_path, "b", False, key="../greenjobs.sql")


# ---- production identity (28 Dec, RCA A9): never back up a database that only shares the name ------------------


@pytest.mark.parametrize("answer, needle", [
    ((0, d1_list(("greenjobs", STAGING_ID))), STAGING_ID),  # the name resolves to another database
    ((0, d1_list(("greenjobs-staging", STAGING_ID))), "0 databases"),  # the token sees another account
    ((0, d1_list(("greenjobs", PROD_ID), ("greenjobs", STAGING_ID))), "2 databases"),
    ((0, "[]"), "0 databases"),
    ((0, ""), "unreadable"),
    ((0, "wrangler noise, no json"), "unreadable"),
    ((0, '{"uuid": "x"}'), "unreadable"),
    ((0, '[1, "greenjobs", null]'), "0 databases"),
    ((1, "Authentication error [code: 10000]"), "10000"),
])
def test_live_backup_stops_unless_wrangler_reports_the_configured_production_id(tmp_path, monkeypatch, answer, needle):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    dump = tmp_path / "src.sql"
    counts = make_dump(dump)
    uploads, calls = [], []
    inner = fake_wrangler(dump, counts, uploads)

    def run(cmd):
        calls.append(cmd)
        return answer if is_identity(cmd) else inner(cmd)

    r = BK.backup(tmp_path, "2026-12-28", "greenjobs", "b", True, run)
    assert r["status"] == "failed" and r["ok"] is False and needle in r["error"], r
    assert len(calls) == 1 and uploads == [], "nothing is read, exported or uploaded"
    row = C.read_jsonl(tmp_path / "backup_log.jsonl")[-1]
    assert row["ok"] is False and "production database id" in row["error"]


def test_live_backup_addresses_production_through_its_config_and_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    dump = tmp_path / "src.sql"
    counts = make_dump(dump)
    uploads, calls = [], []
    inner = fake_wrangler(dump, counts, uploads)
    r = BK.backup(tmp_path, "2026-12-28", "greenjobs", "b", True, lambda c: calls.append(c) or inner(c))
    assert r["status"] == "ok" and uploads == ["b/d1/2026-12-28.sql.gz"]
    d1 = [c for c in calls if c[4:6] in (["d1", "execute"], ["d1", "export"])]
    assert len(d1) == 3 and is_identity(calls[0])
    for c in d1:
        assert c[c.index("--env") + 1] == "production" and "--remote" in c
        cfg = c[c.index("--config") + 1]
        assert cfg.endswith("platform_worker/wrangler.toml") and Path(cfg).is_file(), "found from any folder"
    assert all("--env" not in c for c in calls if c[4:6] == ["r2", "object"]), "the upload is unchanged"


def test_the_backup_pin_is_the_release_pin_and_a_missing_pin_fails(tmp_path, monkeypatch):
    env = json.loads(BK.ENVIRONMENTS.read_text(encoding="utf-8"))["envs"]["production"]
    assert (env["d1"], env["d1_id"]) == ("greenjobs", PROD_ID)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    p = tmp_path / "environments.json"
    p.write_text(json.dumps({"envs": {"production": {k: v for k, v in env.items() if k != "d1_id"}}}), encoding="utf-8")
    monkeypatch.setattr(BK, "ENVIRONMENTS", p)
    calls = []
    r = BK.backup(tmp_path, "2026-12-28", "greenjobs", "b", True, lambda c: calls.append(c) or (0, D1_LIST))
    assert r["status"] == "failed" and "production database id" in r["error"] and calls == []


def test_live_backup_of_another_database_is_refused(tmp_path, monkeypatch):
    """greenjobs-staging is the name of two databases, and a non-production dump would sit under production's key."""
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    calls = []
    r = BK.backup(tmp_path, "2026-12-28", "greenjobs-staging", "b", True, lambda c: calls.append(c) or (0, D1_LIST))
    assert r["status"] == "failed" and "production database id" in r["error"] and calls == []
