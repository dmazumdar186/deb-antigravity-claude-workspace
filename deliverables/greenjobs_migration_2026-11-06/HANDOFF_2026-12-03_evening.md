# GreenJobs handoff, Thu 3 Dec 2026 ~16:15 UTC (supersedes HANDOFF_2026-12-03_afternoon.md)

TOKEN RULE (operator): 75% of the weekly limit used, must last to Sun 6 Dec. Minimal tokens: no polling, read
narrowly, one worker per job (never 4 lenses + panel separately: one combined reviewer per text, the 11-panel only
for client-bound text), short replies. Rules in force: evidence for every claim; nothing assigned to the operator;
client text only as "SEND THIS TO <recipient>" in chat (never Gmail drafts/sends); promotes/prod changes need the
operator's explicit word.

## Live now
1. Release B5.1 `a774da13` (branch greenjobs/commit-b5) on both boards. Switch done 10:10Z.
2. 16:00Z: 89 dead imported jobs closed (Strategies DELETED/EXPIRED shown live: 70 ie, 19 uk). Before-rows in R2
   `greenjobs-backups/release/prod_close_nonlive_before.json`; audit rows request_id `fix-close-nonlive-strategies-2026-12-03`.
   ie list/api 106 live. 0 applications to those jobs after 10:10Z.
3. Importer fix (live iff JobStatus LIVE and closing_at > import instant): `b15c78fc` on work branch
   `claude/fervent-galileo-nmmm0j` (worktree `.tmp/gj_branch`). Run any import (row 9c 18:05Z, profiles only) from that tree.

