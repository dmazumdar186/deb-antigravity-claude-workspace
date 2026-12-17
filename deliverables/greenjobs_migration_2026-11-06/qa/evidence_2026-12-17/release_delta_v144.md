# GreenJobs release delta evidence (V1.4.4 brief), 17 Dec 2026

Read-only. Nothing pushed, committed, dispatched, sent or written to production. One authenticated GET-only dry run was made (section 4). No customer data copied.

Identities: production baseline `78e6043442f9cbf7f1006c4da947539b3171d960`; candidate `e1dedc33a18ce14dab0d729b308dfe1377094fd9` (`release/2026-12-15-small-fixes`); main `65d4a654`. Working tree used for reading: branch `claude/gj-gonogo-1215-1797357025` at `3f4cf2a5` (neither main nor the candidate; stated wherever it matters).

Paths: Q = `deliverables/greenjobs_migration_2026-11-06/qa/`, APP = `execution/gtm_client_workflows/greenjobs_redesign/`, T = `tests/greenjobs_redesign/`.

Labels: HISTORICAL-EXECUTION (HX), CURRENT-EXECUTION (CX, run in this task), SOURCE (SRC, read at the named commit), INFERRED (INF), NOT AVAILABLE (NA).

## 1. Parity: the 15 gaps of `Q/USER_IMPACT_DIFF_2026-11-21.md` at e1dedc33

Tally in the source file: 9 same, 17 changed on purpose, 15 gap. Status by source inspection only (`git show e1dedc33:path`); "corrected" means the code and a test exist at the candidate, not that it was seen working on staging or production.

| Gap | Status | Evidence at e1dedc33 | Label |
|---|---|---|---|
| X1 www routes | corrected | `APP/platform_worker/wrangler.toml:591-597` onward (32 `www.` patterns under `[env.production]`); `platform_worker/src/index.js:228,369`; `T/platform/routes.test.mjs:23-31` | SRC |
| X2 staging not on the production render path | corrected | `APP/deploy/pages_proxy/_worker.js:13` (`x-gj-render`); `APP/deploy/ENVIRONMENTS.md:296`; checklist U-X2 PASS was on the older staging host | SRC + HX |
| X3 unprefixed bulk redirects | corrected | `APP/ops/generated/bulk_redirects.json`: 1,292 targets = 670 `/ie` + 622 `/uk`, 0 unprefixed (counted over the candidate blob); `T/ops/test_redirect_targets_resolve.py:49-74` | SRC + CX (count) |
| J9 job alerts off | corrected | `wrangler.toml:733` `ALERTS_ENABLED = "1"`; `APP/deploy/release.py:197` | SRC |
| J12 returning members | corrected | `APP/ops/redirects.py:122-128`; `T/test_pages_files.py:123` | SRC |
| J14 county and employer filters | corrected | `APP/ops/common.py:72`; `APP/ops/redirects.py:87,96`; `T/ops/redirect_rules.test.mjs:12-14` | SRC |
| J16 RSS | corrected | `platform_worker/src/routes/board.js:356,377`; `T/platform/legacy_feed.test.mjs:10,36,46` | SRC |
| J17 contact and report a concern | corrected | `APP/ops/redirects.py:141-143`; templates `contact.html`, `report_concern.html` | SRC |
| A3 employer logos | corrected | `routes/board.js:103-106`; `T/platform/brand_featured.test.mjs:46` | SRC |
| A4 paid banners | corrected | `src/templates/_shell.html:49,83`; `platform_worker/src/render/brand.js:53`; `brand_featured.test.mjs:73`. Note: agreement line 63 lists paid advertising as not included, and banner management (J1-ACCOUNTS-005, -006) is NOT-BUILT | SRC |
| A5 featured jobs | corrected | `routes/board.js:53,106,118-119`; migration `0005_job_flags_featured.sql`; `brand_featured.test.mjs:104` | SRC |
| A7 credit balances | corrected | `platform_worker/src/accounts/entitlements.js:2,31,33`; `reconcile_accounts.py:70,141`; agreement line 41 | SRC |
| E3 Resend sending host | corrected | `APP/deploy/release.py:238-241`; `wrangler.toml:685-687`; `T/smoke/test_release_qa_2026_11_22.py:127` | SRC |
| O2 GA4 drop under consent | not proven | Disclosure text exists (`keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt:35`); checklist U-O2 is BLOCKED on the client's acceptance; no acceptance record found; whether that file was sent was not checked | SRC |
| O3 Search Console verification | corrected | `APP/ops/site_verification.json`; `build_site.py:3547,4537`; `T/test_analytics.py:74` | SRC |

