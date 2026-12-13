# QA 2026-12-11: job lifecycle (TASK A) and UK/IE market configs (TASK B)

Worktree: `.claude/worktrees/agent-a2f0cababda8548a6` (branch `claude/gj-qa-fixes-1210`). Synthetic data only, in-memory D1 (`tests/greenjobs_redesign/platform/helpers.mjs`), fixed clock 2026-11-07T10:00:00Z, mail transport recorded and never sent. No production D1/R2 access, no deploy, no commit, no push, no stash.

Labels: **verified** (run and passing), **reproduced** (defect shown by a test), **implemented-unverified**, **failed**, **not-tested**, **blocked**.

## Summary

| Area | Status | Evidence |
|---|---|---|
| Live rule (one definition) on list, detail, apply, stats | verified | `job_lifecycle.test.mjs` (7 tests) |
| Sticky `closed` status after feed re-import | reproduced (todo test) | `job_lifecycle.test.mjs` last test |
| Root cause for the two example Closed jobs (UK `gj-41820400-...`, IE `gj-02486b3b-...`) | not-tested / blocked | no production read allowed |
| Early-closure business rule | blocked (conflict, not found in repo) | see TASK A section 3 |
| Consistency: similar jobs, alerts, sitemaps, JobPosting JSON-LD | not-tested | not covered by any new test |
| UK/IE market configs (currency, periods, host isolation, pagination, sort, empty, matcher) | verified | `market_configs.test.mjs` (9 tests) plus existing suites |
| Full feature map of candidate, employer and staff/admin routes | partial (inventory only) | section B1 |
| Full 83-file platform suite | blocked | section C |

## C. Commands and counts

- `python3 -m pytest -q tests/greenjobs_redesign/test_eye_review_fixes.py`: 13 passed, 1 warning (run earlier this session).
- `node --test tests/greenjobs_redesign/platform/job_lifecycle.test.mjs`: 7 pass, 1 todo (known defect).
- `node --test tests/greenjobs_redesign/platform/market_configs.test.mjs`: 9 pass, 0 fail.
- `node --test` with 13 explicit files (job_lifecycle, market_configs, live_consistency, integration_gaps, apply_mode, currency_salary_f29_f30, fx_label_rounding, live_pages_p0, live_stamp, board_wiring, e2e_board, validate, listmail): 121 tests, 120 pass, 0 fail, 1 todo, exit 0.
- Full suite as a glob (`tests/greenjobs_redesign/platform/*.test.mjs`, 83 files): **blocked**. The PreToolUse redteam gate refuses any command whose glob matches more than 64 files. Not split or wrapped around. The lead should run it, or lift the gate.
- Passing a directory to `node --test` fails on Node 22 (`ERR_TEST_FAILURE`); use explicit file paths.

## A. Job lifecycle

### A1. Rule in code (verified by reading)
- `platform_worker/src/live.js:12-15` `liveWhere`: `status = 'live' AND (closing_at IS NULL OR <closing not passed>)`. Date-only closing keeps the whole closing day. A timestamp is compared as an instant with `now`.
- `routes/public.js:11-14` LIST SQL uses `liveWhere`. `getJob` (`public.js:91-105`) returns 200 when live, 410 when the row is not draft, 404 otherwise.
- `routes/apply.js:46` and `:162` return 404 `job_not_found` when not live. `:163` returns 409 `apply_externally` for link-mode jobs.
- `routes/board.js:423-434` `live_jobs` uses the same live filter.

### A2. Tests (job_lifecycle.test.mjs)
Verified, all passing:
1. active, future-closing, date-only and missing closing date are live on list and detail.
2. manually closed: detail 410, absent from list.
3. expired: detail 410, absent from list, apply 404.
4. full timestamp compared as an instant (08:00Z earlier today gone, 18:00Z listed, date-only kept).
5. direct-apply email job: closed or expired gives apply 404; live gives not 404/409; `mail.calls.length === 0`.
6. external-apply link job: listed, detail carries apply_url, apply 409 `apply_externally`, no mail.
7. one-live-rule agreement across list, stats `live_jobs` and `isLive`.

