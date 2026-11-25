"""Settled-facts check for outward text: flags drafts that contradict a project's fact register.

description: Deterministic pre-round-1 check (directive: directives/infrastructure/fact_register.md). A project's
             register (evals/{project}/facts.json) lists settled facts, each with topic regexes, regexes for
             contradicting/stale phrasings, a source and a since/until date window. `check` scans each draft
             sentence: a contradiction fails (exit 1); a topic hit becomes a must-check item for the round-1
             red-team brief. Email drafts (a "Subject:" line) also fail on a signature block or "-" bullets.
             `replay` measures the check on logged escapes: it runs on the version before each fix commit
             (register as of that commit's date) and counts escapes whose changed lines were flagged.
             Offline, stdlib + git only, no LLM, no spend.
inputs: check --project P --draft FILE... [--as-of YYYY-MM-DD] [--json] [--brief OUT.md];
        replay --project P [--json]; both take [--root DIR] (evals root).
outputs: stdout findings / must-check list / replay table; optional brief markdown. Exit 0 clean, 1 contradiction
         or format fail, 3 error (bad register, bad regex, missing file).
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

try:  # no secrets are read; kept for the workspace script contract
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # stdlib-only by design: the check must run without third-party packages
    pass

_ROOT = Path(__file__).resolve().parents[2]
EVALS_ROOT = _ROOT / "evals"
SENT_SPLIT = re.compile(r"(?<=[.!?;:])\s+(?=[A-Z0-9\"'(])")
SHA_RE = re.compile(r"\b[0-9a-f]{7,12}\b")
SIGNOFF_RE = re.compile(
    r"^(thanks|thank you|many thanks|best|best wishes|regards|kind regards|cheers)( [A-Z][a-z]+)?,?$", re.I
)
# A sentence quoting an old claim to withdraw it needs BOTH a reported-speech verb and a withdrawal marker.
REPORTED_RE = re.compile(r"\b(said|says|wrote|stated|told (you|her|him|them))\b", re.I)
WITHDRAW_RE = re.compile(
    r"\b(no longer (applies|holds|stands|true)|withdraw[sn]?|one change to|(a )?change to (my|that|the|our|this) (email|"
    r"message|update)|(is|was) (wrong|out of date|superseded)|does not apply|doesn't apply)\b",
    re.I,
)
# A negation just before the matched phrase ("nobody needs to re-register", "not using X") flips its meaning.
NEGATION_RE = re.compile(r"\b(not|no|never|nobody|no one|without|instead of|nor|don't|won't|doesn't|isn't|aren't)\b[^.;]{0,25}$", re.I)
MAX_LINES_SHOWN = 10
BULLET_RE = re.compile(r"^\s*[-•*]\s+\S")


class RegisterError(Exception):
    pass


def load_register(project: str, root: Path | None = None) -> list[dict]:
    if not re.fullmatch(r"[a-z0-9_-]+", project):
        raise RegisterError(f"bad project slug {project!r}")
    path = (root or EVALS_ROOT) / project / "facts.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RegisterError(f"no register at {path}") from None
    except json.JSONDecodeError as exc:
        raise RegisterError(f"{path}: line {exc.lineno}: {exc.msg}") from None
    facts = data.get("facts")
    if not isinstance(facts, list) or not facts:
        raise RegisterError(f"{path}: 'facts' must be a non-empty list")
    seen: set[str] = set()
    for f in facts:
        fid = f.get("id")
        if not fid or fid in seen:
            raise RegisterError(f"{path}: missing or duplicate fact id {fid!r}")
        seen.add(fid)
        for key in ("statement", "source", "since"):
            if not f.get(key):
                raise RegisterError(f"{path}: {fid}: missing {key}")
        for key in ("since", "until"):
            v = f.get(key)
            if v is not None and not (isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v)):
                raise RegisterError(f"{path}: {fid}: {key} must be YYYY-MM-DD, got {v!r}")
        if f.get("until") and f["until"] <= f["since"]:
            raise RegisterError(f"{path}: {fid}: until {f['until']} is not after since {f['since']}")
        try:
            f["_topics"] = [re.compile(p, re.I) for p in f.get("topics") or []]
            f["_contra"] = [re.compile(p, re.I) for p in f.get("contradicts") or []]
        except re.error as exc:
            raise RegisterError(f"{path}: {fid}: bad regex: {exc}") from None
        if not f["_topics"] and not f["_contra"]:
            raise RegisterError(f"{path}: {fid}: needs topics or contradicts")
    return facts


def active(facts: list[dict], as_of: str) -> list[dict]:
    """Facts settled on or before as_of and not yet superseded (until is exclusive)."""
    return [
        f
        for f in facts
        if f["since"] <= as_of and not (f.get("until") and f["until"] <= as_of)
    ]


def sentences(text: str) -> list[tuple[int, str]]:
    """(1-based line, sentence) pairs; a sentence never spans lines (emails wrap by paragraph)."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for s in SENT_SPLIT.split(line.strip()):
            if s.strip():
                out.append((n, s.strip()))
    return out


