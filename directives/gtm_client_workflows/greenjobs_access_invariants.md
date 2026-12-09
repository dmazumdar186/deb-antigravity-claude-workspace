# GreenJobs access invariants (release gate + daily job)

## Goal
Prove, over every account in production D1 (not a sample), that each customer can still reach their own data. Born from
the 9 Dec 2026 incident: CHM Recruit's login was mapped only to the expired .ie employer, so greenjobs.co.uk showed a
candidate page; staging (3 accounts) could not reveal it, production (~171k) could.

## Script
`execution/gtm_client_workflows/greenjobs_redesign/access_invariants.py` (deterministic, read-only, zero LLM, spend 0.00).
Test: `tests/test_greenjobs_access_invariants.py` (SQLite fixture, one planted row per invariant).

## Inputs
Env: `CLOUDFLARE_ACCOUNT_ID` + one of `GREENJOBS_CF_TOKEN` / `CLOUDFLARE_API_TOKEN` / `GREENJOBS_CF_TOKEN_B` (D1 + R2 read; never printed).
Run: `python3 access_invariants.py --target production --report <evidence.md> [--json out.json] [--no-r2]`.

## Invariants (per site ie, uk: total / pass / fail)
- I1 every active login owning a profile resolves to >=1 active, unexpired scope on each site where the profile (or the same company, by name_norm, with jobs) exists (the CHM bug).
- I2 every employer with jobs (any status) has >=1 login (active allow-list row, not expired, active account).
- I3 every candidate profile has one existing owning login that can sign in; no login holds several profiles on a site.
- I4 every non-deleted CV row: R2 object exists with the recorded size, store_key owned by the row's account, exactly one current CV per account. Uses a full paginated R2 listing (all rows, ~100 calls) instead of one HEAD per row; keys absent from the listing are re-checked by exact-prefix list.
- I5 no login whose only scope is expired/disabled while a live counterpart company exists.
- X1 active allow-list rows need an active account (sessions require one: accounts/core.js).
- X2 imported employer profiles keep their allow-list row; no dangling employer ids (admin.js carry-over).
- X3 jobs' employer is on the job's site (EMPLOYER_SCOPE filters employers.site).

## Outputs
Console summary, markdown evidence (SQL per invariant, counts, failing internal ids capped at 100 per cell), optional JSON.
Exit 0 all hold, 1 any fails, 2 check could not run (loud, never a pass). Counts and ids only: no email, name or CV text is ever selected.

## Edge cases / limits
- name_norm is the Worker's own company-match key (scope_hints.js); two unrelated companies sharing it can false-positive I1/I5: review ids, do not mute.
- Pending approval / 0-credit employers (employer_entitlements) are reachable by sign-in but refused posting; not counted as failures.
- source_email_hash vs login email (wrong-person attach) cannot be computed in D1 (no sha256); not covered.
- Orphan R2 objects (no D1 row) are not failures.
- needs_recovery accounts are staff-assisted by design and excluded from the populations.

## Wiring
Release gate: run before deploy, block on non-zero (do not edit smoke.py/release.py from this directive; call it from the release checklist). Daily: scheduled session, alert on exit 1/2 (fail loud on delivery).