### A3. Reproduced defect (todo test, not fixed)
Sequence: feed batch `[gaia:5001, gaia:5002]`, then `[gaia:5001]` (5002 omitted), then `[5001, 5002]` again, with `close_missing: true`, `dry_run: false`, `FEED_IMPORT_ENABLED=1`. Result: `gaia:5002` stays `status = 'closed'`, although `closing_at` is in the future and the feed lists it live.

Mechanism:
- `platform_worker/src/sql_0003.js:28-30` `FEED_CLOSE_MISSING` sets `status='closed'`, `closed_at`, for feed rows absent from the batch (`routes/import.js:213-214`).
- `sql_0003.js:14` `FEED_JOB_UPSERT`: `status = CASE WHEN jobs.status IN ('closed','live') THEN jobs.status ELSE excluded.status END`. A `closed` row is never reopened by a later feed import.
- The same `closed` value is what admin closure writes (`routes/admin.js:57` `SQL_JOB_CLOSE`). `closed_at` alone does not separate feed closure from manual closure, so a naive fix can reopen jobs an operator closed on purpose.

Test file: `tests/greenjobs_redesign/platform/job_lifecycle.test.mjs`, last test, marked `{ todo: ... }`.

### A4. Root cause for the two production jobs (not established)
Production rows were not read (hard rule). Candidate mechanisms, ranked by what the code can do:
1. Feed close-missing plus sticky closed (reproduced above). A row the sync rejected for a row-level reason is absent from the keep list, so it is closed by `FEED_CLOSE_MISSING`. `gaia_d1_sync.py` `record_to_job` rejects titles outside 3..160, descriptions under 20 characters and past closing dates (about lines 128-145). The guard at `gaia_d1_sync.py:312-318` only stops a run against an empty feed. A transient reject would therefore close a live job that stays closed on every later import.
2. Strategies importer date derivation: `strategies_import.py:970-971` sets `status = "live" if closing[:10] >= as_of`. A run with a late `as_of` would close future-dated jobs. Not reproduced.
3. Closing stored as midnight (`strategies_import.py:436-447`, `T00:00:00Z`) while `staging_seed.md` says the closing day is live. Not reproduced, observation only.

To settle which mechanism hit each ID, the lead needs: the row's `status`, `closed_at`, `source`, `source_id`, `closing_at`, and the last import batch id for each job. Read-only D1 export, run by someone with access, would give this.

### A5. Business rule (conflict, not changed)
Searched `directives/` and `deliverables/` for early or manual closure rules. The only match is the one-live rule in `directives/gtm_client_workflows/staging_seed.md:54-59`. No rule says whether a feed job closed by omission should reopen when a later feed lists it live, or whether manual closure is final. Early-closure behaviour is unchanged. Fixing the todo test needs that rule confirmed.

### A6. Not covered
- Similar-jobs, alert emails, sitemap entries and JobPosting JSON-LD consistency: not-tested. `build_site.py` `is_live`/`is_closed` (~987-1008) and `render/lib.js:185-214` implement the same rule for the static build; no test compares them with `liveWhere` on the same fixtures.

## B. Market configs (UK vs IE)

### B1. Feature map (partial)
Route files: `platform_worker/src/routes/` admin, applications, apply, board, console, employer, import, landing, logos, public, review, signups. Dispatch is in `src/index.js` `route()` (lines 359-452). Candidate paths: apply.js, signups.js, public.js. Employer paths: employer.js, console.js, applications.js. Staff/admin: admin.js, import.js, review.js, `/api/admin/import` (index.js:375-386). Not verified route by route: a full table of methods, auth and tests per route is not done. Status: **not-tested** beyond this inventory.

