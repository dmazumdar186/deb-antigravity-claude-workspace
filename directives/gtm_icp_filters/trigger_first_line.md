# Trigger First Line (template-only, source-validated)

## Goal

Produce the `{{first_line}}` merge field for each QUALIFIED evidence-pack row without free LLM text. Every line names a
third party, a dated event and sometimes a site fact, so one wrong line is a false claim sent under someone else's name.
That is why the line is built only from the row's own fields, and a validator proves every date, name and product token
traces back to the row. Born 2026-11-25 (referral-partner outbound program, panel audit finding).

**Output contract:** `first_lines.csv` (company, url, trigger_date, trigger_url, template_id, first_line) and
`first_lines_rejects.csv` (same columns + reject_reason). No uploads and no sends.

## Inputs

- `pack.csv` from `prospect_evidence_pack.py` (needs qualified, company, trigger_date, trigger_quote, trigger_url, markers).

## Tools/Scripts

`execution/gtm_icp_filters/trigger_first_line.py` (stdlib only, no LLM).

## Steps

1. Build the pack and confirm the QUALIFIED rows.
2. `python3 execution/gtm_icp_filters/trigger_first_line.py --in .tmp/<client>/pack/pack.csv`.
3. Write a line by hand for each QUALIFIED reject, then re-check it with `--validate-only`.
4. The operator reads every line, then sends it through `/redteam`.

### Templates and rules

Templates (fixed; any change goes through `/redteam` once, not per line):
- `fda_510k` (trigger_url on accessdata.fda.gov): `Saw {company} received FDA 510(k) clearance for {quote} on {Month D, YYYY}.`
- `dated_news` (anything else): `Saw the {Month D, YYYY} news from {company}: "{quote}".`
- An optional suffix is added only when a marker looks like a copyright year (`© 2019`, `Copyright 2018-2020`):
  ` Your site footer still shows "{marker}".` Other markers (CMS versions, viewport) are never prospect-facing.

`{company}` is the row's company with trailing legal suffixes stripped. An all-caps name is title-cased.

Build rejects: the row is not QUALIFIED; the company, quote or date is empty; the date is not ISO; the quote is over 90 chars; the quote contains
`; { } < > "`, a URL or `www.` (multi-item device lists and merge-tag injection).

Validator (`validate(line, row)`; also `--validate-only` to re-check a hand-edited `first_line` column). Contiguous spans,
not a token bag (2026-11-25 review: a bag let invented product names built from source words, and digits from
`jQuery 1.7`, pass):
- the whitespace-normalised trigger_quote and `Month D, YYYY` of trigger_date must each appear verbatim (ISO is not
  accepted); the company display name must appear; a footer marker may appear only as an exact `"© YYYY"` copyright
  marker from `markers`;
- after those spans are cut out, every remaining token must be a fixed template word. Any other word, month or number
  is rejected, so numbers come only from trigger_date / company / quote (plus `510` from the template);
- no braces or newlines;
- `--validate-only` also rejects any row that is not QUALIFIED (the same check as build), so a hand line on a
  `qualified=False` row never reaches `first_lines.csv`.
- Input cells written spreadsheet-safe by the pack (leading `'` before `= + - @`) are restored before use.

## Outputs

Stdout `rows= lines= rejected= qualified_rejected=`. Exit 1 if any QUALIFIED row was rejected, which is a missed
deliverable and so fails loud. Unqualified rows go to the rejects file with exit 0. Re-runs are byte-identical.

## Edge Cases

- 2026-11-25 dry check on 95 live 510(k) rows: 79 lines built, 16 rejected (10 quotes over 90 chars, 6 with `;` lists or quotes).
  Rejected rows get a hand-written line, which then goes through `--validate-only`.
- The operator still reads every line before upload (about 1 hour per 60 companies). The validator catches fabricated tokens,
  not tone.
