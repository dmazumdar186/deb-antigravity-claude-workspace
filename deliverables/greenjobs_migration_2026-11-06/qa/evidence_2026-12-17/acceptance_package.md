# GreenJobs acceptance package (candidate 11216ec vs production 78e6043)

Written 17 Dec 2026. Read-only: no repo edit, no push, no CI dispatch, no staging or production call. One GitHub read (`gh api .../commits/11216ec/check-runs`). Offline tests were run in the candidate worktree with bytecode and pytest cache disabled.
Labels: **V** = verified (path:line or command given). **I** = inferred.
Paths: `W` = `execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src`, `G` = `execution/gtm_client_workflows/greenjobs_redesign`, `T` = `tests/greenjobs_redesign`, `D` = `deliverables/greenjobs_redesign_2026-09-22`.

## A. Count validation

**Method (independent of ws_d, V).** ws_d took runner availability from an earlier analysis document. I derived it from the runner code itself: `/tmp/claude-0/s/254238327527/scratchpad/ap/recount.py` parses `G/matrix_signin.py` with `ast`, reads the three dispatch tables (`SIGNIN` 18 ids at :1038, `CI` 5 at :1458, `WRITE` 5 at :1716), follows calls to `staff_identity_blocked` (:394), and lists the `c_J*` methods of `G/matrix_run.py` (13). Classes then come from registry fields `phase`, `matrix_status`, `needs` in `tests/greenjobs_matrix/cases.json`.

| Class | ws_d | Recount | Result |
|---|---|---|---|
| Runnable on staging | 33 | 33 | match |
| Identity-dependent | 4 | 4 | match |
| NOT-BUILT | 9 (5 required) | 9 (5 required) | match |
| Production-only | 4 | 4 | match |
| No automated verifier | 47 | 47 | match |
| Total | 97 | 97 | match |

Same case ids in every class. Two cases needed a manual read because the script's first pass placed them differently (V):
1. J1-SIGNIN-012: raises `Failed` directly at `matrix_signin.py:418-424` rather than through `staff_identity_blocked`; it is identity-dependent (needs a non-staff Access login). Counted in the 4.
2. J1-POST-004: has a `WRITE` runner, but it ends in `raise Blocked(...)` when every check passes (`matrix_signin.py:1594-1618`), so it can never return PASS. Counted in the 47.

Required set for 11216ec (V, `python3 G/deploy/release_count_gate.py impact --base 78e6043 --sha 11216ec`, verdict FAIL, output `/tmp/claude-0/s/254238327527/scratchpad/ap/impact_11216ec.json`): 88 required pre-deploy cases, 15 of them baseline safety cases; 5 non-blocking trend (J2-JOBS-004, -005, -006, J4-ONBOARD-003, J3-PROFILE-002); 4 production-only. Impact blockers on 11216ec: test files absent at the SHA for `accounts_signin`, `routing`, `staff_admin`, and `ci_config` changed.

Per-case table (class, required or non-blocking, capability, evidence, remaining check), all 97: `/tmp/claude-0/s/254238327527/scratchpad/ap/table97.md`.

## B. The five required NOT-BUILT cases

Common facts (V):
- `git diff --stat 78e6043..11216ec -- W/accounts W/index.js W/auth.js W/render/brand.js W/routes` shows 4 files only: `accounts/entitlements.js` (+9), `routes/apply.js`, `routes/console.js`, `routes/employer.js`. `index.js`, `auth.js`, `accounts/register.js`, `accounts/companies.js`, `accounts/admin.js`, `render/brand.js`, `routes/admin.js` are byte-identical.
- The five are in the required set only through capability `staff_admin`. That capability is touched by (a) `entitlements.js`: one new read-only export `candidateCvVisible` used by the folder gate (`routes/employer.js:584`), and (b) propagation from `validate.js` (editor-mark length rule), which `accounts/admin.js` and `accounts/companies.js` import. Neither change concerns reports, banners or company creation.
- Policy today has no "carried baseline" class (`release_count_gate.py:211` holds NOT-BUILT; the only written non-blocking rule is `unmapped_pre_deploy_cases` in `release_impact.json`, 4 cases). A carried-baseline disposition is therefore a policy edit needing the operator's word, and the case stays reported NOT-BUILT, never PASS.

