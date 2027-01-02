# AFV Property Services: decision log

Append-only, newest at the bottom. One row per decision: date, decision, owner, reason, and the source line it was taken from.
Owners: **Operator** = Debanjan (ProdCraft); **Client** = AFV (Axel); **Board** = the 11-lens board / 10-seat panel verdict; **Build** = a ProdCraft worker acting on a board or operator fix list. Round verdicts follow the table.

| # | Date | Decision | Owner | Reason | Source |
|---|------|----------|-------|--------|--------|
| 1 | 2026-11-24 | Site stays **noindex/nofollow everywhere** (`site.json` `launch: false`, `X-Robots-Tag`, `robots.txt Disallow: /`) until AFV is live on its own domain. | Operator | Pre-launch: unknown client facts and unregistered services must not be indexed. | `HANDOFF.md` Fix round 1 (A); `board/BOARD_VERDICT_r2.md` l.5 |
| 2 | 2026-11-24 | **Unknown client facts are hidden, never shown as placeholders**; each goes on the client list. The build fails on a visible `[Placeholder]` or "to be confirmed". | Operator | A placeholder on a live page reads as unfinished or invented; facts come only from `research/client_facts.md`. | `HANDOFF.md` Fix round 1 (B), "Pre-launch facts needed from AFV" |
| 3 | 2026-11-24 | `/property-wholesaling` and `/rentals` are **held** (built, reachable by URL, noindex, out of the sitemap) until the redress and HMRC AML numbers exist. | Operator | Memo MUST 2: regulated activities need registrations first, or the pages are held back. | `HANDOFF.md` Fix round 1 (C); `board/ADVISORY_MEMO_phase1.md` §C |
| 4 | 2026-11-24 | **Alerts go only to the operator** (`ALERT_TO = debanjan@prodcraft.fyi`, Telegram) until handover; then to AFV's mailboxes. | Operator | AFV has no business mailbox yet; one fixed recipient cannot be redirected by env. | `site/lib/common.js:6`; `board/BOARD_VERDICT_r2.md` l.5 |
| 5 | 2026-11-24 | **No acknowledgement emails** to enquirers; the on-screen confirmation says what happens next, with no timescale. | Operator | No business sender domain yet; the callback SLA is a client fact (client item 4). | `HANDOFF.md` Fix round 1 (D); `board/PANEL_REVIEW_site_r2.md` l.5 |
| 6 | 2026-11-24 | Alerts: step 1 Telegram first, email if Telegram fails; **repossession is PRIORITY on both channels**; every channel failure writes a `failed_alerts` row. | Operator | Fail loud on delivery (CLAUDE.md build contract 6); repossession enquirers are the most time-sensitive. | `HANDOFF.md` Fix round 1 (D) |
| 7 | 2026-11-24 | **Ops run on GitHub Actions** (`.github/workflows/afv_ops.yml`, every 15 min), not a Cloudflare cron Worker. | Operator | The Cloudflare account's free cron slots are all used; the Worker stays optional. | `HANDOFF.md` Fix round 2 "Ops via GitHub Actions"; `board/BOARD_VERDICT_r2.md` l.5 |
| 8 | 2026-11-24 | **Deploy preview-first**: preview URL → eye review → production; record a rollback target at each production deploy. | Operator | Lesson: never hand over or ship a build before an independent eye review passes. | `HANDOFF.md` "Deploy & rollback"; `qa/JEEVANA_LESSONS_AUDIT.md` item 5 |
| 9 | 2026-11-24 | Retention **12 months** (`RETENTION_DAYS` 365, floor 30); ip_hash and `rate_log` cleared after 2 days. | Operator (client to confirm) | Data minimisation; AFV must agree the period (client item 10). | `HANDOFF.md` Fix round 1 (G), client item 10 |
| 10 | 2026-11-24 | Cookieless measurement only (first-party D1 counters + Cloudflare Web Analytics); **no GA4, no ad pixels, no consent banner**. | Operator | PECR: no non-essential cookies before opt-in (memo MUST 12); the quote's GA4 line is open with the client. | `HANDOFF.md` Architecture "Analytics actually shipped" |
| 11 | 2026-11-24 | Production deploy `90d0a3ae` @ `0734e8d` is the **last-good production deployment**; rollback target `86fe767d` @ `2a17c00`. | Operator | Preview E2E r2 passed and the prod Turnstile rejection was verified. | commit `0734e8d`; `HANDOFF.md` "Deploy & rollback" |
| 12 | 2026-11-24 | **Held means unlinked**: no public page links to a held regulated page (footer, home tiles, area lists); the contact form keeps all 7 categories; build gate enforces it. | Board → Build | Panel r2 N4: noindex alone does not hold back an offer. The contact selector is a spec requirement (7 categories). | `board/PANEL_REVIEW_site_r2.md` N4, fix 3 |
| 13 | 2026-11-24 | `/rentals` also needs a **client money protection** scheme (`registrations.cmp_scheme`) before it is listed, unless AFV confirms it holds no client money. | Board → Build | Memo MUST 3 (CMP for lettings). | `board/PANEL_REVIEW_site_r2.md` MUST 3 row; `HANDOFF.md` client item 16 |
| 14 | 2026-11-24 | The withdrawn wholesaling guide 301s to `/property-wholesaling`; guides cache 1 day, not 1 year. | Board → Build | Panel r2 N1: the withdrawn PDF was still served from the edge cache. | `board/PANEL_REVIEW_site_r2.md` N1, fix 1 |
| 15 | 2026-11-24 | **No marketing opt-in on the repossession page.** | Board → Build | Panel r2 N3: asking people facing repossession for marketing consent breaks MKT-7(c) and the CEO red line. | `board/PANEL_REVIEW_site_r2.md` N3 |
| 16 | 2026-11-24 | `failed_alerts` is checked **every 15-minute run**; new rows → Telegram + the run exits 1, so GitHub's failure email is a third channel. | Board → Build | Board r2 lens 6: a double-channel failure was detected only daily, and only by a job that was not running. | `board/BOARD_VERDICT_r2.md` P2 |
| 17 | 2026-11-24 | D1 restore = **export → import into a scratch DB**; Time Travel is the in-place last resort only. | Board → Build | Board r2 lens 10: Time Travel restores in place, so it cannot be rehearsed on a copy. | `board/BOARD_VERDICT_r2.md` P7 |
| 18 | 2026-11-24 | KPI launch targets are an **initial guess, reset after a 4-week baseline**; each has a falsification line. | Board → Build | Board r2 lens 1: no number could show that Phase 1 failed. | `board/BOARD_VERDICT_r2.md` P3; directive §KPIs |
| 19 | 2026-12-29 | About page rebuilt to spec R02: **ten sections, content in one JSON file**, not a new page builder or framework. | Axel → Build | The text will change often on a retainer; a data file changes without code or re-engineering. | AFVPS-SPEC-WEB-002-R01 |
| 20 | 2026-12-29 | Client wording is checked **word for word against his PDF** by a test. | Build | Hand comparison misses edits; the test repeats in seconds on every release. | `qa/spec_about.mjs` |
| 21 | 2026-12-29 | Founder section runs **without a portrait** until Axel sends a genuine one; no testimonials until real and approved. | Build | A made-up face or quote would mislead the public. | Spec R02; UK consumer law on fake reviews |
| 22 | 2026-12-29 | Two enquiry categories added: `estate-agent`, `professional` (9 in total). | Build | The spec's "Work with us" and partnership links need a matching form option. | Spec R02 |
| 23 | 2026-12-29 | Build **refuses to launch** while the registered company name is empty. | Build | Approved copy says "AFV Property Services Ltd"; the rename is unconfirmed. | `build/build.mjs` |
| 24 | 2027-01-02 | Every new enquiry alerts on Telegram **and** email (replaces row 6). Normal enquiry emails stop after 100 in 24 hours unless Telegram fails. | Operator ("Add email and go live"); the limit is ProdCraft's | One inbox record of every enquiry; the limit keeps Gmail's daily allowance free for repossession and callback emails. | `HANDOFF.md` Alerts (D) |

## Round verdicts

### 2026-11-24 Phase-1 website, round 1
- Board r1: see `board/BOARD_VERDICT_r1.md`; panel r1: `board/PANEL_REVIEW_site_r1.md`.
- Decision: FIX. Fix rounds 1 and 2 (commits `c29f99a` … `016384d`, `0734e8d`).

### 2026-11-24 Phase-1 website, round 2
- Board: 8 of 11 lenses CLEAR, 3 FAIL (lenses 1, 6, 10) (`board/BOARD_VERDICT_r2.md`). Panel: 8 PASS, 2 FAIL (COO, Head of Technology & Data) (`board/PANEL_REVIEW_site_r2.md`).
- Decision: FIX. Fix round 3 (local, not yet committed or deployed): decisions 12-18 above; `HANDOFF.md` "Fix round 3".
- Open items: board P1 (merge `afv_ops.yml` to the default branch and confirm the repo secrets); verify the wholesaling PDF 301 after deploy; client items 1-17 in `HANDOFF.md`.
