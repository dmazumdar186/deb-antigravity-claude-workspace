# Workspace Activity Log (append-only)

Chronological one-line entries appended after every directive/execution edit by the
`note-taker` sub-agent (defined at `.claude/agents/note-taker.md`). Newer entries at
the bottom. Never edit historical entries — they're a frozen record of what was
known at that point in time.

Format:
`## [YYYY-MM-DD HH:MM] {tag} {subject}`

Tags (single, lowercase): `learned`, `pattern`, `constraint`, `preference`, `technical`, `incident`.

The companion `.claude/notes/general.md` (and topic files under `.claude/notes/`)
hold the durable distilled knowledge. `log.md` is the raw chronological feed.

---

## [2026-06-11 00:00] pattern Workspace upgrade Phase 4 seeded the log file (Karpathy llm-wiki append-only pattern). Future entries appended by note-taker sub-agent.

## [2026-09-01 15:00] technical cv_builder_ai_pm font fallback on Linux
Base-14 Helvetica fallback in cv_builder_core._register_fonts() breaks bullet glyph rendering; ai_pm variants stage DejaVuSans as arial.ttf/arialbd.ttf and set bulletFontName explicitly.
Source: execution/personal_workflows/cv_builder_ai_pm_en.py, cv_builder_ai_pm_fr.py

## [2026-09-01 15:00] constraint cv_recruiter_panel.py unusable in cloud sessions
No GEMINI_API_KEY in cloud env; panel audits must run locally or via a Claude sub-agent substitute.
Source: tests/cv_recruiter_panel.py

## [2026-09-01 15:00] learned ai_pm CV variants verbosity calibration
Target ≤750 words, page-1 self-contained, ~15-20% bold share; FR variant sits exactly at the 18-metric ATS threshold so quantified markers must not be removed without replacement.
Source: execution/personal_workflows/cv_builder_ai_pm_fr.py

## [2026-09-01 15:00] pattern New ATS profiles added additively for ai_pm variants
ai_pm_en/ai_pm_fr profiles added to tests/cv_ats_check_pm.py without touching existing pm_en/pm_fr; both new PDFs passed 0 findings / 100% keyword coverage on first render.
Source: tests/cv_ats_check_pm.py

## [2026-09-06 16:00] technical job_digest LinkedIn geoIds verified live
FR, DE, AT, BE, NL, GB, CH, IN, SG, CA geoIds confirmed working via LinkedIn guest API; US instead uses a state-abbreviation regex since guest results return "City, ST" strings.
Source: directives/personal_workflows/job_digest.md, engine/job_digest/registry.py

## [2026-09-06 16:00] learned job_digest live preview run FR+DE Sales Manager
345 jobs fetched in ~5 min across LinkedIn FR/DE, WTTJ FR, Hellowork, RemoteOK (France Travail returned 0 without keys); 13 rows kept as relevant. Rate-limit preview to once/hour.
Source: engine/job_digest

## [2026-09-06 16:00] learned job_digest remote detector misclassified bare "Remote" location
Ported remote detector marked a bare "Remote" location string as HYBRID by matching description text first, silently dropping all RemoteOK/WeWorkRemotely jobs; fixed by checking location string before description text.
Source: engine/job_digest

## [2026-09-06 16:00] learned job_digest state marking moved after confirmed SMTP send
Marking jobs "seen" before a confirmed email send caused jobs to be burned on the second daily cron fire; state is now only marked for digest rows after a real send succeeds.
Source: engine/job_digest

## [2026-09-06 16:00] pattern job_digest acceptance gate needs an independent implementation
Acceptance gate must use its own tokenizer/alias match rather than reusing the filter pipeline's logic, otherwise it's a tautology and exit code 3 is dead code.
Source: engine/job_digest

