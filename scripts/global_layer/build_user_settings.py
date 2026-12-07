"""Generate (and optionally merge) the user-level settings that register the global hook dispatcher.

description: Build ~/.claude/settings.json hooks + env for the global layer from the repo's .claude/settings.json,
             so the user layer never drifts from the repo: same events, union of the same matchers, same env values.
inputs: --workspace (default: this checkout), --dispatcher (path written into the hook commands),
        --merge-into <settings.json> (merge in place), --check <file> (exit 1 if the file differs from the output)
outputs: JSON on stdout; with --merge-into, the merged file (one backup <file>.bak, overwritten, when it changes)

Directive: directives/infrastructure/global_layer.md
Regenerate the committed reference copy:  python3 scripts/global_layer/build_user_settings.py > scripts/global_layer/settings.user.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DISPATCHER = "${HOME}/.claude/global_layer/dispatch.sh"
ENV_KEYS = ("HANDOFF_TOKENS", "CLAUDE_CODE_AUTO_COMPACT_WINDOW")  # the caps that must hold in every session
OURS = ("global_layer/dispatch.sh", "global_layer/pushback.sh", "global_layer/cost_ledger.py", "global_layer/pushback_gate.py")  # owned commands
# User-level hooks registered directly (not via the dispatcher): they run in every session, repo or not, and the
# repo never registers them, so they never double-fire. {gl} = the dispatcher's directory.
OWN_HOOKS = {
    "UserPromptSubmit": [{"type": "command", "command": 'bash "{gl}/pushback.sh"', "timeout": 5}],
    "Stop": [{"type": "command", "command": 'python3 "{gl}/cost_ledger.py"', "timeout": 5},
             {"type": "command", "command": 'python3 "{gl}/pushback_gate.py"', "timeout": 10}],
}
DEFAULT_TIMEOUT = 600  # Claude Code default for command hooks (CLI 2.1.337: 600000 ms)
MARGIN = 10  # the dispatcher runs the repo hooks in parallel: its budget is the slowest hook + margin


def union_matcher(groups: list[dict]) -> str | None:
    """None = match everything. Otherwise an alternation of every repo matcher (dispatch_run.py re-filters)."""
    parts: list[str] = []
    for g in groups:
        m = g.get("matcher")
        if m in (None, "", "*"):
            return None
        for p in [m] if any(ch in m for ch in "()[]") else m.split("|"):
            if p not in parts:
                parts.append(p)
    return "|".join(parts) if parts else None


def generate(repo_settings: dict, dispatcher: str = DEFAULT_DISPATCHER) -> dict:
    hooks: dict = {}
    for event, groups in (repo_settings.get("hooks") or {}).items():
        groups = [g for g in groups or [] if isinstance(g, dict) and g.get("hooks")]
        if not groups:
            continue
        sync = [h for g in groups for h in g["hooks"] if not h.get("async")]
        timeout = max([int(h.get("timeout") or DEFAULT_TIMEOUT) for h in sync] or [DEFAULT_TIMEOUT]) + MARGIN
        entry: dict = {"hooks": [{"type": "command", "command": f'bash "{dispatcher}" {event}', "timeout": timeout}]}
        m = union_matcher(groups)
        if m is not None:
            entry = {"matcher": m, **entry}
        hooks[event] = [entry]
    gl = dispatcher.rsplit("/", 1)[0]
    for event, hs in OWN_HOOKS.items():
        for h in hs:
            hooks.setdefault(event, []).append({"hooks": [{**h, "command": h["command"].format(gl=gl)}]})
    env = {k: str(repo_settings["env"][k]) for k in ENV_KEYS if k in (repo_settings.get("env") or {})}
    return {"env": env, "hooks": hooks}


def _strip_ours(groups: list) -> list:
    out = []
    for g in groups or []:
        if not isinstance(g, dict):
            out.append(g)
            continue
        kept = [h for h in g.get("hooks") or [] if not any(o in str((h or {}).get("command", "")) for o in OURS)]
        if kept:
            out.append({**g, "hooks": kept})
        elif not g.get("hooks"):
            out.append(g)
    return out


def merge(existing: dict, generated: dict) -> dict:
    """Keep every user setting and foreign hook; replace only the global layer's own entries; converge on re-run."""
    merged = dict(existing)
    merged["env"] = {**(existing.get("env") or {}), **generated["env"]}
    hooks = {ev: _strip_ours(gs) for ev, gs in (existing.get("hooks") or {}).items()}
    for ev, gs in generated["hooks"].items():
        hooks[ev] = hooks.get(ev, []) + gs
    merged["hooks"] = {ev: gs for ev, gs in hooks.items() if gs}
    return merged


def merge_into(path: Path, generated: dict) -> str:
    existing: dict = {}
    if path.exists():
        raw = path.read_text(encoding="utf-8-sig")
        try:
            existing = json.loads(raw) if raw.strip() else {}
        except ValueError as e:
            raise SystemExit(f"global_layer: {path} is not valid JSON ({e}); left untouched")
        if not isinstance(existing, dict):
            raise SystemExit(f"global_layer: {path} is not a JSON object; left untouched")
    merged = merge(existing, generated)
    if merged == existing:
        return "unchanged"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.with_name(path.name + ".bak").write_bytes(path.read_bytes())  # at most one backup, overwritten
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".settings.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(merged, indent=2) + "\n")
    os.replace(tmp, path)
    return "updated"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--workspace", default=str(ROOT))
    ap.add_argument("--dispatcher", default=DEFAULT_DISPATCHER)
    ap.add_argument("--merge-into")
    ap.add_argument("--check")
    a = ap.parse_args(argv)
    repo = json.loads((Path(a.workspace) / ".claude" / "settings.json").read_text(encoding="utf-8"))
    gen = generate(repo, a.dispatcher)
    text = json.dumps(gen, indent=2) + "\n"
    if a.check:
        same = Path(a.check).read_text(encoding="utf-8").replace("\r\n", "\n") == text
        print("in sync" if same else f"{a.check} is stale: regenerate it")
        return 0 if same else 1
    if a.merge_into:
        print(merge_into(Path(a.merge_into).expanduser(), gen))
        return 0
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
