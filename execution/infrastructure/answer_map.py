"""Answer map: which client words answer which of our questions, verbatim, before any reply or status is drafted.

description: Builds a per-project map from our questions (numbered points and "?" sentences in our emails and status
             reports) to the client's replies, quoting both verbatim. Mapping is deterministic first (a reply that
             quotes our question maps by position, method "inline", confidence 1.0); the rest is a lexical guess
             that always needs operator confirmation, or, with --live, one Jev decide_many call (confidence < 0.70
             still needs confirmation). `check` then fails a draft that re-asks an answered question or calls an
             answered question unanswered, and lists every answered question the draft touches for the round-1
             red-team brief. Directive: directives/infrastructure/answer_map.md.
inputs: from-files --project P --ours FILE... --theirs FILE... [--out PATH];
        build --thread thread.json [--out-dir DIR] [--confirm FILE] [--live --max-usd 0.05] [--ledger PATH];
        check --map answer_map.json --draft FILE... [--brief OUT.md] [--json];
        env OPENROUTER_API_KEY only with build --live (read by execution/modules/jev_client.py).
outputs: from-files -> thread.json; build -> DIR/answer_map.json + DIR/ANSWER_MAP.md (default under .tmp/, client text
         never enters git); build --live -> one Jev call batch + a row in .tmp/jev_ledger.jsonl; check -> stdout
         findings, optional brief markdown. Exit 0 clean, 1 check FAIL or budget refusal, 3 error (bad json,
         missing file, path outside the repo / temp dir).
"""

from __future__ import annotations

import argparse
import json
import hashlib
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

try:  # no secrets are read here; jev_client reads OPENROUTER_API_KEY from the environment on --live
    from dotenv import load_dotenv

    load_dotenv()
except (
    ImportError
):  # stdlib-only by design: offline build/check must run without third-party packages
    pass

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LEDGER = ROOT / ".tmp" / "jev_ledger.jsonl"
CONF_GATE = 0.70
JEV_USD_PER_MTOK = (
    0.042  # jev_client docstring (input-only billing), same as eval_sheet
)
BUDGET_MARGIN = 1.5
QUOTE_DICE = 0.6  # a client line repeating our question
QUOTE_DICE_BARE = 0.85  # unmarked, no '?': must be a near-copy
REASK_OVERLAP = 0.6
MISSING_OVERLAP = 0.25
MUSTCHECK_SHARED = 3
BRIEF_SENTENCES = 5  # draft sentences shown per item in the brief
OPT_DESC_CHARS = 150
TERSE_WORDS = 25  # a reply this short rarely repeats our words
TERSE_WEAK = 0.15

DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
NUM_RE = re.compile(r"^\s*(\d{1,2})\.\s+\S")
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(*])")
UNIT_SEP = re.compile(r"(?<=[.!?])\s+|\s+[-*•]\s+|\s*\n\s*")
TOKEN_RE = re.compile(r"[a-z0-9]+(?:['.@][a-z0-9]+)*")
GREETING_LINE = re.compile(
    r"^(hi|hello|dear|hey|good (morning|afternoon|evening))\b[^.?!]{0,60},?$", re.I
)
GREETING_PREFIX = re.compile(r"^(?i:hi|hello|dear|hey)\s+[A-Z][a-z]+,?\s+(?=[A-Z])")
SIGNOFF_LINE = re.compile(
    r"^(thanks|thank you|many thanks|best|best wishes|regards|kind regards|warm regards|cheers)\b[ ,!.]*"
    r"([A-Z][a-z]+)?[,.!]?$",
    re.I,
)
SIGNOFF_TAIL = re.compile(
    r"\s+(thanks|regards|kind regards|best|cheers),?\s+[A-Z][a-z]+\.?\s*$", re.I
)
WROTE_LINE = re.compile(r"^On .{3,200}wrote:\s*$")
# Operator annotations pasted into SOURCE_*.txt files: not client words, never segments.
ANNOTATION_RE = re.compile(
    r"pasted by the operator|operator session|^(mapping|header file facts|addresses in \S+ email|operator note)\b",
    re.I,
)
MISSING_RE = re.compile(
    r"not heard|no reply|haven't heard|have not heard|still waiting|unanswered|no answer",
    re.I,
)
STOP = {
    "a", "an", "the", "and", "or", "but", "if", "then", "than", "so", "of", "to", "in", "on", "at", "by", "for",
    "from", "with", "without", "as", "is", "are", "was", "were", "be", "been", "being", "am", "do", "does", "did",
    "done", "have", "has", "had", "having", "it", "its", "it's", "this", "that", "these", "those", "there",
    "here", "what", "which", "who", "whom", "whose", "when", "where", "why", "how", "i", "me", "my", "we", "us",
    "our", "you", "your", "he", "she", "they", "them", "their", "his", "her", "him", "not", "no", "yes", "can",
    "could", "would", "should", "will", "shall", "may", "might", "must", "just", "also", "only", "any", "all",
    "each", "every", "some", "more", "most", "other", "such", "into", "onto", "about", "above", "below", "after",
    "before", "over", "under", "again", "once", "very", "too", "please", "thanks", "thank", "let", "know", "get",
    "got", "one", "two", "out", "up", "off", "own", "same", "both", "few", "s", "t", "don't", "won't", "i'll",
    "i'm", "we'll", "you'll", "it'll", "that's", "isn't", "aren't", "mon", "tue", "wed", "thu", "fri", "sat",
    "sun", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "jan", "feb", "mar",
    "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "january", "february", "march", "april",
    "june", "july", "august", "september", "october", "november", "december"
}


