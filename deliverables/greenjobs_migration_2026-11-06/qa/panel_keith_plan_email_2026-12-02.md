# 11-lens panel: Keith switch-plan email (2 Dec 2026)

Draft: `.tmp/redteam/drafts/gj_keith_plan_1202.txt` (D). Runbook: `build/CUTOVER_RUNBOOK.md` (R). Operator positions:
`outbound_2026-12-02/SOURCE_operator_positions_2026-12-02.txt` (OP). Approvals: `qa/evidence/decision_switch_day_approvals_2026-12-02.md` (AP).
1 Dec emails: `outbound_2026-12-01/EMAIL_KEITH_GO_LIVE.txt` (G), `EMAIL_KEITH_FOLLOWUP.txt` (F).

Verdict: **FIX FIRST** (3 items, all one-line text changes; everything else traces to source).

| # | Lens | Strongest objection | Resolution |
|---|---|---|---|
| 1 | Karpathy (measurement) | Point 5 (D:9) promises a status at 12:00 but no criteria; R:430 row 14 still lists a Keith go/no-go on §3. | Keep: AP:3-4 and OP:2 remove the go/no-go; "done, or what is still running and when it finishes" is the honest measure. |
| 2 | Cherny (simplest robust) | Ten points for a "simple terms" plan. | Keep: each point maps to one runbook row (R:416-430); no point is redundant. |
| 3 | Dario Amodei (honesty) | Point 6 (D:10) says "profile changes members made during the day" are copied; after the 09:30 flip members cannot reach Strategies (R:418), so day-time changes on the old boards stop at the switch, and changes made on the new boards are not "copied across". | **Amend (FIX 2).** |
| 4 | Anthropic research (rigor) | Point 2 (D:6) "up to ten minutes" is stated as a ceiling; TTL is 300 s (OP:6) and R:424 assumes 10 min, but resolvers that ignore TTL can exceed it. | Minor, optional: "For about ten minutes". Not blocking. |
| 5 | Hormozi (value to buyer) | Keith's real question is "is anything lost?"; point 3 (D:7) says only items "before the switch" are recovered, which reads as if applications made on the old site during the 10-minute spread (D:6) are lost. Row 9b recovers those too (R:424: since T0, "zero loss", run after row 7 + 10 min). | **Amend (FIX 1).** |
| 6 | Saraev (automation line) | Row 12 owner is "Us; Keith's poster" (R:428) but D:8 has Debanjan doing the staff test alone. | Keep: Debanjan is on the staff Access list (`outbound_2026-11-30/EMAIL_KEITH_STATUS_EVENING.txt:7`; `qa/evidence/access_setup_live_2026-11-30.json`), so no Keith action is needed. |
| 7 | Daniela Amodei (relationship) | The 198 no-email accounts decision (F:11) has a Wed 2 Dec 17:00 deadline, Keith has not replied (OP:3), and the plan is silent; tomorrow staff (Diana, Rashieda, cc'd) will get calls from members who get no sign-in link (D:13). | **Amend (FIX 3):** add one line. |
| 8 | Sutskever (failure modes) | No "if something breaks" line. | Keep: D:9 covers the reporting path; G:28-29 already told Keith the rollback and read-only copy. Internal note for the operator (not the email): row 9c (R:425) applies Strategies profile rows after 17:05 and could overwrite edits a member made on the new board that day; confirm `--changed-since` excludes rows edited in D1 since T7. |
| 9 | Murati (phone) | 10 numbered points, ~300 words. | Keep: reads in under 2 minutes; numbered, no bullets, no signature. |
| 10 | Brockman (reliability) | Point 7 (D:11) dates the CV delivery. | Keep: "probably Thursday afternoon" matches Keith's own words (`SOURCE_keith_strategies_cv_2026-11-25.txt:2`); fallback (upload when applying) is real (R:428 apply with a PDF). |
| 11 | Hassabis (coherence) | Point 10 (D:17) vs 1 Dec: G:44 said Diana must create a key. | Keep: F:9 corrected that; D:17 matches AP:5 (alerts key not created until Keith replies). Points 8-9 match OP:5-6 and G:38. Sector domains (D:6) match G:45 and R:419. |

## FIX FIRST (exact replacements)

1. D:7, replace "During the day, anything posted or applied for on the old boards before the switch is copied across and checked against Strategies' own records."
   with "During the morning, anything posted or applied for on the old boards up to the switch, including the few minutes while it spreads, is copied across and checked against Strategies' own records, so nothing is lost."
2. D:10, replace "After 17:00, profile changes members made during the day are copied across."
   with "After 17:00, profile changes members made on the old boards this morning, before the switch, are copied across."
3. Add after D:16 (before point 10, renumber 10 to 11):
   "10. The 198 member accounts without a usable email address move as they are, as suggested on 1 Dec, unless you tell me otherwise by 17:00 today. If one of those members gets in touch, staff attach the account to a new email address in the staff console."
