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
