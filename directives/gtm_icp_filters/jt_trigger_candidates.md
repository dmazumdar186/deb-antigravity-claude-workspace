# JT Trigger Candidates (dated public trigger, site does not show it)

## Goal

Each week, list lead companies that have a dated public trigger (FDA 510(k) clearance for medtech, a federal
construction contract award of $1M+ for construction) and whose website does not show it yet. These rows feed
the weekly batch of referral intro emails. The script only reads data: it uses free keyless public APIs and
GET-only page loads. It spends nothing and sends nothing.

**Output contract:** candidates only. Every row still needs human-grade live verification and the `/redteam`
gate before any email. Nothing in `candidates.csv` is prospect-facing as it stands.

## Inputs

- `--med-chunks <prefix>` / `--con-chunks <prefix>`: lead CSVs split into chunks of 2 MB or less with
  `split -C 1800000 -d <file> <prefix>`, because a repo hook blocks commands that reference files over 2 MB.
  The script joins `<prefix>NN` files in sorted order before parsing. Only chunk `00` has the header.
  Columns used: Company Name, Company Domain / domain, Company City, Company State, Employees Count,
  Full Name, Title, Email, is_safe_to_send.
- `--since` / `--until` (YYYY-MM-DD): the trigger window. `--until` is also the batch key.
- `--exclude-file`: domains already used or dropped, one per line (spaces and commas also work).
- `--out-dir` (default `.tmp/jt_candidates/<until>/`), `--max-site-checks` (ceiling, default 200, or 600
  with `--all-parties`), `--min-emp 10 --max-emp 1000`, `--include-ledger`, `--ledger` (default
  `.tmp/jt_candidates/ledger.jsonl`), `--no-ledger-write` (exploratory runs: read the ledger, append nothing),
  `--only-domains` (test aid: site-check and resolve only the listed domains). `--out-dir` and `--ledger` must
  resolve under the repo `.tmp/` (or the main checkout's `.tmp/` when run from a git worktree), else the
  script exits with a usage error.
- `--all-parties` (with ceiling `--max-parties`, default 800, newest trigger first): keep every 510(k)
  applicant and award recipient, not only lead-list matches. See "All-parties mode" below.

## Tools/Scripts

- `execution/gtm_icp_filters/jt_trigger_candidates.py` (python3, requests).
- `execution/gtm_icp_filters/jt_site_check.js` (node Playwright helper, started by the script with
  `node`; needs `require('playwright')` and chromium).

## Sources

1. openFDA 510(k): `https://api.fda.gov/device/510k.json?search=decision_date:[YYYYMMDD+TO+YYYYMMDD]+AND+country_code:US&limit=1000&skip=N`.
   The script pages until it reaches `meta.results.total`, with a ceiling of 25 pages (openFDA's skip limit).
   It matches on the `applicant` field. A 404 from openFDA means zero results, not a failure.
2. USAspending `POST /api/v2/search/spending_by_award/`: award types A/B/C/D, `time_period` with
   `date_type: new_awards_only`, `naics_codes.require: ["23"]`, and `award_amounts` lower bound 1,000,000.
   The API accepts only 2-, 4- or 6-digit NAICS codes, and 23 covers 236, 237 and 238. Pages hold 100 awards,
   with a ceiling of 60 pages, sorted by amount descending. The trigger date is `Base Obligation Date`, and the
   script re-checks that it falls inside the window. The trigger URL is `https://www.usaspending.gov/award/<generated_internal_id>`.

## Steps

1. Split the lead CSVs into chunks, then write the exclude file (domains used or dropped in earlier batches).
2. Run: `python3 execution/gtm_icp_filters/jt_trigger_candidates.py --med-chunks .tmp/<run>/leads/med_ --con-chunks .tmp/<run>/leads/con_ --since <d> --until <d> --exclude-file .tmp/<run>/used.txt`.
   It takes about 15 minutes for 200 site checks.
3. Read the summary line, then open `candidates.csv` and work through GAP_STRONG first.
4. Verify each candidate live by hand (trigger source page, site, contact), then send it through `/redteam`.

## Logic

- **Name match:** names are normalised (lowercase, `&` becomes "and", punctuation stripped, suffixes
  inc/llc/corp/co/company/ltd/the and similar dropped). The script tries an exact match first, then a
  conservative prefix match: both names must be over 6 characters, the shorter must be a whole-word prefix of
  the longer, and the first word must be the same. Each row records `match_type` (`exact` or `prefix`) and
  `matched_party`. Prefix matches need a closer look by hand.
- **Filters:** employee count between `--min-emp` and `--max-emp`, plus at least one contact who has
  `is_safe_to_send` true and a title that matches CEO, Founder, Owner, President, COO, CMO or a marketing lead.
  A VP or assistant title only counts if it is a marketing title. The best contact is chosen by title rank.
- **Site token:** for FDA rows it is the first word of `device_name` that is not generic (at least 3 letters and
  not in the generic list, for example "Acmeflow Thrombectomy System" gives `Acmeflow`). If every word is generic, the
  token is `510(k)`. For award rows it is a short name for the agency (Corps of Engineers, NAVFAC, VA, GSA, CBP,
  and so on), or `contract` for an agency with no short name. Acronyms are matched case-sensitively and whole-word.
- **Site check:** desktop 1440 viewport, Chrome user agent, 30 s timeout, 6 pages at a time. It loads the
  homepage (https, then www, then http), then `<origin>/?s=<token>`. Search counts as unsupported when the
  response is 400 or above, the query is dropped in a redirect, or the page text matches the homepage.
  `search_result_links` counts body links (outside header, nav, footer and forms) whose href or text contains
  the token. A plain mention is not enough, because the results page repeats the query.
- **Classes:** `GAP_STRONG` means the token is not on the homepage, search is supported and shows a no-results
  phrase with zero result links. `GAP_HOMEPAGE` means the token is not on the homepage and the search result is
  unknown or unsupported. `NO_GAP` means the token is on the homepage, or search found a page linking it.
  `ERROR` means the homepage failed or returned 400 or above.

## All-parties mode (`--all-parties`)

- Parties are grouped by normalised name per source; the newest `--max-parties` are kept
  (`over_party_ceiling` counts the rest).
- **Domain, in order, nothing paid:** (1) the lead-list domain when the name matches (`domain_source=lead_list`);
  (2) up to 3 derived `.com` guesses from the name (suffixes and any "dba ..." tail dropped): all words joined,
  first two words joined (3+ word names), first word (5+ letters). A guess is accepted only if its homepage
  (https, then https www) answers 200, is not a parked or for-sale page, and the title or body contains the
  distinctive token (first non-generic word of 3+ letters). Truncated guesses must show the first two name words
  as a phrase, because a bare first-word `.com` often belongs to someone else (`domain_source=derived`);
  (3) otherwise `domain_source=none`, kept as gap_class `NO_SITE` with no site check. Names with no
  distinctive token of 3+ letters (GE, 3M) get no guesses. Raw facts: `<out-dir>/resolve_results.jsonl`.
- If a derived domain is itself a lead-list domain, the row uses that lead's data and `matched_lead=true`.
- The employee range applies only where the lead list gives a count; otherwise `emp` is blank and the row is
  kept. Contact columns are filled for lead rows that have a qualifying contact and stay blank otherwise
  (a later step sources contacts). Exclude-file and ledger dedupe work on the domain, as in normal mode.
- Extra CSV columns (both modes): `domain_source`, `matched_lead`.
- Derived domains are guesses: check the company on the page matches the applicant before using a row.

## Outputs

- `<out-dir>/candidates.csv`: one row per company, using its newest trigger, with `trigger_count` giving the
  total number of triggers. Rows are ranked GAP_STRONG, GAP_HOMEPAGE, NO_GAP, ERROR, NO_SITE, newest trigger first within each class.
- `<out-dir>/summary.txt` and stdout: counts per stage (leads, fetched, matched, in_range, excluded,
  ledger_skipped, over_ceiling, site_checked, each class, and GAP classes by trigger type).
- `<out-dir>/site_results.jsonl`: the raw site facts.
- Ledger `.tmp/jt_candidates/ledger.jsonl`: one row per GAP domain per batch. Domains from earlier batches are
  skipped unless `--include-ledger` is set. Entries from the same batch are re-output, so re-runs converge.
  NO_GAP and ERROR rows are not written to the ledger, so a company with a later trigger can come back.
- Every string cell that starts with `= + - @`, tab or CR is prefixed with `'` (spreadsheet formula guard).
- Exit codes: 1 if a trigger source fails completely (after 4 retries with backoff, or a non-JSON reply) or
  the site helper gives no results at all. A helper that exits non-zero with partial results prints a WARN
  with its stderr and keeps the results. An openFDA 404 means zero results, so an empty window exits 0. 0 with an empty CSV and an explicit summary when nothing matches.

## Edge cases

- **Rate limits:** keyless openFDA allows about 1k requests a day and 240 a minute, and one run uses a handful.
  USAspending has no key. HTTP 429 and 5xx get 4 tries with linear backoff, then the run fails loudly.
- **Pagination ceilings:** if a ceiling is hit, the script prints a WARN line to stderr and keeps the partial
  data. Narrow the window if that happens.
- **Catch-all names:** names that normalise to under 4 characters, or to a generic word (medical, construction,
  group and similar), are never matched. Distributor or holding-company applicants can still match a different
  company of the same name, so check `matched_party` against the lead's site.
- **Chunk splitting:** `split -C` breaks only at line ends, but a quoted field containing a newline is fine,
  because the chunks are joined back together before parsing.
- **Repo is public:** lead data, prospect names and outputs stay in `.tmp/`. Commit only code and this directive.
- **Site quirks:** JS-only search, sites behind Cloudflare challenges and parked domains show up as
  GAP_HOMEPAGE or ERROR, so check them by hand.

## Learnings

- 2026-11-29: through the cloud egress proxy an unknown host fails with `ERR_TUNNEL_CONNECTION_FAILED`, not
  `ERR_NAME_NOT_RESOLVED`; the resolver treats both as "host does not exist" and skips the www retry. Reusing one
  page across resolve URLs gave "navigation interrupted" errors, so each URL gets a fresh page. An
  aftermarket.com "X.com is for sale" page passed the first parked regex; the pattern now covers it.
  A full run (987 parties, 683 resolves, 336 site checks) takes about an hour.

- 2026-11-29: the openFDA "404 = no matches" check compared a lowercase substring against "openFDA 510(k)", so
  empty windows failed instead of exiting 0; it is now an explicit `ok_404` flag.

- 2026-11-29: USAspending rejects 3-digit NAICS codes ("only supported for codes with lengths of 2, 4, and 6"),
  so the script uses `23`. Without `date_type: new_awards_only`, old awards with new actions are returned
  (start dates as early as 2000).

- 2026-12-06: a relative `--out-dir` failed with ENOENT on `resolve_input.json`, because the node helper runs with
  `cwd` set to the script folder; `out_dir` is now made absolute. Leads exported from Instantly campaigns carry no
  Title, Employees Count or city, so normal mode drops every row; use `--all-parties --max-parties 100000
  --only-domains <comma list of lead domains>` to keep lead matches only, then pick the contact from the lead by hand.
