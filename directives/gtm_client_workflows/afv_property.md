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
- Env vars (never in code or repo): `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `OPENROUTER_API_KEY` (imagery first), `HIGGSFIELD_API_KEY` (fallback only, hard cap EUR 10 total media spend), Turnstile secret (Pages env var). Missing in cloud: name it in `HANDOFF.md` and take the non-key path.

## Where things live

| What | Where |
|---|---|
| Research, facts, spec | `deliverables/afv_property_2026-11-24/research/` |
| Panel, memo, decision log | `deliverables/afv_property_2026-11-24/board/` (`DECISION_LOG.md` append-only) |
| Site source and build | `deliverables/afv_property_2026-11-24/site/` |
| QA evidence, panel verdicts | `deliverables/afv_property_2026-11-24/qa/` |
| Quote (non-price notes only) | `deliverables/afv_property_2026-11-24/quote/` |
| Quote with prices | Google Drive only. Prices never in this public repo. |
| Live site | `afv-property-services.pages.dev` (planned), Cloudflare Pages + D1 + Pages Functions; later AFV's own domain. Never github.io. |
| Enquiry data | Cloudflare D1 only; backups outside the repo. Never commit enquiry rows. |

## Outputs

- Live site and lead pages, each passing the MUST-BEFORE-LAUNCH list in the memo.
- Enquiry alerts to `debanjan@prodcraft.fyi` and Telegram until handover; then to AFV's mailbox(es).
- Decision log entries and panel verdicts per release.
- Outward messages to Axel signed "Debanjan, Founder, ProdCraft, debanjan@prodcraft.fyi".

## Output contract (fixed; change only on Axel's or the operator's word)

- Client-facing pages and messages pass `/redteam` before they reach Axel or the public: every name, figure, date, term and quote traced to a source line.
- Human deliverables carry no debug, counts or machine payload; machine state goes to logs/D1.
- Spec §3 behaviour is fixed: enquiry saved before the callback number is asked; immediate email alert on callback request.
- Spec §5 launch tracking is fixed: visits, completed forms, callback requests.
- Footer shows the trading name "AFV Property Services" and a `[registered company name and number]` placeholder until the rename from AFV Investment Ltd is confirmed.

## Steps (panel usage)

1. Run the ten seats in `EXEC_PANEL.md` as parallel sub-agent lenses; each returns PASS/FAIL with quoted evidence in the fixed format.
2. Fix, re-run failed seats only; two rounds maximum, then escalate.
3. When all seats PASS, run the 11-member board as the final gate.
4. Outward text then goes through `/redteam`.
5. Append the result to `board/DECISION_LOG.md`.

## Exit Criteria (declarative)

For a Phase-1 launch, all are true:
- Every item in memo section C (MUST-BEFORE-LAUNCH) is ticked with evidence, or its page is held back with the reason logged.
- All ten seats PASS and the board shows no HIGH/MED open item in the latest `DECISION_LOG.md` entry.
- `/redteam` PASS recorded for every outward page and message.
- A test submission on each of the six lead pages creates exactly one D1 row and one alert within 60 s.
- `grep` of the repo finds no ProdCraft price, no secret, no enquiry data.
- Live URL is on Cloudflare Pages and returns the security headers in memo CTO-2.

## Scripts (Layer 3) / Tools

- None yet. Site build and deploy scripts go in `execution/gtm_client_workflows/afv_property/` with this directive updated when added. Reuse `execution/` first (Cloudflare Pages deploy, Telegram alert helpers) before writing new code.

## Edge cases

- **Unknown fact** (phone, address, company number, reviews, handles, domain): render a `[bracketed placeholder]` in drafts, hide it in production, add to the client question list. Never invent.
- **Regulated activity not yet confirmed** (sourcing/wholesaling, agency, lettings): hold the page or limit its copy to what is confirmed; see memo section A and OPS-1/OPS-2.
- **Repossession enquiries**: no debt or mortgage advice, no sale-and-rent-back offer without FCA authorisation; always show the free-help box. Alert is treated as priority.
- **Duplicate or retried submissions**: idempotency key per form session; one row, one alert.
- **Alert channel down**: retry, fail over to the other channel, log; a missed alert is a delivery failure (fail loud).
- **Spam burst**: Turnstile server-side + honeypot + rate limit; rejected requests write no row.
- **Media spend**: OpenRouter image models first; Higgsfield only as fallback; stop at EUR 10 total and log to the cost ledger.
- **Axel adds requirements mid-build**: record in `client_facts.md` with date and source; re-run affected seats.
- **Handover**: switch alerts to AFV mailboxes, transfer Cloudflare/D1 access per the quote's handover list, export data, record in the decision log.
- **Law changes** (ICO cookie guidance post-DUAA, CMA207 revisions, Renters' Rights Act phases): re-verify memo sources before each launch or major release.

## Changelog

- 2026-11-24: Created with the ten-seat executive panel (`board/EXEC_PANEL.md`) and Phase-1 advisory memo (`board/ADVISORY_MEMO_phase1.md`).
