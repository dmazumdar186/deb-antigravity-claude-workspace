# GreenJobs CI sign-in sessions (staging identity cases)

## Goal
Let `greenjobs_cd_staging.yml` run the identity cases (J1-ACCOUNTS-007, J1-PERM-001, J1-SIGNIN-007,
J1-SIGNIN-012 ie+uk, J1-POST-004 and the other `matrix_signin.IDENTITY_CASES`) with real staging Access sessions,
without anyone copying cookies or handling tokens. With no session the cases stay BLOCKED (never PASS).

## Inputs
`--repo OWNER/NAME`, `--execute` (default check), `--role`, optional `--dispatch SHA --baseline SHA` (+ `--release-branch release/NAME` when the sha is not on main), `--code-file PATH`, `--sink gh|r2` (default `gh`); `gh` authenticated, `node` + Playwright.

## Tools/Scripts
`execution/gtm_client_workflows/greenjobs_redesign/ops/mint_staging_sessions.py` (drives `ops/staff_signin_proof.mjs`); `ops/session_handoff_r2.py` (sealed R2 handoff, CI `fetch`).
Test: `tests/greenjobs_matrix/test_mint_staging_sessions.py`.

## Outputs
Secrets `GREENJOBS_STAGING_GJ_STAFF_SESSION` / `GREENJOBS_STAGING_GJ_NONSTAFF_SESSION` in environment `staging-gj`; evidence in `.tmp/gj_session_mint/`. With `--sink r2`: objects `gj-ci-sessions/<role>.bin` in staging bucket `greenjobs-cvs-staging` instead.

## Steps: operator refresh (about 3 minutes, on the operator's machine, `gh auth login` done once)
1. `python3 execution/gtm_client_workflows/greenjobs_redesign/ops/mint_staging_sessions.py --repo OWNER/NAME` (check: prints the plan).
2. Add `--execute`. A browser signs in as `debanjan@prodcraft.fyi` (GreenJobs email code), then as `debolshop@gmail.com`
   (Access One-time PIN). The only input is each emailed code, typed at a hidden prompt.
3. The script writes each session to a 0600 temp file and pipes it into `gh secret set ... --env staging-gj` (stdin,
   never argv or log), then deletes the temp dir.
4. Start the CD run within ~100 minutes: add `--dispatch <sha> --baseline <lkg sha>` to step 2, or dispatch
   `greenjobs_cd_staging.yml` from the Actions tab with the same inputs.
   A release-branch build (the normal case: the head of `release/<name>` built on the live sha) is not on main, so
   also pass `--release-branch release/<name>`; it is sent as the workflow's `release_branch` input. Without it
   the authorize job refuses with "is not on main" (run 51010799441, 22 Dec). The script now refuses that
   combination before sign-in (exit 2), so no code or session is spent on a run that cannot start.

## Steps: cloud session refresh (proxy returns 403 on GitHub secrets, no hidden terminal)
1. Run step 2 above with `--sink r2 --code-file .tmp/gj_code` (background). Needs env `GREENJOBS_STAGING_BUILD_TOKEN`
   (shared key; same value as GitHub secret `GREENJOBS_STAGING_BUILD_TOKEN`) and a staging-gj Cloudflare token
   (`GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN` or `CLOUDFLARE_API_TOKEN`; account must be the staging-gj account).
2. The operator pastes each emailed code in chat; the agent writes it to `.tmp/gj_code` (0600). The script reads it
   once and deletes it (10 min wait per role).
3. Each session is sealed (HKDF-SHA256 over the key, random salt, AES-256-GCM, role + 2 h expiry in the AAD) and put
   via the pinned wrangler from a 0600 temp file. Nothing is printed. Dispatch the CD run within ~100 minutes.

## What the workflow does
1. Check step: `::add-mask::` both values, a notice when a secret is absent.
2. Evidence step: before `staging_write` and before `live_signin` (run last, `--session-final`), writes
   `$RUNNER_TEMP/gj_staff_session` / `gj_nonstaff_session` with umask 077 and exports `GJ_MATRIX_*_SESSION_FILE`.
   If a session secret is empty, `session_handoff_r2.py fetch` gets the R2 object, deletes it (single use, whatever the
   outcome), decrypts, checks expiry, writes the 0600 source file and masks the value. Missing, expired or
   undecryptable = no file = identity cases BLOCKED. Fail closed (exit 3, no file) also on a failed delete, a guard
   refusal, or wrangler past its 120 s timeout. Wrangler gets a minimal env (PATH, HOME, proxy/CA vars, the staging
   Cloudflare token and account), never the build token or Access secrets.
   `matrix_signin.py` checks aud/issuer/expiry (<= 120 min left) and wipes the files after each invocation.
3. `if: always()` step removes both files at job end.

## Edge Cases
1. Access app session is 2 h; an expired or over-bound session is BLOCKED by `matrix_signin.py`, never used.
2. `debolshop@gmail.com` must never be on `STAFF_EMAILS`: the script refuses (exit 2) if it is on any staff list.
3. Does not change Access or auth policies. Secrets live only in environment `staging-gj`.
5. R2 key and token must be staging-only: the helper refuses any account but staging-gj's and any bucket but
   `greenjobs-cvs-staging`. If the cloud `GREENJOBS_STAGING_BUILD_TOKEN` differs from the GitHub secret, fetch reports
   undecryptable and cases stay BLOCKED (fix: re-sync the value).
4. J1-SIGNIN-007 signs the staff session out, so a refreshed staff secret is single-use per CD run.
