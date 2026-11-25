"""
description: Tests for execution/gtm_icp_filters/referral_ledger.py (append-only, idempotent, refuse rules).
inputs: none (fictional companies; ledgers in pytest tmp dirs)
outputs: pytest results
"""

import csv
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "referral_ledger", ROOT / "execution" / "gtm_icp_filters" / "referral_ledger.py"
)
led = importlib.util.module_from_spec(spec)
spec.loader.exec_module(led)


def make_pack(tmp_path):
    p = tmp_path / "pack.csv"
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["qualified", "company", "url"])
        w.writerow(["True", "Brightwell Ortho", "https://www.brightwell.example/home"])
        w.writerow(["True", "Quillfeather Diagnostics", "quillfeather.example"])
        w.writerow(["True", "Brightwell dup", "http://brightwell.example"])
        w.writerow(["False", "Rejected Co", "https://rejected.example"])
        w.writerow(["True", "No Site Co", ""])
    return p


def L(tmp_path, *args, today="2026-11-25"):
    return led.main(["--ledger", str(tmp_path / "ledger.csv"), "--today", today, *args])


def state(tmp_path):
    return led.fold(led.read_events(str(tmp_path / "ledger.csv")))


def lines(tmp_path):
    return (tmp_path / "ledger.csv").read_text(encoding="utf-8").splitlines()


def test_add_batch_filters_and_is_idempotent(tmp_path, capsys):
    pack = make_pack(tmp_path)
    assert L(tmp_path, "add-batch", "--pack", str(pack), "--batch-id", "B1") == 0
    assert "added=2" in capsys.readouterr().out
    s = state(tmp_path)
    assert set(s) == {"brightwell.example", "quillfeather.example"}
    n = len(lines(tmp_path))
    assert L(tmp_path, "add-batch", "--pack", str(pack), "--batch-id", "B1") == 0
    assert len(lines(tmp_path)) == n and "already=2" in capsys.readouterr().out


def test_mark_sent_refused_without_list_date(tmp_path, capsys):
    L(tmp_path, "add-batch", "--pack", str(make_pack(tmp_path)), "--batch-id", "B1")
    assert (
        L(
            tmp_path,
            "mark-sent",
            "--domain",
            "brightwell.example",
            "--date",
            "2026-11-25",
        )
        == 1
    )
    assert "no date_list_sent_to_partner" in capsys.readouterr().err
    assert state(tmp_path)["brightwell.example"]["send_dates"] == []


def test_mark_sent_refused_for_unknown_domain(tmp_path):
    assert (
        L(tmp_path, "mark-sent", "--domain", "ghost.example", "--date", "2026-11-25")
        == 1
    )


def test_listed_then_sent_and_coverage(tmp_path):
    L(tmp_path, "add-batch", "--pack", str(make_pack(tmp_path)), "--batch-id", "B1")
    assert (
        L(
            tmp_path,
            "mark-listed",
            "--batch-id",
            "B1",
            "--list-date",
            "2026-11-20",
            "--thread-ref",
            "msg-1",
        )
        == 0
    )
    s = state(tmp_path)["brightwell.example"]
    assert s["covered_until"] == "2027-11-20" and s["partner_thread_ref"] == "msg-1"
    assert (
        L(
            tmp_path,
            "mark-sent",
            "--domain",
            "https://www.brightwell.example",
            "--date",
            "2026-11-25",
        )
        == 0
    )
    n = len(lines(tmp_path))
    assert (
        L(
            tmp_path,
            "mark-sent",
            "--domain",
            "brightwell.example",
            "--date",
            "2026-11-25",
        )
        == 0
    )
    assert len(lines(tmp_path)) == n  # idempotent
    assert (
        L(
            tmp_path,
            "mark-sent",
            "--domain",
            "brightwell.example",
            "--date",
            "2026-11-19",
        )
        == 1
    )  # before list
    assert (
        L(
            tmp_path,
            "mark-sent",
            "--domain",
            "brightwell.example",
            "--date",
            "2027-11-21",
        )
        == 1
    )  # coverage over
    assert (
        L(
            tmp_path,
            "mark-sent",
            "--domain",
            "brightwell.example",
            "--date",
            "2026-12-02",
        )
        == 0
    )
    assert state(tmp_path)["brightwell.example"]["send_dates"] == [
        "2026-11-25",
        "2026-12-02",
    ]


