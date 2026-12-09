# HANDOFF 10 Dec 2026, start 09:00 CET (operator: "stop working now, start at 9H CET tomorrow")

Weekly credit at 67% used (operator, 9 Dec 21:17 CET). Pace: (33% left) / (days to Sun 07:00 reset) per day.
Operator order: "ALL CUSTOMER JOURNEYS HAVE TO PASS, ALL TEST CASES SHOULD BE RUN, NOTHING CAN BE SKIPPED.
I NEED TO KNOW THAT 100% TEST RUN WAS DONE."

## State at stop (9 Dec ~20:20Z)
1. Release A2 NOT run. Branch `claude/release-a2-2026-12-09`: eba5bd15 fixed 3 editor bugs. The suite stood at
   628 pass / 1 fail (the editor corpus test). Worker a085079f275101088 was told to stop and push its work as a
   commit starting "WIP:". Read that branch's log first; the tests on it are UNREVIEWED and may be red.
   Agreed test change (do not re-open): byte-identical roundtrip assertion replaced by unedited save byte-identical
   + `edited_save_text_changed.length === 0` + idempotent second save. Open: the literal &nbsp;/&lt; on the
   public page (961 closed jobs); 59 glued jobs (1 live: ie:strat:11509534). Corpus export
   .tmp/corpus_2026-12-09/ is container scratch: re-export if missing.
   Worker a085079f275101088 stopped with NO code change (branch still 8e8eb3ee). Its offline findings:
   1. public_code: 960/961 reproduce, all closed, all plain text (837 `&nbsp;`, 123 `&lt;`). 26,392 plain rows
      hold entity codes (mostly `&#x..;`) shown literally; 88 become HTML once decoded (e.g. ie:strat:782019).
      Fix: decode plain entities in descriptionHtml and storedToEditor the same way.
   2. public_glued: mostly detector false positives (phrase already on one stored line). Real glue:
      uk:strat:11351936 (empty `<p></p>` dropped, joins neighbours). Check uk:strat:11512796.
   3. Corpus files are in .tmp/corpus_2026-12-09/editor/.
2. CV 1:1 (qa/evidence_cv_bijection_2026-12-09.md): DATA 1:1 with 0 violations; 13,496/13,496 served bytes match.
   DISPLAY NOT PROVEN: one `current` CV shown, no site filter (3,046 dual-edition people see the IE CV on both
   sites); 6,986 imported CVs hidden on 6,214 accounts. cvUpload (accounts, lines 576-590) DELETES previous
   versions beyond ACCOUNT_CV_KEEP_VERSIONS=2 on a new upload: imported CVs can be lost. FIRST task tomorrow:
   a test that fails today, then stop the pruning and list every CV tagged by site. B2 live proof needs go-ahead.
3. Access invariants (commit 1bfac88d, on main): I1 93 fails, I2 11, I3 7, I4 0. Manual review pending.
4. G78 (CHM reply): SENT by the operator; re-verified 19:52Z.

## Committed plan (operator: "remember what you said will be built"). Code, not promises, in this order
1. Invariant check over all ~171k prod accounts, read-only, no AI: 5 questions (login reaches profile per site;
   every employer with jobs reachable; each candidate profile has exactly one login; every CV object exists with
   one owner; no account stuck on an expired employer while a live one exists). Any fail blocks release + alerts.
   Built: access_invariants.py. To do: wire into the release gate and the alert.
2. Release gate counts tests: fewer than 97/97 matrix cases run, or any SKIP, blocks the release (SKIP = FAIL).
3. Staging seeded with masked production data so the 97 cases run on real data shapes.
4. Hourly synthetic journeys on live with a test account: candidate sign-in IE + UK, employer sign-in, apply
   with CV, staff admin, mail in inbox. Alert within the hour.
5. "Done" only with a report file carrying a run ID from that turn; else NOT PROVEN.
Token rule: steps 1, 2, 4 are plain scripts (0 tokens per run). Grinding on claude-sonnet-5-5; one daily release.

## Order tomorrow
1. Read the A2 branch WIP commit; finish the corpus fix to 0 fail / 0 skip.
2. Build plan step 2 (test-count gate) BEFORE releasing A2, so A2 is the first release it gates.
3. Run all 97 cases on staging; any case that cannot run is a FAIL to fix, never a skip.
4. Release A2 per the release checklist (full smoke 0 SKIP, promote, staff sign-in IE+UK, /api/admin/jobs 200,
   real apply with CV, mail in inbox; roll back first on any failure).
5. Then plan steps 1 (wire), 3, 4; CV 1:1 re-run; G76 + candidate confirmation mail in the next release.
6. Gmail sweep before the session ends.

## Incident to investigate (operator saw it 9 Dec 23:28 CET)
1. Uptime alert: www.greenjobs.co.uk/uk/jobs/ timeout at 19:40:54Z (Gmail 1a25c53004071ed4). Only 1 alert in 2 days;
   the cron checks every 10 min and re-alerts hourly, so no repeat = it recovered. Live check 22:28Z: /uk/jobs/ 200 x3
   (0.3-1.7 s), /ie/jobs/ 200 x3. Possible cause, NOT PROVEN: the CV serve check (12 parallel downloads, started
   ~19:33Z) ran at that moment. Pull Worker logs/analytics for 19:30-19:50Z; a timeout on 1 of ~6 checks/hour is a
   P1 until the cause is known.
