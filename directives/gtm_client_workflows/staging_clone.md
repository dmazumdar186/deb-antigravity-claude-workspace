# Staging clone: full-volume MASKED copy of production for staging-gj

Script: `execution/gtm_client_workflows/greenjobs_redesign/staging_clone.py`. Evidence: `deliverables/greenjobs_migration_2026-11-06/qa/evidence_staging_clone_2026-12-10.md`. Related: `staging_seed.md` (synthetic seed, superseded for volume), `greenjobs_access_invariants.md`.

## Goal
staging-gj holds every account (~171k), job, table and row of production so staging behaves like prod, with NO personal data (DPA signed). Operator order 2026-12-10.

## Inputs / env
`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` (= `GREENJOBS_PROD_CLOUDFLARE_*`; must equal `environments.json` envs.staging-gj.account_id). Optional `GREENJOBS_CLONE_MASK_KEY`; otherwise a random key in `.tmp/staging_clone/mask_key` (uncommitted; losing it only forces a full, still correct, reload).

## Commands
1. `python3 execution/gtm_client_workflows/greenjobs_redesign/staging_clone.py`: dry-run, reads prod, masks, digests, writes nothing to staging.
2. `... --execute`: live (staging-gj only), RESUMABLE, never wipes. Loads changed tables chunk by chunk, re-applies the overlay, then puts CV placeholders. Re-run the same command after any failure: done chunks (`_staging_clone_progress`) and done tables (`_staging_clone_ledger`) are skipped.
   - `--fresh`: the only way to wipe. Deletes every table, clears progress, reloads all. Use once at the start of a new full clone.
   - `--phase d1|r2|all` (default all): D1 tables and R2 CV placeholders are separate phases; `--phase r2` reads only CV keys from prod and skips D1 loading.
   - `--chunk-mb 4` (D1 import file size), `--r2-rps 20` (R2 PUT rate), `--checkpoint 2000` (R2 progress row every N puts).
3. `... --check`: release gate, per-table COUNT(*) prod vs staging (+ overlay rows); exit 1 on any difference.
4. `... --verify`: sample of 200 ids per table (rowid stride, independent query path): non-masked columns equal, masked columns equal the mask of the prod value and never the prod value.
5. `... --evidence`: runs 3 + 4 and writes the evidence file (counts only).

## Safety
- The production handle is read-only in code (non-SELECT SQL and imports raise). Any `--env` other than `staging-gj` is refused; staging and prod D1 ids are looked up by name from `environments.json` and asserted different.
- Idempotent: ledger table `_staging_clone_ledger` in staging holds a keyed digest of the masked rows per table. Unchanged digest and count means the table is untouched, so a second run performs zero staging writes (reads plus an R2 listing only). Changed tables are deleted (children first) and reloaded (parents first) through the D1 import API in files <= 4 MB (40 MB overloaded D1: run7); statements <= 80 KB and <= 100 rows.
- Default-deny: a table with no entry in `T` / `KEEP_TABLES`, or a `T` column prod lacks, aborts the run. A safety net masks email-shaped text in any kept column except public job advert text (hit counts reported in the manifest).
- Spend: Cloudflare D1/R2 usage inside the existing plan, no LLM calls, no sends: spend 0.00.
- Staging keeps its own schema (one migration ahead: `d1_migrations` not copied; staging-only tables `daily_counts`, `job_attachments`, `job_extras` untouched; extra table `_staging_clone_ledger`).

## Masking
All mask values are HMAC-SHA256 under the mask key, so deterministic: an email masked in `accounts`, `employer_accounts` or `applications` is the same `mask-<20 hex>@example.invalid`, so joins and logins map 1:1 and stay unique. Secrets, tokens, sessions and OTP rows stay as rows (row counts equal) with a keyed-hash replacement nobody can present; `account_signups.payload_json` and `strategies_source_rows.row_json` become constants. Job descriptions, titles, summaries, salaries, employer company names and websites are public and kept.

## CV objects
For every distinct `account_cvs.store_key` (plus any `applications.cv_key` / `candidates.cv_key`) one object is PUT into `greenjobs-cvs-staging` under the SAME key with the row's content-type (Cloudflare REST object API, 32 threads); the body is a ~400-byte synthetic PDF. `account_cvs.sha256` and `bytes` are rewritten to match the placeholder. Real CV bytes are never read. Existing correct objects are skipped; objects not in prod are counted, not deleted.

## Matrix overlay
Before the first wipe the synthetic matrix fixtures already in staging (employer_accounts rows, their accounts, employers, jobs, entitlements, sources) are captured to `deliverables/greenjobs_migration_2026-11-06/qa/staging_matrix_overlay_2026-12-10.json` and re-applied with INSERT OR IGNORE after every reload, so the matrix keeps its logins (`gj-matrix-*`, `matrix-employer-*`, `smoke-account@example.com`). Expected staging count = prod count + overlay rows; `--check` uses that.

