# Panel audit: CHM Recruit cross-site login incident (P0/S0), 9 Dec 2026

Read-only audit. No code edited, production not queried, nothing sent. Inputs: `qa/evidence_chm_login_2026-12-09.md`,
the incident brief, and the worker source. Paths below are relative to
`execution/gtm_client_workflows/greenjobs_redesign/` unless stated. Line numbers read on 9 Dec 2026.

## 0. Code facts the panel relies on

| # | Fact | file:line |
|---|---|---|
| F1 | Import links a login only to the employer row of the site whose Recruiters export carried that email (`a['email']`, `s['employer_id']`, one site per run) | `accounts_import.py:1340-1347` |
| F2 | The import test codifies the bug: after importing ie + uk it asserts exactly **1** `employer_accounts` row | `tests/greenjobs_redesign/test_accounts_import.py:96-130` (assert `[8, 9, 2, 3, 1, 1]`) |
| F3 | `EMPLOYER_SCOPE` filters `e.site = ?3`, `status='active'`, unexpired; returns rows only, never a reason | `platform_worker/src/sql_0003.js:84-86` |
| F4 | Account page computes scope; empty -> `posting:false`, the "Post and manage your jobs" line renders as `''` (no else branch) | `platform_worker/src/accounts/routes.js:365-366, 381, 402` |
| F5 | Site comes from the Host header only; a `__Host-` session cookie is per host, so ie and uk are two separate sign-ins | `platform_worker/src/site.js:5-16`, `index.js:236`, `accounts/core.js:9, 148-157` |
| F6 | `/employer/` with empty scope gives "No company to post for" and **advises "Register your company"**; never mentions the other site | `platform_worker/src/routes/employer.js:280-283` |
| F7 | Self-registration creates a new employer row with no `name_norm` duplicate check | `platform_worker/src/accounts/register.js:360-366` |
| F8 | Staff "add colleague" tool refuses an email that already has an account but no link to this employer (409 `email_in_use`), so staff cannot repair a one-sided link with the tool; the CHM fix had to be raw SQL | `platform_worker/src/accounts/admin.js:166-170` |
| F9 | Email recovery disables **all** `employer_accounts` for the old email and re-creates links only from `account_sources` (import rows) | `platform_worker/src/accounts/admin.js:126, 133-134` |
| F10 | Account deletion on one site disables employer links on **both** sites | `platform_worker/src/accounts/routes.js:713` |
| F11 | A suppressed recipient: `deliver()` fails `suppressed`, but `mailAnswer` shows the normal "we emailed you" screen | `platform_worker/src/mail.js:242`, `accounts/register.js:89-93` |
| F12 | Per-recipient cap 3/hour, 6/day; when capped, no token row is written | `accounts/core.js:22-23, 68-79, 92-95` |
| F13 | The monitor's sign-in check counts links issued vs used; it has no employer-scope check | `ops/go_live_monitor.py:352-373` |
| F14 | `ops/acceptance_list.json` (16 items) has **0** employer items: no "employer signs in on each site" acceptance test | `ops/acceptance_list.json` (grep `employer` = 0 hits) |

## 1. RCA verdict

Stated root cause (one-sided import link) is **correct but incomplete**. Five contributing causes:

1. **Data model:** one company = two employer rows (one per site) with no `company_id` joining them. Every per-site key
   (contact email, scope, credits) can diverge. 329 pairs exist; nothing in the schema says they are one customer.
2. **Test codified the defect** (F2): the only cross-site import test asserts 1 employer link. Severity: the fix will turn
   that test red, which is the right outcome.
3. **No acceptance item for employer sign-in on each site** (F14). Staging seed has about 3 accounts vs about 171k on
   production; the 110 one-sided logins (0.06% of accounts) could not appear in staging.
4. **Silent-degradation UI pattern** (F4, F6): an empty scope renders as "candidate", and `/employer/` pushes towards
   registering a duplicate company (F6 + F7). No reason code, no log line, no alert.
