# Prodcraft Tickets close pass, tenant greenjobs, 9 Dec 2026

Rule: close only on a committed live-check evidence line or a MASTER status of DONE / LIVE VERIFIED / ANSWERED+closed.
FIXED IN CODE NOT LIVE, CLAIMED, IN_PROGRESS, NEEDS-*, WAITING and need_info stay open.

## Result
1. Open before: 119 (new 95, in_progress 12, need_info 12). Closed already: 31.
2. Closed: 1 internal (GRE-INT-48 = F4-2). Moved to `resolved` ("Fixed - please check"): 2 client tickets (GRE-3, GRE-4).
   The tool only allows `closed` on a client ticket after the client confirms (worker.js:463-464), so `resolved` is the done state; the client's Confirm click (or staff ticking "Confirmed by you") closes them.
3. Left open: 116.
4. Writes went straight to D1 over REST; notify() only runs inside Worker request handlers (worker.js:246, 295, 382, 478) and the Worker has no cron, so no email or Telegram fired.
5. MASTER edit: row F4 "Admin console returns 500" (line 90), status OPEN -> "DONE (closed 9 Dec, evidence qa/evidence_release_47773687_staff_apply.md:8-9 ...)".
6. Sync check: `tracker_to_tickets.py --source <this branch's MASTER>` dry run: 0 status changes on the 3 tickets (pending status changes only F2, G50, G66, all pre-existing).
   The default source is the git ref origin/claude/gj-handoff-1207-evening, which still says F4 OPEN: a default `--execute` would reopen GRE-INT-48 until this MASTER edit reaches that ref (or DEFAULT_REF is repointed).
7. Incident during apply: the sync's own UPDATE for F4-2 flipped it client-visible (renumbered to GRE-7) because tracker_client_titles.json has a client_title for it; reverted within about 2 minutes to internal, number -48, status closed. Same pending flip exists for 65 rows in any `--execute` run.

