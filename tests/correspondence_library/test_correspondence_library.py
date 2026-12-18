"""Offline tests for execution/crm_and_pm/correspondence_library.py (fixtures in a temp dir; no network, no spend)."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from execution.crm_and_pm import correspondence_library as cl  # noqa: E402
from execution.infrastructure import answer_map as am  # noqa: E402

CLIENT = {
    "message_id": "18c0a1b2c3d4e5f6",
    "thread_id": "t1",
    "date": "Mon, 23 Nov 2026 10:15:00 +0000",
    "from": "Keith Client <keith@client.example>",
    "to": "deb@prodcraft.fyi",
    "cc": "",
    "subject": "Switch date",
    "body": "Hi Deb,\n\nWe will switch the DNS on 3 December. There are 12 recruiters on the account.\n\nThanks,\nKeith\n",
}
OURS = {
    "message_id": "18c0a1b2c3d4e5f7",
    "thread_id": "t1",
    "date": "2026-11-24T09:00:00Z",
    "from": "Deb <deb@prodcraft.fyi>",
    "to": "keith@client.example",
    "subject": "Re: Switch date",
    "body": "Hi Keith,\n\nWe will send the login guide on 1 December.\n\nThanks,\nDeb\n\nOn Mon, 23 Nov 2026 Keith wrote:\n> There are 99 recruiters.\n",
}
FWD = {
    "message_id": "18c0a1b2c3d4e5f8",
    "thread_id": "t2",
    "date": "1795622400000",
    "from": "Diana Ops <diana@client.example>",
    "to": "deb@prodcraft.fyi",
    "subject": "Fwd: applications inbox",
    "body": "FYI below.\n\n---------- Forwarded message ---------\nFrom: Recruiter <rec@client.example>\n"
    "Date: Thu, Nov 19, 2026 at 3:04 PM\nSubject: inbox\nTo: Diana <diana@client.example>\n\n"
    "Applications should go to the shared inbox.\n",
}


def write_raw(path: Path, recs: list[dict]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    return path


@pytest.fixture
def lib(tmp_path):
    raw = write_raw(tmp_path / "raw.jsonl", [CLIENT, OURS, FWD])
    lib = tmp_path / "lib"
    cl.ingest(raw, lib)
    return lib


def files(lib: Path) -> list[Path]:
    return sorted((lib / "messages").glob("*.txt"))


def test_ingest_layout_and_thread(lib):
    fs = files(lib)
    assert len(fs) == 3
    assert fs[0].name == "2026-11-23_1015_keith_a1b2c3d4e5f6.txt"
    text = fs[0].read_text(encoding="utf-8")
    assert text.endswith(CLIENT["body"])
    assert f"Body-SHA256: {cl.sha256(CLIENT['body'])}" in text
    rows = [json.loads(ln) for ln in (lib / "index.jsonl").read_text().splitlines()]
    assert [r["date"][:10] for r in rows] == sorted(r["date"][:10] for r in rows)
    assert {
        "id",
        "thread",
        "date",
        "from",
        "to",
        "cc",
        "subject",
        "sha",
        "path",
        "original_from",
        "original_date",
    } <= set(rows[0])
    assert (lib / "INDEX.md").read_text().count("| [") == 3
    thread = am.load_thread(lib / "thread.json")  # answer_map accepts it
    authors = {m["id"]: m["author"] for m in thread["messages"]}
    assert (
        authors[OURS["message_id"]] == "us"
        and authors[CLIENT["message_id"]] == "Keith Client"
    )


def test_reingest_idempotent(lib, tmp_path):
    before = {p: p.stat().st_mtime_ns for p in lib.rglob("*") if p.is_file()}
    c = cl.ingest(tmp_path / "raw.jsonl", lib)
    assert c["new"] == 0 and c["unchanged"] == 3 and c["changed"] == 0
    after = {p: p.stat().st_mtime_ns for p in lib.rglob("*") if p.is_file()}
    assert before == after  # nothing rewritten


def test_sha_change_kept_and_flagged(lib, tmp_path, capsys):
    changed = dict(
        CLIENT, body=CLIENT["body"].replace("12 recruiters", "14 recruiters")
    )
    c = cl.ingest(write_raw(tmp_path / "raw2.jsonl", [changed]), lib)
    assert c["changed"] == 1
    assert "FLAG body changed" in capsys.readouterr().err
    fs = [p.name for p in files(lib)]
    assert (
        "2026-11-23_1015_keith_a1b2c3d4e5f6.txt" in fs
        and "2026-11-23_1015_keith_a1b2c3d4e5f6_v2.txt" in fs
    )
    row = cl.load_index(lib)[CLIENT["message_id"]]
    assert row["flag"] == "body_changed" and len(row["versions"]) == 2
    assert cl.ingest(tmp_path / "raw2.jsonl", lib)["changed"] == 0  # converges


def test_forwarded_original_date(lib):
    row = cl.load_index(lib)[FWD["message_id"]]
    assert row["original_date"].startswith("2026-11-19T15:04")
    assert "rec@client.example" in row["original_from"]


def test_verify_hit_miss_and_quote(lib, tmp_path):
    d = tmp_path / "d.txt"
    d.write_text(
        "Subject: x\n\nHi Keith,\n\nAs agreed, you told us the DNS switch is on 3 December. "
        "You asked for a weekly payroll export by 5 January. "
        'You said "applications should go to the shared inbox".\n',
        encoding="utf-8",
    )
    res = cl.verify(lib, d)
    v = [r["verdict"] for r in res["results"]]
    assert v == ["SUPPORTED", "NOT FOUND", "SUPPORTED"]
    assert res["results"][0]["evidence"]["id"] == CLIENT["message_id"]
    assert cl.main(["--lib", str(lib), "verify", "--draft", str(d)]) == 0


def test_quoted_history_not_evidence(lib, tmp_path):
    d = tmp_path / "d.txt"
    d.write_text("We said there are 99 recruiters.\n", encoding="utf-8")
    assert cl.verify(lib, d)["counts"]["SUPPORTED"] == 0


def test_contradiction_exits_1(lib, tmp_path):
    d = tmp_path / "d.txt"
    d.write_text(
        "You told us there are 15 recruiters on the account.\n", encoding="utf-8"
    )
    res = cl.verify(lib, d)
    assert res["results"][0]["verdict"] == "CONTRADICTED"
    assert cl.main(["--lib", str(lib), "verify", "--draft", str(d)]) == 1


def test_decision_append_supersede_and_basis_none(lib, tmp_path, capsys):
    r1 = cl.decision_add(lib, "assumption", "Switch is 3 Dec", "none", "claude", None)
    r2 = cl.decision_add(
        lib,
        "decision",
        "Switch is 3 Dec",
        f"msg:{CLIENT['message_id']}",
        "operator",
        r1["seq"],
    )
    r3 = cl.decision_add(
        lib, "assumption", "Login guide goes out by email", "none", "claude", None
    )
    assert (r1["seq"], r2["seq"], r3["seq"]) == ("D0001", "D0002", "D0003")
    lines = (lib / "decisions.jsonl").read_text().splitlines()
    assert len(lines) == 3 and json.loads(lines[0]) == r1  # first row untouched
    flagged = [f["seq"] for f in cl.decision_findings(lib)]
    assert flagged == ["D0003"]  # superseded D0001 no longer flagged
    with pytest.raises(cl.LibError):
        cl.decision_add(lib, "decision", "x", "hearsay", "claude", None)
    with pytest.raises(cl.LibError):
        cl.decision_add(lib, "decision", "x", "none", "claude", "D0099")
    d = tmp_path / "d.txt"
    d.write_text("Nothing to check here.\n", encoding="utf-8")
    capsys.readouterr()
    cl.main(["--lib", str(lib), "verify", "--draft", str(d)])
    assert "DECISION D0003" in capsys.readouterr().out


def test_empty_input_noop(tmp_path):
    raw = tmp_path / "empty.jsonl"
    raw.write_text("", encoding="utf-8")
    lib = tmp_path / "lib"
    c = cl.ingest(raw, lib)
    assert c["read"] == 0 and not lib.exists()


def test_missing_raw_is_loud(tmp_path):
    assert (
        cl.main(
            [
                "--lib",
                str(tmp_path / "lib"),
                "ingest",
                "--raw",
                str(tmp_path / "nope.jsonl"),
            ]
        )
        == 3
    )


def test_search_and_stats(lib):
    hits = cl.search(lib, "shared inbox", None, "2026-11-01", None)
    assert len(hits) == 1 and hits[0]["id"] == FWD["message_id"]
    assert cl.search(lib, "dns", "keith", None, "2026-11-22") == []
    s = cl.stats(lib)
    assert (
        s["messages"] == 3 and s["senders"] == 3 and s["first"].startswith("2026-11-23")
    )


def test_file_tag_collision_never_overwrites(tmp_path):
    a = dict(CLIENT, message_id="00ffa1b2c3d4e5f6")
    b = dict(CLIENT, message_id="11eea1b2c3d4e5f6", body="Different body.\n")
    lib = tmp_path / "lib"
    cl.ingest(write_raw(tmp_path / "r.jsonl", [a, b]), lib)
    fs = files(lib)
    assert len(fs) == 2
    assert {cl._file_mid(p) for p in fs} == {a["message_id"], b["message_id"]}
    assert cl.ingest(tmp_path / "r.jsonl", lib)["new"] == 0


@pytest.mark.parametrize(
    "raw,iso",
    [
        ("Thu, Nov 20, 2025 at 3:04 PM", "2025-11-20T15:04"),
        ("Fri 7 Nov 2025 at 10:30", "2025-11-07T10:30"),
        ("Fri, 7 Nov 2025 at 10:30", "2025-11-07T10:30"),
        ("20/11/2025 10:05 (UTC+00:00)", "2025-11-20T10:05"),
        ("Thursday, 20 November 2025 10:00", "2025-11-20T10:00"),
        ("Thursday 20 November 2025 10:00", "2025-11-20T10:00"),
        ("2026-11-23T10:15:00+00:00", "2026-11-23T10:15"),
    ],
)
def test_date_formats(raw, iso):
    assert cl.parse_date(raw).isoformat().startswith(iso)


def test_capture_supplied_original_fields_win(tmp_path):
    rec = dict(CLIENT, original_from="Orig <o@client.example>", original_date="Fri 7 Nov 2025 at 10:30")
    lib = tmp_path / "lib"
    cl.ingest(write_raw(tmp_path / "r.jsonl", [rec]), lib)
    row = cl.load_index(lib)[CLIENT["message_id"]]
    assert row["original_date"].startswith("2025-11-07T10:30") and "o@client.example" in row["original_from"]


def test_list_numbers_are_not_figures(lib, tmp_path):
    d = tmp_path / "d.txt"
    d.write_text("1. Recruiters on the account:\n15. Employers posting their own jobs.\n", encoding="utf-8")
    assert cl.verify(lib, d)["counts"]["CONTRADICTED"] == 0
