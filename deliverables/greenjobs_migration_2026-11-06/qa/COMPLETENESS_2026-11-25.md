# Completeness ledger: replies to Diana and Keith, Wed 25 Nov 2026

Audited commit: a4ed83445c2d7946ba9c6524b9f0d998751353d8. Drafts: D1 `.tmp/redteam/drafts/gj_diana_step1.txt`, D2 `.tmp/redteam/drafts/gj_keith_cv_thu.txt`. Scope: every ask of Diana or Keith/Strategies due on or before Mon 30 Nov 09:00. Sent record: HANDOFF_2026-11-23.md:92-96 (KEITH_DECISIONS, DIANA_GUIDES, DIANA_UPDATE, RASHIEDA_COVER sent 24 Nov); :70 (DIANA_ACCOUNTS sent 24 Nov). `outbound_2026-11-24b/EMAIL_KEITH_STRATEGIES.txt` was never sent (SOURCES_KEITH_STRATEGIES.md:1); the sent Strategies block is EMAIL_KEITH_DECISIONS.txt:20-22. Agreement/DPA out of scope per brief.

Verdict: FAIL (1 contradiction, 0 hard MISSING, 2 soft gaps). Abbrev: T = .tmp/gj_sources/gj_diana_threads_2026-11-25.txt, K = .tmp/gj_sources/gj_keith_thread_2026-11-25.txt, E = evidence/dns_step1_2026-11-25.md, DU = outbound_2026-11-25/EMAIL_DIANA_UPDATE.txt, KD = outbound_2026-11-25/EMAIL_KEITH_DECISIONS.txt, Q5 = keith_pack_2026-11-20/QUESTIONS_FOR_KEITH_v5.txt (22 Nov email), PLAN = rethink_2026-11-24/PLAN_CONTINUITY_v2.md.

## A. Diana

| # | Ask | Source line | Due | Status |
|---|---|---|---|---|
| A1 | greenjobs.ie DNS export or full screenshots | guides/hosting_ireland.md:7,29-31 | Fri 27 | RECEIVED partial: T:22, E:57-131 (67 rows, 15 hashed CNAMEs/DKIM/SPF cut, 4 possible gaps). Zone file ASKED-IN-DRAFT D1:6 |
| A2 | @greenjobs.ie addresses in use | hosting_ireland.md:31 | Fri 27 | RECEIVED T:24 (13 addresses, E:52) |
| A3 | greenjobs.co.uk export, or LetsHost ticket | guides/letshost.md:22-32 | Fri 27 | RECEIVED: ticket #8022211, T:21-22, E:15. Forward of reply ASKED-IN-DRAFT D1:7 |
| A4 | @greenjobs.co.uk addresses in use | letshost.md:32 | Fri 27 | RECEIVED T:25 (E:53) |
| A5 | 123 Reg DNS for all 8 sector domains | guides/123reg.md:41-43 | Fri 27 | RECEIVED T:22, E:145-154 (all 8, 2 attributed by public TXT) |
| A6 | Any email address on the 8 sector domains, which ones | 123reg.md:43 | Fri 27 | AMBIGUOUS: T:26 lists 7 sector domains (conservationjobsuk.com absent) with no sentence; ASKED-IN-DRAFT D1:8, but D1 does not mention her list. See gap G1 |
| A7 | Cloudflare open, "Cloudflare done" + Members screenshot | guides/cloudflare_account.md:49; DIANA_ACCOUNTS:9 | Mon 30 | RECEIVED T:6-7, T:10-14 (invite from notify.cloudflare.com, expires Sat 28 09:26), E:180-187. Invite acceptance: HANDOFF:32 |
| A8 | Cloudflare on Workers Paid | cloudflare_account.md:28-30; DU:12 | Mon 30 09:00 | not evidenced (E:187); ASKED-IN-DRAFT D1:9 |
| A9 | Invite roles Workers Platform Admin + Cloudflare Access | cloudflare_account.md:40 | Mon 30 09:00 | not evidenced, not asked (D1:9 asks R2 Admin only). Soft gap G2: verifiable by the operator on accepting the invite |
| A10 | R2 on + "Cloudflare R2 Admin" on the invite | DU:13 | Mon 30 09:00 | not evidenced; ASKED-IN-DRAFT D1:9 |
| A11 | Resend open, Pro, invite Member, "Resend done" + Team screenshot | guides/resend_account.md:21,30,36; DIANA_ACCOUNTS:9 | Mon 30 09:00 | not received (E:187: nothing refers to Resend); ASKED-IN-DRAFT D1:10 (open + Team screenshot; Pro plan not asked: soft gap G3) |
| A12 | Jobs By Email row count per site | DU:14 | Thu 26 | NOT-YET-DUE Thu 26 (not received, not in D1; fallback PLAN row Thu 26: Sat 28 counts from baseline) |
| A13 | Default apply inbox; banner/sponsorship end dates | DU:15; STATUS_2026-11-24:16 | Mon 30 | NOT-YET-DUE Mon 30 |
| A14 | Step 2 nameserver change | guides Step 2; DU:12 | Tue 1 12:00 | NOT-YET-DUE; D1:12 restates "waits for go ahead" |

## B. Keith / Strategies via Keith