class AnswerMapError(Exception):
    """Bad input (json, file, path). Exit 3."""


# ------------------------------------------------------------------------------------------- text utils
def tokens(text: str) -> set[str]:
    out = set()
    for t in TOKEN_RE.findall(text.lower()):
        t = t.strip(".'")
        if t and t not in STOP and (len(t) >= 3 or t.isdigit()):
            out.add(t)
    return out


def dice(a: set[str], b: set[str]) -> float:
    return 2 * len(a & b) / (len(a) + len(b)) if a and b else 0.0


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def overlap(a: set[str], b: set[str], floor: int = 2) -> float:
    """Overlap coefficient |A&B| / min(|A|,|B|); 0 unless at least `floor` tokens are shared."""
    inter = len(a & b)
    if not a or not b or inter < floor:
        return 0.0
    return inter / min(len(a), len(b))


def sentences(text: str) -> list[str]:
    flat = re.sub(r"\s*\n\s*", " ", text.strip())
    return [s.strip() for s in SENT_SPLIT.split(flat) if s.strip()]


def q_parts(q: dict[str, Any]) -> list[set[str]]:
    """Token sets for the question as a whole, each line and each sentence (quotes often repeat one line)."""
    parts = [tokens(q["text"])]
    parts += [tokens(ln) for ln in q["text"].splitlines() if ln.strip()]
    parts += [tokens(s) for s in sentences(q["text"])]
    return [p for p in parts if p]


def best(
    score_fn: Callable[[set[str], set[str]], float], seg: set[str], q: dict[str, Any]
) -> float:
    return max((score_fn(seg, p) for p in q_parts(q)), default=0.0)


def resolve_out(path: str | Path) -> Path:
    """Path boundary: writes only inside the repo or the system temp dir."""
    p = Path(path)
    p = (p if p.is_absolute() else Path.cwd() / p).resolve()
    roots = [ROOT.resolve(), Path(tempfile.gettempdir()).resolve()]
    if not any(p.is_relative_to(r) for r in roots):
        raise AnswerMapError(f"refusing to write outside the repo or temp dir: {p}")
    tmp = (ROOT / ".tmp").resolve()
    if p.is_relative_to(ROOT.resolve()) and not p.is_relative_to(tmp):
        print(
            f"warning: {p} is inside the repo but outside .tmp/; client text must not be committed",
            file=sys.stderr,
        )
    return p


