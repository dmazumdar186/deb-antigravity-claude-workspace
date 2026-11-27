"""Value/effort gate: does a change make the workspace more efficient per token? Measure before deploying.

description: Compares two git refs (base = before a change, head = after) on value per token. Value is the brain's
             effective recall ER on the labelled benchmark; effort is the tokens a session re-sends because of
             the brain + Jev router (fixed prefix every call, per-prompt injections that persist), plus Jev dollars.
             A paired bootstrap over benchmark prompts gives a 95% CI and P(gain > 0); the verdict is
             DEPLOY / REVERT / HOLD. $0: scores from the saved raw Jev picks, no model calls.
inputs: --base REF (default: HEAD~1), --head REF (default: working tree), --prompts N (prompts per session, 30),
        --calls C (model calls per prompt, 10), --router-chars (chars the Jev router injects per prompt, 130),
        --boot B (bootstrap resamples, 10000), --seed, --json, --base-raw PATH (Jev picks made on the base
        wording; pairs a reword comparison). Reads .claude/brain/eval/{benchmark.jsonl,labels.json},
        .tmp/brain_eval_jev_raw.json, and at each ref: .claude/brain/lessons/*.md strengths, brain.py caps,
        .claude/jev/state.json, model-invocable .claude/skills/*/SKILL.md descriptions.
outputs: a markdown table (or JSON with --json) on stdout; exit 0 DEPLOY/NOOP, 1 REVERT, 2 HOLD, 3 unmeasured.

Math (directives/infrastructure/value_effort.md):
  per prompt i, state s: H_i = |rel_i ∩ (got_i ∪ Core_s)|, R_i = |rel_i|, J_i = chars injected for prompt i
  ER_s = Σ H_i / Σ R_i
  F_s = core + model-invocable skill descriptions + CLAUDE.md + unscoped rules (re-sent on every call)
  A_s = mean J_i + router chars if the router is on                    (each prompt's injection persists)
  T_s = c · (N·F_s + A_s · N(N+1)/2) / 4                               (tokens per session, 4 chars/token)
  η_s = ER_s / T_s ;  G = η_head / η_base − 1 ;  VE = ΔER / ΔT (ER points per 1k tokens)
  paired bootstrap over prompts → 95% CI(ΔER), CI(G), P(G > 0)
  verdict: DEPLOY if P(G>0) ≥ 0.95 and CI_low(ΔER) ≥ −0.01; REVERT if P(G>0) ≤ 0.05; else HOLD (keep base).
"""

from __future__ import annotations

import argparse
import dataclasses
import itertools
import json
import random
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain
import brain_eval

CHARS_PER_TOKEN = 4.0
CACHE_READ = (
    0.1  # cache-read multiple of input price (Opus/Sonnet); first write is 1.25x
)
CACHE_WRITE = 1.25


