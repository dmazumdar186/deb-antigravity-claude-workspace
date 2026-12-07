"""Per-turn token-cost ledger: user-level Stop hook.

description: On every Stop, read the transcript lines added since the last run, sum the usage of each distinct
             main-thread assistant message (one turn = many API calls), and append ONE JSONL row to
             ~/.claude/global_layer/cost_ledger.jsonl.
inputs: hook JSON on stdin (session_id, transcript_path); env CLAUDE_CONFIG_DIR, GJ_COST_LEDGER (override path),
        GJ_GLOBAL_LAYER_OFF=1 (off)
outputs: ledger row {ts, session_id, turn, calls, model, context_tokens, input, cache_read, cache_creation, output,
         turn_cost_usd, cum_cost_usd}; state/cost_<session>.json (byte offset, turn, cumulative)
contract: silent on stdout, always exit 0 (fail-open), incremental read (no full-transcript scan), idempotent: a
          re-fire with no new usage appends nothing.

Directive: directives/infrastructure/context_handoff.md (section "Cost ledger")
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path

try:
    import fcntl  # POSIX
except ImportError:  # Windows: no flock; concurrent Stops in one session are rare there, run unlocked
    fcntl = None

# USD per million tokens: (input, output, cache_read, cache_write_5m). ESTIMATE from list prices; edit when rates
# change. 1h cache writes = 2x input. Fable cache read is 0.025x input ($0.25), not 0.1x
# (.claude/rules/python-hardening.md rule 4). Unknown models fall back to DEFAULT (Opus rates).
PRICES = {
    "fable": (10.0, 50.0, 0.25, 12.5),
    "opus": (5.0, 25.0, 0.5, 6.25),
    "sonnet": (3.0, 15.0, 0.3, 3.75),
    "haiku": (1.0, 5.0, 0.1, 1.25),
}
DEFAULT = PRICES["opus"]


def n(v) -> int:
    """Token count; a malformed value counts 0 so one bad row never stalls the ledger."""
    try:
        return max(int(v or 0), 0)
    except (TypeError, ValueError):
        return 0


def rates(model: str) -> tuple[float, float, float, float]:
    m = (model or "").lower()
    for key, r in PRICES.items():
        if key in m:
            return r
    return DEFAULT


def call_cost(model: str, u: dict) -> float:
    inp, out, cread, cw5 = rates(model)
    cc = u.get("cache_creation")
    cc = cc if isinstance(cc, dict) else {}
    c1h = n(cc.get("ephemeral_1h_input_tokens"))
    c5m = n(cc.get("ephemeral_5m_input_tokens"))
    total_cc = n(u.get("cache_creation_input_tokens"))
    if c1h + c5m != total_cc:  # no breakdown: treat as 5m writes
        c5m, c1h = total_cc, 0
    return (
        n(u.get("input_tokens")) * inp
        + n(u.get("cache_read_input_tokens")) * cread
        + c5m * cw5
        + c1h * inp * 2.0
        + n(u.get("output_tokens")) * out
    ) / 1e6


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def run(hook: dict) -> dict | None:
    if not isinstance(hook, dict):
        return None
    sid = str(hook.get("session_id") or "")
    tpath = hook.get("transcript_path")
    if not sid or not tpath or not os.path.isfile(tpath):
        return None
    gl = config_dir() / "global_layer"
    ledger = Path(os.environ.get("GJ_COST_LEDGER") or gl / "cost_ledger.jsonl")
    safe = "".join(c for c in sid if c.isalnum() or c in "-_")[:80] or "unknown"
    state_p = gl / "state" / f"cost_{safe}.json"
    state_p.parent.mkdir(parents=True, exist_ok=True)
    # one fire at a time per session: concurrent Stops would double-count the same bytes
    with open(state_p.with_suffix(".lock"), "a") as lk:
        if fcntl:
            fcntl.flock(lk, fcntl.LOCK_EX)
        return _run_locked(sid, tpath, ledger, state_p)


def _fingerprint(tpath: str) -> str:
    st = os.stat(tpath)
    with open(tpath, "rb") as f:
        head = f.read(4096).split(b"\n", 1)[0]  # first line only: appends never change it
    return f"{st.st_ino}:{hashlib.sha1(head).hexdigest()[:16]}"


def _run_locked(sid: str, tpath: str, ledger: Path, state_p: Path) -> dict | None:
    try:
        st = json.loads(state_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    offset, turn, cum = (
        int(st.get("offset", 0)),
        int(st.get("turn", 0)),
        float(st.get("cum", 0.0)),
    )
    seen_last = st.get("last_id")
    size = os.path.getsize(tpath)
    fp = _fingerprint(tpath)
    if offset > size or st.get("fp") not in (None, fp):  # replaced/rewritten: start over
        offset, seen_last = 0, None
    calls: dict[str, tuple[str, dict]] = {}
    with open(tpath, "rb") as f:
        f.seek(offset)
        data = f.read()
    end = (
        data.rfind(b"\n") + 1
    )  # only complete lines; a partial last line is read next time
    for raw in data[:end].splitlines():
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        m = d.get("message") if isinstance(d, dict) else None
        if (
            d.get("type") != "assistant"
            or d.get("isSidechain")
            or not isinstance(m, dict)
        ):
            continue
        u, mid = m.get("usage"), m.get("id")
        if isinstance(u, dict) and mid and mid != seen_last:
            calls[mid] = (
                m.get("model") or "",
                u,
            )  # streamed duplicates share an id: last copy wins
    new_state = {**st, "offset": offset + end, "fp": fp}
    row = None
    if calls:
        last_model, last_u = list(calls.values())[-1]
        tot = {
            k: sum(n(u.get(k)) for _, u in calls.values())
            for k in (
                "input_tokens",
                "cache_read_input_tokens",
                "cache_creation_input_tokens",
                "output_tokens",
            )
        }
        cost = sum(call_cost(mo, u) for mo, u in calls.values())
        turn, cum = turn + 1, cum + cost
        row = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "session_id": sid,
            "turn": turn,
            "calls": len(calls),
            "model": last_model,
            "context_tokens": sum(
                n(last_u.get(k))
                for k in (
                    "input_tokens",
                    "cache_read_input_tokens",
                    "cache_creation_input_tokens",
                )
            ),
            "input": tot["input_tokens"],
            "cache_read": tot["cache_read_input_tokens"],
            "cache_creation": tot["cache_creation_input_tokens"],
            "output": tot["output_tokens"],
            "turn_cost_usd": round(cost, 6),
            "cum_cost_usd": round(cum, 6),
        }
        ledger.parent.mkdir(parents=True, exist_ok=True)
        with open(ledger, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        new_state.update(turn=turn, cum=round(cum, 6), last_id=list(calls)[-1])
    if new_state != st:
        tmp = state_p.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(new_state), encoding="utf-8")
        os.replace(tmp, state_p)
    return row


def main() -> int:
    if os.environ.get("GJ_GLOBAL_LAYER_OFF") == "1":
        return 0
    try:
        run(json.loads(sys.stdin.read() or "{}"))
    except Exception as e:  # fail-open: a ledger fault must never block a turn
        print(f"cost_ledger: {type(e).__name__}: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