## Edge cases
- Production is live: volatile tables (sessions, login tokens, audit_log, job_counters, mail ledgers) drift between read and check; re-run `--execute` right before the release gate.
- The ~171k `synthetic-N@example.com` accounts staging held before are replaced by the masked prod accounts.
- A migration that adds a column or table aborts the run until the treatment is decided here and in `T`.

## Column treatments
Every column of every cloned table; kept verbatim unless stated. `account_profile_fields.value` and `employer_source_fields.value` are by field name; unlisted fields are masked.

| table | column | treatment |
|---|---|---|
| account_cv_blobs | data | REPLACED constant X'' |
| account_cv_blobs | store_key, part | kept verbatim |
| account_cvs | sha256 | REPLACED sha256 of the placeholder PDF |
| account_cvs | bytes | REPLACED placeholder PDF length |
| account_cvs | account_id, version, store_key, ext, content_type, origin, status, uploaded_at, updated_at | kept verbatim |
| account_import_batches | sha256, site, report, rows_in, rows_kept, imported_at | kept verbatim |
| account_login_names | login_norm | MASKED login-<hmac14> |
| account_login_names | site, account_id, created_at | kept verbatim |
| account_login_tokens | token_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| account_login_tokens | email_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| account_login_tokens | account_id, purpose, recovery_id, site, expires_at, used_at, created_at | kept verbatim |
| account_password_failures | ident_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| account_password_failures | failures, window_start, updated_at | kept verbatim |
| account_passwords | cred_id | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| account_passwords | hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| account_passwords | salt | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| account_passwords | account_id, scheme, iterations, origin, created_at, updated_at | kept verbatim |
| account_profile_fields | value | BY FIELD: kept for flags/dates/categories, names/phones/emails/addresses/free text masked |
| account_profile_fields | account_id, site, field, origin, updated_at | kept verbatim |
| account_recoveries | ticket | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| account_recoveries | new_email_norm | MASKED mask-<hmac>@example.invalid (same email -> same mask, so logins map 1:1) |
| account_recoveries | requested_by | email-shaped value masked, system/staff labels kept |
| account_recoveries | id, account_id, kind, status, created_at, verified_at, updated_at | kept verbatim |
| account_registrations | account_id, site, kind, marketing_consent, consent_at, privacy_ack_at, created_at, updated_at | kept verbatim |
| account_saved_jobs | account_id, job_id, origin, saved_at | kept verbatim |
| account_sessions | session_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| account_sessions | account_id, site, created_at, expires_at, last_seen_at | kept verbatim |
| account_signups | token_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| account_signups | email_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| account_signups | payload_json | REPLACED constant '{}' |
| account_signups | kind, site, expires_at, used_at, created_at | kept verbatim |
| account_sources | source_email_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| account_sources | cv_filename | MASKED cv-<hmac12>.<ext> |
| account_sources | site, kind, source_id, account_id, employer_id, imported_at | kept verbatim |
| accounts | email_norm | MASKED mask-<hmac>@example.invalid (same email -> same mask, so logins map 1:1) |
| accounts | first_name | MASKED Fn<hmac6> |
| accounts | last_name | MASKED Ln<hmac6> |
| accounts | phone | MASKED +000<9 digits from hmac> |
| accounts | location | MASKED [masked <hmac12>] |
| accounts | headline | MASKED [masked <hmac12>] |
| accounts | id, status, recovery_reason, sectors_json, origin, last_sign_in_at, created_at, updated_at, deleted_at | kept verbatim |
| alert_import_consent | sub_id, verdict, mail_ok, created_at | kept verbatim |
| alert_meta | sub_id, origin, confirm_expires_at, confirmed_at, unsubscribed_at, last_digest_at, created_at, updated_at | kept verbatim |
| alert_subscriptions | email_norm | MASKED mask-<hmac>@example.invalid (same email -> same mask, so logins map 1:1) |
| alert_subscriptions | confirm_token_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| alert_subscriptions | unsub_token_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| alert_subscriptions | id, site, query_json, query_hash, frequency, status, last_sent_at, consent_at, created_at, updated_at | kept verbatim |
| application_accounts | application_id, account_id, linked_by, linked_at | kept verbatim |
| application_answers | answer | MASKED [masked <hmac12>] |
| application_answers | application_id, question_key, position, question, imported_at | kept verbatim |
| application_files | file_name | MASKED cv-<hmac12>.<ext> |
| application_files | sha256 | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| application_files | application_id, kind, source_path, store_key, bytes, content_type, imported_at | kept verbatim |
| applications | applicant_name | MASKED Name <hmac8> |
| applications | applicant_email | MASKED mask-<hmac>@example.invalid (same email -> same mask, so logins map 1:1) |
| applications | phone | MASKED +000<9 digits from hmac> |
| applications | cover_note | MASKED [masked <hmac12>] |
| applications | dedupe_key | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| applications | id, site, source, source_id, job_id, candidate_id, cv_key, routed_to, delivery_status, submitted_at, created_at, updated_at | kept verbatim |
| audit_log | actor | email-shaped value masked, system/staff labels kept |
| audit_log | entity_id | email-shaped value masked, system/staff labels kept |
| audit_log | detail_json | JSON parsed; emails and name/phone/address/ip keys masked |
| audit_log | id, at, action, entity, request_id | kept verbatim |
| candidates | email_norm | MASKED mask-<hmac>@example.invalid (same email -> same mask, so logins map 1:1) |
| candidates | first_name | MASKED Fn<hmac6> |
| candidates | last_name | MASKED Ln<hmac6> |
| candidates | phone | MASKED +000<9 digits from hmac> |
| candidates | location | MASKED [masked <hmac12>] |
| candidates | headline | MASKED [masked <hmac12>] |
| candidates | id, site, source, source_id, sectors_json, cv_key, consent_marketing, consent_at, registered_at, last_active_at, strategies_consent, created_at, updated_at | kept verbatim |
| employer_accounts | email_norm | MASKED mask-<hmac>@example.invalid (same email -> same mask, so logins map 1:1) |
| employer_accounts | created_by | email-shaped value masked, system/staff labels kept |
| employer_accounts | employer_id, status, expires_at, created_at, updated_at | kept verbatim |
| employer_credit_history | ref | email-shaped value masked, system/staff labels kept |
| employer_credit_history | raw_json | JSON parsed; emails and name/phone/address/ip keys masked |
| employer_credit_history | id, employer_id, site, kind, period, at, quantity, origin, imported_at | kept verbatim |
| employer_cv_folder_items | note | MASKED [masked <hmac12>] |
| employer_cv_folder_items | folder_id, item_key, account_id, candidate_source_id, origin, added_at | kept verbatim |
| employer_cv_folders | name | MASKED [masked <hmac12>] |
| employer_cv_folders | id, employer_id, site, origin, source_id, created_at, updated_at | kept verbatim |
| employer_entitlement_ledger | ref | email-shaped value masked, system/staff labels kept |
| employer_entitlement_ledger | actor | email-shaped value masked, system/staff labels kept |
| employer_entitlement_ledger | id, employer_id, kind, delta, created_at | kept verbatim |
| employer_entitlements | employer_id, site, featured_allowance, premium_allowance, job_credits, cv_access, cv_expiry, cv_credits, ad_access, ad_expiry, feature_score, pending, source, version, created_at, updated_at | kept verbatim |
| employer_mail_prefs | employer_id, site, expiry_reminder, expiry_to, pending, source, created_at, updated_at | kept verbatim |
| employer_profiles | employer_id, profile_text, source, updated_at | kept verbatim |
| employer_registrations | email_norm | MASKED mask-<hmac>@example.invalid (same email -> same mask, so logins map 1:1) |
| employer_registrations | contact_name | MASKED Name <hmac8> |
| employer_registrations | phone | MASKED +000<9 digits from hmac> |
| employer_registrations | decided_by | email-shaped value masked, system/staff labels kept |
| employer_registrations | employer_id, site, account_id, company_name, website, sites_requested, status, decided_at, created_at, updated_at | kept verbatim |
| employer_source_fields | value | BY FIELD: kept for credits/dates/flags/company/website, contacts/addresses masked |
| employer_source_fields | employer_id, field, imported_at | kept verbatim |
| employers | contact_name | MASKED Name <hmac8> |
| employers | contact_email | MASKED mask-<hmac>@example.invalid (same email -> same mask, so logins map 1:1) |
| employers | phone | MASKED +000<9 digits from hmac> |
| employers | id, site, source, source_id, name, name_norm, website, logo_key, last_active_at, created_at, updated_at | kept verbatim |
| import_batches | sha256, site, report_type, rows_in, rows_kept, imported_at | kept verbatim |
| job_counters | job_id, site, views, searches, updated_at | kept verbatim |
| job_expiry_reminders | job_id, closing_at, site, status, attempts, reason, day, created_at, updated_at | kept verbatim |
| job_facets | job_id, sectors_json, regions_json, job_type, workplace, contract_json, loc_class, level, is_agency, salary_display, unverified_cur, search_text, source_sectors_json, sector_confidence, sector_method, taxonomy_version, set_by, updated_at | kept verbatim |
| job_flags | job_id, featured, source, updated_at | kept verbatim |
| job_history | actor | email-shaped value masked, system/staff labels kept |
| job_history | detail_json | JSON parsed; emails and name/phone/address/ip keys masked |
| job_history | id, site, job_id, action, at, origin, imported_at | kept verbatim |
| job_links | site, feed_source_id, board_job_id, method, created_at, updated_at | kept verbatim |
| job_promotions | job_id, premium, feature_score, hide_contact, source, updated_at | kept verbatim |
| job_review | decided_by | email-shaped value masked, system/staff labels kept |
| job_review | job_id, site, reason, suggested_json, confidence, hold, status, decided_sectors_json, decided_at, created_at, updated_at | kept verbatim |
| job_strategies_meta | edited_by | email-shaped value masked, system/staff labels kept |
| job_strategies_meta | job_id, site, job_ref, source_status, no_applications, no_views, no_searches, last_change_at, imported_at | kept verbatim |
| jobs | apply_email | MASKED mask-<hmac>@example.invalid (same email -> same mask, so logins map 1:1) |
| jobs | created_by | email-shaped value masked, system/staff labels kept |
| jobs | id, site, source, source_id, employer_id, title, location, region, job_type, sal_min, sal_max, currency, period, sal_text, sectors_json, summary, description, apply_mode, apply_url, status, posted_at, closing_at, closed_at, version, created_at, updated_at | kept verbatim |
| list_mail_ledger | kind, key, period, site, status, attempts, reason, day, created_at, updated_at | kept verbatim |
| list_measures | key, value, updated_at | kept verbatim |
| list_suppression | email_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| list_suppression | site, reason, created_at | kept verbatim |
| mail_events | email_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| mail_events | event_id, stream, kind, day, created_at | kept verbatim |
| mail_suppression | email_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| mail_suppression | site, scope, reason, origin, source_at, created_at | kept verbatim |
| newsletter_subscribers | email_norm | MASKED mask-<hmac>@example.invalid (same email -> same mask, so logins map 1:1) |
| newsletter_subscribers | confirm_token_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| newsletter_subscribers | id, site, status, confirm_expires_at, consent_at, unsubscribed_at, created_at, updated_at | kept verbatim |
| newsletters | id, site, subject, intro, items_json, status, version, created_by, queued_by, queued_at, sent_at, created_at, updated_at | kept verbatim |
| staff_idp_flows | id_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| staff_idp_flows | email | MASKED mask-<hmac>@example.invalid (same email -> same mask, so logins map 1:1) |
| staff_idp_flows | code_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| staff_idp_flows | state | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| staff_idp_flows | nonce | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| staff_idp_flows | code_challenge | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| staff_idp_flows | auth_code_hash | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| staff_idp_flows | client_id, redirect_uri, created_at, expires_at, attempts, status, auth_expires_at | kept verbatim |
| strategies_source_rows | row_sha256 | REPLACED keyed hash (secret/token/session/OTP/email-hash; unusable) |
| strategies_source_rows | row_json | REPLACED constant '{"masked":true}' |
| strategies_source_rows | site, source_table, source_id, entity, target_id, disposition, imported_at | kept verbatim |

