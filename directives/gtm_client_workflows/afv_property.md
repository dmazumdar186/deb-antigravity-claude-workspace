# AFV Property Services (long-term client project)

## Purpose (Goal)

ProdCraft is AFV Property Services' long-term head of operations and head of technology. This directive is the standing SOP for every AFV deliverable: the Phase-1 website and six lead-capture pages, then later stages (CRM, lead-source tracking, campaign spend, cost per lead, ~6 months of automated email follow-up, business email setup). AFV is a new UK property business (motivated sellers incl. repossession, wholesaling, rentals, buying/selling, investing, contractor enquiries) covering areas in Suffolk, West London, the West Midlands and Cumbria. Every deliverable is reviewed by AFV's ten-seat virtual executive panel and then by the 11-member board.

## When to invoke

- Any AFV build, copy, page, ad, email, guide, automation or quote work.
- Axel sends new requirements, assets or answers to the client question list.
- Before launch, before any change to a live AFV page, and before any outward message to Axel.

## Inputs

- `deliverables/afv_property_2026-11-24/research/client_facts.md`: the only source of facts about AFV. Anything absent is `[UNKNOWN]` and goes on the client question list.
- `deliverables/afv_property_2026-11-24/research/spec.txt` + `spec_images/`: client spec AFVPS-SPEC-WEB-001-R01 (received 2026-11-24).
- `deliverables/afv_property_2026-11-24/board/EXEC_PANEL.md`: the ten seats and the review protocol.
- `deliverables/afv_property_2026-11-24/board/ADVISORY_MEMO_phase1.md`: testable pre-launch requirements with sources, MUST list, client questions.
- `.claude/memory/panel_roster.md`: the 11-member board (final gate).
- Env vars (names only; values never in code or repo). The full table with where each is set is `deliverables/afv_property_2026-11-24/HANDOFF.md` §"Env and secrets". Missing in cloud: name it in `HANDOFF.md` and take the non-key path.
  - Pages production secrets: `TOKEN_SECRET`, `IP_SALT`, `TURNSTILE_SECRET` (each missing → API 503, no fallback), `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `GMAIL_SMTP_USER`, `GMAIL_SMTP_APP_PASSWORD`.
  - Pages optional vars: `ENQUIRY_RATE_MAX` (default 6 per 10 min per ip_hash, clamped 1..20), `EVENT_WRITES_PER_MIN` (default 20), `RETENTION_DAYS` (default 365, floor 30).
  - Build: `TURNSTILE_SITEKEY` (optional override; local test key), `LISTINGS_FILE` (tests).
  - GitHub Actions repo secrets (`afv_ops.yml`): `AFV_CLOUDFLARE_API_TOKEN` (D1 edit), `AFV_CLOUDFLARE_ACCOUNT_ID`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`; optional env `SITE_URL`, `RETENTION_DAYS`, `D1_DATABASE_ID`.
  - Deploy / local: `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`; tests only `AFV_DEV=1`, `MOCK_EMAIL`, `TELEGRAM_API_BASE`, `CF_API_BASE` (127.0.0.1 mocks only).
  - Media: `OPENROUTER_API_KEY` (imagery first), `HIGGSFIELD_API_KEY` (fallback only, hard cap EUR 10 total media spend).

## Where things live

| What | Where |
|---|---|
| Research, facts, spec | `deliverables/afv_property_2026-11-24/research/` |
| Panel, memo, verdicts | `deliverables/afv_property_2026-11-24/board/` |
| Decision log | `deliverables/afv_property_2026-11-24/DECISION_LOG.md` (append-only: date, decision, owner, reason, source) |
| Runbook, env table, deploy and rollback, client fact list | `deliverables/afv_property_2026-11-24/HANDOFF.md` |
| Site source and build | `deliverables/afv_property_2026-11-24/site/` |
| QA evidence, panel verdicts | `deliverables/afv_property_2026-11-24/qa/` |
| Quote (non-price notes only) | `deliverables/afv_property_2026-11-24/quote/` |
| Quote with prices | Google Drive only. Prices never in this public repo. |
| Live site | `afvpropertyservices.pages.dev` (Cloudflare Pages + D1 `afv-enquiries` + Pages Functions, ProdCraft account only since 2027-01-02); later AFV's own domain. Never github.io. |
| Ops | `.github/workflows/afv_ops.yml` → `site/ops/run.mjs` (GitHub Actions, every 15 min) |
| Enquiry data | Cloudflare D1 only; backups outside the repo. Never commit enquiry rows. |

## Outputs

