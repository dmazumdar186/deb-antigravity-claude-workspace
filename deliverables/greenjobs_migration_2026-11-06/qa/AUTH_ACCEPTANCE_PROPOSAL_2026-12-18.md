# GreenJobs staging acceptance: authenticated-identity proposal + zero-credit cleanup risk

Source: `origin/main` @ 75f6d1597 (fetched 2026-12-18). Read-only; nothing run against staging or production.

Inputs:
1. `tests/greenjobs_matrix/cases.json` (97 cases) via `qa/acceptance_coverage_map_2026-12-15.md` (per-case needs/bucket, computed from cases.json).
2. Runner code `execution/gtm_client_workflows/greenjobs_redesign/matrix_signin.py` (2875 lines; runner maps SIGNIN :1343, CI :1762, STAFF_WRITE :2542, WRITE_BLOCKED :2551, WRITE :2565, IDENTITY_CASES :63-66).
3. Caveat: the "63/88 executable" run is not committed on origin/main. The newest committed signin evidence is `qa/evidence/signin_2026-12-10_r2/matrix_signin_staging-gj_2026-12-10.json`. Per-case grouping below is therefore from the case definitions plus which identity each runner actually calls (static trace of `ctx.identity("staff"|"nonstaff")`, `ctx.session(emp_email|cand_email)`, `svc_ok`/`svc=True`). Re-check against the 63/88 rows before acting.

## 1. Cases that still need an identity, by identity type

Key facts that shape every group:
1. Every synthetic employer/candidate session is minted through `POST /api/admin/accounts/smoke-link` with the **staging-gj Access service token** (`Ctx.session` :470-482 calls `svc_ok()` then `svc=True`). `svc_ok` (:424-455) records that the secret pairing with `GREENJOBS_STAGING_GJ_ACCESS_CLIENT_ID` is not in the environment. So groups C, E and F all hinge on one missing secret, not on new identities.
2. Staff/non-staff human sessions are already supported opt-in (`GJ_MATRIX_STAFF_SESSION_FILE` / `GJ_MATRIX_NONSTAFF_SESSION_FILE`, :71-73): staging hosts only, JWT aud/issuer checked, ≤120 min remaining (`SESSION_MAX_REMAINING_MIN`), file deleted at end, sign-out case runs last. That is already the "short-lived per-run session, torn down" shape.

| Group | Identity | Cases | n |
|---|---|---|---|
| A1 | Staff Access session, runner exists | J1-POST-003, J1-POST-004 (reopen leg), J2-JOBS-001, J2-JOBS-002, J4-ONBOARD-002, J4-NEG-004, J1-SIGNIN-007 (sign-out leg), J1-ACCOUNTS-007, J1-PERM-001 | 9 |
| A2 | Staff Access session, no runner (staff console writes) | J1-COMPANY-002, -003, -005, -006, -007; J1-ACCOUNTS-001, -002, -008 | 8 |
| B | Non-staff Access identity (valid Access login, not on STAFF_EMAILS) | J1-SIGNIN-012 | 1 |
| C | Synthetic employer (smoke-link, seeded `matrix-employer-{a,b}-{site}@example.com`) | J2-APPS-001, -002; J2-ISOLATION-001, -002; J2-JOBS-003; J2-SIGNIN-003; J2-SIGNIN-004 (no runner); J5-NEG-005 (employer-A fixture) | 8 |
| D | Synthetic pending/unapproved employer | J4-ONBOARD-004; J4-NEG-001, -002, -003 (no runners; J4-NEG-004 counted in A1) | 4 |
| E | Synthetic candidate (smoke-link, `matrix-candidate-{site}@example.com`) | J3-PROFILE-002, -003, -004 (no runners); J5-REGISTER-002 (also needs a real inbox, see G); J6-SANITY-001 | 5 |
| F | Staging Access **service token** only (machine identity, staff-scoped) | J1-POST-001, -002, -005; J1-LIST-001..004; J1-PERM-004; J5-NEG-001, -003, -004, -006 | 12 |
| G | Controlled real inbox (operator-performed, allow-listed) | pre_deploy: J1-SIGNIN-001..005, -008, -009, -010; J1-COMPANY-001; J2-SIGNIN-002; J3-ALERTS-001, -002; J4-ONBOARD-001; J5-REGISTER-001, -003; J6-EMAIL-001 (16). production_only: J1-SIGNIN-006, J2-SIGNIN-001, J3-PROFILE-001 (3) | 19 |

