# GreenJobs handoff, Sun 6 Dec 2026 evening (supersedes HANDOFF_2026-12-06.md)

Read first, in order: `.claude/greenjobs/STANDING.md` (auto-injected on GreenJobs prompts), this file,
`qa/MISTAKES_LEDGER.md`, `qa/evidence_answers_2026-12-06/` (A tracker/matrix/stories, B client feedback, C parity/CI,
D live journeys/email/security), `qa/MASTER_OPEN_ITEMS.md` (42 items; NOT yet updated with 6 Dec evidence).
Branch `claude/wonderful-mccarthy-slh2r6` = main (head 6d0714ad at writing). Fuel: weekly pool ~16% used Sunday;
must last to Sat 12 Dec. Operator is exhausted and has lost trust: evidence only, no promises, no "fixed" without a
check run that turn and where (code / staging / live).

## 1. Production state (live, verified 6 Dec)
- Worker cfb532f5 (source 177d6b36). Promote of a8f794d4 at 16:22Z was ROLLED BACK at 16:26Z (staff
  /api/admin/jobs 500 on IE+UK). After rollback staff sign-in IE + /api/admin/jobs = 200.
- The 500 also hits cfb532f5 (5 Dec 02:24Z): root cause = unindexed admin jobs list overloading D1 under concurrent
  consoles (no exception text seen: Workers observability API 403). RISK FOR MONDAY: several staff opening admin at
  once can 500. Fix 8ba44ca0 (index 0016 jobs_site_updated + filter-only SQL + prod-vars test), audited (640 combos,
  0 diff), CI green on e16ec5a4 (run 47680358197). NOT LIVE.
- Rollback cmd: `GREENJOBS_RELEASE_TARGET=production bash execution/gtm_client_workflows/greenjobs_redesign/deploy/rollback.sh --record .tmp/greenjobs_release/production/deploy_record.json --execute`
  (container-local; the record's `previous` = Worker cfb532f5, Pages ie ee7ad984…, uk 3a2eab60…).
- Prod env mapping: GREENJOBS_PROD_CLOUDFLARE_* = CLOUDFLARE_* (key `greenjobs-deploy`, …82dd).

## 2. OPERATOR RULE (6 Dec): nothing to prod, and no promote approval asked, until staging runs FULL smoke, 0 SKIP
Staging-gj state: deployed ae400a7 (contains e16ec5a4 + 0016 applied), prod-scale synthetic data
(ops/staging_synthetic_seed.py: 73,177 jobs, 171,527 accounts, 278,361 applications, all @example.com).
Smoke `full_no_access`: 55 PASS / 2 SKIP (write_flow, admin_list_concurrency) / 0 FAIL.
Blocked on two operator browser steps (Claude in Chrome prompt already given in chat):
1. Policy "staging-gj smoke service token" (Service Auth, include token `greenjobs-smoke staging-gj (staging only)`,
   id 89e14512-6005-4bfa-8f6e-3b243db08595, client_id bf831f2c…) on STAGING Access app e41ed8c2 only. API POST by a
   session was refused by the permission classifier: do NOT retry via API; operator does it in the dashboard.
2. Rotated secret saved as env vars GREENJOBS_GJ_SMOKE_ACCESS_CLIENT_ID / _SECRET in "Default Cloud Environment"
   (first attempt did NOT save; verify with get_environment before any run). Env vars appear only in a NEW session.
Then (new session): wrangler.toml [env.staging-gj]/[env.staging-gj-uk] ACCESS_SERVICE_TOKEN_IDS = client id,
environments.json staging-gj access -> service-token kind, smoke_mode full, write_flow/account_flow on board hosts;
map GREENJOBS_SMOKE_ACCESS_CLIENT_ID=$GREENJOBS_GJ_SMOKE_ACCESS_CLIENT_ID (and _SECRET); `npm ci` in platform_worker;
`GREENJOBS_STAGING_ENV=staging-gj GREENJOBS_RELEASE_TARGET=staging-gj bash execution/gtm_client_workflows/greenjobs_redesign/deploy/stage.sh --execute`
until 0 FAIL / 0 SKIP. Steps also in deploy/ENVIRONMENTS.md "staging-gj at prod scale". Child session
session_01MJWNLkJBYAHg74pTSB12DL was BLOCKED on exactly these two items.
Open review before prod: the worker let the service token read GET /api/admin/jobs (prod ACCESS_SERVICE_TOKEN_IDS
empty) — needs an independent security audit before promote. Mail on staging stays DRY_RUN (operator 2 Dec ruling);
if the smoke counts it as SKIP, report it, never fake a pass; operator was asked (no answer yet) whether to allow
live mail on staging to debanjan@prodcraft.fyi only.
After staging is 0 SKIP: ask "approve promote of <sha>"; promote = `bash .../deploy/promote.sh --execute
--staging-record .tmp/greenjobs_release/staging-gj/deploy_record.json [--accept-no-access-staging only if still
needed + operator words]` from the workspace checkout detached at the CI-green sha; then STANDING rule 3 checks
(IE+UK staff consoles at the same moment, real apply with CV, mail inbox). Roll back first on any failure.

## 3. A1 Strategies CV export (deadline: Strategies deletes ~10 Dec)
- Keith's Drive share "5104.zip" (file id 1w7yuWAGkIGhTjcnT8v36oOfFIm37ki-d, forwarded by operator msg
  1a24b905e7fbf78e) is publicly downloadable from the cloud: use
  `https://drive.usercontent.google.com/download?id=1w7yuWAGkIGhTjcnT8v36oOfFIm37ki-d&export=download&confirm=t`
  (the /view URL returns an HTML page). Zip password is in Strategies msg 1a23c2fc5a1a57f7 (pipe it via
  `--password-stdin`, never as an argument). ~1.8 GB.
