# Release A candidate A2: construction evidence (17 Dec 2026)

Labels: **[exec]** = run in this session, with the result shown; **[src]** = source reading only, so it does not prove how Cloudflare routes requests; **[not verified]** = not checked.

Scope (operator, binding): candidate preparation only.
- The sign-in fix covers only the existing HTTP 405 cross-country defect and the navigation and routing corrections it needs.
- There are two separately identifiable groups of commits: (S) sign-in and (T) typography.
- No PR, no workflow dispatch, no deploy, no production change, no email.
- `release_count_gate.py` and its tests are not edited.

## 1. SHAs [exec]

| Role | SHA |
|---|---|
| Production baseline | `78e6043442f9cbf7f1006c4da947539b3171d960` |
| Staging candidate (start point; tip of `release/2026-12-15-small-fixes`) | `e1dedc33a18ce14dab0d729b308dfe1377094fd9` |
| (S1) "GreenJobs sign-in: cross-country links and country switch go to the right domain (HTTP 405 fix)" | `456891bbd9fff0c8cd01c80f92132d8befabedc8` |
| (S2) "GreenJobs sign-in (S): wrong-edition redirect never carries a sign-in token across domains" | `2435e0c7fdb877a599a03dee7ad93e65ca818b46` |
| (T) "GreenJobs typography: text sizes per 13 December rules (A6)" | `48666255283c8da65ef47ccb39f7f55ec35f4629` |
| **Candidate A2 tip**, branch `claude/gj-release-a-signin-a6` | `48666255283c8da65ef47ccb39f7f55ec35f4629` |

## 2. Changed files from e1dedc33 to the candidate (10 files, +290 / -10) [exec]

| File | Commit | Why |
|---|---|---|
| `platform_worker/src/accounts/routes.js` | S1 | The account and sign-in page shell gets `edOrigins`, so the country switch goes to the other edition's own host. Saved jobs from the other edition link to that host. |
| `platform_worker/src/formpage.js` | S1 | The no-JS form result page (POST) gets the same `edOrigins` country switch. |
| `platform_worker/src/routes/applications.js` | S1 | On the signed-in applications page, the switch and other-edition job links go to the other host. |
| `platform_worker/src/index.js` | S1, S2 | S1 adds `wrongEditionRedirect`: the other edition's path on a board host goes to its own host (301 for GET/HEAD, 303 no-store for writes), board hosts only. S2 makes token URLs use a 302 no-store redirect that drops the token. |
| `platform_worker/wrangler.toml` | S1 | Adds two production routes, `www.greenjobs.ie/uk/*` and `www.greenjobs.co.uk/ie/*`, so the Worker answers those paths and Pages no longer serves a stale copy whose POST returns 405. |
| `tests/.../platform/signin_405_switch.test.mjs` | S1 (new) | 4 tests: the switch and cross-edition links on the account, form-result and signed-in pages. |
| `tests/.../platform/wrong_edition_redirect.test.mjs` | S1 (new) | 6 tests: GET/HEAD 301, POST 303, the apex twin hop, no loop, same edition untouched, production route patterns. |
| `tests/.../platform/wrong_edition_token.test.mjs` | S2 (new) | 2 tests: on the other edition, a token never appears in `Location` and is never cached; on the own edition, verify still works. |
| `tests/.../smoke/test_release_first_deploy.py` | S1 | The expected production route count goes from 66 to 68, plus a comment line. This is the count the new routes require, not a weakened test. |
| `deliverables/greenjobs_redesign_2026-09-22/src/css/styles.css` | T | Small text on the three recorded sizes (section 6). |

No existing test was deleted, skipped or loosened. `release_count_gate.py` is unchanged. `.claude/brain/eval/observations/*.jsonl` is untouched.

## 3. Changed files from production baseline 78e6043 to the candidate (74 files) [exec]

The commits column lists the non-merge commits in `78e6043..candidate` that touch each file, newest first. The justification is the oldest commit's subject.
- 64 of the 74 files come unchanged from the staging candidate e1dedc33, i.e. Release A plus B work already on the release branch.
- The 10 rows marked **(also changed by this candidate)** are the files in section 2.