- Live site and lead pages, each passing the MUST-BEFORE-LAUNCH list in the memo.
- Enquiry alerts to `debanjan@prodcraft.fyi` and Telegram until handover; then to AFV's mailbox(es). **Alert owner until handover: the operator.** The callback SLA and out-of-hours handling are a client fact (HANDOFF client item 4); no timescale is promised on the site until AFV gives one.
- Weekly heartbeat (Telegram, Monday UTC hour 08): counts only, no personal data: visits, form starts, enquiries (step-1 rate), callback requests (callback rate), failed alerts, site status.
- Decision log entries and panel verdicts per release.
- Outward messages to Axel signed "Debanjan, Founder, ProdCraft, debanjan@prodcraft.fyi".

## Output contract (fixed; change only on Axel's or the operator's word)

- Client-facing pages and messages pass `/redteam` before they reach Axel or the public: every name, figure, date, term and quote traced to a source line.
- Human deliverables carry no debug, counts or machine payload; machine state goes to logs/D1.
- Spec §3 behaviour is fixed: enquiry saved before the callback number is asked; immediate email alert on callback request.
- Spec §5 launch tracking is fixed: visits, completed forms, callback requests (queries in `site/ops/kpi.sql`, §KPIs below).
- Contact form category selector offers all 9 categories (buying, selling, rentals, wholesaling, investing, repossession, contractor, estate-agent, professional), even while a regulated page is held.
- Footer shows the trading name "AFV Property Services" with a copyright line. The registered company name and number are **hidden in production** until AFV confirms them (rename from AFV Investment Ltd pending), and listed for the client (HANDOFF client item 1). No placeholder is ever rendered (build gate).
- Every page: `<title>` ≤ 60 characters, meta description ≤ 155 (build gate).

## Steps (panel usage)

1. Run the ten seats in `EXEC_PANEL.md` as parallel sub-agent lenses; each returns PASS/FAIL with quoted evidence in the fixed format.
2. Fix, re-run failed seats only; two rounds maximum, then escalate.
3. When all seats PASS, run the 11-member board as the final gate.
4. Outward text then goes through `/redteam`.
5. Append the decisions and the round verdict to `deliverables/afv_property_2026-11-24/DECISION_LOG.md`.

## Exit Criteria (declarative)

For a Phase-1 launch, all are true:
- Every item in memo section C (MUST-BEFORE-LAUNCH) is ticked with evidence, or its page is held back with the reason logged.
- All ten seats PASS and the board shows no HIGH/MED open item in the latest `DECISION_LOG.md` entry.
- `/redteam` PASS recorded for every outward page and message.
- A test submission on each of the six lead pages creates exactly one D1 row and one alert within 60 s.
- `grep` of the repo finds no ProdCraft price, no secret, no enquiry data.
- Live URL is on Cloudflare Pages and returns the security headers in memo CTO-2.

## Current decisions (full list: `DECISION_LOG.md`)

- **Hide unknown facts**: never a placeholder in production; each unknown goes on the client list (HANDOFF "Pre-launch facts needed from AFV").
- **Noindex until launch**: `site.json` `launch: false` (meta robots, `X-Robots-Tag`, `robots.txt Disallow: /`).
- **Regulated pages held** (`/property-wholesaling`, `/rentals`): reachable by URL, noindex, out of the sitemap and **linked from no page** until `registrations.redress_number` + `hmrc_aml` exist (rentals also `cmp_scheme`). Build gate.
- **Ops via GitHub Actions** (no free Cloudflare cron slot); the `afv-ops` Worker is optional.
- **Alerts to the operator until handover**; no acknowledgement emails to enquirers.
- **Deploy preview-first**: preview → eye review → production; record the rollback target in HANDOFF.

## Scripts (Layer 3) / Tools

The site is self-contained under `deliverables/afv_property_2026-11-24/site/` (client deliverable, handed over as one repo), so its scripts live there, not in `execution/`. Run from `site/` unless noted.