- Run: `strategies_cv_fetch.py --url <above> --site uk --live --r2 --password-stdin` (CVs go straight to R2
  `greenjobs-archive` cv_inbox/uk/, DPA 8.1). Started this session ~18:00Z; at handoff 3 processes still running
  and the log was EMPTY (no progress output): check R2 `cv_inbox/` object count; if nothing landed, re-run in a fresh
  session. Site (UK vs IE) of 5104.zip is NOT verified: confirm from the zip content before import.
- Second site's link is still missing (Strategies: one per site). Not in mail. Ask Keith / Paul Bowers via a
  /redteam-gated draft. Then import: `dpa_guard.py run -- accounts_import.py --site <ie|uk> --cv-dir ... --emit-sql`,
  reconcile. DPA marker `.tmp/greenjobs_dpa_signed.json` {"signed_on":"2026-11-26","signed_by":"Controller director"}
  is container-local: recreate it. DPA IS SIGNED (PDFs in outbound_2026-11-25/signed/).

## 4. Client feedback since Thu 3 Dec (54 items; B_client_feedback.md has the full table)
Diana 16, Keith 16, Rashieda 22. Answered 11 / fixed live 20 / fixed not live 11 / open 10 / not in tracker 2.
No new client mail on 6 Dec (Gmail sweep at ~18:40Z). Add to tracker: Keith's 5104.zip share (A1); Diana
1a23caca108027c1 "Gaia has over 100 jobs - I actually don't know why" (unanswered).
Open: Keith — confirm CV export download (A1), payment provider (F20), "make this happen" on Rashieda's 6 points.
Rashieda — R12 does the client see the CV in their account (A5, reply owed, msg 1a24074d9acdc0da); R16-R22 fonts
(A8), editor cursor jump (A2), paragraph spacing (A3), footer text (A6, Keith approved), B Corp logo + B Lab link
(A7, needs her URL), rebrand (A9): none has a commit.
Unkept promises (P1 each): Copy button live confirmation in its thread; go through point 7A with Rashieda; tell
Rashieda CV is now required; AWS backup guide for Diana (promised 1 Dec). 3 Dec 23:33 reply said CVs arrive attached
while new-site CVs were not stored until 58b39d27 (4 Dec). All outward text via /redteam; emails numbered, no
signature.

## 5. Tracker / matrix / stories (A_tracker_matrix_stories.md)
42 items: closed with live evidence 2 (D1, B6 UK side), fixed not live 3 (C4, C6, D3), blocked on client 6
(A1, B5, B10, D6, A7, A12), open 31. Severity matrix PRIORITY_MATRIX_2026-12-03.md: 40 rows, stale since 3 Dec
16:40Z. TEST_MATRIX.md 97 cases (43 P0): 71 never run incl. 26 P0. Stories: staff 41, migrated employer 14,
migrated candidate 11, new employer 8, new candidate 9, cross-cutting 14; 0 automated-and-linked. Add tracker rows:
admin 500 (P0), logo upload NOT BUILT, monitoring never ran, DMARC p=none, TLS min 1.0 + SSL "full" not strict,
UK application mail sent from send.greenjobs.ie, B8 no candidate confirmation email, gaia_feed_sync.py:756 XXE.

