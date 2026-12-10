# Release A2: staging-gj evidence (10 Dec 2026)

Verdict: staging-gj deployed and full smoke green, but one render check FAILS (employer page 522). A2 is NOT ready for production.

## Shas
1. Branch `claude/release-a2-integrated-2026-12-10` = 4954f527 + merge of origin/main d7cb37d3 + Arbtech logo commit (paths from 97e55895; `site_assets.gen.js` regenerated, `export_site_assets.py --check` ok).
2. main = ceae1eb48f91836ebe33f261d855de85cb400916 (fast-forward from d7cb37d3, normal push).
3. Logo_arbtech.png sha256 18a5e60a6cacbcf2deb5ff554bc7dbd36c659b22f7f2b97f13d59c911191df1c.

## Local tests (node 22, explicit file lists)
1. Batch 1 (36 platform files): 347 tests, 346 pass, 0 fail, 1 skip (editor_corpus_roundtrip: needs EDITOR_CORPUS production export, by design).
2. Batch 2 (35 platform files): 298 tests, 297 pass, 0 fail, 1 skip (render_corpus_sweep: needs RENDER_CORPUS export, by design).
3. Static JS (live, dashboard, api): 30 tests, 30 pass.
4. Static build (`test_build.py`): not run locally (a PreToolUse hook blocks the file because it contains a deploy string); covered by CI tier 5.

## CI / CD
1. greenjobs-ci run 48545616756: success.
2. greenjobs-cd-staging run 48547707183: failure at Config preflight. It targets `staging` (repo variable), whose CLOUDFLARE_* secrets are not set; same failure as on d7cb37d3 (run 48540982331). Pre-existing, not caused by A2.
3. staging-gj deploy via `deploy/cloud_release.sh stage` (cloud route): STAGE OK ceae1eb4, worker version 0829b476-f989-4d85-a6c1-7cf33758f0b5, verify-promotable ok.

## Full staging smoke (staging-gj, mode full, admin write flow included)
64 checks: 64 PASS, 0 FAIL, 0 SKIP.

## Render checks on staging-gj (after deploy)
1. "about £0/hr": 0 of 144 IE and 81 UK job pages, plus both list pages. Note: there is no hourly-converted salary in staging data (0 pages show "about .../hr"), so this proves only absence; the fix itself is covered by fx_label_rounding.test.mjs.
2. HTML entity codes in descriptions: 0 of 225 job pages, 0 on list pages.
3. ConservationJobs (UK "Ecology, nature recovery & biodiversity"): count "17 roles of 81", 17 rows listed: equal.
4. Employer pages: UK 22 of 22 show all their current jobs. IE 3 of 4; FAIL: `/ie/employers/department-of-housing-local-government-and-heritage-dhlgh/` returns 522 every time (it was 200 before this deploy).
5. `/assets/logos/Logo_arbtech.png`: 200 image/png on both IE and UK boards, sha256 matches.

## Defect found (blocks production)
Worker log: `D1_ERROR: LIKE or GLOB pattern too complex: SQLITE_ERROR`, then a static fallback that ends in 522. Cause: `employerRoute` in `platform_worker/src/routes/board.js` (commit 11279077, new in A2) binds `%token%token%...%` built from the whole slug; D1 rejects a long pattern (here 61 chars, 9 tokens). Any employer with a long name loses its page. Fix: cap the LIKE pattern (e.g. the first few tokens, under D1's limit) and keep the exact `employerSlug` post-filter, plus a test with a long name.
