# R19 evidence package: main's strict CV-visibility tests vs maintenance candidate 11216ec

Date: 16 Dec 2026. Read-only. No repo file edited, no production call, no candidate personal data read or printed.
Every statement is marked VERIFIED (path:line or commit) or INFERRED. Paths are relative to
`/home/user/deb-antigravity-claude-workspace` unless absolute.

Short names used below:
- APP = `execution/gtm_client_workflows/greenjobs_redesign`
- ENT = `APP/platform_worker/src/accounts/entitlements.js`
- EMP = `APP/platform_worker/src/routes/employer.js`
- MIG = `deliverables/greenjobs_migration_2026-11-06`
- SEC = `tests/greenjobs_redesign/security/security_folder_cv_gate.test.mjs` (exists on origin/main only)
- TAP = `/tmp/claude-0/s/254238327527/scratchpad/security_folder_gate.tap`
- Fixture CN = synthetic candidate with a current CV, an IE candidate source link and NO stored `anonymous` row
  (origin/main `tests/greenjobs_redesign/security/security_helpers.mjs:29,187-189`).

## 0. Determination

**(b) Main's stricter rule is a product-policy change with no recorded client approval. It is not shown to be a
required privacy protection.** P2-17 and P2-18 do not depend on it.

Evidence:
1. VERIFIED. The strict rule entered main in one commit, c5c2cdb31091bb585a7b2ede104fb4193be7b276 (11 Dec 2026
   12:43 UTC, author "Claude", session-generated). Its message attributes it to an "Operator rule": "a recruiter may
   add a candidate to a sourcing folder only when (a) the candidate's CV visibility is explicitly enabled and (b) the
   employer organisation has an active CV-access entitlement". The same text heads SEC:1-5 as "Operator rule (binding)".
