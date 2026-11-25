"""Every eval-sheet question must cite a real line: the path exists and its quoted words sit at (or within 3 lines
of) the cited line. A citation that does not hold is an invented requirement (operator rule: never fabricate)."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CITE = re.compile(r"([\w./-]+\.(?:md|py|json|sh|txt)):(\d+)(?:-(\d+))?\s*\(([^)]*)\)")
WORD = re.compile(r"[a-z0-9]{3,}")


def citations():
    for rp in sorted((ROOT / "evals").glob("*/rubric.json")):
        for q in json.loads(rp.read_text(encoding="utf-8"))["questions"]:
            for m in CITE.finditer(q.get("source", "")):
                yield pytest.param(rp.parent.name, q["id"], *m.groups(), id=f"{rp.parent.name}:{q['id']}:{m.group(1)}")


def check(path, start, end, quote):
    p = ROOT / path
    if not p.is_file():
        return f"missing file {path}"
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    a, b = int(start), int(end or start)
    window = " ".join(lines[max(0, a - 4): b + 3]).lower()
    words = [w for w in WORD.findall(quote.lower()) if w not in {"the", "and", "for", "with", "not", "are"}]
    if not words:
        return None
    hit = sum(w in window for w in words) / len(words)
    return None if hit >= 0.6 else f"quote not near {path}:{start} ({hit:.0%} of words found)"


@pytest.mark.parametrize("slug,qid,path,start,end,quote", list(citations()))
def test_citation_holds(slug, qid, path, start, end, quote):
    err = check(path, start, end, quote)
    assert err is None, err
