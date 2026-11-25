"""
trigger_first_line.py
description: Build the cold-email {{first_line}} for each QUALIFIED evidence-pack row by fixed template from the
             row's own fields (no LLM), then validate that every date / name / product token in the line traces
             to a source field. Rejects go to a separate file with the reason. Pure local work: no network, no spend.
inputs:  --in <pack.csv> (needs qualified, company, trigger_date, trigger_quote, trigger_url, markers);
         [--out first_lines.csv] [--rejects first_lines_rejects.csv]; --validate-only re-checks an existing
         first_line column (e.g. after a hand edit) instead of generating
outputs: <out> CSV (company,url,trigger_date,trigger_url,template_id,first_line), <rejects> CSV with reject_reason,
         summary line on stdout. Exit 1 if any QUALIFIED row is rejected.
usage:   python3 execution/gtm_icp_filters/trigger_first_line.py --in .tmp/<client>/pack/pack.csv
Directive: directives/gtm_icp_filters/trigger_first_line.md
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import re
import sys

MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
TEMPLATES = {
    "fda_510k": "Saw {company} received FDA 510(k) clearance for {quote} on {date}.",
    "dated_news": 'Saw the {date} news from {company}: "{quote}".',
}
MARKER_SUFFIX = ' Your site footer still shows "{marker}".'
FIXED_TOKENS = {
    t.lower()
    for tpl in list(TEMPLATES.values()) + [MARKER_SUFFIX]
    for t in re.findall(r"[A-Za-z0-9]+", re.sub(r"\{[a-z]+\}", " ", tpl))
}
LEGAL_TAIL = re.compile(
    r"[\s,]+(inc|incorporated|llc|l\.l\.c|corp|corporation|co|company|ltd|limited|lp|llp|"
    r"pllc|plc|gmbh|ag|sa)\.?$",
    re.I,
)
COPYRIGHT = re.compile(
    r"^(?:©|\(c\)|copyright)\s*(?:©\s*)?\d{4}(?:\s*[-–]\s*\d{4})?$", re.I
)
MAX_QUOTE = 90
QUALIFIED_TRUE = {"true", "1", "yes", "qualified"}


def tokens(s: str) -> list[str]:
    return [t.lower() for t in re.findall(r"[A-Za-z0-9]+", s or "")]


def display_company(name: str) -> str:
    n = (name or "").strip()
    while LEGAL_TAIL.search(n):
        n = LEGAL_TAIL.sub("", n).strip()
    return n.title() if n.isupper() and len(n) > 4 else n


def human_date(d: dt.date) -> str:
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


def pick_marker(markers: str) -> str:
    for m in re.split(r";\s*", markers or ""):
        if COPYRIGHT.match(m.strip()):
            return m.strip()
    return ""


def _date(row: dict) -> dt.date | None:
    try:
        return dt.date.fromisoformat((row.get("trigger_date") or "").strip())
    except ValueError:
        return None


def norm_quote(row: dict) -> str:
    return re.sub(r"\s+", " ", (row.get("trigger_quote") or "").strip())


def unneutralise(v: str) -> str:
    """Undo the spreadsheet-safety quote prefix the pack writer adds to cells starting with = + - @."""
    return (
        v[1:] if v[:1] == "'" and v[1:2] in ("=", "+", "-", "@", "'", "\t", "\r") else v
    )


def validate(line: str, row: dict) -> list[str]:
    """Contiguous-source validator. The quote and human_date(trigger_date) must appear verbatim; the company
    display name must appear; a footer marker may appear only as an exact copyright marker from `markers`.
    Once those spans are cut out, every remaining token must be a fixed template word: any other word,
    month or number (e.g. digits lifted from a non-copyright marker) is rejected."""
    why = []
    if not line or "\n" in line or "{" in line or "}" in line:
        return ["line empty or contains newline/brace"]
    d = _date(row)
    quote = norm_quote(row)
    company = display_company(row.get("company", ""))
    rest = line
    if not quote:
        why.append("trigger_quote empty")
    elif quote not in line:
        why.append("trigger_quote not rendered verbatim in line")
    else:
        rest = rest.replace(quote, " ", 1)
    if d is None:
        why.append(f"trigger_date unparseable: {row.get('trigger_date')!r}")
    elif human_date(d) not in line:
        why.append(f"trigger_date {d} not rendered in line")
    else:
        rest = rest.replace(human_date(d), " ", 1)
    if not company or company.lower() not in line.lower():
        why.append("company name not in line")
    else:
        i = rest.lower().find(company.lower())
        if i >= 0:
            rest = rest[:i] + " " + rest[i + len(company) :]
    for m in re.split(r";\s*", row.get("markers") or ""):
        m = m.strip()
        if m and COPYRIGHT.match(m) and f'"{m}"' in rest:
            rest = rest.replace(f'"{m}"', " ", 1)
    month_names = {x.lower() for x in MONTHS}
    for t in tokens(rest):
        if t in FIXED_TOKENS:
            continue
        if t in month_names:
            why.append(
                f"month {t!r} does not match trigger_date {row.get('trigger_date')!r}"
            )
        elif t.isdigit():
            why.append(f"number {t!r} not in source fields")
        else:
            why.append(f"token {t!r} not in source fields")
    return why


def qualified_why(row: dict) -> list[str]:
    if str(row.get("qualified", "")).strip().lower() not in QUALIFIED_TRUE:
        return [f"row not QUALIFIED (qualified={row.get('qualified')!r})"]
    return []


def build(row: dict) -> tuple[str, str, list[str]]:
    """Return (template_id, line, reject_reasons)."""
    why = qualified_why(row)
    company = display_company(row.get("company", ""))
    quote = norm_quote(row)
    d = _date(row)
    if not company:
        why.append("company empty")
    if not quote:
        why.append("trigger_quote empty")
    elif len(quote) > MAX_QUOTE:
        why.append(f"trigger_quote longer than {MAX_QUOTE} chars")
    elif re.search(r"[;{}<>\"]|https?:|www\.", quote):
        why.append("trigger_quote has a list separator, quote mark, markup or URL")
    if d is None:
        why.append(f"trigger_date unparseable: {row.get('trigger_date')!r}")
    if why:
        return "", "", why
    tid = (
        "fda_510k"
        if "accessdata.fda.gov" in (row.get("trigger_url") or "")
        else "dated_news"
    )
    line = TEMPLATES[tid].format(company=company, quote=quote, date=human_date(d))
    marker = pick_marker(row.get("markers", ""))
    if marker:
        line += MARKER_SUFFIX.format(marker=marker)
    return tid, line, validate(line, row)


def write(path: str, cols: list[str], rows: list[dict]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Template-only first lines with a source-token validator."
    )
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out")
    ap.add_argument("--rejects")
    ap.add_argument(
        "--validate-only",
        action="store_true",
        help="validate an existing first_line column",
    )
    a = ap.parse_args(argv)
    if not os.path.isfile(a.inp):
        print(f"input not found: {a.inp}", file=sys.stderr)
        return 2
    folder = os.path.dirname(os.path.abspath(a.inp))
    out = a.out or os.path.join(folder, "first_lines.csv")
    rej = a.rejects or os.path.join(folder, "first_lines_rejects.csv")
    with open(a.inp, newline="", encoding="utf-8-sig") as fh:
        rows = [
            {k: unneutralise(v or "") for k, v in r.items() if k is not None}
            for r in csv.DictReader(fh)
        ]
    good, bad, hard = [], [], 0
    for r in rows:
        if a.validate_only:
            line, tid = r.get("first_line", ""), r.get("template_id", "")
            why = qualified_why(r) + validate(line, r)
        else:
            tid, line, why = build(r)
        base = {
            "company": r.get("company", ""),
            "url": r.get("url", ""),
            "trigger_date": r.get("trigger_date", ""),
            "trigger_url": r.get("trigger_url", ""),
            "template_id": tid,
            "first_line": line,
        }
        if why:
            bad.append({**base, "reject_reason": "; ".join(why)})
            hard += str(r.get("qualified", "")).strip().lower() in QUALIFIED_TRUE
        else:
            good.append(base)
    write(
        out,
        ["company", "url", "trigger_date", "trigger_url", "template_id", "first_line"],
        good,
    )
    write(
        rej,
        [
            "company",
            "url",
            "trigger_date",
            "trigger_url",
            "template_id",
            "first_line",
            "reject_reason",
        ],
        bad,
    )
    print(
        f"rows={len(rows)} lines={len(good)} rejected={len(bad)} qualified_rejected={hard} out={out} rejects={rej}"
    )
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