Total needing some identity: 66. Not identity-bound (excluded): live_ro/ci runners, J3-ALERTS-003 (anonymous tampered-link runner), J6-EMAIL-002 and J6-PERF-002 (mail ledger / load tooling), and the 9 NOT-BUILT cases (J1-COMPANY-004, J1-ACCOUNTS-003..006, J2-JOBS-004..006, J4-ONBOARD-003), which FAIL "feature not built" whatever identity runs them.

## Proposal per group (inside the boundaries: no new credentials, no persistent personal sessions, no privilege change, DRY_RUN + controlled inbox kept, assertions unchanged)

### F, C, E first (one unblock, 25 cases): the existing staging-gj service token
1. How: set the secret that already pairs with the existing `GREENJOBS_STAGING_GJ_ACCESS_CLIENT_ID` as a CI/runner secret (GitHub Actions secret for `greenjobs_cd_staging.yml`, which the coverage map says must also gain `staging_write` in its needs loop). No new token is minted; the token is already scoped to console list/create/close and the smoke-link hook (deploy/smoke.py SERVICE_SCOPES).
2. Synthetic identities: the existing seed (`matrix_signin.py --emit-seed-sql`, INSERT OR IGNORE, @example.com, tagged matrix_signin) on staging D1 only. `ACCOUNT_DEBUG_HOOK=1` on staging Workers only.
3. Mail: staging stays DRY_RUN; nothing reaches a real inbox.
4. Operator approves: (a) placing the existing secret value into the staging CI secret store (only the operator holds it); (b) applying the idempotent seed SQL to staging-gj D1 if not already seeded. If the secret value is not recoverable, the boundary "no new credentials" means these 25 stay BLOCKED: say so, do not rotate.
5. Risk: low. Token is staging-only and already scoped; worst case is synthetic jobs left open on staging (see section 2: the cleanup gap is in this path). Per-address smoke-link cap (3/h, 6/day) can BLOCK re-runs; cases already cache one sign-in per run.
6. Groups D and A2/J2-SIGNIN-004/J3-PROFILE-* still need runners written; they inherit this path once built (D needs a seeded `pending=1` employer in the seed SQL rather than a staff toggle, so it does not need group A).

