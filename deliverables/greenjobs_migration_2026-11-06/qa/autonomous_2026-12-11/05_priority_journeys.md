# 05 Priority journeys: automated browser journeys (GreenJobs)

Date: 2026-12-11. Branch: claude/gj-qa-fixes-1210. Scope: 12 priority journeys under `tests/greenjobs_redesign/journeys/`.
Committed on `claude/gj-qa-fixes-1210` (test and report only). Not wired into CI. No product code was changed.

## Run command

```
node --test --test-concurrency=1 tests/greenjobs_redesign/journeys/journey_*.test.mjs
```

Single journey: `node --test tests/greenjobs_redesign/journeys/<file>`. Playwright runs Chromium from `/opt/pw-browsers` with `--no-sandbox --disable-gpu`; `--trace off` is the default (no trace is recorded).

## Target and safety

- Target: an in-process Worker (`makeWorld` in `tests/greenjobs_redesign/platform/helpers.mjs`) with the real D1 schema and migrations on `node:sqlite`, R2 as an in-memory map, and a fixed clock (2026-11-07T10:00:00Z). Chromium reaches it through a local Node HTTP proxy (`_helpers/harness.mjs`) that rewrites Host and Origin to the canonical GreenJobs hostnames.
- No production D1 or R2 is touched. No real mail is sent: every outbound mail is captured by the injected recorder (`deps.mailTransport`, wired at `index.js:253, 349, 363, 471, 476, 550`). `mail.js:89` (the real Resend URL) is reached only when no transport is injected, which never happens in `makeWorld`. This was confirmed by reading the code; no network trace was taken (confidence: inferred for the "never reaches Resend" part, confirmed for the wiring).
- Synthetic fixtures only (`example.test` addresses, invented companies and roles). No CVs or personal data.
- Live-mode mail settings (`DRY_RUN=0`, `LIVE_CONFIRM`, placeholder keys) are set in the harness so the code takes the live branch; the recorder replaces the transport, so the live branch sends nothing outward.

## Status (final sequential run: 12 pass, 0 fail, 0 skipped)

| # | Journey | Status | What is asserted (DB rows, API responses) |
|---|---|---|---|
| 01 | UK candidate searches, filters, opens a job | VERIFIED | Board rows (`article.row[data-id]`), filter results, job page 200 |
| 02 | Ireland candidate filters by sector and location, opens a job | VERIFIED | `job_facets` seeded; filtered board rows; job page 200 |
| 03 | Candidate registers, signs in by magic link (single use) | VERIFIED | `account_signups` row; registration mail from recorder; `account_login_tokens` hash; second use refused; session cookie |
| 04 | Candidate uploads a CV | VERIFIED | Current CV row; R2 object present; download bytes match fixture |
| 05 | Candidate saves a job and removes it | VERIFIED | Saved-job row created then deleted; account saved-jobs page |
| 06 | Candidate submits a direct application | VERIFIED | Apply row; duplicate POST gives 200 `already_received`; exactly one application mail to the employer recorder, zero to applicant |
| 07 | External apply link shown, nothing submitted | VERIFIED | `href` = job's `apply_url`, `rel` has noopener and nofollow; no `#apply-form`; zero `applications` rows; no POST to `/api/apply`; employer host never requested by the page |
| 08 | Candidate creates, confirms, unsubscribes from an alert | VERIFIED | Subscription `active` with `consent_at`; confirm token cleared; digest mail contains the new job only; unsubscribe sets `unsubscribed` and writes `list_suppression` |
| 09 | Employer registers, waits pending, staff approve with credits | VERIFIED | Pending: `POST /api/employer/jobs` gives 403 `pending_approval`, no job row. Approve: 200 `approved`; exactly one `kind='adjust'` ledger row (+2); replay gives 409 `already_decided` and no second effect; one approval mail |
| 10 | Approved employer saves a draft; never published | VERIFIED | Draft row `status='draft'`, `posted_at` NULL; replay returns same id, one row; draft absent from `/api/jobs?limit=1000`; `/api/jobs/<draft>` 404; absent from board; control live job present |
| 11 | Approved employer posts a live job using one credit | VERIFIED | Post 201 with `status='live'`, `posted_at` set, `closing_at` = end of day; one `job_credit` ledger row (-1); credits 1 to 0. Replay 200 `replayed:true`, same id, no second charge or row. New key with no credit: 409 `no_job_credits`, no job row. Public list, `/api/jobs/<id>` 200, board row, job page 200 |
| 12 | Closed and expired vacancies disappear from active results | VERIFIED | Closed (`status='closed'`) and expired (`status='live'`, closing 2026-10-01) seeded with facets. Public list has control only; `/api/jobs/<closed|expired>` 410 `gone`; board excludes both; job pages `/ie/jobs/<slug>/` 410; control page 200 |

Notes on the table:
- Journeys 01, 02, 03, 05 and 07 were green in earlier runs this session; the final sequential run included them again and all passed.
- Journey 09 and 10 had a first-run failure each, both harness or test defects (see "Test defects fixed"). Their product assertions were unchanged.

## Commands actually run and results