5. **Repair tooling gap** (F8): staff cannot fix the case through the audited tool, so each repair is hand SQL against
   production (the 9 Dec fix), and a later email recovery would undo it (F9: the uk link has no `account_sources` row).

Not proven: signed-in click-through for the client; cause of the 10:53Z missing email (see 4.9).

## 2. Round 1: 11-lens panel (Claim -> Objection -> Resolution)

1. **Karpathy (measurement).** Claim: guardrail 2 measures the incident. Objection: it counts symptoms after the
   client is already stuck; 110 at-risk logins are known today, so the leading indicator is "one-sided pairs > 0",
   not "empty-scope sign-ins". Resolution: monitor two numbers: one-sided linked logins (target 0, today 110) and
   empty-scope sign-ins by former employers (target 0/day).
2. **Cherny (tooling).** Claim: hand-written D1 upserts plus guardrail 5 (pin prod). Objection: each raw-SQL repair
   is ~0.5 h and a 1-5% risk of a wrong-target write; F8 forces raw SQL. Resolution: extend `addColleague`
   (admin.js:144) with a `link_existing` mode (existing active account, audited, dry run default), then use it for all
   repairs; keep the prod-pin assert.
3. **Dario Amodei (legal).** Claim: auto-mirror links across sites fixes all 58 companies. Objection: the two rows
   have different contact emails; auto-linking a person to the other site's employer gives them credits (22 here),
   applicant CVs and candidate search for that entity. If even 1 of 58 pairs is two different legal entities with
   the same normalised name, that is a personal-data disclosure under GDPR (Art. 5/32 exposure; ICO/DPC risk). Resolution:
   mirror only on 3 matching keys (name_norm + phone + email domain), everything else goes to the client decision list
   (guardrail 3), which keeps it.
4. **Anthropic research (rigor).** Claim: "only CHM hit it". Objection: the evidence is session rows; a client who
   saw the candidate page and gave up without escalating leaves the same trace as a candidate. Count is a floor. Also,
   name_norm pairing misses renamed companies (unknown false-negative rate). Resolution: re-count with email-domain
   pairing as a second key and report both; state "at least 1".
5. **Hormozi (offer/buyer seat).** Claim: guardrail 1 message fixes UX. Objection: an employer paying for 22 credits
   sees "you are linked on the other site" and still cannot post; time-to-post stays > 1 day (email + staff round
   trip). Resolution: message plus a one-click "Ask GreenJobs to link this site" that files a staff ticket (internal
   queue, no automatic link), SLA 4 working hours.
6. **Saraev (automation line).** Claim: daily review list goes to the client. Objection: 58 rows to a partner with no
   action column = days of delay. Resolution: list carries a proposed action per row (link / leave / ask), defaulting to
   "link" only for 3-key matches; client answers by exception.
7. **Daniela Amodei (trust).** Claim: fix done, tell the client. Objection: the fix is unproven signed-in (evidence
   11) and 1 of 3 mails vanished; claiming "fixed" with ~10-20% residual failure risk repeats the incident.
   Resolution: tell the client "linked; please confirm by signing in at greenjobs.co.uk/uk/account/", staff watch the
   session row, then close.
8. **Sutskever (failure modes).** Claim: guardrails cover the class. Objection: F6, F9, F10, F11 are the same class
   (silent loss of employer access) and are not covered. Resolution: section 4 list; F9 is the one that can silently
   re-break CHM.
9. **Murati (phone).** Claim: banner on the account page. Objection: on a phone the employer line sits above the
   Profile form; a `note` paragraph below the sign-out line is about 1 screen down only if it is placed after
   registrations. Resolution: render the scope message as the first block after the H1 (routes.js:394), same
   `role="status"` pattern as the existing pending note.
10. **Brockman (reliability).** Claim: 10-minute monitor (guardrail 2). Objection: GitHub Actions cron drifts 5-30 min
   and skips under load; one more D1 query per run is fine, but it is the only alert path. Resolution: also write an
   `audit_log` row in the worker at the moment an empty-scope former-employer renders (zero-latency signal, the monitor
   reads it), so a missed cron loses nothing.
