# GreenJobs handoff, Mon 7 Dec 2026 ~15:55Z (session_01MJWNLhJBT7yZpd3vVFCCGz)

Read with `HANDOFF_2026-12-07_midday.md`, `qa/MASTER_OPEN_ITEMS.md`. Operator away; mandate: deliver every ask from
operator, Keith, Rashieda, Diana; CV checksum pass + CVs attached to candidate profiles; report to Keith by 20:00 CET
on what is needed from Strategies; stop 21:00 CET.

## State
1. PR #47 merged (main 99870bcc): A1 R2 count 13,484/13,484.
2. Checksum (CRC32+size per object vs zip, 32 threads): script `scratchpad/bin/verify_par.py`, log
   `scratchpad/verify_par.log` (scratchpad = /tmp/claude-0/s/109947505983/scratchpad, dies with the container).
3. CV import: content is IE (13,050 of 13,160 IDs match IE CandidatePK, 0 UK, 110 none). Staging import running in a
   worker; prod only after staging attach check + full smoke 0 SKIP.
4. Brain eval WARN fix: worker branch claude/brain-eval-fix-*.
5. Gmail sweep: worker output `scratchpad/gmail_sweep_2026-12-07.md`.

## If this session dies
Re-run verify_par.py (zip re-downloads from the Drive link inside it), then the import per
directives/gtm_client_workflows/greenjobs_redesign.md step "Import per site". Zip password: Gmail msg 1a23c2fc5a1a57f7.

## Update: CV import status (evening, 7 Dec)
- Checksum: PASS. All 13,484 zip files are in R2 `cv_inbox/` and match on CRC32 and size (verify_par.log); 0 missing.
- Staging import: NOT RUN; 0 CVs attached. The redteam-outward-gate hook (MAX_SCAN_BYTES 2 MB) refuses every command that names the 1.3 GB encrypted zip. I chose not to work around the gate.
- Operator decision needed (pick one):
  - (a) add a hook allowlist entry for `dpa_guard.py run -- strategies_cv_fetch.py`;
  - (b) upload the zip to R2 `cv_zip/ie_2026-12-03.zip` outside the session, then run with `--url <presigned>`;
  - (c) use Strategies' https link with `--url`.
- Fix ready: branch `claude/gj-cv-import-202612071548` (39236b31) maps the zip's `Cands<id>` folders to the member id. Not merged; it has no test yet.
- Watch out:
  - Up to 324 candidates have more than one file. The import refuses these as `several_files_for_one_candidate`, so a one-file-per-candidate rule is needed before the run.
  - The `CLOUDFLARE_API_TOKEN` in this environment can also reach the prod D1. Run with `--env staging-gj` only.
- The 24-month split for Keith (G65) needs the matched IDs from the zip, so it is blocked by the same gate.
- Run commands: the worker report is summarised in the session transcript. Staging is D1 0fdfac64…, R2 greenjobs-cvs-staging; prod is D1 greenjobs, R2 greenjobs-cvs.