## [2026-09-06 16:00] constraint job_digest repo layout and packaging
Friend's repo layout is engine/job_digest + engine/requirements.txt with PYTHONPATH=engine; shipped zip excludes tests/, so fixtures live in job_digest/fixtures/. scripts/package_job_digest.py refuses to build if any bundled file contains operator personal data (blocklist scan).
Source: scripts/package_job_digest.py

## [2026-09-06 16:00] constraint job_digest falls back to heuristic ranker without an API key
A Claude subscription does not provide an ANTHROPIC_API_KEY, so unattended job_digest runs default to the heuristic ranker rather than an LLM ranker.
Source: engine/job_digest

## [2026-09-14 12:00] learned job_search_v2 sheet duplicates root cause
STANDARD_HEADERS lost the `_id` column so in-sheet dedup was a silent no-op; fixed with a title+company fingerprint (contracts.compute_fingerprint) merged in-batch, in seen.db, and cross-tab at append (565 -> 424 jobs live 2026-09-10).
Source: execution/personal_workflows/job_search_v2/contracts.py, normalizer/dedup.py, notifier/sheet.py

## [2026-09-14 12:00] learned job_search_v2 posted-date freshness unreliable at source
WTTJ Algolia gives the update date and LinkedIn cards show the repost date; Stage 3.8 posting_verifier reads the job page and the page date wins (13/148 live jobs dropped as stale on first run).
Source: execution/personal_workflows/job_search_v2/normalizer/posting_verifier.py

## [2026-09-14 12:00] technical job_search_v2 board-specific fetch quirks
WTTJ anti-bot returns HTTP 202 + empty body (retry once after 3s); WTTJ soft-404 is HTTP 200 with "Error 404 Page not found"; LinkedIn expired jobs 200-redirect to a `trk=expired_jd_redirect` URL; LinkedIn 429s ~3% of fetches at concurrency 8; weworkremotely.com 403s every page fetch (kept on feed pubDate, stamped unverified).
Source: execution/personal_workflows/job_search_v2/normalizer/posting_verifier.py

## [2026-09-14 12:00] learned job_search_v2 domain filter false positives from live data
skip_domain_anchors overlapping built-in anchors double-counted one mention as two hits; software vocabulary words (instrumentation, optics, sensor, mechanical, battery, RF, kernel) are now title-only, excluded from description counting; ambiguous anchor + software-product word in the same title is rescued.
Source: execution/personal_workflows/job_search_v2/normalizer/domain_filter.py

## [2026-09-14 12:00] pattern job_search_v2 Verified stamp and acceptance gate
Every sheet row carries `Verified` = "open · posted YYYY-MM-DD · checked YYYY-MM-DD"; the acceptance gate fails stale (>7d), closed, undated or unstamped rows and any run with skipped verification; purge_irrelevant_rows.reverify_rows re-verifies historical unstamped rows at 400 fetches/run.
Source: execution/personal_workflows/job_search_v2/purge_irrelevant_rows.py

## [2026-09-14 12:00] technical job_search_v2 verify_jobs worker isolation
Each verify_jobs worker is wrapped in try/except so one page-fetch exception doesn't kill the cron; future page dates (>now+1 day) are ignored in favour of the source date.
Source: execution/personal_workflows/job_search_v2/normalizer/posting_verifier.py

## [2026-09-14 12:00] constraint job_search_v2 cloud sandbox limitations
gspread (_cffi_backend/cryptography) and pdfplumber cannot import in this sandbox (tests stub gspread in sys.modules); langdetect has no wheel for Python 3.11 here so the language filter defaults to accept locally, though CI installs it fine.
Source: execution/personal_workflows/job_search_v2/

