"""DPA guards (clauses 1.4, 8.2-8.4, Schedule 3) fire on real input.

1. Member data written anywhere but R2 or this run's gj_run_ folder is refused (export bot --out, importer --emit-sql).
2. The run folder is gone after a forced exception, Ctrl-C and SIGTERM; one deletion-log line, no personal data.
3. stdout / stderr / reports carry no unmasked email when fixture rows with emails are fed in.
4. A live export run without the signed-DPA marker exits 2 before any network call.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

import dpa_guard

REPO = Path(__file__).resolve().parents[2]
GJ = REPO / "execution" / "gtm_client_workflows" / "greenjobs_redesign"
FIX = Path(__file__).resolve().parent / "fixtures" / "strategies"
ACC = FIX / "accounts"
EMAIL = re.compile(r"[A-Za-z0-9._%+\-']+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")

import accounts_import as ai  # noqa: E402
import strategies_import as si  # noqa: E402

# the export-bot module and its mock admin (login, Download Reports, fixture CSVs, mock R2) are reused
from test_strategies_export_bot import bot, mock, run as bot_run  # noqa: E402,F401


def _log_lines(stale: bool = False) -> list[dict]:
    """This test's deletion-log lines; stale sweeps of other folders on the machine are left out unless asked for."""
    p = dpa_guard.DELETION_LOG
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
    return [r for r in rows if r["run_id"].startswith("stale:") == stale]


def _fixture_emails() -> set[str]:
    found: set[str] = set()
    for p in list(ACC.glob("*.csv")) + list(FIX.glob("*.csv")):
        found |= set(EMAIL.findall(p.read_text(encoding="utf-8", errors="replace")))
    assert (
        len(found) >= 5
    ), "fixtures must hold real-looking emails for this test to mean anything"
    return found


# --------------------------------------------------------------------------- promise 3: the masking helper


def test_mask_email_format_and_scrub():
    assert dpa_guard.mask_email("aoife.byrne@greenjobs.ie") == "a***@g***.ie"
    assert dpa_guard.mask_email("x@localhost") == "x***@l***"
    assert "@" not in dpa_guard.mask_email("Aoife Byrne")
    out = dpa_guard.scrub('row 7: "jane.doe@example.co.uk" refused; contact <a.b+c@sub.example.ie>')
    assert "jane.doe" not in out and "a.b+c" not in out
    assert "j***@e***.uk" in out and "a***@s***.ie" in out


# --------------------------------------------------------------------------- promise 1: where member data goes


def test_require_run_path_accepts_only_a_real_run_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(dpa_guard, "TEST_ROOTS", [])
    for bad in (
        REPO / ".tmp" / "x.csv",
        Path.home() / "Downloads" / "x.csv",
        tmp_path / "x.csv",
        REPO / "x.csv",
    ):
        with pytest.raises(dpa_guard.DpaRefusal, match="refused"):
            dpa_guard.require_run_path(bad)
    fake = Path(tempfile.gettempdir()) / "gj_run_lookalike_test"
    fake.mkdir(mode=0o755, exist_ok=True)
    try:
        os.chmod(fake, 0o755)
        with pytest.raises(
            dpa_guard.DpaRefusal
        ):  # name matches, but world-readable: not a mkdtemp run folder
            dpa_guard.require_run_path(fake / "x.csv")
    finally:
        shutil.rmtree(fake)
    with dpa_guard.RunDir() as d:
        assert (
            dpa_guard.require_run_path(d / "sub" / "x.csv")
            == (d / "sub" / "x.csv").resolve()
        )
        assert oct(d.stat().st_mode & 0o777) == "0o700" and d.name.startswith("gj_run_")


def _bot_argv(mock, *extra) -> list[str]:
    return [
        "--config",
        str(mock.cfgp),
        "--since",
        "2024-01-01",
        "--until",
        "2026-11-20",
        "--months",
        "6",
        "--pace",
        "0",
        *[str(x) for x in extra],
    ]


