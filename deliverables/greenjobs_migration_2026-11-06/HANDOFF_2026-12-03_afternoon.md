# GreenJobs switch, Thu 3 Dec 2026: afternoon handoff (written ~11:45 UTC by the morning session)

Every fact below was read live this session; evidence paths given. Repo `deb-antigravity-claude-workspace`.
Branches: work `claude/fervent-galileo-nmmm0j` (merged to `main`), release `greenjobs/commit-b4` (head 07ec63d6).
Evidence folder: `qa/evidence/switch_2026-12-03/` (row 12 results, B4 staging e2e, smoke, DNS flip log, reconcile gates,
the exact shell scripts used: `scripts/gj_env.sh`, `scripts/row5.sh`, `scripts/row9b.sh`).

## 1. State of the switch (done, verified)
1. Rows 1, 2, 3, 3b: B3 `1d5fd927` promoted 10:00 UTC; 7 Worker secrets present (wrangler secret list = 7).
2. Rows 5-6: cut-off export since 27 Nov (profiles from R2 `strategies_export/delta_2026-12-02` because Strategies refuses
   the profiles report 08:45-18:00 UTC); import exit 0; all 4 reconciles gate pass, missing 0 / mismatched 0
   (`row6_reconcile_gates.txt`).
3. Row 7: DNS flipped 10:10:09Z (.ie) / 10:10:12Z (.co.uk) (`dns_flip.log`, R2 `release/prod_row7_dns_flip.log`); other
   records unchanged (73 / 16); both sending keys put; boards 200 from 10:11:15.
4. Row 7b/7c: 8 sector domains -> live board filtered by sector (all 8 forward to `/uk/jobs/?sector=...` since commit
   4487f2d9; 16/16 hosts OK).
5. Row 8: production smoke PASS for B3 (run with `scripts/environments_www.json`: production smoke must target `www.`
   hosts; apex 301s to www). Fixes made live: zone Browser Cache TTL set to 0 (respect headers) on both zones; Pages
   rebuilt with `--stats-json` from live `/api/stats` (home figures 163 / 88) and redeployed (a plain `release.py promote`
   rebuilds from the snapshot and regresses this: after ANY promote, re-run that rebuild, see section 4 step 3).
6. Row 8b: 0 applications to re-queue.
7. Row 12 (B3, production, real browser): 63 PASS / 3 FAIL from 2 defects, both handled (`row12_results.md`):
   a. job titles HTML-escaped ("&amp;"): D1 fixed (2,881 job titles + 69 employer names via html.unescape; before-values
      in R2 `release/prod_entity_fix_before_*.json`); importer fixed on the work branch (commit c8d8ef49).
   b. alert confirm 403 (`origin_not_allowed`, confirm page `no-referrer` -> Origin null): fixed in B4.
   Test accounts restored in D1: `acct:4fd84945cebf5502234875b0` -> test@greenjobs.co.uk; `acct:5ae4809dda56e41098ff8612`
   -> jobboard@strategies.co.uk (its employer logins re-enabled, ours disabled, pending recoveries cancelled).
8. Data clean-ups live: Strategies test job `uk:strat:10000250` ("jvjhhb") closed (410); contact name "Patrick O'Loughlin".
9. Monitoring: GreenJobs Worker uptime mails and UptimeRobot both proven end to end today (two 522s at 10:10:54 during
   Pages domain activation; four UptimeRobot "UP" at 10:14-10:19).

## 2. Running or pending (owner: the next session)
1. **Row 9b catch-up** (started ~10:24 UTC in the morning session's container, inside dpa_guard, script
   `scripts/row9b.sh`; full job history per site, then import of changed rows). If the morning container is gone or the
   run failed, re-run it: it is idempotent (done windows are skipped via R2 manifests). Strategies login: Keith's
   25 Nov "Admin login" email (Gmail thread 1a2134f617fc2094); put it in env only (STRATEGIES_USER_/PASS_ IE and UK),
   never in a file in the repo or a log. DPA marker per runbook §2 Prepared item 3.
2. **After 9b applies: re-run the title fix** (9b used the old importer): count
   `SELECT COUNT(1) FROM jobs WHERE title LIKE '%&#%' OR title LIKE '%&amp;%'` (and employers.name); if > 0, html.unescape
   them as this morning (save before-values to R2 first). Diana was told "now being fixed on every job".
3. **Row 9c at 18:05 UTC** (profiles full range; runbook row 9c) and its reconciles; use profiles from 9c, not $P
   (no 08:15 profiles exist today; `row9b_recon` must assemble profiles from `strategies_export/delta_2026-12-02`).
