# GreenJobs session handoff — 18 Dec 2026 08:25Z (from session 8c03af52 / session_01MJWNLhSZEUoNWizvYoCwi6)

Paste this whole file as the first message of the new session, or tell it: "Read
deliverables/greenjobs_migration_2026-11-06/qa/evidence_2026-12-17/SESSION_HANDOFF_2026-12-18.md on branch
claude/gj-gonogo-1215-1797357025 and continue." Continue; do not restart the investigation. Do not acknowledge, recap or
ask questions that are already answered below.

## 0. Secrets and variables (read first)
1. Rule changed by the operator on 18 Dec ("Flip for chat only"): key values MAY be shown in chat when the operator
   asks; repo files, commits, logs, artifacts and the public Pages previews stay key-free. The values were given in
   the 18 Dec chat handoff, never in this file. Full access comes from the environment, not
   from copying: start the new session in the same Claude Code cloud environment as this one (create_session with no
   environment_id inherits it) and every variable below is present with its value.
2. Variable names present in this environment on 18 Dec 08:24Z (check with `env | cut -d= -f1`, never print values):
   1. GreenJobs: GREENJOBS_CF_TOKEN, GREENJOBS_CF_TOKEN_B, GREENJOBS_RESEND_TOKEN, GREENJOBS_SMOKE_ACCESS_CLIENT_ID,
      GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET, GREENJOBS_STAGING_BUILD_TOKEN, GREENJOBS_STAGING_GJ_ACCESS_CLIENT_ID,
      VERCEL_GREENJOBS_MIRROR_TOKEN.
   2. Cloudflare / storage: CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN, PRODCRAFT_CF_ACCOUNT_ID, PRODCRAFT_CF_TOKEN,
      R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET, R2_ENDPOINT, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY.
   3. GitHub: GH_TOKEN, GITHUB_TOKEN (only `gh api` REST works; GraphQL and `gh pr`/`gh issue` are refused).
   4. Mail / messaging: GMAIL_SMTP_USER, GMAIL_SMTP_APP_PASSWORD, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (never use to send
      without the operator's say).
   5. Other: OPENROUTER_API_KEY, APOLLO_TOKEN, HIGGSFIELD_API_KEY, INSTANTLY_API_KEY, LEADOCEAN_API_KEY, PROSPEO_API_KEY,
      REOON_TOKEN, SERPER_API_KEY, VERCEL_TOKEN, API_KEY_21ST, Ample_Leads_API_KEY, GLM_5_3_TOKEN, HANDOFF_TOKENS.
   6. Proxy-injected (no key needed): api.apollo.io, api.higgsfield.ai, api.resend.com, api.vercel.com.
3. Pairing rule: "Select Access client IDs and secrets as one complete validated pair. Never combine independent fallback
   values." GREENJOBS_SMOKE_ACCESS_* is the validated pair. GREENJOBS_STAGING_GJ_ACCESS_CLIENT_ID has no secret here.
4. Known access limits (recorded once; do not re-ask): GitHub returns 403 on environments/secrets listing; the auto-mode
   classifier DENIED the read-only production D1 aggregate count (do not retry by another route); no staff Access
   identity on staging; no real-inbox evidence path; Fable model exhausted until 20 Dec 06:00 UTC (workers `model: opus`).
5. Gmail MCP (debolshop inbox) is for READING client mail only. Never create drafts or send.

## 1. Where things are
- Repo: dmazumdar186/deb-antigravity-claude-workspace. Work branch: `claude/gj-gonogo-1215-1797357025` (PR #79, draft,
  subscribed). Tip dd11315d, tree clean, pushed.
- main: e15aa5360df469d8ef71fd2aa19d5797ad230c0e (tooling SHA).
- Release branch `release/2026-12-15-small-fixes` tip = final candidate
  **c7dc24036881aaf09e2dd50b17e4233006941054** (merge of PR #89 onto e1dedc33; tree equals 48666255).
  - S1 456891bb: cross-country sign-in HTTP 405 fix + 2 www Cloudflare routes.
  - S2 2435e0c7: wrong-edition redirect drops `?t=`.
  - T 48666255: A6 typography.
- Previous candidate e1dedc33a18ce14dab0d729b308dfe1377094fd9. Production baseline
  78e6043442f9cbf7f1006c4da947539b3171d960. Production lkg.json: sha null, release_id "bootstrap".
- Single source of truth (register): `deliverables/greenjobs_migration_2026-11-06/qa/MASTER_OPEN_ITEMS.md`, section
  "## L. 17 Dec" (L.1–L.12). Evidence: `.../qa/evidence_2026-12-17/staging_c7dc2403_verification.md`. Mistakes ledger
  `.../qa/MISTAKES_LEDGER.md`. Scope trace `release_a_scope_trace.md`.
- Release code: `greenjobs_redesign/` (release.py at `…/greenjobs_redesign/deploy/release.py`; gate
  `deploy/release_count_gate.py`, never edit; allowlist `deploy/release_branches.json` on main).
- Full previous transcript (this container only, 63 MB, do not read whole):
  `/root/.claude/projects/-home-user-deb-antigravity-claude-workspace/8c03af52-1a55-5d5e-ac31-a816d58d563f.jsonl`.

## 2. Platform facts
- Cloudflare Workers `greenjobs-platform-staging` (IE) / `-uk`, Pages, shared D1, R2; editions IE and UK.
- Staging boards https://greenjobs-gj-stg-ie.pages.dev and https://greenjobs-gj-stg-uk.pages.dev; production
  www.greenjobs.ie and www.greenjobs.co.uk.
- Flow: release/* branch → exact-SHA allowlist on main → `greenjobs-cd-staging` (authorize → trusted-ci →
  deploy-staging; step 20 = 97-case matrix + gate) → protected `greenjobs-promote` (from main, release_branch + exact SHA).
- Gate maintenance mode: required = 15 baseline_safety_cases ∪ cases of every touched capability; BLOCKED/NOT_AUTOMATED
  counts COVERED_BY_TEST only if that capability's tests are unchanged baseline→sha.
- Staging Pages `_routes.json` mirrors production-routed paths (release.py 527–562, 1795–1810): Pages emulation, not
  zone-route execution. Production `workers_dev = false` (wrangler.toml 584).
- release.py rollback (line 2462) restores previous Worker + Pages versions, not routes; first deploy →
  `rollback_impossible`, points to `release.py unroute`; defaults `--env production`; no staging rollback workflow.

## 3. Done (do not redo)
1. Candidate built per the operator's 17 Dec instruction; S1, S2, T separate commits. Inventory e1dedc33→c7dc2403:
   10 files +290/−10 (index.js S1+S2, wrangler.toml S1, accounts/routes.js, formpage.js, routes/applications.js S1,
   styles.css T, 4 tests), each justified in the evidence file §2.
2. Staging run 50099600852 on c7dc2403: authorize, trusted-ci, deploy succeeded; full smoke PASS (same-country sign-in,
   DRY_RUN). Gate FAIL: PASS 35, COVERED_BY_TEST 28, FAIL 25, PROTECTED_NOT_VERIFIED 3, SCHEDULED_POST_DEPLOY 1, trend 5.
   The 25 failing IDs are identical to run 50059881117: 0 closed, 0 new, 0 caused by the candidate. Causes: 4
   staff-identity (J1-SIGNIN-007, J1-SIGNIN-012, J1-ACCOUNTS-007, J1-PERM-001), 5 NOT-BUILT, 6 employer_console BLOCKED,
   6 mail, 2 apply, 2 sanitisation.
3. Staging routing probes (unauthenticated): pages.dev wrong-edition GET/HEAD → 301 public max-age 3600, query kept;
   token URLs → 302 no-store, no-referrer, token dropped; POST → 303 (no 405); same-country 200; wrong-edition GET of
   sign-in → 404. workers.dev R3-2 301 keeps `?t=` (public max-age 300, staging only).
4. Typography on deployed `/` and `/jobs/` (IE/UK × 1440/390 × light/dark): off-sizes classified (.kbd and
   `.search .field label` 0.72 exempt; hero 1.10 and body clamp 1.01 intentional); no overflow. NOT measured: search
   suggestions, job pages, ask pages, axe. A6 NOT closed.
5. Rollback: source-level only. Worker rollback leaves the 2 routes in place; 78e6043 behaviour on them unverified; no
   staging drill run.
6. Sign-in matrix: session/cookie isolation and CSRF rows "not examined"; registration and stale-submission rows "status
   only; writes N/V". Real-inbox sign-in not done (no path).
7. Register L.4: V1.3.0 §8 defect — apex→www 301 keeps `?t=` and is cacheable 1 h; pre-existing; fix is operator decision.
8. Verdict recorded L.10: **NO-GO — SPECIFIC MANDATORY BLOCKERS REMAIN**.
9. Gmail sweep (read-only) to 17 Dec 17:15Z, recorded L.12 (dd11315d). New threads: (a) 1a284d8903d2f957 "Change" (msgs
   1a284d8903d2f957 16:31Z, 1a284da30e98500a 16:33Z) from Diana (finance): replace "Greenjobs" with "Gaia Talent Ltd,
   trading as GreenJobs" in two places shown in screenshots (not opened; target undetermined). (b) 1a284e9bbd55078c
   "Ulster Wildlife Logo" 16:50Z from Rashieda: returning employer's logo missing on both sites, asks whether staff can
   update logos themselves; the 15:17Z Mott MacDonald self-serve steps (thread 1a2848b6e9d0e8d3) answer it. No email sent.
10. PR #79 notifications after dd11315d: only Pages previews and check_suite completed (green) — no action.

## 4. Metrics (unchanged; report changes only with evidence)
Level 4 60/100 (peer-review gap 0); Level 5 0/8; mandatory acceptance 63/88; Release A 4/6 staging-verified; client
items in production 0/13. Last checkpoint class FORWARD; release NO-GO.

## 5. Binding operator instructions (verbatim key text)
- 17 Dec newest: "Include the cross-country sign-in fix alongside A6 typography in one new Release A candidate. This
  authorises candidate preparation and staging verification only. It does not authorise production deployment,
  production routing changes, release-gate waivers or any reduction in acceptance criteria." "It does not authorise an
  authentication redesign, cross-domain session sharing or unrelated multi-region functionality." "Do not blindly
  cherry-pick main or introduce unrelated changes." "Do not delete, weaken, reclassify or waive a failing test to obtain
  a green result." "Do not inherit previous PASS results where the underlying candidate, environment, fixture or
  execution path has changed materially." "Worker-harness tests alone must not be represented as proof of Cloudflare
  route execution." "Do not overwrite or fabricate the production ledger." "Do not inflate any Level 4 or Level 5 score
  based on source inspection alone." "Use the existing register as the single source of truth. No production action
  without my explicit subsequent authorisation." Requires: RED/GREEN sign-in evidence both directions (UK→IE, IE→UK)
  incl. real-inbox sign-in, registration, company registration, saved jobs, tokens expired/invalid/consumed, session and
  cookie isolation, CSRF, stale forms, no unintended emails/writes; routing on www/apex/staging Pages/workers.dev,
  GET/HEAD/POST, trailing slashes; 301 caching of token URLs; typography in a real browser on all surfaces; all 25 cases
  reconciled individually; candidate-specific staging rollback and roll-forward; read the 14 Dec client email on sign-in;
  one GO/NO-GO report.
- V1.4.4: Friday 18 Dec internal Release A target; Monday 21 Dec client commitment. Keep A5, parity, GA4, backup
  restore, rollback, LKG, CEC-01 tracked separately. "Do not deploy an ineligible candidate. Do not send external
  communications, mutate production state or waive mandatory gates without explicit authorisation." "No new
  credentials, rotations or privilege changes without demonstrated necessity and explicit approval." "Do not copy
  customer data into staging." Separate historical vs current evidence; never raise a score on documentation alone.
- V1.4.1: dates Fri 18 Dec Release A, Mon 21 Dec presentation, Wed 23 Dec functional, Thu 7 Jan multi-location. "If the
  combined candidate cannot become eligible in time, prepare the smallest independently releasable Release A candidate
  using existing completed changes." Metrics M1–M5; "NOT MEASURABLE. Never invent a percentage." Checkpoint = one table
  `Metric | Previous | Current | Delta | Evidence` + ≤150 words; no checkpoint solely because a notification arrived.
- 17 Dec: "Stop all further credential-storage engineering. No secret creation, rotation, permission changes,
  session-duration changes or new authentication infrastructure." "If access is unavailable, record the limitation once
  and continue every independent task. Do not repeatedly ask me to resolve the same blocker." "If all independent work is
  exhausted, consolidate the remaining operator-dependent actions into ONE minimal checklist."
- **"DO NOT SEND EMAILS WITHOUT CONSULTING ME"**. Any email text goes to the operator in chat, passed through /redteam,
  never as a Gmail draft or send.
- Earlier: no --gate-override; never edit the gate or tests; do not merge main into the release; do not apply migration
  0022; production only via protected greenjobs-promote after a 0-SKIP staging smoke; "Do not recreate staging. Do not
  wipe staging data indiscriminately. Do not blindly retry Cloudflare deployments."; "Never use DB restoration as routine
  rollback."; do not merge superseded PR #80; never resend the controller email; do not change global visibility policy
  without the controller's documented instruction; ignore Pages preview notices; GRE-11 no destructive SQL; no candidate
  PII in commits/issues/Telegram; never touch `.claude/brain/eval/observations/*.jsonl` (keep 2026-12-15/16/17-8c03af52
  uncommitted; never touch 2026-12-11-7e36568f.jsonl or 2026-12-14-7e36568f.jsonl); no subscription upgrade or repo
  visibility change; keep PR #76 prototype out; "Do not open successive speculative PRs."
- Working hours 09:00–21:00 CET; refer to the operator as "they". Session model was Opus 5.5 by the operator's
  `/model claude-opus-5-5`.

## 6. Decisions made (do not re-open)
Gate and tests never edited; the gate FAIL is the honest result; do NOT re-run staging without a changed candidate.
Controller email never resent. No retry of production D1 count. One worker, model opus. S2 stays separate. No
production probing. Release A stays 4/6. NO-GO recorded.

## 7. Open items
### Go-approved (standing orders)
1. FIRST: read-only client Gmail sweep from 17 Dec 17:15Z to now; record message ids in register L (new L.13), commit,
   push. Standing order: sweep before every session end.
2. Persist a checkpoint before session end (V1.3.0 §11).
3. Lower priority: CEC-01..08 proportionate work; narrow notification/pushback-hook correction. Not started.
4. On Pages-preview or #79 check_suite notices: one line plus the Claim/Objection/Resolution triple, no action.

### Waiting on operator (register L.11; never re-ask)
1. Whether to draft the Ulster Wildlife logo reply to Rashieda (asked once 17 Dec; no answer).
2. Diana "Change" request: target and action undetermined.
3. LKG production-state approval.
4. Disposition of the 5 NOT-BUILT cases.
5. A real-inbox evidence path.
6. A staff Access identity on staging.
7. R20 redirect fix.
8. Client clarifications: A7, A5 IE, B6, GA4, the 21 Dec communication.
9. Promotion per exact SHA, incl. the 2 routes and authority to remove them on rollback.
10. Staging rollback mechanism, or approval to run `release.py rollback --env staging-gj` from a workflow.
11. Fix the apex `?t=` defect and workers.dev R3-2 passthrough?
12. Should changed capability tests keep voiding COVERED_BY_TEST?
13. Privacy Q3–Q6 and Q5 wording.
14. GRE-11 erasure (2 requests).
15. Backup copy outside Cloudflare; never-started-backup alert; split-format restore drill.
16. Release C scope. 17. Billing and CI D1–D3. 18. Production zero-applications query.
19. GJ_NIGHTLY_STAGING_LOAD; brain eval budget; observation-log ignore rule.
20. Text of the decisions between V1.4.1 and V1.4.4. 21. Any email or external communication.

### Ideas (NOT approved; never act on them)
Fix apex/R3-2 token redirects in this candidate; a staging rollback workflow; harness test of 78e6043 on the 2 routes;
measure search suggestions/job/ask pages/axe on staging (would advance A6); open Diana screenshots via a worker; gate or
policy edits; session storage; live mail under DRY_RUN; IE logo/ecology mapping; hand-editing lkg.json;
`sector_redirects --live`; staging re-run; PR #83 edits; branch cleanup; a second worker; CV-visibility code changes;
send_later check-ins.

## 8. Workspace mechanics
- Every reply ends with Claim / Objection / Resolution lines; the Objection must contain a digit (Stop hook). Stop hook
  demands commit + push of changes. Call WrapUp once before the closing message of a turn that changed files or ran
  commands.
- Commits end with `Co-Authored-By: Claude <noreply@anthropic.com>` and
  `Claude-Session: https://claude.ai/code/session_01MJWNLhSZEUoNWizvYoCwi6` (new session uses its own URL). No model IDs
  in repo artifacts. PRs are drafts; body ends with the Claude Code line + session URL.
- Never say fixed/green/done/works without a check that turn, naming where (code/staging/live).
- `python3` only; absolute paths with `cd /home/user/deb-antigravity-claude-workspace &&`; no foreground sleep; background
  long jobs. `gh api` ready_for_review: `-X POST repos/{o}/{r}/pulls/{n}/ccr/ready_for_review` (retry 503 with backoff).
  Merge: `gh api -X PUT …/pulls/{n}/merge -f merge_method=merge -f sha=<full>`. `--input` PR create is blocked.
- curl header capture: use `-D -` (not `-I -X`). Gmail `in:sent` misses prodcraft-sent mail.
- Never read a worker's `.output` JSONL; at most one re-run per job; deferred tools need ToolSearch `select:<name>`.
- GreenJobs standing orders: update MASTER_OPEN_ITEMS in the same commit as evidence; DPA is signed; nothing to prod
  unless staging ran the full smoke with 0 SKIP; after any prod release: staff sign-in IE+UK, real apply with CV, mail in
  inbox, roll back first on failure; never say "by design"; an unkept promise is P1.
- Brain eval 2026-12-16 WARN (budget_skipped, dead_lesson, jev_replay_incomplete, label_coverage_gap_ceiling); report
  `.claude/brain/eval/reports/2026-12-16.md`.
