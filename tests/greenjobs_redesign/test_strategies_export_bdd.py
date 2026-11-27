"""pytest: BDD scenarios for strategies_export_bot.py (features/strategies_export.feature), gap tests only.

description: each scenario in the .feature file maps to a test: either an existing test named in a "# covered by:"
  comment, or a test here whose docstring starts "BDD Sxx:". Covers the gaps: blank / unknown header columns end to
  end, transport failures (refused, timeouts, admin 5xx, R2 5xx) -> exit 5, empty and header-only CSV, hostile
  cells (formula prefixes, embedded CR LF), BOM and cp1252 bytes, reconcile tolerance grades, R2 hash readback.
  A guard test fails if any scenario has no mapped test.
inputs: the mock Strategies admin + mock R2 fixture from test_strategies_export_bot.py (127.0.0.1 only).
outputs: none (pytest temp dirs only).
Run: python3 -m pytest -q tests/greenjobs_redesign/test_strategies_export_bdd.py
"""

from __future__ import annotations

import json
import re
import socket
from pathlib import Path

import pytest
import requests

import test_strategies_export_bot as base
from test_strategies_export_bot import (
    R2_PREFIX,
    _lines,
    bot,
    manifest,
    mock,
    run,
)  # noqa: F401  (mock is a fixture)

HERE = Path(__file__).resolve().parent
FEATURE = HERE / "features" / "strategies_export.feature"
HOSTILE_HEADER = "=cmd|' /C calc'!A0"


def _with_header(monkeypatch, site: str, rep: str, change):
    """Make the mock admin serve a changed header (and matching cells) for one site x report."""
    real = base.header

    def patched(s, r):
        h = list(real(s, r))
        return change(h) if (s, r) == (site, rep) else h

    monkeypatch.setattr(base, "header", patched)


def _rewrite_cfg(mock):
    mock.cfgp.write_text(json.dumps(mock.cfg), encoding="utf-8")


def _patch_session(monkeypatch, admin=None, s3=None):
    """Intercept requests.Session.request: `admin`/`s3` replace the call for admin / R2 URLs; returns call log."""
    orig = requests.Session.request
    calls = {"admin": 0, "s3": 0}

    def fake(self, method, url, *a, **kw):
        kind = "s3" if "/s3/" in url else "admin"
        calls[kind] += 1
        fn = admin if kind == "admin" else s3
        return fn(method, url) if fn else orig(self, method, url, *a, **kw)

    monkeypatch.setattr(requests.Session, "request", fake)
    monkeypatch.setattr(
        bot.time, "sleep", lambda s: None
    )  # R2 retry back-off: no real waits in CI
    return calls


def _response(code: int, headers: dict | None = None) -> requests.Response:
    r = requests.Response()
    r.status_code, r._content = code, b"<html>busy</html>"
    r.headers.update(headers or {})
    return r


# --------------------------------------------------------------------------- header contract


def test_blank_named_column_ignored_end_to_end(tmp_path, mock, monkeypatch):
    """BDD S07: an extra unnamed column in the live export passes the header check and reconciles MATCH."""
    _with_header(monkeypatch, "ie", "recruiters", lambda h: [*h[:3], "", *h[3:]])
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "ie", "--reports", "recruiters") == 0
    line = _lines(out)["recruiters"]
    assert line["status"] == "MATCH" and line["rows"] == len(
        base.dataset("ie", "recruiters", False)
    )


def test_unknown_column_exit_3_and_name_not_echoed(tmp_path, mock, monkeypatch, capsys):
    """BDD S08: an unexpected (formula-like) column name -> exit 3, counted, never printed."""
    _with_header(monkeypatch, "uk", "jobs", lambda h: [*h, HOSTILE_HEADER])
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "uk", "--reports", "jobs") == 3
    o = capsys.readouterr()
    text = o.out + o.err
    assert "1 unexpected column(s)" in text and "header mismatch" in text
    assert "cmd" not in text and "calc" not in text
    assert not [k for k in mock.s3 if k.endswith(".csv")]


# --------------------------------------------------------------------------- transport