2. VERIFIED. That operator rule is worded for the folder-add route. The commit applied it by changing the shared
   `cvVisible` function, which also changed CV search and CV view (commit body: "cvVisible now requires an explicit
   'not anonymous' stored answer"). No text in the commit says the client asked for search/view to change.
3. VERIFIED. The security finding that led to it said the expected rule was not documented:
   `MIG/qa/autonomous_2026-12-11/07b_security_candidate_employer_r2.md:64` "The expected rule ... is my reading of the
   product, not a documented rule ... that is a product decision."
4. VERIFIED. The project's own register classes it as an open decision, not an approved one:
   `MIG/qa/GO_NOGO_2026-12-15_maintenance.md:62` (R17, type "privacy / product", owner "operator (and likely client)")
   and `:126` (R19, type "policy", "decide which policy main carries", open).
5. VERIFIED. The client question that would settle it is still listed as unanswered:
   `MIG/build/CUTOVER_RUNBOOK.md:592` (E5: "Which candidates does the live CV search show? What do anon / bAnon and
   bActive mean exactly ...") under the heading "What the build does until answered" (`:587-590`).
6. No record found of client approval (Keith Molony or a person he names, the only instruction-givers under the
   signed DPA clause 6.1). Searched: `MIG/correspondence/decisions.jsonl` (0 hits for anonym / cv search / searchable /
   visib), `MIG/correspondence/raw_messages.jsonl` (3 hits, all "nameserver change is already visible", unrelated),
   `MIG/REVIEW_2026-11-16_keith_answers.md`, `MIG/keith_linkedin_thread_2026-11-06.txt`,
   `MIG/CLIENT_ASKS_MINIMISED_2026-11-26.md`, `MIG/outbound_2026-1*`, `MIG/keith_pack_2026-11-20` (0 hits),
   `MIG/qa/MASTER_OPEN_ITEMS.md` (client mail sweep rows; only G45/A5, a different question: whether a CV shows in the
   account when none was attached, `:22,169`), `directives/gtm_client_workflows/greenjobs_redesign.md`,
   `git log --all --grep` for anonymous / cv visib / never answered / explicit answer. Gmail was NOT searched in this
   task (GAP).
7. VERIFIED. The directive in force tells the release to keep the existing rule:
   `MIG/qa/directives/GJ-CTO-RELEASE-V1.1.0.md:285` "Prevent unrelated changes to existing candidate visibility policy"
   and `:291` "existing candidate privacy semantics are preserved". V1.2.0 `:156` records that 11216ec "preserves the
   existing production visibility interpretation".

Points that cut the other way (why the client should still be asked):
1. VERIFIED. Production's own header comment promises fail-closed and its code does not deliver it:
   ENT@78e6043:20-21 "... not 'anonymous' ... and not inactive ... Anything unknown = not listed (fail closed)" vs
   ENT@78e6043:180-186, where an absent, blank or unrecognised `anonymous` is listed. The production test fixes the
   open behaviour on purpose: `tests/greenjobs_redesign/platform/parity_gaps.test.mjs@78e6043:282-283`
   ("unknown = the export flag absent", `cvVisible({anon:null, active:null}) === true`).
2. VERIFIED. The privacy text carried over word for word from the old site says the candidate "can choose to make
   their CV searchable" (`MIG/drafts_2026-11-28/PRIVACY_NOTICE_DRAFT.md:111`; the paragraph is not marked [CHANGED],
   so per `:3` it is the current text). INFERRED: that wording reads as opt-in, which is closer to the strict rule
   than to production's default-visible rule. The file is headed "DRAFT FOR APPROVAL" (`:1`); no record found here of
   the client's approval of the draft.
3. VERIFIED. The same paragraph says the legacy "anonymous" option meant "appear in searches but remain anonymous".
   Both production and main treat anonymous as fully hidden, so neither rule reproduces the legacy meaning; this is
   the open E5 question.

## 1. Rules compared (source)

| | Production 78e6043 | Candidate 11216ec | origin/main 9df6b658 |
|---|---|---|---|
| `cvVisible` | ENT:180-186: hidden if `anon` non-empty and truthy; hidden if `active` non-empty and not truthy; else visible | ENT:180-186, identical text | ENT:184-193: hidden unless `anon` (trimmed, lower-cased) is one of `0,false,no,n,f,off`; then hidden if `active` non-empty and not truthy |
| SQL gate | ENT:170-177: account active, email present, current CV, candidate source row for this site; `anonymous`/`active` read for this site | same | same |
| Folder add | no visibility or entitlement check (07b F-1, F-2) | EMP:583-584: 403 `no_cv_access` without entitlement, then 404 unless `candidateCvVisible` | same two checks, strict `cvVisible` |

All three rows VERIFIED by `git show <sha>:<path>`. `truthy` = one of `1,-1,true,yes,y,t,on` after trim and
lower-case (ws_c_report.md section 1; `profile.js@78e6043:18`).

VERIFIED. Candidate vs production in the two files: ENT +9/-0 (the `candidateCvVisible` helper), EMP +10/-3
(`git diff --stat 78e6043 11216ec5`).

## 2. The four failing tests

Common to all four. VERIFIED: file SEC on origin/main, added by c5c2cdb. VERIFIED: results from TAP, run against
candidate source at 0547346 with main's test files (ws_c_report.md section 6); `git diff 0547346 11216ec5` over
`APP/platform_worker/src` is empty, so the result holds for 11216ec. Recorded, not re-run by me: trusted-CI run
49821977707 on 11216ec, security job 117 pass / 4 fail (`MIG/qa/GO_NOGO_2026-12-15_maintenance.md:87`). Every failing
assertion involves fixture CN only. Production baseline behaviour was derived by reading 78e6043 (not executed
against production).

### 2.1 G2b
- Identifier: SEC:86, `G2b candidate who never answered the visibility setting + entitled org: folder add is denied`.
- Expected: POST `/api/employer/folders/:id/items` for CN by an entitled org returns 400/403/404; 0 rows stored (SEC:87-89).
- Actual on candidate: 201, item stored. TAP:15-22 "must be refused (got 201)". VERIFIED.
- Production baseline: 201 (folder add had no visibility check at all; also 201 for explicitly hidden candidates,
  which is defect P2-17). VERIFIED by source, 07b:56-58.
- Candidate behaviour: 201 for CN because CN is listed by CV search under production's rule; hidden (`anonymous`
  truthy) and inactive candidates get 404 (EMP:584). VERIFIED.

### 2.2 G5b
- Identifier: SEC:132, `G5b CV search and CV view apply the same visibility and entitlement rule`.
- Expected: CN not listed by GET `/api/employer/cvs` (SEC:137) and GET `/api/employer/cvs/:acct` for CN denied with
  no CV bytes (SEC:143-147).