## Wipe window and matrix lock
1. The clone replaces whole tables, so any matrix run on staging-gj during it fails. Run `--execute` only when no matrix run is in progress.
2. When it will reload tables it writes a row to staging table `_staging_clone_lock` first and deletes it when the overlay is re-applied. Matrix runners must treat a row in that table as "clone in progress" and wait or abort.
3. Announce the window to the matrix owner before starting; a no-op run (nothing changed) never writes the lock.
4. After any reload: `--reseed` re-applies the overlay plus `matrix_signin.seed_sql` (employer-a/b ie/uk, smoke-account) and confirms each by account id and employer link.

## Resume, retry and lock (2026-12-10, after live runs 5-8 failed)
1. Chunk = one import file. It carries its own `_staging_clone_progress(phase, tbl, chunk, digest, done_at)` row, so chunk and marker commit atomically; the last chunk writes the ledger row and clears the table's progress rows. A progress row only counts if its table digest still matches.
2. Without `--fresh` nothing is deleted; chunks are `INSERT OR REPLACE`, so re-sending is safe. Tables whose staging rows drifted need `--fresh`.
3. D1 import retries 6x with exponential backoff (5 s doubling, cap 120 s) on isOverloaded / timeout / 429 / 5xx / 7400. Run6's HTTP 400 code 7400 (`current_bookmark => Expected string, received null`) came from polling the import with a null bookmark; the poll now keeps the last non-null bookmark.
4. R2: global rate limiter (`--r2-rps`), 429/503 backoff honours `Retry-After`, objects already present with the right type/size (bucket listing) are skipped, so a re-run continues where it stopped.
5. `_staging_clone_lock` is set before loading and cleared only after a fully successful D1 phase; after a failure it stays set (staging is half-loaded; do not run the matrix) until the re-run completes.