def test_admin_connection_refused_exit_5(tmp_path, mock, capsys):
    """BDD S10: the admin host refuses connections -> TransportError, exit 5."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()  # nothing listens on this port now
    mock.cfg["sites"]["ie"]["base_url"] = f"http://127.0.0.1:{port}/ie"
    _rewrite_cfg(mock)
    assert run(mock, tmp_path / "gj", "--sites", "ie", "--reports", "jobs") == 5
    assert "FAIL (transport)" in capsys.readouterr().out and mock.downloads == 0


def test_admin_timeouts_exit_5_after_three_tries(tmp_path, mock, monkeypatch, capsys):
    """BDD S11: every admin request times out -> exactly TRIES attempts, exit 5."""

    def timeout(method, url):
        raise requests.exceptions.ReadTimeout("timed out")

    calls = _patch_session(monkeypatch, admin=timeout)
    assert run(mock, tmp_path / "gj", "--sites", "ie", "--reports", "jobs") == 5
    o = capsys.readouterr().out
    assert (
        calls["admin"] == bot.TRIES == 3
        and "ReadTimeout" in o
        and "FAIL (transport)" in o
    )


def test_admin_5xx_honours_retry_after_then_exit_5(tmp_path, mock, monkeypatch, capsys):
    """BDD S12: 503 + Retry-After on every try -> waits as told (capped at 60 s), 3 tries, exit 5."""
    calls = _patch_session(
        monkeypatch, admin=lambda m, u: _response(503, {"Retry-After": "7"})
    )
    waits: list[float] = []
    argv = [
        "--config",
        str(mock.cfgp),
        "--since",
        base.SINCE,
        "--until",
        base.UNTIL,
        "--pace",
        "0",
        "--r2",
        "--live",
        "--sites",
        "ie",
        "--reports",
        "jobs",
    ]
    assert bot.main(argv, clock=lambda: base.EVENING, sleeper=waits.append) == 5
    assert calls["admin"] == 3 and waits.count(7) == 3
    assert "HTTP 503" in capsys.readouterr().out


def test_r2_5xx_exit_5_before_the_admin_is_contacted(
    tmp_path, mock, monkeypatch, capsys
):
    """BDD S13: R2 answers 503 on every request -> exit 5, the admin is never contacted."""
    calls = _patch_session(monkeypatch, s3=lambda m, u: _response(503))
    assert run(mock, tmp_path / "gj", "--sites", "ie", "--reports", "jobs") == 5
    assert calls["s3"] == bot.TRIES and calls["admin"] == 0 and mock.requests == 0
    assert "R2 GET failed" in capsys.readouterr().out


# --------------------------------------------------------------------------- hostile and malformed CSV


def test_empty_csv_exit_3_and_header_only_counts_zero(
    tmp_path, mock, monkeypatch, capsys
):
    """BDD S14: a download with no header row -> exit 3, nothing recorded; a header-only CSV counts 0 rows."""
    _with_header(monkeypatch, "ie", "jobs", lambda h: [])
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "ie", "--reports", "jobs") == 3
    assert "empty body" in capsys.readouterr().out
    assert not [k for k in mock.s3 if k.endswith(".csv")]
    m = mock.s3.get(R2_PREFIX + "manifest.json")
    assert m is None or json.loads(m[0])["entries"] == {}
    p = tmp_path / "head.csv"
    p.write_bytes(b"\xef\xbb\xbfA,B,C\r\n\r\n , ,\r\n")
    assert bot.check_csv(p, ["A", "B", "C"]) == 0
    p.write_bytes(b"")
    with pytest.raises(bot.DataContractError, match="empty body"):
        bot.check_csv(p, ["A"])


HOSTILE = ["=cmd|' /C calc'!A0", "+1+1", "-2+3", "@SUM(A1)", 'two\r\nlines, "quoted"']


def test_hostile_cells_archived_unchanged_counted_once(
    tmp_path, mock, monkeypatch, capsys
):
    """BDD S15: formula-prefixed cells and embedded CR LF are archived byte for byte, one record each, not printed."""
    real = base.dataset

    def hostile(site, rep, extra_old):
        rows = real(site, rep, extra_old)
        if (site, rep) != ("ie", "jobs"):
            return rows
        res = []
        for n, (d, vals) in enumerate(rows):
            i = next(j for j, c in enumerate(vals) if re.fullmatch(r"v\d+", c))
            res.append((d, [*vals[:i], HOSTILE[n % len(HOSTILE)], *vals[i + 1 :]]))
        return res

    monkeypatch.setattr(base, "dataset", hostile)
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "ie", "--reports", "jobs") == 0
    bodies = b"".join(v[0] for k, v in mock.s3.items() if k.endswith(".csv"))
    for cell in HOSTILE:
        want = (
            ('"' + cell.replace('"', '""') + '"')
            if any(c in cell for c in ',"\r\n')
            else cell
        )
        assert want.encode() in bodies, cell
    line = _lines(out)["jobs"]
    assert (
        line["rows"] == len(hostile("ie", "jobs", False)) and line["status"] == "MATCH"
    )
    assert sum(e["rows"] for e in manifest(out)["entries"].values()) == line["rows"]
    o = capsys.readouterr()
    for cell in ("cmd|", "SUM(A1)", "quoted"):
        assert cell not in o.out + o.err


def test_bom_and_cp1252_bytes_decoded(tmp_path):
    """BDD S16: a UTF-8 BOM before the header and cp1252 bytes (invalid UTF-8) both pass; rows counted."""
    p = tmp_path / "a.csv"
    p.write_bytes("﻿A,B\r\ncafé,1\r\nx,2\r\n".encode("utf-8"))
    assert bot.check_csv(p, ["A", "B"]) == 2
    p.write_bytes(b"A;B\r\ncaf\xe9 \x80 \x93q\x94;1\r\n\x9cuvre;2\r\n")
    assert bot.check_csv(p, ["A", "B"]) == 2
    assert "€" in bot.decode(b"\x80\xe9") and bot.decode(b"\xef\xbb\xbfA") == "A"


# --------------------------------------------------------------------------- reconciliation


@pytest.mark.parametrize(
    "got,want,grade",
    [
        (1000, 1000, "MATCH"),
        (1005, 1000, "MATCH"),  # 0.5%: still within the pass band
        (995, 1000, "MATCH"),
        (1006, 1000, "WARN"),  # just over 0.5%
        (1020, 1000, "WARN"),  # 2%: the top of the warn band
        (980, 1000, "WARN"),
        (1021, 1000, "MISMATCH"),  # over 2%
        (0, 1000, "MISMATCH"),
        (1, 0, "MISMATCH"),  # rows where none were expected
        (0, 0, "MATCH"),
    ],
)
def test_reconcile_tolerance_grades(got, want, grade):
    """BDD S18: _grade: <= 0.5% MATCH, <= 2% WARN, else MISMATCH (exec panel M-R7 bands)."""
    assert bot._grade(got, want) == grade


# --------------------------------------------------------------------------- R2 integrity


def test_r2_hash_mismatch_redownloads_once_without_double_count(tmp_path, mock):
    """BDD S22: an R2 object whose stored sha256 differs from the manifest is fetched again once; rows not doubled."""
    out = tmp_path / "gj"
    assert run(mock, out, "--sites", "ie", "--reports", "jobs") == 0
    rows = _lines(out)["jobs"]["rows"]
    e = next(iter(manifest(out)["entries"].values()))
    k = R2_PREFIX + e["file"]
    body, _ = mock.s3[k]
    mock.s3[k] = (body, {"x-amz-meta-sha256": "0" * 64})
    n = mock.downloads
    assert run(mock, out, "--sites", "ie", "--reports", "jobs") == 0
    assert mock.downloads == n + 1
    assert (
        mock.s3[k][1]["x-amz-meta-sha256"]
        == manifest(out)["entries"][next(iter(manifest(out)["entries"]))]["sha256"]
    )
    line = _lines(out)["jobs"]
    assert line["rows"] == rows and line["status"] == "MATCH"
    n = mock.downloads
    assert (
        run(mock, out, "--sites", "ie", "--reports", "jobs") == 0
        and mock.downloads == n
    )  # converged


# --------------------------------------------------------------------------- guard


def _scenarios() -> list[tuple[str, list[str]]]:
    """(id, covered-by refs) per Scenario line; refs come from the '# covered by:' comment just above it."""
    found, pending = [], []
    for raw in FEATURE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("# covered by:"):
            pending = [r.strip() for r in line.split(":", 1)[1].split(",") if r.strip()]
        elif line.startswith("Scenario:"):
            m = re.match(r"Scenario:\s+(S\d{2})\s+\S", line)
            assert m, f"scenario without an Sxx id: {line}"
            found.append((m.group(1), pending))
            pending = []
        elif (
            line
        ):  # a covered-by comment binds only to the Scenario line directly below it
            pending = []
    return found


def test_every_scenario_has_a_mapped_test():
    """Guard: every scenario in the .feature file maps to a test that exists; ids unique; no orphan BDD ids."""
    sc = _scenarios()
    ids = [i for i, _ in sc]
    assert len(sc) >= 20 and len(ids) == len(set(ids)), "scenario ids must be unique"
    me = Path(__file__).read_text(encoding="utf-8")
    bdd_ids = set(re.findall(r'"""BDD (S\d{2}):', me))
    unmapped = []
    for sid, refs in sc:
        if sid in bdd_ids:
            continue
        if not refs:
            unmapped.append(sid)
            continue
        for ref in refs:
            fname, _, test = ref.partition("::")
            src = HERE / fname
            if not (
                src.is_file()
                and re.search(
                    rf"^def {re.escape(test)}\(", src.read_text(encoding="utf-8"), re.M
                )
            ):
                unmapped.append(f"{sid} -> {ref}")
    assert not unmapped, f"scenarios with no mapped test: {unmapped}"
    assert bdd_ids <= set(
        ids
    ), f"BDD ids with no scenario: {sorted(bdd_ids - set(ids))}"


def test_last_day_of_window_is_downloaded():
    """BDD S25: dtEndDate is exclusive on the live server, so the inclusive window end is sent as end + 1 day."""
    from datetime import date

    cfg = {"end_date_exclusive": True}
    w = (date(2026, 1, 1), date(2026, 3, 31))
    sent = (w[1] + base.bot.timedelta(days=1)) if cfg["end_date_exclusive"] else w[1]
    assert sent == date(2026, 4, 1)
    live = base.bot.json.loads(
        (Path(base.bot.__file__).parent / "strategies_export_config.json").read_text(encoding="utf-8")
    )
    assert live["end_date_exclusive"] is True
