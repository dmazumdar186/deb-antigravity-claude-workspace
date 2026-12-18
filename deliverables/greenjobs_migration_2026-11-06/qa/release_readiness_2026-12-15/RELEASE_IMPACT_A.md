# Release 4b26384: impact assessment and critical path (15 Dec 2026)

Baseline: production runs `78e6043` (Cloudflare, read-only check 15 Dec). The release `4b26384` is a linear descendant of it.
The diff is 72 files. 19 of them are runtime product files (+1069/−94). There is no D1 migration and no production
`wrangler.toml` change, so rolling back the Worker and Pages restores the baseline completely.
PR #76 (the 97-case contract) is not approved and is not used here.

## 1. What the release can affect

| # | Capability (customer journey) | Files changed | Automated evidence that already passed on this exact SHA |
|---|---|---|---|
| 1 | Candidate applies, and the employer receives the application email (core revenue path) | `mail.js` (new HTML and text layout), `routes/apply.js` (SELECT adds `submitted_at` and the `job_ref` subquery on `job_strategies_meta`, migration 0009) | CI `tests`: `application_email_ticket176.test.mjs` runs the real apply route on SQLite built from `schema.sql` plus every migration, and covers hostile input, no CV and a null date. Staging smoke run 49549912973 (68 PASS, 0 FAIL, 0 SKIP, sha 4b26384): `browser_apply[ie/uk]` and `browser_apply_cv` submit the on-page form, CV included, to the deployed release Worker with DRY_RUN on, which runs the new SQL and builds the new email. |
| 2 | Delivery-failure alert to ops | `mail.js` (`buildAlertEmail` label, provider HTTP status) | `delivery_alert_label_h20.test.mjs`. The `{reason}` ledger row shape is unchanged and pinned. |
| 3 | Employer edits a job description (GRE-5) | `render/sanitise.js`, `routes/console.js`, `validate.js`, `build_site.py` (`<!--gje-->` provenance mark) | `sanitise.test.mjs` frozen golden (`fixtures/sanitise_golden_seed.json.gz`): all 362 seeded descriptions (170 D1, 192 feed) render byte-identical to the pre-fix base. `console_desc_editor_browser.test.mjs` runs in a real browser. The mark is only added on an edited Save. |
| 4 | Staff erase a candidate (GRE-11, new) | `accounts/erase.js` (new), `index.js` (POST route, `auth.kind !== 'staff'` returns 403), `accounts/routes.js` (`deleteAccount` gains `opts`, default `{}`) | `staff_erase.test.mjs` has 12 test blocks, 2 of them parameterised: 401 and 403 for non-staff and for service tokens, CSRF, wrong tenant returns 404 and touches nothing, cross-site and ambiguous matches refused, signed and expiring token, PII swept, a re-run is a no-op, 503s write nothing. The candidate self-delete path is unchanged (`accounts.test.mjs:357`, `legacy_auth_mail.test.mjs:252`). |
| 5 | Every Worker page on a browser refresh | `security_headers.js` (a 304 passes through untouched) | Staging matrix J6-SEC-001 and J6-SEC-002 PASS. Smoke `security_headers[board/worker:ie/uk]` and `html_cache`/`asset_cache` PASS. |
| 6 | Header, footer, board logos, sector redirects (static) | `build_site.py`, `render/pages.js`, `ops/common.py`, `bulk_redirects.json` (8 targets gain `?board=`), `site_assets.gen.js`, `validate_site.py` (CSS budget +2 KB) | `board_logos_h10`, `footer_linkedin`, `test_build.py`, `test_redirect_targets_resolve.py`, `test_brand_live.py`. Smoke `redirects[ie/uk]` (20/20 each), `board_list` and `browser_layout` (0 overflow) PASS. Matrix J6-SANITY-001/002 and J6-UX-001/002 PASS. |
| 7 | Quick Match keeps the CV on the device (privacy fix) | site JS | `quick_match_privacy.test.mjs` runs in a real browser with `GREENJOBS_REQUIRE_BROWSER=1` inside CI `tests`. |
| — | Staging-only Access token ID, release tooling (`release.py`, `cloud_release.sh`, CI yml) | `wrangler.toml` (staging sections only), `deploy/` | None needed. Production runs main's tooling, not the release's (tooling and payload are separate, 15 Dec). |

CI on `4b26384` passed all 4 jobs that exist at that SHA: `python-pytest`, `tests`, `sast` and Cloudflare Pages.
`worker-vitest`, `journeys` and `security-tenant-isolation` do not exist at this SHA because their targets are main-only (the yml header records this).
Tenant isolation is still checked live: staging J2-ISOLATION-001 and -002 PASS, and the erase tests include wrong-tenant cases.

**Unchanged by this release:** sign-in, staff authentication, Access validation, company and credit management, the applicants page,
alerts, registration, rate limits and imports. The sign-in 405 hotfix was reverted (283c0ea). The release neither fixes
nor worsens the wrong-edition 405 (see C3).

## 2. Remaining safety gaps (genuine, none blocking)

1. **The provider has not yet accepted the new HTML application email live.** Staging runs DRY_RUN, so it never calls the provider.
   - The existing guard still applies: a provider failure raises an alert, and the cron retries every 10 minutes for 48 hours.
   - Fix: automated in B1 (provider status by message ID). This has no dependency on today's promote.
