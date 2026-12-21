"""Presentation-lane guard: refuses migrations and platform_worker/src beyond the presentation files."""
import importlib.util
from pathlib import Path

P = Path(__file__).resolve().parents[2] / "execution/gtm_client_workflows/greenjobs_redesign/deploy/presentation_lane_guard.py"
spec = importlib.util.spec_from_file_location("plg", P)
plg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plg)
W = plg.WORKER_SRC


def test_presentation_files_pass_with_layout_test():
    r = plg.evaluate(["deliverables/greenjobs_redesign_2026-09-22/src/css/styles.css", W + "render/pages.js"])
    assert r["ok"] and r["tests"] == ["tests/greenjobs_redesign/layout.test.mjs"]


def test_other_worker_src_refused():
    r = plg.evaluate([W + "routes/auth.js"])
    assert not r["ok"] and "platform_worker/src" in r["refusals"][0]


def test_migration_refused():
    r = plg.evaluate(["execution/gtm_client_workflows/greenjobs_redesign/platform_worker/migrations/0042_x.sql"])
    assert not r["ok"] and r["refusals"][0].startswith("migration")


def test_empty_diff_refused():
    assert not plg.evaluate([])["ok"]


def test_short_sha_refused():
    import pytest
    with pytest.raises(SystemExit):
        plg.changed(".", "abc", "def")