### J1-COMPANY-004
- Case text: "Staff create a company and its login; pick an existing company, near-match warning, no duplicate". Expected: employer id; employer_accounts row; no duplicate name_norm. P1, staging_write.
- Production 78e6043 (V): partly built. Staff create exists: `W/accounts/register.js:637` `staffCreateCompany`, route `/api/admin/accounts/create-company` (`register.js:510`, `index.js:319-320`, staff only). Exact duplicates are refused with 409 `company_exists` (`register.js:667`, rule at :613-629, claims at :699-700). No near-match warning: `git grep -Ei 'near.?match|similar'` over `W/accounts` and `W/routes/admin.js` returns nothing relevant.
- Candidate 11216ec (V): identical, same lines.
- **Corrected:** ws_d says no staff create-company function was found. It exists at both SHAs; the registry note says the same. Only the near-match warning is absent.
- Release touches it: no (files identical). `create_company.test.mjs` 14 pass, 0 fail on the candidate (V, run locally).
- Security implication: low. The missing part is an advisory warning; exact-duplicate refusal and the staff-only gate are present. Residual risk is a near-duplicate company record (data quality), not an access gap.
- Carried baseline justified: yes, for the near-match part only. The built parts (create, login, no duplicate) still need execution with a staff session on staging; they must not be waived with it. Status stays NOT-BUILT (partial).

### J1-ACCOUNTS-003
- Case text: "Reports: views, clicks, applications per client, CSV download". Expected: CSV row counts vs D1. P1.
- Production (V): absent. No `/api/admin/report(s)` or `/clicks` route in `W/index.js`; unknown admin paths fall to `err('not_found', 404)` at `index.js:301` and :356. The runner itself checks this (`matrix_signin.py:595-611`).
- Candidate (V): identical; `index.js` unchanged.
- Release touches it: no.
- Security implication: none added. No route means no report data surface; the path answers 404 behind the admin gate.
- Carried baseline justified: yes. Stays NOT-BUILT.

### J1-ACCOUNTS-004
- Case text: "Report for unknown client or empty range returns empty, not error". Expected: HTTP 200 empty CSV. P1, negative.
- Production and candidate (V): absent, same missing route as -003 (`matrix_signin.py:614-615` delegates to the -003 check).
- Release touches it: no.
- Security implication: none added. Note the expected "200 empty CSV" cannot be claimed: today's answer is 404.
- Carried baseline justified: yes, tied to -003. Stays NOT-BUILT.

### J1-ACCOUNTS-005
- Case text: "Advert/banner management for ad_access employers". Expected: banner served on board. P1.
- Production (V): absent. `ad_access` is a stored entitlement column only (`W/accounts/entitlements.js:33`, validated at :294); banners are static build-time slots (`W/render/brand.js:53`). No banner management route.
- Candidate (V): identical capability; the column check moved to `entitlements.js:303` only because 9 lines were added above it. `brand.js` unchanged.
- Release touches it: the file, not the capability.
- Security implication: none added. Employers have no banner write surface at all.
- Carried baseline justified: yes. Stays NOT-BUILT.

### J1-ACCOUNTS-006
- Case text: "Banner refused for employer without ad_access". Expected: HTTP 403. P1, negative.
- Production and candidate (V): absent; there is no banner route to refuse.
- Release touches it: no.
- Security implication: the control is untestable rather than failing. No employer can manage a banner, so there is nothing to bypass today (I). It becomes a real security case the day -005 is built and must then block.
- Carried baseline justified: yes, with the condition that it is removed from the rule when -005 ships. Stays NOT-BUILT; a 404 is not the expected 403 and is not PASS.

## C. Identity-dependent cases

