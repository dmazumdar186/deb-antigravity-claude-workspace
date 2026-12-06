"""JT referral campaign v2 copy: shared spintaxed 3-step template, per-lead personalization + sector proofs, Jev gate.

description: Single source of the DM_Jacob Tyler v2 sequence (day 0 / +2 / +4, follow-ups same thread). Only
             {{personalization}} (the lead's trigger + site-gap sentence from the batch copy) and the sector proof
             variables {{jt_proof}} / {{jt_second_proof}} are per lead; everything else is spintax. `build` renders every
             template for real batch rows many ways and scores each render with the ProdCraft Jev gate.
inputs: build --input-text F (batch text, sections split by ~~~~) [--renders N] [--out F]; env OPENROUTER_API_KEY
outputs: copy JSON (default .tmp/jt_v2/copy.json): templates, proofs, per-variant word counts and gate scores;
         stdout score table; .tmp/jev_ledger.jsonl row
usage:
    python3 execution/gtm_client_workflows/jt_copy_v2.py build --input-text .tmp/redteam/drafts/jt_batch2_10.txt
Directive: directives/gtm_client_workflows/jt_campaign.md (section "Sequence v2")

Sources (every proof sentence is the batch-2 draft wording, itself from these pages):
- .tmp/jt_batch2/src/jt_nuvasive.txt: "Jacob Tyler served as NuVasive's Agency of Record for six years".
- .tmp/jt_batch2/src/jt_seaspine.txt: SeaSpine launch brand; customers "inherited from Integra".
- .tmp/jt_batch2/src/jt_construction.txt: "Our website for Hensel Phelps earned two first-place SMPS awards for Best Website."
- .tmp/jt_batch2/src/jt_helix-electric.txt: "refresh their brand messaging and positioning, create a new tagline, and
  improve their online design".
- .tmp/jt_batch2/src/jt_navigate-biopharma.txt: "logo mark, tagline ... brand story"; "booth for the ASH 2017 Expo".
- Les (12 Nov): no question-style close; the ask is a statement/permission CTA. Les approves the company list only
  (operator 2026-12-06).
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from execution.lead_sourcing.recruiter_campaign.build_copy import (
    R,
    SPIN,
    render,
)  # noqa: E402

OUT = ROOT / ".tmp" / "jt_v2" / "copy.json"
MAX_STEP1_WORDS = 100

# Sector proofs. Wording only from the batch-2 drafts (.tmp/redteam/drafts/jt_batch2_10.txt), which quote the sources
# above. Sentence starts are lowercase (house voice); proper nouns keep their capitals.
PROOFS = {
    "medtech": (
        "it was NuVasive's agency of record for six years and developed SeaSpine's brand when it spun out of Integra.",
        "it created Navigate Biopharma's logo mark, tagline and brand story, and designed its booth for the ASH 2017 Expo.",
    ),
    "construction": (
        "the website it built for Hensel Phelps won two first-place SMPS awards for Best Website.",
        "it refreshed Helix Electric's messaging and positioning, created its new tagline and improved its website.",
    ),
}
PROOFS["other"] = PROOFS[
    "construction"
]  # operator 2026-12-06: construction/other share the Hensel Phelps proof

MED_RE = re.compile(
    r"\bFDA\b|510\(k\)|\bclearance\b|NuVasive|SeaSpine|medical|biopharma|surgical|clinic",
    re.I,
)
BUILD_RE = re.compile(
    r"Hensel Phelps|Helix Electric|construction|contract(?:ing|or)?|design-build|roofing|electric|"
    r"\bbuild(?:er|ers|ing)?\b|renovation|HVAC|facility|award for",
    re.I,
)


def sector(text: str) -> str:
    """medtech | construction | other, from the batch copy of one section (the proof it carried + its trigger).
    Medtech wins when the section names an FDA clearance or the NuVasive/SeaSpine proof.
    """
    if MED_RE.search(text):
        return "medtech"
    if BUILD_RE.search(text):
        return "construction"
    return "other"


SUBJECTS = [
    R("{{website}}", "{{website}} and jacob tyler", "a note on {{website}}"),
    R(
        "quick intro, {{firstName}}",
        "{{firstName}}, quick intro",
        "quick note on {{website}}",
    ),
]
# No "hey": titled salutations ("Dr. Datta") read oddly after it.
GREET = R("hi {{firstName}},", "{{firstName}},")
# "i'm a referral partner of jacob tyler" (the brief's example) was the lowest Jev human variant (min 0.57 over 19
# renders, 2026-12-06); these keep the same disclosure (i refer work to them) in plainer words.
INTRO = R(
    "i refer work to jacob tyler, a san diego brand and digital agency.",
    "i send work to jacob tyler, a brand and digital agency in san diego.",
    "i send clients to jacob tyler, a san diego brand and digital agency.",
)
# Les, 12 Nov: no question-style close. Statement/permission CTA, bounded to 15 minutes.
CTA1 = R(
    "if that's worth 15 minutes, reply and i'll set it up with les, its founder.",
    "reply if that's worth 15 minutes and i'll set it up with les, its founder.",
    "if that's worth 15 minutes, reply and i'll book it with les, who founded it.",
)
STEP1 = "\n\n".join([GREET, "{{personalization}}", INTRO + " {{jt_proof}}", CTA1])

STEP2 = "\n\n".join(
    [
        R(
            "one more on jacob tyler: {{jt_second_proof}}",
            "another example from jacob tyler: {{jt_second_proof}}",
            "one more from jacob tyler's work: {{jt_second_proof}}",
        ),
        R(
            "if that's useful, reply and i'll set up 15 minutes with les.",
            "happy to set up 15 minutes with les if that's useful. just reply.",
            "if it's relevant, a reply is enough and i'll set up 15 minutes with les.",
        ),
    ]
)

STEP3 = "\n\n".join(
    [
        R(
            "last note from me on this, {{firstName}}. if 15 minutes with les at jacob tyler is ever worth it, reply and i'll set it up.",
            "last one from me, {{firstName}}. if 15 minutes with les at jacob tyler ever makes sense, just reply and i'll set it up.",
            "{{firstName}}, i'll leave it here. if 15 minutes with les at jacob tyler is useful later, a reply is all it takes.",
        ),
    ]
)

STEP_DELAYS = (
    2,
    2,
    1,
)  # day 0 / +2 / +4 (Mon-Fri schedule); last delay is unused, same as launch_gtm.py
VARIABLES = ("personalization", "jt_proof", "jt_second_proof")


def templates() -> dict[str, object]:
    return {"subjects": SUBJECTS, "step1": STEP1, "step2": STEP2, "step3": STEP3}


def lint() -> list[str]:
    """Spintax on every line except the bare {{personalization}} line; no spaces around pipes; no '?' close."""
    bad = []
    t = templates()
    for key in ("step1", "step2", "step3"):
        for line in str(t[key]).split("\n\n"):
            if line != "{{personalization}}" and "{{RANDOM|" not in line:
                bad.append(f"{key}: no spintax: {line[:60]}")
    for s in [*SUBJECTS, STEP1, STEP2, STEP3]:
        for m in SPIN.finditer(s):
            if any(o != o.strip() for o in m.group(1).split("|")):
                bad.append(f"space around a pipe: {m.group(0)[:60]}")
            if any(o.rstrip().endswith("?") for o in m.group(1).split("|")):
                bad.append(f"question-style line (Les 12 Nov): {m.group(0)[:60]}")
    bad += [f"subject: no spintax: {s}" for s in SUBJECTS if "{{RANDOM|" not in s]
    return bad


def options(t: str) -> list[str]:
    """Every expansion of a template's spintax (variables left as placeholders)."""
    m = SPIN.search(t)
    if not m:
        return [t]
    out: list[str] = []
    for o in m.group(1).split("|"):
        out += options(t[: m.start()] + o + t[m.end() :])
    return out


