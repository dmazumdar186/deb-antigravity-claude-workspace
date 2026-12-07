# ProdCraft Invoice Render

## Goal

Turn one invoice JSON into a client-ready ProdCraft invoice (self-contained HTML + one-page A4 PDF). The layout follows the 2026-07-22 reference invoice: dark header band with logo and invoice number, then Billed to / From / Dates, a Description | Amount table, the totals block, Total due, and a footer pinned to the bottom of the page. Every total is computed in code with `Decimal`. Nobody types a total by hand.

## Inputs

- Invoice JSON (`--in path.json`), or `--sample` for the built-in fictional sample:
  - `client`: `name` (required), `contact`, `email`, `address` (list of lines), `reg` (optional company registration number, printed as "Reg. No. …"; e.g. GreenJobs `615983`)
  - `number` (required), `issue_date` (YYYY-MM-DD, required), `due_date` (optional, cannot be before issue)
  - `currency`: ISO 4217 code (USD, EUR, GBP, INR, CAD, AUD, SGD, AED and CHF get symbols; any other code is printed before the amount)
  - `items`: list of `{description, detail?, qty (default 1, > 0), unit_price}`; pass numbers as strings to keep them exact
  - `tax_rate` (percent, default 0), `tax_label` (default "Tax"), `processing_fee_rate` (percent, default 0), `processing_fee_label`
  - `notes` (optional), `payment` (optional list of lines, e.g. bank details), `page_size` (`A4` default or `LETTER`)
  - `issuer` (optional override; defaults to ProdCraft · Debanjan Mazumdar · debanjan@prodcraft.fyi, with an optional `address` list)

## Tools/Scripts

- `execution/finance/invoice_render.py`: validates the input, computes totals, fills the template, then prints the PDF.
- `execution/finance/invoice_template.html`: the template, with the ProdCraft logo embedded as base64 (cropped 200 px copy of `execution/gtm_client_workflows/proposal_system/assets/prodcraft-logo.png`).
- `execution/gtm_client_workflows/prodcraft_samples/render_pdf.js`: Node Playwright Chromium print, which also detects overflow. This path is used when Python Playwright is missing (the cloud default).

## Outputs

- `<out>.html` and `<out>.pdf`, plus `<out>.png` (page 1, 144 dpi) with `--png`. The default stem is `.tmp/invoice_<number>`, or `.tmp/invoice_sample` with `--sample`.
- One JSON summary line on stdout: number, lines, subtotal, total, currency, pages, flowed.

## Steps

1. Write the invoice JSON (client values only; the issuer block is fixed).
2. `python3 execution/finance/invoice_render.py --in invoice.json --png`
3. Check the summary: `pages` should be 1 (10 lines or fewer), and the `total` should match what was agreed with the client.
4. Have a worker look at the PNG (images stay out of the main context), then send the PDF through the normal outward gate (`/redteam`). This script sends nothing.

## Rules (contract)

- No company-registration or tax-ID lines (SIRET, SIREN, RCS, APE/NAF, VAT/TVA numbers, "TVA non applicable"). The operator removed them on 2026-11-26.
- Line amount = qty × unit price, rounded half-up to cents. Subtotal = sum of line amounts. Fee and tax are percentages of the subtotal, each rounded half-up. Total = subtotal + fee + tax.
- Unit prices are shown at their own precision (e.g. `€0.335`). Line amounts and totals are shown at 2 dp.
- Offline only. No network calls, no sending. Re-running the same input rewrites the same files.

## Edge Cases

- Invalid input (missing client name, number or items; bad date; qty ≤ 0; rate outside 0–100; negative total) exits 1 with a message and writes nothing.
- More than 5 line items switches to a compact row style, so up to 10 lines fit one A4 page. If the content still overflows, the page is re-rendered in flow mode and continues onto a second page (`"flowed": true`) rather than being clipped.
- Negative unit prices are allowed for discount lines, but the total must stay ≥ 0.
- Client text is HTML-escaped, so `<`, `&` and similar characters print literally.
- Inter is substituted for Helvetica in the Linux container and embeds as Type 3. Text stays extractable, and `pdftoppm` prints harmless "Bad bounding box" warnings. On Windows or Mac the stack uses Helvetica Neue or Arial.

## Changelog

- 2026-11-26: created from the 2026-07-22 reference invoice (another issuer's). Issuer replaced with ProdCraft, logo added, all client values turned into fields.
