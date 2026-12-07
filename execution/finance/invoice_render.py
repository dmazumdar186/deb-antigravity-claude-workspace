"""
invoice_render.py
description: Render a ProdCraft client invoice from JSON to self-contained HTML, then PDF
  (Playwright Chromium, offline), optionally a PNG of page 1. Totals are computed with Decimal.
inputs: --in invoice.json | --sample ; --out <path stem or .pdf> ; --png ; --html-only
outputs: <out>.html, <out>.pdf (and <out>.png with --png); one JSON summary line on stdout
directive: directives/finance/invoice_render.md

Offline only: no network calls. Sends nothing. Re-running with the same input rewrites the same
files (idempotent). PDF engine: Python Playwright if importable, else Node Playwright via
execution/gtm_client_workflows/prodcraft_samples/render_pdf.js (the cloud default).
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import subprocess
import sys
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TEMPLATE = HERE / "invoice_template.html"
NODE_RENDER = ROOT / "execution/gtm_client_workflows/prodcraft_samples/render_pdf.js"

ISSUER = {
    "name": "ProdCraft",
    "contact": "Debanjan Mazumdar",
    "email": "debanjan@prodcraft.fyi",
    "address": [],  # optional; set per invoice via "issuer": {"address": [...]}
}
CURRENCY_SYMBOLS = {
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "INR": "₹",
    "CAD": "CA$",
    "AUD": "A$",
    "SGD": "S$",
    "AED": "AED ",
    "CHF": "CHF ",
}
PAGE_SIZES = {"A4": ("210mm", "297mm"), "LETTER": ("8.5in", "11in")}
CENT = Decimal("0.01")
COMPACT_AFTER = 5  # more line items than this: tighter row spacing so <=10 lines fit one page

SAMPLE = {
    "client": {
        "name": "Velloran Events",
        "contact": "Mara Quinn, Operations Director",
        "email": "accounts@velloran.example",
        "address": ["14 Harbour Row", "Lisbon 1100-001, Portugal"],
    },
    "number": "PC-2026-11-001",
    "issue_date": "2026-11-26",
    "due_date": "2026-12-10",
    "currency": "USD",
    "items": [
        {
            "description": "Proposal Engine setup",
            "detail": "Templates, pricing logic and brand kit",
            "qty": 1,
            "unit_price": "1200.00",
        },
        {
            "description": "Client proposals",
            "detail": "Nov 1 – Nov 30, 2026",
            "qty": 6,
            "unit_price": "150.00",
        },
        {
            "description": "Revision rounds",
            "detail": "Beyond two included rounds",
            "qty": "2.5",
            "unit_price": "40.00",
        },
    ],
    "processing_fee_rate": 3,
    "tax_rate": 0,
    "notes": "Thank you for your business. Please quote the invoice number with your payment.",
    "payment": ["Bank transfer or card", "Details sent with this invoice"],
}


class InvoiceError(ValueError):
    pass


def dec(value, field: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise InvoiceError(f"{field}: expected a number, got {value!r}")
    try:
        d = Decimal(str(value).strip().replace(",", ""))
    except InvalidOperation:
        raise InvoiceError(f"{field}: not a number: {value!r}") from None
    if not d.is_finite():
        raise InvoiceError(f"{field}: not finite: {value!r}")
    return d


def money(amount: Decimal, currency: str, exact: bool = False) -> str:
    """Format money at 2dp; exact=True keeps extra decimals (unit prices like 0.335)."""
    sign = "-" if amount < 0 else ""
    places = max(2, -amount.normalize().as_tuple().exponent) if exact else 2
    body = f"{abs(amount).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP):,.{places}f}"
    sym = CURRENCY_SYMBOLS.get(currency, f"{currency} ")
    return f"{sign}{sym}{body}"


def fmt_qty(q: Decimal) -> str:
    q = q.normalize()
    return f"{q:f}" if q != q.to_integral() else f"{int(q):,}"


def fmt_date(s: str, field: str) -> str:
    try:
        d = dt.date.fromisoformat(str(s))
    except ValueError:
        raise InvoiceError(f"{field}: use YYYY-MM-DD, got {s!r}") from None
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def pct_label(rate: Decimal) -> str:
    return f"{rate.normalize():f}%"


def compute(inv: dict) -> dict:
    """Validate input and return the fully computed invoice (all money as Decimal, 2dp)."""
    if not isinstance(inv, dict):
        raise InvoiceError("top level must be a JSON object")
    client = inv.get("client") or {}
    if not str(client.get("name", "")).strip():
        raise InvoiceError("client.name is required")
    number = str(inv.get("number", "")).strip()
    if not number:
        raise InvoiceError("number is required")
    currency = str(inv.get("currency", "")).strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise InvoiceError(
            f"currency: ISO 4217 code required, got {inv.get('currency')!r}"
        )
    items = inv.get("items")
    if not isinstance(items, list) or not items:
        raise InvoiceError("items: at least one line item is required")
    issue = fmt_date(inv.get("issue_date", ""), "issue_date")
    due = fmt_date(inv["due_date"], "due_date") if inv.get("due_date") else None
    if due and dt.date.fromisoformat(inv["due_date"]) < dt.date.fromisoformat(
        inv["issue_date"]
    ):
        raise InvoiceError("due_date is before issue_date")

    lines, subtotal = [], Decimal("0")
    for i, it in enumerate(items, 1):
        desc = str((it or {}).get("description", "")).strip()
        if not desc:
            raise InvoiceError(f"items[{i}].description is required")
        qty = dec(it.get("qty", 1), f"items[{i}].qty")
        if qty <= 0:
            raise InvoiceError(f"items[{i}].qty must be > 0")
        unit = dec(it.get("unit_price"), f"items[{i}].unit_price")
        amount = (qty * unit).quantize(CENT, ROUND_HALF_UP)
        subtotal += amount
        lines.append(
            {
                "description": desc,
                "detail": str(it.get("detail", "") or "").strip(),
                "qty": qty,
                "unit_price": unit,
                "amount": amount,
            }
        )

    adjustments = []
    for key, label in (
        ("processing_fee_rate", inv.get("processing_fee_label", "Processing fee")),
        ("tax_rate", inv.get("tax_label", "Tax")),
    ):
        rate = dec(inv.get(key, 0) or 0, key)
        if rate < 0 or rate > 100:
            raise InvoiceError(f"{key} must be between 0 and 100")
        if rate:
            adjustments.append(
                {
                    "label": f"{label} ({pct_label(rate)})",
                    "amount": (subtotal * rate / 100).quantize(CENT, ROUND_HALF_UP),
                }
            )
    total = subtotal + sum((a["amount"] for a in adjustments), Decimal("0"))
    if total < 0:
        raise InvoiceError("total is negative")
    return {
        "client": client,
        "issuer": {**ISSUER, **(inv.get("issuer") or {})},
        "number": number,
        "currency": currency,
        "issue": issue,
        "due": due,
        "lines": lines,
        "subtotal": subtotal,
        "adjustments": adjustments,
        "total": total,
        "notes": str(inv.get("notes", "") or "").strip(),
        "payment": inv.get("payment") or [],
        "page_size": str(inv.get("page_size", "A4")).upper(),
    }


def e(s) -> str:
    return html.escape(str(s), quote=True)


def party_html(p: dict) -> str:
    out = [f'<div class="name">{e(p["name"])}</div>']
    if p.get("contact"):
        out.append(f'<div class="line">{e(p["contact"])}</div>')
    for a in p.get("address") or []:
        out.append(f'<div class="line">{e(a)}</div>')
    if p.get("reg"):
        out.append(f'<div class="line">Reg. No. {e(p["reg"])}</div>')
    if p.get("email"):
        out.append(f'<div class="soft">{e(p["email"])}</div>')
    return "\n        ".join(out)


def render_html(c: dict) -> str:
    cur = c["currency"]
    rows = []
    for ln in c["lines"]:
        bits = [ln["detail"]] if ln["detail"] else []
        if ln["qty"] != 1:
            bits.append(f'{fmt_qty(ln["qty"])} × {money(ln["unit_price"], cur, exact=True)}')
        sub = f'<div class="sub">{e(" · ".join(bits))}</div>' if bits else ""
        rows.append(
            f'<tr><td><div class="desc">{e(ln["description"])}</div>{sub}</td>'
            f'<td class="amt">{e(money(ln["amount"], cur))}</td></tr>'
        )
    totals = [("Subtotal", c["subtotal"])] + [
        (a["label"], a["amount"]) for a in c["adjustments"]
    ]
    totals_html = "\n      ".join(
        f'<tr{" class=\"last\"" if i == len(totals) - 1 else ""}><td class="k">{e(k)}</td>'
        f'<td class="v">{e(money(v, cur))}</td></tr>'
        for i, (k, v) in enumerate(totals)
    )
    dates = [f'<div><span class="k">Issued</span> {e(c["issue"])}</div>']
    if c["due"]:
        dates.append(f'<div><span class="k">Due</span> {e(c["due"])}</div>')
    extra = []
    if c["payment"]:
        pay = c["payment"] if isinstance(c["payment"], list) else [c["payment"]]
        extra.append(
            f'<div><div class="label">Payment</div><div class="body">{e(chr(10).join(map(str, pay)))}</div></div>'
        )
    if c["notes"]:
        extra.append(
            f'<div><div class="label">Notes</div><div class="body">{e(c["notes"])}</div></div>'
        )
    w, h = PAGE_SIZES.get(c["page_size"], PAGE_SIZES["A4"])
    fields = {
        "page_size": (
            "A4"
            if c["page_size"] not in PAGE_SIZES
            else ("letter" if c["page_size"] == "LETTER" else "A4")
        ),
        "page_w": w,
        "page_h": h,
        "flow_class": " compact" if len(c["lines"]) > COMPACT_AFTER else "",
        "number": e(c["number"]),
        "client_name": e(c["client"]["name"]),
        "issuer_name": e(c["issuer"]["name"]),
        "client_html": party_html(c["client"]),
        "issuer_html": party_html(c["issuer"]),
        "dates_html": "\n        ".join(dates),
        "rows_html": "\n        ".join(rows),
        "totals_html": totals_html,
        "total": e(money(c["total"], cur)),
        "extra_html": (
            f'<section class="extra">{"".join(extra)}</section>' if extra else ""
        ),
    }
    out = TEMPLATE.read_text(encoding="utf-8")
    for k, v in fields.items():
        out = out.replace("{{" + k + "}}", v)
    left = re.findall(r"\{\{(\w+)\}\}", out)
    if left:
        raise InvoiceError(f"template placeholders left unfilled: {sorted(set(left))}")
    return out


def to_pdf(html_path: Path, pdf_path: Path) -> dict:
    """Print HTML to PDF. Returns {pages, overflow}. Raises on engine failure (fail loud)."""
    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        r = subprocess.run(
            ["node", str(NODE_RENDER), str(html_path), str(pdf_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        if r.returncode not in (0, 2):
            raise RuntimeError(f"node render failed: {r.stderr[-600:]}")
        return json.loads(r.stdout.strip().splitlines()[-1])
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.goto(html_path.resolve().as_uri(), wait_until="load")
        pg.emulate_media(media="print")
        over = pg.evaluate(
            "() => { const c = document.querySelector('.content');"
            " return c.scrollHeight > c.clientHeight + 1 ? [{page: 1, kind: 'vertical'}] : []; }"
        )
        pg.pdf(path=str(pdf_path), prefer_css_page_size=True, print_background=True)
        b.close()
    return {"pages": 1, "overflow": over}


def pdf_pages(pdf: Path) -> int | None:
    try:
        out = subprocess.run(
            ["pdfinfo", str(pdf)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30
        ).stdout
        m = re.search(r"^Pages:\s+(\d+)", out, re.M)
        return int(m.group(1)) if m else None
    except (OSError, subprocess.SubprocessError):
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[2])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--in", dest="inp", help="invoice JSON file")
    src.add_argument("--sample", action="store_true", help="render the built-in sample")
    ap.add_argument(
        "--out",
        help="output path stem (default .tmp/invoice_<number> or .tmp/invoice_sample)",
    )
    ap.add_argument(
        "--png", action="store_true", help="also write a PNG of page 1 (needs pdftoppm)"
    )
    ap.add_argument("--html-only", action="store_true", help="skip PDF")
    a = ap.parse_args(argv)

    try:
        data = (
            SAMPLE if a.sample else json.loads(Path(a.inp).read_text(encoding="utf-8"))
        )
        calc = compute(data)
    except (InvoiceError, OSError, json.JSONDecodeError) as ex:
        print(f"invoice_render: invalid input: {ex}", file=sys.stderr)
        return 1
    default = (
        "invoice_sample"
        if a.sample
        else "invoice_" + re.sub(r"[^A-Za-z0-9._-]+", "_", calc["number"])
    )
    stem = Path(a.out) if a.out else ROOT / ".tmp" / default
    if stem.suffix.lower() in (".pdf", ".html", ".png"):
        stem = stem.with_suffix("")
    stem.parent.mkdir(parents=True, exist_ok=True)
    html_path, pdf_path = stem.with_suffix(".html"), stem.with_suffix(".pdf")

    doc = render_html(calc)
    html_path.write_text(doc, encoding="utf-8")
    summary = {
        "html": str(html_path),
        "number": calc["number"],
        "lines": len(calc["lines"]),
        "subtotal": str(calc["subtotal"]),
        "total": str(calc["total"]),
        "currency": calc["currency"],
    }
    if not a.html_only:
        rep = to_pdf(html_path, pdf_path)
        if rep.get(
            "overflow"
        ):  # too long for one fixed page: let the document flow onto more pages
            html_path.write_text(
                doc.replace('<div class="page', '<div class="page flow', 1),
                encoding="utf-8",
            )
            to_pdf(html_path, pdf_path)
        summary.update(
            pdf=str(pdf_path),
            pages=pdf_pages(pdf_path),
            flowed=bool(rep.get("overflow")),
        )
        if a.png:
            subprocess.run(
                [
                    "pdftoppm",
                    "-png",
                    "-r",
                    "144",
                    "-f",
                    "1",
                    "-l",
                    "1",
                    "-singlefile",
                    str(pdf_path),
                    str(stem),
                ],
                check=True,
                timeout=60,
            )
            summary["png"] = str(stem.with_suffix(".png"))
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