def fill(t: str, values: dict[str, str]) -> str:
    for k, v in values.items():
        t = t.replace("{{%s}}" % k, v)
    return t


def as_regex(t: str, values: dict[str, str]) -> re.Pattern[str]:
    """Regex matching exactly the expansions of template `t` with `values` filled in (seed byte-check for spintax)."""
    alts = [re.escape(fill(o, values)) for o in options(t)]
    return re.compile("^(?:" + "|".join(alts) + ")$")


def lead_values(row: dict) -> dict[str, str]:
    return {
        "firstName": row["first_name"],
        "website": row["domain"],
        "personalization": row["personalization"],
        "jt_proof": row["jt_proof"],
        "jt_second_proof": row["jt_second_proof"],
    }


def word_count(text: str) -> int:
    return len(text.split())


def gate_questions() -> dict:
    """The ProdCraft copy gate (build_copy_gtm.Q): human and slop verbatim. `plain` keeps that gate's rule ("everyday
    words of their own industry count as plain") with this reader's industry: the gtm wording lists event/fit-out
    words only, and scored the medtech steps 0.36-0.54 on FDA/510(k)/product names (run 2026-12-06). pain/fit are
    niche-specific (event/fit-out buyers) and do not apply to a referral intro."""

    from execution.lead_sourcing.prodcraft_campaign.build_copy_gtm import Q
    from execution.modules import jev_client as jev

    plain = jev.noul(
        "Would a non-technical company owner understand every sentence without software jargon? "
        "Everyday words of their own industry (FDA clearance, 510(k), product names, agency of record, contract "
        "award, design-build, website, brand, tagline) count as plain (same rule as the 2 Nov build_copy_v2 gate).",
        "true when plain words an owner uses",
        "false when it uses terms like AI pipeline, workflow automation, API, enrichment, LLM",
    )
    return {"human": Q["human"], "slop": Q["slop"], "plain": plain}