Totals: corrected 14, approved difference 0, contractually excluded 0, unresolved 0, not proven 1 (O2). Intentional changes: 17 (count only).

## 2. A6 typography

Client words (from `Q/evidence_2026-12-17/release_a_scope_trace.md`, Gmail message `1a2651e3fccebcc5`, 11 Dec): "Font consistent throughout and use just two or three text sizes?"

Recorded 13 Dec rule (`Q/MASTER_OPEN_ITEMS.md`, H22, line 236 in the working tree; the line number differs at e1dedc33): "small text snapped to three sizes (0.85rem, 0.9rem, 1rem) and section headings to one size in styles.css; 5 fixed-width labels left as they were ... 4 declarations written as font shorthand were not snapped ... Correction 13 Dec (operator brief: no size reductions on buttons or navigation) ... 13 Dec, closed in code with no client question: small text on three sizes; section headings on one size; buttons and navigation keep their readable sizes".

Causes of the 13 off-size small-text elements the trace measured (mapping from measurement to source is INF; not re-rendered):

| Measured | Count | Cause at e1dedc33 |
|---|---|---|
| Home `small` 0.80rem | 9 | `deliverables/greenjobs_redesign_2026-09-22/src/css/styles.css:302` `.sect .n small` (font shorthand, `.8rem`) |
| Jobs `p.muted` 0.78rem | 1 | inline style in `src/templates/jobs.html:16`, not in styles.css |
| Jobs `p.muted` 0.80rem | 1 | inline style in `src/templates/jobs.html:24` |
| Jobs `small.muted` 0.75rem | 1 | `jobs.html:20`, `<small>` inside `.check` (`styles.css:227`), no size rule, browser default `smaller` |
| Jobs `small` 0.938rem | 1 | `styles.css:470` `.count small`, no font-size, browser default `smaller` |

Smallest diff: `/tmp/claude-0/s/254238327527/scratchpad/a6.patch` (styles.css only, 2 lines changed, 3 added; not applied to the repo). `git apply --check` against a scratch copy of the candidate CSS passed (CX). Not rendered in a browser, so the effect on the 13 elements is unverified. It uses one scoped `!important` attribute selector to override the two inline sizes.

Left out and flagged, needs a ruling: hero eyebrow 1.10rem x2 (`styles.css:251`); `.alertbox h2` up to 2.4rem (`styles.css:400`); shorthand declarations at `:391` (.62rem), `:652` (.8rem), `:996` (.78rem); inline `jobs.html:47` (1.1rem) and `_shell.html:46` (.95rem).

Capability paths: `APP/deploy/release_impact.json` does not exist at e1dedc33; read from the working tree. The CSS-only patch touches `capabilities/pages_build` through `deliverables/greenjobs_redesign_2026-09-22/src/**` (cases J6-UX-001, J6-UX-002; `deployed_by_promote: true`). Editing `jobs.html` instead would also touch `capabilities/site_assets` (the Worker embeds that template) and need a Worker deploy. Any patch creates a new candidate sha (new allowlist entry, trusted CI, one staging run).

## 3. Cross-country sign-in