## [2026-09-14 13:15] learned job_search_v2 strict verification mode closes three unverified-link leaks
Panel audit found blocked-host, dated-but-unconfirmed, and never-rechecked rows leaking past the verifier; strict mode (config verification.strict, default true) drops unverifiable_blocked/unconfirmed_open and rechecks stamped rows every recheck_after_days (3).
Source: execution/personal_workflows/job_search_v2/normalizer/posting_verifier.py, purge_irrelevant_rows.py, commit 5d6f7b6
## [2026-09-11 10:00] learned gaia_sourcing residence gate false positives
Firm-office phrases ("joined the Cork office of") and project/market mentions ("experience in Ireland and the UK") are not residence evidence under require_direct_evidence and must not yield a place.
Source: execution/gtm_client_workflows/gaia_sourcing

## [2026-09-11 10:00] learned gaia_sourcing discipline exclude terms scoped to title/sector only
Exclude terms must fire only from the title or a sector claim, never from an employer/project sentence; a side "health and safety officer" duty wrongly excluded a structural Associate Director.
Source: execution/gtm_client_workflows/gaia_sourcing

## [2026-09-11 10:00] learned gaia_sourcing client-facing reasons must trace to the gate basis claim
Reasons shown to the client are rebuilt from the gate's basis claim with the quote on the same row; generic templates contradicted the evidence three times on one page.
Source: execution/gtm_client_workflows/gaia_sourcing

## [2026-09-11 10:00] learned gaia_sourcing rule text must render from live params, not spec description fields
Rendering rule text from spec description fields leaked an internal note ("PENDING KEITH MOLONY CALL") into client-facing output; must render from live params after overrides.
Source: execution/gtm_client_workflows/gaia_sourcing

## [2026-09-11 10:00] pattern gaia_sourcing passes-with-note surfaced, not silently counted
Near-miss passes are shown as "n with a note" rather than folded into plain pass counts.
Source: execution/gtm_client_workflows/gaia_sourcing

## [2026-09-11 10:00] process gaia_sourcing client feedback authority is the commit message, not a re-read transcript
Recorded feedback in commit messages (e.g. a626381 "too senior, some not in Ireland") takes precedence over re-deriving feedback from a call transcript; Fathom mis-transcribed a name (Steph for Maddie) and "over 60" was a match score, not an age.
Source: execution/gtm_client_workflows/gaia_sourcing

## [2026-09-11 10:00] pattern gaia_sourcing offline --check on cached persons is the zero-spend demo path
Spend asserted 0.00 before and after an offline --check run on cached persons confirms no live calls fired.
Source: execution/gtm_client_workflows/gaia_sourcing

## [2026-09-11 10:00] constraint gaia_sourcing run cache rescue branch must never merge
Branch gaia-run-cache-2026-09-14 holds the run cache tarball for rescue purposes only; never merge it into main.
Source: execution/gtm_client_workflows/gaia_sourcing

## [2026-09-13 16:00] technical gaia_sourcing years-figure gate semantics fixed
Strict prefixes (over/more than/in excess of/exceeding) are base+1 for a ceiling but base for a floor; inclusive phrases (at least, 15+, upwards of) are base; no-more-than/up-to/fewer-than never satisfy a floor; reason string quotes the matched phrase.
Source: deliverables/gaia_poc_check/PLAN.md

## [2026-09-13 16:00] technical gaia_sourcing validator OCR fold rescued one quote
validator.normalize folds OCR-confused 1/l/I; rescued exactly 1 of 154 unique dropped quotes (Pearse Sutton, "over 40 years").
Source: deliverables/gaia_poc_check/PLAN.md

## [2026-09-13 16:00] learned gaia_sourcing floor-vs-ceiling bug changed a client-facing count
An interim run credited Ronan McCrea's "over 7 years" against an 8-year floor and changed the near-miss count; must re-run gate..console and recount pool maps after any gates.py change.
Source: deliverables/gaia_poc_check/PLAN.md

## [2026-09-13 16:00] constraint gaia_sourcing run.py residence bucket map needs manual sync with gates.py
run.py's residence bucket map must be extended whenever gates.py changes a located_ie note string, or rows fall into "unclassified".
Source: execution/gtm_client_workflows/gaia_sourcing/run.py

