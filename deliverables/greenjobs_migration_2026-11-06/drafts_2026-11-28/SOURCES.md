# Sources for drafts_2026-11-28

Paths are relative to the repo root. `W/` = `execution/gtm_client_workflows/greenjobs_redesign/`, `M/` = `deliverables/greenjobs_migration_2026-11-06/`.

## STAFF_IDENTITY_CHECK.md

| Fact | Source |
|---|---|
| 198 accounts: IE 20 absent, 170 invalid; UK 8 invalid | M/STATUS_2026-11-28.md:38 |
| Imported as `needs_recovery` (reason `email_invalid` / `email_absent`), no email stored | W/accounts_import.py:959-965; directives/gtm_client_workflows/greenjobs_redesign.md:712 |
| List to staff on Mon 30 Nov | M/outbound_2026-11-28/EMAIL_KEITH_STATUS.txt:11 |
| Member emails from the address they use now, with name (and company) | W/platform_worker/src/accounts/routes.js:74-79 |
| Console `/admin/accounts`, staff only behind Cloudflare Access | W/platform_worker/src/accounts/admin.js:2; directives/gtm_client_workflows/greenjobs_redesign.md:118 |
| Lookup by account id, `ie:candidate:12345`, email, `needs_recovery` (LIMIT 100) | W/platform_worker/src/accounts/admin.js:37-69, 248 |
| Console shows name, status, reason, last sign-in, created date, sources (site, kind); masked recovery emails | W/platform_worker/src/accounts/admin.js:43-52 |
| Change only after the member confirms from the old address or staff confirm who they are | M/handover/RUNBOOK.md:465; M/outbound_2026-11-25/DPA_GREENJOBS_PRODCRAFT_FINAL.md:135 (Schedule 3) |
| Debanjan handles sign-in help after the switch; second responder on access tickets | M/handover/RUNBOOK.md:463-470; M/rethink_2026-11-24/PLAN_CONTINUITY_v2.md:86 |
| No enumeration (never reveal whether an account exists) | directives/gtm_client_workflows/greenjobs_redesign.md:710 |
| Never grant access to a derived address (e.g. job contact email) | M/rethink_2026-11-24/WORKAROUNDS_unmovable_data.md:152-153; M/rethink_2026-11-24/PLAN_CONTINUITY_v2.md:73 |
| Logs and lists hold masked identifiers only | M/outbound_2026-11-25/DPA_GREENJOBS_PRODCRAFT_FINAL.md:71 (8.4) |
| Ticket field rule `[A-Za-z0-9._#-]{3,64}`; form fields; kind "New email address" | W/platform_worker/src/accounts/admin.js:26, 250-256 |
| Ticket stored in `account_recoveries` with `requested_by` staff email; audit row `account.recovery_open` | M/build/d1/migrations/0006_accounts.sql:109-121; W/platform_worker/src/accounts/admin.js:98-103 |
| Link goes to the new address; account moves only when the holder opens it; employer logins follow; other pending email recoveries cancelled | W/platform_worker/src/accounts/admin.js:4-6, 107-134 |
| Link single use, 15 minutes | W/platform_worker/src/accounts/core.js:7, 19 |
| `email_in_use` (409) when the address belongs to another account | W/platform_worker/src/accounts/admin.js:92-95 |
| Reconcile gate counts a needs-recovery holder only with a ticket | W/reconcile_accounts.py:9-11; directives/gtm_client_workflows/greenjobs_redesign.md:696, 704 |

The ticket reference example (`20261203-RE-01`) is a suggested format, not a repo fact.

## PRIVACY_NOTICE_DRAFT.md

Unchanged paragraphs: W/ops/cms_pages.json `ie.privacy.blocks` (165 blocks, captured 2026-11-22); UK differences checked against `uk.privacy.blocks` (blocks 81-83, 100-102, 104-105, 114). The obfuscated `_d.write(GE(...))` email addresses are written out as plain addresses. The draft is generated in block order, so headings and order match the source.

