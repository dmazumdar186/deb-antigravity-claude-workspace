# HANDOFF 9 Dec 2026 (evening): fix everything, test, tell Keith, Diana, Rashieda

Operator, 9 Dec: "we need to fix everything, test and tell Keith, Diana and Rashieda". Also: "make sure this is
tested not skipped", "DO NOT SKIP ANYTHING", "100% test coverage, 100% user journey coverage".
Previous session stopped at 93% of the 5-hour usage window. Run this in a FRESH session after the window resets.

## Usage rules for this run (the 5-hour cap stopped the last one)
1. At most ONE worker at a time, on `claude-sonnet-5-5`, briefs <= 400 words, returns <= 200 words.
2. Main session judges only. Email review: one round of 4 lenses, run once, at the end.

## State (verified live 9 Dec)
1. Release A 47773687 LIVE on both sites. Staff sign-in IE + UK PASS, /api/admin/jobs 200 on www.* at 15:35Z
   (qa/evidence_release_47773687_staff_apply.md). Use www.* hosts: the apex 301s and the Access cookie is per host.
2. CHM duplicate link disabled on prod (MASTER G72). CHM has one usable UK employer, uk:strat:64739, 22 credits.
   Not proven: a real new post by CHM.
3. Real apply with CV on live: BLOCKED (MASTER G74). 0 of 249 live jobs route mail to an operator address.
4. Release A2 work is pushed as WIP (UNREVIEWED; the workers were stopped mid-step):
   1. Editor v2: branch `claude/editor-v2-wip` (56c5fcdf).
   2. F24/F25/F26: branch `claude/gre6-employer-pages-wip` (a553ce24). That worker was stopped while putting its
      fix back after a pre-fix test, so diff it against 3bf05160 and confirm the fix is present.
   3. Also in A2: fx-label-rounding d2b41e70, editor-truncated-tail 417b9264.
5. `claude/clever-gates-ojqtcb` is not merged to main (main = 47773687). Merge it first, with the recipe in CLAUDE notes.

## Runbook (in order; stop and report at the first failure, never skip)
1. Real apply with CV on live. Check that a new job triggers no job alert or feed push to real candidates. Then
   staff posts an internal test job with an operator apply_email; apply as an operator plus-alias with a synthetic
   PDF CV. Confirm the application row, the CV object, both mails in the INBOX and the profile view. Then remove
   the job. Ids only in evidence.
2. A2: review both WIP branches, then merge into one release branch. Run node --test on the full platform suite,
   then CI, then staging-gj FULL smoke with 0 SKIP, then promote, then the post-release checks (staff sign-in IE+UK,
   /api/admin/jobs 200, real apply with CV, mail in inbox). Roll back first on any failure.
3. User journeys on live, each role: candidate (search, apply with CV, profile), employer (sign in, post with full
   details, edit description, see applications), CHM post, staff admin. Record PASS/FAIL per journey.
4. MASTER_OPEN_ITEMS + MISTAKES_LEDGER updated in the same commit as the evidence.
5. Email to Keith, Diana, Rashieda: /redteam, numbered points, no signature, text in chat only (do not send or
   draft). Only proven-on-live facts.
6. Gmail sweep. NO 21:00 stop tonight (operator 9 Dec: "we cannot stop at 21H tonight, we need to fix everything"); run to the end. If the 5-hour window nears 90%, finish or roll back the current release step, push, and write the next handoff.

## Still running
UK CV chain watcher (shell, no tokens): log at scratchpad cd/prd_uk_full4.log in the old container. This log is
not visible from a new container. Re-read progress from D1 instead.