| Script | What it does |
|---|---|
| `build/build.mjs` (`npm run build`) | Static build `content/` → `public/`; content-hashed asset URLs; gates: no placeholders (HTML + PDF), title ≤ 60 / description ≤ 155, no link to a held regulated page, withdrawn files gone + 301, consent version match |
| `build/guides.mjs` (`npm run build:guides`), `build/og.mjs`, `build/pw.mjs` | Guide PDFs and OG image via Playwright (pinned) |
| `functions/api/enquiry.js`, `callback.js`, `event.js`, `health.js`; `lib/common.js`, `lib/limits.js` | Pages Functions: step 1 (Turnstile, dedupe, rate limit, alerts, lazy retention), step 2 callback (atomic email cap), cookieless counters, D1 health |
| `migrations/000*.sql` (`npm run migrate:local` / `migrate:remote`) | D1 schema; re-apply is a no-op |
| `ops/run.mjs` (`npm run ops:dry-run`), `ops/src/index.js` | Ops dispatch: uptime + failed_alerts every run (new rows → Telegram + exit 1), daily retention, weekly KPI heartbeat |
| `ops/kpi.sql` | Named read-only KPI queries (§KPIs) |
| `.github/workflows/afv_ops.yml` (repo root) | Runs `ops/run.mjs` every 15 min; manual run defaults to dry run |
| `../qa/fix_r1_api.mjs`, `../qa/functional.mjs --forms`, `../qa/ops_dispatch_test.mjs` (`npm test`) | API suite (local `wrangler pages dev` x3 + mock), browser suite, ops suite (offline mocks) |
| `../qa/lint.sh` | Hallmark static gate |
| `../qa/restore_rehearsal.sh [--local\|--remote]` | D1 export (read-only) → scratch SQLite → per-table count compare → scratch deleted |
| `../qa/e2e_live_r2.mjs` (`BASE_URL=`) | One real form run on preview/production (writes one row: mark it `test`) |

## KPIs (Phase 1; queries in `site/ops/kpi.sql`)

Definitions: **visits** = `page_view` counts; **form starts** = `form_start` counts (both are floors: the event write guard samples above 20 per minute per event); **step-1 completions** = `enquiries` rows with `status != 'test'`; **callback requests** = `callbacks` rows on non-test enquiries; **step-1 rate** = step-1 completions / visits; **callback rate** = callback requests / step-1 completions; **time to contact** = `contacted_at - created_at` (set by the runbook SQL). Each is reported overall, by page, by source (utm_source, else referrer host) and weekly.

| KPI | Launch target (initial guess, reset after 4-week baseline) | Falsification line |
|---|---|---|
| Step-1 rate per lead page | ≥ 2 % | < 1 % after 500 visits on a lead page → that page's offer or form is failing: revise it |
| Form-start rate (form starts / visits) | ≥ 5 % | < 2 % after 500 visits → the form is not seen or not inviting: move or reframe it |
| Callback rate | ≥ 40 % | < 20 % after 30 step-1 completions → step 2 asks too much or too late: revise step 2 |
| Median time to contact | ≤ 1 working day | > 1 working day over 10 enquiries → alerting or ownership has failed: escalate to the operator |
| Failed alerts | 0 per week | any unresolved `failed_alerts` row older than 1 hour → delivery has failed (fail loud) |

Targets are guesses with no AFV history; after 4 weeks of live traffic, reset each to the measured baseline and record the change in `DECISION_LOG.md`. Counts are reviewed weekly from the heartbeat; per-page and per-source cuts from `kpi.sql`.

## Edge cases