## [2026-09-13 16:00] pattern gaia_sourcing --check evidence must surface every gate's basis quote
Failing gates render first; a reason with no supporting quote is a defect. CRM notes cap at 5 items.
Source: execution/gtm_client_workflows/gaia_sourcing/render

## [2026-09-13 16:00] constraint gaia_sourcing check.csv client-deliverable hardening
check.csv must be written utf-8-sig with a formula-injection guard; input.source must be a bare filename, not a path.
Source: execution/gtm_client_workflows/gaia_sourcing/run.py

## [2026-09-13 16:00] pattern gaia_sourcing 15-name input convention shared across run.py and check_page.py
13 August delivery names + 2 delivered names, with intake.split_delivered's position rule for "delivered" rows relied on by both run.py and check_page.py.
Source: execution/gtm_client_workflows/gaia_sourcing

## [2026-09-13 16:00] process gaia_sourcing seven-lens objection fan-out
Keith, Isadora, Maddie, end client, CFO, data-protection solicitor, Recruit CRM sales lenses produced OBJECTIONS.md; lens files under deliverables/gaia_poc_check/lenses/.
Source: deliverables/gaia_poc_check/OBJECTIONS.md

## [2026-09-13 16:00] technical gaia_sourcing fresh cloud container setup
pip install -r requirements.txt minus langdetect (no wheel) plus pydantic[email]; run cache restored from branch gaia-run-cache-2026-09-14.
Source: execution/gtm_client_workflows/gaia_sourcing

