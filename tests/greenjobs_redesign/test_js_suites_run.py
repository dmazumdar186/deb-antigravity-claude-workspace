"""R1 + R2: every src/js suite runs in run_tests.sh, and a dropped suite fails the run.

run_tests.sh is the command the trusted CI gate requires for the `tests` job, so this file is the check on
what that command covers.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SH = ROOT / "deliverables" / "greenjobs_migration_2026-11-06" / "build" / "run_tests.sh"
JS_REL = "deliverables/greenjobs_redesign_2026-09-22/src/js"
BASELINE = {"live.test.js", "dashboard.test.js", "api.test.js", "main.test.js", "adbuilder.test.js", "lib.test.js"}


def _block():
    text = SH.read_text(encoding="utf-8")
    assert text.count("# js-suites begin") == 1 and text.count("# js-suites end") == 1
    return text.split("# js-suites begin")[1].split("# js-suites end")[0]


def _required():
    line = [l for l in _block().splitlines() if l.startswith("JS_REQUIRED=")]
    assert len(line) == 1
    return set(line[0].split("=", 1)[1].strip('"').split())


def test_the_required_list_keeps_the_baseline_and_only_names_real_files():
    req = _required()
    assert BASELINE <= req, sorted(BASELINE - req)
    on_disk = {p.name for p in (ROOT / JS_REL).glob("*.test.js")}
    assert req <= on_disk, sorted(req - on_disk)


def test_every_suite_in_the_folder_runs_not_a_fixed_list():
    block = _block()
    assert "node --test ./*.test.js" in block
    assert f"JS_DIR={JS_REL}" in block
    # no second, narrower JS run left behind outside the block
    outside = SH.read_text(encoding="utf-8").replace(block, "")
    assert "src/js && node --test" not in outside


def _run(tmp_path, files):
    d = tmp_path / JS_REL
    d.mkdir(parents=True)
    for name, body in files.items():
        (d / name).write_text(body)
    script = "fail=0\n" + _block() + '\necho "fail=$fail"\n'
    return subprocess.run(["bash", "-c", script], cwd=tmp_path, capture_output=True, text=True, timeout=120)


OK = "const t=require('node:test');t('ok',()=>{});\n"
BAD = "const t=require('node:test');const a=require('node:assert');t('bad',()=>{a.equal(1,2)});\n"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_all_present_and_passing_is_green(tmp_path):
    p = _run(tmp_path, {n: OK for n in _required()})
    assert "fail=0" in p.stdout, p.stdout[-400:]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_dropped_required_suite_fails_the_run(tmp_path):
    req = sorted(_required())
    p = _run(tmp_path, {n: OK for n in req[1:]})
    assert "fail=1" in p.stdout
    assert f"[js-suites] required suite missing: {req[0]}" in p.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_new_failing_suite_outside_the_list_fails_the_run(tmp_path):
    files = {n: OK for n in _required()}
    files["board.test.js"] = BAD
    p = _run(tmp_path, files)
    assert "fail=1" in p.stdout
