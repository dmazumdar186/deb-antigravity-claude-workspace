# FDA 510(k) Trigger Feed

## Goal

Generate dated, primary-source trigger candidates for medtech prospects in a repeatable way. Born 2026-11-25 for a
referral-partner outbound program: before this, a finder worker briefed by hand produced triggers, and no script could
generate candidates. One deterministic pull from openFDA (free, no key, structured, dated) gives a candidate row per
US company that received a 510(k) clearance in the window. The rows are already in the evidence-pack schema.

**Output contract:** one CSV per window. Each row is a candidate company with `trigger_url`, `trigger_date` and
`trigger_quote` filled in. Nothing is QUALIFIED here: `finder_status` and `verifier_status` stay blank, and the row still goes
through `directives/gtm_icp_filters/prospect_evidence_pack.md` (markers, screenshots, blind verifier).

## Inputs

- Window: `--start YYYY-MM-DD [--end YYYY-MM-DD]` or `--days N` (ends `--end` or today). Uses the FDA decision date.
- Optional `--state CA,MA` (US state codes). Every query is `country_code:US`.
- Optional `--join <csv>`: a contacts or company list. Recognised columns are a name column (`company`, `company_name`,
  `organization`, `account_name`, ...) and/or a domain column (`domain`, `website`, `url`, `email`). Header case and
  spaces are ignored.
- No env vars and no spend. The API is `https://api.fda.gov/device/510k.json`, read-only GET, rate limit 240/min without a key.

## Tools/Scripts

`execution/lead_sourcing/fda_trigger_feed.py` (stdlib only).

## Steps

`python3 execution/lead_sourcing/fda_trigger_feed.py --days 30` does:

1. Pages through results with `limit=1000`, `skip`, sorted on `k_number.exact` so pagination is stable. If a window has more than
   26,000 results (openFDA's skip cap is 25,000), the date window is halved recursively. A single day over the cap fails loud.
2. Caches each raw page under `.tmp/fda_trigger_feed/cache/` (keyed on the URL hash). `--refresh` refetches. openFDA
   refreshes weekly (see `meta.last_updated`), so pass `--refresh` when re-pulling a window that includes the current week.
3. Dedupes on `k_number`. Drops non-US, out-of-window, wrong-state and blank-applicant rows, which are counted as `dropped`.
4. Normalises the applicant: lowercase, `&` becomes `and`, periods are dropped, punctuation is removed, any `dba ...` tail is cut,
   and a leading `the` and trailing legal suffixes (Inc, LLC, Corp, Co, Ltd, ...) are stripped. Rows are grouped per
   normalised name (`company_key`).
5. One row per company, built from its latest clearance: `trigger_quote` = device_name, `trigger_date` = decision_date,
   `trigger_url` = `https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID=<k_number>`, plus
   `applicant, city, state, k_numbers, clearance_count, product_codes`.
6. `--join` matches each company first on the normalised name, then on the domain stem (`acme-medical.com` -> `acmemedical`
   == key without spaces). If a key maps to more than one domain it is marked `ambiguous` and left blank (fail closed).
   Match counts are printed on stdout.

## Outputs

- `.tmp/fda_trigger_feed/feed_<start>_<end>[_<states>].csv` (or `--out`), written atomically. Rows are sorted by
  trigger_date desc, then company_key, so a re-run over the same cache is byte-identical.
- Stdout: `window=... raw= clearances= dropped= companies= [join_rows= matched_name= matched_domain= ambiguous= unmatched=]`.
- Exit 1 (`FEED FAILED`) on HTTP errors other than 404/429/5xx, on retries exhausted, on non-JSON, or on short pagination.
  An openFDA 404 `NOT_FOUND` means zero results and writes an empty CSV.

## Edge Cases

- 2026-11-25 live run, last 30 days, US, all states: 103 clearances, 95 companies. Data lagged about 9 days (last_updated 2026-11-16).
- The applicant is the legal entity, often a parent or a contract manufacturer. A brand may sit under a different
  name. Audit 30 name matches by hand before trusting the join rate.
- Large companies (big consumer brands, device majors) show up too, so filter by size downstream. Some device_name values
  list several products separated by `;`, and `trigger_first_line.py` rejects those as quotes.
- Domain-stem matching is exact-only. Fuzzy matching is deliberately absent: a wrong match puts a false claim in an email.
- stdout/stderr are reconfigured with `errors="replace"`, so an applicant name a cp1252 console cannot encode never crashes a run.
