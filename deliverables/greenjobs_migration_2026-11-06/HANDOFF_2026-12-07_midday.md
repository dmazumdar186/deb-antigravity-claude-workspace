# GreenJobs handoff, Mon 7 Dec 2026 ~10:45Z (session_01MJWNLmVyUkJhzM5bvug7T1 at ~320k tokens)

Read with `.claude/greenjobs/STANDING.md`, `qa/MASTER_OPEN_ITEMS.md`. Operator rules restated today: 100% verified before anything outward; every new build passes regression + smoke + sanity and the CI/CD pipeline; deploys are CI-only (merged #28); no "sorry" in client text; emails numbered, no signature.

## 0. FIRST: make the token cap a hard, global implementation (operator, angry, 7 Dec)
Root cause (verified): the cap/handoff hook lives in repo `.claude/settings.json`, which loads only when a session STARTS in the repo.
Handoff-created sessions start in /home/user with no repo (`origin: claude_code_mcp_seed`), so they never get the hook;
this session ran to ~320k with autocompact at the model default (980k). CLAUDE.md is text, it enforces nothing.
Do, in order, then drill:
1. Cloud environment setup script (update_environment, operator approves) writes user-level `~/.claude/settings.json`
   with HANDOFF_TOKENS=160000, CLAUDE_CODE_AUTO_COMPACT_WINDOW=200000 and the context-handoff hooks (Stop +
   UserPromptSubmit) pointing at the repo checkout; user-level settings load from any cwd.
2. `execution/infrastructure/context_handoff.py` + `.claude/hooks/context-handoff.sh`: create the next session WITH
   source_url=repo and source_revision=<branch> so project settings load too.
3. Drill: start a fresh cloud session, assert the hook is registered and fires (fail loud), record evidence.

## 1. Rashieda (A15)
- Sent this morning by operator (from prodcraft.fyi): ie 9 / uk 25. Final correct files: ie 10 / uk 25 (new rule below),
  given to operator with a replacement email (text in chat) at ~10:40Z; verify whether operator sent it.
  Three independent methods agree on the 35 addresses (one-off script, independent Python, branch button code).
- Rule (operator 7 Dec): old-platform registration counts if consent YES and (marketing yes, or the old site's
  newsletter field new_marketing = 1); explicit consent NO excludes; matched per board (a cross-board join leaked
  one person this morning). Plus new registrations with marketing_consent=1 and newsletter-form sign-ups; leavers and
  suppression excluded.
- Button: v2 merged to main in #28. Newsletter-box rule on branch `greenjobs/signups-newsletter-optin` (87993f25,
  tests green, matches prod 10/25) NOT audited, NOT merged: round-1 audit, then PR, merge, CI, staging, ask
  "approve promote of <sha>". Prod console Access policy verified: only Keith, Diana (2 addr), Rashieda (2 addr),
  operator. Preview PNG rendered from main (scratchpad, not committed).

## 2. Pipeline (#28 merged, main a3993e3d)
- CI on main was in progress at handoff (run 47800863197): check it.
- Operator actions outstanding (list in PR #28 body): GitHub environments production (reviewers, main only) and
  staging-gj (+ repo var GREENJOBS_STAGING_ENV=staging-gj), staging-gj secrets incl. the c88cef8 smoke token,
  GREENJOBS_LEDGER_R2_API_TOKEN. Until then CD cannot deploy staging-gj; staging-gj still runs 85816fa and its
  full smoke 401s (token mismatch, cef5702 vs c88cef8). Direct pushes to main are refused by the classifier: use PRs
  and merge via `gh api -X PUT repos/<r>/pulls/<n>/merge` after `.../ccr/ready_for_review` (operator said merge).
- Dispatch runs of greenjobs-ci scan the whole repo in SAST and fail on old findings: fix the changed-files step to
  diff against origin/main on workflow_dispatch.

## 3. A1 CV import
- R2 greenjobs-archive cv_inbox/uk/: 6,314 objects at 09:20Z. Fetch of 5104.zip re-running since ~09:55Z in the OLD
  container (sha skip); check the R2 count, the run dies with that container. Marker
  `.tmp/greenjobs_dpa_signed.json` must be exactly {"signed_on":"2026-11-26","signed_by":"Controller director"}.
- Content is mostly IE but filed under uk/: re-prefix before import. Second site's link from Strategies still missing.

## 4. Other open
- B9: `qa/B9_parity_measurement_2026-12-07.md`. Indeed/Monster/WTTJ blocked automation; operator to choose
  measuring through their own browser vs published sources. Top GreenJobs gaps: duplicates 22% UK, UK board 49%
  IE/abroad, alerts hidden.
- prefix-cut branch fd5377a: reviewed PASS-with-conditions; merge fd5377a alone (cherry-pick), CLAUDE.md is at 6993/7000.
- Tracker: 59 rows, 43 OPEN. Brain eval WARN fix and Gmail sweep (before 21:00 CET) not started.
