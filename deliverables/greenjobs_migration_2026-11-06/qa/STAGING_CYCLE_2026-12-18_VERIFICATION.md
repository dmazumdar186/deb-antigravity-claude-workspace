# GreenJobs staging cycle verification: run 50313859244 (X = 08ee303a) vs run 50099600852 (c7dc2403)

Read-only verification, 18 Dec 2026. No deploy, no data writes, no email, no credentials used. Only public GETs to
staging pages.dev / workers.dev hosts.

Paths below: `NEW = stg_run/a_17236764192/`, `PREV = stg_prev/a_17141202202/` (both under this scratchpad),
`LOG = stg_run/deploy_job.log`, `HTML = stg_run/html/` (pages fetched for this report).

## 1. Headline metric: 63/88 -> 64/88

**How 63/88 was computed.** It is the staging evidence maintenance gate (`deploy/release_count_gate.py`
`run_check_maintenance`, counts built at :1329-1333, printed at :1578): the number of gate cases with status
`PASS` + `COVERED_BY_TEST`, over the 88 `required_cases`. The 9 non-required cases are the 5 `trend`, the 3
`PROTECTED_NOT_VERIFIED` (J1-SIGNIN-006, J2-SIGNIN-001, J3-PROFILE-001) and the 1 `SCHEDULED_POST_DEPLOY`
(J6-SMOKE-001); the 88 required cases are exactly PASS + COVERED_BY_TEST + FAIL (prev 35+28+25, new 36+28+24).
Confirmation of the formula in the record:
PR #92 body, commit b475bcf: "editing it stops that capability vouching and drops 15 COVERED_BY_TEST cases
(63 to 48 of 88)", and the 17 Dec note `qa/evidence_2026-12-17/staging_c7dc2403_verification.md` §3 (on branch
`claude/gj-gonogo-1215-1797357025`): "gate, 97 cases | PASS 35, COVERED_BY_TEST 28, FAIL 25, ...".
(`ops/acceptance_score.py` is a different metric: the weighted acceptance checklist; it is not the source of 63/88.)

| Run | Gate file (`counts`) | PASS | COVERED_BY_TEST | FAIL | PROTECTED_NOT_VERIFIED | SCHEDULED_POST_DEPLOY | trend | Required | Score |
|---|---|---|---|---|---|---|---|---|---|
| 50099600852 (c7dc2403) | `PREV/gate/staging_evidence_maintenance_gate_c7dc24036881.json:42` | 35 | 28 | 25 | 3 | 1 | 5 | 88 | **63/88** |
| 50313859244 (08ee303a) | `NEW/gate/staging_evidence_maintenance_gate_08ee303a528c.json:41` | 36 | 28 | 24 | 3 | 1 | 5 | 88 | **64/88** |

Log line: `LOG:2166` "staging evidence maintenance gate FAIL ['failed']: 97 cases {'COVERED_BY_TEST': 28, 'FAIL': 24,
'PASS': 36, 'PROTECTED_NOT_VERIFIED': 3, 'SCHEDULED_POST_DEPLOY': 1, 'trend': 5} trend {'BLOCKED': 1, 'NOT-BUILT': 4}".
The required_cases list is identical in both runs. Gate verdict FAIL in both (expected; same class `failed`), so the
step ends `exit code 1` (`LOG:2167`) exactly as on 17 Dec.

**Per-case changes (gate status, all 97 cases diffed; evidence status and per-site status diffed too):**

| Case | Old gate (evidence) | New gate (evidence) | Label |
|---|---|---|---|
| J5-NEG-005 | FAIL (BLOCKED ie/uk) | PASS (PASS ie/uk) | improvement |

No other case changed gate status, evidence status, or per-site status. Executed matrix rows diffed per
(case, site, matrix file): the only status change is J5-NEG-005 ie/uk BLOCKED -> PASS. Gate `problems` list: one
removed (the J5-NEG-005 line), zero added. **Regressions: none.** Within the operator's expected 63-65/88.

## 2. Specific cases