| # | Ask | Source line | Due | Status |
|---|---|---|---|---|
| B1 | Admin login both sites for debanjan@prodcraft.fyi | KD:20 | Thu 26 | RECEIVED K:16-22; acknowledged D2:7 |
| B2 | Forward block to Paul, copying Debanjan | KD:17 | Wed 25 | RECEIVED by relay K:8 (Keith relayed; no Paul cc; nothing further needed) |
| B3 | CV export date (Wed 2 17:00 / by 08:00 Thu 3, else Thu 3 or Fri 4) | KD:21 | Thu 26 | RECEIVED K:8 (Thu 3 afternoon); accepted D2:3; PLAN:42 and PLAN row Thu 3 updated |
| B4 | CV files labelled by site and member ID or email (index form) | KD:21 | with delivery Thu 3 | NOT confirmed by K:8; NOT in D2. PLAN:42 says "index form and per-site file count still asked (reply drafted 25 Nov)": D2:5 asks only the file count. CONTRADICTION C1 |
| B5 | Secure download link to debanjan@prodcraft.fyi | KD:22 | Thu 3 | NOT-YET-DUE; D2:5 presumes "the link" |
| B6 | Per-site file count; keep source copy until receipt confirmed | PLAN:72-74 (never sent) | Thu 3 | ASKED-IN-DRAFT D2:5 |
| B7 | DPA company name GreenJobs Ltd vs Gaia Talent Ltd | KD:25 | Thu 26 09:00 | NOT-YET-DUE; agreement out of scope (HANDOFF:3 "agreement done") |
| B8 | Email plan answer | KD:27 | Mon 30 | NOT-YET-DUE (depends on our Sat 28 email, HANDOFF:34) |
| B9 | Test-site sign-off, silence = signed off | Q5:19-24 | Fri 27 | NOT-YET-DUE Fri 27; default safe |
| B10 | Multi-posting (idibu), silence = none | Q5:27-29 | Wed 25 | not answered (K, T: nothing); default fires today; not recorded in HANDOFF (LOW) |
| B11 | Keith (b) consent-less alert subscribers | PLAN:60-61 | Fri 27 | NEVER SENT: KD:1-31 contains no (b). Safe default (held). PLAN row Fri 27 (:18) assumes it was asked |
| B12 | Keith (c) standby past Sun 6 + rollback rule | PLAN:62-65 | Wed 25 | NEVER SENT: not in KD. PLAN:12 ("Keith (c) answered Wed 25 17:00") and go/no-go rule (:59-61 "Keith (c) standby is invoked") rest on an ask that was never made. Not in D2, not in HANDOFF |
| B13 | Strategies: stop old alert and expiry mails 17:00 Wed 2; unsubscribed/bounced list; keep data until returned | PLAN:75-80 | Wed 2 | NEVER SENT (not in KD block); PLAN row Wed 2 17:00 (:32) assumes it. Not due before Mon 30, but no email is scheduled to carry it |

## C. Statements in D1/D2 checked against sources

| Draft line | Statement | Check |
|---|---|---|
| D1:3 | Cloudflare account opened, LetsHost ticket opened | T:10-14 (cloudflare.com invite), E:15. OK |
| D1:3 | 8 sector-domain DNS complete | E:145-154 + HANDOFF:18. OK |
| D1:3 | two email lists complete | T:24-25. OK, but T:26 (third list) unacknowledged (G1) |
| D1:6 | phone 01 9020020, subject/message wording | hosting_ireland.md:107; letshost.md:29-30 pattern. OK |
| D1:7 | ticket 8022211 | T:22, E:14. OK |
| D1:9 | R2 + "Cloudflare R2 Admin" | DU:13. OK |
| D1:12 | ask HI by Fri 27; Step 2 waits for go-ahead | HANDOFF:19 (Mon 30 decision), guides Step 2. OK |
| D2:3 | switch Thu 3; CVs on sites by Fri 4; applicants upload CV meanwhile | PLAN rows Thu 3 afternoon, Thu 3-Fri 4. OK |
| D2:5 | count per site + keep copy | PLAN:72-74. OK as far as it goes; index form absent (C1) |
| D2:7 | admin login arrived | K:16-22. OK |

## D. Findings

C1 (CONTRADICTION, HIGH): PLAN_CONTINUITY_v2.md:42 records "index form ... still asked (reply drafted 25 Nov)"; D2 does not ask it. Keith's K:8 confirms date only. The importer accepts CandidatePK-named files only (FINAL_CHECK.md risk 3); an unlabelled drop on Thu 3 afternoon cannot be matched. Fix: add one line to D2 asking that each file be named or indexed by member ID (email acceptable), or correct PLAN:42 and go/no-go 11.

G1 (MEDIUM): Diana T:26 lists seven sector domains (no conservationjobsuk.com) after the mailbox lists, with no sentence. It is probably her answer to 123reg.md:43 (domains with mail in use) or the domains she sees. D1:8 asks the question fresh without naming her list; a plain re-ask risks the same ambiguous answer. Fix: "You listed seven sector domains at the end: does that mean mailboxes exist on those seven, and none on conservationjobsuk.com?"

G2 (LOW): cloudflare_account.md:40 roles (Workers Platform Admin, Cloudflare Access) not evidenced and not asked; the operator sees them on accepting the invite (HANDOFF:32), so no email line is needed, but HANDOFF should say to check.

G3 (LOW): resend_account.md:21 Pro plan not asked in D1:10 (only "open" + Team page). Go/no-go 3 (PLAN:27-29) needs the sending quota; the free tier caps at 3,000/month.

G4 (MEDIUM, plan integrity, not the drafts): Keith (b), (c) and Strategies items 5-8 (PLAN:60-65, :75-80) were never sent (KD:1-31, SOURCES_KEITH_STRATEGIES.md:1 "never sent"); PLAN rows Wed 25 17:00, Fri 27, Wed 2 17:00 and the go/no-go decision rule treat them as asked. Not covered by D2 or HANDOFF_2026-11-25.md. The Sat 28 Keith email (HANDOFF:34) is the next carrier.

G5 (LOW): Q5:27-29 multi-posting default fired today (no reply); not recorded in HANDOFF or DECISION.
