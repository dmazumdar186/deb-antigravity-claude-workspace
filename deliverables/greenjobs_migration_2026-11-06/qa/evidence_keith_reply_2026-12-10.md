# Evidence: Keith timeline reply draft (10 Dec 2026), items 1-19

Draft: .tmp/redteam/drafts/keith_timeline_2026-12-10.txt. Checked 10 Dec 2026 11:19-11:40Z, read-only
(curl on public pages, prod D1 SELECT via the read-only helper, Cloudflare Access apps GET, git ancestry).
Nothing written to prod, no sign-in, no form submitted, no mail sent. Counts and ids only.

## Live release
- https://www.greenjobs.ie/api/health and https://www.greenjobs.co.uk/api/health at 11:19:27Z:
  release 47773687f678 (worker_version 4b0c36f7). 47773687 = "Revert cf3e75ef (stats overlay) out of release A", 9 Dec 15:01Z.
- origin/main = c4092dc6. origin/claude/release-a2-integrated-2026-12-10 = 4954f527 (moved from 357add4e at ~11:19Z; it merges main, so it now carries c4092dc6).

## Items 11-19 ("Already done")
| # | Verdict | Evidence |
|---|---|---|
| 11 | VERIFIED (data), with a display caveat | qa/evidence_cv_bijection_2026-12-09.md:49 "Exactly 1 row" IE 13,301 / UK 78,267, MISSING 0 / MANY 0 (line 58 reconciles to 13,484 / 80,059 source files). Prod D1 today: account_cvs import/current 83,915 + import/previous 6,986 = 90,901 = 13,301 + 78,267 - 667 shared rows (unchanged since 9 Dec; upload/current 10, upload/deleted 1). UK serve check 10/10 byte-identical (evidence_release_47773687_live_features.md). Caveat: the counts are CV files, not people (13,160 IE / 75,690 UK distinct old candidates); 6,986 older imports are stored but not shown until item 1 ships. |
| 12 | VERIFIED (UK; these 4 employers have 0 live IE jobs) | Job pages 200 on www.greenjobs.co.uk; logo URL 200 image/png: uk:strat:73181 job gj-87c72391 -> /assets/logos/Logo_73181.png (16,717 B); uk:strat:83016 gj-97c401cb -> Logo_83016.png (2,340 B); uk:strat:21531 gj-6c9e0c19 -> Logo_21531.png (7,418 B); uk:strat:64129 gj-cc609dbd -> Logo_64129.png (18,397 B, sha256 30918d4ebb2cb0d1 = F21 file). D1 live jobs: 3 / 4 / 4 / 5; IE twins ie:strat:21532, 77392, 80774 have 0 live. |
| 13 | VERIFIED on the live release, with caveat | evidence_release_47773687_live_features.md row F23: IE + UK PASS (no raw codes, caret stays, Ctrl+Z) on release 47773687, which is still live today (health). Caveat: further editor fixes from the 73,236-row corpus (eba5bd15, 2f6bc662, a3076126: plain entity codes shown literally in 26,392 stored descriptions) are on release A2, NOT live. MASTER F23 row still IN_PROGRESS. Re-check today needs staff sign-in: NOT re-run. |
| 14 | VERIFIED on the live release | Same file, row F31: last of 50 Edit buttons, form top at 0 px, IE + UK PASS; release unchanged. |
| 15 | VERIFIED | Same file, row F29: select[name=currency] EUR,GBP (IE) / GBP,EUR (UK). Prod D1 live jobs today: IE EUR 105, GBP 19; UK GBP 129, EUR 5, NULL 1 (one UK live job has no currency). |
| 16 | VERIFIED for the job's salary line; sticky bar still wrong (= item 3) | D1: 83 live jobs with salary text and no figures. uk gj-befa6515, ie gj-61f7a8a0, uk gj-61f7a8a0: pages 200, salary text present verbatim (3 / 1 / 1 matches), but each page's sticky bar still says "Salary not disclosed" (span.job__sticky-sal). |
| 17 | VERIFIED | /ie/ and /uk/ home: img src ../assets/greenjobs-logo.png; live /assets/greenjobs-logo.png 200 image/png 7,474 B sha256 824386ff46a92bac and @2x 17,008 B af7bcd100e5c4d05 on both hosts = repo deliverables/greenjobs_redesign_2026-09-22/src/assets (commit 99275019, ancestor of 47773687). |
| 18 | WRONG (confirmed false) | Fix c4092dc6 (evidence_chm_no_credits_2026-12-10.md:4) is NOT an ancestor of live 47773687; it is on main and (since 4954f527) on release A2. The wrong "no job credits" notice is still live. |
| 19 | NOT PROVEN | Prod Access app 52d1469f "GreenJobs staff console" (8 domains): allow policy with 6 email includes today (operator + 5 client staff). Prod audit_log since 25 Nov: 3 of 5 client staff addresses have actions (87 last 10 Dec 09:59Z; 54 last 9 Dec 13:41Z; 1 last 3 Dec); 2 client staff addresses have 0 actions ever. Access login logs: API 403 (cannot read). Only the operator's address has a proven sign-in on both live hosts (evidence_release_47773687_staff_apply.md, 9 Dec 15:35Z). MASTER B5 (9 Dec ~20Z) says "allowed", not "signs in". |

## Items 1-6 (claimed "today" / "tomorrow"): live status and carrier
| # | Already live? | Carrier |
|---|---|---|
| 1 CV keep + list all | NO | df0715f7: main + release A2 |
| 2 Sector pages + description search (F24) | NO | e9df8d51 + 357add4e: release A2 only (not main) |
| 3 Sticky salary bar (G73) | NO (live pages above still say "Salary not disclosed") | 97af91fd: main + release A2 |
| 4 "about £0/hr" | NO | c99f468a: release A2 only (MASTER G75 cites d2b41e70, which is on origin/claude/fx-label-rounding only) |
| 5 Employer pages current jobs (F25) | PARTLY: CHM UK page already works (/uk/employers/chm-recruit/ 200, "1 live role" = D1 1); others still stale (gaia-talent page 2 vs D1 58 for uk:strat:78081; res 4 = D1 4) | 11279077: release A2 only |
| 6 Sign-ups download | YES in live code, rendering NOT PROVEN | 47773687 index.js:169 injects signupsCardHtml ("Download new sign-ups", signups.js:207-216) into /admin/; GET /api/admin/signups.csv routed (index.js:174), anonymous 302 to Access. Code since 7e35ce33 (7 Dec). MASTER G48 says "not yet promoted" (stale). Seeing the card needs a staff sign-in. |
