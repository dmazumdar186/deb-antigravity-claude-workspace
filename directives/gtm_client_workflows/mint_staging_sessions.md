# GreenJobs CI sign-in sessions (staging identity cases)

## Goal
Let `greenjobs_cd_staging.yml` run the identity cases (J1-ACCOUNTS-007, J1-PERM-001, J1-SIGNIN-007,
J1-SIGNIN-012 ie+uk, J1-POST-004 and the other `matrix_signin.IDENTITY_CASES`) with real staging Access sessions,
without anyone copying cookies or handling tokens. With no session the cases stay BLOCKED (never PASS).

## Inputs
`--repo OWNER/NAME`, `--execute` (default check), `--role`, optional `--dispatch SHA --baseline SHA`; `gh` authenticated, `node` + Playwright.

## Tools/Scripts
`execution/gtm_client_workflows/greenjobs_redesign/ops/mint_staging_sessions.py` (drives `ops/staff_signin_proof.mjs`).
Test: `tests/greenjobs_matrix/test_mint_staging_sessions.py`.

## Outputs
Secrets `GREENJOBS_STAGING_GJ_STAFF_SESSION` / `GREENJOBS_STAGING_GJ_NONSTAFF_SESSION` in environment `staging-gj`; evidence in `.tmp/gj_session_mint/`.

## Steps: operator refresh (about 3 minutes, on the operator's machine, `gh auth login` done once)
1. `python3 execution/gtm_client_workflows/greenjobs_redesign/ops/mint_staging_sessions.py --repo OWNER/NAME` (check: prints the plan).
2. Add `--execute`. A browser signs in as `debanjan@prodcraft.fyi` (GreenJobs email code), then as `debolshop@gmail.com`
   (Access One-time PIN). The only input is each emailed code, typed at a hidden prompt.
3. The script writes each session to a 0600 temp file and pipes it into `gh secret set ... --env staging-gj` (stdin,
   never argv or log), then deletes the temp dir.
4. Start the CD run within ~100 minutes: add `--dispatch <sha> --baseline <lkg sha>` to step 2, or dispatch
   `greenjobs_cd_staging.yml` from the Actions tab with the same inputs.

## What the workflow does
1. Check step: `::add-mask::` both values, a notice when a secret is absent.
2. Evidence step: before `staging_write` and before `live_signin` (run last, `--session-final`), writes
   `$RUNNER_TEMP/gj_staff_session` / `gj_nonstaff_session` with umask 077 and exports `GJ_MATRIX_*_SESSION_FILE`.
   `matrix_signin.py` checks aud/issuer/expiry (<= 120 min left) and wipes the files after each invocation.
3. `if: always()` step removes both files at job end.

## Edge Cases
1. Access app session is 2 h; an expired or over-bound session is BLOCKED by `matrix_signin.py`, never used.
2. `debolshop@gmail.com` must never be on `STAFF_EMAILS`: the script refuses (exit 2) if it is on any staff list.
3. Does not change Access or auth policies. Secrets live only in environment `staging-gj`.
4. J1-SIGNIN-007 signs the staff session out, so a refreshed staff secret is single-use per CD run.