1. Revert: `283c0ea2cb29ba2a53956dccba6e280cdb1095b9`, 15 Dec 2026 10:38:53 UTC. Message is only the default revert text (reverts merge `2411c20b`, back to `78e6043`); it states no reason. 10 files, 8 insertions, 370 deletions: `Q/INCIDENT_2026-12-14_signin_405.md`, `Q/MISTAKES_LEDGER.md`, `platform_worker/src/accounts/routes.js`, `src/formpage.js`, `src/index.js`, `src/routes/applications.js`, `wrangler.toml`, `T/platform/signin_405_switch.test.mjs`, `T/platform/wrong_edition_redirect.test.mjs`, `T/smoke/test_release_first_deploy.py`. (SRC)
2. Reason, from records and not from the commit: `Q/directives/MASTER_RELEASE_DIRECTIVE_2026-12-15.md:126-129` keeps "Multi-region authentication changes" and "Cross-country sign-in redesign" outside the maintenance release; `Q/release_readiness_2026-12-15/RELEASE_IMPACT_A.md:26` and `:93` ("The fix was reverted from this release. A separate hotfix release needs approval."). (SRC)
3. On main (65d4a654) as different commits, all 14 Dec: `83aaf774` (fix), `14c3cb67` (containment), `c3b3ca84` (narrowing), `d822f510` (incident report). The release-branch shas are not ancestors of main; the revert is not in main. (CX, `git merge-base`)
4. Re-landing reaches beyond accounts and auth: `src/index.js` (global routing, `wrongEditionRedirect`), `wrangler.toml` (2 new production routes, 80 to 82), `src/formpage.js`, `src/routes/applications.js`, and the unroute count in `test_release_first_deploy.py` (66 to 68). Diff candidate to main on those 6 files: 52 insertions, 11 deletions. (SRC)
5. Tests: `signin_405_switch.test.mjs` (4 tests), `wrong_edition_redirect.test.mjs`, the route count in `test_release_first_deploy.py`. H23 records red 1 pass / 3 fail on old code, green 4 / 0 on the fix, vitest 255 / 255 on 14 Dec (HX). None of these exist at the candidate.
6. Promised on 14 Dec: the only repo record is the trace (line 117) quoting the client update, Gmail `1a275c6587a1df2c`: "Sign-in: the country switch and links between the two sites now go to the right domain", listed among built items. No copy of the email body is in the repo; Gmail was not searched. (SRC, second-hand)

## 4. R20 / A5 redirect entries

1. The 2 entries, Cloudflare Bulk Redirect list `greenjobs_network_forwards` (8 items), as committed at e1dedc33 in `deliverables/greenjobs_migration_2026-11-06/build/dns/network_forward_map.json` and `APP/ops/generated/bulk_redirects.json` (SRC):
   - `conservationjobsuk.com/` to `https://www.greenjobs.co.uk/uk/jobs/?sector=Ecology%2C%20nature%20recovery%20%26%20biodiversity`
   - `ecologyjobsuk.com/` to the same URL
   Both 301, include_subdomains true, subpath_matching true.
2. Wanted (main and working tree, commit `91d3490c`, not in the candidate): the same URLs with `?board=conservationjobs&sector=...` and `?board=ecologyjobs&sector=...`.
3. Script: `APP/ops/sector_redirects.py` (identical on main and the working tree). Dry run is the default (GET only, writes a local plan file); writes need `--live --confirm-account-name NAME`; token env `GREENJOBS_CF_TOKEN`.
4. Dry run made in this task (CX, 17 Dec 15:10Z, existing token, plan written to the scratch directory): list `replace_items`, 8 items, rule `noop`, 0 refused, 0 warnings, "writes planned: 2". The change set names all 8 sector domains, not 2: main adds `board=` to every one of the 8 targets, and the script replaces the whole list in one call.
5. Exact command once authorised, run from a checkout of main: `python3 execution/gtm_client_workflows/greenjobs_redesign/ops/sector_redirects.py --phase list --live --confirm-account-name "<account name printed by the dry run>"`. Not run.
6. Not verified: the live target values themselves (the plan records the diff keys and the wanted values only); what the second planned write is; behaviour of `?board=` on production baseline 78e6043 (the register records 8 of 8 on staging at c40ed6d2 only).

