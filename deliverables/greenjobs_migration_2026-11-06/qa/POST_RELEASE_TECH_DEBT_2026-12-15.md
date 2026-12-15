# GreenJobs post-release technical debt (recorded 15 Dec 2026)

This is work for after the 15 Dec release. None of it blocks that release, and none of it is in its scope.
Each item lists the risk, what was done today, and the work still to do.

1. **Credential lifecycle separation**
   - Risk: staging and production share Cloudflare account 6b0991735e0b119bf486ac8a99291402. The deploy API token can rotate any Access service token on that account. Until 15 Dec, two scripts rotated the staging token on every run where the secret was unset (MISTAKES_LEDGER row 22).
   - Done today:
     - Both rotators now use the GitHub `staging-gj` pair (`GREENJOBS_STAGING_GJ_ACCESS_CLIENT_ID` / `_SECRET`).
     - Rotation of the old token happens only through an explicit, ID-pinned opt-in, `GREENJOBS_ALLOW_STAGING_TOKEN_ROTATE`. Without it the scripts exit 2.
     - `tests/greenjobs_redesign/drill/test_staging_token_no_rotate.py` fails any new unguarded `/rotate` call.
     - No automatic rotation remains.
   - Still to do: a staging-only API token, scoped so it cannot touch production Access objects, or a separate staging account. This needs operator approval because it changes credentials.

2. **Staging credential configuration coupling**
   - Risk: the staging client ID is written in four places that must agree by hand:
     - `platform_worker/wrangler.toml` (staging-gj and staging-gj-uk)
     - `deploy/environments.json` `_access_note`
     - tests (`staging_gj_no_access.test.mjs`, `test_staging_gj.py`, `test_pipeline_hardening.py`)
     - docs
   - The Claude Code Cloud environment still holds the earlier ID (ends 88cef8), which is no longer allowlisted. This was left untouched by operator instruction.
   - Done today: all four places now name the new ID. `release.py preflight` fails when the smoke client ID is missing from a staging allowlist.
   - Still to do: derive the ID from one source (wrangler.toml), so the tests and docs read it instead of repeating it.

3. **JavaScript performance headroom**
   - Risk: a production build with analytics enabled is about 144.4 KB against the 144,384-byte budget (`validate_site.JS_BUDGET`). Headroom is under 1 KB. Any feature that adds client JS will fail the gate.
   - Done today: the budget was not raised. The release keeps the Quick Match privacy fix, which also keeps the build inside the budget.
   - Still to do: cut real weight, e.g. per-page bundles or deferring motion/landscape code. Do not raise the budget.

4. **Stale committed site snapshot**
   - Risk: `deliverables/greenjobs_redesign_2026-09-22/site/` was last refreshed on 10 Dec (f7c8fbc) and is not what gets deployed, because deploys build fresh. A reader can mistake it for live code.
   - Still to do: refresh it from the build in CI, or remove it and point readers to the build.

5. **Sign-in 405 on cross-country routing (H23)**
   - This is still open on live. The fix is a high-risk auth change and was taken out of the 15 Dec release by operator decision.
   - Still to do: ship it in its own release, with a full staging smoke of both editions.

6. **Quick Match privacy coverage**
   - The browser test `tests/greenjobs_redesign/quick_match_privacy.test.mjs` is now a mandatory step in `run_tests.sh`. In CI it fails if Playwright is missing.
   - Still to do: extend it to the IE jobs page.
