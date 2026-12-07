# Handoff — 2026-12-07 (from session_01MJWNLmVyUkJhzM5bvug7T1, cap fired at ~461k)

## Goal
Continue the operator's open queue: GreenJobs enterprise pipeline, Rashieda sign-ups (done), global hard-enforced
layer (done, Windows unproven), A1 CV import, B9 parity, housekeeping. Read `HANDOFF_2026-12-07_midday.md` first for the
full backlog; this file supersedes its status lines.

## Done (all merged to main by me)
1. PR #28 (a3993e3d): CI-only GreenJobs release pipeline (release.py, release_ledger_r2.py, smoke.py, stage.sh,
   greenjobs_cd_staging.yml, greenjobs_promote.yml) + signups CSV v2. CD staging run stops at preflight: secrets unset (by design).
2. PR #29 (746705ed): 3 brain lessons + midday handoff.
3. PR #30 (27a511e9): `scripts/global_layer/` user-level dispatcher; hooks run in ANY session start dir; cloud_setup.sh
   saved as the Default env setup script (approved). 39 tests.
4. PR #31 (1915b68f): session-start.sh emits `hookSpecificOutput.additionalContext` (workspace-status block now injected).
5. Rashieda A15: operator sent the corrected email (delta + full files). Tracker updated.
6. Drills: A (no repo at start) PASS; B (repo at start) PASS after #31. Live cap: Stop hook via the installed dispatcher
   on the real 3.7 MB transcript → `decision: block`, ~461,402 tokens vs 160,000. This handoff is that order executed.

## Exact next steps (in order)
1. Verify at start: brain lessons injected + HANDOFF_TOKENS=160000 (lesson session-start-verify-workspace-hooks-live).
2. Signups newsletter-optin branch `greenjobs/signups-newsletter-optin` (87993f25): consent yes AND (new_marketing yes OR
   marketing/marketing__reg yes, no explicit no); matches the files Rashieda got (ie 10, uk 25). Audit round 1 (pipeline-auditor
   + lenses), fix, round 2 diff = 0, PR, merge, then CI → staging-gj full smoke 0 FAIL/0 SKIP → ask operator "approve promote".
   Never deploy greenjobs/signups-export. Nothing to prod without operator approval.
3. A1 CV import: the fetch (`strategies_cv_fetch.py --site uk --live --r2`, 2h timeout from ~09:41Z) ran in the OLD
   container and dies with it; it has no progress logging. Check R2 `cv_inbox/` object count (was 8,925 / 1.287 GB at ~10:53Z);
   add progress logging + resume-by-key to the script; content is mostly IE filed under `uk/` → re-prefix. Need the
   second (.IE) link from Keith. Strategies deletes the exports ~10 Dec: this is the deadline.
4. B9 (`qa/B9_parity_measurement_2026-12-07.md`): operator picks measurement source; fix top gaps (22% UK duplicates,
   UK board 49% IE/abroad, hidden alerts).
5. Housekeeping: brain eval WARN top fault (`.claude/brain/eval/reports/2026-12-06.md`); Gmail sweep before 21:00 CET;
   greenjobs-ci on workflow_dispatch must diff vs origin/main (SAST full-repo false fail); prefix-cut cherry-pick fd5377a only.

## Operator-held (batch these in one ask)
1. GitHub: environments `production` (reviewers, main only) + `staging-gj`; repo var `GREENJOBS_STAGING_ENV=staging-gj`;
   staging-gj secrets incl. the smoke token ending c88cef8 (env token …cef5702 gets Access 401); `GREENJOBS_LEDGER_R2_API_TOKEN`;
   CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID for CD.
2. Windows: run `scripts/global_layer/install.ps1` once (only unproven install path).
3. Stray empty stubs at `/.claude` and `/directives` in the old container (auditor artefacts): moot once it is reclaimed.
4. .IE export link from Keith.

## Facts
- Prod staff console Access allowlist: accounts@gaiatalent.com, debanjan@prodcraft.fyi, diana@greenjobs.ie,
  keith@gaiatalent.com, rashieda.ely@greenjobs.ie, rashieda@greenjobs.ie.
- Merge via REST `gh api -X PUT repos/<r>/pulls/<n>/merge`; PR create and merge in separate calls; never push main directly.
- Member CSVs are never committed. DPA marker must be exactly `{"signed_on":"2026-11-26","signed_by":"Controller director"}`.