def git_show(ref: str | None, rel: str) -> str | None:
    """File text at a ref; ref None = working tree. None when the file is absent."""
    if ref is None:
        p = ROOT / rel
        return p.read_text(encoding="utf-8") if p.is_file() else None
    r = subprocess.run(
        ["git", "show", f"{ref}:{rel}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return r.stdout if r.returncode == 0 else None


def git_ls(ref: str | None, rel: str) -> list[str]:
    if ref is None:
        d = ROOT / rel
        return (
            sorted(str(p.relative_to(ROOT)) for p in d.rglob("*") if p.is_file())
            if d.is_dir()
            else []
        )
    r = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", ref, rel],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return r.stdout.split() if r.returncode == 0 else []


def const(src: str, name: str, default: int) -> int:
    m = re.search(rf"^{name}\s*=\s*(\d+)", src, re.MULTILINE)
    return int(m.group(1)) if m else default


@dataclass
class State:
    ref: str
    strengths: dict[
        str, int
    ]  # lesson id -> strength at the ref (absent = not in the brain then)
    top_k: int
    max_chars: int
    core_max_chars: int
    core_max_items: int
    router_on: bool
    skill_desc_chars: int
    rules: dict[str, str] = field(default_factory=dict)  # lesson id -> rule text at the ref


def skill_desc_chars(ref: str | None) -> int:
    """Chars of descriptions that sit in every call's prefix (skills without disable-model-invocation)."""
    total = 0
    for f in git_ls(ref, ".claude/skills"):
        if not f.endswith("SKILL.md"):
            continue
        txt = git_show(ref, f) or ""
        head = txt.split("\n---", 1)[0]
        if re.search(r"^disable-model-invocation:\s*true", head, re.MULTILINE):
            continue
        m = re.search(r"^description:[ \t]*(.*)$", head, re.MULTILINE)
        if not m:
            continue
        val = m.group(1).strip()
        if val in {">", "|", ">-", "|-", ">+", "|+", ""}:  # YAML block scalar: the indented lines that follow
            rest = head[m.end():].split("\n")[1:]
            block = itertools.takewhile(lambda ln: not ln.strip() or ln.startswith((" ", "\t")), rest)
            val = " ".join(ln.strip() for ln in block if ln.strip())  # stop at the next top-level key
        total += len(val.strip("'\""))
    return total


def static_chars(ref: str | None) -> int:
    """CLAUDE.md + rules without `paths:` frontmatter: text re-sent on every call regardless of the prompt."""
    total = len(git_show(ref, "CLAUDE.md") or "")
    for f in git_ls(ref, ".claude/rules"):
        if f.endswith(".md"):
            txt = git_show(ref, f) or ""
            if not re.search(r"^paths:", txt.split("\n---", 1)[0], re.MULTILINE):
                total += len(txt)
    return total


def load_state(ref: str | None) -> State:
    src = git_show(ref, "execution/infrastructure/brain.py") or ""
    strengths: dict[str, int] = {}
    rules: dict[str, str] = {}
    for f in git_ls(ref, ".claude/brain/lessons"):
        if f.endswith(".md"):
            txt = git_show(ref, f) or ""
            m = re.search(r"^strength:\s*(\d+)", txt, re.MULTILINE)
            st = re.search(r"^status:\s*(\w+)", txt, re.MULTILINE)
            if m and (not st or st.group(1) == "active"):
                strengths[Path(f).stem] = int(m.group(1))
                try:  # rule text at the ref: label keys hash it, so a reworded lesson scores with its own labels
                    rules[Path(f).stem] = brain.parse(txt, Path(f)).rule
                except ValueError as exc:
                    print(f"value_effort: {f} at {ref}: {exc}", file=sys.stderr)
    try:
        router_on = bool(
            json.loads(git_show(ref, ".claude/jev/state.json") or "{}").get("enabled")
        )
    except json.JSONDecodeError:
        router_on = False
    return State(
        ref or "worktree",
        strengths,
        const(src, "PROMPT_TOP_K", brain.PROMPT_TOP_K),
        const(src, "PROMPT_MAX_CHARS", brain.PROMPT_MAX_CHARS),
        const(src, "CORE_MAX_CHARS", brain.CORE_MAX_CHARS),
        const(src, "CORE_MAX_ITEMS", brain.CORE_MAX_ITEMS),
        router_on,
        skill_desc_chars(ref) + static_chars(ref),
        rules,
    )


def per_prompt(
    state: State,
    lessons: list[brain.Lesson],
    bench: list[dict[str, Any]],
    labels: dict[str, float],
    picks: dict[str, dict[str, float]],
) -> tuple[list[tuple[int, int, int]], int]:
    """[(H_i, R_i, J_i)] for labelled prompts, plus core chars, with the brain configured as at the ref."""
    les = [x for x in lessons if x.id in state.strengths]
    for x in les:
        x.strength = state.strengths[x.id]
        x.rule = state.rules.get(x.id, x.rule)
    saved = (brain.CORE_MAX_CHARS, brain.CORE_MAX_ITEMS)
    brain.CORE_MAX_CHARS, brain.CORE_MAX_ITEMS = (
        state.core_max_chars,
        state.core_max_items,
    )
    try:
        core = brain.core(les)
    finally:
        brain.CORE_MAX_CHARS, brain.CORE_MAX_ITEMS = saved
    core_ids = {x.id for x in core}
    core_chars = sum(len(brain.bullet(x)) for x in core)
    act = brain.active(les)
    rows: list[tuple[int, int, int]] = []
    for b in bench:
        p = str(b.get("prompt", ""))
        rel = {
            x.id
            for x in act
            if labels.get(brain_eval.label_key(p, x), 0.0) >= brain_eval.REL_CUT
        }
        hits = brain.cap_chars(
            brain.retrieve_hybrid(
                p, les, exclude=core_ids, picks=picks.get(p, {}), top_k=state.top_k
            ),
            state.max_chars,
        )
        got = {x.id for _, x in hits}
        rows.append(
            (
                len(rel & (got | core_ids)),
                len(rel),
                sum(len(brain.bullet(x)) for _, x in hits),
            )
        )
    return rows, core_chars


def tokens(
    core_chars: int,
    skill_chars: int,
    mean_inject: float,
    router_chars: float,
    n: int,
    c: int,
) -> float:
    f = core_chars + skill_chars
    a = mean_inject + router_chars
    return c * (n * f + a * n * (n + 1) / 2) / CHARS_PER_TOKEN


def cost_units(t: float, core_chars: int, skill_chars: int, a: float, n: int) -> float:
    """Cache-aware input cost in 'input-token equivalents': new content written once, the rest read from cache."""
    fresh = (core_chars + skill_chars + a * n) / CHARS_PER_TOKEN
    return CACHE_WRITE * fresh + CACHE_READ * max(t - fresh, 0.0)


def summarize(rows: list[tuple[int, int, int]], idx: list[int]) -> tuple[float, float]:
    h = sum(rows[i][0] for i in idx)
    r = sum(rows[i][1] for i in idx)
    j = sum(rows[i][2] for i in idx) / len(idx)
    return (h / r if r else 0.0), j


def pct(xs: list[float], q: float) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(q * len(s))))]


