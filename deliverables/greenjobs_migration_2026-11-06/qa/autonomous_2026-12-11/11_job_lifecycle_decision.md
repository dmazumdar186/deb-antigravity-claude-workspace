# 11 Job lifecycle: closure states and reopen rules (DECISION 3)

Date: 2026-12-11. Branch: worktree-agent-ae62c4073b593dec7 (base d43e828). Production D1 was NOT read; no production facts are claimed here.

## 1. The four states and the operator rules

| State | Set by | Shown on lists, detail, apply, sitemap, JSON-LD |
|---|---|---|
| Active | feed or admin, status `live`, closing_at null or not yet passed | yes |
| Manually closed | admin `POST /api/admin/jobs/{id}/close` (and companies.js employer disable) | no (410 detail) |
| Expired | closing_at passed (`liveWhere` / `isLive`) | no (410 detail) |
| Automatically closed | full feed (`full_feed: true`) no longer lists the job | no |

Rules implemented:
1. Manual close is final. A later feed listing does not reopen it (`job_auto_closures` marks only automatic closes; admin close clears any marker).
2. Expired stays expired. Only a new source closing_at in the future changes it (test 16).
3. Partial or incremental feeds never close jobs. `close_missing` without `full_feed` is refused with 400 `close_missing_requires_full_feed` and writes nothing (test 11, test 10).
4. A job auto-closed by a full feed reopens when a later full feed lists it live again (`FEED_REOPEN_AUTO_CLOSED`, tests 8-9).
5. One predicate everywhere: `live.js` `liveWhere` / `closingOpenWhere` in SQL, `isLive` in JS, `build_site.is_live` and `lib.js isLive` for static builds. Newsletter featured and compose check and the saved-jobs flag in `accounts/routes.js` now use it (test 18, test 19).

## 2. Feed architecture finding (proven by code, base commit d43e828)

- The Gaia feed is a full snapshot per site. `gaia_feed_sync.py:94-112` `fetch_paged` fails loud unless rows equal X-WP-Total. `gaia_feed_sync.py:1134-1136` refuses when more than `max_removed_share` (0.5) of previous jobs would be removed. `gaia_d1_sync.py` emits one batch per site.
- The import API did not know full from partial. `routes/import.js:177` (base) set `close_missing: body.close_missing !== false`, so every caller closed missing jobs by default. There was no `full_feed` flag.
- Closed is sticky. `sql_0003.js:14` (base) keeps `closed` on upsert, and `FEED_CLOSE_MISSING` wrote no origin marker, so a feed-closed job could never reopen and a manual close could not be told apart from a feed close.

## 3. The two public examples (QA report 03)

- `gj-41820400-...` (UK) and `gj-02486b3b-...` (IE): shown Closed despite future closing dates.
- PROVEN: the mechanism that can close a job with a future closing date and then keep it closed (rows absent from the feed keep, and sticky closed in `sql_0003.js:14`). Test 9 reproduces the sticky close on unchanged code.
- HYPOTHESIS, not established: for these two specific job IDs, which of these caused the state: (a) a feed row rejected by `record_to_job` or `build_batches` (so absent from keep, then closed); (b) the strategies importer date rule `closing[:10] >= as_of` (`strategies_import.py` ~970) with a late as_of; (c) a midnight closing stored as T00:00:00Z. Confirming any of these needs a read of the production rows, which was not permitted.

## 4. Method and counts

RED (unchanged code, HEAD d43e828): `node --no-warnings --test tests/greenjobs_redesign/platform/job_lifecycle.test.mjs`, exit 1, about 0.66 s: 19 tests, 14 pass, 5 fail. Failures for the intended reasons: test 9 (`'closed' !== 'live'`), test 10 (same), test 11 (`200 !== 400`), test 17 (migration 0022 absent), test 19 (expired featured job included).

GREEN (after the fix):