## 5. Recovery

### (a) Split / parts backup (PR #81, merge `1d6aab3b`)

1. PR #81 is in main and not in the candidate (CX). It changes `APP/ops/d1_backup.py`, `d1_restore_drill.py`, `continuity_check.py` and adds `T/ops/test_backup_parts.py` (25 test functions, all with stubs: round trip at part boundaries, missing or corrupted part, tampered manifest, forged backup, legacy single object, split restore through the drill, re-run no-op). (SRC at 65d4a654)
2. Live evidence: none for the parts format. `Q/evidence/d1_restore_drill_2026-12-14.json` covers the single object `d1/2026-12-14.sql.gz` (288,266,373 bytes, 5,095,755 rows, 60 of 60 samples) and only that backup (HX). The register records backup run 50012053017 at 288,345,967 bytes, 91.67% of the ceiling (HX), which is over the 85% split threshold in main.
3. Smallest missing proof: one live backup that writes parts plus manifest (`greenjobs-backup` workflow, `workflow_dispatch`, runs `d1_backup.py --live`), then one restore of that key: `python3 APP/ops/d1_restore_drill.py --live --key d1/<date>.sql.gz --expect-sha256 <hex printed by the backup run>`. No workflow runs the restore drill (`greenjobs_backup.yml:6` names the command only). Neither was run here.

### (b) Release rollback for candidate e1dedc33

1. Offline tests at the candidate: `T/drill/test_release_crash_recovery.py` (15), `test_release_hardening.py` (22), `test_cloud_release_refused_promote.py` (3), `T/smoke/test_release.py` (52). `Q/autonomous_2026-12-11/12_release_recovery.md:5` states every Cloudflare, R2 and GitHub call was a stub; `:69` states rollback through `recover` was never exercised against Cloudflare. (SRC)
2. Executed drills: staging rollback drill of 22 to 23 Nov (`Q/ROLLBACK_DRILL_2026-11-22.md`, `Q/evidence/rollback_do_drill_2026-11-23.json`), on older code and the older staging hosts (HX). No rollback or recover has been executed for e1dedc33 or on the current staging pair.
3. Smallest missing proof: one staging roll back and roll forward of e1dedc33. Existing tool: `T/drill/rollback_drill.py --back RECORD --forward RECORD --uk-back VERSION --uk-forward VERSION --expect-back SHA --expect-forward SHA --execute` (staging only). Its hosts are hard-coded to the older staging Worker, so whether it can target the current staging pair unchanged is not verified.
4. Rollback targets on record: production `lkg.json` lives in R2 and could not be read here (`GREENJOBS_LEDGER_R2_API_TOKEN` is not in this environment): NA. The register records it as sha null, release_id bootstrap, with production on Worker version `e8e2b26b` at 78e6043 (HX, 17 Dec 10:02Z). Newest production deploy record in the repo: `evidence/promote_2026-12-06/deploy_record.json` (sha a8f794d4, previous Worker cfb532f5), older than the baseline.
5. LKG reconciliation in `release.py` (SRC): `bootstrap` writes `"sha": None` (candidate `:2214`, main `:2230`) and refuses when `lkg.json` exists. Main's maintenance gate rejects an LKG without a 40-hex sha (main `:2787-2792`). Main adds `reconcile_ledger_after_rollback` (`:2577`), which only puts `lkg.json` back after a successful rollback of the same run; the candidate's `release.py` lacks it, but promotes run with main's tooling. No command sets the sha to 78e6043; the code says to reconcile `lkg.json` by hand. Confirmed as the register states it.

## 6. CEC-01 draft: credential names only