@pytest.mark.parametrize(
    "where", ["repo_tmp", "fixed_folder", "pytest_dir_without_seam", "run_folder"]
)
def test_live_export_refuses_any_local_out_and_needs_r2(
    where, mock, tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(dpa_guard, "TEST_ROOTS", [])
    with dpa_guard.RunDir() as d:
        out = {
            "repo_tmp": REPO / ".tmp" / f"gj_dpa_probe_{uuid.uuid4().hex}",
            "fixed_folder": tmp_path / "GreenJobsExports",
            "pytest_dir_without_seam": tmp_path / "gj",
            "run_folder": d
            / "export",  # even the run folder: live CSVs go straight to R2 (DPA 8.1)
        }[where]
        assert bot.main(_bot_argv(mock, "--out", out, "--live", "--r2")) == 2
        assert bot.main(_bot_argv(mock, "--live")) == 2  # no --r2: refused too
        assert mock.requests == 0 and not mock.s3, "refused before any network call"
        assert not out.exists()
    assert "refused" in capsys.readouterr().out


@pytest.mark.parametrize(
    "where", ["repo_tmp", "fixed_folder", "pytest_dir_without_seam"]
)
def test_offline_out_outside_the_run_folder_is_refused(
    where, mock, tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(dpa_guard, "TEST_ROOTS", [])
    out = {
        "repo_tmp": REPO / ".tmp" / f"gj_dpa_probe_{uuid.uuid4().hex}",
        "fixed_folder": tmp_path / "GreenJobsExports",
        "pytest_dir_without_seam": tmp_path / "gj",
    }[where]
    assert bot.main(_bot_argv(mock, "--out", out, "--reconcile")) == 2
    assert not out.exists() and "refused" in capsys.readouterr().out


def test_live_r2_run_leaves_no_local_copy(mock, monkeypatch):
    monkeypatch.setattr(dpa_guard, "TEST_ROOTS", [])
    made: list[Path] = []
    real = tempfile.mkdtemp

    def spy(*a, **k):
        made.append(Path(real(*a, **k)))
        return str(made[-1])

    monkeypatch.setattr(dpa_guard.tempfile, "mkdtemp", spy)
    argv = _bot_argv(mock, "--live", "--r2", "--sites", "uk", "--reports", "jobs")
    assert bot.main(argv, sleeper=lambda s: None) == 0
    assert any(
        k.endswith(".csv") for k in mock.s3
    )  # the CSVs are in the Controller's R2
    assert (
        len(made) == 1 and made[0].name.startswith("gj_run_") and not made[0].exists()
    )
    (line,) = _log_lines()
    assert line["deleted"] is True and line["files"] >= 1
def test_importer_reads_and_writes_member_data_only_in_the_run_folder(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.setattr(dpa_guard, "TEST_ROOTS", [])
    stray = tmp_path / "recruiters.csv"  # a fixed local folder: refused as an input
    shutil.copy(FIX / "recruiters.csv", stray)
    base = ["--site", "ie", "--report", "recruiters", "--as-of", "2026-11-20"]
    assert si.main([*base, "--csv", str(stray)]) == 2
    assert "refused" in capsys.readouterr().out
    with dpa_guard.RunDir() as d:
        src = d / "recruiters.csv"  # as fetched from R2 into this run's folder
        shutil.copy(FIX / "recruiters.csv", src)
        assert (
            si.main([*base, "--csv", str(src), "--emit-sql", str(tmp_path / "out.sql")])
            == 2
        )
        assert not (tmp_path / "out.sql").exists()
        assert "refused" in capsys.readouterr().out
        assert (
            si.main([*base, "--csv", str(src), "--emit-sql", str(d / "out.sql")]) == 0
        )
        assert (d / "out.sql").is_file()
    assert not d.exists()


def test_other_scripts_refuse_member_paths_outside_the_run_folder(
    monkeypatch, tmp_path
):
    import reconcile_accounts as ra
    import strategies_full_import as sfi

    monkeypatch.setattr(dpa_guard, "TEST_ROOTS", [])
    stray = tmp_path / "reg.csv"
    shutil.copy(ACC / "ie_registration.csv", stray)
    with pytest.raises(si.UsageError, match="refused"):  # accounts_import input
        ai.run(["--site", "ie", "--registration-csv", str(stray)])
    with pytest.raises(Exception, match="refused"):  # strategies_full_import input
        sfi.check_export_path(str(stray))
    rc = ra.main(["--site", "ie", "--registration-csv", str(ACC / "ie_registration.csv"), "--d1-dump", str(stray)])
    assert rc == 2  # reconcile_accounts D1 dump input refused
    with dpa_guard.RunDir() as d:
        reg = d / "reg.csv"
        shutil.copy(ACC / "ie_registration.csv", reg)
        for flag in ("--emit-sql", "--cv-manifest-out"):  # accounts_import outputs
            with pytest.raises(si.UsageError, match="refused"):
                ai.run(
                    [
                        "--site",
                        "ie",
                        "--registration-csv",
                        str(reg),
                        flag,
                        str(tmp_path / "o.out"),
                    ]
                )
# --------------------------------------------------------------------------- promise 2: deletion on every exit


def test_run_folder_deleted_after_forced_exception_in_export_bot(mock, monkeypatch):
    made: list[Path] = []
    real = tempfile.mkdtemp

    def spy(*a, **k):
        p = real(*a, **k)
        made.append(Path(p))
        return p

    def boom(*a, **k):
        raise RuntimeError("forced failure mid-download")

    monkeypatch.setattr(dpa_guard.tempfile, "mkdtemp", spy)
    monkeypatch.setattr(bot, "download_one", boom)
    with pytest.raises(RuntimeError, match="forced"):
        bot_run(mock, None, "--r2", "--sites", "uk")
    assert len(made) == 1 and made[0].name.startswith("gj_run_")
    assert not made[0].exists()
    lines = _log_lines()
    assert len(lines) == 1 and lines[0]["deleted"] is True
    assert set(lines[0]) == {"run_id", "at", "files", "bytes", "deleted"}
    assert not EMAIL.search(dpa_guard.DELETION_LOG.read_text(encoding="utf-8"))


def test_run_folder_deleted_on_keyboard_interrupt():
    with pytest.raises(KeyboardInterrupt):
        with dpa_guard.RunDir() as d:
            (d / "member.csv").write_text(
                "Email\naoife@greenjobs.ie\n", encoding="utf-8"
            )
            raise KeyboardInterrupt
    assert not d.exists()
    (line,) = _log_lines()
    assert line["files"] == 1 and line["bytes"] > 0 and line["deleted"] is True


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_run_folder_deleted_on_sigterm_and_by_the_run_wrapper(tmp_path):
    log = tmp_path / "log.jsonl"
    child = (
        "import os, signal, sys, time; sys.path.insert(0, sys.argv[1]); import dpa_guard; "
        "from pathlib import Path; dpa_guard.DELETION_LOG = Path(sys.argv[2])\n"
        "with dpa_guard.RunDir() as d:\n"
        "    (d / 'cv.pdf').write_bytes(b'x' * 10); print(d, flush=True); os.kill(os.getpid(), signal.SIGTERM); time.sleep(5)\n"
    )
    r = subprocess.run(
        [sys.executable, "-c", child, str(GJ), str(log)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert r.returncode != 0
    assert not Path(r.stdout.strip()).exists()
    assert json.loads(log.read_text(encoding="utf-8"))["deleted"] is True
    # the CLI wrapper: the child sees $GJ_RUN_DIR, fails, and the folder is still deleted
    env = dict(os.environ)
    script = (
        f"import os,sys; open(os.path.join(os.environ['GJ_RUN_DIR'],'x.sql'),'w').write('1'); "
        f"print(os.environ['GJ_RUN_DIR']); sys.exit(7)"
    )
    wrapper = (
        "import sys; sys.path.insert(0, sys.argv[1]); import dpa_guard; from pathlib import Path; "
        "dpa_guard.DELETION_LOG = Path(sys.argv[2]); sys.exit(dpa_guard.main(sys.argv[3:]))"
    )
    r = subprocess.run(
        [
            sys.executable,
            "-c",
            wrapper,
            str(GJ),
            str(log),
            "run",
            "--",
            sys.executable,
            "-c",
            script,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        env=env,
    )
    assert r.returncode == 7
    run_dir = Path([x for x in r.stdout.splitlines() if "gj_run_" in x][0].strip())
    assert not run_dir.exists()
    assert len(log.read_text(encoding="utf-8").splitlines()) == 2


# --------------------------------------------------------------------------- promise 3: no unmasked email out


def test_no_unmasked_email_in_stdout_stderr_or_report(tmp_path, capsys):
    emails = _fixture_emails()
    idx = (
        tmp_path / "index.csv"
    )  # an unknown email in the CV index lands in cv_unmatched (stdout)
    idx.write_text("Email,path\nsomebody.unknown@example.net,a.pdf\n", encoding="utf-8")
    emails.add("somebody.unknown@example.net")
    rep = tmp_path / "report.json"
    args = [
        "--site",
        "ie",
        "--registration-csv",
        str(ACC / "ie_registration.csv"),
        "--profiles-csv",
        str(ACC / "ie_profiles.csv"),
        "--alerts-csv",
        str(ACC / "ie_alerts.csv"),
        "--recruiters-csv",
        str(ACC / "ie_recruiters.csv"),
        "--cv-dir",
        str(ACC / "cvs"),
        "--cv-index",
        str(idx),
        "--report-out",
        str(rep),
    ]
    ai.main(args)
    si.main(
        [
            "--site",
            "ie",
            "--report",
            "candidates",
            "--csv",
            str(FIX / "candidates_batch1.csv"),
            "--as-of",
            "2026-11-20",
        ]
    )
    si.main(
        [
            "--site",
            "ie",
            "--report",
            "recruiters",
            "--csv",
            str(tmp_path / "missing@leak.ie.csv"),
        ]
    )
    o = bot.Out()
    o.say("row from aoife.byrne@greenjobs.ie refused")
    o.alert("bounce from sean@greenjobs.co.uk")
    cap = capsys.readouterr()
    text = cap.out + cap.err + rep.read_text(encoding="utf-8")
    assert "***@" in text  # masked identifiers did come through
    leaked = {e for e in EMAIL.findall(text) if "***" not in e} & (
        emails
        | {"aoife.byrne@greenjobs.ie", "sean@greenjobs.co.uk", "missing@leak.ie.csv"}
    )
    assert not leaked, f"unmasked: {sorted(x[:3] + '...' for x in leaked)}"
    for e in emails | {"aoife.byrne@greenjobs.ie", "sean@greenjobs.co.uk"}:
        assert e not in text


# --------------------------------------------------------------------------- promise 4 (DPA 1.4): signed first


def test_live_run_without_signed_marker_exits_before_any_network_call(
    mock, tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(dpa_guard, "DPA_MARKER", tmp_path / "absent.json")
    assert bot_run(mock, None, "--r2", "--sites", "uk") == 2
    assert mock.requests == 0 and not mock.s3
    assert "DPA is signed" in capsys.readouterr().out
    # a marker carrying personal data (an email as signer) is refused too
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps({"signed_on": "2026-11-20", "signed_by": "keith@greenjobs.ie"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(dpa_guard, "DPA_MARKER", bad)
    assert bot_run(mock, None, "--r2", "--sites", "uk") == 2 and mock.requests == 0
    # offline plan is unaffected by the marker
    assert bot_run(mock, None, "--r2", "--sites", "uk", live=False) == 0


# --------------------------------------------------------------------------- promise 2: runs killed outright


def test_stale_run_folder_from_a_killed_run_is_swept_when_the_next_run_starts():
    dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=30)
    dead_pid = int(dead.stdout.strip())  # that process has exited: its run was "killed outright"
    stale = Path(tempfile.mkdtemp(prefix="gj_run_"))
    (stale / dpa_guard.OWNER_FILE).write_text(str(dead_pid), encoding="ascii")
    (stale / "member.csv").write_text("Email\naoife@greenjobs.ie\n", encoding="utf-8")
    alive = Path(tempfile.mkdtemp(prefix="gj_run_"))  # a concurrent live run (this process) is left alone
    (alive / dpa_guard.OWNER_FILE).write_text(str(os.getpid()), encoding="ascii")
    try:
        with dpa_guard.RunDir() as d:
            assert not stale.exists(), "the stale folder is gone once the next run starts"
            assert alive.exists() and d.exists()
        stale_lines = [x for x in _log_lines(stale=True) if x["files"] == 1]
        assert len(stale_lines) >= 1 and stale_lines[0]["files"] == 1 and stale_lines[0]["deleted"] is True
        assert not EMAIL.search(dpa_guard.DELETION_LOG.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(alive, ignore_errors=True)


def test_owner_check_on_windows_uses_openprocess_never_os_kill(monkeypatch, tmp_path):
    import types

    calls = {"open": [], "kill": 0}

    class K32:
        def OpenProcess(self, access, inherit, pid):  # noqa: N802
            calls["open"].append((access, pid))
            return 0 if pid == 4242 else 77

        def GetExitCodeProcess(self, h, ref):  # noqa: N802
            ref._obj.value = dpa_guard.STILL_ACTIVE if calls["open"][-1][1] == 1111 else 0
            return 1

        def CloseHandle(self, h):  # noqa: N802
            return 1

    import ctypes

    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(kernel32=K32()), raising=False)
    monkeypatch.setattr(dpa_guard.os, "name", "nt")

    def no_kill(*a):
        calls["kill"] += 1
        raise AssertionError("os.kill sends CTRL_C_EVENT on Windows")

    monkeypatch.setattr(dpa_guard.os, "kill", no_kill)
    d = tmp_path / "gj_run_x"
    d.mkdir()
    for pid, want in ((1111, True), (2222, False), (4242, False)):
        (d / dpa_guard.OWNER_FILE).write_text(str(pid), encoding="ascii")
        assert dpa_guard._owner_alive(d) is want, pid
    assert calls["kill"] == 0
    assert all(a == dpa_guard.PROCESS_QUERY_LIMITED_INFORMATION for a, _ in calls["open"])


def test_unowned_folder_grace_is_ten_minutes():
    assert dpa_guard.UNOWNED_GRACE_S == 600
    young = Path(tempfile.mkdtemp(prefix="gj_run_"))  # no owner file (e.g. killed right after mkdtemp)
    old = Path(tempfile.mkdtemp(prefix="gj_run_"))
    try:
        t0 = os.stat(old).st_mtime
        os.utime(old, (t0 - 11 * 60, t0 - 11 * 60))  # 11 minutes old
        dpa_guard.sweep_stale(now=t0)
        assert young.exists(), "under 10 minutes: kept (it may be a run that is just starting)"
        assert not old.exists(), "over 10 minutes with no owner: swept at the next run"
    finally:
        shutil.rmtree(young, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="Linux /proc start time")
def test_reused_pid_with_a_different_start_time_is_stale(tmp_path):
    import subprocess as sp

    child = sp.Popen([sys.executable, "-c", "import time; time.sleep(30)"], stdin=sp.DEVNULL)
    try:
        real = dpa_guard.proc_start(child.pid)
        assert real and real.isdigit()
        d = tmp_path / "gj_run_reuse"
        d.mkdir()
        (d / dpa_guard.OWNER_FILE).write_text(f"{child.pid} {real}", encoding="ascii")
        assert dpa_guard._owner_alive(d) is True, "same pid, same start: the owner run is alive"
        (d / dpa_guard.OWNER_FILE).write_text(f"{child.pid} {int(real) + 12345}", encoding="ascii")
        assert dpa_guard._owner_alive(d) is False, "same pid, other start: a reused pid, the folder is stale"
        stale = Path(tempfile.mkdtemp(prefix="gj_run_"))
        (stale / dpa_guard.OWNER_FILE).write_text(f"{child.pid} {int(real) + 12345}", encoding="ascii")
        with dpa_guard.RunDir():
            assert not stale.exists(), "swept at the next run start, not after 24 h"
    finally:
        child.kill()
        child.wait()
    with dpa_guard.RunDir() as d2:
        pid, start = (d2 / dpa_guard.OWNER_FILE).read_text(encoding="ascii").split()
        assert int(pid) == os.getpid() and start == dpa_guard.proc_start(os.getpid())


def test_operator_go_ahead_unblocks_live(tmp_path):
    import dpa_guard
    m = tmp_path / "greenjobs_dpa_signed.json"
    m.write_text('{"authorised_on": "2026-11-25", "authorised_by": "operator"}', encoding="utf-8")
    assert dpa_guard.require_dpa_signed(m)["authorised_by"] == "operator"


def test_operator_go_ahead_rejects_other_authoriser_and_future(tmp_path):
    import pytest, dpa_guard
    m = tmp_path / "greenjobs_dpa_signed.json"
    m.write_text('{"authorised_on": "2026-11-25", "authorised_by": "someone@x.com"}', encoding="utf-8")
    with pytest.raises(dpa_guard.DpaRefusal):
        dpa_guard.require_dpa_signed(m)
    m.write_text('{"authorised_on": "2999-01-01", "authorised_by": "operator"}', encoding="utf-8")
    with pytest.raises(dpa_guard.DpaRefusal):
        dpa_guard.require_dpa_signed(m)
    m.unlink()
    with pytest.raises(dpa_guard.DpaRefusal):
        dpa_guard.require_dpa_signed(m)
