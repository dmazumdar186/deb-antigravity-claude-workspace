"""The release-scope gate's identity checks need live session files (staging run 51011098404 ran them after the wipe)."""
from pathlib import Path

WF = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "greenjobs_cd_staging.yml"


def test_release_scope_run_precedes_final_signin_runner():
    text = WF.read_text(encoding="utf-8")
    branch = [ln for ln in text.splitlines() if ln.strip().startswith("live_signin)")]
    assert len(branch) == 1
    line = branch[0]
    assert line.index("release_scope_run") < line.index("stage_sessions") < line.index("--session-final")


def test_release_scope_run_stages_sessions_and_runs_once():
    text = WF.read_text(encoding="utf-8")
    assert text.count('python "$RSG" run ') == 1
    body = text.split("release_scope_run() {", 1)[1].split("}", 1)[0]
    assert body.index("stage_sessions") < body.index('python "$RSG" run ')
    # the judge still runs after the maintenance evidence check, and still fails the step
    assert text.index("check-evidence --mode maintenance") < text.index('python "$RSG" judge ')
    assert '--maintenance-rc "$gate_rc" || exit 1' in text