### J3-SEARCH-003: still BLOCKED (gate FAIL), unchanged
`NEW/matrix_live_ro.json` rows 120/121 (line 5025 / 5165). 12/12 assertions pass per site (no-match, injection,
sql-like search, API < 500, valid JSON; "typeof window.__gjx = undefined"). The `closed-job` sub-run errors:
- ie: "no closed job id answered 410 among 10 ids tried (seed, then admin list status=closed: HTTP 200, 50 rows, 50 with a public page; page statuses {404: 10})"
- uk: "... among 15 ids tried (... 50 rows, 50 with a public page; page statuses {404: 15})"
Previous run: "among 5 ids tried (... 5 rows)" / "among 10 ids tried (... 5 rows)". PR #91's discovery fix worked
(50 admin rows read, IE now probes ids). Probed closed-job URLs returned 404 (10 IE / 15 UK); cause not established
(404-vs-410 behaviour for those jobs, or the probe URL shape). For context only: freshly closed gj jobs answered 410 in
J1-POST-004 ("closed job not shown publicly (410) | HTTP 410"). Gate reason unchanged
("rendering_sanitisation tests changed ... sanitise.test.mjs").

### J5-NEG-005: BLOCKED -> PASS (both boards)
`NEW/matrix_staging_write.json` rows 160/161 (line 4799 / 4852), 4/4 checks each:
- "header injection in name refused 400" -> "HTTP 400 invalid_input"
- "script / SQL text refused or stored as text (mail dry run)" -> "HTTP 201 received"
- "applicants page shows the stored value escaped, never as markup" -> "HTTP 200, raw markup present: False"
- "clean-up: job closed" (line 4829 / 4882) -> "synthetic job ie:gj:ea9b385a-08c3-478f-a553-27a53178afa2 (neg005-fixture): close HTTP 200; read-back list HTTP 200, status closed" and same for "uk:gj:043a4bf1-1340-458c-aada-fd5d4744b851".
Note (ie): "apply budget spent in this bucket; waited 259 s for the next one".
Previous: "hostile-input read-back needs a live internal-apply job owned by the synthetic matrix employer (employer-a-ie); none on this board".

### Sign-in cases (J1-SIGNIN-*): unchanged
| Case | Evidence (ie/uk) | Gate | Prev gate |
|---|---|---|---|
| 001-005, 008-010 | NOT_AUTOMATED | COVERED_BY_TEST (accounts_signin) | same |
| 006 | NOT_AUTOMATED | PROTECTED_NOT_VERIFIED | same |
| 007 | FAIL: "needs staff Access identity on staging: the sign-out leg of staff sign-out (the anonymous half passed ...)" | FAIL | same |
| 011 | PASS: "2 assertions passed ... partial: not covered: a real staff session reaching its Access TTL" | PASS | same |
| 012 | FAIL: "an Access JWT for a valid non-staff address cannot be minted by automation" | FAIL | same |
| 013 | PASS (ci): "4 check(s) passed" | PASS | same |
Related: J2-SIGNIN-003 PASS, J2-SIGNIN-004 COVERED_BY_TEST, J6-UX-001 PASS ("account button reads exactly 'Email me a sign-in link'"; "/admin/ lands on the Access login page").

**Cross-country token-bearing redirects (patch 0005), probed live now (GET, no follow, dummy token `abc123`):**
| Request | Status | Location | cache-control | referrer-policy |
|---|---|---|---|---|
| ie pages.dev `/uk/account/verify?t=` and `/uk/account/?t=` | 302 | `https://greenjobs-gj-stg-uk.pages.dev/uk/account/` (token dropped) | no-store | no-referrer |
| uk pages.dev `/ie/account/verify?t=` and `/ie/account/?t=` | 302 | `.../ie/account/` (token dropped) | no-store | no-referrer |
| ie workers.dev `/uk/account/verify?t=`, `/uk/account/?t=` | 301 | `https://greenjobs-gj-stg-ie.pages.dev/uk/account/...?t=abc123` (token kept) | **no-store** | **no-referrer** |
| uk workers.dev `/ie/account/verify?t=`, `/ie/account/?t=` | 301 | `https://greenjobs-gj-stg-uk.pages.dev/ie/account/...?t=abc123` | **no-store** | **no-referrer** |
| any host, no token (`/uk/account/`) | 301 | board host | public, max-age=3600 (pages) / 300 (workers) | strict-origin-when-cross-origin |
On 17 Dec (§5 of the c7dc2403 note) the workers.dev token redirects were `public, max-age=300` and kept `?t=`.
Now they are no-store + no-referrer with status and Location unchanged, exactly as PR #92 0005 states. Real-inbox
and real-host (zone route) cross-country sign-in remain unverified (no matrix runner; staff/inbox identity needed).