| Case | Needs | Why (V) |
|---|---|---|
| J1-SIGNIN-007 | staff identity on staging-gj | sign-out leg, `matrix_signin.py:403-416` |
| J1-ACCOUNTS-007 | staff identity on staging-gj | review queue, list, import as staff |
| J1-PERM-001 | staff identity on staging-gj | every admin tab, `matrix_signin.py:640-650` |
| J1-SIGNIN-012 | non-staff Cloudflare Access login on staging-gj | Access JWT for an address not on `STAFF_EMAILS`, `matrix_signin.py:418-424` |

Also needing a staff session, outside the 4: the built parts of J1-COMPANY-004, and the reopen leg of J1-POST-004.

Minimum request (no credential asked for):
1. One operator-attended staff sign-in on staging-gj, with an existing `STAFF_EMAILS` address and the one-time code entered by the operator, long enough to run the three staff cases on both editions.
2. One non-staff address the operator controls, admitted by the staging-gj Access application policy only (not added to `STAFF_EMAILS`), for one login to observe the 403; the policy entry is removed afterwards.
3. A recorded-result route: ws_d notes manual evidence has no path into the gate, so the session must run through the runner or the result will not count (I).
Nothing else: no service-token scope change, no new token, no mailbox access.

## D. Corpus-dependent tests

- The 2 skips (V): `T/platform/editor_corpus_roundtrip.test.mjs:176` and `T/platform/render_corpus_sweep.test.mjs:302`, each `{ skip: SKIP }` when no export is given. Run locally on 11216ec: each reports pass 0, fail 0, skipped 1.
- Synthetic corpus branch (V): `origin/claude/gj-synthetic-corpus-1797358090` at da105e1, 6 files, +2134/-30. It is not in the candidate: `git merge-base --is-ancestor` fails; the merge base is eea8efd.
- Equivalence: partial. It makes both tests execute with no real data and no skip (ws_d reading of the diff; I did not execute the branch). It is equivalent for "the assertions run", not for "the assertions hold over real stored descriptions".
- Residual limitations: (1) the production-export run stays open (R15 as stated) and needs the export only the operator holds; (2) the candidate still has the 2 skips until da105e1 is merged, which changes the SHA and voids SHA-bound CI evidence (I); (3) the branch pins two known-defect rows (Word-paste tags shown as text) inside a green test.

## E. The 13 client requirements

CI = branch CI run 49820430395 on 11216ec: `sast`, `python-pytest`, `tests` all success (V, `gh api`). That each named test file is inside those jobs is I. No trusted-CI run exists on 11216ec. Local = run by me on the candidate worktree. Staging and production were not contacted; production source 78e6043 lacks these changes.

