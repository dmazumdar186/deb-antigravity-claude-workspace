"""Context handoff: start a fresh context window before the old one gets expensive.

description: Detect a context window at the handoff threshold and open a new session seeded with the handoff.
inputs: hook JSON on stdin (check); env HANDOFF_TOKENS (absolute, default 170000, bounded 100k..900k); --go/--force/--os (launch)
outputs: hook text on stdout; .tmp/context_handoff/ markers and launch ledger; a new terminal window running claude (launch --go)

Directive: directives/infrastructure/context_handoff.md

Subcommands
  check   UserPromptSubmit hook. Reads the hook JSON on stdin, measures how full the
          context is from the transcript's last usage record, and once it crosses
          HANDOFF_TOKENS (default 170,000, under the 200k auto-compact window) prints an instruction
          for Claude to write the handoff and open a new session. Once per session per
          5-point band. Fails open: always exit 0, prints nothing on any error.
  path    Print the handoff file path for the current git branch.
  prompt  Print the opening prompt for the new session (handoff text embedded).
  session-args  Print the create_session repo arguments (source_url + source_revision = current branch; on detached
          HEAD a local claude/handoff-<short sha> branch is created and named) as JSON.
          A cloud session created WITHOUT them starts in /home/user with no repo and no hooks (7 Dec root cause).
  launch  Open a new local Claude Code window seeded with the handoff.
          Windows: Windows Terminal tab (falls back to a cmd window).
          macOS:   Terminal.app window via osascript.
          Default is a dry run that prints the command; --go runs it.
          Once per handoff version (ledger), --force to repeat.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE_DIR = ROOT / ".tmp" / "context_handoff"
HANDOFF_DIR = ROOT / ".tmp" / "handoff"
MAX_EMBED_CHARS = 12000
REPO_URL = "https://github.com/dmazumdar186/deb-antigravity-claude-workspace"
DEFAULT_WINDOW = 200_000
BAND = 5


def _branch() -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as e:  # no git: branch name is cosmetic
        print(f"context_handoff: git branch lookup failed: {e}", file=sys.stderr)
        out = ""
    return out or "detached"


def _git(*args: str) -> tuple[int, str]:
    try:
        p = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=5)
        return p.returncode, p.stdout.strip()
    except (OSError, subprocess.SubprocessError) as e:
        print(f"context_handoff: git {args[0]} failed: {e}", file=sys.stderr)
        return 1, ""


def _detached() -> bool:
    return _branch() in ("HEAD", "detached")


def handoff_branch() -> str:
    """Branch the new cloud session starts on. Detached HEAD: claude/handoff-<short sha> (session-args creates it),
    so instructions() and session_args() always name the same, pushable branch."""
    if not _detached():
        return _branch()
    sha = _git("rev-parse", "--short", "HEAD")[1]
    return f"claude/handoff-{sha}" if sha else "main"


def session_args(branch: str | None = None, create: bool = False) -> dict:
    """create_session arguments that start the new cloud session INSIDE the repo (so its hooks load).
    create=True (the session-args subcommand): on detached HEAD, create the local handoff branch at HEAD."""
    rev = branch or handoff_branch()
    if (create and branch is None and _detached() and rev != "main"
            and _git("rev-parse", "--verify", "-q", f"refs/heads/{rev}")[0] != 0):
        _git("branch", rev, "HEAD")
    return {"source_url": REPO_URL, "source_revision": rev}


def push_command(br: str) -> str:
    """The push the instructions name; on detached HEAD it creates the handoff branch first."""
    if _detached() and br != "main":
        return f"git branch {br} HEAD 2>/dev/null; git push -u origin {br}"
    return f"git push -u origin {br}"


def handoff_path(branch: str | None = None) -> Path:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", branch or _branch())
    return HANDOFF_DIR / f"{safe}.md"


# ---------- measuring ----------


def _latest_usage_record(transcript: Path, chunk: int = 1_000_000, cap: int = 16_000_000) -> dict | None:
    """Newest main-thread record carrying usage; reads backwards in chunks (rows can be >250 kB)."""
    try:
        size = transcript.stat().st_size
        with transcript.open("rb") as f:
            read = chunk
            while True:
                start = max(0, size - read)
                f.seek(start)
                lines = f.read(size - start).decode("utf-8", "replace").splitlines()
                if start > 0:
                    lines = lines[1:]  # first line may be cut mid-row
                rec = _scan(lines)
                if rec or start == 0 or read >= cap:
                    return rec
                read *= 4
    except OSError:
        return None


def last_usage_tokens(transcript: Path) -> int | None:
    """Context size of the latest assistant turn = input + cache read + cache write."""
    rec = _latest_usage_record(transcript)
    return rec["_total"] if rec else None


def transcript_model(transcript: Path) -> str:
    rec = _latest_usage_record(transcript)
    return str(((rec or {}).get("message") or {}).get("model") or "")


def _scan(lines: list[str]) -> dict | None:
    for line in reversed(lines):
        if '"usage"' not in line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("isSidechain"):
            continue
        usage = (rec.get("message") or {}).get("usage") or rec.get("usage")
        if not isinstance(usage, dict):
            continue
        total = sum(
            int(usage.get(k) or 0)
            for k in (
                "input_tokens",
                "cache_read_input_tokens",
                "cache_creation_input_tokens",
            )
        )
        if total > 0:
            rec["_total"] = total
            return rec
    return None


# Verified windows. claude-opus-5-5: get_session context_usage.max_tokens 1000000 (2026-12-06).
KNOWN_WINDOWS = {"claude-opus-5-5": 1_000_000}


def window_tokens(transcript_model: str = "", used: int = 0) -> int:
    env = os.environ.get("CONTEXT_WINDOW_TOKENS", "").strip()
    if env.isdigit() and int(env) > 0:
        return int(env)
    m = transcript_model.lower()
    if "[1m]" in m or used > DEFAULT_WINDOW:
        return 1_000_000
    return KNOWN_WINDOWS.get(m.split("[")[0], DEFAULT_WINDOW)


def _done_marker(transcript: str) -> Path:
    key = hashlib.sha256(str(Path(transcript).resolve()).encode("utf-8")).hexdigest()[:16]
    return STATE_DIR / f"done_{key}.json"


def _newest_transcript() -> Path | None:
    """The session running `done` is the one writing to its transcript right now."""
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    # this project's transcripts only (Claude Code names the folder after the cwd), so a concurrent
    # session in another project can never be marked by mistake
    proj = base / re.sub(r"[^A-Za-z0-9]", "-", str(ROOT))
    rows = [p for p in proj.glob("*.jsonl") if p.is_file()]
    return max(rows, key=lambda p: p.stat().st_mtime) if rows else None


def mark_done(transcript: str | None = None) -> Path | None:
    t = transcript or _newest_transcript()
    if not t:
        return None
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    marker = _done_marker(str(t))
    marker.write_text(json.dumps({"transcript": str(t), "handoff": handoff_path().stem}), encoding="utf-8")
    return marker


DEFAULT_HANDOFF_TOKENS = 170_000  # ~95k fixed prefix (measured 7 Dec) + ~75k working context
AUTO_COMPACT_WINDOW = 200_000  # settings.json CLAUDE_CODE_AUTO_COMPACT_WINDOW (backstop above the handoff)


def measure(data: dict) -> float | None:
    tpath = data.get("transcript_path")
    if not tpath:
        return None
    rec = _latest_usage_record(Path(tpath))
    if not rec:
        return None
    return 100.0 * rec["_total"] / _token_limit()  # % of the absolute handoff limit (100 = hand off)


def tokens_used(data: dict) -> int | None:
    tpath = data.get("transcript_path")
    rec = _latest_usage_record(Path(tpath)) if tpath else None
    return rec["_total"] if rec else None


def _token_limit() -> int:
    """Absolute handoff limit in tokens (operator 2026-12-07: a number, not a % of the window). Quality loss and
    per-call cost both scale with absolute tokens, not with the window (docs/reference/context_threshold_2026-12-07.md)."""
    raw = os.environ.get("HANDOFF_TOKENS", str(DEFAULT_HANDOFF_TOKENS)).strip().replace("_", "")
    val = int(raw) if raw.isdigit() else DEFAULT_HANDOFF_TOKENS
    return min(max(val, 100_000), 900_000)  # floor: above the ~95k fixed prefix; ceiling: below a 1M window


def stop(stdin_text: str) -> str:
    """Stop hook: block the turn from ending past the threshold until the new session is open."""
    try:
        data = json.loads(stdin_text or "{}")
    except ValueError:
        return ""
    if not isinstance(data, dict) or data.get("stop_hook_active"):
        return ""  # already blocked once this turn: never loop
    pct = measure(data)
    if pct is None or pct < _threshold() or _done_marker(data["transcript_path"]).exists():
        return ""
    return json.dumps({"decision": "block", "reason": instructions(pct)})


def _threshold() -> int:
    return 100  # measure() is a % of the absolute token limit, so 100 means "limit reached"


def check(stdin_text: str) -> str:
    """Return the hook text to print ('' when below threshold or already told)."""
    try:
        data = json.loads(stdin_text or "{}")
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    session = str(data.get("session_id") or "unknown")
    pct = measure(data)
    if pct is None or _done_marker(data["transcript_path"]).exists():
        return ""
    limit = _threshold()
    if pct < limit:
        return ""
    band = int(pct // BAND) * BAND
    marker = STATE_DIR / f"told_{re.sub(r'[^A-Za-z0-9_-]', '_', session)}.json"
    try:
        seen = json.loads(marker.read_text(encoding="utf-8")) if marker.exists() else {}
    except (OSError, ValueError):
        seen = {}
    if seen.get("band", -1) >= band:
        return ""
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            json.dumps({"band": band, "pct": round(pct, 1)}), encoding="utf-8"
        )
    except OSError:
        pass
    return instructions(pct)


def instructions(pct: float) -> str:
    rel = handoff_path().relative_to(ROOT).as_posix()
    br = handoff_branch()
    return (
        f"[context-handoff] Context is ~{int(pct * _token_limit() / 100):,} tokens "
        f"(handoff at {_token_limit():,}; auto-compact window {AUTO_COMPACT_WINDOW:,}). "
        "Finish the current atomic step, commit and push, then hand off now:\n"
        f"1. Write {rel}: goal, done so far (with commit shas), running background jobs (output path; do not "
        "re-run), decisions made (do not re-open), then every open item in exactly one bucket: Go-approved (each "
        "with the operator's verbatim quote and date, or the standing order it falls under), Waiting on operator, "
        "Ideas (proposed by Claude, not approved: never act on them; when unsure it is an Idea); files in play. "
        "Under 12,000 chars.\n"
        "2. Open the new context with that handoff as its first prompt "
        "(`python3 execution/infrastructure/context_handoff.py prompt` prints it):\n"
        f"   - cloud session: push first (`{push_command(br)}`), then "
        f"mcp__claude-code-remote__create_session(prompt=<that text>, title=<task>, source_url=\"{REPO_URL}\", "
        f"source_revision=\"{br}\"). Never omit source_url: without it the new session starts with no repo and "
        "no workspace hooks (no brain, no token cap)\n"
        "   - Claude desktop app: mcp__ccd_session__start_session(title=<task>, prompt=<that text>, "
        'initiation="own_initiative"); it shows as a card the operator starts with one click\n'
        "   - terminal CLI on Windows/macOS: `python3 execution/infrastructure/context_handoff.py launch --go`\n"
        "3. Run `python3 execution/infrastructure/context_handoff.py done`, tell the operator in one line "
        "that the work continues in the new session, then stop here."
    )


# ---------- prompt / launch ----------


def build_prompt(path: Path, embed: bool = True) -> str:
    rel = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path)
    head = (
        f"Continue the work handed off from a previous context window "
        f"(branch {handoff_branch()}). "
    )
    if not embed:
        return head + f"Read {rel} first, then do only its Go-approved steps. Never act on its Ideas."
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        text = ""
    if not text:
        raise SystemExit(f"handoff file missing or empty: {rel}")
    if len(text) > MAX_EMBED_CHARS:
        text = text[:MAX_EMBED_CHARS] + f"\n[truncated; full file at {rel}]"
    return head + "Handoff:\n\n" + text + "\n\nDo only its Go-approved steps, never its Ideas, and re-run nothing listed as running."


def launch_command(system: str, prompt: str, cwd: Path, claude_exe: str | None = None) -> list[str] | None:
    if system == "Windows":
        if re.search(r'[%^&|<>"!;]', prompt):
            raise ValueError("prompt holds cmd metacharacters; refusing to pass it through cmd")
        # a quoted path with spaces breaks cmd /k quote parsing; PATH lookup of "claude" is equivalent
        exe = claude_exe if claude_exe and " " not in claude_exe else "claude"
        # claude from npm is claude.cmd: CreateProcess will not run it without cmd /k
        run = ["cmd", "/k", exe, prompt]
        if shutil.which("wt") or shutil.which("wt.exe"):
            return ["wt", "-w", "new", "new-tab", "-d", str(cwd)] + run
        return ["cmd", "/c", "start", "", "/D", str(cwd)] + run
    if system == "Darwin":
        inner = f"cd {shlex.quote(str(cwd))} && claude {shlex.quote(prompt)}"
        esc = inner.replace("\\", "\\\\").replace('"', '\\"')
        return [
            "osascript",
            "-e",
            f'tell application "Terminal" to do script "{esc}"',
            "-e",
            'tell application "Terminal" to activate',
        ]
    return None


def launch(go: bool, force: bool, system: str | None = None) -> int:
    path = handoff_path()
    prompt = build_prompt(path, embed=False)  # same machine: point at the file
    build_prompt(path)  # fail loud if the handoff is missing or empty
    system = system or platform.system()
    exe = shutil.which("claude")
    try:
        cmd = launch_command(system, prompt, ROOT, exe)
    except ValueError as e:
        print(f"LAUNCH FAILED: {e}", file=sys.stderr)
        return 1
    if cmd is None:
        print(
            "No local terminal here (cloud/Linux). Push the branch, then use "
            "mcp__claude-code-remote__create_session with prompt=`context_handoff.py prompt` and the repo "
            f"arguments from `context_handoff.py session-args`: {json.dumps(session_args(create=True))}"
        )
        return 2
    if go and system == platform.system() and not exe:
        print("LAUNCH FAILED: `claude` is not on PATH. Install Claude Code or open the desktop app "
              "and start a session with `context_handoff.py prompt`.", file=sys.stderr)
        return 1
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    ledger = STATE_DIR / "launched.json"
    try:
        done = json.loads(ledger.read_text(encoding="utf-8")) if ledger.exists() else {}
    except (OSError, ValueError):
        done = {}
    if done.get(digest) and not force:
        print(
            f"Already launched for this handoff ({done[digest]}); --force to open another."
        )
        return 0
    if not go:
        print(
            "DRY RUN (add --go):",
            (
                subprocess.list2cmdline(cmd)
                if system == "Windows"
                else " ".join(shlex.quote(c) for c in cmd)
            ),
        )
        return 0
    try:
        subprocess.Popen(cmd, cwd=str(ROOT))
    except OSError as e:
        print(
            f'LAUNCH FAILED: {e}. Fallback: open a terminal in {ROOT} and run: claude "{prompt}"',
            file=sys.stderr,
        )
        return 1
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    done[digest] = str(path.relative_to(ROOT).as_posix())
    ledger.write_text(json.dumps(done, indent=1), encoding="utf-8")
    print(f"Launched a new Claude Code window seeded with {done[digest]}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("path")
    sub.add_parser("prompt")
    sub.add_parser("stop")
    sub.add_parser("done")
    sub.add_parser("session-args")
    lp = sub.add_parser("launch")
    lp.add_argument("--go", action="store_true", help="actually open the window")
    lp.add_argument(
        "--force", action="store_true", help="launch even if already launched"
    )
    lp.add_argument("--os", dest="system", choices=["Windows", "Darwin", "Linux"])
    a = ap.parse_args(argv)
    if a.cmd == "check":
        try:
            out = check(sys.stdin.read())
        except Exception as e:  # hook must fail open; never block the prompt
            print(f"context_handoff check failed: {e}", file=sys.stderr)
            out = ""
        if out:
            print(out)
        return 0
    if a.cmd == "stop":
        try:
            out = stop(sys.stdin.read())
        except Exception as e:  # hook must fail open; never trap the session
            print(f"context_handoff stop failed: {e}", file=sys.stderr)
            out = ""
        if out:
            print(out)
        return 0
    if a.cmd == "done":
        marker = mark_done()
        if not marker:
            print("no transcript found; nothing marked", file=sys.stderr)
            return 1
        print(f"handoff marked done for {json.loads(marker.read_text(encoding='utf-8'))['transcript']}")
        return 0
    if a.cmd == "session-args":
        print(json.dumps(session_args(create=True)))
        return 0
    if a.cmd == "path":
        print(handoff_path().relative_to(ROOT).as_posix())
        return 0
    if a.cmd == "prompt":
        print(build_prompt(handoff_path()))
        return 0
    return launch(a.go, a.force, a.system)


if __name__ == "__main__":
    sys.exit(main())