| Command | Result |
|---|---|
| `node --test tests/greenjobs_redesign/journeys/journey_04_*.test.mjs` | 1 pass |
| `node --test tests/greenjobs_redesign/journeys/journey_06_*.test.mjs` | 1 pass |
| `node --test tests/greenjobs_redesign/journeys/journey_08_*.test.mjs` | 1 pass |
| `node --test journey_09 journey_10` (first run) | 09 fail (401 vs 403), 10 fail (400 vs 201): both test defects |
| `node --test journey_09 journey_10` (after fixes) | 2 pass, 0 fail |
| `node --test journey_11_*` (first run) | 0 pass, 1 fail: `Invalid URL` in harness `pathOf` (relative job URL) |
| `node --test journey_11_*` (after `pathOf` fix) | 1 pass, 0 fail |
| `node --test journey_12_*` (first run) | 0 pass, 1 fail: test used `/ie/jobs/<encoded id>` instead of the slug path (expected 410, got 200 from the test-world origin stub) |
| `node --test journey_12_*` (after fix) | 1 pass, 0 fail |
| `node --test --test-concurrency=1 journey_*.test.mjs` (final, all 12) | exit 0; 12 tests, 12 pass, 0 fail, 0 skipped, 0 cancelled. Output saved at `/tmp/claude-0/s/293491288313/scratchpad/all12.txt` |
| Scratch probes (`diag_*.mjs`, outside repo, not part of the suite) | used to diagnose the cookie and slug issues; not counted |

## Test defects fixed (test or harness side, not product)

1. Journey 09: `page.request` (Node side) does not send the `Secure` `__Host-gj_acct` cookie over `http://127.0.0.1`, so the first request got 401 instead of 403. Fixed by adding `inPage()` to the harness (fetch inside the page with `credentials: 'same-origin'`). The Worker's 403 `pending_approval` was correct all along (confirmed: a direct `s.w.fetch` with the cookie returned 403).
2. Journeys 09 and 10: `Idempotency-Key` must be a UUID (`index.js:309`, `employer.js:364`). The earlier non-UUID keys only passed the auth check because it returned first. Fixed with fixed UUIDs.
3. Journey 11: `pathOf()` in the harness assumed an absolute URL. With `CANONICAL_ORIGIN_IE` empty (as in `helpers.mjs` baseEnv), `publicUrl` (`admin.js:116`) and `boardOrigin` (`formpage.js:14–17`) return a relative `/ie/jobs/<slug>/`. This is documented behaviour ("empty = the request's own origin"). Fixed `pathOf` to resolve relative URLs against the canonical host.
4. Journey 12: job pages are addressed by slug (`publicPath`, `admin.js:113`; `slugOf`, `board.js:32`), i.e. `/ie/jobs/1202/` for `ie:strat:1202`, not by full id. Test corrected; a positive control (live job page 200) was added.
5. Earlier in the session (carried from the previous run): journey 04 Buffer/Uint8Array mix, journey 06 browser-vs-world clock (fixed with `ctx.clock.setSystemTime`), journey 08 fixture (static build needed `--live-api`, synthetic signing key, placeholder alert key, `LIST_FROM_IE`, `s.w.handler.scheduled(...)` since `makeWorld` has no `cron`, digest job posted after confirm).

## Product observations (not failing tests)

| Finding | Location | Confidence |
|---|---|---|
| A draft vacancy consumes one job credit. Journey 10 observed one `job_credit` ledger row (-1) for a draft ref, credits 1 to 0. The charge runs before the batch regardless of status for non-staff. | `routes/employer.js:233–240` (charge), `:247` (`posted_at` only when `live`) | Behaviour: confirmed (observed in test). That it is a defect: inferred. The brief does not state the credit rule for drafts; check with the operator before treating it as a bug. |
| No vacancy preview endpoint. Status values are `draft`, `live`, `closed`. The console has a status select with Draft. | `routes/employer.js:151`; `routes/console.js:245, 254` | Confirmed by search of the Worker routes. Whether a preview UI exists in the frontend was not established (not found). The "preview without publishing" part of brief journey 10 is therefore covered as "draft not published", and the preview UI is NOT-TESTED. |
| Public job URLs are relative when `CANONICAL_ORIGIN_<SITE>` is empty. | `routes/admin.js:116`, `formpage.js:14–17` | Confirmed; by design per the code comment. Not a defect. Production sets the origin (`wrangler.toml:189–190`). |
| An encoded-id job path (`/ie/jobs/ie%3Astrat%3A1202`) is not routed as a job page and falls through to the origin. In the test world the origin stub answers 200 with body `origin:<path>` (`tests/.../helpers.mjs:210`). | `routes/board.js:36–40` (`idOfSlug` rejects it) | Confirmed in test world. What production returns for this path was not established; it is a test-stub artifact as far as this run can tell. Not reported as a product defect. |

## What could not be established

- Journey 10's preview UI: no preview endpoint or UI was found; the brief's "preview" step is NOT-TESTED.
- Whether a draft should consume a credit is a business rule not stated in the brief (see observation 1). The test only records the behaviour.
- Production behaviour of the encoded-id job path (observation 4) was not tested; the run is local only.
- No outbound network trace was taken. The "no real send" statement rests on the recorder wiring (code reading), not on a packet capture.
- The full six-tier `/test-suite` (Unit, Integration, E2E, Sanity, Performance, Monkey) was not run; it is outside this brief. The 12 journeys are the E2E tier only for this scope.
- Journeys are local and in-process; no deployed site, no staging D1, no real Resend or Access traffic was exercised.

## Files changed by this work

- New: `tests/greenjobs_redesign/journeys/journey_09_employer_register_approve.test.mjs`, `journey_10_employer_draft_not_published.test.mjs`, `journey_11_employer_post_uses_credit.test.mjs`, `journey_12_closed_expired_not_active.test.mjs`
- Changed: `tests/greenjobs_redesign/journeys/_helpers/harness.mjs` (helpers `inPage`, `registerApprovedCompany`, `approveCompany`, `pathOf`, `liveApi` option), `journey_04`, `journey_06`, `journey_08`
- Not touched: `.claude/brain/eval/observations/2026-12-11-7e36568f.jsonl` (pre-existing modification left alone), `09_cicd_gating.md`, `06_quick_match_privacy.md`, `quick_match_privacy.test.mjs`, all product source.
