"""Ask linter: flags any request in a client email draft for a step the client has already done.

description: Reads a draft email (plain text) and the client step register
  (deliverables/greenjobs_migration_2026-11-06/CLIENT_STEPS.json). Quoted thread text is
  dropped (lines starting '>' and everything after an "On ... wrote:" line). Each sentence
  that is an ask ("please", "can you", an imperative such as "do", "add", "send"...) and not
  an acknowledgement ("thanks for", "already", "nothing to redo", "ignore"...) is matched
  against every step's trigger AND-groups; a match on a step whose status is done or answered (and, with
  --as-of, done at or before that time) is flagged with the quoted sentence and the step's
  evidence. Numbered list items under an ask that ends with ':' inherit that ask. Born from
  26 Nov 2026, when the client was asked to redo Step 1 and to add a card for R2, both done.
  Offline, read-only, sends nothing. --self-test reads a frozen copy of the register
  (tests/fixtures/greenjobs_client_steps_2026-11-26.json, as of 26 Nov ~16:00 UTC) so live
  register updates never break it.
inputs: DRAFT_FILE [--steps JSON] [--as-of ISO] | --self-test
outputs: stdout one "FLAG <step id> ..." block per hit, or "ask-lint: PASS"; exit 0 pass,
  1 flagged (or a self-test miss), 2 bad input
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

STEPS = C.REPO / "deliverables" / "greenjobs_migration_2026-11-06" / "CLIENT_STEPS.json"
# Frozen register (git 648184ee^, before 123 Reg Step 2 was marked done): the self-test cases are
# about what was true on 26 Nov, so they must not move when the live register does.
FIXTURE_STEPS = C.REPO / "tests" / "fixtures" / "greenjobs_client_steps_2026-11-26.json"
DONE_STATUSES = ("done", "answered")
REPLY_1540 = (
    C.REPO
    / "deliverables"
    / "greenjobs_migration_2026-11-06"
    / "outbound_2026-11-26"
    / "EMAIL_DIANA_REPLY_1540.txt"
)

ASK = re.compile(
    r"\b(please|pls|could you|can you|would you|will you|kindly|you need to|you'll need to|"
    r"i need you to|do you mind|could i ask|may i ask you)\b"
)
IMPERATIVE = re.compile(
    r"^(do|redo|add|send|resend|create|buy|set up|setup|change|click|go to|take|log in|login|open|"
    r"enter|type|forward|reply|tick|choose|select|make|enable|pay|upload|attach|sign|repeat|"
    r"try|finish|complete|check)\b"
)
ACK = re.compile(
    r"\b(thanks|thank you|nothing to (re)?do|no need|don't need|do not need|ignore|"
    r"you've done|you have done|you did|was done|is done|are done|well done)\b"
)
LIST_ITEM = re.compile(r"^\s*(\d+[.)]|[a-z][.)]|[-*•])\s+")


def norm(s: str) -> str:
    s = s.lower().replace("’", "'")
    s = re.sub(r"\b123[\s-]*reg\b", "123reg", s)
    s = re.sub(r"\bsteps?\s+(one|1)\b", "step 1", s)
    s = re.sub(r"\bsteps?\s+(two|2)\b", "step 2", s)
    return re.sub(r"\s+", " ", s).strip()


def strip_quoted(text: str) -> str:
    out = []
    for ln in text.splitlines():
        if re.match(r"^\s*On .+wrote:\s*$", ln) or re.match(
            r"^-{2,}\s*Original Message", ln, re.I
        ):
            break
        if ln.lstrip().startswith(">"):
            continue
        out.append(ln)
    return "\n".join(out)


def sentences(text: str) -> list[tuple[str, bool]]:
    """(sentence, is_list_item) in order; list markers removed."""
    out = []
    for para in strip_quoted(text).splitlines():
        if not para.strip():
            out.append(("", False))  # paragraph break (a non-list sentence ends an inherited ask)
            continue
        item = bool(LIST_ITEM.match(para))
        body = LIST_ITEM.sub("", para, count=1)
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", body.strip()):
            if s.strip():
                out.append((s.strip(), item))
                item = False
    return out


CLAUSE = re.compile(r";|:\s+(?=\w)|,\s*(?=(?:and\s+)?(?:could|can|would|will|please|kindly)\b)|\bbut\b")


def ask_clauses(s: str) -> list[str]:
    """The clauses of a sentence that ask for something. An acknowledgement only cancels its own
    clause: "Thanks for the screenshots; could you also do Step 1 for 123 Reg?" still asks."""
    out = []
    for c in CLAUSE.split(norm(s)):
        c = c.strip(" ,")
        if c and (ASK.search(c) or IMPERATIVE.match(c)) and not ACK.search(c):
            out.append(c)
    return out


def is_ask(s: str) -> bool:
    return bool(ask_clauses(s))


def term_in(term: str, text: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(norm(term)), text) is not None


def done_by(step: dict[str, Any], as_of: datetime | None) -> bool:
    if step.get("status") not in DONE_STATUSES:
        return False
    if as_of is None:
        return True
    d = str(step.get("date", ""))
    at = C.parse_iso(d if "T" in d else d + "T23:59:59Z")
    return at is not None and at <= as_of


def lint(
    text: str, steps: list[dict[str, Any]], as_of: datetime | None = None
) -> list[dict[str, Any]]:
    hits = []
    lead: str | None = None  # an ask ending in ':' that list items inherit
    for s, item in sentences(text):
        if not s:
            continue  # a blank line between an ask ending in ":" and its list keeps the ask
        if item and lead:
            probes, quote = [norm(lead + " " + s)], f"{lead} ... {s}"
        else:
            probes, quote = ask_clauses(s), s
            lead = s if (probes and s.rstrip().endswith(":")) else (lead if item else None)
        if not probes:
            continue
        for st in steps:
            if not done_by(st, as_of):
                continue
            for group in st.get("triggers") or []:
                if group and any(all(term_in(t, p) for t in group) for p in probes):
                    hits.append(
                        {
                            "step": st["id"],
                            "status": st["status"],
                            "date": st.get("date"),
                            "evidence": st.get("evidence"),
                            "sentence": quote,
                            "matched": group,
                        }
                    )
                    break
    return hits


def load_steps(path: Path = STEPS) -> list[dict[str, Any]]:
    js = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = js["steps"] if isinstance(js, dict) else js
    for r in rows:
        if r.get("status") not in ("todo", "n-a", *DONE_STATUSES):
            raise ValueError(f"step {r.get('id')}: status must be todo/done/answered/n-a")
        if not r.get("triggers"):
            raise ValueError(f"step {r.get('id')}: no trigger phrases")
    return rows


def report(hits: list[dict[str, Any]]) -> str:
    if not hits:
        return "ask-lint: PASS (no ask for a step already done)"
    lines = []
    for h in hits:
        lines.append(
            f'FLAG {h["step"]} ({h["status"]} {h["date"]}; evidence: {h["evidence"]})\n  "{h["sentence"]}"'
        )
    lines.append(
        f"ask-lint: {len(hits)} ask(s) for steps already done; fix the draft before /redteam"
    )
    return "\n".join(lines)


BAD_DRAFT = """Hi Diana,

