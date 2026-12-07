# Handoff 2026-12-07 evening (stopped 20:45 CET on operator order)

Start: 09:00 CET 8 Dec (operator: one hour earlier). Weekly pool 40% used Mon evening -> budget <= 10%/day to Sun 07:00.
Operator order: "fix everything, and work on P0".

## First, in order
1. Gmail sweep since SWEEP_2026-12-06 (skipped tonight on stop order); log asks in tracker.
2. Staging admin auth: 4/43 smoke FAIL, all 401 (admin_list_concurrency, signups_export_staff_only,
   admin_create[email], admin_create[link]). Same on main -> not CV code. Suspect commit 61124c5f
   (staging access kind board_service_token). Fix, rerun full smoke: need 43/43, 0 SKIP.
3. CV import to prod (GRE-INT-1/77/108, deadline ~10 Dec): branch claude/gj-cv-import-202612071548 @4085caef.
   Staging: 12,701 imported. Gate: 43/43 smoke + ~50 random CV->profile checks; report 104 unmatched folders as a count.
   .IE export link still need_info (GRE-INT-109).
4. Board UX branch claude/prodcraft-board-ux-20261207 @e0e19647: e2e rerun started 20:27 (result unread).
   Re-run, then deploy: cd execution/crm_and_pm/prodcraft_tickets && npm ci && npx wrangler deploy; verify live.
5. Reporter fix upload awaits operator: `redteam waive 54644bf212c9 <reason>`.
6. Live check 20:43: IE/UK sites 301, /api/admin/jobs 302 to login (expected). Real staff sign-in NOT proven (GRE-INT-20).

## CORRECTION 21:00 CET (verified from qa/evidence/site_tags_2026-12-03.json)
- Site codes: 5104 = .IE (GRJ2), 5105 = .CO.UK (GJUK). So 5104.zip (13,484 files) is the .IE CV export.
- It sits in R2 under cv_inbox/uk/ (F2, now P0). Before prod: confirm the 12,701 staging matches were against IE accounts.
- The MISSING export is .CO.UK (5105). Ask Keith/Strategies for the UK link, not the IE link (G50 / GRE-INT-109 was wrong).
- The evening report to the operator ("UK = 5104.zip, IE not received") was wrong and is withdrawn.