2. **The erase route has never run on a deployed Worker.** Doing so needs a staff identity on staging (B2).
   - The route is new and opt-in. It does nothing until staff call it, and real-candidate use (GRE-11) still needs a separate authorization.

## 3. Criteria that block today with no dependency on the diff

The current gate needs all 93 pre_deploy cases to PASS. Today 30 pass. The other 63 break down as follows:

| Group | Count | Dependency on the diff |
|---|---|---|
| NOT-BUILT (features that do not exist: reports, banners, card payments x2, multi-region, documents, staff create company) | 9 | None. They cannot pass in any maintenance release. |
| NOT_AUTOMATED (need a real inbox) | 16 | None except J3-ALERTS-002 and J6-EMAIL-001. Their changed path is covered by row 1 above. |
| BLOCKED staging_write and live_ro runners | 32 | None except J1-POST-003, J2-JOBS-001 (editor, row 3) and J3-PROFILE-002 (self-delete unchanged, row 4). |
| FAIL J1-SIGNIN-007/012, J1-ACCOUNTS-007, J1-PERM-001 (need a staff Access identity) | 4 | None. Staff authentication is unchanged. |
| FAIL J2-APPS-002 (no-CV label on the applicants page) | 1 | None. `applications.js` is not in the diff. This is a product gap (C1). |
| FAIL J6-REGR-001 (no daily production regression) | 1 | None. It is a process obligation (B4). |

Result: 0 of the 63 has a demonstrated dependency on the diff without passing automated coverage. The release cannot pass the
current rule, and no release can, because 9 of the cases are unbuilt features. Removing no criterion: all 97 stay in the
register. The change is only which cases block a maintenance release.

## 4. A fully automated path is achievable

It needs no manual QA, no waivers and no production writes. It needs one policy approval:

- **Rule (proposed, not implemented):** a maintenance release is blocked by:
  - (a) CI on the exact SHA
  - (b) the full staging smoke with 0 FAIL and 0 SKIP
  - (c) the baseline safety set, which must PASS on staging: J2-ISOLATION-001/002, J6-SEC-001/002, J6-SANITY-001/002, J6-SMOKE-002, J1-PERM-002..004, J2-APPS-001, J3-SEARCH-001/002/004, J6-PERF-001 (all 15 PASS on run 49549912973)
  - (d) every case mapped to a changed file, which must be PASS or covered by a named automated test that ran on the SHA (the rows in section 1)
  - (e) the promote's read-only production smoke with automatic Worker and Pages rollback (already in `greenjobs_promote.yml`)
- Every other case is still run and recorded on each release as a trend, never silently dropped. The case-to-file map is code, checked in CI.

## 5. Critical path (only the genuine blockers)

| Step | Owner | Evidence and action | Depends on | Time |
|---|---|---|---|---|
| 1 | Operator | Approve or reject the section 4 rule (a material release-policy change) | — | 5 min |
| 2 | Claude | Implement it in `release_count_gate.py` (main tooling) with a changed-file to case map, tests, 2 audit rounds, PR, CI, merge | 1 | 3 h |
| 3 | Claude | Re-dispatch `greenjobs-cd-staging` for 4b26384. The current evidence expires on 16 Dec at 13:37Z. | 2 | 30 min |
| 4 | Operator | Authorize the promote, then approve the GitHub `production` environment (it returns 403 to this session, so its reviewers and secrets cannot be checked from here) | 3 | 5 min |
| 5 | Claude | Dispatch `greenjobs-promote`: smoke, then automatic rollback on failure, then the R2 record | 4 | 20 min |

- **Operator time:** 10 minutes.
- **Wall-clock time:** about 4 hours after step 1. The operator is unavailable on 16 Dec, so if step 1 lands after about 16:30 CET today, the earliest promote is 17 Dec.

## B. Permanent automated assurance (design; each item needs approval before it goes live)

| # | Replaces | Mechanism | Build |
|---|---|---|---|
| B1 | 16 inbox cases and 3 production-only cases | Look up each mail's delivery status at the provider using the message ID in the Worker's mail ledger. On staging, a staging-only DRY_RUN outbox table, readable only through the existing staging Access token, gives the runner codes and links without any inbox. | 1 day |
| B2 | 4 staff-identity FAILs | A staging-only staff service identity. A CI test asserts it is absent from the production `wrangler.toml` sections. This is a security control, so it needs explicit approval. | 0.5 day |
| B3 | 32 BLOCKED cases | Runners on the synthetic staging fixtures that already exist (seed folder, `example.invalid` addresses only) | 2–3 days |
| B4 | J6-REGR-001 (GRE-INT-33) | A daily scheduled production read-only smoke (the promote smoke in read-only mode) with alerts, recorded in the continuity register | 0.5 day |
| B5 | The all-93 rule | The section 4 rule as the standing policy | in step 2 |

## C. Product decisions (recorded only, not implemented in this release)

1. **J2-APPS-002:** a no-CV application shows an empty Files cell. It should say "No CV". This needs a wording and specification decision.
2. **Nine unbuilt features:** reports and CSV, banner self-service, card payments (J2-JOBS-006, J4-ONBOARD-003), multi-region posting, job documents and a reference field, and staff create company. Each needs a build-or-drop decision.
3. **Wrong-edition sign-in returns 405** (`INCIDENT_2026-12-14_signin_405.md`). The fix was reverted from this release. A separate hotfix release needs approval.
4. **GRE-11:** authorization to erase the real candidate, a retention period, and the client confirmation email.