### A6 typography / accessibility
No matrix case is named A6 and the matrix tooling (`matrix_run.py` / `matrix_signin.py`) has no A6 runner. A6 is an
operator audit item: 8 recorded typography rules (`MASTER_OPEN_ITEMS.md` H22; table in
`qa/evidence_2026-12-17/release_a_scope_trace.md` §3 on branch `claude/gj-gonogo-1215-1797357025`: nav 0.95rem,
buttons 0.98rem, large buttons 1.05/1.08rem, search suggestions 0.95rem, small text on 0.85/0.9/1.0rem, one section
heading size, sub-headings 1.2-1.35rem untouched, light = dark) plus patches 0001-0003. The measuring script is
`qa/evidence_2026-12-18/data/release_a_verify.js` on that branch (Playwright + axe, computed styles). It was NOT run
here (no browser in this sandbox), so the A6 rules are not re-measured on X; §4 is static HTML/CSS only. Matrix cases that touch the rendered UI: J6-UX-001 PASS, J6-UX-002 PASS (no page wider than 390 px on
/, sectors, employers, account, a job page, jobs; "partial: not covered: clipped labels are judged by eye"),
J6-PERF-001 PASS. See §4 for the direct page checks.

## 3. Footer on staging (both boards): PASS

Staging is NOT behind Access for public pages: all GETs answered 200 (404 for the not-found probes). Hosts from
`NEW/matrix_live_ro.json` URLs: `greenjobs-gj-stg-ie.pages.dev`, `greenjobs-gj-stg-uk.pages.dev`.

| Page | Status | Head-office line exact | "© 2008–2026 Gaia Talent Ltd, trading as GreenJobs" | Old "GreenJobs Limited"/"GreenJobs Ltd" |
|---|---|---|---|---|
| ie `/ie/` | 200 | yes | yes (`HTML/ie_ie_.html:184`) | absent |
| ie `/ie/jobs/` | 200 | yes | yes | absent |
| ie `/ie/jobs/11501646/` | 200 | yes | yes | absent |
| uk `/uk/` | 200 | yes | yes (`HTML/uk_uk_.html:197`) | absent |
| uk `/uk/jobs/` | 200 | yes | yes | absent |
| uk `/uk/jobs/11501639/` | 200 | yes | yes | absent |
| 404 (`/ie/no-such-page-xyz/`, `/uk/...`, `/no-such-root-xyz`, both hosts; byte-identical) | 404 | n/a (404 template never had it) | static "© 2008– Gaia Talent Ltd, trading as GreenJobs"; inline script replaces "2008– " with "2008–" + current year | absent |

The 404 behaviour matches PR #93 ("In `404root.html` it reads '© 2008– Gaia Talent Ltd, trading as GreenJobs'; the
inline year script still finds the '2008– ' it replaces"); the baseline 404 read "© 2008– GreenJobs Ltd." (78e6043
`src/templates/404root.html:68`). The year completion on the 404 is JS-only (not rendered in a browser here).

## 4. A6 on populated pages (fetched HTML + deployed `css/styles.css`, identical on both hosts)