def test_mark_listed_conflict_refused(tmp_path):
    L(
        tmp_path,
        "add-batch",
        "--pack",
        str(make_pack(tmp_path)),
        "--batch-id",
        "B1",
        "--list-date",
        "2026-11-20",
        "--thread-ref",
        "msg-1",
    )
    assert (
        L(
            tmp_path,
            "mark-listed",
            "--batch-id",
            "B1",
            "--list-date",
            "2026-11-20",
            "--thread-ref",
            "msg-1",
        )
        == 0
    )
    assert (
        L(
            tmp_path,
            "mark-listed",
            "--batch-id",
            "B1",
            "--list-date",
            "2026-11-22",
            "--thread-ref",
            "msg-2",
        )
        == 1
    )
    assert (
        state(tmp_path)["brightwell.example"]["date_list_sent_to_partner"]
        == "2026-11-20"
    )
    assert (
        L(
            tmp_path,
            "mark-listed",
            "--batch-id",
            "NOPE",
            "--list-date",
            "2026-11-22",
            "--thread-ref",
            "x",
        )
        == 2
    )


def test_list_date_needs_thread_ref(tmp_path):
    assert (
        L(
            tmp_path,
            "add-batch",
            "--pack",
            str(make_pack(tmp_path)),
            "--batch-id",
            "B1",
            "--list-date",
            "2026-11-20",
        )
        == 2
    )


def test_strike_blocks_send_and_add(tmp_path):
    pack = make_pack(tmp_path)
    L(
        tmp_path,
        "add-batch",
        "--pack",
        str(pack),
        "--batch-id",
        "B1",
        "--list-date",
        "2026-11-20",
        "--thread-ref",
        "m",
    )
    assert (
        L(
            tmp_path,
            "strike",
            "--domain",
            "quillfeather.example",
            "--reason",
            "existing client",
        )
        == 0
    )
    n = len(lines(tmp_path))
    assert (
        L(tmp_path, "strike", "--domain", "quillfeather.example", "--reason", "again")
        == 0
    )
    assert len(lines(tmp_path)) == n
    assert (
        L(
            tmp_path,
            "mark-sent",
            "--domain",
            "quillfeather.example",
            "--date",
            "2026-11-25",
        )
        == 1
    )
    assert (
        L(
            tmp_path,
            "add-batch",
            "--pack",
            str(pack),
            "--batch-id",
            "B2",
            today="2028-01-01",
        )
        == 0
    )
    assert (
        state(tmp_path)["quillfeather.example"]["batch_id"] == "B1"
    )  # struck stays out


def test_covered_elsewhere_then_lapsed(tmp_path, capsys):
    pack = make_pack(tmp_path)
    L(
        tmp_path,
        "add-batch",
        "--pack",
        str(pack),
        "--batch-id",
        "B1",
        "--list-date",
        "2026-11-20",
        "--thread-ref",
        "m",
    )
    L(tmp_path, "mark-sent", "--domain", "brightwell.example", "--date", "2026-11-25")
    capsys.readouterr()
    L(
        tmp_path,
        "add-batch",
        "--pack",
        str(pack),
        "--batch-id",
        "B2",
        today="2027-06-01",
    )
    assert "covered_elsewhere=2" in capsys.readouterr().out
    L(
        tmp_path,
        "add-batch",
        "--pack",
        str(pack),
        "--batch-id",
        "B2",
        today="2027-11-21",
    )
    s = state(tmp_path)["brightwell.example"]
    assert (
        s["batch_id"] == "B2"
        and s["date_list_sent_to_partner"] == ""
        and s["covered_until"] == ""
    )
    assert (
        L(
            tmp_path,
            "mark-sent",
            "--domain",
            "brightwell.example",
            "--date",
            "2027-11-22",
        )
        == 1
    )


def test_record_and_status(tmp_path, capsys):
    L(tmp_path, "add-batch", "--pack", str(make_pack(tmp_path)), "--batch-id", "B1")
    assert (
        L(
            tmp_path,
            "record",
            "--domain",
            "brightwell.example",
            "--field",
            "reply",
            "--value",
            "positive",
        )
        == 0
    )
    n = len(lines(tmp_path))
    L(
        tmp_path,
        "record",
        "--domain",
        "brightwell.example",
        "--field",
        "reply",
        "--value",
        "positive",
    )
    assert len(lines(tmp_path)) == n
    assert (
        L(
            tmp_path,
            "record",
            "--domain",
            "ghost.example",
            "--field",
            "call",
            "--value",
            "x",
        )
        == 2
    )
    capsys.readouterr()
    out = tmp_path / "status.csv"
    assert L(tmp_path, "status", "--csv", str(out)) == 0
    rows = {r["domain"]: r for r in csv.DictReader(out.open(encoding="utf-8"))}
    assert rows["brightwell.example"]["reply"] == "positive"