### A1 + B (10 cases): human Access sessions, short-lived, already plumbed
1. How: the operator (an existing STAFF_EMAILS address, existing Access policy) signs into the staging-gj Access app once, writes the `CF_Authorization` JWT to a temp file, runs one matrix invocation with `--session-final`; runner deletes the file and runs J1-SIGNIN-007 sign-out last. For B, the same with an existing allow-listed non-staff Access address (Access allows it; Worker answers 403 forbidden).
2. No new credential, no role change, no persistent session: the JWT expires with the Access session (bounded ≤120 min by the runner) and is revoked by the sign-out case.
3. Operator approves: performing the two sign-ins per cycle and handing the files to the run (operator-only inputs); confirm which existing address is the non-staff identity.
4. Risk: medium-low. The JWT is a real staff credential for its lifetime; mitigations already in code (staging-host allowlist `_ident_send` :416-419, value redaction, file deletion). A1 cases write entitlements on synthetic employer A via `_with_ent` (restored in finally). Residual: if the restore PUT fails, employer A is left at 0/2 credits or pending; that surfaces as a FAIL check, not silently.
5. Cloudflare Access service token for staff console writes (A2) only if a staff-scoped token **already** exists: none found on origin/main besides the staging-gj token above, whose scopes exclude PUT /api/admin/* (WRITE_BLOCKED J1-POST-003 :2552). Widening its scope is a privilege change: out of bounds. So A2 = human staff session + new runners, deferred with the staff cycle.

### G (19 cases): controlled inbox, operator-run
1. How: unchanged contract from the coverage map: operator, as allow-listed inbox owner, performs the steps on staging-gj and records Gmail message id + received time + post-sign-in URL. Staging mail DRY_RUN must be lifted only to the existing controlled test inbox allowlist (no general delivery), or these stay manual.
2. Operator approves: their time per cycle; any staging mail allowlist that targets the controlled inbox (no change if it already exists).
3. Risk: low; the risk is evidence quality (manual), not access. The 3 production_only cases stay post-deploy.

## 2. Zero-credit cleanup risk

### Code paths that create and close synthetic jobs
1. Service-token staff posts: `_create` :1833-1838 tracks ids from the POST response; `_close_all` :1856-1860 closes exactly those. No list diff. OK, but the close check is HTTP-only (no read-back), and an id-less 2xx that still created a job leaks silently (`_create` records a FAIL, nothing to close).
2. Staff console: `_staff_close` :2267-2270, HTTP-only, ids from the POST response.
3. Employer API: `_emp_post` :2373-2375 (id from response), `_emp_close` :2378-2398 (close + read-back of the exact id). Used by w_jobs_001 :2452, w_onboard_002 :2497, `_refused` :2405, w_neg_005 :2114.
4. **Baseline-diff path: `_no_credit_refused` :2426-2449** (J2-JOBS-002 via w_jobs_002 :2486, J4-NEG-004 via w_j4_neg_004 :2526). This is the only code that diffs an initial job list.

### Verdict: unsafe when the initial list fetch fails (wrong-job close; post sent without a baseline)
1. `_job_ids` :2418-2423 returns `(None, None)` on any non-200, non-JSON or missing `jobs` list.
2. :2429 takes that baseline and :2430 **POSTs anyway**. No fail-closed guard. The :2441 check does FAIL (`jobs0[0] is not None`), so the row is not a false PASS, but the write has already happened.
3. :2447 `new = sorted(set(jobs1[0] or []) - set(jobs0[0] or []))`: with `jobs0[0] is None` the baseline is the empty set, so `new` = **every job employer A already has** (first 50).
4. :2448 closes `j.get("id") or new[0]`: on a correct 409 (no id) it closes `new[0]`, the lexicographically first **pre-existing** job of employer A. That can be the live email-apply job J5-NEG-005 reuses (:2120-2127), or any other fixture. `_emp_close`'s read-back then confirms "closed" and the clean-up check passes, so the wrong close is reported as success.
5. Inverse failure: baseline OK but the after-list (:2438) fails → `jobs1=(None,None)` → `new=[]`; if a faulty Worker stored a job on refusal without returning an id, nothing is closed (leak). The :2441 check FAILs, the leak itself is only implied.
6. Only `new[0]` is ever closed; ≥2 unexpected jobs leak all but one.
7. Pagination: both lists and the `_emp_close` read-back use `limit=50` with no offset (:2419, :2387). Employer A accumulates closed fixtures each run (J5-NEG-005 posts a new one whenever no live email-apply job exists), so past 50 jobs the diff and the read-back become unreliable (spurious "new" ids, or "not found" → false clean-up FAIL).
8. Credits: at 0 credits a correct Worker refuses, so no credit is spent; the zero-credit risk is the wrong close above, not spend. Spend risk sits elsewhere: w_neg_005's fixture post (:2134) relies on employer A being unmetered (NULL, WRITE_BLOCKED :2554). If an earlier `_with_ent` restore (:2367-2370) failed and left employer A metered, every J5-NEG-005 run that finds no reusable job spends a credit (closing does not refund). At 0 it gets 409 and goes BLOCKED (loud, fine). w_neg_005's own cleanup is id-based (`made`, :2134, :2149-2150) and safe, except an id-less 2xx/non-2xx that still created a job leaks (`_emp_post` :2375 returns None).

### Minimal fix (fail closed, track by id, verify by read-back)
1. `_no_credit_refused`: if `jobs0[0] is None` or `bal0 != 0`, record a FAIL check ("baseline unavailable: post not sent") and return before the POST. Never diff against an unavailable baseline.
2. Cleanup closes only ids this run created: the POST response id, plus (only when both lists were read) ids in `jobs1 - jobs0` that also carry this run's tag (`[{ctx.run_id}]` in the title, from `_job_body`); close all of them, not `new[0]`. If either list is unavailable and the response has no id, record "CLEAN-UP UNVERIFIABLE" as a failed check; never guess.
3. Read-back and lists paginate (`offset` loop to `total`) in `_job_ids` and `_emp_close`; for J5-NEG-005 additionally assert `job_credits is None` (unmetered) before the fixture post, else BLOCKED, so the fixture can never spend a credit.
4. Same guard for `_create`/`_staff_close`: add read-back of each id's status (admin GET) so a 200 that did not close fails.

### Test that must fail on current code (add to `tests/greenjobs_matrix/test_matrix_signin.py`)
```python
class FakeBaselineDown(FakeIdent):
    """The first GET of the employer's job list (the baseline) answers 503; everything else as FakeIdent."""
    def __init__(self, **kw):
        super().__init__(**kw)
        self.jobs, self.gets, self.posts, self.closes = ["ie:gj:pre-existing"], 0, [], []

    def __call__(self, m, u, h, b):
        p = urlsplit(u).path
        if p == "/api/employer/jobs" and m == "GET":
            self.gets += 1
            if self.gets == 1:
                return J(503, {"error": "unavailable"})
        if p == "/api/employer/jobs" and m == "POST":
            self.posts.append(u)
        if p.endswith("/close"):
            self.closes.append(p)
        return super().__call__(m, u, h, b)


def test_zero_credit_case_fails_closed_when_the_baseline_list_is_unavailable(monkeypatch, tmp_path):
    """Baseline job list unreadable: no POST is sent and employer A's existing job is never closed."""
    monkeypatch.setattr(ms.time, "sleep", lambda _s: None)
    files = sess(tmp_path, staff=STAFF_V)
    for cid in ("J2-JOBS-002", "J4-NEG-004"):
        fake = FakeBaselineDown(refuse=409)
        row = ms.run_one(case(cid), "ie", "staging-gj", ictx(fake, files))
        assert row["status"] == "FAIL"
        assert not fake.posts, (cid, "post sent without a baseline")
        assert not any("pre-existing" in c for c in fake.closes), (cid, "closed a job this run did not create")
```
On current code both asserts fail: :2430 sends the POST, and :2447-2448 closes `ie:gj:pre-existing` (`new[0]`). Note for J4-NEG-004: its pending leg runs first and makes no list GET, so the first list GET is still the zero-credit baseline; confirm when implementing.

## Continuity (plan-level)
1. Backup: the seed SQL is idempotent and regenerable from `--emit-seed-sql`; staging D1 export drills already exist (`qa/evidence/d1_restore_drill_2026-12-14.json`).
2. Backup 2: the cleanup reports every synthetic job id it touched in the row evidence, so a manual close list exists if automation fails.
3. Workaround 1: if the service-token secret cannot be supplied, groups C/E/F run from an operator machine that already holds it, same runner, same flags.
4. Workaround 2: operator-run manual verification (group G method) for C/E cases, evidence saved the same way.
5. Fallback 1: affected cases stay BLOCKED with the exact reason (no reclassification).
6. Fallback 2: release gate proceeds on the already-PASS runner set with the BLOCKED list named in the decision report, operator decides.