- Actual on candidate: fails at SEC:137, "candidate without an explicit answer must not be listed in CV search"
  (TAP:52-58). VERIFIED. The CV-view half was not reached in that run; INFERRED it would also fail (same `cvVisible`).
- Production baseline: CN listed and viewable to an entitled employer. VERIFIED by source (ENT@78e6043:180-186).
- Candidate behaviour: identical to production for search and view (function text identical; 2,116-pair grid, 0
  differences, ws_c_report.md section 3). Explicitly hidden candidate CH is not listed and is denied (G2 passes).

### 2.3 G6
- Identifier: SEC:155, `G6 denied folder adds create no rows (items, audit, ledger)`.
- Expected: four folder adds, including RA/CN (SEC:156), are refused and write no item, audit or ledger row.
- Actual on candidate: fails on the CN case, "denied case RA/acct:...07 must be refused (got 200)" (TAP:71-77). 200 =
  replay of the item stored in G2b. VERIFIED. The other three cases (hidden, no entitlement x2) are refused.
- Production baseline: no folder-add refusal existed for any of the four cases. VERIFIED by source.
- Candidate behaviour: refused requests write nothing; shown by the candidate's own test
  `tests/greenjobs_redesign/platform/folder_cv_gate.test.mjs:261` (G6, passing; ws_c_report.md section 5). VERIFIED
  that the test exists and that both gates sit before the insert (EMP:583-591).

### 2.4 G7
- Identifier: SEC:169, `G7 error responses carry no CV content, headline, name or other candidate data`.
- Expected: seven requests are all refused and none returns candidate data; one of them is "folder add, no answer +
  entitled" = CN (SEC:172).
- Actual on candidate: fails on status only, "folder add, no answer + entitled: must be refused (got 200)"
  (TAP:90-96). VERIFIED. No leak assertion failed in the TAP; the failure is the status check at SEC:180.
- Production baseline: folder add for CN succeeds. VERIFIED by source.
- Candidate behaviour: error responses carry no candidate data, per candidate test `folder_cv_gate.test.mjs:278`
  (G7, passing). The success response for CN returns `item_key` (the account id) only (EMP:586,592). VERIFIED.

## 3. Privacy requirement

1. VERIFIED. Signed DPA text (`MIG/outbound_2026-11-25/DPA_GREENJOBS_PRODCRAFT_FINAL.md`; signed PDF at
   `MIG/outbound_2026-11-25/signed/Data_Processing_Agreement_GreenJobs_ProdCraft_Signed.pdf`, PDF not opened here):
   - clause 6.1 (`:50`): process "only on the Controller's documented instructions (this agreement and written emails
     from Keith Molony or a person he names in writing)".
   - clause 3 (`:23-30`): purposes are migrating and "Maintaining the boards"; "No other purpose".
   - clause 6.3 (`:52`): Article 32 security measures.
2. VERIFIED. The DPA contains no clause on which candidates employers may see (grep of the FINAL text for recruiter,
   employer, CV, disclos, by default: only the lines above and storage clauses). No DPA clause requires the strict rule.
3. INFERRED. Clause 6.1 means a change to who is disclosed to employers, in either direction, should rest on a
   written Controller instruction. None exists for the strict rule (section 0 item 6). The Controller is the party
   who decides the lawful basis for listing never-answered legacy candidates; that is not the Processor's call.
4. VERIFIED. Services agreement (`MIG/outbound_2026-11-25/SERVICES_AGREEMENT_GREENJOBS_PRODCRAFT.md:41`) says
   profiles move "as far as Strategies' reports hold it"; it sets no visibility rule.
5. No repo directive states a visibility rule beyond `directives/gtm_client_workflows/greenjobs_redesign.md` (0
   hits for the anonymous rule) and the CTO directives quoted in section 0 item 7.

## 4. Client-approved product policy

1. Origin on main: c5c2cdb (11 Dec 2026), VERIFIED by `git log -S candidateCvVisible` and by the file history of ENT
   on origin/main (3f63836f, c5c2cdb3, 8d818696; 8d818696 touches only the featured/premium live count).
2. Follow-up 4a8a0947 (11 Dec 13:53 UTC) changed `parity_gaps.test.mjs` to "the fail-closed rule" because the tests
   job failed; "Code is unchanged". VERIFIED.
3. Who asked: the commit and test header say "Operator rule". The operator's wording covers folder add. No client
   request, no client reply, no approval found (section 0 item 6).