GitHub secrets referenced by `.github/workflows/greenjobs_*.yml`, read at main 65d4a654. Purpose is from the name and the using step (INF) unless a script is named.

| Name | Location | Purpose | Used by |
|---|---|---|---|
| GREENJOBS_CF_TOKEN | GitHub secret; cloud env | Cloudflare API, GreenJobs account | cd_staging, promote; `ops/sector_redirects.py`, `ops/cf_zone_copy.py` |
| GREENJOBS_CF_TOKEN_B | GitHub secret; cloud env | second Cloudflare token | cd_staging, promote |
| GREENJOBS_LEDGER_R2_API_TOKEN | GitHub secret | release ledger in R2 | cd_staging, promote; `deploy/release_ledger_r2.py` |
| GREENJOBS_PROD_ACCESS_CLIENT_ID | GitHub secret | Access service token id, production canary smoke | promote |
| GREENJOBS_PROD_ACCESS_CLIENT_SECRET | GitHub secret | Access service token secret, production canary smoke | promote |
| GREENJOBS_PROD_BUILD_TOKEN | GitHub secret | production build | promote |
| GREENJOBS_PROD_CF_TOKEN | GitHub secret | production Cloudflare read and backup | backup (`ops/d1_backup.py`), monitor |
| GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID | GitHub secret | production account id | promote |
| GREENJOBS_PROD_CLOUDFLARE_API_TOKEN | GitHub secret | production deploy | promote (`deploy/release.py`) |
| GREENJOBS_STAGING_BUILD_TOKEN | GitHub secret; cloud env | staging build | cd_staging |
| GREENJOBS_STAGING_GJ_ACCESS_CLIENT_ID | GitHub secret; cloud env | Access service token id, staging smoke | cd_staging |
| GREENJOBS_STAGING_GJ_ACCESS_CLIENT_SECRET | GitHub secret | Access service token secret, staging smoke | cd_staging |
| GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID | GitHub secret | staging account id | cd_staging |
| GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN | GitHub secret | staging deploy | cd_staging |
| TELEGRAM_BOT_TOKEN | GitHub secret | failure alerts | backup, monitor |
| TELEGRAM_CHAT_ID | GitHub secret | failure alerts | backup, monitor |
| CLOUDFLARE_ACCOUNT_ID | cloud env; GitHub secret at e1dedc33 only | account id | cd_staging at the candidate; `T/drill/rollback_drill.py` |
| CLOUDFLARE_API_TOKEN | cloud env; GitHub secret at e1dedc33 only | Cloudflare API | cd_staging at the candidate; `T/drill/rollback_drill.py` |
| GREENJOBS_SMOKE_ACCESS_CLIENT_ID | cloud env; GitHub secret at e1dedc33 only | smoke Access id | cd_staging at the candidate; env name set in promote |
| GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET | cloud env; GitHub secret at e1dedc33 only | smoke Access secret | cd_staging at the candidate; env name set in promote |
| GREENJOBS_RESEND_TOKEN | cloud env | Resend API | user not traced |
| VERCEL_GREENJOBS_MIRROR_TOKEN | cloud env | Vercel mirror | user not traced |
| VERCEL_TOKEN | cloud env | Vercel API | user not traced |

Counts: 16 GitHub secret names at main, 16 at the candidate (4 differ), 11 matching names in the cloud environment. Whether each secret actually exists in GitHub was not checked.

## 7. Not verified

1. Nothing in section 1 was seen running on staging or production in this task.
2. A6 patch effect in a browser.
3. The 14 Dec client email body (trace quotation only).
4. Live redirect target values; `?board=` on the production baseline.
5. Production `lkg.json` content (no R2 token here).
6. Whether `T/drill/` and `T/ops/` suites run in CI (the `python-pytest` job runs `T/smoke` and three other files only; `run_tests.sh` was not read).
7. A parts-format backup or restore on live; a rollback of e1dedc33 anywhere.