### B2. Market configuration (verified by reading and tests)
- `src/taxonomy.json` `sites`: ie = EUR, sym €, unit county, 26 regions, home `ie/cross/remote`; uk = GBP, sym £, unit region, 12 regions. Both sites carry `edition_includes`.
- `validate.js:165-219`: currencies `EUR`, `GBP`; blank currency defaults to GBP on uk and EUR on ie. Test 6 covers this.
- `validate.js:165-219`: periods `year`, `day`, `hour`, `month`. `render/lib.js` `ANNUAL_MULT` (line ~80) also has `week`. **Mismatch**: a week period cannot be created through the console validator, while the renderer knows it. Whether any ingest path emits `week` was not checked. Observation, not fixed.
- `listmail/alerts.js:72-93`: boardCur is GBP on uk and EUR on ie. A salary floor is skipped when the job currency differs from the board currency. `currency_salary_f29_f30.test.mjs` covers this.
- `render/lib.js:16-23`: `FX_GBP_EUR = 1.17` for display only; the API does not convert.

### B3. Host and edition
- `readSite` (`index.js:166-170`): `?site=ie|uk` overrides the Host on public reads. Any other value falls back to Host. Verified by test 5.
- Host to site map in tests: greenjobs.ie and greenjobs.co.uk (plus www and staging names).
- Cross-edition detail returns 404 (`public.js:95`, id prefix check). Verified by test 1.
- Edition switching UI and static board switching: not-tested.

### B4. Search, pagination, sort, empty results
- The public list takes only `site`, `limit` and `after` (`public.js:46-89`). No keyword, region or sector parameters are read on the server. Filtering is client-side on the board and in the alerts matcher. Verified by reading.
- Pagination: `limit` default 500, ceiling 1000 (`public.js:11-30`). Keyset cursor on `after`, `next` null at the end. Existing `audit_fixes.test.mjs` (#22) covers it; test 3 adds a per-edition walk of 5 UK jobs at limit 2 (3 pages, no duplicates, no IE jobs).
- Sort: `COALESCE(j.posted_at,'') DESC, j.id` (`public.js:75`). Test 3 checks newest first across pages.
- The list JSON carries `sal_text` and not `sal_min`, `sal_max`, `currency` or `period` (`toJobsJson`, `public.js:56-68`). Salary is free text in the public feed.
- Empty results: 200, `jobs: []`, `next: null`. Test 4.
- Bad cursor: 400 `invalid_cursor`. Test 5.

### B5. Saved searches and alerts
- `jobMatches` (`listmail/alerts.js`): keyword (all words, min length 2), sectors or category (reads `sectors_json`), region (matches `region` or location text), job type, salary floor (foreign-currency figures skipped). Test 9 covers keyword, region and sector on each board.
- Alert delivery, unsubscribe and frequency: not-tested in this pass (`listmail.test.mjs` is in the 13-file run and passes).

## D. Files changed or added (uncommitted)
- Added: `tests/greenjobs_redesign/platform/job_lifecycle.test.mjs` (8 tests: 7 pass, 1 todo).
- Added: `tests/greenjobs_redesign/platform/market_configs.test.mjs` (9 tests, all pass).
- Added: `deliverables/greenjobs_migration_2026-11-06/qa/autonomous_2026-12-11/03_lifecycle_markets.md` (this file).
- Not modified: all `src/` and `execution/` code. `.claude/brain/eval/observations/2026-12-11-7e36568f.jsonl` untouched.

## E. Open decisions for the operator
1. Business rule: should a feed-closed job reopen when a later feed lists it live with a future closing date? Should manual closure stay final? Needs an origin marker (feed vs admin) before the todo test can pass.
2. Should rows rejected by the sync stop being closed by close-missing?
3. Should the strategies importer store end-of-day closing times?
4. Is `week` a valid salary period? Validator and renderer disagree.
5. Lead to run the full 83-file platform suite, or lift the >64-file glob gate.
6. Read-only export of the two example jobs (status, closed_at, source, closing_at, last batch) to settle A4.

Nothing here is claimed as bug-free. The platform still has an open defect (A3) and untested consistency surfaces (A6).