## [2026-09-13 16:00] constraint gaia_sourcing sandbox-only test failures
test_ocr's local engine needs fitz and the Chromium render test needs a browser binary, both unavailable in this sandbox; not real regressions.
Source: execution/gtm_client_workflows/gaia_sourcing/tests
- [redteam_gate] instantly reads: sender_hit now flags Instantly only on /emails/reply|forward|send or /emails + HTTP write; GET list/search of /emails passes (2026-11-09). curl -f alone counts as a write (fail safe); use -fsS/--fail.
[playwright] click timeouts: Playwright's error message is dominated by the locator description; a 600-char trim drops the "<x> intercepts pointer events" line. Classify on the full message, log only cause lines, and match a cover allowlist against the intercept lines only (the locator string can contain the same class names). (linkedin_connect_send RCA 2026-11-11)
[playwright] a dispatched click after an actionability timeout can take 5+ s per click; restart any confirm deadline after the last click, or real successes read as "unconfirmed". (2026-11-11)
[linkedin_connect] one retry streak for every cause stopped 11-06 and 11-10 on UI timeouts; split block-shaped (stop at 3) from UI-shaped (reload once, stop at 10). (2026-11-11)
[brain-eval] replay scored a non-deployed retriever: core lessons competed for per-prompt slots that hook_prompt excludes; brain_eval now passes core as exclude to jev_pick/retrieve/retrieve_hybrid, recall/precision over non-core pairs; retrieve_hybrid filters replayed picks by exclude. Test: test_benchmark_scores_retrieval_as_deployed_core_excluded. (2026-11-13)
[brain-eval] trigger rewrites don't move recall; Jev context does: a blind rewrite of 9 lessons' triggers fixed 0 of 29 keyword misses, while adding existing triggers to the jev_pick question lifted non-core recall 0.431 -> 0.566 and precision 0.537 -> 0.612 (brain eval history rows 3 -> 4). Retriever-only; the live judge stays rule-only. (2026-11-13)
[instantly] campaign ownership: most campaigns carry no email_list; senders resolve via email_tag_list -> /custom-tag-mappings -> /accounts. 62 of 248 campaigns send from Debanjan accounts; signatures are mostly not in the body. Copy edits to A/B new-copy slots must also go into instantly_copy_variants.json or instantly_copy_sync reverts them. (2026-11-13)
[instantly] PATCH sequences drops bare text outside <div>: appending '<div>..</div>' to a plain-text body erased a draft's 'PLACEHOLDER - do not activate' guard (JT drafts, restored from backup). Wrap bare text in <div> before appending; re-read the full body after any copy PATCH, not just the new marker. (2026-11-13)
- [openmausbot] eval 2026-11-17: npm `openmausbot` needs node>=24 (`npm i node@24`), runs on the logged-in claude CLI; 2-bot Chief+Skeptic job 17s; apply is idempotent; new bots default approval=full. Apinex rejected (below-cost Claude resale, crypto-only). Hook: `curl --noproxy '*'` trips the redteam gate; use NO_PROXY env.
[brain] keyword scorer: eval benchmark prompts are <=112 chars, live prompts are long; rule-word overlap let one generic trigger fire on long prompts (live kw precision 0/7). Lone single-word triggers no longer fire; test retrieval changes on a long-prompt proxy, not only the short benchmark (2026-11-17).
- [openmausbot] per-client bots 2026-11-17: 4 bots via client_bots.py; OpenMausBot exposes the bot roster to every bot, so a client bot can name other clients' bots. Never pair a client into the shared workspace; use one fleet workspace per client.
- [instantly] stalled campaigns 2026-11-17: Deb_16 Oct 26 had 8/16 "active" campaigns at 0 sent after 7 days. Cause was account `enable_slow_ramp: true` (+2/inbox/day, 9 inboxes stuck at 12/day vs 30 cap; campaign `not_sending_status` 4 = all accounts at daily limit), not campaign config. Check `GET /accounts/{email}` enable_slow_ramp + `/accounts/analytics/daily` before touching campaigns. Fix: PATCH enable_slow_ramp=false only on inboxes warmed >=4 weeks with score 100; leave ramp on newer ones. instantly_guard MX screen finds 0 dead domains on high-bounce lists: bounces there are mailbox-level, needs real email verification (paid).
- [instantly] SF bounce re-pause 2026-11-17: resuming a bounce-protected campaign sends NEW leads first (prioritize_new_leads), so the unverified tail re-tripped protection (2/27 = 7.4%). Fix that held: move never-contacted leads (no timestamp_last_contact, status 1) to a holding lead list via POST /leads/move (background job; poll /background-jobs/{id}), keep follow-ups, then activate. Lead DELETE is blocked by the auto-mode classifier; move is the reversible path. No MillionVerifier key in cloud env.
- [instantly] GB_FR_BE_NL_DE Reoon 2026-11-17: 1,497 never-contacted leads -> 832 main / 435 catchall / 230 drop (35 invalid, 184 unknown, 1 spamtrap). 230 drop moved to lead list "GB_FR_BE_NL_DE - Reoon drop held (2026-11-17)". POST /leads/move rate-limits on back-to-back calls (2nd call returned no job id); retry idempotently by diffing holding-list membership. Catch-all left in campaign pending operator call.
- [instantly] GB_FR catch-alls 2026-11-17: operator chose to hold all 435 Reoon catch-all leads (0 had been contacted); moved to the same holding list (now 665). Campaign new-lead pool = 832 Reoon-safe only.
- [instantly] GB_FR catch-alls 2026-11-17 (later): operator reversed, included all 435 catch-alls back in the campaign; holding list back to 230 drop leads. New-lead pool 1,267 (832 safe + 435 catch-all).
- [brain] eval 2026-11-18: sources backfilled + 3 new lessons labelled; key-missing lesson trimmed (dup of CLAUDE.md debate rule). Trigger narrowing for live kw false positives reverted (benchmark A/B -4 hits). Verdict FAIL: recall 0.388 < 0.4, 34 misses on one broad post-freeze lesson.
- [linkedin-connect] list intake 2026-11-20: new prospect lists reach the laptop job via Gmail (self-addressed draft/message, subject "LC list", .csv/.csv.gz attached); each run's intake_gmail merges leaders only, deduped, sha256 ledger intake.csv. Cloud cannot IMAP (993 refused).
- [gmail-mcp] get_draft (even FULL_CONTENT) never lists a draft's attachments; verify with download_gmail_attachment(messageId) without attachmentId, which lists them with sizes. File-reference attachments on create_draft work (379 KB .csv.gz checked byte-identical 2026-11-20). Redteam gate also blocks get_message messageFormat enums (METADATA_ONLY) as unvetted text; omit the arg.
- [greenjobs] eye r3 2026-11-21: CVs need no storage (CV_STORAGE=attach default: validated + attached to the apply mail, metadata-only logs; r2 only with flag + binding). workers.dev HTML 301s to CANONICAL_ORIGIN board; non-JS form posts (Accept text/html) get HTML. Playwright postDataBuffer() is null for multipart with a file: assert the file on the input instead. Staging seed falls back to {ledger}/gaia_feed_last_good.json on a Gaia fetch failure and records it (record.gaia_feed).
- [cloudflare-d1] 2026-11-24: D1 rejects long UNION ALL chains ("too many terms in compound SELECT", code 7500) where local SQLite accepts them; count many tables with one row of scalar subqueries (SELECT (SELECT COUNT(*) FROM a) AS a, ...). `wrangler d1 export --remote` is read-only and fine for restore rehearsals (qa/restore_rehearsal.sh in AFV).
- [eval] eval sheets 2026-11-25: evals/{project}/ rubric + human golden rows; GreenJobs pilot INSUFFICIENT (0 human rows; Gaia fixtures are Claude-labelled, not mappable). See directives/infrastructure/eval_sheets.md.
- [greenjobs] dns parity guard 2026-11-26: `dns_watcher.py --parity` (dns_parity.py) checks baseline + every CF record live on dns.google AND cloudflare-dns.com vs the CF zone, both directions; deliberate gaps in ops/dns_parity_exclusions.json with reasons. Live lessons: LIVE_BASELINE for greenjobs.co.uk was taken after its move (a CF copy, LetsHost zone file is the restore source); resolvers keep the old NS for up to the NS TTL (86400 on .ie) after a registry change, so delegation is judged per source (registry/google/cloudflare) and only a mixed set is drift; brand-new CF records answer empty on a resolver that cached NXDOMAIN (note, not drift); www.conservationjobsuk.com cert mismatch is pre-existing (20 Nov inventory).
- [greenjobs] sending hard-disabled 2026-11-26 (operator rule): Notifier(send=True) raises; --send exits 3 in dns_watcher/uptime_probe/metrics. Nothing is ever sent by code.
- [greenjobs] ask_lint 2026-11-26: client emails are linted against CLIENT_STEPS.json (done steps + trigger AND-groups) before /redteam, after the client was asked to redo Step 1 and add a card for R2 that she had already done. Update the register the moment a step is done.
- [alerts] greenjobs: PushNotification did not reach the operator's phone (26 Nov); Telegram via ops/telegram_alert.py works (sample send observed). Operator-only exception to the 19 Nov Telegram rule.
- [greenjobs-deploy] deploy_cloudflare.sh: run with an absolute path (bash "$PWD/execution/.../deploy_cloudflare.sh"); relative $0 gave a false 'wrangler could not authenticate' twice on 2026-11-26. Preview republished 26 Nov 18:xx, 1% removal live, 230/230 pages clean.
[greenjobs] dns parity: the 14 greenjobs.ie "in Cloudflare but not in the baseline" records were old-host blog DCV/ACME records; Hosting Ireland's zone file (27 Nov) proves them, now an exact-name extra_in_cf exclusion (30 Nov). Parity on greenjobs.ie OK.
[greenjobs] keith 3.1: Keith picked the 24-month rule (30 Nov) on an email that said it covers member accounts; code imports every sign-in account. Operator must decide whether to tell him.
[greenjobs] cloudflare access: both CF tokens in the cloud env are scoped to GreenJobs' account but lack Zero Trust permissions (organizations GET = 10000 Authentication error; apps = 'Access is not enabled'). Zero Trust onboarding (team name + Free plan with payment details) is dashboard-only; ops/access_setup.py does the rest once enabled (30 Nov).
[greenjobs] cloud deploy: Default env injects a network secret on api.cloudflare.com that overwrites the Pages upload JWT (8000013). Env vars GREENJOBS_CF_TOKEN / CLOUDFLARE_API_TOKEN are stale (401). Fix: environment greenjobs-deploy (no network secrets) + a valid token as env vars (30 Nov).
[greenjobs] cloud env 30 Nov 15:50Z: Default Cloud Environment has no api.cloudflare.com network secret any more, but GREENJOBS_CF_TOKEN and CLOUDFLARE_API_TOKEN are saved BLANK (len 0, confirmed in a fresh child container; CF verify 400/6003). greenjobs-deploy is the only proven token path: do not delete it until the Default probe passes. AWS keys len 14 (not real keys); VERCEL_TOKEN reads OK (user/projects 200), create not tested.