| # | Item | Implemented | Locally verified | CI verified | Staging verified | Production verified |
|---|---|---|---|---|---|---|
| A1 | LinkedIn link https://www.linkedin.com/company/365837 | yes: `G/build_site.py:947`, :969 | yes: `T/platform/footer_linkedin.test.mjs` 2/0; `T/test_brand_live.py:330` pass | yes: run 49820430395 | no | no |
| A2 | B Corp logo larger, top right, linked | yes: `D/src/templates/_shell.html`, `D/src/css/styles.css` (diff) | yes: `T/test_build.py:615`, 71 passed | yes: same run | no | no |
| A3 | B Corp wording | yes: `G/build_site.py:2602` | yes: `T/test_build.py:611` | yes: same run | no | no |
| A4 | Network wording | yes: `D/src/templates/_shell.html:88` | yes: `T/test_build.py:612` | yes: same run | no | no |
| A5 | Specialist board logos | partial, 6 of 8: `D/src/js/main.js:408`, `D/src/assets/boards/` (8 files). Conservation and Ecology share one forward and need 2 production Cloudflare redirect entries (R20) | yes for the 6: `T/platform/board_logos_h10.test.mjs` 9/0 | yes: same run | no | no |
| A6 | Typography | yes: `D/src/css/styles.css` (97 lines changed); two font families remain by design (:61, :80) | partial: `T/test_build.py:2230` (I that it covers the size rule) | yes: same run | no | no |
| A7 | "Other smaller presentation improvements" | no: untraced to a named item (ws_g) | no | no | no | no |
| B1 | Job description editor formatting | yes: `W/render/sanitise.js:141`, `W/validate.js` (diff) | yes: `sanitise.test.mjs` 18/0, `console_desc_toolbar.test.mjs` 6/0, `console_desc_editor_browser.test.mjs` 19/0 | yes: same run | no | no |
| B2 | Employer application email | yes: `W/mail.js` (diff) | yes: `application_email_ticket176.test.mjs` 7/0 | yes: same run | no | no |
| B3 | Easier access to employer email addresses | yes: `D/src/templates/employers.html:5-6`, `D/src/js/main.js:324` | yes: `T/test_brand_live.py:347` pass | yes: same run | no | no (I: ws_g says production already shows a Copy button; not re-checked) |
| B4 | Page refresh correction | yes: `W/security_headers.js:96` | partial: `qa_2026_11_22.test.mjs` 11/0 (I that the 304 assertion is among them) | yes: same run | no | no |
| B5 | Email-client fallback | yes, as part of B3 (not a separate client item) | as B3 | as B3 | no | no |
| B6 | Remaining smaller functional fixes | partial: alert wording, Quick Match privacy, folder gate (`W/routes/employer.js:584`) in; sign-in country fix on main only; all-imported-CVs view not built (ws_g) | partial: `delivery_alert_label_h20` 4/0, `quick_match_privacy` 1/0, `folder_cv_gate` 11/0, `employer_0010` 5/0 | partial: same run | no | no |

Totals: Implemented 10 yes, 2 partial, 1 no. Locally verified 8 yes, 4 partial, 1 no. CI verified 11 yes, 1 partial, 1 no. Staging verified 0. Production verified 0.

## F. The 47 cases without an automated verifier

Grouping by touched capability and the gate's cover rule, computed from the impact output for 11216ec (V for the computation; I as a prediction of the real gate, which was not run).

| Group | Count | Capabilities | What could be accepted |
|---|---|---|---|
| Existing evidence the policy could accept now (tests present and unchanged) | 4 | validation | COVERED_BY_TEST once CI is green on the exact SHA: J3-PROFILE-004, J4-NEG-001, J4-NEG-003, J5-NEG-002 |
| Tests exist on main but are absent at the candidate SHA | 24 | accounts_signin 15, staff_admin 8, routing 1 | acceptable only if the trusted-CI correction is merged and a clean trusted run exists on 11216ec |
| Tests changed by this release | 18 | mail 7 (1 shared with apply), employer_console 6, apply 4, rendering_sanitisation 1 | not coverable by the current rule; needs execution or an operator ruling |
| Capability untouched (trend) | 1 | none | J3-PROFILE-002, non-blocking |

Missing integration contract (the reason there is no verifier), same 47 split the other way:
- Real inbox, 16: no mailbox-read contract for automation (11 sign-in and registration, 5 mail and alerts).
- Staging write with no runner, 30: no write-runner contract beyond the 5 implemented (staff console and companies 8, employer console and posting 5, apply and registration 6, account and candidate 5, alerts and mail 2, validation 3, load 1).
- Runner blocked by construction, 1: J1-POST-004 (reopen needs staff).

## Not checked
1. Staging and production live state (forbidden); the "no" cells in E mean no evidence found, not a failed check.
2. The real `check-evidence --mode maintenance` gate was not run; section F is a computation over the impact output.
3. The synthetic corpus branch was not executed.
4. Which test files run inside each CI job, and the CI logs.
5. Feature absence in B rests on route and name searches of the Worker source, not a full read.
6. The candidate worktree holds ignored `.pytest_cache`, `.tmp` and `__pycache__` directories. I disabled bytecode and the pytest cache, so `.pytest_cache` predates my run; `.tmp` may have been written by `test_build.py`. Tracked files are unchanged (`git status --short` empty).
