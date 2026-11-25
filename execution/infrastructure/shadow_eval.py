"""Shadow evals: grade every turn's changes against the eval sheet of the workflow they belong to.

description: Stop-hook evaluator (directive: directives/infrastructure/shadow_eval.md). At the end of every turn in
             every session it finds the files this turn changed (since the session's last watermark), maps each to
             the workflow(s) whose evals/<slug>/rubric.json `applies_to` globs match, and asks Jev every non-
             deterministic question of that sheet about the change (one decide call per workflow). Scores go to
             .tmp/shadow_eval/log.jsonl. A confident "no" (P(yes) < BLOCK_BELOW) blocks the stop once per finding set
             so the agent fixes it before the operator sees the work. Advisory on every other path: no key, Jev
             error, budget reached or any crash logs and never blocks (fail open). Daily Jev cap SHADOW_MAX_USD_DAY.
inputs: `hook` reads Stop-hook JSON on stdin (session_id, stop_hook_active); `run --files F... [--live]` for a manual
        run (offline unless --live); `report [--days N]`. Env OPENROUTER_API_KEY (via jev_client).
outputs: stdout Stop decision JSON ({"decision":"block","reason":...}) only when blocking; .tmp/shadow_eval/
         {log.jsonl, state_<session>.json, spend_<date>.txt}; ledger row (caller=shadow_eval) in .tmp/jev_ledger.jsonl.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import subprocess
import time
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

try:  # no secrets read here directly; jev_client reads its key from the environment
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # the hook must run without third-party packages
    pass

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

EVALS = ROOT / "evals"
STATE = ROOT / ".tmp" / "shadow_eval"
BLOCK_BELOW = 0.2  # P(yes) under this = confident "no": block once
UNSURE_BELOW = 0.7  # 0.2..0.7 = logged as unsure, never blocks
SHADOW_MAX_USD_DAY = 0.25
MAX_DIFF_CHARS = 12_000
HOOK_BUDGET_S = 40.0  # Stop hook timeout is 60 s; later workflows are logged unmeasured
MIN_CALL_S = 3.0
MAX_BLOCK_ITEMS = 10
MAX_BLOCKS_PER_HOUR = 3  # after this, findings are logged, not blocked (stop_hook_active loop guard)
SKIP_PREFIXES = (
    ".tmp/",
    "evals/",
    ".claude/brain/eval/observations/",
    ".claude/worktrees/",
    "node_modules/",
)


def _git(*args: str) -> str:
    try:
        r = subprocess.run(
            ["git", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


def load_rubrics(evals: Path = EVALS) -> list[dict]:
    out = []
    for p in sorted(evals.glob("*/rubric.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue  # a broken sheet is reported by eval_run.py; the shadow pass skips it
        if d.get("applies_to") and d.get("questions"):
            d["_slug"] = p.parent.name
            out.append(d)
    return out


def match(rubrics: list[dict], files: list[str]) -> dict[str, list[str]]:
    """slug -> changed files whose path matches one of the sheet's applies_to globs."""
    hits: dict[str, list[str]] = {}
    for f in files:
        if f.startswith(SKIP_PREFIXES):
            continue
        for r in rubrics:
            if any(fnmatch.fnmatch(f, g) for g in r["applies_to"]):
                hits.setdefault(r["_slug"], []).append(f)
    return hits


