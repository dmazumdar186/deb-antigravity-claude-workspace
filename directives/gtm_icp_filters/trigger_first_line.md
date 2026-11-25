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

Validator (`validate(line, row)`; also `--validate-only` to re-check a hand-edited `first_line` column):
- every token not in the template's fixed words must appear in company / trigger_quote / markers / the trigger_date's
  month, day and year;
- every number must come from those fields (only `510` from the template is exempt);
- every month name must equal the trigger_date month (unless it is part of the quote);
- the trigger_date must be rendered, and the company name must appear; no braces or newlines.

## Outputs

Stdout `rows= lines= rejected= qualified_rejected=`. Exit 1 if any QUALIFIED row was rejected, which is a missed
deliverable and so fails loud. Unqualified rows go to the rejects file with exit 0. Re-runs are byte-identical.

## Edge Cases

- 2026-11-25 dry check on 95 live 510(k) rows: 79 lines built, 16 rejected (10 quotes over 90 chars, 6 with `;` lists or quotes).
  Rejected rows get a hand-written line, which then goes through `--validate-only`.
- The operator still reads every line before upload (about 1 hour per 60 companies). The validator catches fabricated tokens,
  not tone.
