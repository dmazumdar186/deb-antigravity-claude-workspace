"""SessionStart hooks must wrap context in hookSpecificOutput: Claude Code ignores a top-level additionalContext
(found 7 Dec 2026: the workspace-status block never reached sessions started in the repo)."""
import json, os, subprocess, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_session_start_emits_hook_specific_output():
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, HOME=home, CLAUDE_PROJECT_DIR=str(ROOT))
        out = subprocess.run(["bash", str(ROOT / ".claude/hooks/session-start.sh")], input='{"session_id":"t","source":"startup"}',
                             capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, cwd=str(ROOT), timeout=120)
    assert out.returncode == 0
    d = json.loads(out.stdout)
    assert "additionalContext" not in d, "top-level additionalContext is ignored by Claude Code"
    hso = d["hookSpecificOutput"]
    assert hso["hookEventName"] == "SessionStart" and "## Workspace status" in hso["additionalContext"]


def test_no_hook_emits_top_level_additional_context():
    import re
    pat = re.compile(r"json\.dumps\(\s*\{\s*[\x27\"]additionalContext[\x27\"]")
    bad = [f"{f.name}:{i}" for f in sorted((ROOT / ".claude/hooks").glob("*.sh"))
           for i, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1) if pat.search(line)]
    assert not bad, bad