4. Documented product statements, all consistent with production's rule, VERIFIED:
   - `MIG/build/CUTOVER_RUNBOOK.md:592`: "Listed only with a stored CV, `anonymous` not set and `active` not 0".
   - `MIG/handover/TEST_REGISTER.md:237-238`: "listed only when not anonymous and not inactive (unknown = the export
     flag absent)".
   - `MIG/qa/ACCEPTANCE_CHECKLIST.md:94` (E30 "Deactivated / anonymous flags honoured ... never listed": PASS).
5. Profile field label: "Hide my profile and CV from employer CV search", bool, editable
   (`APP/platform_worker/src/accounts/profile_fields.json:699-703`). It is an opt-out control. The account form
   offers "Not set", Yes, No and stores '', '1' or '0' (`profile.js@78e6043:58,88`). VERIFIED.

## 5. Effect on migrated profiles

No production counts are available: no production database access in this task. The "~95,000 legacy profiles"
figure in ws_c_report.md section 8 came from a brief and was not measured.

Stored value combinations whose visibility changes (production/candidate -> main strict). Preconditions in every row:
account active, current CV, candidate source row on that edition.

| `anonymous` | `active` | Production and candidate | Main strict | Changes? |
|---|---|---|---|---|
| no row / NULL | empty or truthy | visible | hidden | YES |
| `''` or blanks ("Not set" saved) | empty or truthy | visible | hidden | YES |
| unrecognised (e.g. `2`, `maybe`, `null`) | empty or truthy | visible | hidden | YES |
| `0,false,no,n,f,off` | empty or truthy | visible | visible | no |
| `1,-1,true,yes,y,t,on` | any | hidden | hidden | no |
| any | non-empty and not truthy | hidden | hidden | no |

VERIFIED from the two function bodies (section 1).

Why the first row is likely large. VERIFIED: the importer writes a profile row only for a non-empty export cell
(`APP/accounts_import.py:507-509`, "if not v: continue"), so a blank `bAnon`/`anon` cell becomes "no row".
INFERRED: every migrated candidate whose export cell was blank is in row 1 and would vanish from CV search under the
strict rule. How many is not known.

INFERRED: a candidate who signs up on the new site and never opens the setting is also "no row": default-visible
under production's rule, default-hidden under strict. Whether such an account gets the candidate source row the SQL
gate needs was not checked (GAP).

## 6. Employer-access implications

1. VERIFIED. Under production's rule (candidate), an entitled employer keeps exactly today's CV search and CV view
   results; an org without active CV access is refused search, view and now folder add (403), staff bypass unchanged
   (EMP:583; candidate test `folder_cv_gate.test.mjs:173,194`).
2. INFERRED. Under the strict rule, entitled (paying) employers lose every never-answered candidate from search and
   view on the day it ships; result counts drop by an unmeasured amount. CV credits already spent on such candidates
   stay spent; whether a repeat view of a previously opened, now hidden candidate is refused was not tested (GAP).
3. VERIFIED. Neither rule widens access: the strict rule's visible set is a subset of production's (table above).

## 7. Folder-security implications (P2-17, P2-18)

1. Definitions, VERIFIED: `tests/greenjobs_redesign/security/security_routes_part2.test.mjs:257` (P2-17: add of a
   hidden candidate must be refused, nothing stored) and `:264` (P2-18: org without CV access must be refused).
   Findings: `MIG/qa/autonomous_2026-12-11/07b_security_candidate_employer_r2.md:43-44,56-62`. Preserve order:
   `MIG/qa/directives/GJ-CTO-RELEASE-V1.2.0.md:176`, `GJ-CTO-RELEASE-V1.3.0.md:140`.
2. VERIFIED (prior run, ws_c_report.md section 6): main's `security_routes*.test.mjs` against candidate source, 112
   pass / 0 fail, P2-17 and P2-18 pass. P2-17's hidden fixture is not CN, so it does not need the strict rule.
3. VERIFIED. Both gates are in the candidate (EMP:583-584) and run before the replay lookup and the insert.
4. VERIFIED. Under production's rule a folder can hold only a candidate that CV search on that board already lists
   to that employer. INFERRED: adding CN to a folder exposes nothing search does not already show.
5. Not checked (GAP): whether the folder read re-applies the visibility rule to items already stored, i.e. what an
   existing folder shows after a candidate later hides themselves. This is the same under either rule.

