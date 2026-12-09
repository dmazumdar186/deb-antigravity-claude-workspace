"""PreToolUse gate: a wake this session schedules for itself must land while its prompt cache is warm.

description: Refuse send_later / ScheduleWakeup delays of 56 min to 9 h (the main cache TTL is 1 h; a later wake
    rewrites the whole prefix at 2x input instead of reading it at 0.1x). Measured 2026-12-09: 8 cold wakes after
    61-92 min gaps = 917,756 written tokens, 38.1% of the main session's cache writes.
inputs: hook JSON on stdin (tool_name, tool_input). Escape hatch: the word "cold-ok" in the message/prompt/reason.
outputs: exit 0 = allow; exit 2 + stderr reason = refuse. Any parse error allows (fail open: helper, not delivery).
"""

import datetime as dt
import json
import sys

WARM_MAX_MIN = 55  # 1 h TTL minus a 5 min margin
CHAIN_BREAK_EVEN_MIN = 540  # ~11 warm wakes (~25k token-eq each) cost about one cold rewrite (~280k): past 9 h, let it go cold


def minutes_out(tool: str, ti: dict) -> float | None:
    if tool.endswith("send_later"):
        if ti.get("delay_minutes") is not None:
            return float(ti["delay_minutes"])
        at = str(ti.get("at") or "")
        if (
            at and "[" not in at
        ):  # RFC3339 only; zone-bracket form is allowed through (fail open)
            t = dt.datetime.fromisoformat(at.replace("Z", "+00:00"))
            return (t - dt.datetime.now(dt.timezone.utc)).total_seconds() / 60
        return None
    if tool == "ScheduleWakeup" and not ti.get("stop"):
        return float(ti.get("delaySeconds") or 0) / 60
    return None


def main() -> int:
    try:
        d = json.load(sys.stdin)
        tool, ti = d.get("tool_name", ""), d.get("tool_input") or {}
        text = " ".join(
            str(ti.get(k) or "") for k in ("message", "prompt", "reason", "name")
        )
        m = minutes_out(tool, ti)
    except Exception as e:  # fail open: a broken helper must never block scheduling
        print(
            f"cache_warm_wake: allow (parse error {type(e).__name__})", file=sys.stderr
        )
        return 0
    if m is None or "cold-ok" in text or not (WARM_MAX_MIN < m <= CHAIN_BREAK_EVEN_MIN):
        return 0
    print(
        f"Refused: wake in {m:.0f} min lands after the 1 h prompt-cache TTL (cold rewrite ~2x the prefix). "
        f"Schedule <= {WARM_MAX_MIN} min and re-arm on wake, or put 'cold-ok' in the message if the wait "
        "cannot be split (then /compact first).",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