## 6. CI/CD facts (C_parity_cicd.md)
greenjobs-ci 293 runs (57 ok / 93 fail); red on main 72.9 h 3-6 Dec. cd-staging 0/147 (needs GitHub secrets and
targets `staging` not `staging-gj`; GitHub secrets API is 403 from cloud: do not ask the operator to paste — run
stage.sh from the workspace instead). promote workflow never ran; prod deployed by hand with release.py (now
fail-closed on CI for the exact sha). Monitor/backup skipped forever (GREENJOBS_MONITOR_READY unset). No coverage
measurement. pytest 1,179 pass + 18 errors (test_gaps.py / test_scrape.py missing fixture `tmp_root`: fix).

## 7. THE OPERATOR'S 15 QUESTIONS (answer each with evidence at every status report; never drop one)
1. Status of all feedback and recommendations from Diana, Keith, Rashieda in all emails since Thursday morning.
2. Status of all user stories for all user journeys for every user type (new/existing candidate, new/existing
   company, admin roles and permissions).
3. Status of the severity/priority matrix.
4. Testing on staging and production: is there a 1:1 match, or will live bugs pass staging into prod?
5. What assumptions and hallucinations were made.
6. Can companies post jobs (themselves, or via Rashieda/Diana) with all job details AND the logo without error?
   (Logo upload is NOT BUILT; 0 of 53 jobs since 1 Dec has a logo.)
7. Can candidates, old and new, find jobs via the search bar or job lists, apply with a CV, and see it in their
   profile? (Search proven live; profile view not proven live.)
8. Can admins Keith, Diana, Rashieda use the admin console to post jobs and make changes simply, and receive emails
   immediately, no lag, not in spam? (None of the 5 staff addresses has signed in yet; admin 500 risk.)
9. Will employers and candidates receive every email (application sent, CV list, profile created, alerts) in the
   inbox, not spam, with no exposed links that are a security risk?
10. Is security, encryption and encapsulation enabled at every level?
11. Does the platform behave like Indeed / Welcome to the Jungle (public journeys)? (No parity test exists.)
12. Which metrics, OKRs and evals measure every part of the application? (None live; monitoring never ran.)
13. Was every fix pushed to prod with 100% regression coverage, nothing broken elsewhere?
14. Is test coverage 100%, actually run, and will it always run?
15. Does the CI/CD pipeline actually work (Maven/Jenkins question: GitHub Actions is the CI), and how did S0/P0 and
   S1/P1 bugs get through?
Also from the operator's first message: no P0/P1 like Thursday night; staging a replica of prod; parity with
Indeed / Welcome to the Jungle / Monster from public sources; quantifiable proof we beat Strategies; AWS best
practices from source (A10 AWS guide); use Jev, Brain, evals, OSS where useful; integrate all of Rashieda's, Diana's
and Keith's feedback; never assume "CVs not sent is acceptable" or "admin blocked is fine".

## 8. Mistakes made this session (also in qa/MISTAKES_LEDGER.md, 13 rows)
Asked the operator for GitHub secrets that were in env; said the A1 link was "not in the mailbox"; called staging
green as if it proved prod; blamed the admin 500 on the new build; promoted with a skipped admin flow; tracker not
updated. Code gates now: release.py CI-green check; admin_jobs_prod_p0.test.mjs. Hook gate: STANDING.md.

## 9. First actions next session
1. get_environment: confirm GREENJOBS_GJ_SMOKE_ACCESS_CLIENT_ID/_SECRET exist; confirm with operator the staging
   Access policy was added. Then finish §2 to 0 SKIP and report.
2. Check A1 fetch (R2 cv_inbox count); re-run if empty; identify the site of 5104.zip.
3. Update MASTER_OPEN_ITEMS with every 6 Dec evidence row and the new rows in §5; refresh PRIORITY_MATRIX.
4. Draft (redteam) replies: Rashieda A5 + CV-required notice + 7A; Copy-button confirmation; Diana "100 jobs";
   Keith second CV link + payment provider.