def read_text(path: str | Path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise AnswerMapError(f"cannot read {path}: {exc}") from exc


def read_json(path: str | Path) -> Any:
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        raise AnswerMapError(f"bad json in {path}: {exc}") from exc


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# ------------------------------------------------------------------------------------------- from-files
def _path_date(path: Path) -> str:
    """First YYYY-MM-DD found walking from the file name up through its parent folders (nearest wins, so a
    project folder's start date never overrides outbound_2026-11-24b/)."""

    for part in [path.name, *(p.name for p in path.parents)]:
        m = DATE_RE.search(part)
        if m:
            return m.group(1)
    raise AnswerMapError(f"no YYYY-MM-DD in path {path}")


def from_files(project: str, ours: list[str], theirs: list[str]) -> dict[str, Any]:
    msgs: list[dict[str, Any]] = []
    seen: dict[str, int] = {}

    def _id(stem: str) -> str:
        seen[stem] = seen.get(stem, 0) + 1
        return stem if seen[stem] == 1 else f"{stem}_{seen[stem]}"

    for f in sorted(set(ours)):
        p = Path(f)
        lines = read_text(p).splitlines()
        subject, body_start = "", 0
        for i, ln in enumerate(lines[:5]):
            if ln.lower().startswith("subject:"):
                subject, body_start = ln.split(":", 1)[1].strip(), i + 1
                break
        msgs.append(
            {
                "id": _id(p.stem),
                "author": "us",
                "date": _path_date(p),
                "subject": subject,
                "body": "\n".join(lines[body_start:]).strip("\n"),
                "source": p.as_posix(),
            }
        )
    for f in sorted(set(theirs)):
        p = Path(f)
        m = re.match(r"^SOURCE_(.+?)_(\d{4}-\d{2}-\d{2})", p.stem)
        if not m:
            raise AnswerMapError(
                f"their file must be SOURCE_<name>_<YYYY-MM-DD>.txt: {p.name}"
            )
        msgs.append(
            {
                "id": _id(p.stem),
                "author": m.group(1),
                "date": m.group(2),
                "subject": "",
                "body": read_text(p),
                "source": p.as_posix(),
            }
        )
    msgs.sort(key=lambda m: (m["date"], m["author"] != "us", m["id"]))
    return {"project": project, "messages": msgs}


def load_thread(path: str | Path) -> dict[str, Any]:
    t = read_json(path)
    if not isinstance(t, dict) or not isinstance(t.get("messages"), list):
        raise AnswerMapError(f"{path}: thread must be an object with a messages list")
    for i, m in enumerate(t["messages"]):
        if (
            not isinstance(m, dict)
            or not isinstance(m.get("body"), str)
            or not m.get("author")
        ):
            raise AnswerMapError(f"{path}: message {i} needs author and body")
        if not DATE_RE.fullmatch(str(m.get("date", ""))):
            raise AnswerMapError(f"{path}: message {i} date must be YYYY-MM-DD")
        m.setdefault("id", f"m{i}")
        m.setdefault("subject", "")
    return t


# ------------------------------------------------------------------------------------------- questions
def _to_whom(body: str) -> str:
    for ln in body.splitlines()[:4]:
        m = re.match(r"^\s*(?:hi|hello|dear|hey)\s+([^,\n]{1,60}),?\s*$", ln, re.I)
        if m:
            return m.group(1).strip()
    return ""


def extract_questions(msg: dict[str, Any]) -> list[dict[str, Any]]:
    """Numbered points (with indented continuation lines) and '?' sentences outside them, verbatim."""
    lines = msg["body"].splitlines()
    to = _to_whom(msg["body"])
    found: list[str] = []
    i, free = 0, []
    while i < len(lines):
        ln = lines[i]
        if NUM_RE.match(ln):
            block = [ln.strip()]
            i += 1
            while (
                i < len(lines)
                and lines[i].strip()
                and lines[i][:1].isspace()
                and not NUM_RE.match(lines[i])
            ):
                block.append(lines[i].strip())
                i += 1
            found.append(("num", "\n".join(block)))
            continue
        free.append(ln)
        if not ln.strip() or i == len(lines) - 1:
            for s in sentences("\n".join(free)):
                if s.rstrip("\"')").endswith("?"):
                    found.append(("q", s))
            free = []
        i += 1
    out = []
    for n, (_, text) in enumerate(found, 1):
        out.append(
            {
                "qid": f"{msg['date']}-{msg['id']}-{n}",
                "date": msg["date"],
                "msg_id": msg["id"],
                "to": to,
                "subject": msg.get("subject", ""),
                "text": text,
            }
        )
    return out


# ------------------------------------------------------------------------------------------- client segments
def _clean_lines(body: str) -> list[str]:
    """Drop greeting lines, 'On ... wrote:' lines, sign-off + signature lines, operator annotation paragraphs."""
    paras = re.split(r"\n\s*\n", body.replace("\r\n", "\n"))
    out: list[str] = []
    signoff_at: int | None = None
    for para in paras:
        if ANNOTATION_RE.search(
            para.strip().splitlines()[0] if para.strip() else ""
        ) or re.search(r"pasted by the operator", para, re.I):
            continue
        kept: list[str] = []
        for ln in para.splitlines():
            s = ln.strip()
            if not s or GREETING_LINE.match(s) or WROTE_LINE.match(s):
                continue
            if SIGNOFF_LINE.match(s):
                signoff_at = len(out) + len(kept)  # everything after this point is signature
                break  # the rest of this paragraph is the signature
            kept.append(ln)
        if kept:
            out.extend(kept)
        out.append("")
    # a lone name / title block after a dropped sign-off becomes its own short paragraph: drop trailing name lines
    # Only lines AFTER a removed sign-off can be a name block; a terse answer ("Yes.", "Done.") is never dropped.
    while out and (
        not out[-1].strip()
        or (signoff_at is not None and len(out) > signoff_at
            and re.fullmatch(r"[A-Z][a-z]+( [A-Z][a-z]+)?\.?", out[-1].strip()))
    ):
        out.pop()
    return out


def text_sha(text: str) -> str:
    """Short hash binding an operator confirmation to the exact segment text it was given for."""
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()[:12]


def _units(para: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    for m in UNIT_SEP.finditer(para):
        if para[start : m.start()].strip():
            spans.append((start, m.start()))
        start = m.end()
    if para[start:].strip():
        spans.append((start, len(para)))
    return spans


def _tidy(text: str) -> str:
    text = GREETING_PREFIX.sub("", text.strip())
    text = SIGNOFF_TAIL.sub("", text).strip(" -*•")
    return text.strip()


def _match_quote(text: str, cands: list[dict[str, Any]], in_text: bool = False) -> dict[str, Any] | None:
    """A line repeating our question. A '>' line needs Dice >= QUOTE_DICE; an unmarked line inside the reply also
    needs to end in '?' or be a near-copy (Dice >= QUOTE_DICE_BARE), so a reply that restates the question
    ("No recruiter uses idibu") is kept as an answer, not swallowed as a quote."""
    seg = tokens(text)
    if len(seg) < 2:
        return None
    floor = QUOTE_DICE
    if in_text and not text.rstrip(" \"')*").endswith("?"):
        floor = QUOTE_DICE_BARE
    scored = [(best(dice, seg, q), q) for q in cands]
    scored = [x for x in scored if x[0] >= floor]
    return max(scored, key=lambda x: x[0])[1] if scored else None


def segment_message(
    msg: dict[str, Any], cands: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Split one client message into segments; a segment that follows a quote of our question is mapped inline."""
    lines = _clean_lines(msg["body"])
    paras: list[list[str]] = [[]]
    for ln in lines:
        if ln.strip():
            paras[-1].append(ln)
        elif paras[-1]:
            paras.append([])
    segs: list[dict[str, Any]] = []
    pending: dict[str, Any] | None = None  # quote waiting for its answer text

    def _emit(text: str, q: dict[str, Any] | None) -> None:
        text = _tidy(text)
        if not text:
            return
        segs.append({"text": text, "inline_q": q})

    for para_lines in paras:
        if not para_lines:
            continue
        # '>' quoted lines are markers only, never segments
        block: list[str] = []
        for ln in para_lines:
            if ln.lstrip().startswith(">"):
                if block:
                    pending = _flush(block, cands, pending, _emit)
                    block = []
                q = _match_quote(ln.lstrip().lstrip(">").strip(), cands)
                if q is not None:
                    pending = q
                continue
            block.append(ln)
        if block:
            pending = _flush(block, cands, pending, _emit)
    for n, s in enumerate(segs, 1):
        s["sid"] = f"{msg['id']}-s{n}"
        s["text_sha"] = text_sha(s["text"])
    return segs


def _flush(
    block: list[str],
    cands: list[dict[str, Any]],
    pending: dict[str, Any] | None,
    emit: Callable[[str, dict[str, Any] | None], None],
) -> dict[str, Any] | None:
    """Emit the segments of one paragraph. Text after a quote (in this paragraph, or the next one after a '>'
    quote) answers that quote; a repeated question line inside the text is itself a quote marker.
    """
    para = "\n".join(block)
    spans = _units(para)
    run_start: int | None = None
    run_end = 0
    current = pending
    last_quote: tuple[int, int] | None = None
    for a, b in spans:
        q = _match_quote(para[a:b], cands, in_text=True)
        if q is not None:
            if run_start is not None:
                emit(para[run_start:run_end], current)
            run_start, current, last_quote = None, q, (a, b)
            continue
        if run_start is None:
            run_start = a
        run_end = b
    if run_start is not None:
        emit(para[run_start:run_end], current)
    elif last_quote is not None:  # a repeated question with nothing after it: keep the words, never drop them
        emit(para[last_quote[0]:last_quote[1]], None)
    return None


# ------------------------------------------------------------------------------------------- build
def estimate_usd(states: list[Any], questions: dict[str, Any]) -> float:
    qlen = len(json.dumps(questions))
    chars = sum(len(json.dumps(s)) + qlen for s in states)
    return chars / 4 / 1_000_000 * JEV_USD_PER_MTOK * BUDGET_MARGIN


def _jev_question(cands: list[dict[str, Any]]) -> dict[str, Any]:
    opts = {}
    for q in cands:
        to = f" to {q['to']}" if q["to"] else ""
        opts[q["qid"]] = f"[asked {q['date']}{to}] {re.sub(r'\s+', ' ', q['text'])}"[
            :OPT_DESC_CHARS
        ]
    opts["new_point"] = "states something new; answers none of our questions"
    opts["none"] = "greeting, filler or not about the work"
    instructions = (
        "Which of our earlier questions does this client segment answer? Only a question asked before "
        "the segment date can be answered. Short replies ('Yes', 'Wed') answer the question the "
        "client was asked most recently on that topic."
    )
    try:
        from execution.modules import (
            jev_client,
        )  # noqa: PLC0415 (lazy: offline runs never import requests)

        return jev_client.choice(instructions, opts)
    except (
        ImportError
    ):  # same Decisions-API shape jev_client.choice builds; keeps the tool usable without requests
        return {"type": "choice", "instructions": instructions, "criteria": opts}


def _lexical_guess(s: dict[str, Any], cands: list[dict[str, Any]]) -> None:
    """Best token-Jaccard question. A terse reply (<= TERSE_WORDS words) with a weak match is proposed for the
    first question of our latest message addressed to its author: "Yes but my guess is it'll be Wed" answers the
    item we asked that person most recently, not whichever question shares the word "Wed"."""
    seg_t = tokens(s["text"])
    scored = sorted(((best(jaccard, seg_t, q), q["qid"]) for q in cands), reverse=True)
    top = scored[0] if scored and scored[0][0] > 0 else None
    note = ""
    if len(s["text"].split()) <= TERSE_WORDS and (top is None or top[0] < TERSE_WEAK):
        mine = [q for q in cands if s["author"].lower() in q["to"].lower()]
        if mine:
            last_msg = max(mine, key=lambda q: (q["date"], q["msg_id"]))["msg_id"]
            first = next(q for q in mine if q["msg_id"] == last_msg)
            top = (0.0, first["qid"])
            note = "terse reply: proposed the first question of our latest message to this author"
    s.update(qid=top[1] if top else None, proposed=top[1] if top else "none", method="lexical",
             confidence=round(top[0], 3) if top else 0.0, status="needs_confirm")
    if note:
        s["note"] = note


def build(
    thread: dict[str, Any],
    *,
    live: bool = False,
    max_usd: float = 0.05,
    decide_many: Callable[..., list[Any]] | None = None,
    ledger: Path | None = LEDGER,
    confirmations: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    msgs = thread["messages"]
    questions = [q for m in msgs if m["author"] == "us" for q in extract_questions(m)]
    qby = {q["qid"]: q for q in questions}
    segs: list[dict[str, Any]] = []
    for m in msgs:
        if m["author"] == "us":
            continue
        cands = [q for q in questions if q["date"] <= m["date"]]
        for s in segment_message(m, cands):
            s.update(
                msg_id=m["id"],
                author=m["author"],
                date=m["date"],
                subject=m.get("subject", ""),
            )
            q = s.pop("inline_q")
            if q is not None:
                s.update(qid=q["qid"], method="inline", confidence=1.0, status="mapped")
            else:
                s.update(qid=None, method=None, confidence=0.0, status="unmapped")
            segs.append(s)
    unmapped = [s for s in segs if s["status"] == "unmapped"]
    jev_info: dict[str, Any] = {"ran": False, "calls": 0, "cost_usd": 0.0}
    for s in unmapped:  # offline guess first (always needs_confirm); --live overwrites it
        _lexical_guess(s, [q for q in questions if q["date"] < s["date"]])
    if unmapped:
        last = max(s["date"] for s in unmapped)
        cands = [q for q in questions if q["date"] < last]
        jq = {"maps_to": _jev_question(cands)}
        states = [
            {
                "segment": s["text"],
                "author": s["author"],
                "date": s["date"],
                "subject": s["subject"],
            }
            for s in unmapped
        ]
        est = estimate_usd(states, jq)
        jev_info["estimate_usd"] = round(est, 6)
        if not live:
            jev_info["note"] = (
                f"dry-run: {len(states)} segments not sent to Jev (est ${est:.4f}); pass --live"
            )
        else:
            if est > max_usd:
                raise BudgetError(
                    f"budget guard: estimated ${est:.4f} > --max-usd {max_usd:.2f}; nothing sent"
                )
            if decide_many is None:
                from execution.modules import jev_client  # noqa: PLC0415

                decide_many = jev_client.decide_many
            results = decide_many(states, jq)
            if len(results) != len(states):
                raise AnswerMapError(
                    f"jev returned {len(results)} results for {len(states)} segments"
                )
            cost = 0.0
            for s, res in zip(unmapped, results):
                cost += float(getattr(res, "cost_usd", 0.0) or 0.0)
                _apply_jev(s, res, qby)
            jev_info.update(ran=True, calls=len(states), cost_usd=round(cost, 6))
            if ledger is not None:
                from execution.modules import jev_client  # noqa: PLC0415

                jev_client.append_ledger(
                    {
                        "caller": "answer_map",
                        "project": thread.get("project", ""),
                        "cost": cost,
                        "calls": len(states),
                        "estimate": round(est, 6),
                    },
                    ledger,
                )
            if cost > max_usd:
                jev_info["warning"] = (
                    f"actual ${cost:.4f} exceeded --max-usd {max_usd:.2f}"
                )
    by_sid = {x["sid"]: x for x in segs}
    for sid, entry in (confirmations or {}).items():
        if sid not in by_sid:
            raise AnswerMapError(f"confirmation {sid}: no such segment in this build (rebuilt or removed source?)")
        if not isinstance(entry, dict) or not entry.get("text_sha"):
            raise AnswerMapError(f"confirmation {sid}: needs {{choice, text_sha}} (bound to the segment text)")
        choice = entry.get("choice")
        if entry["text_sha"] != text_sha(by_sid[sid]["text"]):
            raise AnswerMapError(
                f"confirmation {sid}: segment text changed since it was confirmed; re-confirm it"
            )
        for s in (by_sid[sid],):
            if True:
                ok = choice in qby or choice in ("new_point", "none")
                if not ok:
                    raise AnswerMapError(
                        f"confirmation {sid}: unknown choice {choice!r}"
                    )
                s.update(
                    qid=choice if choice in qby else None,
                    proposed=choice,
                    method="operator",
                    confidence=1.0,
                    status="confirmed",
                )
    for q in questions:
        q["answers"] = [
            {
                "sid": s["sid"],
                "author": s["author"],
                "date": s["date"],
                "quote": s["text"],
                "method": s["method"],
                "confidence": s["confidence"],
                "status": s["status"],
            }
            for s in segs
            if s["qid"] == q["qid"]
        ]
        q["answered"] = any(
            a["status"] in ("mapped", "confirmed") for a in q["answers"]
        )
    counts = {
        "questions": len(questions),
        "segments": len(segs),
        "inline": sum(s["method"] == "inline" for s in segs),
        "lexical": sum(s["method"] == "lexical" for s in segs),
        "jev": sum(s["method"] == "jev" for s in segs),
        "confirmed": sum(s["status"] == "confirmed" for s in segs),
        "needs_confirm": sum(s["status"] == "needs_confirm" for s in segs),
        "answered_questions": sum(q["answered"] for q in questions),
    }
    return {
        "project": thread.get("project", ""),
        "questions": questions,
        "segments": segs,
        "counts": counts,
        "jev": jev_info,
    }


class BudgetError(AnswerMapError):
    """Estimate above --max-usd: nothing sent. Exit 1."""


def _apply_jev(s: dict[str, Any], res: Any, qby: dict[str, dict[str, Any]]) -> None:
    if getattr(res, "error", None):
        s.update(
            method="jev",
            confidence=0.0,
            status="needs_confirm",
            note=f"jev error: {res.error}",
        )
        return
    pick = res.choice("maps_to", "")
    conf = round(res.confidence("maps_to", 0.0), 4)
    valid = pick in ("new_point", "none") or (
        pick in qby and qby[pick]["date"] < s["date"]
    )
    s.update(method="jev", confidence=conf, proposed=pick or "none")
    s["qid"] = pick if pick in qby else None
    s["status"] = "mapped" if valid and conf >= CONF_GATE else "needs_confirm"
    if not valid:
        s["note"] = (
            f"jev pick {pick!r} is not a question asked before {s['date']}"
        )


def _bq(text: str) -> str:
    return "\n".join("> " + ln if ln.strip() else ">" for ln in text.splitlines())


def render_md(amap: dict[str, Any]) -> str:
    c = amap["counts"]
    out = [
        f"# Answer map: {amap['project']}",
        "",
        f"{c['questions']} questions, {c['segments']} client segments; {c['answered_questions']} questions "
        f"answered; {c['needs_confirm']} segments need operator confirmation.",
        "",
        "## Questions",
        "",
    ]
    for q in amap["questions"]:
        to = f", to {q['to']}" if q["to"] else ""
        out += [f"### {q['qid']} (asked {q['date']}{to})", "", _bq(q["text"]), ""]
        if not q["answered"]:
            out += [
                "**UNANSWERED**"
                + (" (unconfirmed proposals below)" if q["answers"] else ""),
                "",
            ]
        for a in q["answers"]:
            out += [
                f"Answer from {a['author']}, {a['date']} ({a['method']}, confidence {a['confidence']}, "
                f"{a['status']}, {a['sid']}):",
                "",
                _bq(a["quote"]),
                "",
            ]
    out += ["## Client points that answer no question", ""]
    pts = [
        s
        for s in amap["segments"]
        if s["qid"] is None and s["status"] in ("mapped", "confirmed")
    ]
    for s in pts:
        out += [
            f"{s['author']}, {s['date']} ({s.get('proposed')}, {s['sid']}):",
            "",
            _bq(s["text"]),
            "",
        ]
    if not pts:
        out += ["None.", ""]
    out += ["## Unclear: reviewers check against the client's words", ""]
    qby = {q["qid"]: q for q in amap["questions"]}
    nc = [s for s in amap["segments"] if s["status"] == "needs_confirm"]
    for s in nc:
        prop = s.get("proposed") or "none"
        out += [
            f"{s['sid']} (text_sha {s.get('text_sha', '')}): {s['author']}, {s['date']} ({s['method']}, confidence {s['confidence']})",
            "",
            _bq(s["text"]),
            "",
            f"Proposed: {prop}",
        ]
        if prop in qby:
            out += ["", _bq(qby[prop]["text"])]
        out.append("")
    if not nc:
        out += ["None.", ""]
    return "\n".join(out)


# ------------------------------------------------------------------------------------------- check
def _draft_asks(text: str) -> list[str]:
    lines = [ln for ln in text.splitlines() if not ln.lower().startswith("subject:")]
    asks = [ln.strip() for ln in lines if NUM_RE.match(ln)]
    asks += [s for s in sentences("\n".join(lines)) if s.rstrip("\"')").endswith("?")]
    return asks


def check(amap: dict[str, Any], drafts: dict[str, str]) -> dict[str, Any]:
    if not isinstance(amap, dict) or not isinstance(amap.get("questions"), list):
        raise AnswerMapError(
            "map must be an answer_map.json object with a questions list"
        )
    answered = [q for q in amap["questions"] if q.get("answered")]
    proposed = [
        q for q in amap["questions"] if not q.get("answered") and q.get("answers")
    ]
    fails: list[dict[str, Any]] = []
    must: dict[str, dict[str, Any]] = {}
    for name, text in drafts.items():
        body = "\n".join(
            ln for ln in text.splitlines() if not ln.lower().startswith("subject:")
        )
        for ask in _draft_asks(text):
            at = tokens(ask)
            for q in answered:
                sc = best(overlap, at, q)
                if sc >= REASK_OVERLAP:
                    fails.append(
                        {
                            "kind": "re-ask",
                            "draft": name,
                            "sentence": ask,
                            "qid": q["qid"],
                            "score": round(sc, 2),
                            "answers": _good(q),
                        }
                    )
        for sent in sentences(body):
            st = tokens(sent)
            if MISSING_RE.search(sent):
                for q in answered:
                    sc = best(lambda a, b: overlap(a, b, 1), st, q)
                    if sc >= MISSING_OVERLAP:
                        fails.append(
                            {
                                "kind": "says-missing",
                                "draft": name,
                                "sentence": sent,
                                "qid": q["qid"],
                                "score": round(sc, 2),
                                "answers": _good(q),
                            }
                        )
            for q in answered + proposed:
                shared = st & tokens(q["text"])
                if len(shared) >= MUSTCHECK_SHARED:
                    item = must.setdefault(
                        q["qid"],
                        {
                            "qid": q["qid"],
                            "question": q["text"],
                            "date": q["date"],
                            "confirmed": q.get("answered", False),
                            "answers": (
                                q["answers"] if not q.get("answered") else _good(q)
                            ),
                            "draft_sentences": [],
                        },
                    )
                    if sent not in item["draft_sentences"]:
                        item["draft_sentences"].append(sent)
    seen: set[tuple[str, str, str, str]] = set()
    uniq = []
    for f in fails:  # a numbered ask is also a sentence: report each (draft, kind, question, wording) once
        key = (f["draft"], f["kind"], f["qid"], re.sub(r"^\s*\d+\.\s*", "", f["sentence"]).strip())
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    return {"ok": not uniq, "fails": uniq, "must_check": list(must.values())}


def _good(q: dict[str, Any]) -> list[dict[str, Any]]:
    return [a for a in q["answers"] if a["status"] in ("mapped", "confirmed")]


def render_brief(res: dict[str, Any]) -> str:
    out = [
        "# Answer-map brief (client answers this draft touches)",
        "",
        "Each item: our question, the client's answer verbatim, and the draft sentences that touch it. "
        "Check the draft states each answer correctly and does not re-ask or contradict it.",
        "",
    ]
    for f in res["fails"]:
        out += [f"FAIL {f['kind']} ({f['qid']}): {f['sentence']}", ""]
    for m in res["must_check"]:
        tag = "" if m["confirmed"] else " (UNCONFIRMED mapping)"
        out += [f"## {m['qid']} (asked {m['date']}){tag}", "", _bq(m["question"]), ""]
        for a in m["answers"]:
            out += [f"Answer from {a['author']}, {a['date']}:", "", _bq(a["quote"]), ""]
        shown = m["draft_sentences"][:BRIEF_SENTENCES]
        more = len(m["draft_sentences"]) - len(shown)
        out += ["Draft sentences:", ""] + [_bq(s) + "\n" for s in shown]
        if more > 0:
            out += [f"(+{more} more draft sentences touch this question)", ""]
    if not res["must_check"] and not res["fails"]:
        out += ["Nothing in the draft touches an answered question.", ""]
    return "\n".join(out)


def print_check(res: dict[str, Any]) -> None:
    for f in res["fails"]:
        print(
            f"FAIL {f['kind']} [{f['draft']}] {f['qid']} (overlap {f['score']}): {f['sentence']}"
        )
        for a in f["answers"]:
            print(
                f"  already answered by {a['author']} on {a['date']}: \"{a['quote']}\""
            )
    for m in res["must_check"]:
        tag = "" if m["confirmed"] else " (unconfirmed)"
        print(
            f"must-check {m['qid']}{tag}: {len(m['draft_sentences'])} draft sentence(s)"
        )
        for a in m["answers"]:
            print(f"  {a['author']} {a['date']}: \"{a['quote']}\"")
    print("PASS" if res["ok"] else f"FAIL: {len(res['fails'])} finding(s)")


# ------------------------------------------------------------------------------------------- CLI
def main(
    argv: list[str] | None = None,
    *,
    decide_many: Callable[..., list[Any]] | None = None,
    ledger: Path | None = LEDGER,
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("from-files", help="compose thread.json from repo text files")
    f.add_argument("--project", required=True)
    f.add_argument("--ours", nargs="+", default=[])
    f.add_argument("--theirs", nargs="+", default=[])
    f.add_argument("--out")
    b = sub.add_parser("build", help="map client segments to our questions")
    b.add_argument("--thread", required=True)
    b.add_argument("--out-dir")
    b.add_argument(
        "--confirm", help="JSON {sid: {choice: qid|new_point|none, text_sha}} of operator confirmations"
    )
    b.add_argument("--live", action="store_true")
    b.add_argument("--max-usd", type=float, default=0.05)
    c = sub.add_parser("check", help="check drafts against an answer map")
    c.add_argument("--map", required=True)
    c.add_argument("--draft", nargs="+", required=True)
    c.add_argument("--brief")
    c.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "from-files":
            if not a.ours and not a.theirs:
                raise AnswerMapError("give --ours and/or --theirs files")
            out = resolve_out(
                a.out or ROOT / ".tmp" / "answer_map" / a.project / "thread.json"
            )
            t = from_files(a.project, a.ours, a.theirs)
            write(out, json.dumps(t, indent=2, ensure_ascii=False))
            print(f"thread: {len(t['messages'])} messages -> {out}")
            return 0
        if a.cmd == "build":
            thread = load_thread(a.thread)
            out_dir = resolve_out(a.out_dir or Path(a.thread).resolve().parent)
            conf_path = Path(a.confirm) if a.confirm else out_dir / "confirmations.json"
            confirmations = (
                read_json(conf_path) if (a.confirm or conf_path.exists()) else None
            )
            if confirmations is not None and not isinstance(confirmations, dict):
                raise AnswerMapError(
                    f"{conf_path}: confirmations must be an object {{sid: choice}}"
                )
            amap = build(
                thread,
                live=a.live,
                max_usd=a.max_usd,
                decide_many=decide_many,
                ledger=ledger,
                confirmations=confirmations,
            )
            write(
                out_dir / "answer_map.json",
                json.dumps(amap, indent=2, ensure_ascii=False),
            )
            write(out_dir / "ANSWER_MAP.md", render_md(amap))
            print(
                json.dumps(
                    {
                        "counts": amap["counts"],
                        "jev": amap["jev"],
                        "out_dir": str(out_dir),
                    },
                    indent=2,
                )
            )
            return 0
        amap = read_json(a.map)
        drafts = {d: read_text(d) for d in a.draft}
        res = check(amap, drafts)
        if a.brief:
            write(resolve_out(a.brief), render_brief(res))
        if a.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            print_check(res)
        return 0 if res["ok"] else 1
    except BudgetError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except AnswerMapError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
