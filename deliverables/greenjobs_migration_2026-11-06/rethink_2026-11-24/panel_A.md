# Panel A, 24 Nov 2026 (internal)

Lenses: Karpathy (measured vs assumed), Anthropic rigor (assumptions, contradictions, scope), Sutskever (failure chains to 6 Dec).
Paths relative to `deliverables/greenjobs_migration_2026-11-06/` (D). P = `rethink_2026-11-24/PLAN_CONTINUITY.md`;
WA = `rethink_2026-11-24/WORKAROUNDS_unmovable_data.md`; K = `outbound_2026-11-24b/EMAIL_KEITH_STRATEGIES.txt`;
W = `execution/gtm_client_workflows/greenjobs_redesign/`; WT = `W/platform_worker/wrangler.toml`; ENV = `W/deploy/ENVIRONMENTS.md`.

## Lens 1. Karpathy: measured vs assumed

1. **BLOCKER. The Resend plan, the caps and the "sign-in mail reserved" fallback all rest on one guess, and that fallback cannot work on Pro.**
   Evidence: alert count = 3 alerts / 7 fixture members x 177,778 (ENV:229-235). Production caps are sized to that guess (WT:336 `MAIL_DAILY_CAP` 106350, WT:348 `LIST_MAIL_DAILY_CAP` 95239). The switch-week sign-in links alone are estimated at ~62,000 (ENV:241), and Pro is 50,000 a month (ENV:247). P:69 and P:98 offer "Pro with alert digests capped, sign-in and application mail reserved" as the fallback. But on Pro the reserved mail by itself is over quota in week 1, before any alert goes out. If Pro stops sending at its quota (check this on Resend's pricing page), sign-in links stop and account holders are locked out.
   Fix:
   1. Measure the count now, not on Sat 28. Diana and Rashieda already run Download Reports (REVIEW_2026-11-16_keith_answers.md:19, "Exports: Diana and Rashieda, in the admin", Firm), and Diana produced the header rows (SOURCE_diana:3). Ask for the **row counts only** (no data, so no PII and no DPA question) of Jobs By Email (undated, one download per site), Recruiters, and one recent quarter of Members registration.
   2. Add an option the plan does not cover: send transactional mail (Resend Pro) and bulk alerts through separate providers. A per-email bulk sender such as Amazon SES costs a fraction of Scale 2.5M (verify current pricing). Present it to the operator as a payment option.
   3. Size the default production caps to Pro now, with a hard transactional reservation. Keep `ALERTS_ENABLED` off until the plan is decided.
2. **MAJOR. "3-10 h, ~880 downloads" is arithmetic, not a measurement, and the undated report cannot be split into batches.**
   Evidence: P:33 is "derived", with pace 3 s (W/strategies_export_bot.py:1201) and timeout 180 s (W/strategies_export_config.json:6). `alerts` is `dated:false` (config:51), so Jobs By Email has to come down in one request, and Strategies warns that large downloads time out (SOURCE_strategies:14). Nobody has timed one admin download.
   Fix: on the first admin sign-in, time one window of each report and the full Jobs By Email per site. Derive the Wed-night budget from those timings. If Jobs By Email times out, the fallback is the search field (SOURCE_strategies:14, e.g. split by keyword or region), and it has to be planned before Wed 2.
3. **MAJOR. The meaning of the date filter is assumed. The deltas depend on it.**
   Evidence: P:76 "profiles (delta since 27 Nov)" and P:77 "current + previous quarter of jobs". Both assume the date field catches edits. SOURCE_strategies:14 says only "search and date fields". If the date is the creation date:
   1. A job created before the window but closed or edited after 27 Nov keeps its stale state.
   2. A profile edited after the baseline is missed.
   Fix: in the discover step, record which date each report filters on. If it is the creation date, re-pull profiles and jobs in full on Wed night (profiles in quiet hours: config:48). Make the public-board diff two-way: live on D1 but gone from the old board means close it on D1.
4. **MAJOR. "Admin-UI totals" are assumed to exist.**
   Evidence: go/no-go item 5 needs "totals equal the admin-UI totals" (P:176). The admin has never been seen (config:2). The `admin_totals` source is `full_export_row_counts` (config:42-43), which will never arrive. If the page shows no totals, item 5 cannot be passed, and P:186 then sends the date to an operator ruling.
   Fix: write the fallback now. Sum of window rows plus an overlap check (re-pull 2 windows and compare hashes), plus a count of the public live board. Score item 5 against that fallback if no total is shown.
5. **MAJOR. Recruiter email coverage, the HasCV count and CV sizes are unknown, yet R4 is rated "H" and release-blocking, and the CV upload is "rehearsed at measured rate" (P:99).**
   Evidence: P:30, P:96. The CV count and size are only asked as an "addition" (P:117), and K omits them (P:206).
   Fix: the Recruiters report has only about 2,034 rows (REVIEW:24) and can be counted today through Diana: rows with a blank, invalid or role-mailbox `email`. HasCV comes from the same registration sample. Put the CV count and size question into K before it is sent.
6. **MINOR. Fact 14 uses Keith's member figures (REVIEW:24). The plan treats them as ground truth for capacity.**
   Fix: replace them with the measured registration totals on the first count. Until then, label every figure derived from them "estimate".

VERDICT: AMEND. The biggest cost decision and the lockout fallback rest on a 7-row fixture, and a 2-minute count by staff who already have access would replace it.

## Lens 2. Anthropic rigor: hidden assumptions, contradictions, scope

1. **BLOCKER (legal). The DPA gate has disappeared.**
   Evidence: DECISION.md:47 ("Strategies exports, after the DPA") and DECISION.md:56 ("The data downloads wait on [the contract and DPA]"). STATUS_2026-11-21.md:109 lists it as Blocked-on-Keith. K:9 has Debanjan running exports of about 178k members' data from Fri 27 Nov. P and WA never mention the DPA status. Processing without a signed Art 28 contract is the breach the earlier decision was written to avoid.
   Fix: add the DPA as a gate on P step 7 (P:65) and to the go/no-go. The operator decides how to get it signed (contract and legal are the operator's call, per the brief). Keep the Fri 27 baseline conditional on it. If it is unsigned, the fallback is that Diana or Rashieda run the downloads into GreenJobs-owned storage, as originally planned (STATUS_2026-11-21.md:89).
2. **MAJOR. Production still has password sign-in on, which contradicts the evidence file, the plan and notice v2.**
   Evidence: WT:361 `PASSWORD_SIGNIN_ENABLED = "1"  # ON at the switch` in `[env.production.vars]`. That makes the production sign-in page say "Sign in with your usual email address (or employer username) and password" (W/platform_worker/src/accounts/routes.js:112-115). P:25 and qa/evidence/signin_link_only_2026-11-24.md:6 say it is off, and NOTICE_CHM_v2:7 says "no passwords".
   Fix: set it to "0" in production, and have check-config refuse "1" while `LEGACY_PASSWORD_SCHEMES` is empty. Correct P fact 8. Re-run the sign-in smoke test.
3. **MAJOR. K lists as "does not move" items that WA routes, and drops the asks WA says must start this week.**
   Evidence:
   1. K:16-21 lists extra recruiter users, saved jobs and form messages as gaps.
   2. WA:150 routes extra users (R8+R6+R7), WA:186 saved jobs (re-save), and WA:201 form messages ("probably yes" via info@).
   3. WA:12 and WA:289-293 say the "keep the data" (Art 28(3)(g)) ask, the suppression list, and "attachments in the CV drop" must go in the next email to Paul. K has none of them. The brief requires "what cannot move" only after workarounds are exhausted.
   Fix:
   1. Split K's list into three groups: "not in the reports, recovered another way" (users, form messages, cover letters if uploads); "not carried, re-done after the switch" (saved jobs); "cannot move" (passwords, historic screening answers unless R3 proves otherwise).
   2. Add one numbered line for the CV-drop ride-along (R9) and one for the CV count and size.
   3. Present "keep until returned" and the suppression list to the operator as options. They are legal asks and the operator's call; do not send them silently.
4. **MAJOR. Alert confirmations contradict the WA legal analysis and the "no bulk mail at switch" rule.**
   Evidence: W/accounts_import.py:15-16 sends 'pending' plus one confirm mail for alert rows without recorded consent. WA:210-212 says a re-consent mail to people without consent is unlawful marketing (Flybe and Honda). P:97 says "no bulk confirm mails at the switch". WA:278 also plans a service notice to **all** account holders "before or at the switch", which is a ~178k bulk send from a fresh domain.
   Fix:
   1. Get an operator ruling on whether an alert confirmation is a service or a marketing message.
   2. Until then, `mail_ok=0` for every imported pending alert.
   3. Stage the service notice after the switch, in bounded batches, on the transactional quota only after the plan is fixed. It is not "at the switch".
5. **MAJOR. Scope creep in WA crowds the 9-day critical path.**
   Evidence: WA:63 (R1 crawler, 1-2 days of build plus an 8-hour run), WA:222 R11, WA:223 R12, WA:252 credit-history rebuild, WA:300 a recruiter R6 notice by Wed 25/Thu 26. None of these appear in P section 5 (P:136-153), so the plan and WA disagree about the workload.
   Fix: before 3 Dec, keep only the zero-build checks: one forwarded application email and one forwarded alert email (WA:287), the opt-out count (WA:235), the `CVAccess` check, and the R1 link-map survey (no crawler). Move the R1 crawler, R11, R12 and the credit rebuild to 7-10 Dec. That works only if the "keep" ask is granted; say so to the operator.
6. **MINOR. Smaller inconsistencies.**
   1. K:24 asks for the Cloudflare account by Mon 30, but P:64 wants Fri 27.
   2. P:61 schedules the Diana guides email for Wed 25 (step 3), while P:126 says "guides already sent". STATUS_2026-11-24:21 says "Tomorrow".
   3. P fact 20 says "CVs ride on the mail only", but WT:359 `ACCOUNT_CV_STORE = "r2"`.
   4. STATUS_2026-11-24 (sent) uses "-" bullets and a signature block, both against the 24 Nov ruling (HANDOFF:15). Note it for the Wed 25 status; no correction email is needed.
   5. K:9 says "sign-in codes come to Debanjan". That the admin uses emailed codes is still a guess (config:2, 27).
   Fix: align K to Fri 27. Fix P:61. Correct fact 20. Change K:9 to "any sign-in codes".

VERDICT: AMEND. Do not send K until the DPA gate and the production password flag are settled.

## Lens 3. Sutskever: most likely failure chains by 6 Dec

1. **BLOCKER. Chain A: quota exhaustion locks people out.**
   Chain: the plan decision slips past Mon 30 (payment, Keith), so the caps stay at Scale size (WT:336,348) on a Pro account. Day 1 alerts and confirmations use up the month's quota, sign-in links stop, recruiters and candidates cannot sign in, and Rashieda is flooded.
   Fix: L1.1 (Pro-sized caps by default, `ALERTS_ENABLED` off until the plan is decided, separate bulk provider as an option) and L2.4.
2. **BLOCKER. Chain B: reputation, then suspension, then lockout.**
   Chain: the first sends from `send.D` go to 2005-era addresses (stale members). A hard-bounce spike follows, Resend throttles or suspends the account, and sign-in links (the same account and domain) die with it. P:97 notes the risk, but its mitigation (ramping) still shares one account.
   Fix: put transactional mail on its own Resend account or domain, separate from alerts and the newsletter, and keep bulk sends off until 7 Dec. Ramp bulk mail starting with members whose `LastLoggedIn` is under 12 months.
3. **MAJOR. Chain C: the login is late, the baseline is late, the counts are late, go/no-go fails.**
   Chain: Keith forwards on Wed 25 ("my guess is it'll be Wed", SOURCE_keith:5). Paul replies in about a day (his 24 Nov reply took one). The login is created around Fri 27 to Mon 30. Then discover, config fix and `verified:true` take the same day, a ~10 h baseline runs Mon night, and reconcile lands Tue. Recovery lists reach Rashieda Tue, leaving her one day. Item 4 fails on Wed 2.
   Fix: the staff already have admin access (REVIEW:19). Start F-LOGIN in parallel today instead of on Thu 26 (P:62):
   1. Use the DECISION.md:47 dedicated-login pattern from GreenJobs' own admin, if the admin can add users (a question for Diana).
   2. Or have staff run the baseline download (gated by the DPA, L2.1).
4. **MAJOR. Chain D: the single CV export is lost or unusable.**
   Chain: the developer's availability slips past Wed 2. Or the files arrive unindexed. Or the link expires. There is "only one export" (SOURCE_strategies:25), and CVs uploaded after the cut are never exported. On 6 Dec the data is gone for good.
   Fix:
   1. K should ask for a file count per site before delivery, a sample index on Wed, and "keep the source files until we confirm receipt" (operator's call; ties to WA R4 "keep").
   2. Download and verify the count the same hour.
   3. Members active after the cut get the existing "re-upload on apply" path.
5. **MAJOR. Chain E: no rollback after Sun 6, and the conditional extension is asked too late.**
   Evidence: P:103 and P:119 ask Strategies only if Wed 2 go/no-go fails. That leaves Strategies 3 days to say yes to something they have not been warned about.
   Fix: put a neutral line in K now, asking whether a short extension past 6 Dec would be possible if needed and on what terms. It is the operator's call (payment).
6. **MINOR. Chain F: Rashieda is a single point of failure on Thu morning.**
   Evidence: she posts the freeze jobs, answers access emails and handles the recovery list (P:134, P:105, P:96). Silence counts as "post for them" (P:73).
   Fix: name a second person (Diana) and Debanjan as backup in the console, set up through `STAFF_EMAILS` Mon 30. Ask Rashieda by reply to confirm cover (already in P:134), and add a deadline: Fri 27.

VERDICT: AMEND. Two lockout chains (A, B) have no working fallback as written. Both can be fixed with config changes and one operator payment option.