def format_findings(text: str) -> list[dict]:
    """Email rules (CLAUDE.md, 2026-11-24): no signature/name block after the sign-off; numbered points only."""
    lines = text.splitlines()
    if not any(re.match(r"^subject:", ln, re.I) for ln in lines[:5]):
        return []
    out = []
    for n, ln in enumerate(lines, 1):
        if BULLET_RE.match(ln):
            out.append(
                {"line": n, "kind": "format", "rule": "dash_bullet", "text": ln.strip()}
            )
    signoff = max(
        (n for n, ln in enumerate(lines, 1) if SIGNOFF_RE.match(ln.strip())), default=0
    )
    if signoff:
        tail = [
            (n, ln.strip())
            for n, ln in enumerate(lines, 1)
            if n > signoff and ln.strip()
        ]
        if tail:
            out.append(
                {
                    "line": tail[0][0],
                    "kind": "format",
                    "rule": "signature_block",
                    "text": " / ".join(t for _, t in tail)[:160],
                }
            )
    return out


def check_text(text: str, facts: list[dict], as_of: str) -> dict:
    live = active(facts, as_of)
    contradictions, must = [], {}
    for n, s in sentences(text):
        for f in live:
            m = next((m for p in f["_contra"] if (m := p.search(s))), None)
            hit = m.re.pattern if m else None
            negated = bool(m) and bool(NEGATION_RE.search(s[: m.start()]))
            retracted = bool(m) and bool(REPORTED_RE.search(s)) and bool(WITHDRAW_RE.search(s))
            if hit and (negated or retracted):  # a person checks it; never a silent pass
                hit = None
                must.setdefault(f["id"], {"fact": f["id"], "statement": f["statement"], "source": f["source"],
                                          "lines": []})["lines"].append(n)
            elif hit:
                contradictions.append(
                    {
                        "line": n,
                        "kind": "contradiction",
                        "fact": f["id"],
                        "text": s,
                        "statement": f["statement"],
                        "source": f["source"],
                        "pattern": hit,
                    }
                )
            elif any(p.search(s) for p in f["_topics"]):
                must.setdefault(
                    f["id"],
                    {
                        "fact": f["id"],
                        "statement": f["statement"],
                        "source": f["source"],
                        "lines": [],
                    },
                )["lines"].append(n)
    return {
        "as_of": as_of,
        "contradictions": contradictions,
        "format": format_findings(text),
        "must_check": list(must.values()),
        "facts_active": len(live),
    }


def brief_md(path: str, res: dict) -> str:
    out = [
        f"## Settled facts this draft touches ({path}, register as of {res['as_of']})",
        "Round 1 must confirm each sentence on these lines states the fact below, not an older version.",
        "",
    ]
    for i, m in enumerate(res["must_check"], 1):
        out.append(
            f"{i}. {m['fact']} (lines {_lines_txt(m['lines'])}): {m['statement']} [{m['source']}]"
        )
    if res["contradictions"]:
        out += ["", "Contradictions (fix before round 1):"]
        out += [
            f"{i}. line {c['line']} vs {c['fact']}: \"{c['text']}\""
            for i, c in enumerate(res["contradictions"], 1)
        ]
    return "\n".join(out) + "\n"


def cmd_check(a: argparse.Namespace) -> int:
    facts = load_register(a.project, a.root)
    as_of = a.as_of or date.today().isoformat()
    worst, results, briefs = 0, {}, []
    for d in a.draft:
        p = Path(d)
        if not p.is_file():
            raise RegisterError(f"draft not found: {d}")
        res = check_text(p.read_text(encoding="utf-8", errors="replace"), facts, as_of)
        results[d] = res
        briefs.append(brief_md(d, res))
        if res["contradictions"] or res["format"]:
            worst = 1
    if a.brief:
        Path(a.brief).write_text("\n".join(briefs), encoding="utf-8")
    if a.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return worst
    for d, res in results.items():
        bad = len(res["contradictions"]) + len(res["format"])
        print(
            f"{d}: {'FAIL' if bad else 'ok'}  contradictions={len(res['contradictions'])} "
            f"format={len(res['format'])} must_check={len(res['must_check'])} (facts as of {res['as_of']})"
        )
        for c in res["contradictions"]:
            print(
                f"  CONTRADICTS {c['fact']} line {c['line']}: \"{c['text'][:140]}\"\n    fact: {c['statement']} [{c['source']}]"
            )
        for f in res["format"]:
            print(f"  FORMAT {f['rule']} line {f['line']}: {f['text'][:140]}")
        for m in res["must_check"]:
            print(f"  must-check {m['fact']} lines {_lines_txt(m['lines'])}")
    return worst


def _git(*args: str, cwd: Path = _ROOT) -> str | None:
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
    except FileNotFoundError:
        raise RegisterError("git is not installed: replay needs git") from None
    return r.stdout if r.returncode == 0 else None


def _lines_txt(lines: list[int]) -> str:
    shown = ", ".join(map(str, lines[:MAX_LINES_SHOWN]))
    return shown + (f" (+{len(lines) - MAX_LINES_SHOWN} more)" if len(lines) > MAX_LINES_SHOWN else "")


