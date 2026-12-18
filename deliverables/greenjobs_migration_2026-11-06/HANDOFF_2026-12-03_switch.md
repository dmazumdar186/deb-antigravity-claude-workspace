# GreenJobs switch handoff, Thu 3 Dec 2026 (written 3 Dec ~00:15 UTC)

Repo deb-antigravity-claude-workspace, `main` (5037b1cb or later). Runbook: `build/CUTOVER_RUNBOOK.md` §2 from row 1.
UTC = Irish time. Hard stop 14:00 for every promote / DNS / key row (overrun rule in §2).

## 1. Read first (narrowly)
1. `build/CUTOVER_RUNBOOK.md`: the "Commit B =" line (~468), the §2 shell block, rows table, Appendix A.
2. This file. Then `qa/evidence/decision_switch_day_approvals_2026-12-02.md` (operator decisions).

## 2. Session setup (exactly as the runbook §2 shell; summary)
1. DPA marker (§2 "Prepared" item 3) in BOTH trees: the tracked checkout `$MAIN` (release rows) and the data worktree
   `$DATA=.tmp/gj_data` (origin/main; rows 5, 6, 9b, 9c). `npm ci` in both (wrangler is not preinstalled).
2. Ledger: `release_ledger_r2.py pull --names staging_A.json staging_B3.json staging_B2.json --execute`.
3. BUILD_TOKEN: generated once by the shell into `.tmp/greenjobs_release/prod_build_token` (0600, never printed). No operator step.
4. Strategies login: Keith's "Admin login" email (25 Nov) in the connected Gmail; env only, never echoed.
5. Row 1 preflight: check `/usage` at 07:00; under ~40% left -> a Claude Code session on the operator's laptop is the fallback (row 1 lists the env).

## 3. Release
1. **Commit B = B3 `1d5fd927858ab7e8a506b694655cadb756431a39`** (branch greenjobs/commit-b3-golive), record R2
   `release/staging_B3.json`. Row 3b promotes it. 425/425 tests; check-config --golive ok; staged staging-gj, smoke PASS 52;
   staff console browser tests PASS on both sites (`qa/evidence/staff_console_staging_2026-12-02.md`).
   B3 = B2 + fixes found 2 Dec night: employer posting from the page (400), free Featured by employer edit, cross-posted
   jobs (one shared id; edit / close / reopen reach both sites), absolute View-live links, signed-out /employer/ redirect,
   stored XSS in job descriptions (allow-list rebuild; CSP hashes template scripts only; 2,030/2,030 production
   descriptions render identically), applicants page batched (production job with 1,024 applications), console
   "New job" form reset (could overwrite the edited job), staging-only Access vars (cf3b67a3).
2. **Fallback B** = B2 `d6cde833` as staged (`staging_B2.json`), employers' jobs posted by staff (runbook §2 Fallback,
   ~R:470-483). From B3, `rollback.sh` lands on A, not B2: returning to B2 is a re-promote.
3. Mail fault = mail kill switch (delete RESEND_API_KEY / RESEND_ALERTS_API_KEY), never rollback to A (A drops CVs).

## 4. Operator decisions in force (do not re-ask)
1. First real mail is row 12 (no staging live-mail window).
2. Alerts GO at the switch, consented only. Strategies' job-alert emails stop ONLY after ours are proven (row 12b).
3. Resend plan: as Diana stated (26 Nov "Resend done"). No further ask.
4. No go/no-go; a red reconcile does not stop the flip. The operator cannot do technical fixes: we do them.
5. DMARC: `_dmarc.greenjobs.ie` TXT `v=DMARC1; p=none;` added 2 Dec 18:52 UTC (matches .co.uk; commit db8ecc1, `ops/dns_parity_exclusions.json`).

## 5. Scheduled after the 14:00 stop
1. Row 15 at 16:00: task `trig_01HBSQT5LSRms29cb9tfoB39` (fresh session, read-only, Telegram line).
2. Row 9c at 18:05: **primary** = before 14:00 this session calls `send_later` at `2026-12-03T18:05:00Z` with
   "Run row 9c now per CUTOVER_RUNBOOK Appendix A, task 9c, steps 1-6, in this session" (only this session has Gmail
   for the Strategies login). Second path: task `trig_016rBm86H7U2ieDhgyPdRSfR` (no Gmail: stops with a Telegram line
   if no login). Third: Fri 4 Dec before 08:45 UTC.