def verdict(p_gain: float, der_lo: float, d_t: float, d_er: float) -> str:
    """NOOP when nothing changed; DEPLOY only on a 95%-likely efficiency gain without a value regression;
    REVERT on a 95%-likely loss; HOLD (keep base, do not deploy) when the evidence is inconclusive."""
    if abs(d_t) < 1e-9 and abs(d_er) < 1e-9:
        return "NOOP"
    if p_gain >= 0.95 and der_lo >= -0.01:
        return "DEPLOY"
    if p_gain <= 0.05:
        return "REVERT"
    return "HOLD"


def load_picks(
    prompts: list[str], lessons: list[brain.Lesson], path: Path | None = None
) -> tuple[dict[str, dict[str, float]] | None, int]:
    """Saved raw Jev probabilities per (prompt, lesson). Unlike brain_eval.load_raw this tolerates a stale key:
    each probability is an independent per-lesson question, so lessons that existed at the replay keep valid
    scores and newer lessons fall back to keyword retrieval (conservative). Returns (raws, lessons without picks)."""
    try:
        d = json.loads((path or brain_eval.raw_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, 0
    probs = d.get("probs") or {}
    if any(brain_eval.sha(x) not in probs for x in prompts):
        return None, 0
    raws = {x: probs[brain_eval.sha(x)] for x in prompts}
    seen = set().union(*(r.keys() for r in raws.values())) if raws else set()
    return raws, sum(1 for x in brain.active(lessons) if x.id not in seen)


def paired_raw_path(lessons: list[brain.Lesson], rules: dict[str, str]) -> Path | None:
    """The saved replay made on exactly these rule texts (same Jev question, same active lessons), if any:
    the live raw file when its key matches, else the per-key archive brain_eval.save_raw keeps."""
    les = [dataclasses.replace(x, rule=rules.get(x.id, x.rule)) for x in lessons]  # never mutate the caller's lessons
    key = brain_eval.raw_key(les)
    for p in (brain_eval.raw_path(), brain_eval.raw_archive(key)):
        try:
            if json.loads(p.read_text(encoding="utf-8")).get("key") == key:
                return p
        except (OSError, ValueError):
            continue
    return None


def withhold_if_reworded(v: str, changed: list[str]) -> str:
    """Both states score with the one saved Jev replay (made on head's wording), so a reworded lesson's base side
    pairs old-wording labels with new-wording picks: biased toward head. A DEPLOY is not proof; replay both wordings."""
    return "HOLD" if changed and v == "DEPLOY" else v


def compare(base: State, head: State, a: argparse.Namespace) -> dict[str, Any]:
    lessons, _ = brain.load()
    bench = brain_eval.read_jsonl(brain_eval.eval_dir() / "benchmark.jsonl")
    labels = brain_eval.load_labels()
    prompts = [str(b.get("prompt", "")) for b in bench]
    raws, no_picks = load_picks(prompts, lessons)
    if not bench or raws is None:
        return {
            "measured": False,
            "why": "no benchmark or no saved raw Jev picks (run brain_eval.py sweep once)",
        }
    picks = {p: brain.jev_cut(raws.get(p, {})) for p in prompts}
    base_picks = picks
    base_raw = getattr(a, "base_raw", None)
    changed = sorted(k for k in base.rules.keys() & head.rules.keys() if base.rules[k] != head.rules[k])
    if changed and not base_raw:  # auto-pair: replays of both wordings already on disk
        bp, hp = paired_raw_path(brain.load()[0], base.rules), paired_raw_path(brain.load()[0], head.rules)
        if bp and hp:
            hraws, h_no_picks = load_picks(prompts, lessons, hp)
            if hraws is not None:
                raws, base_raw, no_picks = hraws, str(bp), h_no_picks
                picks = {p: brain.jev_cut(raws.get(p, {})) for p in prompts}
    if base_raw:
        braws, _ = load_picks(prompts, lessons, Path(base_raw))
        if braws is None:
            return {"measured": False, "why": f"--base-raw {base_raw} unreadable or missing benchmark prompts"}
        base_picks = {p: brain.jev_cut(braws.get(p, {})) for p in prompts}
    out: dict[str, Any] = {"measured": True, "states": {}, "lessons_without_picks": no_picks,
                           "paired_picks": bool(base_raw)}
    data = {}
    for name, st in (("base", base), ("head", head)):
        rows, core_chars = per_prompt(st, [*brain.load()[0]], bench, labels, base_picks if name == "base" else picks)
        rch = a.router_chars if st.router_on else 0.0
        data[name] = (rows, core_chars, st.skill_desc_chars, rch)
    keep = [
        i for i in range(len(bench)) if data["base"][0][i][1] or data["head"][0][i][1]
    ]
    if not keep:
        return {"measured": False, "why": "no labelled relevant pairs"}

    def point(name: str, idx: list[int]) -> dict[str, float]:
        rows, cc, sc, rch = data[name]
        er, j = summarize(rows, idx)
        t = tokens(cc, sc, j, rch, a.prompts, a.calls)
        return {
            "ER": er,
            "inject": j,
            "T": t,
            "cost": cost_units(t, cc, sc, j + rch, a.prompts),
            "eta": er / t * 1000 if t else 0.0,
        }

    for name, st in (("base", base), ("head", head)):
        p = point(name, keep)
        p.update(
            core_chars=data[name][1],
            skill_chars=data[name][2],
            router_chars=data[name][3],
            top_k=st.top_k,
            max_chars=st.max_chars,
            core_max_chars=st.core_max_chars,
            ref=st.ref,
        )
        out["states"][name] = p
    b0, h0 = out["states"]["base"], out["states"]["head"]
    rng = random.Random(a.seed)
    d_er: list[float] = []
    gains: list[float] = []
    for _ in range(a.boot):
        idx = [rng.choice(keep) for _ in keep]
        pb, ph = point("base", idx), point("head", idx)
        d_er.append(ph["ER"] - pb["ER"])
        gains.append(ph["eta"] / pb["eta"] - 1 if pb["eta"] else 0.0)
    p_gain = sum(g > 0 for g in gains) / len(gains)
    d_t = h0["T"] - b0["T"]
    out.update(
        prompts_scored=len(keep),
        dER=h0["ER"] - b0["ER"],
        dER_ci=(pct(d_er, 0.025), pct(d_er, 0.975)),
        G=h0["eta"] / b0["eta"] - 1 if b0["eta"] else 0.0,
        G_ci=(pct(gains, 0.025), pct(gains, 0.975)),
        P_gain=p_gain,
        dT=d_t,
        dCost=h0["cost"] - b0["cost"],
        VE=((h0["ER"] - b0["ER"]) * 100) / (d_t / 1000) if d_t else None,
    )
    out["verdict"] = verdict(p_gain, out["dER_ci"][0], d_t, out["dER"])
    out["rule_text_changed"] = changed
    if not base_raw:  # each side scored with its own wording's replay: paired, nothing to withhold
        out["verdict"] = withhold_if_reworded(out["verdict"], changed)
    return out


def render(r: dict[str, Any], a: argparse.Namespace) -> str:
    if not r.get("measured"):
        return f"value_effort: UNMEASURED ({r.get('why')})"
    b, h = r["states"]["base"], r["states"]["head"]
    lines = [
        (f"value_effort: {b['ref']} -> {h['ref']}  (session model N={a.prompts} prompts x c={a.calls} calls; "
         f"{r['prompts_scored']} benchmark prompts; bootstrap {a.boot}; {r['lessons_without_picks']} lessons without saved Jev picks)"),
        "",
        ("| state | ER | core chars | static prefix chars | inject/prompt | router/prompt | tokens/session | "
         "cache-aware cost | eta (ER per 1k tok) |"),
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for n, s in (("base", b), ("head", h)):
        lines.append(
            f"| {n} | {s['ER']:.3f} | {s['core_chars']} | {s['skill_chars']} | {s['inject']:.0f} | "
            f"{s['router_chars']:.0f} | {s['T']:,.0f} | {s['cost']:,.0f} | {s['eta']:.5f} |"
        )
    ve = (
        "n/a (no token change)"
        if r["VE"] is None
        else f"{r['VE']:+.3f} ER points per 1k tokens"
    )
    lines += [
        "",
        f"- dER {r['dER']:+.3f}  95% CI [{r['dER_ci'][0]:+.3f}, {r['dER_ci'][1]:+.3f}]",
        f"- d tokens/session {r['dT']:+,.0f}; d cache-aware cost {r['dCost']:+,.0f} input-token equivalents",
        f"- efficiency gain G {r['G']:+.1%}  95% CI [{r['G_ci'][0]:+.1%}, {r['G_ci'][1]:+.1%}]; P(G>0) {r['P_gain']:.3f}",
        f"- value/effort {ve}",
        *(
            [
                (
                    f"- rule text changed for {len(r['rule_text_changed'])} lesson(s): picks unpaired, DEPLOY "
                    f"withheld (replay both wordings): {', '.join(r['rule_text_changed'])}"
                )
            ]
            if r.get("rule_text_changed") and not r.get("paired_picks")
            else []
        ),
        f"- verdict: {r['verdict']}",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", default="HEAD~1")
    ap.add_argument("--head", default=None, help="git ref; omit for the working tree")
    ap.add_argument("--prompts", type=int, default=30)
    ap.add_argument("--calls", type=int, default=10)
    ap.add_argument("--router-chars", type=float, default=130.0)
    ap.add_argument("--boot", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--base-raw", default=None,
                    help="saved Jev raw picks made on the base wording; pairs the comparison (no reword withhold)")
    a = ap.parse_args()
    try:
        r = compare(load_state(a.base), load_state(a.head), a)
    except Exception as exc:  # noqa: BLE001 - any crash must read "unmeasured" (3), never REVERT (1): the hook warns on 3
        print(f"value_effort: error {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3
    print(json.dumps(r, indent=1, default=str) if a.json else render(r, a))
    return {"DEPLOY": 0, "NOOP": 0, "REVERT": 1, "HOLD": 2}.get(r.get("verdict", ""), 3)


if __name__ == "__main__":
    sys.exit(main())