Thanks for your reply. Please do Step 1 for Hosting Ireland and 123 Reg today, as in the guides.

For Cloudflare, please add a card for R2 in Billing so I can create the buckets.

Please carry on with Step 2 at 123 Reg once you have ticked the box.

> On an earlier email: please do Step 1 for LetsHost
"""


def self_test() -> int:
    steps = load_steps(FIXTURE_STEPS)
    fails = 0

    def check(label: str, ok: bool, detail: str = "") -> None:
        nonlocal fails
        fails += not ok
        print(f"{'PASS' if ok else 'FAIL'} {label}{(': ' + detail) if detail else ''}")

    hits = lint(BAD_DRAFT, steps)
    ids = sorted({h["step"] for h in hits})
    check(
        "26 Nov bad case flags Step 1 Hosting Ireland",
        "step1_hosting_ireland" in ids,
        str(ids),
    )
    check("26 Nov bad case flags Step 1 123 Reg", "step1_123reg" in ids, str(ids))
    check(
        "26 Nov bad case flags 'add a card for R2'", "workers_r2_paid" in ids, str(ids)
    )
    check("in-progress 123 Reg Step 2 ask is not flagged", "step2_123reg" not in ids)
    check(
        "quoted thread text is ignored (LetsHost Step 1)", "step1_letshost" not in ids
    )
    sent = REPLY_1540.read_text(encoding="utf-8")
    at_send = C.parse_iso("2026-11-26T15:40:00Z")
    h1540 = lint(sent, steps, at_send)
    check("operator's 15:40 reply passes as of its send time", not h1540, report(h1540))
    later = sorted({h["step"] for h in lint(sent, steps)})
    check(
        "15:40 reply linted now flags only Hosting Ireland Step 2 (done 15:41, after it was sent)",
        later == ["step2_hosting_ireland"],
        str(later),
    )
    check(
        "acknowledgement is not an ask",
        not lint("Thanks for doing Step 1 for Hosting Ireland.", steps),
    )
    check(
        "123-Reg spelling variants match",
        bool(lint("Can you redo step one at 123-Reg?", steps)),
    )
    h = lint("Please do Step 1 for Hosting Ireland if you haven't already.", steps)
    check("'if you haven't already' still flags", [x["step"] for x in h] == ["step1_hosting_ireland"], str(h))
    h = lint("Thanks for doing Step 1 for Hosting Ireland; could you also do Step 1 for 123 Reg?", steps)
    check("thanks-clause does not hide the ask in the next clause", [x["step"] for x in h] == ["step1_123reg"], str(h))
    h = lint("Thanks for the screenshots, could you also add a card for R2?", steps)
    check("comma before 'could you' splits the clause", [x["step"] for x in h] == ["workers_r2_paid"], str(h))
    print(f"ask-lint self-test: {'all passed' if not fails else f'{fails} FAILED'}")
    return 1 if fails else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("draft", nargs="?", type=Path)
    ap.add_argument("--steps", type=Path, default=STEPS)
    ap.add_argument(
        "--as-of",
        help="only steps done at or before this UTC time count (e.g. a draft's send time)",
    )
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.draft or not a.draft.is_file():
        print("ask-lint: error: give a draft email file", file=sys.stderr)
        return 2
    try:
        steps = load_steps(a.steps)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as e:
        print(f"ask-lint: error: bad step register {a.steps}: {e}", file=sys.stderr)
        return 2
    as_of = C.parse_iso(a.as_of) if a.as_of else None
    if a.as_of and as_of is None:
        print("ask-lint: error: --as-of is not an ISO time", file=sys.stderr)
        return 2
    hits = lint(a.draft.read_text(encoding="utf-8", errors="replace"), steps, as_of)
    print(report(hits))
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