## Table
| Ticket | Tracker key | Status before | Decision | Evidence (file:line) |
|---|---|---|---|---|
| GRE-INT-144 | GM-1a2173bc62dfe8e3 | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-143 | GM-1a21787680950bbd | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-142 | GM-1a21a0417e70107c | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-141 | GM-1a218b4301a9e57d | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-140 | GM-1a21c73d45972bce | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-139 | GM-1a22bb445ff72429 | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-138 | GM-1a23c2fc5a1a57f7 | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-137 | GM-1a23c92db644daff | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-136 | GM-1a23ca06df696b75 | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-135 | GM-1a23caca108027c1 | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-134 | GM-1a23cc5c28287731 | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-133 | GM-1a237af6e268d1c0 | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-132 | GM-1a23cbd77fe7fbff | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-131 | GM-1a241dba88b7d84e | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-130 | GM-1a241555cd7fa60c | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-129 | GM-1a240d7b3301763c | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-128 | GM-1a24f8322b3d79c2 | new | LEFT OPEN: Gmail ask, no done evidence in the sweep row | gmail sweep (no MASTER row) |
| GRE-INT-127 | G68 | new | LEFT OPEN: MASTER status 'Holding reply sent by operator 9 Dec 15:16 CET ('I will patch a fix soon'). Full reply gat' | MASTER_OPEN_ITEMS.md:191 |
| GRE-INT-126 | G67 | new | LEFT OPEN: MASTER status 'Holding reply sent by operator 9 Dec 15:16 CET ('I will patch a fix soon'). Full reply gat' | MASTER_OPEN_ITEMS.md:190 |
| GRE-INT-125 | G66 | new | LEFT OPEN: MASTER status 'WAITING on client invite' | MASTER_OPEN_ITEMS.md:189 |
| GRE-INT-124 | G65 | new | LEFT OPEN: MASTER status 'OPEN: reply owed' | MASTER_OPEN_ITEMS.md:188 |
| GRE-INT-123 | G64 | new | LEFT OPEN: MASTER status 'No evidence of resend; superseded by go-live 3 Dec' | MASTER_OPEN_ITEMS.md:187 |
| GRE-INT-122 | G63 | in_progress | LEFT OPEN: MASTER status 'CLAIMED; not verified' | MASTER_OPEN_ITEMS.md:186 |
| GRE-INT-121 | G62 | need_info | LEFT OPEN: MASTER status 'WAITING on Keith; alerts held' | MASTER_OPEN_ITEMS.md:185 |
| GRE-INT-120 | G61 | new | LEFT OPEN: MASTER status 'OPEN, no reply found' | MASTER_OPEN_ITEMS.md:184 |
| GRE-INT-119 | G60 | new | LEFT OPEN: MASTER status 'Not verified' | MASTER_OPEN_ITEMS.md:183 |
| GRE-INT-118 | G59 | new | LEFT OPEN: MASTER status 'Recorded as instruction; implementation not verified' | MASTER_OPEN_ITEMS.md:182 |
| GRE-INT-117 | G58 | in_progress | LEFT OPEN: MASTER status 'CLAIMED in the 26 Nov status email; not verified live' | MASTER_OPEN_ITEMS.md:181 |
| GRE-INT-116 | G57 | new | LEFT OPEN: MASTER status 'OPEN, no answer found' | MASTER_OPEN_ITEMS.md:180 |
| GRE-INT-115 | G56 | new | LEFT OPEN: MASTER status '€600 RECEIVED 30 Nov (Revolut 1a22b4ae4f3729fe, Wise 1a22b4ae8980b519); invoice sent: no e' | MASTER_OPEN_ITEMS.md:179 |
| GRE-INT-114 | G55 | new | LEFT OPEN: MASTER status 'OPEN, NEEDS-OPERATOR' | MASTER_OPEN_ITEMS.md:178 |
| GRE-INT-113 | G54 | need_info | LEFT OPEN: MASTER status 'WAITING on client' | MASTER_OPEN_ITEMS.md:177 |
| GRE-INT-112 | G53 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:176 |
| GRE-INT-111 | G52 | in_progress | LEFT OPEN: MASTER status 'CLAIMED live; upload untested on the live site' | MASTER_OPEN_ITEMS.md:175 |
| GRE-INT-109 | G50 | need_info | LEFT OPEN: MASTER status 'SUPERSEDED 8 Dec: 5105.zip fetched from an operator-held Drive copy (8,252,078,790 bytes, ' | MASTER_OPEN_ITEMS.md:173 |
| GRE-INT-108 | G49 | new | LEFT OPEN: MASTER status 'OPEN, urgent, deadline about 10 Dec' | MASTER_OPEN_ITEMS.md:172 |
| GRE-INT-107 | G48 | in_progress | LEFT OPEN: MASTER status 'IN-PROGRESS: files sent by operator 7 Dec; staff download button not yet promoted' | MASTER_OPEN_ITEMS.md:171 |
| GRE-INT-106 | G47 | new | LEFT OPEN: MASTER status 'NOT VERIFIED here (no confirmation reply found); live logo check pending' | MASTER_OPEN_ITEMS.md:170 |
| GRE-INT-104 | G45 | new | LEFT OPEN: MASTER status 'OPEN; reply NOT sent (F14 wording failed redteam)' | MASTER_OPEN_ITEMS.md:168 |
| GRE-INT-103 | G44 | new | LEFT OPEN: MASTER status 'see G39; reply NOT sent' | MASTER_OPEN_ITEMS.md:167 |
| GRE-INT-102 | G43 | new | LEFT OPEN: MASTER status 'Logo_83526.png 200 rechecked 6 Dec; reply NOT sent' | MASTER_OPEN_ITEMS.md:166 |
| GRE-INT-101 | G42 | need_info | LEFT OPEN: MASTER status 'NEEDS-OPERATOR' | MASTER_OPEN_ITEMS.md:165 |
| GRE-INT-100 | G41 | need_info | LEFT OPEN: MASTER status 'NEEDS-CLIENT (B Lab URL)' | MASTER_OPEN_ITEMS.md:164 |
| GRE-INT-99 | G40 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:163 |
| GRE-INT-98 | G39 | in_progress | LEFT OPEN: MASTER status 'IN-PROGRESS (on-site form verified 4 Dec)' | MASTER_OPEN_ITEMS.md:162 |
| GRE-INT-97 | G38 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:161 |
| GRE-INT-96 | G37 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:160 |
| GRE-INT-95 | G36 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:159 |
| GRE-INT-94 | G35 | new | LEFT OPEN: MASTER status 'UNANSWERED (decision not acknowledged); row 38 fixed closing time' | MASTER_OPEN_ITEMS.md:158 |
| GRE-INT-93 | G34 | new | LEFT OPEN: MASTER status 'UNANSWERED per ledger' | MASTER_OPEN_ITEMS.md:157 |
| GRE-INT-92 | G33 | new | LEFT OPEN: MASTER status 'UNANSWERED per ledger' | MASTER_OPEN_ITEMS.md:156 |
| GRE-INT-91 | G32 | new | LEFT OPEN: MASTER status 'UNANSWERED per ledger; email-code route live (D2)' | MASTER_OPEN_ITEMS.md:155 |
| GRE-INT-90 | G31 | need_info | LEFT OPEN: MASTER status 'NEEDS-CLIENT (provider question S5 pt 8)' | MASTER_OPEN_ITEMS.md:154 |
| GRE-INT-89 | G30 | new | LEFT OPEN: MASTER status 'ACKNOWLEDGED S5 pt 7; OPEN' | MASTER_OPEN_ITEMS.md:153 |
| GRE-INT-82 | G23 | in_progress | LEFT OPEN: MASTER status 'IN PROGRESS per S4; not reported live' | MASTER_OPEN_ITEMS.md:146 |
| GRE-INT-81 | G22 | in_progress | LEFT OPEN: MASTER status 'IN PROGRESS per S4; not reported live' | MASTER_OPEN_ITEMS.md:145 |
| GRE-INT-80 | G21 | in_progress | LEFT OPEN: MASTER status 'IN PROGRESS per S4; not reported live' | MASTER_OPEN_ITEMS.md:144 |
| GRE-INT-77 | G18 | new | LEFT OPEN: MASTER status 'OPEN (deadline)' | MASTER_OPEN_ITEMS.md:141 |
| GRE-INT-60 | G1 | new | LEFT OPEN: MASTER status 'OPEN (promised 1 Dec, not sent)' | MASTER_OPEN_ITEMS.md:124 |
| GRE-INT-58 | F14 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:100 |
| GRE-INT-57 | F13 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:99 |
| GRE-INT-56 | F12 | in_progress | LEFT OPEN: MASTER status 'IN PROGRESS' | MASTER_OPEN_ITEMS.md:98 |
| GRE-INT-55 | F11 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:97 |
| GRE-INT-54 | F10 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:96 |
| GRE-INT-53 | F9 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:95 |
| GRE-INT-52 | F8 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:94 |
| GRE-INT-51 | F7 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:93 |
| GRE-INT-50 | F6 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:92 |
| GRE-INT-49 | F5 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:91 |
| GRE-INT-48 | F4-2 | new | CLOSED (D1 closed + MASTER F4 row 2 DONE) | evidence_release_47773687_staff_apply.md:8-9 "www.greenjobs.ie /api/admin/jobs 200 ... /admin/ 200" (commit dae6311e) |
| GRE-INT-45 | F2 | new | LEFT OPEN: MASTER status 'IN PROGRESS 8 Dec: re-imported to cv_inbox/ie/ (13,484 of 13,484, 1,680,399,071 bytes, 0 f' | MASTER_OPEN_ITEMS.md:87 |
| GRE-INT-43 | D6 | need_info | LEFT OPEN: MASTER status 'NEEDS-CLIENT' | MASTER_OPEN_ITEMS.md:72 |
| GRE-INT-42 | D5 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:71 |
| GRE-INT-41 | D4 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:70 |
| GRE-INT-40 | D3 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:69 |
| GRE-INT-39 | D2 | in_progress | LEFT OPEN: MASTER status 'IN-PROGRESS' | MASTER_OPEN_ITEMS.md:68 |
| GRE-INT-37 | C9 | new | LEFT OPEN: MASTER status 'OPEN (6 Dec: NOT renamed)' | MASTER_OPEN_ITEMS.md:62 |
| GRE-INT-36 | C8 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:61 |
| GRE-INT-35 | C7 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:60 |
| GRE-INT-34 | C6 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:59 |
| GRE-INT-33 | C5 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:58 |
| GRE-INT-32 | C4 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:57 |
| GRE-INT-31 | C3 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:56 |
| GRE-INT-30 | C2 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:55 |
| GRE-INT-29 | C1 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:54 |
| GRE-INT-28 | B13 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:49 |
| GRE-INT-27 | B12 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:48 |
| GRE-INT-26 | B11 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:47 |
| GRE-INT-25 | B10 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:46 |
| GRE-INT-24 | B9 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:45 |
| GRE-INT-23 | B8 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:44 |
| GRE-INT-22 | B7 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:43 |
| GRE-INT-21 | B6 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:42 |
| GRE-INT-20 | B5 | need_info | LEFT OPEN: MASTER status 'NEEDS-CLIENT (they sign in once)' | MASTER_OPEN_ITEMS.md:41 |
| GRE-INT-19 | B4 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:40 |
| GRE-INT-18 | B3 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:39 |
| GRE-INT-17 | B2 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:38 |
| GRE-INT-16 | B1 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:37 |
| GRE-INT-15 | A14 | new | LEFT OPEN: MASTER status 'see file' | MASTER_OPEN_ITEMS.md:32 |
| GRE-INT-14 | A15 | in_progress | LEFT OPEN: MASTER status 'IN-PROGRESS' | MASTER_OPEN_ITEMS.md:31 |
| GRE-INT-13 | A13 | need_info | LEFT OPEN: MASTER status 'NEEDS-OPERATOR ("delete the test data")' | MASTER_OPEN_ITEMS.md:30 |
| GRE-INT-12 | A12 | need_info | LEFT OPEN: MASTER status 'NEEDS-CLIENT' | MASTER_OPEN_ITEMS.md:29 |
| GRE-INT-11 | A11 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:28 |
| GRE-INT-10 | A10 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:27 |
| GRE-INT-9 | A9 | need_info | LEFT OPEN: MASTER status 'NEEDS-OPERATOR (scope and price)' | MASTER_OPEN_ITEMS.md:26 |
| GRE-INT-8 | A8 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:25 |
| GRE-INT-7 | A7 | need_info | LEFT OPEN: MASTER status 'NEEDS-CLIENT (B Lab URL)' | MASTER_OPEN_ITEMS.md:24 |
| GRE-INT-6 | A6 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:23 |
| GRE-INT-5 | A5 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:22 |
| GRE-INT-4 | A4 | in_progress | LEFT OPEN: MASTER status 'IN-PROGRESS (on-site form verified live 4 Dec; check every other apply path)' | MASTER_OPEN_ITEMS.md:21 |
| GRE-INT-3 | A3 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:20 |
| GRE-INT-2 | A2 | new | LEFT OPEN: MASTER status 'OPEN' | MASTER_OPEN_ITEMS.md:19 |
| GRE-INT-1 | A1 | new | LEFT OPEN: MASTER status 'OPEN (deadline); 7 Dec ~09:15Z R2 count: 6,314 objects (898 MB) in cv_inbox/uk/_unmatched/' | MASTER_OPEN_ITEMS.md:18 |
| GRE-1 | - | new | LEFT OPEN: multi-region select, no build or live evidence | none found |
| GRE-2 | - | new | LEFT OPEN: same asks as GRE-5 (editor); twin not closed | see GRE-5 |
| GRE-3 | - | new | RESOLVED (Fixed - please check; closed needs client confirm) | evidence_gre4_2026-12-08.md:17-18 (JBA Logo_64129.png 200, rendered on live job page) and :33 (replaced JBA logo 200 on .co.uk and .ie, sha = repo) |
| GRE-4 | - | new | RESOLVED (Fixed - please check; closed needs client confirm) | evidence_gre4_2026-12-08.md:17 "Logo_73181.png (Balfour Beatty) ... Logo_83016.png (Egis) ... Logo_21531.png (RES) ... all return 200"; :18 Playwright 4 live job pages PASS |
| GRE-5 | - | new | LEFT OPEN per brief (but see note: live check exists) | evidence_release_47773687_live_features.md:9 F23 GRE-5 editor PASS IE+UK; save not covered (:16) |
| GRE-6 | - | new | LEFT OPEN: fix not released (F24 IN_PROGRESS) | MASTER_OPEN_ITEMS.md:110 |