3. Monitors: the live monitor session was told (2 Dec 23:00) to start the uptime probe only from 10:30 UTC and only once
   www.greenjobs.ie/api/health is the new platform; DNS changes 09:00-12:00 are the planned flip; no DNS changes from
   the inbox check this week.
4. P16 evening pull, ~19:00 UTC, actor **Us** (this session: the login code comes by Gmail). Start only after 18:00
   (profiles) AND after row 9c printed `9c: both exit 0`, so no two Strategies logins overlap. Diagnosis (3 Dec,
   offline from R2 `strategies_export/`, counts only, bot fixed at this commit): rows ie/uk recruiters 419/1,621,
   members 30,175/147,808, profiles 15,558/75,196, jobs 19,456/53,642, applications 24,097/254,206, alerts 17/92.
   Applications equal Jobs.NoApplications job by job (0 jobs short); the admin "Site Applications" counter is
   224 (IE) / 1,211 (UK) higher = applications whose job is no longer in the Jobs report (deleted jobs), which no
   Download Report returns. UK members +3 = the admin figure was read before 3 sign-ups. Recruiters, profiles, jobs
   and alerts have no admin counter seen yet. In ONE new `python3 $GJ/dpa_guard.py run -- bash` in `$DATA` with the
   §2 shell, the DPA marker line (runbook §2 Prepared item 3) and the Strategies login as env only:
   ```
   python3 $GJ/strategies_export_bot.py --live --discover --via-origin --sites ie,uk --out $GJ_RUN_DIR/disc
   grep -ho '"text": "[^"]*([0-9,]*)"' $GJ_RUN_DIR/disc/discover_ie.json $GJ_RUN_DIR/disc/discover_uk.json
   # type each counter that names a report into {"ie": {"candidates": n, ...}, "uk": {...}}; applications is read
   # by the bot itself (total_regex "Site Applications (n)"); a report with no counter stays out of the file
   printf '%s' '{"ie": {}, "uk": {}}' > $GJ_RUN_DIR/typed.json   # edit with the counters above
   python3 $GJ/strategies_export_bot.py --live --via-origin --r2 --sites ie,uk \
     --reports recruiters,candidates,profiles,jobs,applications,alerts --since 2005-01-01 --until 2026-12-03 --months 12 \
     --refresh recruiters,candidates,profiles,jobs,applications --pull-id p16_2026-12-03 \
     --admin-totals $GJ_RUN_DIR/typed.json \
     --evidence $MAIN/deliverables/greenjobs_migration_2026-11-06/qa/evidence/export_reconciliation.json
   ```
   Never `--accept-no-total` here (P16 refuses it). Default prefix `strategies_export/` (the archive); UK jobs stay in
   quarters (config `max_window_months`), so windows are 22 per line, UK jobs 88. Runtime ~3 h 15 min (sites one after
   the other: jobs ~83 min per site, the rest ~15 min per site, reconcile ~5 min), done by ~22:30 UTC; must not run
   into 08:45 Fri (profiles). Exit 6 = a new login code: put it in the code file, re-run the same command (same pull
   id resumes). Expected: exit 4, candidates MATCH (Strategies is frozen since the flip, so counters and rows agree),
   applications MISMATCH (-224 / -1,211), jobs FLOOR_PASS, recruiters, profiles and alerts UNMEASURED, unless the discover shows a counter. Then
   `python3 $GJ/ops/acceptance_score.py` and commit the evidence. P16 PASS needs Strategies' counts (one question to Keith for Strategies,
   client text via /redteam): "Please send, per site, how many recruiters, jobs, members with profile
   data and Jobs By Email alerts are in your database, and confirm whether the 224 (IE) / 1,211 (UK) applications
   counted under Site Applications but missing from the Job Applications report belong to deleted jobs."

## 6. Owed to the client today (text only via /redteam; the operator sends; never draft or send)
1. Diana: "ready" reply in her login thread once the production admin page is checked (row 12). Include, in plain words:
   staff sign in at www.greenjobs.ie/admin/ with the emailed one-time PIN; a job ticked for both sites is managed as
   one (edit / close reach both); descriptions need at least 20 characters; credits/reports questions -> where to ask.
   Ask Rashieda (or whoever reads info@) to confirm the row-12 test mail arrived.