| Check | Result |
|---|---|
| lang | `en-IE` on IE pages, `en-GB` on UK pages; `en` on the 404 |
| One h1 per page | yes, all 10 pages |
| Heading order | h2 -> h4 skip on every populated page (footer `<h4>Contact</h4>`, `HTML/ie_ie_.html:181`); job pages also h1 -> h3 skip. Observation only, not classified; not a change introduced by this candidate as far as the A6 patches go (they do not touch headings) |
| img alt | 0 images without `alt` (248/40/20 IE, 250/42/22 UK) |
| Font families | two families by design: Fraunces (display) + Nunito (text) via @font-face, plus Archivo and monospace stacks in a few declarations (recorded as "two font families remain by design" in `acceptance_package.md:109`) |
| Text sizes | tokens `--small:.9rem`, `--tiny:.85rem`, `--body:clamp(1rem,...,1.125rem)`; 57 distinct font-size values in the stylesheet (headings/clamps/exempt items included), so "2-3 sizes" holds only for small/body text per the 13 Dec rules |
| Patch 0001 deployed | `.ta .ta__k{font-size:.85rem;...;min-width:52px}`; `.sect h3{font-size:1rem;overflow-wrap:anywhere}`; `.maplist .is-zero{opacity:.9}` (was .55) |
| Patch 0002 deployed | `js/main.js`: tooltip created with `aria-hidden="true"`, removed on show, restored on hide |
| Patch 0003 deployed | home: `<span class="marq__dup" aria-hidden="true" inert ...>` on both boards |
| Contrast tokens (own computation on the sRGB fallback hex values, NOT the A6 runner's metric; browsers that support oklch render the oklch overrides instead) | --ink #2a2521 on --paper #f6f0e6 13.38:1; --ink-2 6.75:1; --ink-3 5.26:1 (4.82 on --paper-2); --honey-ink 4.59:1 on --paper; --terra-ink 5.66:1. Not a finding |
| Inline font sizes still present | jobs list `<p style="font-size:.78rem">` and `.8rem`, remapped by a CSS override `p.muted[style*="font-size:.8rem"]{font-size:var(--tiny)!important}`; job page `font-size:.9rem` and an h2 clamp |
Not measured here: computed styles in a browser, axe run, search-suggestion open state, dark theme.

## 5. Synthetic jobs created by this run

From `NEW/matrix_*.json` checks (job ids are recorded only for J5-NEG-005):
| Case | Board | Created | Close | Read-back of closed state |
|---|---|---|---|---|
| J5-NEG-005 | ie | `ie:gj:ea9b385a-08c3-478f-a553-27a53178afa2` | HTTP 200 | yes: "read-back list HTTP 200, status closed" |
| J5-NEG-005 | uk | `uk:gj:043a4bf1-1340-458c-aada-fd5d4744b851` | HTTP 200 | yes |
| J1-LIST-001 | ie, uk | "create tagged draft job" HTTP 201 (id not recorded) | "close selected job" 200 | yes: "job reads back closed" 200 |
| J1-POST-001 | one create -> 2 jobs (ie+uk), run twice (ie row, uk row) = 4 jobs | "close ie job"/"close uk job" 200 | **no read-back** |
| J1-POST-002 | ie, uk | 201 | 200 | **no read-back** |
| J1-POST-004 | ie, uk | 201 | 200 | yes: "job reads back closed | HTTP 200 status='closed'"; public 410 |
| J1-POST-005 (hostile) | ie, uk | 201 | 200 | **no read-back** |
| J5-NEG-001 | ie, uk | 201 | 200 | **no read-back** |
| J5-NEG-003 | ie, uk | 201 | 200 | **no read-back** |
| J5-NEG-004 | ie, uk | 201 | 200 | **no read-back** |
| J5-NEG-006 | - | 201 | "close ie job" 200 | **no read-back** |
| J2-JOBS-002, J4-NEG-004 | ie, uk | nothing created ("no staging_write runner yet for this case") | n/a | n/a |
No staff/employer-console posts beyond the above (J1-POST-003, J2-JOBS-001 have no runner).

Independent read-only check (now): the public staging API `GET /api/jobs?view=board&site=..&limit=50&after=..`
paginated in full: IE 161/161 unique, UK 84/84 unique (matches total), **0** live jobs matching
matrix/synthetic/post00x/neg00x/fixture/example.com. All 245 ids are feed ids (IE 88 numeric + 73 `gaia-*`; UK 81
numeric + 3 `gaia-*`); none is a `gj` (employer-posted) id. So no synthetic job is publicly live. The public list
excludes drafts/pending jobs, so it cannot prove every close landed. Jobs whose close was
answered 200 but not read back cannot be individually confirmed (ids not in the evidence; admin read needs credentials).
Not flagged as open, but the evidence gap is real.

## 6. J2-JOBS-002 / J4-NEG-004 `_no_credit_refused` empty-baseline risk

Not exercised in this run. Both cases report "no staging_write runner yet for this case" (`LOG:2090-2091`,
`LOG:2114-2115`); `LOG` contains no "job list before" / "no_job_credits" / "unreadable" line. The initial employer
job-list read (`_job_ids`) therefore never ran, and no cleanup diff happened. The code risk at
`matrix_signin.py` `_no_credit_refused` (finally: `new = sorted(set(jobs1[0] or []) - set(jobs0[0] or []))`, with
jobs0 = None -> empty set, then closes `new[0]`) remains latent for the day these runners are enabled.

## 7. Other findings / unresolved

1. Full smoke 68/68 pass both runs (`smoke.json` status pass, 0 non-pass).
2. Trusted CI: tests pass 3286 fail 0 skip 2 (`LOG:2140`); pre-existing: 17 Dec had tests pass 3275 fail 0 skip 2 (`PREV/trusted_ci_verify.json` counts.tests). journeys 12, pytest 308, sast 4, tenant-isolation 124, vitest 255: identical, 0 fail 0 skip.
3. J6-SMOKE-001 FAIL on both boards (gate SCHEDULED_POST_DEPLOY, unchanged): "robots.txt answers 200 with a Sitemap line | HTTP 200, sitemap line missing".
4. Gate FAIL problems (24) are the same set as 17 Dec minus J5-NEG-005; all causes are pre-existing (staff identity, NOT-BUILT, test-file changes voiding COVERED_BY_TEST).
5. No missing evidence files: 5 matrix files (186 rows each), staging_evidence, gate, trusted_ci, trusted_ci_verify, smoke, ledger (2 lines), deploy_record, summary present.
6. Unresolved: J3-SEARCH-003 probes got 404 (cause not established); 9 synthetic-job cases closed with HTTP 200 but no read-back (see §5); cross-country sign-in through a real inbox and real zone routes not verified; A6 rules not re-measured in a browser/axe on X (release_a_verify.js not run).

## Follow-up 18 Dec (A6, cleanup, redirects, J3)

Read-only. GETs to staging and live pages, plus one SELECT on staging D1. No writes, no deploy. Deployed version
confirmed via `/api/health` on both staging boards: `release 08ee303a528cfc6a73e560f1ba2bcfaf3976ff9e` (15:18Z). The
A6 script records `sha=null` (no `[data-sha]` in pages); X is identified by `/api/health`, not by the script.

### A. A6 re-measured on X with `release_a_verify.js`: patches 0001-0003 VERIFIED deployed; A6 rules not all met (unchanged)
Script: `qa/evidence_2026-12-18/data/release_a_verify.js` (branch `claude/gj-gonogo-1215-1797357025`). Usage:
`node release_a_verify.js [baseIE] [baseUK] > out.json`. It was run unmodified with default bases (staging pages.dev)
at 15:13Z, with Playwright Chromium and axe-core 4.10.2 in `scratchpad/a6/axe/`. The 17 Dec axe version is not
recorded. Output: `scratchpad/a6/ra_08ee.json`. Baseline: `scratchpad/a6/ra_c7dc.json` (c7dc2403, same script).
Coverage: 8 runs (IE/UK x 1440/390 x light/dark), on home (+ typeahead "eco"), jobs (+ #fit, palette), and one job
page (`/ie/jobs/11501648/`, `/uk/jobs/11501574/`). All pages returned 200 with 0 page errors.
The script outputs measurements only. The verdicts below are derived from them.

| Rule / patch | c7dc2403 (17 Dec) | X (now) | Verdict |
|---|---|---|---|
| 0001 typeahead kind label 0.85rem (rule 4/5) | text 0.95, kind **0.7**, sub 0.85 | text 0.95, kind **0.85**, sub 0.85; 7 rows, no clip, ArrowDown active, axe 0 | PASS (fixed) |
| 0001 phone `.sect h3` clipping | 4 clips | 0 | PASS (fixed) |
| 0001 map-list contrast (axe color-contrast) | 4 | 0 | PASS (fixed) |
| 0002 tooltip (axe aria-tooltip-name) | 24 | 0 | PASS (fixed) |
| 0003 marquee (axe aria-hidden-focus) | 16 | 0 | PASS (fixed) |
| axe total, all pages + typeahead/#fit/palette | 44 nodes | **0** | PASS |
| Keyboard: focusable without a focus ring (14 tabs) | 0 | 0 | PASS |
| Horizontal overflow | 0 | 0 | PASS |
| Light = dark (size maps per page) | equal | equal (0 differences) | PASS |
| Rule 1 nav 0.95rem | header nav 0.95; script's broad `nav a` also catches 0.9 links ("About us", "Testimonials") | same | PASS per the 13 Dec scope (`release_a_scope_trace.md` §3), unchanged |
| Rules 2/3 buttons 0.98, large 1.05/1.08 | 0.98, 1.05 (desktop) and 1.08 (phone) present. Script's `button` also catches cookie "Accept"/"Settings" 0.85 and others | same | PASS per scope, unchanged |
| Rule 5 small text 0.85/0.9/1.0 | exempt 0.72 (search labels, kbd hints); below range, outside the rule: 0.625 "Advertisement", 0.62 "Hiring this week"; UK job chart 0.75/0.813 | same | unchanged from c7dc2403. Ad/badge were already open on 18 Dec. The UK job chart text is newly surfaced here (not in the 13 Dec table; rule 7 says chart text is not touched), and is pre-existing |
| Rule 6 one section-heading size | 3.6 plus one home H2 at 2.4 (phone 2.0/1.6); 0.85 h2 eyebrows; job-page H2 2.2 | same | PASS with the known exceptions (home 2.4, job H2 2.2 already open), unchanged |
| Rule 7 sub-headings 1.2-1.35 | 1.2/1.25 present | same | unchanged |

Other differences against 17 Dec: none in nav/button/heading/label/small size sets. The one exception is the
UK job page: the 0.85 cookie-banner buttons show in one theme run on each date and not the other, so this is
run-order flake. Home "clipped" entries are `span.vh` (visually hidden by design). Job-page clips (12 per 8 runs)
are the same as on 17 Dec. **Verdict: the A6 patches are now verified deployed and rendered on X (closes the
NOT VERIFIED gap from the 18 Dec correction for home/jobs/job/typeahead). Ask pages are still not measured. The
typography size sets are identical to c7dc2403, so there are no regressions. The open A6 exceptions stay as recorded.**

### B. Synthetic-job clean-up: 0 open synthetic jobs on staging D1 (VERIFIED)
Ids were not recorded. `matrix_staging_write.json` for J1-POST-001/002/005 and J5-NEG-001/003/004/006 holds
only "close ie/uk job | HTTP 200". `deploy_job.log` holds ids only for smoke (`gj-87fd169a…`, `gj-30fbcdc7…`).
The token in `scratchpad/.cf` is active and reaches exactly one account, `6b0991735e0b…` (GreenJobs). Staging-gj D1
is `greenjobs-staging` `0fdfac64-cd0f-47f0-b59e-9ada16d6ec21` (wrangler `env.staging-gj` and `env.staging-gj-uk`,
release branch). One SELECT was run via `POST /accounts/{id}/d1/database/{id}/query`: open jobs (`status != 'closed'`)
WHERE (`source='console' AND created_at >= '2026-12-18'`) OR employer `contact_email LIKE 'matrix-%@example.com'`
OR title LIKE `%matrix%` / `%cd-staging-%` OR `apply_email`/`created_by LIKE '%@example.com'`.
**Result: 0 rows** (rows_read 73,932, changes 0).
Predicate coverage, from code on the release branch: both job insert paths write `source='console'`
(`routes/admin.js:307` SQL_JOB_UPSERT, `sql_0003.js:94` EMPLOYER_JOB_INSERT). They write `created_at = nowIso()`
(ISO `…Z`, `util.js:39`). So every job the 14:53-15:00Z run created today is in clause 1, whatever its title.
Spot check by public page: J5-NEG-005's `gj-ea9b385a…` (IE) and `gj-043a4bf1…` (UK), and smoke's `gj-87fd169a…` /
`gj-30fbcdc7…`, all answer **410** now. Positive-control query, if the caller wants the denominator (not run:
the brief allowed one SELECT): the same WHERE without the status filter, `GROUP BY status`.

### C. pages.dev token drop on cross-country redirect: BY DESIGN, not a regression
Re-probed now (pages.dev, `t=abc123`): `/uk/account/verify?t=` and `/uk/account/?t=` on the IE host give 302 to
`https://greenjobs-gj-stg-uk.pages.dev/uk/account/` with the token dropped, `no-store`, `no-referrer`. UK -> IE is
the mirror. Token-free requests give 301 `public, max-age=3600`.
Source: commit `2435e0c7f` (17 Dec, "wrong-edition redirect never carries a sign-in token across domains", Worker
`platform_worker/src/index.js` + `wrong_edition_token.test.mjs`). It is an ancestor of c7dc2403, NOT of live
78e6043. It answers 302, no-store, no-referrer with the token dropped, to that edition's account page, on purpose:
a token must never cross domains. The 17 Dec note §5 recorded the identical pages.dev behaviour, so this is
unchanged since 17 Dec.
PR #92 0005 (`65ae8f9f6`) is a different path: same-edition hops (apex twin and workers.dev -> board host). It
keeps `?t=` because the hop stays on the same edition, and makes those redirects `no-store` + `no-referrer`. That
matches what workers.dev shows. A workers.dev cross-path request then lands on the board host's wrong-edition rule
and loses the token there.
Live 78e6043 has neither commit. The redirect comes from the Worker (`2435e0c7f` changes `platform_worker/src/index.js`). Per the 17 Dec note §5,
staging Pages `_routes.json` sends these paths to the Worker. The 302 itself carries no `x-gj-render` header. The only `_headers` on the release branch is the 2026-09-22 site.

### D. J3-SEARCH-003 404 vs 410: UNRESOLVED (application 410 path proven working)
- Worker: `routes/board.js:209-218`. A job slug not among live jobs is looked up with `SELECT title,status FROM
  jobs WHERE id=? AND site=?`, giving 410 when the row exists and is not draft, else 404. Slug->id is `idOfSlug`
  (`board.js:36`, `SLUG_RE` `\d{1,20}` or `(gj|gaia|broadbean|idibu|logicmelon)-[A-Za-z0-9-]{1,64}`). Responses
  200/404/410 are edge-cached (`index.js:193`).
- Controls now (GET): staging IE `gj-87fd169a…` 410 (also with the run's `?mx=cd-staging-50313859244-1` bust, and
  with the runner's UA + dummy CF-Access headers). `gj-30fbcdc7…` 410. J5-NEG-005 jobs IE/UK 410. Unknown gj uuid 404.
  Live `www.greenjobs.ie/ie/jobs/gj-87fd169a…/` gives 404, as expected: that is a staging-only id.
- Runner (`matrix_run.py` on main, `closed_slugs` :232, probe loop :1839-1876): `{www}/{ed}/jobs/{slug}/?mx=<run_id>`
  from `/api/admin/jobs?limit=50&status=closed` (newest `updated_at` first). The probed slugs are not recorded in
  the evidence.
- Contradiction not explained: the smoke-closed `gj-87fd169a`/`gj-30fbcdc7` (closed ≤ 14:45Z) should be among
  IE's newest closed rows when J3 ran at 14:46Z, and they answer 410 now. Yet all 10 IE probes got 404.
  Candidate causes, none proven:
  1. (weak) The admin list order or content differs from what was assumed. `closed_slugs` already filters on site.
  2. (lead) A slug over 64 characters, which SLUG_RE rejects with 404 but `closed_slugs` accepts. Possible for non-gj
     sources.
  3. (weak) A 404 edge-cached for the probe URL. Each run has its own `?mx=` buster.
- Next step, not done: have the runner record the probed URLs, or run a SELECT of the 50 newest closed ids per site
  (id length, source). No fix made.