| File | Status | Commits | Justification (originating commit) |
|---|---|---|---|
| `.github/workflows/greenjobs_ci.yml` | M | 3914b230 8a7ec16f | release(greenjobs): small-fixes branch with main's hardened release tooling |
| `deliverables/greenjobs_migration_2026-11-06/build/run_tests.sh` | M | 39a1448a | test(greenjobs): quick match privacy check is part of the mandatory offline pack |
| `deliverables/greenjobs_migration_2026-11-06/qa/INCIDENT_2026-12-14_signin_405.md` | A | 47a26ba8 | greenjobs: narrow the wrong-edition redirect to board hosts; route count 68 (14 Dec P0 sig |
| `deliverables/greenjobs_migration_2026-11-06/qa/MISTAKES_LEDGER.md` | M | 3f745b50 | greenjobs P0: country switch and cross-edition links go to the other domain (sign-in 405) |
| `deliverables/greenjobs_migration_2026-11-06/qa/autonomous_2026-12-11/06_quick_match_privacy.md` | A | 5dded150 | fix: quick match keeps CV text on device |
| `deliverables/greenjobs_redesign_2026-09-22/site/ie/jobs/index.html` | M | 5dded150 | fix: quick match keeps CV text on device |
| `deliverables/greenjobs_redesign_2026-09-22/site/js/fit.js` | M | 5dded150 | fix: quick match keeps CV text on device |
| `deliverables/greenjobs_redesign_2026-09-22/site/uk/jobs/index.html` | M | 5dded150 | fix: quick match keeps CV text on device |
| `deliverables/greenjobs_redesign_2026-09-22/src/assets/boards/conservationjobs-86540b66.jpg` | A | 11216ec5 eea8efdd 01527b5b | greenjobs: specialist board logos in the UK header (request 9, H10) |
| `deliverables/greenjobs_redesign_2026-09-22/src/assets/boards/ecologyjobs-5a61c0a8.jpg` | A | 11216ec5 eea8efdd 01527b5b | greenjobs: specialist board logos in the UK header (request 9, H10) |
| `deliverables/greenjobs_redesign_2026-09-22/src/assets/boards/environmentaljobs-5f8bdbde.jpg` | A | 11216ec5 eea8efdd 01527b5b | greenjobs: specialist board logos in the UK header (request 9, H10) |
| `deliverables/greenjobs_redesign_2026-09-22/src/assets/boards/renewableenergyjobs-d60c01a9.jpg` | A | 11216ec5 eea8efdd 01527b5b | greenjobs: specialist board logos in the UK header (request 9, H10) |
| `deliverables/greenjobs_redesign_2026-09-22/src/assets/boards/solarjobs-5f170829.jpg` | A | 11216ec5 eea8efdd 01527b5b | greenjobs: specialist board logos in the UK header (request 9, H10) |
| `deliverables/greenjobs_redesign_2026-09-22/src/assets/boards/wastejobs-3f21a39b.jpg` | A | 11216ec5 eea8efdd 01527b5b | greenjobs: specialist board logos in the UK header (request 9, H10) |
| `deliverables/greenjobs_redesign_2026-09-22/src/assets/boards/waterjobs-5775fb1a.jpg` | A | 11216ec5 eea8efdd 01527b5b | greenjobs: specialist board logos in the UK header (request 9, H10) |
| `deliverables/greenjobs_redesign_2026-09-22/src/assets/boards/windjobs-4b4dc08e.jpg` | A | 11216ec5 eea8efdd 01527b5b | greenjobs: specialist board logos in the UK header (request 9, H10) |
| `deliverables/greenjobs_redesign_2026-09-22/src/css/styles.css` | M | 48666255 11216ec5 eea8efdd 009676da 686aa823 01527b5b 6ea5b940 45f3d129 4efccede ae11dd07 7826e97f f4bfd8bb | greenjobs: Rashieda 11 Dec requests 1, 5, 6, 7 (LinkedIn company page, network and B Corp  **(also changed by this candidate)** |
| `deliverables/greenjobs_redesign_2026-09-22/src/js/fit.js` | M | 5dded150 | fix: quick match keeps CV text on device |
| `deliverables/greenjobs_redesign_2026-09-22/src/js/jobs.js` | M | 11216ec5 eea8efdd 01527b5b | greenjobs: specialist board logos in the UK header (request 9, H10) |
| `deliverables/greenjobs_redesign_2026-09-22/src/js/main.js` | M | 11216ec5 eea8efdd 01527b5b d27d2f4c ae11dd07 | greenjobs: Rashieda 11 Dec request 2 (employer email links: Copy email address button and  |
| `deliverables/greenjobs_redesign_2026-09-22/src/templates/404root.html` | M | f4bfd8bb | greenjobs: Rashieda 11 Dec requests 1, 5, 6, 7 (LinkedIn company page, network and B Corp  |
| `deliverables/greenjobs_redesign_2026-09-22/src/templates/_fit.html` | M | 5dded150 | fix: quick match keeps CV text on device |
| `deliverables/greenjobs_redesign_2026-09-22/src/templates/_shell.html` | M | 686aa823 f4bfd8bb | greenjobs: Rashieda 11 Dec requests 1, 5, 6, 7 (LinkedIn company page, network and B Corp  |
| `deliverables/greenjobs_redesign_2026-09-22/src/templates/employers.html` | M | ae11dd07 | greenjobs: Rashieda 11 Dec request 2 (employer email links: Copy email address button and  |
| `deliverables/greenjobs_redesign_2026-09-22/src/templates/home.html` | M | f4bfd8bb | greenjobs: Rashieda 11 Dec requests 1, 5, 6, 7 (LinkedIn company page, network and B Corp  |
| `execution/gtm_client_workflows/greenjobs_redesign/build_site.py` | M | 11216ec5 eea8efdd 72bddd51 da71e0cb 01527b5b ae11dd07 f4bfd8bb | greenjobs: Rashieda 11 Dec requests 1, 5, 6, 7 (LinkedIn company page, network and B Corp  |
| `execution/gtm_client_workflows/greenjobs_redesign/deploy/cloud_release.sh` | M | 8a7ec16f | release(greenjobs): small-fixes branch with main's hardened release tooling |
| `execution/gtm_client_workflows/greenjobs_redesign/deploy/release.py` | M | 8a7ec16f | release(greenjobs): small-fixes branch with main's hardened release tooling |
| `execution/gtm_client_workflows/greenjobs_redesign/deploy/release_ledger_r2.py` | M | 8a7ec16f | release(greenjobs): small-fixes branch with main's hardened release tooling |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/accounts/entitlements.js` | M | c40ed6d2 05473460 3f5e336a | GreenJobs: folder add requires a visible CV and active CV access (P2-17, P2-18) |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/accounts/routes.js` | M | 456891bb 899571fb 283c0ea2 64175403 3f745b50 | greenjobs P0: country switch and cross-edition links go to the other domain (sign-in 405) **(also changed by this candidate)** |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/formpage.js` | M | 456891bb 283c0ea2 3f745b50 | greenjobs P0: country switch and cross-edition links go to the other domain (sign-in 405) **(also changed by this candidate)** |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/index.js` | M | 2435e0c7 456891bb 899571fb 283c0ea2 64175403 47a26ba8 5ca6089a | greenjobs P0 containment: route the other edition's path on each www host to the Worker, r **(also changed by this candidate)** |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/mail.js` | M | ea79aec2 3af63fce b8331791 | greenjobs: employer application email carries the old email's wording and fields (ticket 1 |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/pages.js` | M | f4bfd8bb | greenjobs: Rashieda 11 Dec requests 1, 5, 6, 7 (LinkedIn company page, network and B Corp  |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/sanitise.js` | M | 72bddd51 da71e0cb | greenjobs: editor-written descriptions keep bold lines and headings (GRE-5 defect B) |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/applications.js` | M | 456891bb b6f5e6a9 a03ff5ee 283c0ea2 3f745b50 | greenjobs P0: country switch and cross-edition links go to the other domain (sign-in 405) **(also changed by this candidate)** |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/apply.js` | M | b8331791 | greenjobs: employer application email carries the old email's wording and fields (ticket 1 |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/console.js` | M | 72bddd51 | greenjobs GRE-5 B: gate editor formatting on a provenance mark, not markup shape |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/employer.js` | M | c40ed6d2 05473460 3f5e336a | GreenJobs: folder add requires a visible CV and active CV access (P2-17, P2-18) |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/security_headers.js` | M | 3cad4fd6 | greenjobs: a 304 passes the security-header wrapper untouched (refresh no longer blanks Wo |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/site_assets.gen.js` | M | 5dded150 b8f6c9ad 686aa823 f4bfd8bb | greenjobs: Rashieda 11 Dec requests 1, 5, 6, 7 (LinkedIn company page, network and B Corp  |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/validate.js` | M | 72bddd51 | greenjobs GRE-5 B: gate editor formatting on a provenance mark, not markup shape |
| `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml` | M | 456891bb 1eb3a1c2 283c0ea2 5ca6089a | greenjobs P0 containment: route the other edition's path on each www host to the Worker, r **(also changed by this candidate)** |
| `execution/gtm_client_workflows/greenjobs_redesign/validate_site.py` | M | 009676da | greenjobs: B Corp header link 44px tap target on phones (request 7); JS budget +2 KB for r |
| `tests/greenjobs_redesign/TEST_CASES.md` | M | 5dded150 | fix: quick match keeps CV text on device |
| `tests/greenjobs_redesign/drill/test_cloud_release_refused_promote.py` | A | 8a7ec16f | release(greenjobs): small-fixes branch with main's hardened release tooling |
| `tests/greenjobs_redesign/drill/test_release_crash_recovery.py` | A | 8a7ec16f | release(greenjobs): small-fixes branch with main's hardened release tooling |
| `tests/greenjobs_redesign/drill/test_release_hardening.py` | A | 8a7ec16f | release(greenjobs): small-fixes branch with main's hardened release tooling |
| `tests/greenjobs_redesign/fixtures/sanitise_golden_seed.json.gz` | A | 72bddd51 | greenjobs GRE-5 B: gate editor formatting on a provenance mark, not markup shape |
| `tests/greenjobs_redesign/platform/application_email_ticket176.test.mjs` | A | 3af63fce b8331791 | greenjobs: employer application email carries the old email's wording and fields (ticket 1 |
| `tests/greenjobs_redesign/platform/board_logos_h10.test.mjs` | A | 11216ec5 eea8efdd 01527b5b | greenjobs: specialist board logos in the UK header (request 9, H10) |
| `tests/greenjobs_redesign/platform/console_desc_editor_browser.test.mjs` | M | 72bddd51 | greenjobs GRE-5 B: gate editor formatting on a provenance mark, not markup shape |
| `tests/greenjobs_redesign/platform/console_desc_toolbar.test.mjs` | M | 72bddd51 | greenjobs GRE-5 B: gate editor formatting on a provenance mark, not markup shape |
| `tests/greenjobs_redesign/platform/delivery_alert_label_h20.test.mjs` | A | ea79aec2 | greenjobs: delivery-failure alert names the mail kind, shows the provider status, promises |
| `tests/greenjobs_redesign/platform/employer_0010.test.mjs` | M | 3f5e336a | GreenJobs: folder add requires a visible CV and active CV access (P2-17, P2-18) |
| `tests/greenjobs_redesign/platform/employer_applications.test.mjs` | M | b6f5e6a9 a03ff5ee | fix(greenjobs): show 'No CV' on the applicants page when an application has no files (J2-A |
| `tests/greenjobs_redesign/platform/folder_cv_gate.test.mjs` | A | c40ed6d2 05473460 3f5e336a | GreenJobs: folder add requires a visible CV and active CV access (P2-17, P2-18) |
| `tests/greenjobs_redesign/platform/footer_linkedin.test.mjs` | M | f4bfd8bb | greenjobs: Rashieda 11 Dec requests 1, 5, 6, 7 (LinkedIn company page, network and B Corp  |
| `tests/greenjobs_redesign/platform/qa_2026_11_22.test.mjs` | M | 3cad4fd6 | greenjobs: a 304 passes the security-header wrapper untouched (refresh no longer blanks Wo |
| `tests/greenjobs_redesign/platform/sanitise.test.mjs` | M | 72bddd51 da71e0cb | greenjobs: editor-written descriptions keep bold lines and headings (GRE-5 defect B) |
| `tests/greenjobs_redesign/platform/signin_405_switch.test.mjs` | A | 456891bb 283c0ea2 3f745b50 | greenjobs P0: country switch and cross-edition links go to the other domain (sign-in 405) **(also changed by this candidate)** |
| `tests/greenjobs_redesign/platform/staging_gj_no_access.test.mjs` | M | cdc17371 | test(greenjobs): staging-gj smoke token id follows wrangler.toml (77fce935...cdaa9.access) |
| `tests/greenjobs_redesign/platform/wrong_edition_redirect.test.mjs` | A | 456891bb 283c0ea2 5ca6089a | greenjobs P0 containment: route the other edition's path on each www host to the Worker, r **(also changed by this candidate)** |
| `tests/greenjobs_redesign/platform/wrong_edition_token.test.mjs` | A | 2435e0c7 | GreenJobs sign-in (S): wrong-edition redirect never carries a sign-in token across domains **(also changed by this candidate)** |
| `tests/greenjobs_redesign/quick_match_privacy.test.mjs` | A | 39a1448a 584cc2ee 62a5b280 5dded150 | fix: quick match keeps CV text on device |
| `tests/greenjobs_redesign/smoke/test_pipeline_hardening.py` | M | cdc17371 | test(greenjobs): staging-gj smoke token id follows wrangler.toml (77fce935...cdaa9.access) |
| `tests/greenjobs_redesign/smoke/test_release.py` | M | 8a7ec16f | release(greenjobs): small-fixes branch with main's hardened release tooling |
| `tests/greenjobs_redesign/smoke/test_release_first_deploy.py` | M | 456891bb 283c0ea2 8a7ec16f 47a26ba8 | greenjobs: narrow the wrong-edition redirect to board hosts; route count 68 (14 Dec P0 sig **(also changed by this candidate)** |
| `tests/greenjobs_redesign/smoke/test_staging_gj.py` | M | cdc17371 | test(greenjobs): staging-gj smoke token id follows wrangler.toml (77fce935...cdaa9.access) |
| `tests/greenjobs_redesign/test_brand_live.py` | M | ae11dd07 f4bfd8bb | greenjobs: Rashieda 11 Dec requests 1, 5, 6, 7 (LinkedIn company page, network and B Corp  |
| `tests/greenjobs_redesign/test_build.py` | M | 1bfed118 5dded150 f4bfd8bb | greenjobs: Rashieda 11 Dec requests 1, 5, 6, 7 (LinkedIn company page, network and B Corp  |
| `tests/greenjobs_redesign/test_sanitise_r2.py` | M | 72bddd51 da71e0cb | greenjobs: editor-written descriptions keep bold lines and headings (GRE-5 defect B) |
| `tests/greenjobs_redesign/verify_browser.mjs` | M | 5dded150 | fix: quick match keeps CV text on device |

## 4. Hunk reconciliation: main 83aaf774, 14c3cb67, c3b3ca84 against e1dedc33 and revert 283c0ea2 [exec]

Background [src]:
- The release branch already carried the same three changes as `3f745b50`, `5ca6089a` and `47a26ba8`. Revert `283c0ea2` (15 Dec) removed them.
- Main `1eb3b08b` records the operator's 15 Dec decision: "405 routing out" of that release.
- On main, no commit after `c3b3ca84` touches these files except `717a53cb`, which documents the staging token and is unrelated.

Method:
1. Cherry-pick `83aaf774`.
2. Then apply `14c3cb67` and `c3b3ca84` with `-n`.
3. Resolve the conflicts.
4. Restore `deliverables/` from HEAD.

| Hunk | Decision | Reason |
|---|---|---|
| 83aaf774 `accounts/routes.js` import line | kept, merged | The conflict was resolved to `import { edOrigins, idOfSlug, slugOf } from '../routes/board.js';`. Main's `isLive` import is dropped because the release branch removed `isLive` and nothing uses it there. |
| 83aaf774 `accounts/routes.js` htmlPage `edOrigins`, dashboard `jobRoot` | kept | This is the functional fix for the switch and links on the sign-in and account pages. |
| 83aaf774 `formpage.js` `edOrigins` | kept | Without it, the no-JS POST result page keeps the broken switch. |
| 83aaf774 `routes/applications.js` import, `jobRoot`, `edOrigins` | kept | Signed-in pages: the switch and other-edition job links. |
| 83aaf774 `signin_405_switch.test.mjs` | kept | This test covers the fix. |
| 14c3cb67 `index.js` `wrongEditionRedirect` plus call after `twinRedirect` | kept | Routing correction: a stale cross-edition URL (bookmark, cached page) reaches the right host instead of the Pages copy that returns 405. |
| 14c3cb67 `wrangler.toml` two routes plus comment | kept | Without the routes, the Worker never sees `www.<zone>/<other>/*`. |
| 14c3cb67 `wrong_edition_redirect.test.mjs`, route count 66 to 68 | kept | Tests for the above. |
| c3b3ca84 `if (!isBoardHost(env, url.hostname)) return null;` | kept | Later regression fix: no redirect on non-board hosts (workers.dev, tests). |
| c3b3ca84 test and route-count updates | kept | Tests for the regression fix. |
| All three: `qa/MASTER_OPEN_ITEMS.md`, `qa/MISTAKES_LEDGER.md`, `qa/INCIDENT_2026-12-14_signin_405.md` | dropped | Register and documentation edits only, outside the candidate-preparation scope. They are not functional. |

Residual difference against main `c3b3ca84` for the 8 kept files, base drift only:
- `routes.js`: 4 lines, the `isLive` helper versus the inline live check on the release branch.
- `applications.js`: 2 lines, the "No CV" row from `b6f5e6a9`, which is on the release branch.
- `wrangler.toml`: 4 lines, the staging `ACCESS_SERVICE_TOKEN_IDS` documentation from `717a53cb`.
- The other 5 files: 0 lines.

Against the pre-revert tree `283c0ea2^`, the extra lines in `index.js` and `routes.js` are main's staff-erasure feature, which is not in Release A.

S2 (new) is the smallest fix for the token finding in section 5.

## 5. RED/GREEN [exec]

Command: `node --no-warnings --test <files>`, Node v22.23.5. A RED run uses the earlier tree with the new test files added.

| Tree | Tests | Exit | Tests / pass / fail | Failing test names |
|---|---|---|---|---|
| e1dedc33 + S1 tests | `signin_405_switch`, `wrong_edition_redirect` | 1 | 10 / 2 / 8 | "account (sign-in) page: the edition switch goes to the other edition's own host"; "form result page (no-JS POST)..."; "signed-in pages: applications switch and other-edition job links..."; "GET/HEAD of the other edition on a www host: 301..."; "POST (stale sign-in / register form)...303..."; "apex host: the twin hop..."; "no CANONICAL_ORIGIN, or the target is this host: no redirect (no loop)" (`wrongEditionRedirect is not a function`); "production routes send the other edition's path..." |
| e1dedc33 | `test_release_first_deploy.py` (route count 68) | 1 | 1 failed, 6 passed, 35 deselected | the route-count case |
| 456891bb (S1) | the two files above | 0 | 10 / 10 / 0 | none |
| 456891bb (S1) | `test_release_first_deploy.py` | 0 | 42 passed | none |
| 456891bb (S1) + S2 test | `wrong_edition_token` | 1 | 2 / 1 / 1 | "token-bearing GET/HEAD on the other edition: 302 no-store, token never in Location (both directions)" |
| 2435e0c7 (S2) | all three files | 0 | 12 / 12 / 0 | none |

Bidirectional harness probe, `scratchpad/a2probe/dir_probe.mjs` (Worker `route()` in Node, production-shaped env). It checks 4 items per direction, 8 in total.

| Direction | e1dedc33 | Candidate |
|---|---|---|
| IE to UK | exit 1, 4/4 FAIL. The switch links to `https://www.greenjobs.ie/uk/index.html`; GET and POST of `www.greenjobs.ie/uk/account/...` return 404 in the harness | exit 0, 4/4 PASS. The switch links to `https://www.greenjobs.co.uk/uk/index.html`; GET returns 301 to `https://www.greenjobs.co.uk/uk/account/`; POST sign-in returns 303 to the same |
| UK to IE | exit 1, 4/4 FAIL (mirror of IE to UK) | exit 0, 4/4 PASS (mirror of IE to UK) |

The harness does not exercise Cloudflare route matching or Pages: [not verified] on real staging or production.

## 6. Routing and security review [src]: source reading only, not proof of Cloudflare route execution

Request order in `route()`:
1. `siteForHost`
2. `twinRedirect` (apex to www)
3. `wrongEditionRedirect`
4. logos, admin import, mail events, employer, admin, OPTIONS
5. R3-2 non-board-host 301
6. account
7. export
8. legacy `.asp` 301
9. trailing-slash 301
10. board rendering

**`wrongEditionRedirect` fires only when all of these hold:**
1. The first path segment is `ie` or `uk` and differs from the host's site.
2. `CANONICAL_ORIGIN_<OTHER>` is set.
3. The host is a board host. `isBoardHost` ignores `www.`.
4. The target hostname differs from the request host, so there is no loop.

| Input | Result |
|---|---|
| www host, other edition, GET/HEAD, no `t` | 301 to the same path and query on the other origin, `public, max-age=3600` |
| www host, other edition, GET/HEAD, with `?t=` (S2) | 302 to `<origin>/<seg>/account/` (account paths) or `<origin>/<seg>/`, `no-store`, `Referrer-Policy: no-referrer`; the query is dropped |
| www host, other edition, POST and every other method | 303 to `<origin>/<seg>/account/` or home, `no-store`; nothing is replayed |
| apex host | `twinRedirect` 301/308 to www first, then the row above |
| `workers.dev` | not a board host, so no wrong-edition redirect; the R3-2 staging 301 applies |
| `pages.dev` staging | board host; redirects to the other `pages.dev` origin |
| `/api/...`, `/jobs/...asp`, `/admin` | untouched; the first segment is not `ie` or `uk` |
| `/<other>/jobs/...`, `/<other>/guides/...` | 301 to the same path |
| `/<other>` (no slash) | the Worker would redirect, but `www.<zone>/<other>/*` probably does not match a bare `/<other>`, so it goes to Pages [not verified] |
| trailing slash | the redirect keeps the path as given; the slash 301 runs later on the target |

**Route patterns:**
- `www.greenjobs.ie/uk/*` and `www.greenjobs.co.uk/ie/*` match `/<other>/` and everything below it on the www host.
- The apex `greenjobs.ie/*` and `greenjobs.co.uk/*` catch-alls already covered the apex twins.
- Total production routes: 68.

**Token exposure finding: FOUND and FIXED in S2.**
- Before S2: `GET https://www.greenjobs.ie/uk/account/verify?t=<token>` returned a 301 with `public, max-age=3600` and `Location: https://www.greenjobs.co.uk/uk/account/verify?t=<token>`. That is a cacheable cross-origin redirect carrying the sign-in token.
- After S2: a 302 with no-store and no-referrer, and the token dropped. The test is `wrong_edition_token.test.mjs`, RED then GREEN as in section 5.
- Tokens are minted only on the correct edition's canonical origin (`accountOrigin`), so a wrong-edition token URL needs a hand-edited or mis-pasted link.

**Residual risks: pre-existing, outside this scope, not changed.**
1. `twinRedirect`, apex to www: 301/308 with `public, max-age=3600`, query kept, including `?t=`. The redirect stays on the same registrable domain, and tokens are never minted on the apex.
2. R3-2 staging `workers.dev` to `pages.dev`: 301, `public, max-age=300`, query kept. Staging only.
3. Bare `/<other>` without a slash may still be served by Pages [not verified].

**Rollback and cached 301s:**
- Worker redirects are returned before `cached()`, so the edge cache does not store them. A Worker rollback takes effect at the edge at once.
- Browsers and shared caches may replay a token-free 301 for up to 1 hour (`max-age=3600`). Its target is the correct edition's own URL, so the replay is harmless as long as `CANONICAL_ORIGIN_*` was correct.
- Token URLs never get a cacheable redirect after S2.

## 7. Typography (T) [exec]

**Change** (CSS only, `styles.css`, +5 / -2):
- `.sect .n small`: 0.80 to 0.85rem
- `.count small`: unsized, now `var(--small)` = 0.9rem
- `.check small`: now `var(--tiny)` = 0.85rem
- the two inline filter hints in `jobs.html` (0.78 and 0.80rem): `var(--tiny)` through a scoped attribute selector

**Why it is the smallest correct change:**
- Editing the `jobs.html` inline values would mean regenerating the Worker-embedded `site_assets.gen.js`, adding a Worker bundle change.
- The selector matches exactly the 2 inline hints. A grep of templates and JS finds no other `font-size:.78rem` or `font-size:.8rem`.

**Method:**
- Build with `build_site.py --edition both --data-fixture _fixture.json` for e1dedc33 and the candidate.
- Serve locally and measure in Playwright Chromium.
- Matrix: IE/UK × light/dark × 1280/390 × home and jobs = 16 page states per tree.
- Search suggestions: type "eco" into the home search box.
- Script: `scratchpad/a2probe/typo_measure.mjs`. Raw data: `scratchpad/a2_typo_{base,new}.json`.

Values are rem font-size / rem line-height, with the elements merged across all 16 states.

| Element | e1dedc33 | Candidate | Rule |
|---|---|---|---|
| Home section count label `.sect .n small` (44) | 0.80 / 1.04 | **0.85 / 1.105** | small text, 3 sizes: fixed |
| Jobs result count `.count small` (8) | 0.938 / 1.5 (1280), 0.842 / 1.348 (390) | **0.90 / 1.44** | fixed |
| Jobs filter checkbox hint `.check small` (4) | 0.75 / 1.2 | **0.85 / 1.36** | fixed |
| Jobs salary hint, inline 0.78rem (4) | 0.78 / 1.248 | **0.85 / 1.36** | fixed |
| Jobs Ctrl K hint, inline 0.80rem (4) | 0.80 / 1.28 | **0.85 / 1.36** | fixed |
| Search suggestion row `.ta button` (24) | 0.95 / 1.52 | 0.95 / 1.52 | rule 4, 0.95rem: **PASS (now measured)** |
| Suggestion detail `.ta button small` (24) | 0.85 / 1.36 | 0.85 / 1.36 | on a small size |
| Suggestion type label `.ta__k` (24) | 0.70 / 1.12 | 0.70 / 1.12 | fixed-width (52px) keyboard/type label, exempt |
| Nav `.nav a` (48, desktop only) | 0.95 / 1.52 | 0.95 / 1.52 | rule 1: PASS |
| Buttons `.btn` | 0.98 / 1.568 (56); `btn--sm` 0.90 (24); cookie buttons 0.85 (16) | same | rule 2: PASS, as the scope trace recorded |
| Large buttons | 1.05 / 1.68 (8), 1.08 / 1.728 (4) | same | rule 3: PASS |
| Section H2 | 3.6 / 3.672 (1280), 2.0 / 2.04 (390) | same | rule 6: one size per width |
| H1 | 4.66 (home 1280), 3.96 (jobs 1280), 2.582 / 2.2 (390) | same | page titles, not in the rules |

- **Off-size scan:** every visible text element between 0.68 and 1.1rem that is not on 0.85, 0.9 or 1.0, not on a rule size (0.95, 0.98, 1.05, 1.08) and not chart text. e1dedc33 has 272 element-states; the candidate has 208. The 64 removed are exactly the 5 targets above.
- **Overflow:** `scrollWidth > clientWidth` on the page holds in 0 of 16 states on both trees. Measured elements with clipped overflow: 0 on both trees.
- **Light/dark:** sizes and off-size lists are identical in all 8 pairs.

**Declarations still off size, classified:**

| Declaration | Size | Class | Reason |
|---|---|---|---|
| `.nav a` | 0.95 | intentional | rule 1 |
| `.nav a` at 1024 to 1239px | 0.80 | intentional (exempt) | narrow-desktop nav, one of the 5 recorded exemptions |
| `.btn` / `.btn--big` / `.search .btn` / `.job__aside .btn--lime` | 0.98 / 1.08 / 1.05 / 1.05 | intentional | rules 2 and 3 |
| `.btn--sm` 0.90, cookie buttons 0.85 | 0.90 / 0.85 | intentional | already on small sizes; the scope trace records rule 2 as PASS |
| `.search .field label` | 0.72 | intentional (exempt) | search field label, recorded exemption |
| `.ta button` | 0.95 | intentional | rule 4 |
| `.ta .ta__k`, `.kbd`, `.pal__list .k` | 0.70 / 0.72 / 0.68 | intentional (exempt) | fixed-width keyboard and type labels, recorded exemptions |
| `.cmp td::before` | 0.72 | intentional (exempt) | table tick, recorded exemption |
| `.opt .k` | 0.80 | intentional | glyph in a 30px key badge, not running text |
| `.emp .mono` | 1.10 | intentional | monogram glyph |
| `.fig`, `.treemap`, `.fit__tick`, `.sits` | various | intentional | chart text, which the rules say not to touch |
| `.dash__tag` | 0.78 | out of scope | staff dashboard, not a public page |
| hero eyebrow `clamp(.95rem, ..., 1.1rem)` | 1.10 at 1280 | intentional | range edge; the 13 Dec audit did not count it |
| body text at 390 | 1.011 | intentional | `--body` clamp token (running text, not small text) |
| `.alertbox` / `.q` / `.tile h2` | 2.4 (1.6 at 390) | intentional | box headings set to one shared size on 13 Dec (`45f3d129`); not section headings |
| `.emp__sub` H2 | 1.2 | intentional | sub-heading range 1.2 to 1.35, which rule 7 says not to touch |
| jobs rail "Filters" H2 | 1.0 | out of scope | filter panel label, not a page section heading; unchanged since production |
| `.ask h2` 2.2rem, `job.html` "Similar roles" inline 2.2rem | 2.2 | out of scope | job and ask pages were not in the 13 Dec measurement set; left unchanged [not verified against the rule] |
| em/pt declarations (print) | - | out of scope | print styles |

**Verdict:**
- Rule 5 (small text): **PASS**. The 13 elements that were off size are now 0; only exemptions and range-edge items remain.
- Rule 4: **PASS**, now measured.
- Rules 1, 2, 3, 7 and 8: unchanged PASS.
- Rule 6: unchanged, PASS with the one recorded box-heading exception.
- The client's literal "two or three sizes" is still not met, and the register never promised it.
- Measured at 1280 and 390, not 1440. At 390 the jobs filter hints sit inside the closed filter sheet, so the same CSS applies but they were not measured visible.

## 8. Offline suites on the candidate tree 48666255 [exec]

At this SHA the Worker suite runs under `node --test`. The release branch has no vitest script and no vitest devDependencies (`greenjobs_ci.yml` lines 38-41), so the CI job named "worker-vitest" is the node suite here.

| Suite | Command | Exit | Result |
|---|---|---|---|
| Full offline pack | `bash deliverables/greenjobs_migration_2026-11-06/build/run_tests.sh` | 0 | "ALL GREEN"; per-step results in the rows below |
| Worker unit tests, BDD and D1 board, the full `tests/greenjobs_redesign/platform/*.test.mjs` glob (pack step 3) | `node --no-warnings --test` | 0 (pack) | 767 tests: 765 pass, 0 fail, 2 skipped. Both skips are production-corpus sweeps that need `EDITOR_CORPUS` / `RENDER_CORPUS` exports and are skipped by design. |
| Front-end JS units (pack step 3b) | `node --test live/dashboard/api` | 0 (pack) | 31 / 31 |
| Python, pack steps 2, 2b, 4 and 5 | pytest groups | 0 (pack) | 335 passed (step 2); 389 passed (step 4); 305 passed (step 5); `test_build.py` Unit+Integration 1373 passed / 0 failed; dashboard DOM 15 passed; 25 passed |
| Python, the whole `tests/greenjobs_redesign` tree | `python3 -m pytest -q tests/greenjobs_redesign` | 1 | 1354 passed, 1 failed |
| Embedded templates in sync | `platform_worker/tools/export_site_assets.py --check` | 0 | "site_assets.gen.js matches the redesign templates" |

**The one pytest failure is pre-existing and not caused by this candidate.**
- Failing test: `test_release_count_gate.py::test_release_refuses_execute_without_results`.
- It fails the same way on e1dedc33 when run alone: 1 failed, 20 passed.
- The deploy tooling and this test are byte-identical between e1dedc33 and the candidate.
- Cause: `release.py`'s "production --execute only in GitHub Actions (GITHUB_ENVIRONMENT=production)" guard refuses first, so the expected `--matrix-results` message never prints.
- The test file is not in the mandatory pack and depends on the environment. Per scope it was not edited.

**Push** [exec]: `git push -u origin claude/gj-release-a-signin-a6` succeeded on the first try. The remote ref is `48666255283c8da65ef47ccb39f7f55ec35f4629`. No PR was opened, no workflow dispatched, nothing deployed and no email sent.

## 9. Gate impact [exec]

**How it was run:**
- Gate script: `python3 execution/gtm_client_workflows/greenjobs_redesign/deploy/release_count_gate.py impact --base 78e6043442f9cbf7f1006c4da947539b3171d960 --sha <sha> --payload-dir <candidate worktree>`.
- The `impact` subcommand exists only in the main checkout's copy of the gate. The release-branch copy has only the 97/97 count CLI.
- The gate was run offline and read-only, and was not edited.
- Raw output: `scratchpad/a2_impact_e1dedc33.json` and `scratchpad/a2_impact_48666255.json`.

| | e1dedc33 | Candidate 48666255 |
|---|---|---|
| Exit / verdict | 1 / FAIL | 1 / FAIL |
| Files mapped | 36 | 39 (+`accounts/routes.js` and `formpage.js`, both mapped to accounts_signin, +`index.js` mapped to routing) |
| Capabilities touched | 15: accounts_signin, apply, ci_config, employer_console, mail, pages_build, public_board, release_tooling, rendering_sanitisation, routing, security_headers, site_assets, staff_admin, validation, worker_config | the same 15 (0 added, 0 removed) |
| Required cases | 88 | 88 (0 added, 0 removed) |
| Baseline cases | 15 | 15 |
| Blocking items | 4 | the same 4 |

The 4 blocking items are identical on both SHAs, so they are pre-existing:
1. accounts_signin: the tests cannot vouch for it, because `platform_worker/test/auth.test.mjs` and `staff_positive.test.mjs` are absent at this SHA.
2. ci_config changed (`greenjobs_ci.yml`, `run_tests.sh`), already changed at e1dedc33.
3. routing: the tests cannot vouch for it, because `tests/greenjobs_redesign/security/security_routes.test.mjs` is absent.
4. staff_admin: the tests cannot vouch for it, because `admin_auth_bypass.test.mjs` is absent.

These items come from the main-branch gate expecting tests that exist on main but not on the release branch. This candidate adds no blocking item and no required case.

## 10. Not verified

1. Behaviour on real Cloudflare: route matching for the two new routes, the bare `/<other>` without a slash, and Pages fallthrough. The harness and source reading only cover the Worker.
2. Staging and production render after deploy: nothing was deployed.
3. Typography at 1440 wide, and on pages outside home and jobs (job, ask, employers, account).
4. Whether CI on GitHub passes on the pushed branch: no workflow was dispatched, and I did not watch push-triggered runs, if any.