def test_append_only(tmp_path):
    L(tmp_path, "add-batch", "--pack", str(make_pack(tmp_path)), "--batch-id", "B1")
    before = lines(tmp_path)
    L(
        tmp_path,
        "mark-listed",
        "--batch-id",
        "B1",
        "--list-date",
        "2026-11-20",
        "--thread-ref",
        "m",
    )
    after = lines(tmp_path)
    assert after[: len(before)] == before and len(after) > len(before)


def test_header_mismatch_and_tracked_path_refused(tmp_path):
    (tmp_path / "ledger.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    assert L(tmp_path, "status") == 2
    assert led.main(["--ledger", str(ROOT / "execution" / "ledger.csv"), "status"]) == 2
    assert not (ROOT / "execution" / "ledger.csv").exists()


def test_leap_day_coverage():
    import datetime as dt

    assert led.plus_12_months(dt.date(2028, 2, 29)) == dt.date(2029, 2, 28)


def test_check_path_cross_drive_valueerror_is_outside(monkeypatch, tmp_path):
    """Review finding 4: commonpath raises ValueError across Windows drives; treat as outside the repo."""

    def boom(paths):
        raise ValueError("Paths don't have the same drive")

    monkeypatch.setattr(led.os.path, "commonpath", boom)
    p = str(tmp_path / "ledger.csv")
    assert led.check_path(p) == led.os.path.abspath(p)


def test_add_batch_list_date_conflict_refused(tmp_path, capsys):
    """Review finding 5: add-batch --list-date on members listed on a different date is a conflict (exit 1)."""
    pack = str(make_pack(tmp_path))
    base = ["add-batch", "--pack", pack, "--batch-id", "B1", "--thread-ref", "msg-1"]
    assert L(tmp_path, *base, "--list-date", "2026-11-20") == 0
    n = len(lines(tmp_path))
    capsys.readouterr()
    assert L(tmp_path, *base, "--list-date", "2026-11-20") == 0  # same date: no-op
    assert L(tmp_path, *base, "--list-date", "2026-11-22") == 1
    err = capsys.readouterr().err
    assert "already listed on 2026-11-20" in err
    assert len(lines(tmp_path)) == n
    assert (
        state(tmp_path)["brightwell.example"]["date_list_sent_to_partner"]
        == "2026-11-20"
    )


def test_stderr_reconfigured_for_narrow_codepage(tmp_path, monkeypatch):
    """Review finding 6: a non-cp1252 company name on stderr must not raise UnicodeEncodeError."""
    import io
    import sys

    p = tmp_path / "pack.csv"
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["qualified", "company", "url"])
        w.writerow(["True", "Zhōngshān 医疗 Co", ""])
    err = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
    out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stderr", err)
    monkeypatch.setattr(sys, "stdout", out)
    assert L(tmp_path, "add-batch", "--pack", str(p), "--batch-id", "B1") == 0
    err.flush()
    assert b"skip (no domain)" in err.buffer.getvalue()


def test_formula_cells_neutralised_and_round_trip(tmp_path):
    """Review finding 8: ledger/status cells starting with = + - @ are quote-prefixed on disk, restored on read."""
    p = tmp_path / "pack.csv"
    with p.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["qualified", "company", "url"])
        w.writerow(["True", "=HYPERLINK(1)", "https://formula.example"])
    L(tmp_path, "add-batch", "--pack", str(p), "--batch-id", "B1")
    L(tmp_path, "strike", "--domain", "formula.example", "--reason=-existing")
    raw = (tmp_path / "ledger.csv").read_text(encoding="utf-8")
    assert "'=HYPERLINK(1)" in raw and "'-existing" in raw
    assert state(tmp_path)["formula.example"]["company"] == "=HYPERLINK(1)"
    L(
        tmp_path,
        "record",
        "--domain",
        "formula.example",
        "--field",
        "outcome",
        "--value",
        "+won",
    )
    assert (
        L(
            tmp_path,
            "record",
            "--domain",
            "formula.example",
            "--field",
            "outcome",
            "--value",
            "+won",
        )
        == 0
    )
    out = tmp_path / "status.csv"
    L(tmp_path, "status", "--csv", str(out))
    st = next(iter(csv.DictReader(out.open(encoding="utf-8"))))
    assert st["company"] == "'=HYPERLINK(1)" and st["outcome"] == "'+won"
    events = led.read_events(str(tmp_path / "ledger.csv"))
    assert (
        sum(e["event"] == "outcome" for e in events) == 1
    )  # idempotent through the round trip
