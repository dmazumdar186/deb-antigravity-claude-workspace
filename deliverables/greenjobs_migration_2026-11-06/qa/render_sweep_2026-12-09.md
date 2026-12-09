# GreenJobs render corpus sweep, 2026-12-09

Scope: every stored job (73,235 rows from production D1, read-only SELECT export, since deleted) rendered on its own edition and on the other edition: 146,470 renders through toJob, salaryLabel, currencyNote, annualMid, displayLocation, location chip, posted/closing dates, title, employer fallback, logoFor, apply mode, jobPage JSON-LD, sticky salary bar, board card, list row and slim row. Live = isLive(row, 2026-12-09): 243 jobs (ie 117, uk 126); closed 72,992. Counts are distinct job ids per class.

Not found anywhere: renderer exceptions, NaN / undefined / null / "[object", JSON-LD parse errors, future posted dates, empty or duplicated location chips on live jobs, min > max as rendered.

Script: `tests/greenjobs_redesign/platform/render_corpus_sweep.test.mjs` (skips unless `RENDER_CORPUS` points at an export directory).

## Findings (live count first)

| Class | Live | Closed | Example ids | Rendered example | Cause |
|---|---:|---:|---|---|---|
| sticky_not_disclosed_words: Sticky bar says "Salary not disclosed" while the Salary row shows a words-only salary text ("Negotiable") | 71 | 19366 | ie:strat:11490816, ie:strat:11490818, ie:strat:11491402 | own ie: sticky "Salary not disclosed" vs Salary row "Comphensive benefits package and excellent flexible working options" | platform_worker/src/render/pages.js:190 |
| sticky_not_disclosed_but_text: Sticky bar says "Salary not disclosed" while the Salary row shows a salary text WITH figures | 12 | 5406 | ie:gj:1e456010-7896-4999-8661-9a516219479f, ie:gj:61f7a8a0-f176-4456-9cdb-1f10f2376c69, ie:strat:11493300 | own ie: sticky "Salary not disclosed" vs Salary row "55000€ - 75000€" | platform_worker/src/render/pages.js:190 |
| jsonld_validthrough_missing: Live job with no JSON-LD validThrough | 2 | 0 | ie:gj:e6c34b9e-b93a-4738-bd71-925b29e739c7, uk:gj:e6c34b9e-b93a-4738-bd71-925b29e739c7 | own ie: no closing date | data |
| salary_period_implausible: Amount implausible for its period (annualised < 5,000 or > 400,000) | 1 | 3023 | ie:strat:11509962, ie:strat:1000973, ie:strat:1000980 | own ie: €80–100k (period year) | data |
| about_off_10pct: "about" equivalent off > 10% from the exact conversion at FX_GBP_EUR | 1 | 638 | ie:strat:11509962, ie:strat:1000973, ie:strat:1000980 | cross uk: €80–100k (advertised in euros, about £100–85.5k) | platform_worker/src/render/lib.js:108 |
| salary_mixed_magnitude: Stored min and max on different scales (max / min > 20, e.g. 33 and 42000 -> "£33–42k") | 1 | 88 | ie:strat:11509962, ie:strat:1061744, ie:strat:11379194 | own ie: €80–100k | platform_worker/src/render/lib.js:103 |
| sal_text_markup: Raw HTML entities or tags in the salary text | 0 | 2806 | ie:strat:1018118, ie:strat:10215035, ie:strat:10247958 | own ie: &#163;Excellent salary to attract the best plus bonus (up to 20%) and pension | data |
| sal_text_currency_conflict: Salary text names a different currency symbol than the stored currency | 0 | 148 | ie:strat:1000973, ie:strat:1002925, ie:strat:1003481 | own ie: €100 vs text symbols $ | data |
| salary_raw_out_of_range: Stored sal_min / sal_max outside 1..400000 (0, negative, huge) | 0 | 71 | ie:strat:1029474, ie:strat:1119276, ie:strat:1439911 | own ie: €4472k–5110.8k | data |
| salary_zero_shown: A 0 amount is shown (£0 / €0 / 0k) | 0 | 51 | ie:strat:2106831, ie:strat:2936477, ie:strat:3019051 | own ie: £18–19k (advertised in sterling, about €0–22.2k) | platform_worker/src/render/lib.js:108 |
| card_bad: Board card / list row / slim row: NaN, undefined, [object, a 0 amount or empty posted "ago" | 0 | 51 | ie:strat:2106831, ie:strat:2936477, ie:strat:3019051 | own ie: card: "€0" | data |
| summary_markup: Raw HTML entities or tags in the summary (meta description, card, RSS) | 0 | 44 | ie:strat:1500558, ie:strat:2822744, ie:strat:3003276 | own ie: [summary redacted; matches <b>] | data |
| meta_chip_duplicate: Two chips with the same text in the job meta row | 0 | 35 | ie:strat:1095684, ie:strat:1109226, ie:strat:1287824 | own ie: closed \| country \| permanent \| remote \| €70k–90k \| remote | platform_worker/src/render/pages.js:166 |
| jsonld_missing_required: JSON-LD missing title / datePosted / hiringOrganization.name / jobLocation locality / description | 0 | 2 | ie:strat:5998864, uk:strat:1466457 | own ie: missing datePosted | data |
| posted_missing: No posted date (no "Posted" line, no JSON-LD datePosted) | 0 | 1 | ie:strat:5998864 | own ie: posted_at NULL | platform_worker/src/routes/board.js:98 |
| closing_before_posted: Closing date before posted date | 0 | 1 | uk:strat:587601 | own uk: posted 2011-09-15, closes 2011-09-13 | data |
| employer_fallback: Employer missing: "Confidential employer" shown | 0 | 1 | ie:strat:5998864 | own ie: Confidential employer | platform_worker/src/routes/board.js:94 |

## Root causes

1. **platform_worker/src/render/lib.js:108-109 (cross-edition "about" amounts).** `rnd(fxConvert(lo, cur, edCur), -2)` rounds every converted amount to the nearest 100. For hourly or daily rates, or a stored min on the wrong scale, this gives "about £0" / "about €0" or an equivalent more than 10% off (for example ie:strat:11509962, live, on uk: "€80–100k (advertised in euros, about £100–85.5k)"; ie:strat:2936477 "about €0–22.2k"). This is the same bug class as the client's "€20–25/hr ... about £0/hr". No live job currently shows a 0, but every new hourly or daily job posted in the other currency will.
2. **platform_worker/src/render/pages.js:190 (sticky bar).** It renders `sal || 'Salary not disclosed'` and ignores `sal_text`, while the Salary row (pages.js:177) shows it. So 83 live jobs say "Salary not disclosed" in the sticky bar while their page shows "Negotiable", "Competitive" or even "55000€ - 75000€".
3. **platform_worker/src/render/lib.js:103 plus data (mixed scale).** A stored min of 80 with a max of 100000 renders "€80–100k". This also drives the implausible-period and about-off flags for the same job.
4. **platform_worker/src/routes/board.js:96 (sal_text only trimmed).** Imported entities such as "&#163;" reach the page literally: 2,806 closed jobs, 0 live.
5. **Data only:** 2 live jobs (same gj id on both sites) have no closing date, so there is no JSON-LD validThrough (lib.js:490 sets it only when closing exists). The remaining classes are closed legacy rows only.