- **Unknown fact** (phone, address, company number, reviews, handles, domain): hidden in production (the element is omitted or reworded; the build fails on a visible placeholder) and listed for the client in HANDOFF. Never invent.
- **Regulated activity not yet confirmed** (sourcing/wholesaling, agency, lettings): hold the page (noindex, out of the sitemap, no internal links; build gate) or limit its copy to what is confirmed; see memo section A and OPS-1/OPS-2. Lettings also needs client money protection (memo MUST 3).
- **Withdrawn file** (e.g. the wholesaling guide): delete it, add a 301 in `build/static/_redirects` and to `WITHDRAWN` in `build.mjs`; an edge-cached copy can outlive the deploy, so verify with `curl -sI` after deploying.
- **Repossession enquiries**: no debt or mortgage advice, no sale-and-rent-back offer without FCA authorisation; always show the free-help box. Alert is treated as priority.
- **Duplicate or retried submissions**: idempotency key per form session; one row, one alert.
- **Alert channel down**: fail over to the other channel and write a `failed_alerts` row; the next 15-minute ops run alerts on Telegram and fails the GitHub run (GitHub's failure email = third channel). A missed alert is a delivery failure (fail loud).
- **Repossession page**: no marketing opt-in checkbox.
- **Spam burst**: Turnstile server-side + honeypot + rate limit; rejected requests write no row.
- **Media spend**: OpenRouter image models first; Higgsfield only as fallback; stop at EUR 10 total and log to the cost ledger.
- **Axel adds requirements mid-build**: record in `client_facts.md` with date and source; re-run affected seats.
- **Handover**: switch alerts to AFV mailboxes, transfer Cloudflare/D1 access per the quote's handover list, export data, record in the decision log.
- **Law changes** (ICO cookie guidance post-DUAA, CMA207 revisions, Renters' Rights Act phases): re-verify memo sources before each launch or major release.

## Changelog

- 2026-11-24: Created with the ten-seat executive panel (`board/EXEC_PANEL.md`) and Phase-1 advisory memo (`board/ADVISORY_MEMO_phase1.md`).
- 2026-11-24 (fix round 3, board r2 P2-P4/P7 + panel r2): real scripts list, env names, current decisions, output contract (hidden facts, 7 categories, SEO bounds), KPIs with targets and falsification lines; decision log moved to `deliverables/afv_property_2026-11-24/DECISION_LOG.md`.

- 2026-12-29: spec R02 (AFVPS-SPEC-WEB-002-R01, About page): ten-section About page driven by `site/content/about.json`, 9 enquiry categories, spec-wording test, one-command test suite.

## About page: how to change it without code (2026-12-29)

Approved wording lives in `site/content/about.json` (also editable in the CMS). `qa/spec_about.mjs` compares the page with Axel's PDF word for word, so change wording only on his word and keep the new document beside the old one in `research/spec/` (not committed).

1. **Founder portrait:** put the genuine photo in `site/assets/img/gen` and write its path in `founder.photo` in `about.json`, folder included (e.g. `gen/axel.webp`); until then the section runs without one. Never a generated or stock face.
2. **Testimonial or case study:** genuine and approved by the person only; add it in `site/content/testimonials.json` (CMS: Testimonials) with its consent date. Nothing invented, no "coming soon" people.
3. **Target market:** add the county to `about.json`; the map lights it up from `england_counties.json`.
4. **Test everything:** `npm test` in `site/` (all suites side by side on throwaway databases, then a clean rebuild). Then `bash ../qa/lint.sh`.
5. **Release:** commit → `npm run deploy:preview` → look at it → `npm run deploy` → record the rollback target in `HANDOFF.md`. One client document = one release; new asks go into the next one.
6. **Launch gate:** the build refuses `launch: true` while `legal_name` is empty.

## Business email: Zoho Mail (client decision, 2026-11-26)

Axel chose **Zoho Mail** for AFV's business email. The operator does not run Zoho, so ProdCraft owns getting this right. Rules (sources: Zoho Mail admin help, checked 2026-11-26: [domain setup](https://www.zoho.com/mail/how-to/setup-my-domain-with-zoho-mail.html), [Cloudflare DNS for Zoho](https://www.zoho.com/mail/help/adminconsole/cloudflare.html), [DKIM](https://www.zoho.com/mail/help/adminconsole/dkim-configuration.html), [DMARC](https://www.zoho.com/mail/help/adminconsole/dmarc-policy.html)):

1. **Exact values come from Axel's Zoho Admin Console, never from memory.** The data centre his account sits in (EU `.eu` or US `.com`) changes the MX hosts and SPF include. Read them from Zoho's domain/email configuration page (Tools & Configurations) and record them here before any DNS change.
2. **Typical shape (verify in step 1):** MX `mx.zoho.<tld>` 10, `mx2.zoho.<tld>` 20, `mx3.zoho.<tld>` 50; SPF `v=spf1 include:zohomail.<tld> -all` (Zoho's documented form for .com; confirm the EU value in the console); DKIM TXT at `<selector>._domainkey` with the key Zoho generates (2048-bit preferred); DMARC TXT at `_dmarc` starting `p=none` with a report address, tightened later.
3. **Exactly one SPF TXT record** on the domain. Multiple SPF records break SPF. If another sender is ever added (e.g. a form-alert mailer), merge its include into the single record.
4. **Remove any previous provider's MX records** (Zoho: leftover MX can lose mail).
5. **Pointing the website at the domain changes only A/CNAME records** (Cloudflare Pages custom domain). It must never edit MX, SPF, DKIM or DMARC. Diff the zone before and after.
6. **Verify after every DNS change:** Zoho's built-in domain/MX/SPF/DKIM checks show green; `dig MX`, `dig TXT` return the expected values; send one test email each way (Zoho ⇄ an external Gmail) and check SPF/DKIM pass in the headers. DNS can take up to 12–24 h to propagate (Zoho).
7. **Until handover**, site alerts still go to debanjan@prodcraft.fyi via ProdCraft's mail path; switching them to an AFV Zoho mailbox is a handover step, not part of the DNS cut-over.