| Run | Files | Tests | Result | Exit | Duration |
|---|---|---|---|---|---|
| job_lifecycle.test.mjs | 1 | 19 | 19 pass | 0 | 0.71 s |
| parity + lifecycle (feed_review_employer, job_lifecycle) | 2 | 38 | 38 pass | 0 | 1.16 s |
| related explicit list (accounts, listmail, live_consistency, integration_gaps, companies, brand_featured, chm_duplicate_unlink, worker, and 34 more that reference the changed modules) | 42 | 358 | 356 pass, 2 skipped, 0 fail | 0 | 15.3 s |
| platform_worker `npx vitest run` (after `npm ci`) | 2 | 12 | 12 pass | 0 | 2.7 s |

Not run: the three `*_browser.test.mjs` suites in the related set (need a browser; not set up here). The glob form was not used (the redteam gate refuses globs over 64 files).

Migration 0022 check: applied twice on top of `schema.sql` with node:sqlite (run_tests.sh section 1 pattern): ok. Down file drops the table: ok.

## 5. Files changed

- `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/live.js`: `closingOpenWhere` added; `liveWhere` output unchanged in behaviour.
- `.../platform_worker/src/sql_0003.js`: `FEED_MARK_AUTO_CLOSE`, `FEED_REOPEN_AUTO_CLOSED`, `FEED_UNMARK_REOPENED` added; `FEED_CLOSE_MISSING` unchanged.
- `.../platform_worker/src/routes/import.js`: `full_feed` flag; `close_missing` requires it; statement order REOPEN, MARK, CLOSE, LINK_PRUNE, UNMARK.
- `.../platform_worker/src/routes/admin.js`: manual close clears the auto-close marker.
- `.../platform_worker/src/listmail/newsletter.js`: featured and compose check use `liveWhere`; `now` threaded through.
- `.../platform_worker/src/accounts/routes.js`: saved-jobs `live` flag uses `isLive`.
- `execution/gtm_client_workflows/greenjobs_redesign/gaia_d1_sync.py`: `full_feed: True` on each site batch; emits reopen, mark, close, link prune, unmark in the Worker's order.
- `deliverables/greenjobs_migration_2026-11-06/build/d1/upserts_0003.sql`, `schema.sql`; new `migrations/0022_job_auto_closures.sql` and `migrations_down/0022_job_auto_closures.down.sql`.
- Tests: `tests/greenjobs_redesign/platform/job_lifecycle.test.mjs` (rewritten, 19 tests); `feed_review_employer.test.mjs` (see section 6).

## 6. Changed assertions (must be reviewed)

Two changes in `feed_review_employer.test.mjs`, test "import: closes jobs that left the feed, refuses an empty batch and a mass close":
1. Six batches in this test now carry `full_feed: true`. Without it the batch is partial and, under rule 3, does not close. The test's purpose is full-feed close behaviour, so its input now declares that.
2. The assertion "a closed job stays closed when it comes back" (`ie:gaia:4`, expected `closed`) is now expected `live`. Job 4 was closed by an earlier full feed (not by hand) and a later full feed lists it live with no closing date, so rule 4 requires the reopen. The manual-close case still stays closed (job_lifecycle tests 12-13).

No other assertion was weakened or deleted.

## 7. Unverified

- `accounts/routes.js` saved-jobs `live` flag: no RED test; the existing accounts suite passes but does not cover the date edge.
- `newsletter.js` `validateNewsletter` `now` threading: covered only indirectly.
- Python emitter: covered by the parity test (emitted `b.json` and `b.sql` executed against the Worker fake and converge). Not run against a real Gaia feed.
- No production D1 migration, deploy, or reconciliation was run. Legacy closed feed rows with no marker stay closed (sticky); a one-off reconciliation needs operator approval.
- Nothing was pushed.

## 8. DECISION NEEDED (operator)

1. `close_missing: true` without `full_feed`: implemented as 400 refusal. Confirm, or prefer ignore.
2. Rows rejected by the sync (QA E2): should they stop being closed by close-missing?
3. Whether the strategies importer should store end-of-day closing times (QA E3).
4. Whether week is a valid salary period (QA E4).
5. One-off reconciliation of legacy closed feed rows without a marker (QA E6). Requires approval; not run.
6. Ideas, not approved and not done: backfilling markers for existing closed feed rows; changing the strategies sticky-closed rule; changing `listmail/expiry.js:24`.