## Sent / handed to operator today
1. Keith CV-links note (all lenses PASS). When links arrive: download both CV files, check they open, import via
   dpa_guard (runbook rows 5-6), reconcile counts, confirm to Keith (he replies to Paul; Strategies delete in 1 week).
   Password: scratchpad `cv_export.env` (0600; lost if container is lost: it is in Keith's 13:54 forward, Gmail 1a23c2fc5a1a57f7).
2. Staff Q&A email (final: `outbound_2026-12-03/EMAIL_STAFF_QA_1700_FINAL.txt`, sources `SOURCES_staff_qa_1700.md`).
   It commits us to: page title count fix, salary summary fix, Keith's B Corp link + "Why GreenJobs" text + ticker above
   "Latest Roles". Client questions A-H at its end await answers.

## In progress (workers may have finished; check branch heads, do not redo)
1. B5.3 `greenjobs/commit-b53` (worktree `.tmp/gj_b53`, from a774da13): salary summary 0-disclosed bug; /api/stats vs list
   live predicate; static title count (raw HTML says 168/92: rebuild Pages with `--stats-json` from live /api/stats after
   any deploy, see afternoon handoff s4 step 3); B Corp link; Keith "Why GreenJobs" text verbatim; ticker above "Latest Roles";
   maybe live.js full-timestamp closing compare. Next: tests, one combined review, stage, ask "promote B5.3".
2. B5.2 privacy page `greenjobs/commit-b52` (worktree `.claude/worktrees/agent-a7106d3cf7ca03e2a`, head 59ac8f21+):
   operator decided: CV search of imported members on legitimate interests; backups kept 45 days. Worker applying both +
   adding an R2 lifecycle rule (45 days, backup prefix only; evidence `qa/evidence/switch_2026-12-03/backup_lifecycle_45d.txt`).
   Next: one combined review of the diff (round 2; round 1 findings all applied in 59ac8f21), stage, ask "promote B5.2".
   Better: merge B5.2 + B5.3 into ONE release to save a promote/smoke/review cycle.

## Before Sun 6 Dec (Strategies off)
1. 1,435 applications (ie 224, uk 1,211) in Strategies' counter but not downloads: check via admin ourselves.
2. Sector-site own data check via admin. 3. Restore drill on post-cutover DB. 4. Deliverability header check on a real
   mail. 5. Support mailboxes exist (info@greenjobs.co.uk; Rashieda is rashieda.ely@, not rashieda@).
6. Test-data cleanup awaits operator "delete the test data" (3 debanjan+ accounts, 4 console TEST employers, 15 closed
   TEST jobs, 5 test subscriptions; ids in afternoon session notes / PRIORITY_MATRIX).

## Matrix additions (qa/PRIORITY_MATRIX_2026-12-03.md, not yet written)
1. S1 fixed: dead imported jobs live (rows closed, importer fixed). 2. S2: sign-in links (one-time code in URL) recorded
   by Cloudflare Workers Logs; next release. 3. S3: live.js date-only closing compare (job visible until midnight).
4. S2: company pages stale (client question A). 5. Banner ads off-site (question C).

## Update 16:3x UTC (privacy worker done)
1. B5.2 privacy decisions applied: greenjobs/commit-b52 head 8ceb57bf (CV search on legitimate interests, backups 45 days);
   privacy tests pass; re-run test_build.py once before staging. Text export `.tmp/redteam/drafts/privacy_b52.txt`.
2. R2 rule `d1-backups-expire-45d` live on greenjobs-backups prefix `d1/` only (commit f15ddadf, evidence backup_lifecycle_45d.txt).
   D1 Time Travel 30 days. Offsite S3 copy is off (DPA approval false); when built it needs its own 45-day rule.

## Update ~16:45 UTC (B5.3 worker done: greenjobs/commit-b53 head 713ab4a9, tests 3128/472/79 pass)
1. S1 LIVE: Strategies salaries are stored x100 and "competitive" as 0/0, so job pages show e.g. "€5000k–7500k" and "€0",
   and the salary summary counts 0. Real: ~41 of 106 ie and ~40 of 84 uk disclose (medians ~€70k / ~£49k).
   Importer fixed on b53 (`strategies_salary()`); data fix `ops/d1_salary_minor_units_fix_2026-12-03.sql` (idempotent) NOT run:
   needs the operator's word, back up affected rows to R2 first (as prod_close_nonlive_before.json), then purge/wait 5 min (edge cache 300 s).
2. Staff Q&A email answer 12 ("Only 5 of the 106 ... give a salary figure") is WRONG if not yet sent; if sent, a short correction is owed.
3. Stats 176 vs 106 was the 300 s edge cache; no code bug. live.js day-compare is intentional (no change).
4. b53 also has: B Corp hero link (bcorporation.net), Keith's "Why GreenJobs" text, ticker above "Latest roles".
   Merge b52 + b53 into one release, one combined review, stage, ask "promote".

## Update ~16:55 UTC (old window stopped here by operator)
1. Staff Q&A email WAS SENT (answer 12 "Only 5 of the 106" is wrong): a short correction to Diana/Rashieda/Keith is owed,
   via one combined review, "SEND THIS TO".
2. Salary data fix APPLIED on production (operator: "fix the salaries"): before-rows (67,893 strat rows matching) in R2
   `greenjobs-backups/release/prod_salary_fix_before.json`; ran b53 ops/d1_salary_minor_units_fix_2026-12-03.sql (wrangler
   printed a spurious "Not currently importing anything" after the file run). Post-check D1 live rows: ie 106 live / 42
   disclose a salary, uk 84 / 40; 0 rows > 400k; 0 zeros. Still to do: check a job page (e.g. ie:strat:11519522 should show
   €50k–75k) and /api/stats after the 300 s edge cache.
3. Operator said "promote B5.3" (13:xx not yet done): b53 head 713ab4a9 is NOT staged and not reviewed. Do: merge b52
   (8ceb57bf) into b53 if wanted, stage.sh, staging smoke, one combined review, then promote per afternoon handoff s4
   (incl. Pages rebuild with --stats-json, production smoke, record-smoke). The operator's "promote B5.3" covers B5.3 only.

## Support-ticket CSV (decided earlier 3 Dec; recovered from the old window's transcript)
Operator asked: is a 3-month export of GreenJobs customer tickets enough? Answer (independent peer review, pipeline-auditor):
good but not alone: 3 months is old-platform incidents only, biased to the old UI. Ask GreenJobs for:
1. the last 12 months of tickets (seasonality: yearly posting/renewal cycles and rare issues a quarter misses);
2. the info@ and Rashieda (rashieda.ely@) mailbox exports, including auto-replies;
3. a short UAT session with staff on the top journeys.
And on our side: run the real top-10 journeys as a daily canary; mine our own D1 audit_log and mail failures from week 1
for the new platform's incident shape. Not yet requested from the client (goes in the next client email, via review).