def _sha_file(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except OSError:
        return "missing"


def _porcelain_paths(raw: str) -> set[str]:
    """Paths from `git status --porcelain -z`: entries are "XY path"; a rename/copy is followed by its old path."""
    out, parts, k = set(), raw.split("\0"), 0
    while k < len(parts):
        ent = parts[k]
        k += 1
        if len(ent) < 4:
            continue
        out.add(ent[3:])
        if ent[0] in "RC":  # the next field is the source path of the rename/copy
            k += 1
    return out


def changed_files(state: dict) -> tuple[list[str], dict]:
    """Files changed since the last watermark: commits since state['head'] plus dirty files whose content hash moved."""
    head = _git("rev-parse", "HEAD").strip()
    files: set[str] = set()
    if state.get("head") and head and state["head"] != head:
        files |= {f for f in _git("diff", "--name-only", "-z", f"{state['head']}..{head}").split("\0") if f}
    dirty = _porcelain_paths(_git("status", "--porcelain", "-z", "--untracked-files=all"))
    hashes = {f: _sha_file(ROOT / f) for f in dirty}
    files |= {f for f, h in hashes.items() if state.get("dirty", {}).get(f) != h}
    first_run = not state.get("head")
    new_state = {"head": head, "dirty": hashes, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return ([] if first_run else sorted(files)), new_state


def change_text(files: list[str], base: str | None) -> str:
    parts = []
    for f in files:
        d = _git("diff", base, "--", f) if base else ""
        if not d.strip():
            p = ROOT / f
            if p.is_file() and p.resolve().is_relative_to(ROOT):
                try:
                    d = f"(new or uncommitted file {f})\n" + p.read_text(
                        encoding="utf-8", errors="replace"
                    )
                except OSError:
                    d = f"(unreadable {f})"
            else:
                d = f"(deleted {f})"
        parts.append(f"### {f}\n{d}")
    text = "\n\n".join(parts)
    return (
        text if len(text) <= MAX_DIFF_CHARS else text[:MAX_DIFF_CHARS] + "\n[truncated]"
    )


def questions_for(rubric: dict) -> dict[str, dict]:
    from execution.modules import jev_client as jev  # noqa: PLC0415

    qs = {}
    for q in rubric["questions"]:
        if q.get("shadow") is False:
            continue  # operator's call (e.g. agreement terms): never auto-judged
        if q.get("grader") == "deterministic":
            continue  # computed checks run in eval_run.py, not on a diff
        qs[q["id"]] = jev.noul(
            f"About this change to the '{rubric['_slug']}' workflow: {q['text']} If the change does not touch this "
            "question at all, answer true.",
            q.get("true_when", "yes"),
            q.get("false_when", "no"),
        )
    return qs


def _spent_today() -> float:
    p = STATE / f"spend_{date.today().isoformat()}.txt"
    try:
        return float(p.read_text().strip() or 0)
    except (OSError, ValueError):
        return 0.0


def _add_spend(usd: float) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / f"spend_{date.today().isoformat()}.txt").write_text(
        f"{_spent_today() + usd:.6f}"
    )


def evaluate(
    hits: dict[str, list[str]],
    rubrics: list[dict],
    base: str | None,
    live: bool,
    decide: Callable[..., Any] | None = None,
    deadline: float | None = None,
) -> list[dict]:
    """One row per (workflow, question). verdict: pass | unsure | fail | unmeasured."""
    from execution.modules import eval_sheet as es  # noqa: PLC0415

    by = {r["_slug"]: r for r in rubrics}
    real_jev = False
    rows: list[dict] = []
    for slug, files in sorted(hits.items()):
        qs = questions_for(by[slug])
        if not qs:
            continue
        state = {
            "workflow": slug,
            "directive": by[slug].get("directive", ""),
            "change": change_text(files, base),
        }
        est = es.estimate_usd([state], qs)
        reason = None
        if not live:
            reason = "offline run"
        elif _spent_today() + est > SHADOW_MAX_USD_DAY:
            reason = f"daily shadow cap ${SHADOW_MAX_USD_DAY:.2f} reached"
        res = None
        if reason is None:
            if decide is None:
                from execution.modules import jev_client as jev  # noqa: PLC0415

                if not jev.available():
                    reason = "no Jev key"
                else:
                    decide = jev.decide
                    real_jev = True
            left = (deadline - time.monotonic()) if deadline is not None else None
            if reason is None and left is not None and left < MIN_CALL_S:
                reason = "turn time budget reached"
            if reason is None:
                res = decide(state, qs, timeout_s=min(8.0, left)) if (left is not None and real_jev) else decide(state, qs)
                cost = float(getattr(res, "cost_usd", 0.0) or 0.0)
                _add_spend(cost)
                from execution.modules import jev_client as jev  # noqa: PLC0415

                jev.append_ledger(
                    {
                        "caller": "shadow_eval",
                        "workflow": slug,
                        "cost": cost,
                        "calls": 1,
                        "estimate": round(est, 6),
                    },
                    ROOT / ".tmp" / "jev_ledger.jsonl",
                )
                if getattr(res, "error", None):
                    reason = f"jev error: {res.error}"
        for q in by[slug]["questions"]:
            if q["id"] not in qs:
                continue
            row = {
                "workflow": slug,
                "qid": q["id"],
                "axis": q["axis"],
                "text": q["text"],
                "files": files,
                "source": q.get("source", ""),
            }
            if reason:
                row.update(verdict="unmeasured", reason=reason)
            else:
                p = res.noul(q["id"], default=-1.0)
                if p < 0:
                    row.update(verdict="unmeasured", reason="no answer")
                else:
                    row.update(
                        p_yes=round(p, 3),
                        verdict=(
                            "fail"
                            if p < BLOCK_BELOW
                            else "unsure" if p < UNSURE_BELOW else "pass"
                        ),
                    )
            rows.append(row)
    return rows


def _log(rows: list[dict], session: str) -> None:
    if not rows:
        return
    STATE.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with (STATE / "log.jsonl").open("a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(
                json.dumps({"ts": ts, "session": session, **r}, ensure_ascii=False)
                + "\n"
            )


def block_reason(rows: list[dict]) -> str | None:
    fails = [r for r in rows if r["verdict"] == "fail"]
    if not fails:
        return None
    lines = [f"Shadow eval: {len(fails)} confident NO on this turn's changes. Fix each (or show it is a false alarm "
             "with evidence), then continue:"]
    for i, r in enumerate(fails[:MAX_BLOCK_ITEMS], 1):
        lines.append(f"{i}. [{r['workflow']} / {r['axis']}] {r['text'][:140]} (P(yes)={r['p_yes']}; files: "
                     f"{', '.join(r['files'][:3])[:160]}; rule: {r['source'][:100]})")
    if len(fails) > MAX_BLOCK_ITEMS:
        lines.append(f"(+{len(fails) - MAX_BLOCK_ITEMS} more in .tmp/shadow_eval/log.jsonl)")
    return "\n".join(lines)


def _state_path(session: str) -> Path:
    safe = "".join(c for c in session if c.isalnum() or c in "-_")[:80] or "default"
    return STATE / f"state_{safe}.json"


def cmd_hook(
    raw: str, decide: Callable[..., Any] | None = None, live: bool = True
) -> str:
    """Stop hook body. Returns the stdout to print ('' unless blocking). Never raises."""
    try:
        ev = json.loads(raw or "{}")
    except json.JSONDecodeError:
        ev = {}
    session = str(ev.get("session_id") or "default")
    sp = _state_path(session)
    try:
        state = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    except (OSError, json.JSONDecodeError):
        state = {}
    files, new_state = changed_files(state)
    new_state["blocked"] = state.get("blocked", [])[-50:]
    new_state["block_times"] = [t for t in state.get("block_times", []) if t > time.time() - 3600]
    STATE.mkdir(parents=True, exist_ok=True)
    sp.write_text(json.dumps(new_state), encoding="utf-8")  # advance first: a killed hook never re-spends
    rubrics = load_rubrics()
    hits = match(rubrics, files)
    deadline = time.monotonic() + HOOK_BUDGET_S
    rows = evaluate(hits, rubrics, state.get("head"), live=live, decide=decide, deadline=deadline) if hits else []
    if rows and all(r.get("reason") == "no Jev key" for r in rows):
        rows = [{"workflow": "*", "qid": "*", "axis": "-", "text": "no Jev key", "files": [], "source": "",
                 "verdict": "unmeasured", "reason": "no Jev key", "questions": len(rows)}]
    _log(rows, session)
    reason = block_reason(rows)
    key = hashlib.sha256((reason or "").encode()).hexdigest()[:16] if reason else None
    already = key is not None and key in new_state["blocked"]
    throttled = len(new_state["block_times"]) >= MAX_BLOCKS_PER_HOUR
    if reason and not already and not throttled:
        new_state["blocked"].append(key)
        new_state["block_times"].append(time.time())
        sp.write_text(json.dumps(new_state), encoding="utf-8")
        return json.dumps({"decision": "block", "reason": reason})
    return ""


def cmd_report(days: int) -> int:
    log = STATE / "log.jsonl"
    rows = (
        [
            json.loads(ln)
            for ln in log.read_text(encoding="utf-8").splitlines()
            if ln.strip()
        ]
        if log.exists()
        else []
    )
    cutoff = datetime.now(timezone.utc).timestamp() - days * 86400
    rows = [r for r in rows if datetime.fromisoformat(r["ts"]).timestamp() >= cutoff]
    tally: dict[str, dict[str, int]] = {}
    for r in rows:
        t = tally.setdefault(
            r["workflow"], {"pass": 0, "unsure": 0, "fail": 0, "unmeasured": 0}
        )
        t[r["verdict"]] += 1
    print(
        f"shadow evals, last {days} day(s): {len(rows)} graded questions over {len(tally)} workflow(s)"
    )
    for wf, t in sorted(tally.items(), key=lambda kv: -kv[1]["fail"]):
        print(
            f"  {wf:34} pass {t['pass']:4}  unsure {t['unsure']:4}  fail {t['fail']:4}  unmeasured {t['unmeasured']:4}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("hook")
    r = sub.add_parser("run")
    r.add_argument("--files", nargs="+", required=True)
    r.add_argument(
        "--base", default=None, help="git ref to diff against (default: whole file)"
    )
    r.add_argument("--live", action="store_true")
    p = sub.add_parser("report")
    p.add_argument("--days", type=int, default=7)
    a = ap.parse_args(argv)
    if a.cmd == "hook":
        try:
            out = cmd_hook(sys.stdin.read())
        except (
            Exception
        ) as exc:  # noqa: BLE001 - a Stop hook must never crash the session; logged below
            STATE.mkdir(parents=True, exist_ok=True)
            with (STATE / "errors.log").open("a", encoding="utf-8") as fh:
                fh.write(
                    f"{datetime.now(timezone.utc).isoformat()} {type(exc).__name__}: {exc}\n"
                )
            return 0
        if out:
            print(out)
        return 0
    if a.cmd == "run":
        rubrics = load_rubrics()
        hits = match(rubrics, a.files)
        rows = evaluate(hits, rubrics, a.base, live=a.live)
        for row in rows:
            print(
                f"{row['verdict']:10} {row['workflow']:28} {row.get('p_yes', '-')!s:6} {row['text'][:90]}"
            )
        if not hits:
            print("no eval sheet applies to these files")
        return 1 if any(r["verdict"] == "fail" for r in rows) else 0
    return cmd_report(a.days)


if __name__ == "__main__":
    sys.exit(main())