| Changed or flagged paragraph | Source |
|---|---|
| "password-protected" is the old text | W/ops/cms_pages.json `ie.privacy.blocks[110]` |
| No password; emailed single-use link, 15 min | W/platform_worker/wrangler.toml:413 (production `PASSWORD_SIGNIN_ENABLED="0"`); W/platform_worker/src/accounts/core.js:7, 19; M/outbound_2026-11-25/DPA_GREENJOBS_PRODCRAFT_FINAL.md:73 (8.6) |
| D1 + R2 in GreenJobs' own Cloudflare account, Western Europe (location hint `weur`, a hint, not a jurisdiction) | M/qa/evidence/production_setup_2026-11-28.json:3, 7, 16-18; M/STATUS_2026-11-28.md:21-22; M/STATUS_2026-11-21.md:106 |
| Account CVs in R2 (`greenjobs-cvs`); application-form CVs attached to the mail only, not stored | W/platform_worker/wrangler.toml:382, 409; directives/gtm_client_workflows/greenjobs_redesign.md:699; M/outbound_2026-11-25/DPA_GREENJOBS_PRODCRAFT_FINAL.md Schedule 3 |
| Resend: send.greenjobs.ie / send.greenjobs.co.uk verified; region eu-west-1 (Ireland) | M/STATUS_2026-11-28.md:42; W/ops/resend_domains.py:7, 31 |
| Resend holds account data in the US | M/rethink_2026-11-24/EMAIL_COST_OPTIONS.md:124 |
| Alert provider not yet decided | M/CLIENT_ASKS_MINIMISED_2026-11-26.md:73 (K8); DPA Schedule 1 rows 2-3 (lines 111-112) |
| Cloudflare: hosting, database, R2, staff access | M/outbound_2026-11-25/DPA_GREENJOBS_PRODCRAFT_FINAL.md:110 |
| Alerts only with consent; unsubscribe link | W/platform_worker/src/listmail/alerts.js:6, 11-15 |
| Newsletter: consent, double opt-in, immediate unsubscribe | W/platform_worker/src/listmail/newsletter.js:2-7 |
| Google Analytics in GreenJobs' own account, loads after consent | W/platform_worker/src/security_headers.js:11; W/platform_worker/src/render/pages.js:39; DPA Schedule 1 row 4 (line 113) |
| One sign-in cookie | W/platform_worker/src/accounts/core.js:9, 21, 106-107 |
| Apply with or without an account | W/platform_worker/src/accounts/routes.js:587; directives/gtm_client_workflows/greenjobs_redesign.md:112 |
| Application form fields (no filter questions); cover note stored with the application | W/platform_worker/src/routes/apply.js:24, 91, 159 |
| Delete account / delete CV from the account page | W/platform_worker/src/accounts/routes.js:9, 354-355 |
| Saved jobs exist; old saved jobs did not move | W/platform_worker/src/accounts/routes.js:9, 686; M/rethink_2026-11-24/WORKAROUNDS_unmovable_data.md:33, 183-186; M/rethink_2026-11-24/PLAN_CONTINUITY_v2.md:227 |
| Saved jobs not visible to recruiters (no employer route exposes them) | W/platform_worker/src/routes/employer.js:7-25 |
| Colleagues: no usernames; added by staff after the main contact confirms | W/platform_worker/src/accounts/admin.js:11-16, 257; M/handover/RUNBOOK.md:254-260 |
| [CHECK] CV search exists for employers with CV access | W/platform_worker/src/accounts/entitlements.js:1-9, 21 |
| [CHECK] Jobg8 and other partner feed formats not rebuilt; RSS kept at the old URL | W/platform_worker/src/routes/board.js:11, 263-265 |
| [CHECK] Retention is GreenJobs' decision in writing, not yet made | M/outbound_2026-11-25/DPA_GREENJOBS_PRODCRAFT_FINAL.md:61 (7.1); M/rethink_2026-11-24/PLAN_CONTINUITY_v2.md:101 |
| [CHECK] Broadbean / idibu / Logic Melon only seen as imported job id prefixes | W/platform_worker/src/routes/board.js:27 |

## MEMBER_NOTICE_DRAFT.md

| Fact | Source |
|---|---|
| Banner at the switch on the site only; service notice after 48 h of clean metrics, in batches, newest `LastLoggedIn` first, with Keith's approval, within his email plan; no bulk notice before the switch | M/rethink_2026-11-24/PLAN_CONTINUITY_v2.md:103 |
| Every account moved (180,023 holders present, 0 missing) | M/STATUS_2026-11-28.md:14 |
| Sign-in by emailed link, no password | W/platform_worker/wrangler.toml:413; M/outbound_2026-11-28/EMAIL_KEITH_STATUS.txt:11 |
| Use the old site's email address | W/platform_worker/src/accounts/routes.js:78 |
| CVs arrive with Strategies' export (by Thu 3 Dec, no later than Fri 4); upload again meanwhile | M/STATUS_2026-11-28.md:36; M/rethink_2026-11-24/PLAN_CONTINUITY.md:182; W/platform_worker/src/accounts/routes.js:45 |
| Saved jobs did not move, save again | M/rethink_2026-11-24/PLAN_CONTINUITY_v2.md:227 |
| Help contacts: IE rashieda.ely@greenjobs.ie, UK info@greenjobs.co.uk | W/platform_worker/src/accounts/routes.js:71-74 |

## Not sourced in the repo (left as [CHECK] or placeholder)

1. The publication date of the new privacy text (placeholder).
2. Whether Constant Contact, Jobg8, the Talent Finder Network page and the job distribution services are still used.
3. The Data Protection Commission's current address and phone numbers (old text kept, flagged).
4. Which provider sends job alerts, and the transfer safeguard for Resend (flagged).
5. The exact sign-in page URL for the email (written as "the sign-in page on greenjobs.ie").
