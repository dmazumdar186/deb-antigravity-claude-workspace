# GreenJobs 18 Dec 2026: Release A, J3/J5, sign-in, subset, recovery (directive GJ-AUDIT-V1.0 §6-§10)

Identities: baseline 78e6043, candidate c7dc2403 (deployed on staging, run 50099600852), trusted tooling e15aa536.
Labels: [exec-stg] executed against staging (anonymous, read-only); [exec-off] executed offline (local Worker / local build);
[src] source reading. No production operation, infrastructure mutation, email, gate/test/policy edit or force-push was made.
Patches below live in `patches/` and on a local scratch branch only; NONE is in a candidate.

## 1. Release A on staging c7dc2403 [exec-stg] (`data/release_a_verify.js`, `data/ra_c7dc.json`)
Matrix: IE and UK x 1440 and 390 x light and dark (8 runs).
1. A1 LinkedIn: PASS, footer link resolves to linkedin.com/company/365837 on all 8 runs.
2. A2 B Corp branding: 2 anchors (header and hero) at 1440 and 390, `target=_blank`, keyboard reachable. Size/position judged against the 15 Dec list only; no client sign-off on rendered size, so not closed beyond the earlier staging verification.
3. A3 B Corp wording, A4 Network wording: PASS (exact approved strings present).
4. A5 specialist boards: UK `?board=` selector 8/8 logos and selection; UK `?sector=` 6/8 because ConservationJobs and EcologyJobs share one sector (R20, separate, redirect script NOT run live). IE 0/16 by design (specialist boards are UK-only in code); IE behaviour is client question A5 IE (L.11 f). Domain forwarding is not verified (production DNS, out of scope).
5. A6 typography: rule 4 (search suggestions) PROVEN: suggestion text 0.95rem, kind label 0.85rem after fix, axe 0, ArrowDown navigation works. Rules 1/2/3/6/7/8 measured on home, jobs, job detail and ask pages.
   Defects found on c7dc2403 [exec-off build of c7dc2403, `data/ra_before.json`]: `.ta__k` 0.7rem; axe aria-hidden-focus 8, aria-tooltip-name 16, color-contrast 4 (map list zero rows 0.55 opacity); phone `.sect h3` clipping.
   Fixed in local patches 0001-0003 [exec-off, `data/ra_after.json`]: axe 0, clips 0, map list contrast >= 4.5:1, CSS within the 87,040-byte budget, JS 138.6 KB, node tests 38/0, test_build 1373 pass / 0 fail / 0 skip. No button or navigation size reduced (operator requirement kept).
   Not resolved and NOT declared accepted (no supporting requirement found): "Advertisement" label 0.625rem, "Hiring this week" 0.62rem, job-page H2 at 2.2rem.
   Verdict: A6 not closed on staging until 0001-0003 ship in a new candidate cycle and are re-measured deployed. Release A stays 4/6 staging-verified.
   **CORRECTION (18 Dec, audit §1):** items 5 and 16 above overstate the evidence. What the files actually hold:
   - `data/ra_c7dc.json` (staging c7dc2403): home, jobs and one job-detail page per run; typeahead 7 visible rows, kind label 0.7rem. No Ask page.
   - `data/ra_before.json` / `data/ra_after.json` (local builds on 127.0.0.1): home and jobs only. Typeahead 0 visible rows; job detail "no job link found"; no Ask page; no candidate SHA recorded.
   - So for 0001-0003 these are NOT VERIFIED: suggestion rows at 0.85rem, keyboard navigation on the patched build, the patched job-detail page, and Ask surfaces on any build. Only home and jobs are verified (axe 0, no clipping).
   - "Rule 4 PROVEN" holds only for c7dc2403 as deployed, with the defect present. The patched state is re-measured only in the next staging cycle, on rendered surfaces.

## 2. J3-SEARCH-003 [exec-stg, targeted runner `--env staging-gj --needs live_ro --sites ie,uk --ids J3-SEARCH-003`]
1. Result on the unchanged runner: IE BLOCKED, UK BLOCKED ("no closed fixture").
2. Root cause: runner discovery defect. `matrix_run.py` takes a static seed of closed admin rows capped at 5, then filters by edition; the smoke-created closed IE jobs (gj-bb72cec5-..., gj-3327bf63-...) are not in it. Both return HTTP 410 with no apply form [exec-stg]. Not an application defect; edition filter, ID-to-slug and 410 rendering are correct.
3. Proposed correction (patch 0004, NOT applied to protected tests): read `GJ_MATRIX_CLOSED_IDS_<ED>` ids ahead of the seed. With it: IE PASS, 14 assertions (410, no form, all existing assertions); UK still BLOCKED: there is no closed UK synthetic job, and creating one needs staff write (not authorised). Evidence `data/j3_candidate_runner_0004_0900.json` (the second file was the same blob; removed).
4. Official count unchanged (targeted run is supplementary).

