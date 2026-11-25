"""
prospect_evidence_pack.py
description: Build a two-check prospect evidence pack (pack.html + pack.csv) from finder/verifier row files.
             Fail-closed gate: a row is QUALIFIED only if every exit criterion holds; otherwise it is
             REJECTED with a reject_reason. Pure local file work: no network, no spend.
inputs:  --dir <pack dir> containing rows/*.json (schema below); --window-start/--window-end YYYY-MM-DD
         (trigger window, inclusive); screenshots referenced by absolute path
outputs: <dir>/pack.csv (with reject_reason), <dir>/pack.html, <dir>/img/<company-slug>__*.png (copied);
         summary line on stdout
usage:   python3 execution/gtm_icp_filters/prospect_evidence_pack.py --dir .tmp/<client>/pack
             --window-start 2026-08-01 --window-end 2026-11-30
Directive: directives/gtm_icp_filters/prospect_evidence_pack.md
Input: <dir>/rows/*.json, each a list of rows:
{company,url,vertical,hq,size,size_source,trigger_quote,trigger_url,trigger_date,
 markers:[str], visual_verdict, visual_notes, desk_png, mob_png,
 finder_status, verifier_status, verifier_notes, jev_score}
QUALIFIED = finder_status == verifier_status == "PASS", visual_verdict in {DATED, MIXED}, trigger_url is http(s),
trigger_quote non-empty, trigger_date ISO and inside the window, markers non-empty, both screenshots are non-empty
PNG files (magic bytes) resolving under <dir> or the repo .tmp/. CSV cells starting with = + - @ get a leading '.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import html
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
URL_OK = re.compile(r"^https?://\S+$", re.IGNORECASE)
OK_VERDICTS = {"DATED", "MIXED"}
COLS = [
    "qualified",
    "reject_reason",
    "company",
    "url",
    "vertical",
    "hq",
    "size",
    "size_source",
    "trigger_date",
    "trigger_quote",
    "trigger_url",
    "markers",
    "visual_verdict",
    "visual_notes",
    "verifier_status",
    "verifier_notes",
    "jev_score",
]


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:60].strip("-")
    return s or "company"


def markers_list(m) -> list[str]:
    if isinstance(m, str):
        m = [x for x in re.split(r";\s*", m)]
    return [str(x).strip() for x in (m or []) if str(x).strip()]


def parse_date(s) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(s or "").strip())
    except ValueError:
        return None


def neutralise(v) -> str:
    """Spreadsheet-safety: a cell starting with = + - @ (or tab/CR) gets a leading single quote so it is not
    evaluated as a formula. Readers in this folder strip it again (unneutralise)."""
    v = "" if v is None else str(v)
    lead = ("=", "+", "-", "@", "\t", "\r")
    return "'" + v if v[:1] in lead or (v[:1] == "'" and v[1:2] in lead + ("'",)) else v


def screenshot_problem(p: str, base: str) -> str:
    """'' if p is a non-empty PNG inside the pack dir or the repo .tmp/; else the reason."""
    if not p:
        return "missing"
    try:
        rp = Path(p).resolve()
    except (OSError, RuntimeError):
        return "unresolvable"
    roots = (Path(base).resolve(), (ROOT / ".tmp").resolve())
    if not any(rp.is_relative_to(b) for b in roots):
        return "outside pack dir and repo .tmp/"
    if not rp.is_file():
        return "missing"
    try:
        if rp.stat().st_size == 0:
            return "empty file"
        with open(rp, "rb") as fh:
            if fh.read(8) != PNG_MAGIC:
                return "not a PNG"
    except OSError as exc:
        return f"unreadable ({exc.__class__.__name__})"
    return ""


def reject_reasons(r: dict, start: dt.date, end: dt.date, base: str) -> list[str]:
    """Every failed exit criterion, with the offending value as evidence. Empty list = QUALIFIED."""
    why = []
    if r.get("finder_status") != "PASS":
        why.append(f"finder_status={r.get('finder_status')!r}")
    if r.get("verifier_status") != "PASS":
        why.append(f"verifier_status={r.get('verifier_status')!r}")
    if str(r.get("visual_verdict") or "").upper() not in OK_VERDICTS:
        why.append(f"visual_verdict={r.get('visual_verdict')!r}")
    if not URL_OK.match(str(r.get("trigger_url") or "").strip()):
        why.append(f"trigger_url invalid or empty: {r.get('trigger_url')!r}")
    if not str(r.get("trigger_quote") or "").strip():
        why.append("trigger_quote empty")
    d = parse_date(r.get("trigger_date"))
    if d is None:
        why.append(f"trigger_date unparseable: {r.get('trigger_date')!r}")
    elif not start <= d <= end:
        why.append(f"trigger_date {d} outside window {start}..{end}")
    if not markers_list(r.get("markers")):
        why.append("markers empty")
    for k in ("desk_png", "mob_png"):
        p = str(r.get(k) or "")
        prob = screenshot_problem(p, base)
        if prob:
            why.append(f"{k} {prob}: {p!r}")
    return why


def load_rows(base: str) -> list[dict]:
    rows = []
    for f in sorted(glob.glob(os.path.join(base, "rows", "*.json"))):
        try:
            with open(f, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            sys.exit(f"bad row file {f}: {exc}")
        if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
            sys.exit(f"bad row file {f}: expected a JSON list of objects")
        rows += data
    return rows


def copy_images(r: dict, base: str) -> None:
    s = slug(r.get("company"))
    for k in ("desk_png", "mob_png"):
        p = str(r.get(k) or "")
        if p and not screenshot_problem(p, base):
            name = f"{s}__{k.split('_')[0]}__{os.path.basename(p)}"
            shutil.copyfile(p, os.path.join(base, "img", name))
            r[k + "_rel"] = "img/" + name


def write_csv(rows: list[dict], base: str) -> None:
    with open(os.path.join(base, "pack.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(COLS)
        for r in rows:
            w.writerow(
                [
                    neutralise(
                        "; ".join(markers_list(r.get("markers")))
                        if c == "markers"
                        else r.get(c, "")
                    )
                    for c in COLS
                ]
            )


def write_html(rows: list[dict], base: str, start, end) -> None:
    e = lambda s: html.escape(str(s if s is not None else ""))  # noqa: E731
    u = lambda s: e(s) if URL_OK.match(str(s or "").strip()) else "#"
    n_ok = sum(r["qualified"] for r in rows)
    out = [
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Prospect evidence pack</title>",
        "<style>body{font:15px/1.5 system-ui;margin:24px;max-width:1200px}.card{border:1px solid #ccc;border-radius:8px;padding:16px;margin:16px 0}.no{opacity:.55}"
        ".shots{display:flex;gap:12px;align-items:flex-start;flex-wrap:wrap}.shots img{border:1px solid #999;max-width:100%}.d{width:560px}.m{width:180px}code{background:#f3f3f3;padding:1px 4px}"
        ".tag{display:inline-block;padding:2px 8px;border-radius:4px;font-weight:600}.ok{background:#d7f5dd}.bad{background:#f8d7d7}</style>",
        f"<h1>Prospect evidence pack</h1><p>{n_ok} qualified of {len(rows)} checked. Qualified = finder PASS + independent verifier PASS"
        f" + screenshot DATED/MIXED + dated source inside {e(start)}..{e(end)} + markers + both screenshots.</p>",
    ]
    for r in rows:
        ok = r["qualified"]
        out.append(
            f"<div class='card {'' if ok else 'no'}'><h2>{e(r.get('company'))} <span class='tag {'ok' if ok else 'bad'}'>{'QUALIFIED' if ok else 'REJECTED'}</span></h2>"
        )
        if not ok:
            out.append(f"<p><b>Reject reason:</b> {e(r.get('reject_reason'))}</p>")
        out.append(
            f"<p><a href='{u(r.get('url'))}'>{e(r.get('url'))}</a> · {e(r.get('vertical'))} · {e(r.get('hq'))} · size {e(r.get('size'))} ({e(r.get('size_source'))}) · evidence score {e(r.get('jev_score'))}/4</p>"
        )
        out.append(
            f"<p><b>Trigger ({e(r.get('trigger_date'))}):</b> “{e(r.get('trigger_quote'))}” <a href='{u(r.get('trigger_url'))}'>source</a></p>"
        )
        out.append(
            "<p><b>Page-source markers:</b> "
            + " ".join(f"<code>{e(m)}</code>" for m in markers_list(r.get("markers")))
            + "</p>"
        )
        out.append(
            f"<p><b>Screenshot verdict:</b> {e(r.get('visual_verdict'))}: {e(r.get('visual_notes'))}</p>"
        )
        out.append(
            f"<p><b>Independent verifier:</b> {e(r.get('verifier_status'))}: {e(r.get('verifier_notes'))}</p>"
        )
        imgs = "".join(
            f"<img class='{c}' src='{e(r.get(k))}'>"
            for k, c in (("desk_png_rel", "d"), ("mob_png_rel", "m"))
            if r.get(k)
        )
        out.append(f"<div class='shots'>{imgs}</div></div>")
    with open(os.path.join(base, "pack.html"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(out))


def score(r) -> float:
    try:
        return float(r.get("jev_score") or 0)
    except (TypeError, ValueError):
        return 0.0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Build a fail-closed two-check prospect evidence pack."
    )
    ap.add_argument("--dir", required=True)
    ap.add_argument(
        "--window-start",
        required=True,
        help="trigger window start YYYY-MM-DD (inclusive)",
    )
    ap.add_argument(
        "--window-end", required=True, help="trigger window end YYYY-MM-DD (inclusive)"
    )
    a = ap.parse_args(argv)
    start, end = parse_date(a.window_start), parse_date(a.window_end)
    if not start or not end or start > end:
        sys.exit(
            f"bad window: {a.window_start!r}..{a.window_end!r} (need YYYY-MM-DD, start <= end)"
        )
    base = os.path.abspath(a.dir)
    if not os.path.isdir(os.path.join(base, "rows")):
        sys.exit(f"no rows/ folder under {base}")
    os.makedirs(os.path.join(base, "img"), exist_ok=True)
    rows = load_rows(base)
    for r in rows:
        why = reject_reasons(r, start, end, base)
        r["qualified"] = not why
        r["reject_reason"] = "; ".join(why)
        copy_images(r, base)
    rows.sort(
        key=lambda r: (not r["qualified"], -score(r), str(r.get("company") or ""))
    )
    write_csv(rows, base)
    write_html(rows, base, start, end)
    print(f"rows={len(rows)} qualified={sum(r['qualified'] for r in rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