## 8. Cross-site / tenant implications

1. VERIFIED. The `anonymous` and `active` values are read per edition (`p.site = ?1`, ENT:170-177) and the candidate
   must have a source row on that edition. Either rule is evaluated separately for IE and UK; a holder on both can be
   visible on one and hidden on the other under both rules.
2. VERIFIED. Main's SEC fixtures are IE only (security_helpers.mjs:184-189, all rows `'ie'`); the four failing
   tests exercise no UK case. The candidate's own suite has a UK case and a tenant-boundary case
   (`folder_cv_gate.test.mjs:127,203`: other org's folder, other edition's folder, other country's candidate refused).
3. VERIFIED. The choice of rule does not touch organisation scoping: the folder ownership and entitlement checks are
   separate from `cvVisible` (EMP:583 uses the folder's own `employer_id`).
4. INFERRED. Under strict, the per-edition effect could differ if one edition's export had more blank cells; not
   measurable here.

## 9. Cost of each option

### Option A: keep production's rule (determination b; candidate unchanged)
- Candidate SHA: stays 11216ec51def375cddd7d380642caf137c0519c4. No new authorisation, CI or staging cycle.
- Main changes (new main SHA, one PR):
  - ENT: `cvVisible` back to production's text, drop `ANON_NO` (about -7/+3 lines).
  - SEC: G2b, G5b, G6, G7 re-pointed so CN is expected visible / addable (or CN replaced by an inactive fixture in
    the refused lists, as the candidate's suite did); header lines 1-5 reworded.
  - `tests/greenjobs_redesign/platform/parity_gaps.test.mjs`: undo 4a8a0947's assertions (candidate and main differ
    by 6 lines, `git diff --stat 11216ec5 origin/main`).
  - `tests/greenjobs_redesign/security/security_helpers.mjs:29,187-188`: comments only.
- Privacy exposure that remains: never-answered candidates stay listed, as in production today. Needs the client's
  answer to E5 to close.

### Option B: adopt main's strict rule in the release (determination a)
- New candidate SHA: one more commit on `release/2026-12-15-small-fixes`, effectively reverting 0547346's rule part.
- Files: ENT (+7/-3, the reverse of ws_c_report.md section 2), EMP (comment), 
  `tests/greenjobs_redesign/platform/folder_cv_gate.test.mjs` (table test, "legacy profile ..." test at :161, G1 UK,
  G2, staff bypass, G6, G7 expectations), `parity_gaps.test.mjs` (2-4 lines).
- Then: new allowlist authorisation PR (supersedes #83), branch CI, trusted CI, staging on both editions.
- Product cost: an unmeasured number of legacy candidates disappear from paying employers' CV search with no client
  instruction on record; conflicts with V1.1.0:285,291 unless the operator and client approve.
- Main's four tests pass unchanged.

### Either way
- P2-17 and P2-18 stay fixed.
- The affected count should be measured read-only in production before a strict rule ships (one aggregate query on
  `account_profile_fields`; not run here).

## 10. Gaps

1. No production counts (no access).
2. Gmail not searched in this task; the correspondence capture in the repo has 0 relevant hits. A client instruction
   could exist outside the repo.
3. The signed PDFs were not opened; the DPA quotes are from `DPA_GREENJOBS_PRODCRAFT_FINAL.md`. Whether the FINAL
   markdown is byte-identical to the signed PDF was not checked.
4. The four failures were not re-executed in this task: evidence is the existing TAP (source identical to 11216ec in
   `platform_worker/src`) plus the recorded CI run 49821977707.
5. The second half of G5b (CV view of CN) was not reached in the TAP; its failure is inferred.
6. Client approval status of the privacy notice draft: no record found (searched the same places as section 0 item 6).
7. GJ-CTO-RELEASE-V1.2.0 is present in the working tree as an untracked file
   (`MIG/qa/directives/GJ-CTO-RELEASE-V1.2.0.md`), although `MIG/qa/MASTER_OPEN_ITEMS.md:259` and
   `MIG/qa/directives/CHANGELOG.md:27` say it was not found. No "approved candidate visibility contract" document
   exists in the repo (V1.3.0:139 refers to one).
8. Not checked: folder read behaviour for already-stored items; whether new sign-ups receive a candidate source row.