**CORRECTION (18 Dec, audit §1): items 1-3 are superseded.**
- Item 3's two files are one blob (a0fd965c). That was the candidate-branch runner carrying patch 0004, not the trusted runner.
- The duplicate is removed. The distinct artifacts are:

| File | Runner | Started (UTC) | cases sha256 | IE | UK |
|---|---|---|---|---|---|
| `data/j3_candidate_runner_0004_0900.json` (was j3_with_fixture.json) | candidate c7dc2403 + 0004, env ids | 09:00:31 | 32d0dfde… | PASS 14 | BLOCKED, 5 seed ids |
| `data/j3_trusted_e15aa53_0956.json` | trusted e15aa53, unmodified, this container | 09:56:25 | 56a0642f… | BLOCKED, 0 tried, admin 401 | BLOCKED, 5 tried, admin 401 |
| `data/j3_trusted_fix_1001.json` | e15aa53 + J3 fix (patch T1) | 10:01:23 | 56a0642f… | BLOCKED, 0 tried, admin 401 | BLOCKED, 5 tried (all 404), admin 401 |
| `data/j3_ci_run50099600852_matrix_live_ro.json` | trusted, CI, Access token present | 17 Dec 16:39:39 | 56a0642f… | BLOCKED, 5 tried; admin 200, 5 rows | BLOCKED, 10 tried; admin 200, 5 rows |

- The admin 401 in this container is environmental: the staging-gj Access secret exists only in CI. The admin read therefore completes only in the CI workflow.
- Root cause, from the CI row:
  - IE: 5 closed admin rows yielded 0 probe slugs. `closed_slugs` kept only `strat`/`gj` sources, while the Worker serves pages for `gaia`, `broadbean`, `idibu` and `logicmelon` too (board.js `SLUG_RE`). This is a discovery defect.
  - UK: 5 admin slugs were probed and none gave 410. Not proven. A likely factor is the edge cache: GET 200 is cached for ≤ 300 s per URL, and the newest-closed rows come first.
  - Not an application defect: closed smoke jobs give 410 with no form.
- Correction in the trusted tooling, as a separate reviewed commit (patch T1 `patches/T1_matrix_run_j3_closed_job_discovery.patch`; replaces 0004, which is withdrawn):
  - `closed_slugs` covers every source the Worker pages.
  - Probes carry a run cache-buster.
  - The admin list reads 50 rows and probes 10.
  - The failure reports per-status counts.
- Test changes are new tests only: 2 added, which fail without the fix; the suite passes 133/0.

## 3. J5-NEG-005 [src]
**CORRECTION (18 Dec, audit §1): this section's original text was wrong.**
- What it said: `matrix_run.py` has no `c_J5_NEG_005`, so there is no runner. That came from a search of `matrix_run.py` only.
- The trusted runner is `matrix_signin.py` `w_neg_005` (e15aa53, line 2111).
- In CI run 50099600852 (staging_write) it ran BLOCKED: "needs a live internal-apply job owned by employer-a-ie/uk; none (employer list HTTP 200)".
- Correction in the trusted tooling (patch T2 `patches/T2_matrix_signin_j5_employer_fixture.patch`, separate reviewed commit):
  - When employer A has no live job, the runner posts one through the supported employer API (`POST /api/employer/jobs`, run-tagged, email apply to example.com).
  - It runs the existing checks, then closes the fixture in `finally`.
  - A refused post (credits 409, approval 403) stays BLOCKED with its HTTP reason.
  - No staff identity, no permission change, existing assertions untouched.
  - 3 new offline tests: PASS + fixture closed; FAIL still closes; refusal is BLOCKED with no apply. The existing BLOCKED test still passes.
- Not yet executed on staging: it needs the CI-only staging-gj secret and the reviewed tooling merge.

## 4. Sign-in and security, offline synthetic [exec-off] (`data/probe.mjs`, `data/signin_before.json`, `data/signin_after.json`)
90 rows: hosts prod IE (apex, www), prod UK (apex, www), staging Pages and workers.dev x verify/account paths x GET/HEAD/POST, synthetic token, `ACCOUNTS_ENABLED='1'`.
1. Correct behaviour, valid same-edition link (established first): links are minted on the www board origin. GET `/{ed}/account/verify?t=` returns 200, a button page, `no-store`, token not consumed; POST reaches token consumption (503 offline only because there is no D1). Same for IE, UK and staging Pages. A redirect alone is not treated as authentication.
2. Cross-edition: GET 302 `no-store` with token dropped; POST 303 (never re-posts). Correct.
3. DEFECT (pre-existing, in 78e6043): apex to www twin redirect (GET/HEAD/POST) and workers.dev R3-2 301 (GET/HEAD) carry `?t=` in a cacheable redirect (`public, max-age=3600` / `300`): 24 of 90 rows. Apex cross-edition goes twin 301 with token (cacheable) then 302 (token dropped).
4. Smallest fix (patch 0005, c49e9a7 local): when `t` is present, those two redirects send `Cache-Control: no-store` and `Referrer-Policy: no-referrer`; status and Location unchanged. After: cacheable token redirects 24 to 0; 0 status or Location changes over 90 rows; platform tests 765 pass / 0 fail / 2 skipped, identical to c7dc2403. No auth redesign, no cross-domain session.
5. Noted, not fixed: `/ie/account/verify/?t=` (trailing slash) is 404; minted links never have the slash.
6. Code review only [src]: session cookie `__Host-`, Secure, HttpOnly, SameSite=Lax, host-only, so no cross-edition session sharing; cross-edition POST 303 keeps stale forms from re-posting.
7. Limits: no real inbox, no authenticated session, no saved-jobs/history navigation signed in, no invalid/expired/consumed token check against D1, no Cloudflare zone-route evidence.