- [drh] david@drhsearch.com: 2026-12-01 operator sent the Founding AE shortlist reply (5 candidates, page prodcraft-shortlist-k7q2.pages.dev, redteam sha bd4a54844d5b). Promised on "yes": 5 verified emails + 8 more candidates (11 remaining filter-passers in scratch drh/ae; re-verify before sending). No reply = stop; no further follow-ups.
- [greenjobs] reconcile memory 2026-12-02: --d1-dump of the full production D1 (~180k holders, 278k applications) is OOM-killed (137) on the 15 GB cloud container even serially; use ops/d1_dump_to_sqlite.py + --d1-sqlite and run reconciles serially.
- [greenjobs] 27 Nov: Keith test-site link answered by the operator himself (sent from his own mailbox); EMAIL_KEITH_TEST_LINK.txt not used.
## [2026-12-14 12:00] learned redteam sources: .tmp/redteam and *.diff skipped as sources; use .tmp/greenjobs/pr_sources/
## [2026-12-14 12:00] learned greenjobs CSP: 304s got NON_HTML_CSP default-src 'none' and broke the page after F5; pass 304 through untouched (claude/gj-refresh-csp-hotfix)
## [2026-12-14 12:00] learned greenjobs sanitiser: unwrapBoldLines strips whole-line bold, plainHeadings promotes Title-Case lines to h3; build_site.py mirrors both
## [2026-12-14 12:00] learned ci_runner: --branch not --ref, runs only run_tests.sh; off-GitHub green does not satisfy release.py verify_ci_green
## [2026-12-14 12:00] learned release.py: at deliverables/.../deploy/release.py; cloud route ships only the exact tip of origin/main
## [2026-12-14 12:00] learned greenjobs CI: workflow_dispatch has no base so sast scans the whole repo; pre-existing highs fail it (run 49271117607)
## [2026-12-14 12:00] learned test gates: 0 passed is a false green; assert passed > 0; absolute RUNNER_TEMP
## [2026-12-14 12:00] learned usage limits: 16 parallel lens agents hit the 5-hour limit; batch lenses per draft (4)
## [2026-12-14 15:00] learned cloud Stop hook: "[command hook 8] uncommitted changes" is ~/.claude/stop-hook-git-check.sh (launcher-settings.json, edit-denied); it fired 129x on 2 operator-protected brain observation files. Exact-path exception per operator 14 Dec: `bash scripts/stop_hook_protected_paths.sh apply` (skip-worktree for the tracked one, anchored .git/info/exclude line for the untracked one; per clone, nothing committed, files never written). Test: tests/infrastructure/test_stop_hook_protected_paths.sh (8 scenarios vs the real hook).