def changed_old_lines(old: str, new: str) -> set[int]:
    sm = difflib.SequenceMatcher(
        None, old.splitlines(), new.splitlines(), autojunk=False
    )
    out: set[int] = set()
    for tag, i1, i2, _j1, _j2 in sm.get_opcodes():
        if tag in ("replace", "delete"):
            out.update(range(i1 + 1, i2 + 1))
        elif tag == "insert":  # an insertion fixes the sentence around it
            out.update({i1, i1 + 1})
    return out


def _judge(row_id: str, category: str | None, sha: str | None, as_of: str, old: str, lines: set[int] | None,
           facts: list[dict], label: list[str] | None) -> dict:
    """lines None = the whole text (escape never fixed). label None = unlabelled: any hit on the lines counts."""
    res = check_text(old, facts, as_of)
    on = (lambda n: True) if lines is None else (lambda n: n in lines)
    want = (lambda fid: True) if label is None else (lambda fid: fid in label)
    hard = any(on(c["line"]) and want(c["fact"]) for c in res["contradictions"])
    hard = hard or any(on(f["line"]) and (label is None or "FORMAT" in label) for f in res["format"])
    flag = any(want(m["fact"]) and any(on(n) for n in m["lines"]) for m in res["must_check"])
    return {"id": row_id, "category": category, "sha": sha, "as_of": as_of, "labelled": label is not None,
            "result": "caught" if hard else "flagged" if flag else "missed"}


def replay_row(row: dict, facts: list[dict], repo: Path = _ROOT, label: list[str] | None = None) -> dict:
    """Re-run the check on the text the escape shipped in. label = fact ids the escape is about ([] = not a fact
    issue -> out_of_scope). Without a fix commit, an escape that was never fixed is judged on the current file."""
    base = {"id": row["id"], "category": row.get("category"), "labelled": label is not None}
    if label == []:
        return {**base, "sha": None, "as_of": None, "result": "out_of_scope"}
    path = row["deliverable"]
    for sha in SHA_RE.findall(row.get("evidence", "")):
        if _git("cat-file", "-e", f"{sha}^{{commit}}", cwd=repo) is None:
            continue
        old, new = _git("show", f"{sha}^:{path}", cwd=repo), _git("show", f"{sha}:{path}", cwd=repo)
        if old is None or new is None or old == new:
            continue
        as_of = (_git("show", "-s", "--format=%cs", sha, cwd=repo) or "").strip()
        return _judge(row["id"], row.get("category"), sha, as_of, old, changed_old_lines(old, new), facts, label)
    cur = repo / path
    never_fixed = label is not None and "FORMAT" in label  # a format escape still in the file (no fix commit)
    if never_fixed and cur.resolve().is_relative_to(repo.resolve()) and cur.is_file() and row.get("date"):
        return _judge(row["id"], row.get("category"), None, row["date"],
                      cur.read_text(encoding="utf-8", errors="replace"), None, facts, label)
    return {**base, "sha": None, "as_of": None, "result": "no_diff"}


def cmd_replay(a: argparse.Namespace) -> int:
    facts = load_register(a.project, a.root)
    ledger = (a.root or EVALS_ROOT) / a.project / "escaped.jsonl"
    rows = (
        [
            json.loads(ln)
            for ln in ledger.read_text(encoding="utf-8").splitlines()
            if ln.strip()
        ]
        if ledger.exists()
        else []
    )
    lab_path = (a.root or EVALS_ROOT) / a.project / "escape_fact_labels.json"
    labels = json.loads(lab_path.read_text(encoding="utf-8")).get("labels", {}) if lab_path.exists() else {}
    out = [replay_row(r, facts, label=labels.get(r["id"])) for r in rows]
    tally = {
        k: sum(o["result"] == k for o in out)
        for k in ("caught", "flagged", "missed", "no_diff", "out_of_scope")
    }
    scored = tally["caught"] + tally["flagged"] + tally["missed"]
    summary = {
        "escapes": len(out),
        **tally,
        "replayable": scored,
        "caught_rate": round(tally["caught"] / scored, 3) if scored else None,
        "caught_or_flagged_rate": (
            round((tally["caught"] + tally["flagged"]) / scored, 3) if scored else None
        ),
    }
    if a.json:
        print(json.dumps({"summary": summary, "rows": out}, indent=2))
        return 0
    for o in out:
        print(
            f"  {o['result']:8} {o['id']} {o['category'] or '':22} {o['sha'] or '-'} {o['as_of'] or ''}"
        )
    print(json.dumps(summary))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--project", required=True)
    c.add_argument("--draft", nargs="+", required=True)
    c.add_argument("--as-of")
    c.add_argument("--json", action="store_true")
    c.add_argument("--brief")
    r = sub.add_parser("replay")
    r.add_argument("--project", required=True)
    r.add_argument("--json", action="store_true")
    for sp in (c, r):
        sp.add_argument("--root", type=Path, default=None)
    a = ap.parse_args(argv)
    try:
        return cmd_check(a) if a.cmd == "check" else cmd_replay(a)
    except RegisterError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