## 5. Shortest release path: CSS-only subset [exec-off, trusted gate e15aa536 `impact --base 78e6043`]
1. 45f3d129, 6ea5b940, 48666255 cherry-pick onto 78e6043 with 0 conflicts (all touch only `src/css/styles.css`). Subset sha 2a133b0 (local).
2. Impact verdict FAIL (`data/css_impact.json`): 17 required cases (15 baseline + J6-UX-001/002), none of the 25 open ones. Sole block: pages_build tests cannot vouch because `tests/greenjobs_redesign/quick_match_privacy.test.mjs` is absent from the baseline; it is named in `release_impact.json` but not in the overlay allowlist.
3. That test belongs to the Quick Match privacy fix (5dded15 / 584cc2e), which production does not have. Adding 584cc2e (sha 6d9e84d): FAIL (`data/css_priv_impact.json`), 81 required cases, 11 capabilities, 31 propagated through the Worker `site_assets.gen.js`; blocks are absent auth/staff/admin/security_routes/ticket176/h20 tests, plus quick_match_privacy "empty or has no assertion". Same outcome class as K.23.
4. Conclusion, established once: no independently releasable subset exists under the trusted gate today. Making one would need a policy change (protected control) or removing a privacy test (forbidden). Not done.

## 6. Recovery, offline only [exec-off `data/rb.mjs`, src]
1. `deploy/rollback.sh` / `release.py rollback` restore the previous Worker version and Pages deployment; they never touch routes. `release.py unroute` deletes ALL routes of the Worker per zone: not a rollback, not used.
2. Candidate adds 2 production routes: `www.greenjobs.ie/uk/*` (zone greenjobs.ie) and `www.greenjobs.co.uk/ie/*` (zone greenjobs.co.uk).
3. Measured: after a Worker-only rollback the 2 routes would point at baseline 78e6043, which on them returns 404 for `www.greenjobs.ie/uk/account/` GET/POST, `/uk/account/verify?t=`, `www.greenjobs.co.uk/ie/` and `/ie/account/`; `/uk/jobs/` GET 301 (POST 404). Before the release those paths were served by Pages. The candidate on the same paths returns the correct 301/302/303.
4. Smallest supported procedure (proposed, not built, not executed; needs a change to protected tooling and operator approval):
   1. Take the release lock; read the ledger entry for the release SHA.
   2. GET routes on each of the 2 zones; select rows where `pattern` is exactly one of the 2 and `script` is the production Worker; refuse if any other row would match.
   3. Run the existing Worker + Pages rollback.
   4. DELETE only the selected route ids. Re-run safe: a missing route is a no-op, so an interruption at any step is resumed by re-running from step 2.
   5. Verify: the 2 path families no longer carry `x-gj-render: worker` and fall through to Pages; same-edition paths still carry it; sign-in GET verify still 200 no-store.
   6. Record a ledger row; release the lock. Roll forward = promote the fixed SHA through the normal path (`wrangler deploy` re-adds the 2 routes); never by hand-editing the ledger.
5. Separately tracked, not touched: staging rollback drill (no supported workflow), split-format backup restore proof (K.29), off-Cloudflare backup, LKG bootstrap/null.

## 7. What a next candidate cycle would carry (operator decision, one batch)
Patches 0001-0003 (A6) + 0005 (sign-in cache headers), on top of c7dc2403, through the existing authorised candidate process; then the deployed A6 re-measurement with `release_a_verify.js` and the sign-in probe on staging. [CORRECTED 18 Dec, operator approval of one cycle: 0004 is withdrawn; the runner fixes are T1 (J3 discovery) and T2 (J5 employer fixture) on the trusted tooling, PR 91. The approved candidate `gj-cand-a6-0005` on c7dc2403 carries 0001-0003 + 0005 as commits 78770c7, 429b8ea, d7a30e1, 65ae8f9, then the controlled test inbox 98f6520 and the staging-only staff/test-inbox config 2442f6d; see register L.15.] Expected acceptance impact: 0 cases closed (none of the 25 depend on these), so production eligibility would still be NO-GO.