2. Diana: an email when the row-9b catch-up is done.
3. Keith: the 12:00 status note (row 14; event triggers, not clock times) and, after row 12b passes, "please ask Paul
   to stop Strategies' job-alert emails".

## 7. Known open (medium/low, not blockers)
1. Employer posting never run in a browser (needs a mailed link): row 12 covers it live.
1b. Imported-account sign-in never tested before today (HANDOFF_2026-12-02_evening item 1): row 12's recovery + sign-in on
   both boards is the first run, on production, by us before 14:00 (staff PIN and links reach debanjan@prodcraft.fyi, read in the connected Gmail). It is the release proof for existing account holders.
   Row 12 uses an imported CANDIDATE only. Add one imported EMPLOYER (recruiter) account, same recovery route
   (`/admin/accounts`, ticket `golive-signin-test-employer`, pick it by a read-only D1 query: imported, never signed in),
   sign in by link on both boards and reach the employer console, then re-attach it to its original address.
1d. Acceptance score (operator floor 97%): offline re-score 3 Dec 09:30 = 257/262 = 98.1% excluding 51 blocked (online URL
   checks). E54 now PASS (`qa/evidence/site_tags_2026-12-03.json`: only GRJ2/5104 (ie) and GJUK/5105 (uk) exist, all imported,
   0 dropped). P16 still FAIL until today's cutoff export + 9b catch-up reconcile MATCH. Re-score online after row 6 and
   after 9b (`--bar 97`) and record it. Not a go/no-go (decision 4), but report the number.
1e. Sector sites: the GreenJobs exports carry no sector-site tag, so any sign-ups held by the 8 sector sites themselves are
   not in our archive. Keith said sector posting "goes to another site automatically" (REVIEW_2026-11-16 row 1), i.e. they
   show GreenJobs data, so none is expected. Confirm before Strategies closes on 6 Dec: one question in Keith's 12:00 note
   (via /redteam): do the 8 sector sites hold any sign-ups, CVs or job alerts of their own, separate from the two boards?
1f. P16 needs Strategies' own counts (the bot cannot read them): in the same 12:00 note, ask Keith to get from Strategies, per
   site, the number of recruiters, jobs, members with profile data and Jobs By Email alerts, and an export (or confirmation
   they belong to deleted jobs) of the 224 (IE) / 1,211 (UK) applications counted under "Site Applications" but absent
   from the Job Applications report. Their answer goes in `--admin-totals`; tonight's pull (§5 item 4) then re-grades.
   Until then P16 stays FAIL honestly (no --accept-no-total).
   Re-verified 3 Dec at 1d5fd927: node tests 425/425, `release.py check-config --golive` ok (exit 0).
1c. Strategies' CV export is due the afternoon of Thu 3 Dec (CLIENT_ASKS_MINIMISED K5); the operator confirms receipt (K15), we import. On arrival, put the files under
   `$GJ_RUN_DIR/cvs/<site>/` (runbook rows 5-6 note, line ~335), import them and reconcile CV counts source vs target; none by Fri
   morning -> ask Keith via the morning note (client text via /redteam).
2. Privacy page still the old text (passwords, "no CV database"): fix in Friday's release.
3. Continuity gate fails for all 8 GreenJobs functions (some only partly: `ci_release` lacks 1 workaround): build the register after the switch.
4. Alert/reminder mail has no send interval (60 subscribers); CV search scans the newest 2,000 CVs; apply refused when
   the browser clock runs fast; some legacy URLs 404; no alert on Worker 5xx; description-length error text unclear;
   3 failures in `smoke/test_release_first_deploy.py` pin pre-flip dry mail values (fix after the switch).

## 8. Evidence (2 Dec night)
`qa/evidence/`: `mail_readiness_live_2026-12-02.json` (20/21 measured PASS), `panel_audit_golive_2026-12-02.md`,
`qa_independent_2026-12-02.md`, `panel_audit_round2_2026-12-02.md`, `qa_independent_round2_2026-12-02.md`,
`staff_console_staging_2026-12-02.md`, `staging_rehearsal_2026-12-02.json`.

## 9. Rules
Delegate heavy work; short replies; outward text only via /redteam; never send email or create Gmail drafts; member
data only inside dpa_guard run folders; commit + push branch and main after each unit; a repo hook rejects shell
commands containing a bare `*` (use count(1), quoted globs).