4. **Row 15 at 16:00** (read-only re-check, runbook Appendix A) and the 12:00 status note to Keith (row 14, via /redteam,
   operator sends) are owed; include the sector-site question (handoff `HANDOFF_2026-12-03_switch.md` §7 1e) and P16
   counts question (§7 1f).

## 3. B4 release (ready; promote needs the operator's explicit "promote B4" in the new session)
B4 `07ec63d6e43bb59aca55c59c80a30417511c59a8` = B3 + (1) list-mail pages `Referrer-Policy: same-origin` (alert confirm 403
fix), (2) staff console Copy button (new job, original untouched, closing date required), (3) `/jobboard/admin[/*]` 301
`/admin/` in Pages `_redirects`. Evidence: platform tests 433/433; `check-config --golive` ok; staging-gj smoke PASS
(staging record R2 `release/staging_B4.json`); browser e2e on staging 57 PASS / 0 FAIL / 3 not runnable on staging
(real-mail links) (`b4_staging_e2e.md`); production promote dry run exit 0. The auto-mode permission classifier blocked
the production promote twice: the operator must say "promote B4" (unconditionally) in the new session.
Known limit: copying a cross-posted job resets the second board's region to its default (staff check before Save).

## 4. Steps after "promote B4" (in the release checkout = repo root, HEAD must be 07ec63d6)
1. `source scripts/gj_env.sh` equivalent (copy from evidence `scripts/gj_env.sh`), then
   `GREENJOBS_RELEASE_TARGET=production python3 $GJ/deploy/release.py promote --sha 07ec63d6e43bb59aca55c59c80a30417511c59a8 --staging-record .tmp/greenjobs_release/staging_B4.json --accept-no-access-staging --execute`
   (`staging_B4.json` is in R2: `release_ledger_r2.py pull --names staging_B4.json --execute`). Then
   `r2keep $LEDGER/deploy_record.json prod_B4_deploy_record.json`. Rollback = `rollback.sh` returns to B3 (previous).
2. Hard stop 14:00 UTC for promote / DNS / key rows (runbook §2 overrun rule). After 14:00 B3 stays; Diana keeps "not yet".
3. Re-run the Pages rebuild with live stats (`curl /api/stats?site=ie|uk` -> `stats-ie.json`/`stats-uk.json`; build_site
   with `--stats-json ie=... --stats-json uk=...` and the flags in `promoteB4.log`/row 3b log; `deploy_cloudflare.sh`).
4. Production smoke with `--config scripts/environments_www.json` (must PASS; `redirect_ids_from_live_api` true), then
   `release.py record-smoke`.
5. Production browser checks (real mail lands in the connected Gmail at debanjan@prodcraft.fyi): staff Copy on a TEST job
   (close everything after); job-alert sign-up -> confirm link -> confirm succeeds (no 403); `/jobboard/admin/` 301 /admin/.
6. Then give the operator the Diana confirmation (thread "Re: GreenJobs: Thursday's switch...", via /redteam): Copy is
   live, with the how-to (Copy, set a new closing date, check details, Save; original unchanged).

## 5. Client messages (all via /redteam; operator sends; never draft or send ourselves)
1. Sent by the operator today: sectors reply (10:10), sector-sites reply, titles/copy reply ("Copy: not yet",
   `outbound_2026-12-03/EMAIL_DIANA_TITLES_COPY_SENT.txt`). **Open promise: confirm Copy is live in that thread.**
2. Owed: Diana "ready"/9b-done email; Keith 12:00 status note (+ sector-site and Strategies-counts questions).
3. Diana's questions so far are all answered. Check the inbox (search in section 6) for new ones.

## 6. Operator rules in force today (do not re-ask)
1. Every response states only what evidence gathered that turn verifies (brain lesson 2026-12-03).
2. Nothing is assigned to the operator: actors are us or the GreenJobs team (brain lesson 2026-12-03).
3. Token budget is tight (65% of the weekly limit used on 3 Dec; must last to Sun 6 Dec): one worker per job, read narrowly,
   no polling, no re-runs of evals unless asked.
4. Inbox check on request only: Gmail search `newer_than:2h (from:(accounts@gaiatalent.com OR keith@gaiatalent.com OR rashieda@greenjobs.ie) OR subject:greenjobs) -from:no-reply@send.greenjobs.ie -from:alerts@alerts.greenjobs.co.uk`.
5. Strategies switches off Sun 6 Dec; no rollback to Strategies.