11. **Hassabis (system).** Claim: 5 separate guardrails. Objection: they patch symptoms of a missing `company` link
   between the two rows. Resolution: add `employers.company_key` (or a `company_links` table) filled by the 3-key match
   and the client list; scope, monitor and messages all read that one fact.

Panel verdict: **FIX FIRST** on guardrails 1, 2, 4; guardrail 3 KEEP with action column; guardrail 5 KEEP.

## 3. Round 2: senior room ("each resolution is bullshit")

1. **company_key (Hassabis).** Objection: schema migration on a 171k-account live DB, ~6-10 h with tests, for 58
   companies; risk of migration error ~2-5%. Fix: no new column now. Use a read-only SQL view `employer_pairs` (name_norm +
   phone/domain) for monitor, message and import test; promote to a column only if pairs keep changing. 1 h.
2. **Account-page message (guardrail 1).** Objection: the "shares an email domain with an employer on this site"
   branch fires for gmail/outlook/hotmail domains: with 171k accounts, thousands of candidates would see an employer
   hint (false-positive rate on free-mail domains near 100%), and it leaks that a company account exists for a domain
   (enumeration). Fix: show only branch (a) "this login has an active employer link on the other site" (no leak: it is
   the user's own data), name the site and give the link; drop the domain branch from the client-visible page, use it
   only in the staff monitor with a free-mail blocklist.
3. **Monitor (guardrail 2).** Objection: "empty scope on sign-in" fires on every candidate (about 99% of sign-ins) unless
   filtered. Fix: alert only where the account has any `employer_accounts` row (any site, any status) or an
   `account_sources kind='employer'` row and scope on the session site is empty; dedupe per account per day. Expected
   volume after the fix: 0-3/day.
4. **Worker audit row (Brockman).** Objection: an audit write on every account-page render adds a D1 write per view.
   Fix: write only in the empty-scope-but-employer-elsewhere branch (a handful per day), `INSERT ... ON CONFLICT DO
   NOTHING` keyed `scope-miss:<account>:<site>:<day>`; wrapped in try/catch (advice path, fail open, guardrail 6).
5. **Import test (guardrail 4).** Objection: a test that fails on one-sided pairs fails on day 1 (110 rows) and gets
   skipped. Fix: test the import SQL on fixtures (one company, two sites, two contact emails -> both logins linked on
   both sites only when 3 keys match), flip F2's expected count, and add a production `--check` (read-only) that
   reports the count with a ceiling that only goes down (110 today).
6. **Auto-mirror at import.** Objection: Dario's legal point stands; mirror at import silently grants access. Fix:
   import emits the pair list; links only from the client-approved list (reuse `EMPLOYER_ACCOUNT_UPSERT`,
   sql_0003.js:88, audited, idempotent).
7. **Client list (guardrail 3).** Objection: outward text, needs `/redteam`; 58 rows with person emails in a sheet is
   PII in transit. Fix: list by company name + site + count of logins, no addresses; detail in the staff console.
8. **Prod pin (guardrail 5).** Objection: an assert that the DB id equals prod blocks staging runs that legitimately
   need staging. Fix: require `--target prod|staging` with no default, print the DB id and row count of `accounts`
   (171k vs 3 is an unmistakable fingerprint) before any write.
9. **Fix CHM via F9-safe path.** Objection: the 9 Dec uk link (`created_by staff:ops`) has no `account_sources` row, so
   an email recovery (admin.js:133-134) disables it and does not restore it: probability low (<1%/year per account) but
   impact is a repeat of this incident. Fix: recovery re-links from `employer_accounts` rows of the old email that were
   active (not only from `account_sources`).

## 4. Other silent failure modes of the same class

| # | Mode | file:line | Visible to user? | Severity |
|---|---|---|---|---|
| 4.1 | Empty scope renders as candidate page, no reason | `accounts/routes.js:365-366, 402` | No | S0 (this incident) |
| 4.2 | `/employer/` refusal advises "Register your company"; never mentions the other site | `routes/employer.js:280-283` | Wrong advice | S1: leads to 4.3 |
| 4.3 | Self-registration creates a duplicate company row (no name_norm check); pending, 0 credits | `accounts/register.js:360-366` | Says "waiting for approval" | S1: duplicate employer, staff confusion |
| 4.4 | `employer_accounts.expires_at` passed (colleague inherits contract end, admin.js:171-173): employer section disappears, no "access ended" text | `sql_0003.js:85`, `accounts/routes.js:402` | No | S1 |
| 4.5 | `employer_accounts.status='disabled'` (rejection, deletion, recovery): same silent candidate view | `sql_0003.js:85`, `register.js:469`, `admin.js:133`, `routes.js:713` | No | S2 |
| 4.6 | Email recovery drops links not in `account_sources` (staff, colleague, self-registered); CHM uk link at risk | `accounts/admin.js:126, 133-134` | No | S1 |
| 4.7 | Account delete on one site disables employer links on both sites | `accounts/routes.js:713` | Delete text mentions profile/CV only | S2 |
| 4.8 | Imported pending recruiter (`employer_entitlements.pending=1`): account page shows "Post and manage" (held set only covers self-registrations), then /employer/ says waiting | `accounts/routes.js:358, 366` vs `routes/employer.js:60-69` | Inconsistent | S3 |
| 4.9 | Suppressed recipient: no mail, screen says sent | `mail.js:242`, `accounts/register.js:89-93` | No (ops alert only) | S2; candidate cause of the 10:53Z miss only if suppression changed |
| 4.10 | Recipient cap 3/h: 4th request shows throttled text, writes no token row | `accounts/core.js:22, 92-95` | Yes (loud) | Check: if `account_login_tokens` has no 10:53Z row, cap/IP limit is the cause; if a row exists with an `audit_log mail.send`, it is provider/inbox side |
| 4.11 | Staff (Access) on `/employer/` see all; staff email signing in by magic link gets employer scope only (never staff) and a "No company" page | `routes/employer.js:32-33, 75-79` | Confusing for staff tests | S3 (explains the "staff test employer" hit) |
| 4.12 | Account JSON `employer.posting:false` carries no reason code, so no client or test can tell "no link" from "other site" | `accounts/routes.js:381` | No | S2 (blocks testing) |
| 4.13 | Staff repair tool cannot link an existing account (409) | `accounts/admin.js:166-170` | Staff only | S1 (forces raw SQL) |

## 5. Ranked final action list

| Rank | What | Where | Effort h | Risk reduced % | Client-visible? |
|---|---|---|---|---|---|
| 1 | Confirm CHM click-through with the client signed in on greenjobs.co.uk; check `account_login_tokens` + `audit_log mail.send` for 10:53Z | ops, read-only D1 | 0.5 | 15 (residual of this incident) | Message to client: operator OK + /redteam |
| 2 | Account page: when scope on this site is empty but the login has an active link on the other site, show "Your company account is on greenjobs.{ie,co.uk}: sign in there" with link; add `employer.reason` to the JSON | `accounts/routes.js:365-402` | 2 | 60 (turns S0 silent into self-serve) | Yes: operator OK |
| 3 | `/employer/` refusal: same other-site branch before "Register your company"; suppress the register advice when a same-name employer exists on this site | `routes/employer.js:262-285` | 1.5 | 15 (prevents 4.2/4.3 duplicates) | Yes: operator OK |
| 4 | Worker scope-miss audit row (deduped per account/site/day, try/catch) + monitor check reading it, Telegram alert | `accounts/routes.js:365`, `ops/go_live_monitor.py` (new check next to :352) | 3 | 10 (detection < 10 min) | Internal |
| 5 | `addColleague` `link_existing` mode (existing active account, dry run default, audit, ticket) | `accounts/admin.js:144-200` + `tests/.../add_colleague.test.mjs` | 3 | 5 (removes raw-SQL repairs) | Internal (staff console) |
| 6 | Client decision list of 58 companies: company + site + login count + proposed action; links only from approved rows via rank 5 | ops script + `/redteam` | 3 | 8 (closes 110 known exposures) | Outward: operator OK |
| 7 | Import: emit pair list, flip F2 expectation, fixture test for two-site company; read-only prod `--check` with ceiling 110 that only falls | `accounts_import.py:1340-1347`, `tests/greenjobs_redesign/test_accounts_import.py:96-130` | 3 | 5 (stops recurrence at next import) | Internal |
| 8 | Recovery keeps all active employer links of the old email, not only `account_sources` | `accounts/admin.js:133-134` | 1 | 3 (protects the CHM fix) | Internal |
| 9 | Acceptance item: "employer with links on both sites signs in on each site and reaches /employer/"; staging seed gets a two-site employer and an expired-link employer | `ops/acceptance_list.json`, `staging_seed.py` | 2 | 3 | Internal |
| 10 | Expired/disabled employer link: account page says "Your employer access ended on DATE; email X" | `accounts/routes.js:402` | 1.5 | 2 | Yes: operator OK |
| 11 | D1 helper: `--target` required, print DB id + `accounts` count before any write | ops D1 helper | 1 | 2 | Internal |
| 12 | Suppressed sign-in: show "we could not email this address; contact X" (no enumeration: only for a known active account) | `accounts/register.js:89-93` | 1 | 1 | Yes: operator OK |

Totals: about 22.5 h. Ranks 2-4 (6.5 h) remove about 85% of the residual risk of a repeat going unnoticed.

## Continuity (for the plan)
1. Backup B: D1 export before the rank 6 link batch; C: the audit_log rows of each link (replayable reverse).
2. Workaround B: staff link via rank 5 tool; C: audited `EMPLOYER_ACCOUNT_UPSERT` by hand with prod pin.
3. Fallback B: staff post for the client from the Access console; C: client posts from the other-site login.

## Addendum: in-progress worktree (uncommitted, seen at the end of this audit)

Line numbers above are against committed HEAD. During the audit the worktree gained uncommitted changes:
`accounts/routes.js` (+10: hint wired in at about :366-369 and :405), new `accounts/scope_hints.js` (99 lines), new
`tests/greenjobs_redesign/platform/employer_scope_hints.test.mjs`, and large diffs to `accounts_import.py` (+386) and
`ops/go_live_monitor.py` (+144). Only `scope_hints.js` and the routes.js wiring were reviewed.

1. Claim: `other_site` hint fixes the CHM case. Objection: it points to the site where the login HAS scope. Before the
   fix, CHM had scope only on ie, which is AdAccess EXPIRED with 0 credits; the hint would have sent the client to a
   0-credit console where posting still fails (1 of 1 known real case misrouted). Resolution: when the other-site
   employer has 0 job credits or expired access, say "Your employer account on <board> has no active package; email
   <staff>" and log the miss for staff; only say "sign in there" when it can post.
2. Claim: `company_domain` hint is safe because webmail is excluded (`scope_hints.js:27-46`). Objection: it fires for
   every candidate whose work domain matches an employer, including employees of an advertiser looking for a new job:
   they are told "your company already has an employer account, ask your colleague to add you" (perception and
   job-seeker privacy risk; with 171k accounts even 1% corporate-domain matches = about 1.7k people). Resolution: keep
   it out of the client-visible page (Round 2, item 2); use it in the staff monitor only, or show it only on
   `/employer/` refusals (the person is trying to post).
3. Claim: queries are index-backed (`scope_hints.js:9-11`). Objection: `SQL_DOMAIN_ON_SITE` (`scope_hints.js:52-53`)
   applies `substr(lower(trim(contact_email)), ...)` so only `site` is indexable: a scan of one site's employers rows
   (order of 10^4 to 10^5 rows) on every account-page view of a corporate-domain user with no scope. Resolution: drop
   the branch from the page (item 2) or precompute a `contact_domain` column with an index.
4. Keep: the feature flag `EMPLOYER_SCOPE_HINTS_ENABLED` (default off), fail-open try/catch, escaped output, no employer
   names in the text. `routes/employer.js` refusedPage (:280-283) is not yet wired to `employerScopeHintHtml` in the
   worktree, so the "Register your company" misdirection (4.2) is still open.