GATE = {
    "human": 0.70,
    "plain": 0.70,
}  # min over renders; slop max <= 0.60 (prodcraft_campaign.md v2 calibration)
SLOP_MAX = 0.60


def build(rows: list[dict], renders: int, out: Path) -> dict:
    from execution.modules import jev_client as jev

    if bad := lint():
        raise SystemExit(f"LINT FAILED: {bad}")
    rng = random.Random(7)
    t = templates()
    states, labels = [], []
    for row in rows:
        vals = lead_values(row)
        for key in ("step1", "step2", "step3"):
            for _ in range(renders):
                body = render(str(t[key]), vals, rng)
                subj = render(rng.choice(SUBJECTS), vals, rng) if key == "step1" else ""
                states.append(
                    {"email": (f"Subject: {subj}\n\n" if subj else "") + body}
                )
                labels.append((key, row["n"], word_count(body)))
    q = gate_questions()
    rs = jev.decide_many(states, q, workers=8)
    errors = [r.error for r in rs if r.error]
    if errors:
        raise SystemExit(f"JEV FAILED on {len(errors)} renders: {errors[0]}")
    cost = sum(r.cost_usd for r in rs)
    jev.append_ledger(
        {"caller": "jt_copy_v2.build", "items": len(states), "cost_usd": cost},
        path=ROOT / ".tmp" / "jev_ledger.jsonl",
    )
    scores: dict[str, dict] = {}
    renders_out = []
    for (key, n, words), r, st in zip(labels, rs, states):
        renders_out.append(
            {
                "step": key,
                "n": n,
                "human": r.noul("human"),
                "slop": r.noul("slop"),
                "plain": r.noul("plain"),
                "words": words,
                "email": st["email"],
            }
        )
        s = scores.setdefault(
            key,
            {
                "human_min": 1.0,
                "slop_max": 0.0,
                "plain_min": 1.0,
                "words": [999, 0],
                "renders": 0,
            },
        )
        s["human_min"] = min(s["human_min"], r.noul("human"))
        s["slop_max"] = max(s["slop_max"], r.noul("slop"))
        s["plain_min"] = min(s["plain_min"], r.noul("plain"))
        s["words"] = [min(s["words"][0], words), max(s["words"][1], words)]
        s["renders"] += 1
    for key, s in scores.items():
        s["pass"] = (
            s["human_min"] >= GATE["human"]
            and s["plain_min"] >= GATE["plain"]
            and s["slop_max"] <= SLOP_MAX
            and (key != "step1" or s["words"][1] <= MAX_STEP1_WORDS)
        )
    res = {
        "sequence": "v2",
        **t,
        "delays": list(STEP_DELAYS),
        "variables": list(VARIABLES),
        "proofs": PROOFS,
        "gate": {
            "thresholds": {
                **GATE,
                "slop_max": SLOP_MAX,
                "step1_words_max": MAX_STEP1_WORDS,
            },
            "scores": scores,
            "jev_cost_usd": round(cost, 4),
        },
        "pass": all(s["pass"] for s in scores.values()),
        "renders": renders_out,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(
        f"{'template':<8}{'human':>8}{'slop':>8}{'plain':>8}  words   renders verdict"
    )
    for key, s in scores.items():
        print(
            f"{key:<8}{s['human_min']:8.2f}{s['slop_max']:8.2f}{s['plain_min']:8.2f}  "
            f"{s['words'][0]}-{s['words'][1]:<5} {s['renders']:>4}  {'PASS' if s['pass'] else 'FAIL'}"
        )
    print(f"jev ${cost:.4f}; wrote {out} (pass={res['pass']})")
    return res


def main(argv: list[str] | None = None) -> int:
    from execution.gtm_client_workflows import jt_campaign as jt

    ap = argparse.ArgumentParser(description="JT v2 copy: build + Jev gate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--input-text", type=Path, required=True)
    b.add_argument("--expect", type=int, default=10)
    b.add_argument("--renders", type=int, default=4)
    b.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args(argv)
    rows = [
        jt.v2_fields(s)
        for s in jt.parse_sections(a.input_text.read_text(encoding="utf-8"), a.expect)
    ]
    for r in rows:
        r["domain"] = jt.extract_domain(r)
    res = build(rows, a.renders, a.out)
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
