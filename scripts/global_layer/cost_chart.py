"""Chart cumulative session cost vs turn from the cost ledger (SVG, no dependencies).

description: Reads ~/.claude/global_layer/cost_ledger.jsonl, plots cumulative USD vs turn per session (latest N
             sessions) and prints a fit summary: cum ~ a*turn^k (k~1 linear, k~2 quadratic) per session.
inputs: --ledger (default the installed ledger), --out (default .tmp/cost_chart.svg), --sessions N (default 5)
outputs: the SVG file (never Read it into the main context) + one text line per session on stdout
Directive: directives/infrastructure/context_handoff.md (section "Cost ledger")
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path

COLORS = ["#2a6fdb", "#d1495b", "#2e933c", "#e08e0b", "#7a4fbf", "#555555"]


def load(ledger: Path) -> dict[str, list[tuple[int, float, int]]]:
    out: dict[str, list[tuple[int, float, int]]] = {}
    if not ledger.exists():
        return out
    for line in ledger.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
            out.setdefault(r["session_id"], []).append(
                (
                    int(r["turn"]),
                    float(r["cum_cost_usd"]),
                    int(r.get("context_tokens") or 0),
                )
            )
        except (ValueError, KeyError, TypeError):
            continue
    return out


def exponent(pts: list[tuple[int, float, int]]) -> float | None:
    """Least-squares slope of log(cum) on log(turn): the power k in cum ~ turn^k."""
    xy = [(math.log(t), math.log(c)) for t, c, _ in pts if t > 0 and c > 0]
    if len(xy) < 3:
        return None
    n = len(xy)
    mx, my = sum(x for x, _ in xy) / n, sum(y for _, y in xy) / n
    den = sum((x - mx) ** 2 for x, _ in xy)
    return None if den == 0 else sum((x - mx) * (y - my) for x, y in xy) / den


def svg(series: dict[str, list[tuple[int, float, int]]]) -> str:
    W, H, P = 720, 420, 50
    mt = max((t for s in series.values() for t, _, _ in s), default=1) or 1
    mc = max((c for s in series.values() for _, c, _ in s), default=1.0) or 1.0
    sx = lambda t: P + (W - 2 * P) * t / mt  # noqa: E731
    sy = lambda c: H - P - (H - 2 * P) * c / mc  # noqa: E731
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" '
        f'font-size="12"><rect width="100%" height="100%" fill="#fff"/>',
        f'<line x1="{P}" y1="{H-P}" x2="{W-P}" y2="{H-P}" stroke="#333"/>',
        f'<line x1="{P}" y1="{P}" x2="{P}" y2="{H-P}" stroke="#333"/>',
        f'<text x="{W/2}" y="{H-12}" text-anchor="middle">turn (max {mt})</text>',
        f'<text x="12" y="{P-14}">cumulative USD (max {mc:.2f})</text>',
    ]
    for i, (sid, pts) in enumerate(series.items()):
        col = COLORS[i % len(COLORS)]
        d = " ".join(f"{sx(t):.1f},{sy(c):.1f}" for t, c, _ in sorted(pts))
        parts.append(
            f'<polyline fill="none" stroke="{col}" stroke-width="2" points="{d}"/>'
        )
        k = exponent(pts)
        parts.append(
            f'<text x="{W-P-220}" y="{P+16*i}" fill="{col}">{sid[:8]} k={k:.2f}</text>'
            if k is not None
            else f'<text x="{W-P-220}" y="{P+16*i}" fill="{col}">{sid[:8]}</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    cfg = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ledger", default=str(cfg / "global_layer" / "cost_ledger.jsonl"))
    ap.add_argument("--out", default=".tmp/cost_chart.svg")
    ap.add_argument("--sessions", type=int, default=5)
    a = ap.parse_args(argv)
    data = load(Path(a.ledger))
    if not data:
        print(f"no ledger rows in {a.ledger}")
        return 0
    keep = dict(list(data.items())[-max(1, a.sessions) :])
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg(keep), encoding="utf-8")
    for sid, pts in keep.items():
        k = exponent(pts)
        t, c, ctx = sorted(pts)[-1]
        print(
            f"{sid[:8]} turns={t} cum=${c:.2f} last_ctx={ctx} k={'n/a' if k is None else f'{k:.2f}'}"
        )
    print(f"chart: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
