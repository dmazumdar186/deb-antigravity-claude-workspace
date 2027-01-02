# GreenJobs (greenjobs.ie + greenjobs.co.uk) redesign demo

## Purpose

A public static demo of both job boards owned by Keith Molony (Gaia Talent Ltd), built on their live
data, to back the €1,875 redesign proposal and to open the "move off the current vendor" conversation.
Companion to `gaia_redesign.md` (same pipeline pattern, different visual lane). Spec, critique and
panel pass: `deliverables/greenjobs_redesign_2026-09-22/research/`.

Live: https://greenjobs-redesign.pages.dev/ (Cloudflare Pages, the only host; github.io is retired and
redirects here). Evidence page: `<base>/ie/for-keith/`
(not linked from the public nav).

## Inputs

- `deliverables/greenjobs_redesign_2026-09-22/src/` — templates, `css/`, `js/`, `assets/` (fonts,
  maps, logos), `data/` (`ie.json`, `uk.json`, `brief.md`, `regions_*.json`, `perf_*.json`).
- Facts on public pages come only from `data/*.json` and `data/brief.md`.

## Process

1. Refresh data (optional, ~14 min): `python3 execution/gtm_client_workflows/greenjobs_redesign/scrape_greenjobs.py --site both`
   (polite: 4 workers, 0.3 s sleep; Mozilla UA; no keys).
2. Maps only when geometry changes: `python3 .../make_maps.py` (Natural Earth admin-1 → `assets/maps/{ie,uk}.svg`).
3. Build: `python3 .../build_site.py --src deliverables/greenjobs_redesign_2026-09-22/src --out deliverables/greenjobs_redesign_2026-09-22/site --edition both`
   (always `both`; a single edition leaves cross-edition links dangling). Runs node tests, validator,
   byte budgets (CSS ≤ 80 KB, JS ≤ 125 KB). `--out` allow-list and `.greenjobs-build` marker as in Gaia;
   `.greenjobs-build-ok` (sha256 of the tree) is written only after the validator passes and is the deploy gate.
4. Tests: `python3 tests/greenjobs_redesign/run_all.py` (python build/validate/scrape/gaps + `node --test` lib/dashboard +
   Playwright DOM and layout tiers; a skipped browser tier fails the run unless `--allow-skip`; prints the total
   check count and writes it to `tests/greenjobs_redesign/COVERAGE.md`); screenshots: `bash .../screenshot.sh`
   then look at every PNG in `.tmp/greenjobs_redesign_shots/`.
5. Audit stack + panel pass (roster in `.claude/memory/panel_roster.md`); fix; rebuild.
6. Publish: `bash .../deploy_cloudflare.sh` (project `greenjobs-redesign`; refuses without a fresh
   `.greenjobs-build-ok` and re-runs `validate_site.py <site>` first). `curl -sI` the base URL and
   one job page. `publish_gh_pages.sh` is retired (exits 2); github.io holds redirect stubs only.

## Hero footage (Higgsfield)

`python3 execution/gtm_client_workflows/greenjobs_redesign/generate_hero_footage.py --edition ie --env-file <path to .env> --duration 10`
prints the free estimate; add `--go` to spend (guarded by `--max-usd`, default 1.50). It polls, downloads, and cuts
`src/assets/hero/{ie,uk}.mp4`, `-m.mp4` (portrait) and `-poster.jpg` with ffmpeg; the next build picks them up.
Prompts live in the script (`PROMPTS`) and in `research/hero_footage_brief.md`. Model: Kling 3.0 Pro by
default since 2026-09-28 (1080p source; the 2026-09-24 Standard estimate was 10 s 16:9 = 13.44 credits / $0.84; 5 s = $0.42). The key is `HF_API_TOKEN=key_id:secret`
in the operator's `.env`; `api.higgsfield.ai` is behind Cloudflare and blocks non-browser user agents (error 1010),
the script sets one. `not_enough_credits` (HTTP 403) means the **API console** balance, separate from the app plan,
is below the estimate: top up at the Higgsfield API console, then re-run. On 2026-09-24 the balance was below
4.5 credits, so nothing was generated.

## Exit criteria

- Build exits 0; validator green; job pages == dataset length per edition; every apply link is the
  real listing URL; no "(0)" sector, no employer named as "hiring now" without a live role; public
  pages carry no "AI"/"Claude"/vendor names; `noindex` everywhere; 200 on `/`, `/ie/`, `/uk/`,
  `/ie/jobs/`, one job page, `/ie/for-keith/` on Cloudflare.

## Edge cases

- Both boards run the same hosted platform (jQuery 1.11, Bootstrap 3, `sjbimg.com`); the IE home page
  is 190 KB HTML / 1,090 links. The sites name "GreenJobs Ltd, Ennis" as owner, not Keith; the
  B Corp footer mark links to a B Lab explainer that never states GreenJobs' own certification —
  show the mark only, claim nothing.
- 1% for the Planet: GreenJobs no longer holds the membership (client, 26 Nov 2026). No page, alt text or asset may
  mention it (the footer "Commitments" column and the logo are gone); `brief.md` / `pages_*.json` keep the old site's
  text as a record only. Guarded by `test_build.py` `test_no_one_percent_for_the_planet` and `platform/no_onepct.test.mjs`.
- UK jobs carry no sector tags: sectors are keyword-derived (the evidence page says so).
- greenjobs.ie shows UK-located roles with sterling figures relabelled as €. Sterling rule: `sterling_correction()`
  restores the greenjobs.co.uk twin's GBP figures when the twin matches by id, slug or title + employer AND the
  (salary_min, salary_max) pair is numerically identical (the source relabels 1:1); several adverts share a slug,
  so the nearest posted date wins among figure-matching twins. Roles without a twin keep the scraped euros,
  are flagged `unverified_cur` (2 on the 22 Sept snapshot) and never enter a median, band, guide or dashboard
  figure; the salary guide says so. Displayed figures are never converted; the bracketed equivalent uses 1.17.
  Human-eye r1 #3 (2026-09-29): `salary_stats(jobs, ed)` is the single computation behind the home band, insights,
  salary guide, guides index, dashboard and film payload; `test_r1_pages_agree_and_job_ctx` builds both editions
  and asserts the four pages print the same count/share/bands. `sector_stat()` counts by the same rule.
- Import normalisation (human-eye r1 #4/#19/#32): `sanitise_html` → `unwrap_bold_lines` (whole-line
  `<strong>`/`<b>` dropped, inline kept), `bullets_to_lists` ("* ", "- ", "• " lines across `<br>`/`<p>` join one
  `<ul>`), `collapse_blank_lines` (empty `<p>`, `<br>` runs); `tidy_text` fixes "UK/ Ireland" in title, summary and
  location. A job with no logo file borrows its employer's, else `logo_img` prints a monogram. Job page header ctx:
  `closed_chip` (hidden "Closed" chip) and `sal_caveat` (unverified-currency line under the chips); a location
  chip equal to the loc badge label ("UK") is dropped. Landing intros: ≤60 words, banned-phrase test in r2a.
- Snapshot data goes stale within a week: the hero carries a snapshot date; re-scrape before resending.
- wrangler ≥ 4.136 delegates `pages project create` to Workers and fails: `--force` is required.
- Sticky-footer layout stretches `main` inside a capture window taller than the page; screenshot.sh
  sets per-page heights so this is not mistaken for a layout bug.
- A screenshot "before/after" slider was dropped: greenjobs.ie serves no assets to a headless browser
  (Firecrawl token invalid in cloud), so a capture is unstyled and unfair; the comparison stays data-based.
- The "Ask GreenJobs" / "Your fit" panel is a local TF-IDF matcher. The Cloudflare Worker stub in `worker/` expects
  `OPENROUTER_API_KEY` (or an Anthropic key) as a Worker secret; nothing model-backed is live and no
  key exists in cloud sessions. Cloud sessions have no `.env`.

## Strategies data import (migration, 2026-11)

Moving both boards off Strategies (contract ends 6 Dec 2026). Mapping, gates and run order:
`deliverables/greenjobs_migration_2026-11-06/build/import/IMPORT_MAPPING.md`.

- Inputs: Strategies admin → "Download Reports" CSVs (recruiters, candidates, profiles, jobs, applications), per
  site, in date batches; alias map `execution/gtm_client_workflows/greenjobs_redesign/strategies_mapping.json`.
- Command: `python3 execution/gtm_client_workflows/greenjobs_redesign/strategies_import.py --site ie|uk --report TYPE
  --csv PATH [--csv PATH ...] [--as-of YYYY-MM-DD] [--retention-months 24]`. Dry run by default (JSON summary, no PII).
  `--emit-sql PATH` writes idempotent upserts (shapes of `build/d1/upserts.sql`) plus an `import_batches` row per
  file; the operator applies them with `npx wrangler@4 d1 execute greenjobs --file=PATH`. No network in the script.
- Outputs: stdout summary; `--report-out` (no PII; outside the repo or `<repo>/.tmp/`); `--emit-sql` (outside the repo only).
- Exit: 0 ok / no-op, 2 usage or a required header with no alias match, 3 gate (yield < 0.05, rejects > 0.20).
- CSVs hold candidate PII: never in git, never in `.tmp/`; the script refuses repo paths except
  `tests/**/fixtures/` (fake data). Real headers are unknown until the first export: add aliases to the JSON,
  never edit code. Profiles need `--candidates-csv` (or an email column); applications SQL needs `--jobs-csv` or
  `--known-job-ids`. Tests: `python3 -m pytest tests/greenjobs_redesign/test_strategies_import.py -q`.

## Platform Worker (migration, 2026-11)

Staff posting console + public apply endpoint for go-live Thu 3 Dec 2026 (floor scope). Code:
`execution/gtm_client_workflows/greenjobs_redesign/platform_worker/` (README has routes, config, deploy).
Schema `deliverables/greenjobs_migration_2026-11-06/build/d1/schema.sql`; build pack index `build/README.md`.

- Dry by default: mail sends only with `DRY_RUN="0"` AND `LIVE_CONFIRM="send-applications"`; `MAIL_DAILY_CAP`
  is the budget guard and `audit_log` `mail.send` rows are the ledger. Secrets only via `wrangler secret put`.
- Staff auth: Cloudflare Access plus in-Worker JWT verification and the `STAFF_EMAILS` allow-list.
- Apply routing (`routes/apply.js` `routeApplication`, Diana 26 Nov): email-mode jobs go to a valid `jobs.apply_email`,
  else the employer's company-profile email (`employers.contact_email`, joined into the one job query
  `SQL_APPLY_JOB`), else `APPLY_INBOX_IE/UK`; profile or invalid-address routes write an
  `application.route_fallback` audit row (`reason` + `via`). No address and no inbox: 503 `routing_not_configured`,
  nothing stored. Link-mode jobs are unchanged (409 `apply_externally`).
- Tests (offline): `bash deliverables/greenjobs_migration_2026-11-06/build/run_tests.sh` (schema x2, pytest import,
  `node --no-warnings --test 'tests/greenjobs_redesign/platform/*.test.mjs'`, no-CSV check). Node 22 rejects a bare
  directory after `--test`; use the quoted glob.
- Weekly sign-ups export (2026-12-07): every Monday the ops manager opens the staff console `/admin/`, card
  "Download new sign-ups", picks the board (defaults: last Monday..Sunday) and downloads
  `GET /api/admin/signups.csv` (one file per board). Staff only: not in `SERVICE_SCOPES` and re-checked on
  `auth.kind`; the staging smoke asserts the service token gets 403 and anonymous gets 401/403. Rows are consented
  `active` subscribers minus newsletter suppression; a suppression lookup error is a 503, never a partial file.
- Keith's twelve answers map to config in `build/DECISION_TABLE.md`; audits run against the frozen
  `build/REDTEAM_CHECKLIST.md`, at most 2 rounds.

## Gaia feed sync (migration, 2026-11-20)

Ends Gaia Talent's double posting: it posts on gaiatalent.com (WordPress, public `/wp-json/wp/v2/jobs`, 83 jobs on
20 Nov) and retypes most of them on greenjobs.ie. Destination-agnostic: it writes files a destination pulls (Cavuno's
recurring XML import, or our D1 via the Worker). Nothing is posted anywhere.

- Command: `python3 execution/gtm_client_workflows/greenjobs_redesign/gaia_feed_sync.py [--offline SNAPSHOT]
  [--board-jobs ie.json --board-jobs uk.json] [--out .tmp/gaia_feed] [--no-jev] [--save-fixture PATH]`.
  Board jobs = `scrape_greenjobs.py` output (full advert text matters for dedupe) or a GreenJobs RSS `.xml` with
  `--board-site` (RSS has no employer, so every match lands in review).
- Fetch: paginates `per_page=100` to `X-WP-TotalPages`, fails (exit 3) if rows ≠ `X-WP-Total`; four taxonomies
  (`job_location`, `job_category`, `job_type`, `job_sector`) read from their own endpoints. Honest UA, 20 s timeout,
  3 tries with backoff on 429/5xx.
- Record: `source_id` = `gaia:<wp id>` (stable), sanitised html (allow-list; no scripts, attributes, `javascript:`),
  dates in UTC, apply = mailto in the advert, else the job page URL (the page carries a Formidable application form;
  Gaia shows no public recruiter email). Gaia has no salary or closing date on any job (all 83 blank on 20 Nov).
- Mapping order (never guessed): sector = title keywords from `build_site.TAXONOMY` when the title names exactly one
  sector and does not contradict the Gaia terms, else the term dictionary `gaia_feed_mapping.json` (edit the JSON, not
  code); region = location term → county (aliases + Gaia towns), unless the advert's own `Location:` line excludes it;
  job type = term, unless the text says fixed-term / contract / N months. Conflicts and unmatched values go to Jev
  (`jev.choice` with a `none` option; Gaia's region options are Irish counties only); below `--jev-cut 0.6` →
  `review_queue.json` for Rashieda.
- Dedupe: auto-duplicate only on a copied advert by Gaia Talent (5-word-shingle containment ≥ 0.5); a same-title
  rewrite is ambiguous (Gaia runs same-title roles for several clients) and goes to Jev noul (≥ 0.8 dup, ≤ 0.2 not,
  between → review). One advert is one vacancy: a board advert copied from one feed job is not a duplicate of another.
  Both directions are reported: feed jobs already on a board (`on_board`) and Gaia board adverts missing from the feed
  (`dedupe.json` `board_only`).
- Outputs in `--out`: `feed.json`, `feed.xml` (id, title, description, location, region, category, type, salary, url,
  apply, date, updated, expiry, boards, status), `sync_report.json` (fetched, mapped deterministically / by Jev, queued,
  duplicates, new / updated / removed vs the previous run), `review_queue.json`, `dedupe.json`, `jev_cache.json`.
  Files are rewritten only when their bytes change and carry no wall-clock time; a no-change re-run is byte-identical
  (the report converges after the run that records the change). Gates (exit 3): 0 jobs fetched, a count mismatch, or
  more than `--max-removed-share 0.5` of the previous feed removed.
- Evals: `python3 execution/gtm_client_workflows/greenjobs_redesign/gaia_feed_eval.py [--no-jev]` scores E1/E2 on the
  hand-labelled fixtures in `tests/greenjobs_redesign/fixtures/gaia_eval/` (labelling rules inside `e1_labels.json`,
  `e2_pairs.json`) and writes `deliverables/greenjobs_migration_2026-11-06/build/feed/eval_report.md`. Jev answers are
  cached in `jev_cache_eval.json`, so a re-run is offline. No key and no cache → the Jev tier reads NOT RUN.
- Tests: `python3 -m pytest tests/greenjobs_redesign/test_gaia_feed_sync.py -q` (in `build/run_tests.sh`).
- Edge cases learned 20 Nov: Gaia's location term can contradict the advert (term Meath, advert Mullingar,
  Co. Westmeath; term Ennis, advert Dublin or Dundalk); job-type term "Permanent" on fixed-term roles; job_type
  taxonomy holds stray terms ("Land Acquisition"); board copies are often rewritten, so title + location alone
  over-merges (two live "Senior Town Planner" roles for different clients); RSS descriptions are truncated.

## Ops: redirects, DNS watcher, probe + service levels, metrics, backups, acceptance, reports (migration, 2026-11-20)

Scripts in `execution/gtm_client_workflows/greenjobs_redesign/ops/`, tests in `tests/greenjobs_redesign/ops/` (in
`build/run_tests.sh`, tier 4). Everything is offline or dry-run by default and tested without network or `.env`.
Scratch state (state files, outbox, ledgers, probe log, status page) lives in `.tmp/greenjobs_ops/` (`--state-dir`).
Sold scope (engagement record 2026-11-20 §2): the two boards. **The 8 network domains are optional** ("quoted
separately", P11): their forwards are prepared config only, every check on them is labelled `optional`, and they
never enter the go/no-go gate, the overall status grade, SLA figures or incidents.

- **Redirects** `redirects.py build [--live-ids d1_export.json] [--routes routes.json]` → `ops/generated/`
  `bulk_redirects.json` (Cloudflare Bulk Redirects list; recorded spelling + lowercase of every old path; sector
  domains 301 to `/sectors/<slug>/` on www.greenjobs.co.uk with subpath matching), `worker_redirects.json` (table for
  `ops/worker/`, routes `*/jobboard/*` and `*/browse-jobs/*`: ASP query strings, case/slash variants, retired job ids)
  and `redirect_coverage.json`. Facets map with `build_site.py`'s own vocabulary (TAXONOMY keywords via
  `assign_sectors`, region aliases via `resolve_regions`, `contract_of`, client names); no keyword → `/jobs/`.
  Every target is checked against `common.Routes` (static pages from `PAGES_FOR_SITEMAP` + `LANDINGS` +
  `/sectors/<slug>/`, `/jobs/<id>/` for live ids, `/jobs/?sector=&region=&type=&employer=` with known values); an
  unserved target aborts (exit 2). When the site engineer publishes the real route list, pass it as `--routes`.
  Before loading: re-run with `--live-ids` from a D1 export (default ids are the Sept snapshot, marked ASSUMED).
  20 Nov: 1,206 old URLs, 100% to a served page, 58.8% to a specific page or filter, 497 to board/home/employers.
  `crawl --live` measures the graded M2 after the switch (read-only GETs). Apex records on wastejobsuk.com and
  waterjobsuk.com do not exist today: add proxied records for apex and www when (if) those zones move.
- **Resend domains** `ops/resend_domains.py [--live] [--with-alerts]`: lists the GreenJobs Resend team's domains, adds the
  missing `send.greenjobs.ie` / `send.greenjobs.co.uk` in eu-west-1 (`alerts.*` only with `--with-alerts`, after Keith's
  email-plan answer), writes every domain's DNS records to `.tmp/greenjobs_resend_dns.json` for the Cloudflare zones.
- **Resend email status** `ops/resend_email_status.py [--id ID ...] [--to ADDR] [--limit N] [--out PATH]`: read-only
  GET of sent emails (id, created_at, last_event, to); never prints subject/body (sign-in codes live in the subject).
  Used as the delivery proof for staff sign-in codes (`qa/STAFF_SIGNIN_FALLBACK.md` §7).
- **Staff sign-in proof** `ops/staff_signin_proof.mjs --email ADDR --mode idp|pin|negative --out DIR --code-file PATH`:
  real browser sign-in to staging `/admin/` through Access (IdP "GreenJobs email code" or One-time PIN); the code is
  written to `--code-file` by whoever reads the inbox; only debanjan@prodcraft.fyi among staff without `--allow-staff`.
  Dry run by default; never re-creates a domain. Key: `GREENJOBS_RESEND_TOKEN`, else `RESEND_API_KEY` (cloud: proxy).
  2026-11-26: both `send.` domains created, status not_started until their records are in the zones.
- **Continuity check** `ops/continuity_check.py [--json] [--warn-days 30] [--ie-expiry YYYY-MM-DD] [--only ...]`: read-only
  sweep of everything that can lapse (CF token expiry + Access, RDAP domain expiry, served TLS certs via the HTTPS proxy,
  Resend `send.*` verified, greenjobs-ci billing annotation, R2 backup/monitor freshness >26 h / >3 h, Workers plan);
  OK/WARN/FAIL/UNKNOWN, exit 0/1/2. greenjobs.ie registration and the Workers plan are UNKNOWN by design (no .ie
  RDAP; subscriptions 403). 2026-11-30: the sandbox R2 keys get AccessDenied on greenjobs-backups (UNKNOWN).
- **Cloudflare zone copy** `ops/cf_zone_copy.py [--plan | --live --confirm-account-name NAME [--account-id ID] |
  --verify | --self-test] [--extra-records PATH] [--export-plan PATH] [--no-wildcard]`: copies the public DNS in
  `zone_inventory_2026-11-20.json` into Free zones on the GreenJobs Cloudflare account, DNS only (proxied=false).
  Nameservers are not moved, so live DNS is untouched and new zones stay `pending`. Default `--plan` is offline:
  per-zone records + count table, plan in `.tmp/cf_zone_copy_plan.json` (2026-11-26: 10 zones, 66 records).
  `--live` verifies the token (`/user/tokens/verify`; `cfat_` tokens `/accounts/{id}/tokens/verify`), needs exactly
  one account (else `--account-id`) whose name equals `--confirm-account-name`, reuses an existing zone (greenjobs.ie
  existed, pending, 0 records), creates a missing one (`type full`, `jump_start false`, plan never changed), then
  creates only missing records (key type+name+content, TXT compared joined), tagged with a `cf_zone_copy` comment.
  Never modifies or deletes; a type+name group holding a record not in the plan (or a CNAME clash) is printed as a
  CONFLICT, left alone, exit 1. 429/5xx: Retry-After, ≤4 retries, 30 s timeouts. `--verify` (read-only) prints
  expected/found/missing/extra, status and the two assigned nameservers per zone, writes
  `.tmp/cf_zone_copy_verify.json` (NS for the registrar email), exit 1 on a missing zone or record.
  `--extra-records` takes a list of `{zone,type,name,content,ttl,priority?}` or `resend_domains.py`'s export
  directly (relative names get `.<zone>`). Token `GREENJOBS_CF_TOKEN`, never printed; spend always 0.00 (ledger row).
  Extraction: only answers of the queried type; a query whose answers hold a CNAME is an alias chain (its A/MX are
  the target's); a CNAME name gets nothing else; apex NS/SOA skipped; MX split, dots stripped; TTL clamped 60-86400;
  dedupe. Edge cases: `renewablejobsuk.com` is NXDOMAIN, no zone. wastejobsuk/waterjobsuk answer every probed name
  (DKIM selectors, `_dmarc`, mail, ftp...) with one CNAME to the Strategies host and have no apex A: that is a
  wildcard, copied as one `*.<zone>` CNAME (`--no-wildcard` copies the 13 names singly). Sector MX/SPF stay at
  secureserver.net as found. `--self-test` asserts the rules on a synthetic inventory plus a fake API (pagination,
  429, name mismatch, idempotent re-run, conflict left alone).
- **DNS watcher** `dns_watcher.py`, every 10 min: DoH NS/MX/TXT for the 10 domains vs
  `zone_inventory_2026-11-20.json`. Target = NS on `*.ns.cloudflare.com` and MX + SPF identical. First arrival drafts
  one "done, checked" email to Diana into the LOCAL outbox only (`dns-done:<domain>`, never twice). MX/SPF drift → a
  local operator-alert draft per distinct drift and exit 2; 6 failed lookups in a row → alert draft. A failed lookup is
  never "moved". An approved mail change goes in `--baseline`, not by editing the inventory.
- **Post-cutover baseline (4 Dec 2026).** The parity baseline is `build/dns/LIVE_BASELINE_2026-12-04.json`, written by
  `dns_watcher.py --write-baseline <out> --reason "<why>"` (Cloudflare GET only; metadata: cutover 3 Dec, the deliberate
  `_dmarc.greenjobs.ie` p=none TXT of 2 Dec 18:52 UTC, commit db8ecc1c). Before writing it, MX/SPF/DKIM/DMARC were checked
  live against the 26 Nov file (unchanged except that DMARC record). The 26 Nov file stays as the rollback restore source
  (`BASELINE_PRE_CUTOVER`), never compared. Comparing against it after the switch made the monitors send a daily
  "all 10 domains differ" reminder. Proxied records: live must answer A with Cloudflare edge IPs only (`CF_EDGE_V4`); an apex
  CNAME is flattened (apex MX/TXT still checked); an SRV whose target is proxied answers `_dc-srv.<hex>.<name>`
  (accepted). Note: greenjobs.ie `_caldav/_carddav(s)` SRV still target the apex (cPanel ports 2079/2080), which now serves
  Pages, so CalDAV/CardDAV discovery on greenjobs.ie no longer reaches cPanel (not mail; flag to the operator).
  After any later approved DNS change: rerun `--write-baseline`, then `--parity` must exit 0, then commit.
- **Migration parity guard** `dns_watcher.py --parity` (`dns_parity.py`; run it on the 10-minute schedule during the
  move; needs `GREENJOBS_CF_TOKEN`, Cloudflare GET only, a non-GET raises): every name/type in
  `build/dns/LIVE_BASELINE_2026-12-04.json` (post-cutover; see below) plus every Cloudflare record, live on dns.google AND cloudflare-dns.com, vs
  the Cloudflare record set, and the Cloudflare set vs the baseline (both directions). Normalised: TXT strings joined
  (case-sensitive: DKIM/ACME), hosts lowercased without dots, MX `prio host`, SRV from Cloudflare's `data`; a CNAME
  name skips its other types; `*.zone` answers only names with no explicit record (a baseline name the wildcard now
  shadows is reported missing). Deliberate differences: `ops/dns_parity_exclusions.json` (scope missing_in_cf /
  greenjobs.ie source of truth (30 Nov): Hosting Ireland's own zone file (ticket 081720) is in `build/dns/HOSTING_IRELAND_ZONE_greenjobs_ie_2026-11-27.txt`; the Cloudflare zone equals it except localhost and send.* (Resend). Its 14 blog/DCV records are an exact-name `extra_in_cf` exclusion, so any other new record still alerts.
  extra_in_cf / values; each needs a reason): localhost.greenjobs.ie, the truncated `_<hex>` DCV CNAMEs, the rotating
  `_acme-challenge.greenjobs.ie` values, the Resend `send.*` records (a new record still empty at a resolver is a note,
  negative cache, not drift, until 48 h, then DRIFT). Per domain also: delegation (.com: Verisign RDAP; all: resolver NS) must equal exactly
  the old set or the Cloudflare pair (a mix or typo is DRIFT; the registry going back to old after Cloudflare is DRIFT at once, even while resolvers still cache Cloudflare; a partial `--domains` run keeps the other domains' streaks); zone status
  active/pending; www 200 (DRIFT on the 2nd consecutive failure; www.conservationjobsuk.com cert mismatch is
  pre-existing); apex HTTPS info only (bare greenjobs.ie/.co.uk and sector apexes reset before the move;
  wastejobsuk/waterjobsuk no apex A); apex MX + SPF = baseline. Lookup errors are UNKNOWN, DRIFT after 3 runs. One line
  per domain, state `.tmp/greenjobs_guard/parity_state.json`, exit 2 on drift; missing token or API failure is DRIFT.
  `--self-test` (offline, also `tests/greenjobs_redesign/ops/test_dns_parity.py`): wrong MX, missing record, TXT split
  (no alert) vs different TXT, wildcard name (no alert) vs wrong target, exclusion, extra record, mixed NS, www streak.
  Rollback triggers and old nameservers: `deliverables/greenjobs_migration_2026-11-06/ROLLBACK_RUNBOOK.md`.
- **Sending is hard-disabled (operator rule 2026-11-26)**: nothing is ever sent, drafted to Gmail or posted by code;
  reports go to the operator in chat. `notify.Notifier(send=True)` raises `SendingDisabled`; `--send` on
  `dns_watcher.py`, `uptime_probe.py` and `metrics.py` exits 3 before any network call. `notify.py` keeps the outbox
  (local JSONL drafts) only; its Resend path, template approvals and cap are dormant and must not be re-enabled without
  the operator's word.
- **Ask linter** `ask_lint.py DRAFT [--as-of ISO]` (run before `/redteam` on every client email): reads
  `deliverables/greenjobs_migration_2026-11-06/CLIENT_STEPS.json` (rows id, step, scope, owner, status todo/done/answered/n-a,
  evidence, date, trigger AND-groups) and flags, with the quoted sentence, any ask matching a step already done or answered
  (exit 1). Quoted thread text dropped; acknowledgements ("thanks for", "already", "ignore") are not asks; numbered
  items under an ask ending in ":" inherit it; "123 Reg/123-reg" and "step one/two" normalised. `--as-of` judges a
  sent email by the register at its send time. Born 26 Nov: the client was asked to redo Step 1 and add a card for R2.
  Update the register the moment a step is done. `--self-test` replays that bad draft and the 15:40 reply against
  the frozen register `tests/fixtures/greenjobs_client_steps_2026-11-26.json` (26 Nov ~16:00, before 123 Reg Step 2
  was done), so live register updates never break it; `test_ask_lint.py` also checks the live register (a 123 Reg
  Step 2 ask is now flagged; answered questions such as banner end dates and form routing block re-asks).
- **Probe + service levels** `uptime_probe.py --live` (`--send` refused), every 5 min: 20 hostnames must end on 200 at the
  canonical host (sector domains on their sector page), MX/SPF vs inventory, and per board the sev-1 posting checks
  (`/admin/` not 5xx/404, `GET /api/jobs` 200, `OPTIONS /api/apply` 2xx). `incidents.py` opens one incident per
  failing core check and alerts at once: sev-1 (posting outage) respond within 4 h, sev-2 within 1 business day
  (Proposal :92/:137); `incidents.py ack <id>` records the response. SLA1 = 99.9% monthly uptime, SLA2 = responses
  on time; both on the status page and in the overall grade. The monthly client report states uptime as a measured
  figure only, with no "agreed" target (2026-11-24: the contract makes no uptime commitment).
- **Daily metrics** `metrics_daily.py` (workflow `greenjobs-metrics`, 00:47 UTC, read-only D1 SELECTs + `/api/stats`): runs
  `metrics.py` on a temporary export and adds uptime, apply, email, sign-in and live-jobs-vs-stats; targets with their
  written source in `metrics_targets.json` (null = none written, recorded only). A missed target, a failed read or an
  unmeasured `required` metric (M3, M8) fails the run and sends one Telegram alert. `report_only` metrics (M6: the Gaia feed is
  off and was never promised) show a missed target and a warning but do not fail the run; a failed read still does. Artifact: numbers and statuses only.
  M3 here is the Worker's 10-minute check of the 4 board pages, not §4's 5-minute probe of all 10 domains.
- **Metrics** `metrics.py [--inputs DIR]` (`--send` refused), daily: SLA1-2, M1-M11 (SYNTHESIS §4 thresholds), B1 backup age
  (≤26 h PASS, ≤48 h WARN), B2 restore drill (passed within 92 days), NET1 (optional domains, INFO), CPO1-4 and
  CDO1-4 (INFO: no §4 threshold). A missing input is UNMEASURED with value null; `metric()` forces that, so nothing
  unmeasured can show PASS or a number. M3/M4/SLA1 are graded only after 24 h of probes; M4 needs the test mail too.
  Writes `status.json` + `status.html` (operator only, `noindex`, phone-width) and one red alert per metric per day.
  Inputs (all optional) in `--inputs`: `d1_export.json` `{"tables": {table: [rows with D1 column names]}}`;
  `reconciliation.json` `{exported:{type:n}, imported:{type:n}, sample_field_diffs, fields_exported, fields_migrated}`;
  `mail_test.json {sent, arrived}`; `visibility_probe.jsonl {job_id, created_at, visible_at}`;
  `staff_checkin.json {month, minutes}`; `link_check.json` / `jsonld_check.json {checked, valid}`;
  `alert_sends.jsonl {site, sent_at, consent_marketing, opened_at}` (unknown consent counts as a breach);
  `search_console.json {baseline:{indexed, clicks}, current:{...}, weeks_since_switch}`;
  `gdpr.json {erasure_requests:[{received_at, closed_at}], archive_access_entries, unsubscribes_exported, unsubscribes_carried}`.
- **Client measures (dashboard contract)**: `metrics.py` also writes `measures_ie.json` / `measures_uk.json`, shape
  fixed by `ops/measures.schema.json` (schema_version 1): `{schema_version, site, as_of, measures: {live_jobs,
  jobs_posted_30d, applications_7d, applications_30d, applications_per_job_30d, alerts_sent_7d, alerts_opened_7d,
  live_duplicates, expired_still_showing, staff_minutes_month}}`. `GET /api/stats?site=ie|uk` serves the object
  unchanged (another engineer adds the endpoint); the board dashboard's "Measures to come" tiles read it and render
  null as "coming". Adding a key bumps schema_version and the schema file in the same commit.
- **Backups (P8)** `d1_backup.py --live`, daily outside 09:00-17:00 UTC (the export blocks D1 queries while it runs,
  about 1-2 min at 2 GB): lists the LIVE tables (`sqlite_master`, minus `_cf_*`, `sqlite_*`, `d1_migrations`) and
  counts each, `wrangler d1 export --remote`, gzips the dump and uploads `d1/<date>.sql.gz` to GreenJobs' R2 bucket
  (`GJ_BACKUP_BUCKET`, default `greenjobs-backups`); the row records `bytes` + `sha256` of the uploaded .gz,
  `raw_bytes`, `counts` and `schema_tables_absent`; once per day (skip if done, a legacy `d1/<date>.sql` counts).
  Capacity (16 Dec): `wrangler r2 object put` refuses a file over 300 MiB. Under 85% of that the dump is one object;
  from 85% it goes up as fixed 100 MiB parts `d1/<date>.sql.gz.<sha12>.part-NNNN-of-MMMM` in the same bucket, each
  read back and compared (size + sha256), then `d1/<date>.sql.gz.manifest.json` last (whole-file sha256, part list,
  counts); a backup without a manifest is not a backup. `GJ_BACKUP_PART_BYTES`, `GJ_BACKUP_LIMIT_MARGIN` (0.15);
  40 parts max (4,000 MiB). Exit 1 + alert: a failed part or manifest (falls back to the single object while it
  still fits, row `degraded`), size within the margin of the parts capacity, or over it (nothing uploaded). The run
  prints `bytes= sha256= upload= manifest_sha256=` (the runner's backup_log does not persist). Nothing is deleted.
  Restore: `d1_restore_drill.py` tries the single object first, the manifest only when that key does not exist;
  `--key K --expect-sha256 HEX` anchors a drill to the job-log checksum. Tests: `ops/test_backup_parts.py`.
  Fail loud: table list empty/unparseable, under 50% of schema.sql's tables or over 3x their count (wrong
  database; the error quotes the counts and up to 5 non-schema names), an OSError while gzipping or deleting the raw
  dump (failure row, email-scrubbed via `dpa_guard.scrub`, exit 1), or the .gz over wrangler's 300 MiB
  `r2 object put` limit (never truncated). Early warning: a .gz at >= 85% of that limit still uploads and exits 0, but
  the row gets `size_warning` {bytes, percent, limit_bytes} and one `WARNING:` line prints (a `::warning::`
  annotation under GitHub Actions); it pages no one, because `greenjobs_backup.yml` alerts Telegram only on failure. `d1_restore_drill.py --live`, quarterly: restores the
  newest backup (gunzips a .gz) into a fresh `greenjobs-drill-<date>` database, counts the tables the backup recorded,
  checks restored ≥ recorded, deletes only that scratch database. `--sqlite DUMP[.gz]` runs the same check offline
  (replays with `PRAGMA foreign_keys=ON`, as D1 does). Edge case (2-13 Dec, no good backup for 12 days): counts came
  from schema.sql, which gained `job_auto_closures` before prod had it ("no such table" every night), and the raw
  export (2.03 GB) is over the 300 MiB put limit; gzip gives 288 MB (about 8% headroom: past 300 MiB the next step is
  a multipart upload over R2's S3 API).
  Needs `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID`. Edge case (28 Nov): `wrangler d1 export` writes tables in
  sqlite_master order, so `jobs` (rebuilt by a migration) comes after its child tables and a raw dump fails in an empty
  D1 with `no such table: main.jobs` (even under `defer_foreign_keys`). `ops/d1_dump_order.py --in DUMP --out OUT
  [--force]` rewrites it parents-first (FK topological order, ties in original order; PRAGMAs, then each CREATE TABLE
  + its INSERTs, then sqlite_sequence, then indexes/triggers/views; every statement once; already-ordered = byte-identical;
  streamed, no network); exit 1 on an FK cycle, an INSERT with no CREATE, or a parse error, 2 usage / OUT exists.
  The drill reorders before every replay.
- **Acceptance (P17)** `acceptance_check.py [--date]`, daily after `metrics.py` for the 10 working days from Thu 3 Dec
  (to Wed 16 Dec): grades every item of `ops/acceptance_list.json` from the day's status, probes, measures and the
  operator's dated `acceptance_evidence.json` (`{"A3": {"2026-12-03": {"ok": true, "note": "..."}}}`); no
  evidence = UNMEASURED. History in `acceptance_history.json`, one entry per date. The list is derived from the
  9 Nov plan and the 30 Sep proposal: reconcile it with the contract's acceptance list before 3 Dec.
- **Reports (renderers only, never send; outward text goes through /redteam)**: `keith_weekly.py --next-step TEXT`
  (5 lines: red items, applications, alerts sent, staff hours, next step) and `monthly_report.py --month YYYY-MM
  --changes FILE` (uptime, traffic from `traffic_<month>.json`, applications, posting routes, needs attention, what
  changed). Both read the same measures and status; a missing figure prints "not measured yet".
- **Handover pack (P19)** `ops/test_register.py [--run] [--out FILE]` generates `deliverables/greenjobs_migration_2026-11-06/handover/TEST_REGISTER.md`: every test under `tests/greenjobs_redesign/` grouped by promise P#, the run command, and the last result (`--run` executes the current `build/run_tests.sh` and each covered file; list-only otherwise). Which files count as part of the suite is read from `run_tests.sh`. The written pack (`RUNBOOK.md`, `ACCOUNTS.md`, `SOURCE.md`) sits beside it; update them when a command or an account changes.
- Edge cases: `renewablejobsuk.com` is NXDOMAIN, the real domain is `renewableenergyjobsuk.com`; Cloudflare Bulk
  Redirects cannot match query strings (the Worker takes them); a probe row with a lookup error is `ok: null` (never a
  pass); the redteam hook blocks shell commands that mention the mail API host, so run the committed scripts directly.

## Changelog

- 2026-11-20 (ops): redirects (bulk list + Worker table + M2 coverage), DNS watcher, uptime/posting probe with incidents and service levels, metrics runner + status page + client measures object, daily D1 backup + restore drill, 10-day acceptance checks, weekly and monthly report renderers; network domains marked optional.
- 2026-12-09 (monitor): `ops/go_live_monitor.py` gains the `employer_scope_gap` check (cross-site employer login with no scope on the sign-in site; state key `employer_scope_to`); a dead clause removed.
- 2026-12-16 (backup capacity): the .gz reached 288,315,603 bytes, 91.7% of wrangler's 300 MiB put limit; `d1_backup.py` now uploads verified parts + a manifest from 85%, `d1_restore_drill.py` reassembles and checks them; single-object backups restore unchanged. No new provider, credential or delete.
- 2026-12-14 (backup): `d1_backup.py` counts the live tables (not schema.sql's list) and uploads a gzipped dump `d1/<date>.sql.gz` with a 300 MiB guard; `d1_restore_drill.py` reads .gz and counts the recorded tables. First good backup since 1 Dec: `d1/2026-12-14.sql.gz`, 288,266,373 bytes, sha256 re-checked from R2.
- 2026-11-28 (backup/restore, f4a5c32): new `ops/d1_dump_order.py` (parents-first reorder of a D1 export); `d1_restore_drill.py` reorders before replay and its `--sqlite` check runs with foreign keys ON; `import_rehearsal.py --remote-d1` reorders before its restore and records `load_error_shape`.
## Classifier, D1 import, review queue, employer posting (migration, 2026-11-20)

Scope per the engagement record (`deliverables/engagement_record_2026-11-20/RECORD.md` §2): candidate import only of
the records Keith chooses; employer self-posting is phase 2; the Gaia feed was never promised. So all three are built,
tested, and OFF by default. Migration `build/d1/migrations/0003_classifier_feed_review_employers.sql` (additive, new
tables only) must run before any of them; statements live in `build/d1/upserts_0003.sql` = `platform_worker/src/sql_0003.js`.

- **Classifier** `execution/gtm_client_workflows/greenjobs_redesign/job_classifier.py`: imports `build_site.py`
  (`assign_sectors`, `loc_class`, `resolve_regions`, `workplace_of`, `contract_of`, `canon_type`), adds a sector
  confidence (0 on assign_sectors' fallback; 0.45 + 0.30 title hit + 0.25 x margin), takes an upstream hint (Gaia
  dictionary/Jev, Strategies labels mapped through the taxonomy). Below the cut 0.6, a hint conflict, an unmappable
  sector or (feed only) an unfrozen taxonomy -> `needs_review`, suggestions kept, never a guess. Vocabulary: the frozen
  `platform_worker/src/taxonomy.json` when present (tolerant shape: names or `{name, aliases}`; malformed = exit 2),
  else `build_site.TAXONOMY` marked not frozen. Optional Jev (`--jev`), cached; any failure stays queued.
- **Gaia feed -> D1** `gaia_d1_sync.py --feed feed.json | --once [--offline SNAPSHOT]` -> `--emit-sql` / `--emit-json` /
  `--post URL` (bearer `BUILD_TOKEN`). Ids `{site}:gaia:<wp id>` (`source='feed'`, `source_id='gaia:<wp id>'`); review
  jobs are `draft` with a `job_review` row (`hold=1`); E2 duplicates become `job_links`, not jobs; E2 `queue` pairs are
  reviewed as possible duplicates; jobs gone from the feed are closed (never deleted, never reopened); a staff review
  decision is never overwritten. Gates (exit 3): empty feed, every job rejected, API non-200. Live: `--post --live` needs
  `GAIA_FEED_ENABLED=1` here AND `FEED_IMPORT_ENABLED="1"` on the Worker; the Worker also refuses a batch that would
  close more than `IMPORT_MAX_CLOSE_SHARE` (0.5) of open feed jobs. Cron later: `--once` every 10 min.
- **Review queue** `/admin/review` (staff): Approve = suggested sectors, Change & approve = 1..3 active `taxonomy_terms`.
  A held job goes live; a closed job never does; a decided review is final.
- **Strategies import** (`strategies_import.py`): jobs are classified (`sectors_json`, `job_type`, plus `job_facets` and,
  when unsure, a `job_review` row with `hold=0` — the job stays live) and only LIVE jobs are emitted (`--include-closed`
  to override). Recruiters -> employers as before. Candidates / profiles / applications: `--emit-sql` refuses without
  `--candidate-config` (Keith's choice: `reports`, `active_since`, `registered_from/to`, `categories` (needs
  `--profiles-csv`), `fields` (default names, headline, sectors, preferred region; phone / home location / cover note
  only if listed)). Only consented rows: no explicit 0 in Consent or Marketing and at least one 1. Jobs By Email ->
  `alert_subscriptions` `pending` under the same rule (join on CandidatePK via `--candidates-csv`). Sniff mode unchanged.
- **Employer self-posting** (phase 2, `EMPLOYER_POSTING_ENABLED="0"` = 404): Access JWT + `employer_accounts`
  (email -> employer row of that site, `expires_at` = contract end). Own jobs only (another employer's: 403), only on
  boards with a mapping; staff see all. Staff post for CHM Recruit and Mattinson in `/admin/` on 3 Dec.
- Tests: `tests/greenjobs_redesign/test_d1_classifier_import.py` and `platform/feed_review_employer.test.mjs` (both in
  `build/run_tests.sh`; the node test also proves the Python SQL and the API write identical rows).
- Learned: JSON written to D1 must be compact (`strategies_import.cjson`, = `JSON.stringify`) or the Python and Worker
  writers disagree byte-wise and the change-guarded upserts bump versions on every run.

## Changelog

- 2026-11-20 (classifier / D1 import): `job_classifier.py`, `gaia_d1_sync.py`, migration 0003, `/api/admin/import`, `/admin/review`, `/api/employer/*`; Strategies import live-only jobs, classified; personal data and Gaia feed and employer posting off by default (engagement record §2).
## Release pipeline (2026-11-20)

Nothing reaches GreenJobs' production unchecked: CI -> staging (deploy + smoke) -> gated promote -> auto rollback.
Code `execution/gtm_client_workflows/greenjobs_redesign/deploy/` (`release.py`, `smoke.py`, `environments.json`,
`stage.sh` / `promote.sh` / `rollback.sh`); names, secrets, gates and known gaps in `deploy/ENVIRONMENTS.md`.

- Goal: every Worker / D1 / board change is tested, deployed to staging, smoke-tested there, and promoted only
  as that exact sha, with the previous production versions recorded and restorable in one command.
- Inputs: a commit on main; GitHub environments `staging` and `production` holding the secrets named in
  ENVIRONMENTS.md (never valued in the repo).
- Tools/Scripts: workflows `.github/workflows/greenjobs_ci.yml`, `greenjobs_cd_staging.yml`,
  `greenjobs_promote.yml`; `release.py` (stage / promote / rollback / unroute / record-smoke / verify-promotable /
  seed-sql / check-config [--golive] / scan-secrets); `smoke.py`.
- Outputs: per run `deploy_record.json` + append-only `ledger.jsonl` + `summary.md` (sha, Worker version id,
  Pages deployment ids, D1 migration level, previous versions, D1 bookmark, backup object, smoke, rollback,
  times), uploaded as the `greenjobs-<env>-ledger-<sha>` artifact and written to the job summary.
- Steps:
  1. CI (`greenjobs-ci`): secret scan, workspace SAST, `node --check`, `check-config`, then `run_tests.sh`
     and `pytest tests/greenjobs_redesign/smoke`.
  1b. Before dispatching a staging run for a `release/*` branch: dispatch `greenjobs-ci` on that branch (the gate
     needs its own green run for the exact sha; run 52726797792, 30 Dec 2026, stopped without one after a full smoke
     PASS), then `python3 deploy/release_preflight.py ... --require-ci` AND
     `python3 deploy/journeys_on_release.py --sha <release sha>` (about 40 s, offline). The journey tests live on main
     and are laid over the release only inside the staging run; release CI and the preflight never run them (run
     52459121029, 29 Dec 2026, could not pass for that reason). A journey fills forms like a person: call
     `typingTime(s)` before every submit of a sign-up, sign-in or company form.
  2. CD (`greenjobs-cd-staging`, CI green on main): `release.py stage --execute`, `smoke.py --mode full`,
     `record-smoke`, artifact.
  3. Promote (`greenjobs-promote`, manual, required reviewer): input the sha; `verify-promotable` against the
     staging artifact; `release.py promote --execute` (previous versions, D1 export to the client's R2,
     migration gate, migrate, Worker, boards); `smoke.py --mode read_only` (canary off by default); on failure
     `release.py rollback --execute` and smoke again.
  3b. Erase-route negative probes (`smoke.py check_erase_route_guarded`, release 4b26384; body names nobody,
     preview only, never a confirm_token, so it can never reach apply):
     - `erase_refused_unauthenticated[<site>]` (every mode, prod read_only included): anonymous POST
       `/api/admin/candidates/erase` on the Worker host (and the admin host where different) must get 401/403 or a
       302/303 to the Cloudflare Access login; 404 = route absent, PASS "absent"; 2xx, other 3xx, 5xx, network = FAIL.
     - `erase_refused_service_token[<site>]` (mode `full` only): smoke service token on the admin host, with
       same-origin Origin + fresh uuid4 Idempotency-Key, must get 403 `{"error":"forbidden"}` (staff gate) or 404
       absent; 403 with another code = "staff check not reached" FAIL; anything else, or a missing token, FAILs.
  3a. Staging-evidence gate (operator 15 Dec, replacing the 10 Dec 97/97 count gate; nothing skipped, no override
     added): every case in `tests/greenjobs_matrix/cases.json` carries `phase` + `phase_reason`: `pre_deploy` (92;
     must PASS on staging before promote) or `production_only` (5; verified right after deploy). cd-staging runs
     every matrix runner (`matrix_run.py --needs` live_ro / live_signin / ci / live_write) and
     `deploy/release_count_gate.py build-evidence` -> artifact `greenjobs-staging-evidence-<sha>`. Promote downloads it
     and `release.py promote --staging-evidence <json> [--staging-env] [--evidence-max-age-h 24]` refuses (exit 3)
     with a named class: missing / failed / incomplete / stale / sha / env / artifact / unverifiable. A pre_deploy case
     without a runner is FAIL; NOT-BUILT and EXPECTED-FAIL never count as PASS. After deploy the smoke step runs
     `matrix_run.py --env live` on the production_only ids and `release_count_gate.py post-deploy`; FAIL -> rollback.
     Release integration (15 Dec): (i) tooling/payload separation: both workflows run trusted tooling from a main
     checkout in `_gate/` and pass the release sha's checkout as `--payload-dir .` (`GREENJOBS_PAYLOAD_DIR`);
     artifact identity, git_sha, builds, migrations and seed read the payload; protected tooling on a release branch
     must be byte-identical to a main-committed version (`release_branch_gate.py` rule 3). (ii) Evidence discovery:
     `release_count_gate.py find-staging-run --sha --artifact --repo` lists artifacts by exact name (paginated
     per_page=100), then trusts only a successful `greenjobs_cd_staging.yml` run in this repo that is a
     workflow_run on `release/**` at the sha or a workflow_dispatch from main (never `gh run list --commit`: a
     dispatched run has main's head_sha); promote also checks the evidence run_id matches. (iii) `cloud_release.sh
     promote` is unsupported (exit 3); `greenjobs_promote.yml` is the only production path; `cloud_release.sh
     recover` replaces the old intent-recovery branch. (iv) Every promote attempt is recorded: `release.py
     record-smoke --promote-outcome failure|cancelled --sha --env` (status fail, `promote_failed`, `partial`,
     `rolled_back`; a refused promote gets a `status: refused` record), then rollback if anything deployed, R2 push,
     and a final alert step that fails loud. (v) Promote failure paths (15 Dec, D1-D5 fixed;
     `tests/greenjobs_redesign/drill/PROMOTE_FAILURE_PATHS.md`): the job first pulls `lkg.json` and
     `promotion_intent.json` from R2 into `$LEDGER` (no lkg.json = stop, run once with `bootstrap_lkg: true`: a
     protected bootstrap that writes the first LKG from live production, refuses if one exists, never deploys);
     record-smoke never claims a rollback before one ran (smoke/post-deploy-gate fail after a deploy = `rolled_back:
     null`, `rollback_pending: true`); a successful `rollback` reverts lkg.json to the intent's previous LKG (only if
     lkg.json names this run) and marks the intent `rolled_back`, persisted to R2 (a failed persist fails loud), so the
     next promote is not refused; a failed rollback leaves both untouched (`recover` is the path); the rollback step
     also runs on cancel / job timeout once promote started, and a failing post-rollback smoke fails the step.
     Contract and recoveries: CUTOVER_RUNBOOK.md section 7. Tests:
     `tests/greenjobs_redesign/test_staging_evidence_gate.py` (+ legacy `test_release_count_gate.py`),
     `tests/greenjobs_redesign/test_release_integration.py`.
  3b. Cloud route (operator 8 Dec, option 2; GitHub Actions has no Cloudflare secrets and the proxy blocks
     writing them): `deploy/cloud_release.sh stage` from a Claude cloud session (15 Dec: `cloud_release.sh promote` is
     refused, exit 3; promote only through `greenjobs-promote`; `cloud_release.sh recover` finishes an interrupted
     promotion's R2 intent). Same steps as 2 and 3; release.py allows it only when `CLAUDE_CODE_REMOTE=true`, `--sha` = live
     origin/main = local HEAD and the tracked tree is clean (hook-written brain observations are stashed for the
     run). Stage targets `staging-gj` (standing order); promote pulls that env's R2 record. Token map:
     staging-gj `CLOUDFLARE_*` (mapped to `GREENJOBS_STAGING_GJ_CLOUDFLARE_*`); production and the R2 ledger
     `GREENJOBS_CF_TOKEN`, account 6b0991735e0b119bf486ac8a99291402. greenjobs-ci must be green on that sha first.
     Stage pushes whatever record exists to R2 even on failure (workflow `if: always()` parity). In a cloud
     session a spoofed `GITHUB_ACTIONS=true` is ignored: the origin/main checks always apply.
     Smoke credential (15 Dec, MISTAKES_LEDGER 22): `stage` needs `GREENJOBS_SMOKE_ACCESS_CLIENT_ID/SECRET_STAGING_GJ`
     and refuses (exit 2) without them. It never rotates by default: the 8 Dec per-run rotate of token
     89e14512-... (MISTAKES_LEDGER 14) invalidated the GitHub staging-gj pair, about 50 times in 7 days. A
     deliberate rotate needs `GREENJOBS_ALLOW_STAGING_TOKEN_ROTATE=89e14512-6005-4bfa-8f6e-3b243db08595` (exact
     id; the same opt-in guards editor_journey_staging.mjs); test drill/test_staging_token_no_rotate.py. Cloudflare
     error 971 (account throttle) is transient: rotate, R2 push and R2 pull retry at 60/120/240/480 s, never wait for a human
     (MISTAKES_LEDGER 15). Run from a detached `origin/main` checkout and commit nothing during the run.
  3c. Staging posting journey (9 Dec, P0, J1-POST-001 class; run after `stage`, before `promote`):
     `node tests/greenjobs_redesign/staging/editor_journey_staging.mjs` (cloud session, `CLOUDFLARE_API_TOKEN` +
     `CLOUDFLARE_ACCOUNT_ID`). Real Chromium posts a "QA journey test - delete" job to IE+UK (EUR, salary
     from/to) through the console, types/bolds/undoes/lists in the description editor, checks both public job
     pages (paragraph gap, bold, list, € on UK too) and Edit-from-the-bottom scroll, then always closes the
     jobs (410). Rotates the staging-only token like `stage` (memory only), so it exits 3 while a
     `cloud_release.sh` runs. The service token cannot load `/admin/` (staff only), so the console shell
     comes from this checkout's build and every API call goes to staging. Exit 0 = all PASS (~25 s).
  4. Rollback by hand: `deploy/rollback.sh --record <deploy_record.json>` prints, `--execute` runs. If the
     record says `previous.first_deploy = true`, rollback.sh runs `release.py unroute` instead (production
     only; dry-run by default): it deletes only this Worker's routes on the two production zones (zone must be
     in the configured account; paginated route lists refuse), so every path falls through to the Pages sites.
     Worker, secrets, crons and D1 stay; re-route with `promote` of a fixed commit.
  5. Before the switch: `release.py check-config --golive` (production only, exit 2 lists each empty go-live var:
     MAIL_FROM, APPLY_INBOX_IE/UK, STAFF_EMAILS, ACCESS_AUD, LIST_FROM_IE/UK; also refuses MAIL_PROVIDER "none").
  5a. Production Access (30 Nov): `python3 execution/gtm_client_workflows/greenjobs_redesign/ops/access_setup.py [--live]` creates or checks ONE self-hosted app "GreenJobs staff console" on /admin and /api/admin of the 4 production hosts with ONE allow policy = production STAFF_EMAILS (dry run by default, exit 1 = change needed, 2 = Access off or token lacks Access permissions); it prints ACCESS_TEAM_DOMAIN and ACCESS_AUD for `[env.production.vars]`. Prereq (operator, dashboard): Zero Trust onboarding on GreenJobs' account (team name, Free plan; Cloudflare still asks for payment details on Free but does not charge) and the GreenJobs token gains Access: Organizations Read + Apps and Policies Edit. Production STAFF_EMAILS = operator + diana@ + rashieda@greenjobs.ie; APPLY_INBOX_IE/UK = rashieda@greenjobs.ie (last resort after job apply_email and the company-profile email).
- Edge cases: `--execute` needs `GREENJOBS_RELEASE_TARGET=<env>`, no `REPLACE_` placeholders, HEAD = sha;
  destructive migrations (DROP / DELETE / RENAME / TRUNCATE; 0001 is one) need `--allow-destructive` and a
  D1 Time Travel bookmark first (2026-11-24: promote no longer runs `d1 export` on the GitHub runner, because
  GitHub is not a DPA sub-processor and no member data may leave Cloudflare; the bookmark is the restore point,
  and daily R2 backups are `ops/d1_backup.py`'s job); D1 is never auto-restored (Time Travel restore is
  printed for a human); a first production deploy (wrangler `deployments status` answers "does not exist",
  code 10007 only) is recorded as `previous.first_deploy = true` instead of failing; `rollback` refuses such a
  record (exit 3, status `rollback_impossible`) and names `unroute`;
  staging seeds public jobs only (`assert_seed_safe`); smoke write checks use per-run idempotency keys and
  always close the jobs they opened. The workspace redteam-gate hook blocks running `release.py` /
  `stage.sh` from a dirty tree in a Claude session: test through `pytest tests/greenjobs_redesign/smoke`.
- Exit criteria: CI green; staging record shows smoke `pass` (mode full) for the sha; production record shows
  smoke `pass` or `rolled_back: true` with the after-rollback smoke attached (`rollback_pending: true` with
  `rolled_back: null` means no rollback finished: act on it).

## Changelog

- 2026-11-20 (release pipeline): staging + production wrangler envs, CI / CD-to-staging / gated promote
  workflows, `deploy/release.py` (ledger, backup-before-migrate, rollback), `deploy/smoke.py`, 47 offline tests.
- 2026-11-28 (release pipeline, b77bc3d): first production deploy recorded as `previous.first_deploy`; new
  `unroute` command (rollback.sh uses it for a first-deploy record; `rollback` refuses one); `check-config --golive`.
- 2026-11-30 (staging-gj): a second staging target in GreenJobs' OWN account (`environments.json` `staging-gj`,
  `kind: staging`, account id pinned; wrangler `[env.staging-gj]` / `[env.staging-gj-uk]`; workers.dev + pages.dev
  only), so the switch-day promote needs nothing from ProdCraft's account. Run it with
  `GREENJOBS_STAGING_ENV=staging-gj GREENJOBS_RELEASE_TARGET=staging-gj bash deploy/stage.sh --execute`.
  No Access on that account until it is enabled: smoke mode `full_no_access` (admin write flow recorded
  SKIPPED-no-access; admin fail-closed probes must pass) and promote accepts it only with
  `--accept-no-access-staging` (the production record notes `admin_checks: skipped_no_access`). Once Access is
  on: fill the `ACCESS_*` vars, set `access`/`smoke_mode` back to full (check-config ties them). Resource ids:
  deploy/ENVIRONMENTS.md "Staging in GreenJobs' account".

## Strategies export bot (migration, 2026-11-20)

2026-11-26: login verified live on greenjobs.ie: admin form is `/jobboard/admin/adminLogin.asp` with fields
`strUsername` / `strPassword` (config updated). The site answers 403 to non-browser User-Agents; the bot's UA passes.
`--live --discover` now runs before the DPA marker exists (it saves page structure only, never member data); every
data download still refuses without `.tmp/greenjobs_dpa_signed.json`.

2026-11-26 (discover, both sites identical): `/jobboard/admin/downloadPage.asp`, form `frmDownloadPage` → `download.asp`,
radio `radDownloadType` R=Recruiters, C=Members registration, CA=Members profile, J=Jobs (All), JBE=Jobs By Email,
JA=Job Applications; dates `dtStartDate`/`dtEndDate` (format unconfirmed, no page hint); config still `verified: false`.

Contract PDFs: `ops/render_contract_pdf.py SRC.md OUT.pdf --title "..."` renders the agreement or DPA Markdown to A4
with Chromium (headings kept with content, unsplit signature blocks, empty header rows dropped).

Promise P16: every Strategies export is in GreenJobs-owned storage before the sites go off (Sun 6 Dec 2026). The bot
follows Strategies' own instructions (admin → Download Reports → report type → date fields → Download → CSV, per type,
per site, a few months at a time). Code: `execution/gtm_client_workflows/greenjobs_redesign/strategies_export_bot.py`;
page flow (URLs, field names, option labels): `strategies_export_config.json` next to it.

- Command: `python3 execution/gtm_client_workflows/greenjobs_redesign/strategies_export_bot.py --out DIR [--r2]
  [--live] [--sites ie,uk] [--reports recruiters,candidates,profiles,jobs,applications,alerts] [--months 3]
  [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--pace 3] [--admin-totals FILE] [--code-file PATH] [--evidence FILE]`.
  `--evidence` (2026-11-27) writes a counts-only copy of the M1 reconciliation (whitelisted keys; a value that is not
  a number or short label, e.g. one with `@`, exits 3 and writes nothing; `source` is `live` or `offline`
  for `--reconcile`); acceptance P16 scores
  `deliverables/greenjobs_migration_2026-11-06/qa/evidence/export_reconciliation.json` (PASS only when all 12 site x
  report lines MATCH with every window done, from a live pull). Without `--live`
  it is an offline plan (window count, env names set or missing, manifest state); nothing is contacted. No paid API.
- Credentials: env `STRATEGIES_USER_IE` / `STRATEGIES_PASS_IE`, `STRATEGIES_USER_UK` / `STRATEGIES_PASS_UK`, held in
  memory only and redacted from every line printed. Emailed login code: env `STRATEGIES_CODE_IE` / `_UK`, else
  `--code-file PATH` (the operator writes the code into it; polled up to `--code-wait 600` s, read once, deleted),
  else a hidden stdin prompt on a terminal, else exit 2 naming the env var.
- Destination (DPA guards below): `--out DIR` is refused unless it is inside this run's `$GJ_RUN_DIR` (`--discover`, which
  holds no member data, may use any dir outside a git checkout and `.tmp`); and/or
  `--r2` (env `R2_BUCKET`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_ENDPOINT` or `CLOUDFLARE_ACCOUNT_ID`;
  keys under `--r2-prefix strategies_export/`, SigV4 from `prodcraft_medspa/preview/r2.py`). R2-only runs stage in a
  system temp dir that is deleted. Layout: `<site>/<report>/<start>_<end>.csv` (`all.csv` for Jobs By Email, which has
  no date filter), `manifest.json`, `reconciliation.{json,md}`, `discover_<site>.json`.
- Per window: submit the report form with the parsed hidden fields, stream to `.part`, refuse HTML (re-login once,
  then exit 3), retry transport errors and short bodies 3x with backoff, check the header row equals
  `build/import/REAL_HEADERS_2026-11-19.json` (same names and counts, order free since 2026-11-27; exit 3 naming only expected columns), count
  rows (multi-line cells handled), then record `site, report, window_start, window_end, rows, sha256, bytes,
  downloaded_at, file`. The manifest is rewritten atomically after every window.
- Idempotent: a window whose stored file (local hash, or R2 `x-amz-meta-sha256`) matches the manifest is skipped; a
  tampered or missing file is fetched again; a leftover `.part` is discarded. The last window ends today, so a run on a
  later day re-fetches it and marks the earlier one `superseded_by` (never double counted).
- "Members profile data": refused from 08:45 to 17:00 UTC (`--profile-margin-min 15`); alone → exit 2; in a mixed run
  the other reports finish and the run ends exit 4 "deferred, run again after 17:00 UTC".
- M1 reconciliation: per site and report, windows done/planned, rows, the admin's own total (scraped by the
  config's `total_regex` where the Download Reports page shows one, or typed by the operator into `--admin-totals
  {"ie": {"recruiters": 418}}`, which wins), delta and MATCH / MISMATCH / NO_ADMIN_TOTAL / INCOMPLETE. Any INCOMPLETE
  or MISMATCH → exit 4. `--reconcile` rebuilds it offline from the manifest. A MISMATCH with a negative delta usually
  means records dated before `--since` (config `earliest`, 2005-01-01) or an export row cap: halve `--months`.
- Exit: 0 ok / no-op, 2 usage or refusal, 3 data contract (header mismatch, HTML instead of CSV), 4 incomplete, 5 transport.
- dtEndDate is exclusive on the live server (2026-11-27): the first full pull had 0 rows dated on any window's last
  day (IE: ~250 on first days), losing ~1 day per window (IE members 30,175 admin vs 29,909). The bot now sends
  end + 1 day (`end_date_exclusive: true`); the mock server filters `lo <= d < hi` so a regression fails the suite.
  Repair the archive with `--months 12 --refresh recruiters,candidates,jobs,applications` (12-month windows
  supersede the quarterly ones), then check every superseded id is in the new pull.
  Repair result (2026-11-27): every superseded row (applications, members) and id (jobs, recruiters) is in the new
  pull; IE members 30,175 = admin; UK members 147,808 (admin 147,805 read earlier); applications IE 24,097 vs admin
  24,321, UK 254,206 vs 255,417 (open: what the admin counter counts that the JA report omits; ask Strategies);
  applications whose JobPk is not in jobs: IE 1 (was 431), UK 0 (was 2,084). Offline `--reconcile` reads only a
  local `--out`; to reconcile from R2, stage into a scratch dir, never the checkout (it downloads every CSV).
- P16 diagnosis (2026-12-03, offline from R2, counts only): applications equal Jobs.NoApplications job by job, so the
  admin "Site Applications" counter's extra IE 224 / UK 1,211 are applications whose job is not in the Jobs report
  (deleted jobs; no Download Report returns them). Fixes: rows without an id column count the n-th identical copy
  within one file as its own record (UK had 2 identical applications; whole-row dedupe said 1), overlap still
  collapses; admin counters are read from the landing menu too (`total_regex` on applications: "Site Applications
  (n)"); `max_window_months {"uk": 3}` on jobs lets ONE live invocation with `--months 12` cover all 12 lines.
- Header check is order-free (2026-11-27): live "Members profile" (IE, UK) has the client sheet's 64 names in a
  different order; the check compares names as a multiset, so a missing, extra, renamed or duplicated name still fails.
- Header check compares named columns only (2026-11-27): the live IE "Members registration details" export has one
  blank-named column between `HTML` and `HasCV` that the 19 Nov header-only sheet dropped. Blank names are skipped;
  any unexpected named column still exits 3. The CSV is archived unchanged; the importer maps by name.
- First live use (nobody has seen the admin): `--live --discover --out DIR --sites ie` saves only forms, field
  names, option labels and nav link paths (no values, no hidden-token values, no page text; selects with more than 50
  options keep only a count). Fix `strategies_export_config.json` from it, set `"verified": true` (live downloads
  refuse until then), set each report's `total_regex` if the page shows totals, then run one site, one report, one
  window (`--reports jobs --since 2026-09-01`) before the full walk. `needs_browser_hint: true` means the form is
  driven by JavaScript and a Playwright driver is needed (not built).
- Tests: `python3 -m pytest -q tests/greenjobs_redesign/test_strategies_export_bot.py` (in `build/run_tests.sh`): a
  local mock admin (login, code, Download Reports form, fixture CSVs from the real headers) and a mock R2 that
  re-checks SigV4. Covers header mismatch, crash resume, skip done windows, tamper, supersede, re-login, short body,
  profile guard, in-repo `--out`, unverified config, discover, R2-only, M1, and no secret or cell value in any output.

## DPA guards (signed DPA clauses 1.4, 8.2-8.4, Schedule 3; 2026-11-24)

Code: `execution/gtm_client_workflows/greenjobs_redesign/dpa_guard.py`. These four rules are enforced in code, so a
script cannot break them by accident.

1. **Where member data may be written.** Member data (Strategies CSVs, CV files, account exports, and SQL or upload
   plans built from them) goes only to the Controller's R2/D1 through the existing upload paths, or to one run folder
   made by `tempfile.mkdtemp(prefix="gj_run_")` (mode 0700, owned by the user) directly under the system temp dir.
   `require_run_path()` / `require_member_input()` refuse any other path with exit 2. Export bot: `--live` needs
   `--r2` and refuses `--out` (CSVs go straight to R2 and are staged only in the run folder; `--live --discover`
   writes structure only, no member data); offline `--out` (plan, `--reconcile`) must be inside the run folder.
   Inputs: every member-data input (`--csv`, `--registration-csv` etc. via `strategies_import.check_input`,
   `--export`, `--files-dir`, `--cv-dir`, `--d1-sqlite`, `--d1-dump`, `--cv-manifest`) must be in the run folder
   (fetched there from R2) or a `tests/**/fixtures/` file. Outputs:
   `--emit-sql` in `strategies_import.py`, `accounts_import.py` and `strategies_full_import.py`, plus
   `--cv-manifest-out` and `--upload-plan-out`. Inputs that are all in-repo `tests/**/fixtures/` files hold synthetic
   rows only and are exempt. Offline mode (no `--live`) writes nothing. To chain steps, use
   `python3 .../dpa_guard.py run -- CMD`: it makes the folder, exports it to CMD as `$GJ_RUN_DIR`, then deletes it.
2. **Deleting the run folder.** `RunDir` deletes the folder through try/finally, atexit and SIGINT/SIGTERM handlers.
   A run killed outright (SIGKILL, power cut) skips all three, so every `RunDir` start also runs `sweep_stale()`.
   It deletes and logs (`run_id` = `stale:<suffix>`) each `gj_run_*` folder whose owner pid (`.gj_owner_pid`) has
   exited, which has no owner and is more than 10 minutes old, or which is more than 24 h old. On Windows the owner
   check uses OpenProcess + GetExitCodeProcess (ctypes), never `os.kill(pid, 0)`, which would send CTRL_C_EVENT.
   It is used by the export bot's live staging, `ops/d1_backup.py` and `ops/d1_restore_drill.py`. Each run appends one
   line to `.tmp/gj_deletion_log.jsonl` with `run_id`, `at`, `files`, `bytes` and `deleted`, and no personal data.
3. **What AI tools and logs see.** `mask_email()` (`a***@d***.ie`) and `scrub()` are the one masking helper.
   `strategies_import.mask_email` delegates to it. Everything the export bot prints, the importers' JSON summaries and
   errors, and `reconcile_accounts.py` stdout and `--out` pass through `scrub()`.
4. **DPA signed before any live download (1.4).** `strategies_export_bot.py --live` exits 2 before any network call
   unless `.tmp/greenjobs_dpa_signed.json` holds `{"signed_on": "YYYY-MM-DD", "signed_by": "<role>"}`, with a role
   only (no name or email) and no other keys. Offline plans are unaffected.

- Not enforceable in code: emails the Controller forwards to the Processor's Gmail, and staff working lists sent by
  email, must be deleted from the mailbox and its bin by hand (within 2 and 7 working days). Other gaps: files the
  operator downloads by hand, wrangler's own logs and caches, and shell history. A test seam, `dpa_guard.TEST_ROOTS`,
  lets pytest's temp root hold synthetic outputs. It is set by `tests/greenjobs_redesign/conftest.py`, and no CLI can
  reach it.
- Also 2026-11-24: `accounts_import.py` no longer has `--passwords-csv` / `--legacy-hash-scheme` (password sign-in
  is off and the DPA lists no password hashes).
- CV link (2026-11-24): `strategies_cv_fetch.py --url <Strategies' secure link> --site ie|uk --live --r2` streams
  the file into the run folder and extracts a zip there (zip-slip, per-file and total caps, CV extensions only).
  It uploads each CV to R2 at `cv_inbox/<site>/<CandidatePK|email>/<file>`, the `--cv-dir` layout
  accounts_import matches; a file with no member goes under `_unmatched/` and is counted. Then it wipes the
  folder. Live needs the signed-DPA marker and `--r2`. Output is counts only. A password-protected (ZipCrypto) zip
  takes its password from env `GJ_CV_ZIP_PASSWORD` or `--password-stdin`, never from argv. A wrong or missing
  password, or AES encryption, exits 3 with a message that names no member, and the folder is still wiped. For the import, pull `cv_inbox/<site>/`
  into `$GJ_RUN_DIR` and pass it as `--cv-dir`. Tests: `tests/greenjobs_redesign/test_strategies_cv_fetch.py`.
  Resume (2026-12-07): before uploading it lists `cv_inbox/<site>/` once (ListObjectsV2, paginated, `R2.list_objects`)
  and skips any key already stored with the same size, so an interrupted run is re-run with the same command and
  uploads only what is missing. A failed PUT is counted, not fatal; the run ends with exit 5 if any failed. Progress
  line every `--progress-every` files (default 500) and a final done/skipped/failed/bytes summary. Re-filing uk/ CVs
  as ie/ by export evidence: `cv_inbox_reprefix.py` (see `cv_inbox_site_classify.md`).
- Monitoring (2026-11-24): the Worker's own cron runs `src/uptime.js`. Every `UPTIME_EVERY_MIN` (10) minutes it
  sends a GET to each `UPTIME_TARGETS` https URL. A down URL writes one audit_log `uptime.down` row per URL per hour,
  and on that row only it mails `OPS_ALERT_EMAIL` through `mailer.opsAlert` (live mail only, under
  MAIL_DAILY_CAP). It is OFF in every wrangler environment (`UPTIME_ENABLED = "0"`, `UPTIME_TARGETS = ""`) until
  the Controller's account, routes and alert inbox are configured. To turn it on, set both in
  `[env.production.vars]`. Backups need no scheduler: D1 Time Travel keeps 30 days of point-in-time restore, and
  `ops/d1_backup.py` stays the manual or scheduled R2 export. Test: `tests/greenjobs_redesign/platform/uptime_cron.test.mjs`.
- Monitoring precondition (2026-11-25, amended 2026-11-26 to the operator alert channel):
  `ops/acceptance_list.json` `preconditions` holds `PRE-MON` (check type `alert_channel`). Alerts come from the hourly
  Claude scheduled task `trig_018DZQWcu9rX7B65ibMGK4u8` (`dns_watcher --parity`; `uptime_probe --live` from 3 Dec;
  only on failure, plus a daily alive line), sent to Telegram by `ops/telegram_alert.py` (see "Operator alerts to
  Telegram"); no code sends alert email, so the Worker uptime cron stays off.
  `acceptance_check.py` FAILs every acceptance day unless `acceptance_evidence.json` `PRE-MON` holds a
  `forced_failure_alert` {at, note} and an `alive_alert` {at, note} at most 26 h old (not in the future), and FAILs if
  production's wrangler vars set `OPS_ALERT_EMAIL`. Go/no-go item 14 (PLAN_CONTINUITY_v2) tests the same.
  Tests: `tests/greenjobs_redesign/ops/test_backup_acceptance.py`.
- Sign-off screenshots (2026-11-25): `ops/design_snapshot.py --date 2026-11-27` writes
  `~/greenjobs_archive/greenjobs_design_signoff_<date>/` (PNGs + manifest, never in the repo) and logs one line
  (RUNBOOK 2.2).
- Repo scan: `tests/greenjobs_redesign/test_repo_member_data.py` fails on a member email in a tracked GreenJobs data
  file, or a CV-like document outside small synthetic fixtures. Operator, client-staff and partner business domains
  are allowed.
- Tests: `python3 -m pytest -q tests/greenjobs_redesign/test_dpa_guards.py tests/greenjobs_redesign/test_strategies_cv_fetch.py
  tests/greenjobs_redesign/test_repo_member_data.py` (stage 2b of `build/run_tests.sh`, and a step of `greenjobs_ci.yml`).

## Changelog

- 2026-12-09 (accounts import): cross-site gate ON by default in `accounts_import.py`: `--recruiters-csv` without `--other-site-recruiters-csv` exits 2 unless `--skip-cross-site-gate` (summary `cross_site.status` "skipped"); open one-sided logins exit 4, no SQL.
- 2026-11-24 (DPA guards): `dpa_guard.py` (run folder, deletion log, masking, signed marker) wired into the export bot (live = R2 only), the importers' inputs and outputs, reconcile_accounts, and the D1 backup and restore drill, with 17 tests. The promote step uses a D1 Time Travel bookmark and no longer exports D1 on the runner. Password import was removed. The monthly report gives uptime as a figure with no target.
- 2026-11-20 (export bot, P16): `strategies_export_bot.py` + config + 22 mock-site tests; selectors unverified until a `--discover` run on the real admin.
- 2026-11-07 (migration platform): `platform_worker/` skeleton (console post/edit/close, `/api/apply`, Access JWT, rate limits, dry-run default), D1 schema + idempotent upserts, BDD features + 121 offline node tests, frozen red-team checklist, SAST report, decision table for the twelve questions.
- 2026-09-28 (client wall): `scrape_greenjobs.py` gains `parse_client_logos()` / `download_client_logos()`
  and a `--clients-only` flag: fetches /for-employers.asp on both boards (112 logos, all served from
  greenjobs.co.uk/images/logos/advertise/), saves them to `src/assets/logos/clients/` (dedupe by file,
  atomic write, ≤ 200 KB — three 120×60 PNGs carry ~400 KB of ICC/XMP and are re-encoded via Pillow),
  records `client:<file>` in `logos.json` with source + fetched date, writes `data/clients_{ie,uk}.json`.
  `build_site.client_wall()` renders the grid (7/6/4/3 per row, white tiles, lazy after 16, hidden until
  loaded, "Hiring this week" badge by `norm_org` match) on the home employer section and the employers
  page of both editions; `employers_strip()` remains the fallback when no clients json exists.
  Validator: wall required when clients data exists, ≥ 24 tiles, img+alt+file per tile, badge only with a
  live role. Refresh: `python3 execution/gtm_client_workflows/greenjobs_redesign/scrape_greenjobs.py
  --clients-only --assets deliverables/greenjobs_redesign_2026-09-22/src/assets/logos`. Layout baselines
  re-recorded for home + employers only.

- 2026-09-22: built, audited (anneal PASS, pipeline PASS 10/10, code review fixed, 16 design items,
  11-lens panel), published on both hosts.
- 2026-09-22 (act two): pinned scroll film hero (canvas; wind → county map → salary bands → sector
  ring → search; map points sampled from the SVG at build time), "Your fit in ten seconds" panel
  (home + jobs, upgraded local matcher, salary position, mini map, shareable hash), "Where this role
  sits" salary strip on job pages, live ad builder on Employers, count-ups/spotlights/magnetic
  buttons/view-transition morphs, evidence page request comparison. Budgets now CSS ≤ 72 KB, JS ≤ 110 KB.
  `capture_states.mjs` scrolls the film for screenshots; `tests/greenjobs_redesign/verify_browser.mjs`
  checks state 4 focus and a fit query in headless Chromium. Still zero API calls, zero third-party requests.
- 2026-09-24 (third pass, client feedback): warm-earth palette (paper `#f6f0e6` / `#efe6d6`, ink
  `#2a2521`, honey `#d99a1c` actions with ink text, terracotta once per section, sage/sky/clay data
  only; warm dark theme), Fraunces headlines + Nunito text (Archivo / Public Sans removed), a
  procedurally drawn living-landscape hero on one canvas (`js/landscape.js`: hills, river, solar
  field, five turbines, hedgerow, clouds, birds, scroll-warmed sun, parallax; ≤ 4 ms/frame, paused
  off-screen, static under reduced motion, CSS gradient without canvas), the film moved onto the
  paper-2 band with 2.4–3 px ink/clay/sage/sky/honey particles, ink label pills and a radial vignette,
  cookie banner + settings dialog and a weekly-email subscribe dialog (`js/popups.js`, localStorage,
  `?popup=` hook for captures), and a no-code hero footage drop-in (`src/assets/hero/<ed>.mp4`,
  `-m.mp4`, `-poster.webp|jpg`; validator checks referenced files exist). Budgets raised to CSS ≤ 80 KB,
  JS ≤ 125 KB (measured 70 / 99). Learned: the validator's checkbox rule needs `<label for>` (a
  wrapping label only counts when `<label>` is immediately followed by `<input>`).
- 2026-09-28 (edition rule and sterling fix, per Keith's document): Keith wrote "UK-only roles also appear
  prominently on the Irish board with salaries converted into euros. I would: retain salaries in their
  original advertised currency; clearly label UK, Ireland, remote and cross-border positions; allow users
  to exclude UK opportunities." Final rule: `EDITION_INCLUDES["ie"]` keeps every class (UK-only roles carry
  a "UK" badge and the "Hide UK/abroad-only roles" toggle, checklist B4); `EDITION_INCLUDES["uk"]` excludes
  Ireland-only and international roles (B5). An interim symmetric rule (IE excluding UK-only roles) was
  built and reverted the same day; the document overrides it. The real defect was the currency: the IE
  scrape relabels Mattinson's sterling figures as euros ("Associate Civil Engineer", London, €70,000 to
  €75,000). `sterling_twins()` indexes `src/data/uk.json`; `sterling_correction()` gives an IE role classed
  `uk` and priced in EUR the greenjobs.co.uk twin's GBP figures when the twin matches by id or slug, or by
  title + employer with the same numbers (a looser title match may be a different advert), and stamps
  `currency_source: "greenjobs.co.uk listing"`; the existing label then reads "£70k–75k (paid in sterling,
  about €82k–88k)" and the job page adds a "Salary source" line. Roles without a twin keep the scraped
  euros. The build log counts "sterling salaries restored from greenjobs.co.uk" (21 of 23 on the 22 Sept
  snapshot). The for-keith evidence table states per edition: IE "0 roles excluded; 23 UK-only roles shown
  with a UK label and the hide toggle", UK "20 Ireland-only roles kept off greenjobs.co.uk, 1
  international". `validate_site.py` fails a page carrying a role card outside its edition's class set
  (only the UK board excludes anything).
- 2026-09-28 (Keith's 28 September notes + panel pass): hero footage now defaults to Kling 3.0 Pro (1080p
  source, cut to 1280x720 loops); `FX_GBP_EUR = 1.17` fixed in `build_site.py` and mirrored in `lib.js`, used
  only for salary-range filters, medians, the "Where you sit on pay" strip and the bracketed "(paid in euros,
  about £…)" equivalent, never for the displayed figure; UK edition inclusion rule (a role appears on the UK
  board only if located in the UK incl. NI, fully remote, or explicitly IE+UK; the log line counts
  "excluded by the edition rule"; the IE board's handling of UK-only roles is in the entry above); roles whose closing date is before the build date are dropped at build
  time and the browser shows a "Closed" chip / "This role has closed" for anything that closes after the
  build (`data.today` in the dataset); `--today YYYY-MM-DD` pins the build date (default: the dataset's
  fetched date) so "ago" labels, closed-role drops and the footer year are deterministic; `/dashboard/`
  per edition (live tiles from stored fields + "Event spec for launch" with a consent-gated `track()`
  stub and `data-ev` attributes on apply, search, sign-up, request-rates, post-job and save controls);
  SEO landing pages (4 per edition, only when a role matches); `/guides/` with a data-generated salary
  guide; new facets (workplace, level, contract — the scraped job type and the text-derived tags are one merged
  Contract facet, `contract_facet()` — salary range, closing date, agency vs direct,
  "Hide UK/abroad-only roles"); the pinned film hero and `film.js` removed. Panel pass run 2026-09-28,
  fixes applied (cookie copy lists every stored key; quick-job-match text stays out of the URL until
  "Copy shareable link"; B Corp shown as mark + generic definition only; testimonial slots off the
  public page; launch notes shown before every demo form; employers page single CTA and "Ask us"
  membership cells; tags wrap at 390 px). Tests: `test_build.py` block `# --- panel fixes B ---`,
  `node --test src/js/dashboard.test.js`.
- 2026-09-28 (round 1, trace + QA): functional trace of every page at 1440/390 light/dark (`.tmp/trace3/acceptance.md`),
  numbers on public pages verified against `data/*.json` (88/77 roles, 14 sectors, 10 network sites, 29/47 disclosed
  salaries), 404 in the shell, hreflang pairs only for paths built in both editions (`paired_paths()`), Northern
  Ireland and East Midlands listed at 0 on the UK map so they stay a location option.
- 2026-09-28 (round 2, panel v1): secondary sector tags need `SECONDARY_MIN` and a third of the primary's score
  (R010/R087), Built environment as a secondary needs a title hit or three body keywords, unverified euro roles
  carry `currency_source` (R011), landing intros ≤ 80 words, employer strip lists live employers only (R041),
  contract facet merged, quick-job-match text kept out of the URL, cookie copy lists every stored key.
- 2026-09-28 (round 3, visual + layout suite): warm-earth visual fixes (visual 3–32), footer date rendered
  server-side, `tests/greenjobs_redesign/layout.test.mjs` added — Playwright layout regression (R1–R12: overflow,
  chip geometry, table bands, overlapping text, clipped controls, button rows, hero trust lines, rail scroll,
  console/network, contrast, screenshot baseline in `layout_baseline/`), `dashboard_dom.test.mjs` for the
  dashboard's browser half, `run_all.py` as the one test command, `test_scrape.py` against a recorded corpus,
  `test_gaps.py` branch tests (COVERAGE.md).
- 2026-09-28 (round 4, panel v2 + trace 3, data/build): sterling twin match requires figure equality on every
  path with nearest posted date as tie-break (IE 11495292 £55–60k from 11495291, not the £62–67k namesake);
  figure-fidelity test asserts all 21 restored pairs equal the IE source pairs; secondaries kept when the title,
  the site's own energy label or the energy family (wind/solar/renewable/networks) names them, "coastal" added
  to Water & flood, "enforcement officer" to Policy, golden `expect_secondaries` entries so drops are caught;
  `SITE_WORDS` no longer fire on bare "onsite"/"reserves"; the scraped type wins the permanent/contract axis
  (Bridge Engineer 11493521 → Contract only); `CROSS_RE` accepts ", - –" separators and reads only the title +
  first 300 summary chars; `date_long(None)` → ""; `lib.js dedupeJobs` trims; unverified-currency roles excluded
  from every median/band/guide/dashboard figure with the fx note saying so; `.greenjobs-build-ok` marker +
  `validate_site.py` CLI + deploy gate; scraper `--site both` exits 3 when either site is rejected, `logos.json`
  atomic; `run_all.py` SKIP semantics, total check count into COVERAGE.md; dashboard copy in the visitor voice
  (`DASHBOARD_COPY` / `DASHBOARD_REWRITES` in `build_site.py`); IE hero now reads 15 live sectors (Solar became
  live through the restored secondary). Tests: `test_build.py` block `# --- round 4 ---`.
- 2026-11-07 (Strategies import): `strategies_import.py` + `strategies_mapping.json` validate, map, dedupe and
  retention-filter Strategies CSV exports offline and emit idempotent D1 SQL; mapping doc
  `deliverables/greenjobs_migration_2026-11-06/build/import/IMPORT_MAPPING.md`; tests
  `tests/greenjobs_redesign/test_strategies_import.py` (synthetic fixtures). Header aliases are guesses until the
  first real export.
- 2026-11-20 (Gaia feed sync): `gaia_feed_sync.py` (wp-json → canonical feed.json + feed.xml, dictionary/title/Jev mapping with review queue, copied-advert dedupe + Jev noul, idempotent outputs, gates), `gaia_feed_mapping.json`, `gaia_feed_eval.py` + hand-labelled E1 (83 jobs) / E2 (1,183 pairs) fixtures, 25 offline tests in `build/run_tests.sh`.
- 2026-11-20 (boards -> Worker wiring): alert + newsletter forms are live (`src/js/api.js`): `GET /api/config`
  gives ALERTS_ENABLED / NEWSLETTER_ENABLED; off, unknown or no API = "coming soon", nothing posted; on = JSON POST
  (Worker CSRF: JSON only + CORS allow-list, honeypot, 5/10 min rate limit, double opt-in), field errors via
  aria-invalid + aria-describedby. Insights charts and board search read the live set from
  `GET /api/jobs?view=board` (keyset pages, facets on page 1, edge + sessionStorage cache <= 5 min); the build-time
  #gj-data stays the no-JS / failure fallback. Staging boards use `--api-base` (environments.json `api_base`);
  cross-origin sign-ups name the edition with `?site=`, same-origin ones never can. GA4 merged (worktree branch
  a7664723): Worker pages carry the tag only on production hosts; `_headers` adds only the GA4 origins in
  analytics builds; JS budget 132 KB. Tests: `platform/board_wiring.test.mjs`, parity (live set == build_site
  dataset + chart figures), `src/js/api.test.js`, `test_analytics.py`, smoke `live_wiring`.

## Staging seed (2026-11-20)

Staging D1 and the static staging boards are seeded from one normalised set by `staging_seed.py`: current Gaia jobs, plus the September jobs re-based to the seed date and flagged [Test data]. The rules and the reasons for that choice are in `directives/gtm_client_workflows/staging_seed.md`.

Staging boards (2026-11-21): `greenjobs-stg-ie` / `greenjobs-stg-uk` on pages.dev replace the retired `greenjobs-staging-*` projects (stale edge cache); see deploy/ENVIRONMENTS.md.

## Live logos, banners and featured flags (GAP 4/5/7, 2026-11-21)

**Goal:** operator ruling 2026-11-21: the job posters' logos and paid banners stay on through the migration, exactly as on the live boards; featured adverts keep their placement. The files live on Strategies (off 6 Dec), so they are captured once into the repo.

**Inputs:** the two live boards (public GETs, browser User-Agent, ~0.4 s between requests). No secrets, no spend.

**Tools/Scripts:** `execution/gtm_client_workflows/greenjobs_redesign/capture_live_brand.py` (crawl + download + manifest; `--resolve-only` re-derives banner click-throughs without crawling; `--dry-run`).

**Outputs:** `src/assets/logos/Logo_*.jpg`, `src/assets/banners/BANNER_*`, `src/data/brand_live.json` (per file source URL, sha256, bytes, w/h; per site job -> logo by Strategies JobPK, employer -> logo by `name_norm`, featured flags, banner slots top / responsive / featured with `seen` counts = rotation). `build_site.py` renders them (logos, `banner_top` / `banner_fea` shell slots, Featured tag + featured-first sort) and fails the build if a listed file is missing or its bytes changed; `platform_worker/tools/export_site_assets.py` freezes them into `site_assets.gen.js` `BRAND` for the Worker (`render/brand.js`). Featured: `job_flags` (migration 0005), import from `FeaturedAdvert` else the captured flag, console checkbox.

**Steps:**
1. `python3 execution/gtm_client_workflows/greenjobs_redesign/capture_live_brand.py` (about 5 min, both sites).
2. `python3 execution/gtm_client_workflows/greenjobs_redesign/platform_worker/tools/export_site_assets.py`.
3. `bash deliverables/greenjobs_migration_2026-11-06/build/run_tests.sh` (tests: `test_brand_live.py`, `platform/brand_featured.test.mjs`).
4. Re-run steps 1-3 once more before 2 Dec so banners booked after 21 Nov are carried.

**Edge Cases:**
- A banner target into the retired board (`/browse-jobs/<employer>`, `*.cms.asp`) is never rendered (oldplatform rule): employer pages become `/{ed}/jobs/index.html?q=<employer>`, the social-network page the matching GreenJobs profile, other info pages their first outbound link (CV Writers affiliate link). `href_live` keeps the original.
- The live pages expose no Strategies ClientPK and the Recruiters export has no logo column: logos map by JobPK, then employer name.
- Same filename with different bytes on the two sites is stored as `{site}_{file}`.
- Banners rotate per view on live; `main.js` rotates/shuffles; without JS the first of each pool shows.
- End dates (E23/E24): every paid banner and Featured Employer tile captured from the live boards ends 2027-12-31, end of day Europe/Dublin (= 2028-01-01T00:00Z), per Diana's email 26 Nov 2026 10:45 (CLIENT_ASKS_MINIMISED_2026-11-26 D13, "until the end of December 2027 - and we can review this after"); data `src/data/ad_schedule.json` (house social ads have no end), enforced by `build_site.banner_slots` (build clock) and `render/brand.js bannerSlots` (per request, `BRAND[ed].phases`); re-run `export_site_assets.py` after editing it.

## Accounts: candidate + employer sign-in, import and reconciliation gate (2026-11-21)

**Goal:** operator ruling 2026-11-21: no one loses access to their account at the switch on 3 Dec. Every existing candidate AND employer account holder on the live boards keeps working access on the new boards.

**Inputs:** the Strategies final export per site (Members registration details, Members profile data, Jobs By Email, Recruiters; REAL header names in `REAL_HEADERS_2026-11-19.json`), plus, once Strategies supplies them, the saved-jobs CSV (`CandidatePK, JobPK, DateAdded`) and the CV files (see IMPORT_MAPPING.md "Accounts: must request from Strategies"). With `--recruiters-csv`, also the OTHER site's Recruiters export (`--other-site-recruiters-csv`, repeatable; 9 Dec 2026 cross-site gate) and optionally `--cross-site-allowlist` JSON (`{employer_id_pair, account_id | email_hash, reason}`; never an email). Worker secret `ACCOUNT_SIGNING_KEY` (>= 32 chars) per env.

**Tools/Scripts:**
- Worker `platform_worker/src/accounts/` (`core.js` tokens, sessions, CSRF, CV store, mail; `routes.js` `/{site}/account/...`; `admin.js` staff recovery `/admin/accounts`, `/api/admin/accounts*`, the staging smoke hook). D1 migration `0006_accounts.sql`. Flags: `ACCOUNTS_ENABLED`, `ACCOUNT_CV_STORE` (r2 | d1 staging only), `ACCOUNT_DEBUG_HOOK` (staging only), `ACCOUNT_CV_KEEP_VERSIONS`, `RATE_SIGNIN_PER_10MIN`; employer sessions reach `/employer` when `EMPLOYER_POSTING_ENABLED="1"`.
- `strategies_import.py --report accounts` (= `accounts_import.py`): every holder, no retention / consent filter on their own account; alerts consent-gated and pending.
- `reconcile_accounts.py`: the release gate (exit 0 only when missing == 0; needs-staff-recovery counts only with a ticket).
- `deploy/release.py seed_accounts()` (staging: the synthetic fixture account via the real importer) and `deploy/smoke.py account_flow()` (sign in through the staging hook, save a job, upload a CV, one-click apply in dry run, sign out).

**Outputs:** D1 rows (accounts, account_sources, account_saved_jobs, account_cvs, account_login_tokens, account_sessions, account_recoveries, account_cv_blobs, account_import_batches), CV objects (R2 `accounts/{id}/cv/v{n}-{rand}.{ext}`), the reconciliation JSON (masked emails only).

**Steps:**
1. Import per site after recruiters + jobs: `strategies_import.py --report accounts --site S ... --recruiters-csv THIS --other-site-recruiters-csv OTHER --emit-sql OUT --cv-manifest-out PLAN` (outside the repo); apply the SQL; upload the CVs in PLAN to R2. With `--recruiters-csv`, the other site's Recruiters export is required (cross-site gate, 9 Dec 2026 incident: a login linked on one site only); `--skip-cross-site-gate` only where that export truly does not exist (recorded as `cross_site.status` "skipped").
2. Export the CV manifest (`GET /api/admin/accounts/cv-manifest`, pages merged) and D1 (`wrangler d1 export`).
3. Run `reconcile_accounts.py` per site; open a staff ticket (`/admin/accounts`) for every needs-staff-recovery holder; re-run until exit 0 (CUTOVER_RUNBOOK T-1 hard gate, again at 08:50 on switch day).
4. Production: `ACCOUNTS_ENABLED="1"` (set), secret `ACCOUNT_SIGNING_KEY` put before go-live; `EMPLOYER_POSTING_ENABLED` stays "0" until the operator says.
5. Tests: `bash deliverables/greenjobs_migration_2026-11-06/build/run_tests.sh` (`test_accounts_import.py`, `platform/accounts.test.mjs`, smoke client mocks).

**Edge Cases:**
- Old passwords cannot be migrated: sign-in is a one-time link (15 min, single use, HMAC-signed, sha256 at rest). A GET of the link only shows a button (mail scanners never spend it).
- No enumeration: unknown, known and needs-recovery addresses get the same answer and the same DB work; only a real active account is mailed. Limits: 5 requests / IP / 10 min, 3 links / address / hour.
- Same email on IE and UK = one account; the cookie is per board host, the data is shared.
- Dead or absent email: imported as `needs_recovery`; staff re-attach to a new address, which moves only when its holder opens the link sent there (audit-logged, employer mappings follow).
- Staging has no R2 (code 10042): CVs live in D1 parts (`ACCOUNT_CV_STORE="d1"`); check-config refuses d1 and the smoke hook on production.
- Delete-my-account: CVs, saved jobs, sessions, alerts and candidate rows go; a tombstone (no PII) keeps the reconciliation honest; a re-import never resurrects it; suppression stops any alert mail.
- Until Strategies supplies CV files and saved jobs, holders with a CV are `needs-staff-recovery` (`cv_not_in_export`) and the gate fails loud: that is intended.
- Cross-site gate (`accounts_import.py`, 9 Dec 2026: a login linked on ie only got the candidate page on uk). ON by default: `--recruiters-csv` without `--other-site-recruiters-csv` is a usage error (exit 2) unless `--skip-cross-site-gate` is passed, which is recorded as `cross_site.status` "skipped" (no recruiters CSV at all = "not_checked"). Also exit 2: the other-site file is this site's export, a row carries the wrong site tag, a malformed allowlist entry, or `--link-cross-site` / `--cross-site-allowlist` / `--cross-site-detail-out` without both Recruiters exports. With both exports, companies are paired by `name_norm` (phone / non-free-mail email domain = "confirmed"); every login linked on one side only must be linked (`--link-cross-site`, confirmed pairs only, `created_by 'import:cross-site'`) or allowlisted, else `status` "cross_site_failed", exit 4, no SQL written (the reject-rate gate, exit 3, takes precedence). Dry runs check too. stdout `cross_site` block: counts + ids only (open cases capped at 500); `--cross-site-detail-out` holds emails/names (member-data path rules).

## Jobs + applications: full history, full-export import and reconciliation gate (2026-11-22)

**Goal:** operator ruling 2026-11-22: zero data loss; customers see no change except the UI. Every job (live and closed) and every application reaches D1 with its history, files and filter answers; closed jobs stay 410 publicly and visible to their employer; employers see past applicants per job; members see their own applications.

**Inputs:** the report CSVs (Jobs, Job Applications; REAL header names) now, the Strategies full database export (CSV per table or SQL dump) + file manifest (path, record id, size, sha256) + downloaded files when they arrive.

**Tools/Scripts:**
- `strategies_import.py --report jobs|applications`: no retention cut, closed jobs always emitted, no consent filter on applications; every source row verbatim in `strategies_source_rows`; `job_strategies_meta`, `job_history`, `application_accounts` (migration `0009_job_history_applications.sql`, statements `d1/upserts_0009.sql`).
- `strategies_full_import.py`: schema discovery gate (exit 3 on any unmapped table/column holding data, row-count mismatch, ambiguous table, missing required column), then jobs / applications / answers / files / history SQL + an R2 upload plan. Mapping: `strategies_full_export_mapping.json` (provisional names; aliases or reviewed `archive_ok` only).
- `reconcile_jobs.py`: the hard gate (exit 1 unless missing == 0 and mismatched == 0).
- Worker: `routes/employer.js` + `routes/applications.js` (`/employer/applications/`, `/api/employer/jobs/:id/applications`, file download, staff `/api/employer/application-files/manifest`); `candidateApplications()` for `/{site}/account/applications` (hook line in `accounts/routes.js`, owned by the accounts engineer).

**Steps:** CUTOVER_RUNBOOK T-1 "Jobs + applications" and its HARD GATE; again at 08:55 on switch day.

**Edge Cases:**
- A row a D1 CHECK refuses (short description, orphan application, no date) is kept verbatim (`rejected:<reason>`) and the gate counts it missing: fix the source or the rule, never skip.
- Two applications of one person to one job on different days are both kept; the earliest keeps the Worker's canonical `dedupe_key`.
- Files: only a file whose download matches the manifest sha256 + size gets an R2 key; the gate also needs the stored object's sha256 (staff manifest), so an unchecked store never passes.
- Employer edits / staff closes after the import are "explained", not mismatches.
- `LastChange` (Jobs report) is action text, not a date (first real test import, 27 Nov): read as text. A value that parses as a date is the event time (`job_history.at`, `job_strategies_meta.last_change_at`, action `edited`); any other value is `job_history.action` (first 40 chars, no time). Before 28 Nov it was date-typed and dropped on almost every job.
- Speed: `build_site._word_hits` (sector / geo / remote keywords, used by the importer's classifier) matches with `str.find` + the same `[a-z0-9]` boundary checks, no regex; the per-call regex overflowed Python's regex cache and a jobs import took >30 min per site (fixed 28 Nov; 3,000 synthetic rows 20 s -> ~1 s; `tests/greenjobs_redesign/test_import_speed_lastchange.py`).
- Re-applying: `import_batches` rows skip nothing on their own. A file is skipped only when its sha256 is passed with `--done-sha256` (export `SELECT sha256 FROM import_batches`). Without it, a second apply re-runs every upsert, so "0 rows changed" is a real re-check.
- **Rescue rules, never a reject (28 Nov, zero data loss):** the 27 Nov test import refused 286 jobs on the D1 CHECK limits and so orphaned 1,000 applications. `strategies_import.py` now fits each value instead and flags it (`flags.rescued_<rule>` + a warning with evidence); the verbatim source row stays in `strategies_source_rows`. Jobs: title > 160 cut with "…", title < 3 gets "(company)", no title takes the JobRef; description whitespace collapsed first, then cut at 20,000 with " […]", < 20 chars gets a lead built from title, company, location, closing date; no location -> "Not stated". Applications: a job not in the import (or no JobPk) gets a closed placeholder job from the application's own JobTitle / CompanyName / JobRef / ExpiryDate (`created_by 'import:stub'`, `ON CONFLICT DO NOTHING`; the real job, when it arrives, replaces it whole via the jobs upsert in `build/d1/upserts.sql`); no name -> "(name not given)"; no email -> `no-email-<hash>@missing.invalid` (RFC 2606, never deliverable, unique per row). `reconcile_jobs.py` reports placeholders as `stub_jobs`, not extras. Only exact duplicate rows are still collapsed. Tests: `tests/greenjobs_redesign/test_rescue_rules.py`. 28 Nov (e8db44e): a placeholder insert used to end `;;`; D1 import refuses the empty statement ("SQL code did not contain a statement"), so the stub template is rendered with one `;` (`tests/greenjobs_redesign/test_emit_sql_statements.py`).
- Retention: `--retention-months 0` = no cut (Keith's "full history" option); 6..84 otherwise.
  **Keith chose 3.1 (30 Nov 09:08Z, "unless Rashieda says otherwise")**: switch-day candidates/profiles imports run with `--candidate-config deliverables/greenjobs_migration_2026-11-06/build/import/candidate_config_2026-11-30.json --retention-months 24`. Accounts (`accounts_import.py`, with every profile field and Jobs By Email subscription) and applications stay uncut; never run `--report alerts` live (it drops dormant members' alerts).
- Export bot: one pull at a time (`RunLock`, `.pull.lock` beside the manifest or in the temp dir for R2-only runs; a dead process's lock is taken over; on Windows a lock older than 12 h counts as abandoned, because `os.kill(pid, 0)` there sends Ctrl-C). The recruiters-vs-jobs cross-check now reports `FLOOR_PASS`, not `MATCH`.
- Browser layout tests pin Chromium's clock to the build's seed date (`phone_layout.mjs` / `r4_layout.mjs` argv[3]); on the wall clock a seeded job's closing date passes and `main.js` hides its apply form.
- **Real-data rehearsal** `ops/import_rehearsal.py` (28 Nov): `python3 execution/gtm_client_workflows/greenjobs_redesign/dpa_guard.py run -- python3 execution/gtm_client_workflows/greenjobs_redesign/ops/import_rehearsal.py --evidence deliverables/greenjobs_migration_2026-11-06/qa/evidence/import_rehearsal_<date>.json`. Needs `.tmp/greenjobs_dpa_signed.json` ({"signed_on", "signed_by": role only, no other key}) and the R2 env (`R2_BUCKET=greenjobs-archive`, keys, endpoint). Downloads every current (not superseded) file in `strategies_export/manifest.json` (sha256 checked; 288 files, 419 MB on 28 Nov), imports accounts (every holder) -> jobs -> applications, applies all accounts of BOTH sites before any job and all jobs before any application (an IE applicant may hold only a UK account), applies twice (second pass must change no table; `version` excluded), FK check, `reconcile_jobs.py` + `reconcile_accounts.py`, retention dry runs at 24 months and none. ~45 min. Gotchas: read SQL with `newline=""` (as wrangler does): `read_text()` turns a CRLF description's `\r` into `\n`, a false mismatch on ~75% of jobs; reconcile_accounts exits 1 until CV files exist (members with a CV need the Strategies CV drop, 3 Dec), so the rehearsal gates on accounts **present** and reports recovery reasons. `reconcile_jobs.py` on UK takes ~3 min. `--remote-d1` phase (28 Nov): loads the real SQL into a scratch remote D1, exports it, reorders the export with `ops/d1_dump_order.py` (a raw export replays `jobs` after its child tables) before restoring it into a second scratch D1, then deletes both; a file D1 refuses gets a counts-only `load_error_shape` (statements, longest, over the 100 KB statement limit, empty, CR / U+2028 / non-BMP / `\'` counts, first keyword mix, first bad index) in the evidence.
- **Production (GreenJobs' account), 28 Nov:** D1 `greenjobs` id `80afd052-3b92-419e-8ad9-b5b3d8fc445b` (WEUR, as the R2 buckets), schema + migrations applied (`d1 execute greenjobs --env production --remote --file build/d1/schema.sql`, then `d1 migrations apply greenjobs --env production --remote`); Pages `greenjobs-ie` / `greenjobs-uk` (pages.dev only). The production Worker deploy attaches the live routes, so it runs only in the switch-day promote. Corrected 2026-12-06 (checked with get_environment and a live accounts call): there is no proxy secret for api.cloudflare.com. The cloud environment variables `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` (and `GREENJOBS_CF_TOKEN`/`_B`) themselves hold the GreenJobs account (`6b0991…`, "Accounts@greenjobs.ie's Account") and reach only that account. The operator's own Cloudflare account is not reachable from cloud sessions until a separate token is added (proposed names `PRODCRAFT_CF_TOKEN` / `PRODCRAFT_CF_ACCOUNT_ID`). `ops/d1_import_capacity.py`: synthetic big-file import into a scratch D1 (refuses `greenjobs`); 250 MB loaded in 27 s, CRs intact; D1 serves no queries during an import.
- **Prod-scale synthetic staging data (6 Dec):** `ops/staging_synthetic_seed.py --env staging-gj [--execute]` writes generated rows at production's row counts (read-only COUNTs 6 Dec: jobs 19,499 IE / 53,678 UK, all `closed` so the public boards are unchanged, + job_facets/job_flags; employers 423/1,626; applications 24,113/254,248; accounts 171,527 + 180,075 account_sources; every address `@example.com`, ids carry `syn`) into the staging D1 via `wrangler d1 execute --file` (files ≤ 90 MB, statements < 90 KB). Idempotent: `ON CONFLICT DO NOTHING` + marker row `audit_log.action = 'staging.synthetic_seed'` (entity_id = SEED_VERSION); a re-run with the marker and the job count present is a no-op. Refuses a non-staging env, production's D1 name/id and a CLOUDFLARE_ACCOUNT_ID that is not the env's pinned account. Dry run (default) writes the SQL and prints the commands. Run it once per fresh staging D1, before `stage.sh` (the boards rebuild from `/api/stats`). Never production data.
- **Scheduled ops (28 Nov):** hourly `ops/go_live_monitor.py --state-r2 greenjobs-backups/monitor/state.json --send` and daily 19:23 UTC `ops/d1_backup.py --live` (GitHub runs it 6-7.5 h late, so it lands at night; was 02:23 until 29 Dec, which landed at 08:10-10:00 UTC. Never start a promotion while greenjobs-backup is running: the export blocks D1 and the promotion stops at its Time Travel step, run 52493863177) run as scheduled tasks in the cloud session "GreenJobs ops runner" (repo attached; Telegram + Cloudflare credentials from the environment). The GitHub workflows `greenjobs_monitor.yml` / `greenjobs_backup.yml` are the alternative once repo secrets exist (`GREENJOBS_MONITOR_READY`). Certificates are graded from crt.sh when TLS is intercepted (cloud sandbox); `ops/monitor_known_failures.json` takes dated entries (`until`). Check `employer_scope_gap` (9 Dec 2026): accounts that signed in on site S since the last run (at most 24 h back) with no active employer scope on S but an active `employer_accounts` link on the other site or a company-email-domain match to an `employers` row on S (webmail and greenjobs domains excluded) = alert, ids only, at most 200 rows read, 10 named per line; the window advances only once the answer was seen (ok, note, or an alert delivered with `--send`), so a dry run re-reports next run. Missing tables = unknown, not counted towards "monitor blind".
- **Hourly board count alert (28 Dec, GRE-6/H30):** workflow `greenjobs_board_counts.yml` runs `ops/board_counts.py --site both` at minute 23 of every hour against the live boards: every short link, sector link and printed count must equal the live job list, and no board may be empty when the list has jobs. Exit 1 = mismatch, 2 = a board could not be read; either fails the run and alerts. Drill: `workflow_dispatch` with `drill` on.
- Test-import evidence (counts only): `deliverables/greenjobs_migration_2026-11-06/qa/evidence/import_test_2026-11-27.json`. Delete each run folder after reading its counts (DPA).

## Panel review 24 Nov 2026: CSV-only cutover fixes (rethink_2026-11-24)

Each fix has a test (`tests/greenjobs_redesign/test_panel_2026_11_24_*.py`, `test_strategies_export_bot.py` "panel
review" block, `platform/panel_2026_11_24.test.mjs`).
- Sign-in: production `PASSWORD_SIGNIN_ENABLED = "0"` (email link only); `release.py check-config` refuses "1" while
  `LEGACY_PASSWORD_SCHEMES` is empty. The sign-in page tells username users to use the account's email, to check spam,
  and where to write (IE rashieda.ely@greenjobs.ie, UK info@greenjobs.co.uk, the board's published contact).
- Alerts without recorded consent: `accounts_import.py --alert-policy hold` (default) or `consented_only` = pending, no
  mail, no alerts; `carry` = active (service mail with one-click unsubscribe). Keith decides; re-import with the chosen
  policy converges. No confirm mail unless `--alert-confirm-mail` AND Worker `ALERT_RECONFIRM_ENABLED = "1"` (both off).
- Recruiters flagged Pending in Strategies keep posting rights (pending imported 0; source value kept raw); counted as
  `legacy_pending_recruiters_granted` in `reconcile_accounts.py` totals.
- CVs link by (site, CandidatePK): `--cv-index CSV` (CandidatePK, path [, SiteTag]) or `<cv-dir>/<site>/<CandidatePK>/<file>`;
  never by bare CVName. Ambiguous matches (several files, or one file for several people) are refused and listed
  (`cv_ambiguous`).
- Export bot: `--refresh REPORTS` re-pulls; Jobs By Email (undated) is re-fetched on every pull; keys carry
  `@<pull_id>` (`--pull-id`, default the interrupted pull's id, else today UTC). `--delta-since DATE` pulls one window
  per report (registrations, profiles, recruiters, jobs, applications, alerts) for the Wed/Thu/Fri/Sat deltas; the
  importers upsert. A window fully covered by a newer one is superseded; reconcile counts distinct rows by
  `id_column` (else the whole row). Totals: `--admin-totals` (typed from the admin UI) > page `total_regex` > cross-checks
  (Recruiters.NoJobs is a floor per recruiter: fail only if a recruiter has fewer jobs (by ClientFK) than its NoJobs,
  since live NoJobs omits expired/deleted jobs, 2026-11-27: Σ 1331 vs 19,260 ie JobPKs, none short;
  Σ Jobs.NoApplications vs Applications; ≤0.5% match, ≤2% warn, else fail; Σ HasCV
  reported as CV files expected). No total = UNMEASURED = exit 4 unless `--accept-no-total` (recorded).
  `--row-counts` is gone. A re-login that needs a new emailed code alerts on stderr at once; if none arrives within
  `--code-wait` the run writes `checkpoint.json` + `ALERT_needs_login_code.txt` and exits 6; re-running the same
  command resumes the same pull.
- Applications: rows equal on every cell are dropped before keys are assigned (overlapping windows never add an applicant).
- UK: `strategies_import.py` / `reconcile_jobs.py` refuse `--expect-site-tag` with `--site uk` (the 8 sector domains'
  rows live in the UK export).
- Mail streams: transactional (MAIL_FROM on send.*, key secret named by `MAIL_KEY_NAME`, cap `MAIL_DAILY_CAP` counting
  transactional only) and list (LIST_FROM_* on alerts.*, `LIST_MAIL_PROVIDER`, `LIST_MAIL_KEY_NAME`, `LIST_MAIL_DAILY_CAP`
  plus ramp `LIST_MAIL_RAMP_START` (production 2000), doubling while yesterday's hard bounces < 2% and complaints < 0.1%,
  else paused). Signed webhooks `POST /api/mail/events/{transactional|list}` (Svix, secrets named by
  `MAIL_WEBHOOK_SECRET_NAME` / `LIST_MAIL_WEBHOOK_SECRET_NAME`) write `mail_events` (migration 0012) and
  `mail_suppression` (hard bounce: all mail; complaint: list mail), which every send checks. check-config refuses a
  shared key, webhook secret or sender domain. Vendor and plan stay Keith's call; Resend is the default for both.

## Operator alerts to Telegram (2026-11-26)

`ops/telegram_alert.py --send --message "GreenJobs ..."` posts one line to the operator's own chat (env TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID). Operator order 26 Nov: phone push did not reach him, so alerts go to Telegram. Guards: the message must start with "GreenJobs " (exit 2 otherwise); dry-run without `--send`; the same message is deduped for 30 min (`.tmp/greenjobs_guard/telegram_sent.json`); the token is never printed. Exit codes: 0 sent, dry-run or duplicate; 1 send failed; 2 refused. The hourly scheduled task "GreenJobs live monitor (Telegram alerts)" calls it only for a failure confirmed by an immediate recheck, plus one "alive" line each morning after 08:00 UTC. Client email stays disabled in code; this path is operator-only.

## CI without GitHub Actions (2026-11-30)

GitHub Actions refuses every job on this repo (failed account payment / spending limit), so CI runs like the other ops: a cloud scheduled task runs `python3 execution/gtm_client_workflows/greenjobs_redesign/ops/ci_runner.py`. It fetches origin/main, skips a sha already in `.tmp/greenjobs_ci/ledger.jsonl` (`--force` re-tests), runs `run_tests.sh` in a throwaway `git worktree add` under `.tmp/greenjobs_ci/wt-<sha12>` (always `git worktree remove --force`; 20 min timeout; private TMPDIR `<system tmp>/greenjobs_ci_tmp`, because the export bot's run lock lives in the temp dir and a concurrent suite on the same machine fails two DPA tests; it must stay outside the repo or the PII guard refuses the import fixtures, and short or Chromium aborts in `dashboard_dom.test.mjs`), keeps the last 200 output lines in `.tmp/greenjobs_ci/logs/`, and exits 0 pass / no-op, 1 failed (or timed out), 2 infrastructure error (not recorded, retried next run).
On failure it prints one line naming the first failing tier/test; `--alert` sends it to Telegram through `go_live_monitor.telegram` (telegram_alert.py). `--status` posts a GitHub commit status (context `greenjobs-ci/cloud`); it is off by default because the cloud proxy refused it on 30 Nov ("Write access to this GitHub API path is not permitted through this proxy. (HTTP 403)"), and a refusal never fails the run. The ledger lives in `.tmp/`, so a fresh cloud container re-tests main once per session (acceptable: ~7 min).

## Switch-day helpers (floor walk 2, 1 Dec 2026)

- `ops/d1_dump_to_sqlite.py SRC DST [--batch N]` (T-1, 2 Dec): streams a `wrangler d1 export` dump into an on-disk
  SQLite for the reconcilers' `--d1-sqlite`. `--d1-dump` loads the whole production dump in RAM and every reconcile
  was killed (exit 137) on the 15 GB cloud container; the line-by-line single-statement build took 85 min, this
  batched one-transaction build is the fix. Both paths must be inside `$GJ_RUN_DIR` (exit 2 otherwise). Rows 6, 9b and
  9c run their reconciles serially (`sq`) for the same memory reason (~12 min for all six on 2 Dec).
- T-1 2 Dec result (archive import, `qa/evidence/t1_archive_2026-12-02.json`): import + apply 15 min; jobs gate exit 0
  both sites; accounts gate fails only on the 198 no-email holders (IE 190, UK 8) and exits 0 with the operator's
  exception (`qa/evidence/decision_no_email_holders_2026-12-02.md`).

- `ops/assemble_import_inputs.py`: export-bot manifest (R2 `--prefix`, repeatable) -> `$GJ_RUN_DIR/<site>_<name><suffix>.csv`
  (candidates -> registration), sha256 checked, windows concatenated under one header, a missing site/report = exit 3.
  `--changed-since PREFIX` (repeatable, every pull already imported) keeps only rows of id reports (ClientPK, CandidatePK,
  JobPK) that differ from the latest earlier download of that id, plus registration rows of this assembly's alert holders
  and changed profiles; writes `_full.csv` beside it for the reconciles. Dry run by default (manifests only); `--execute`
  only inside the run folder, with the DPA marker. Tests: `tests/greenjobs_redesign/ops/test_switch_day_helpers.py`.
- `ops/requeue_dry_applications.py --since <flip time> [--execute]`: sets `dry_run` -> `pending` for `source='apply'` rows
  created since the flip and inside the retry cron's 48 h window (src/index.js selection, asserted by the tests), so the
  cron mails them once. Refuses (exit 2) unless the checkout's production vars are live, `/api/health` serves that commit
  on both boards and `RESEND_API_KEY` is a Worker secret; rows older than 48 h exit 1 (forward by hand).
- Learnings: no Strategies report filters on a change date (Jobs/Recruiters `CreateDate`, members `registerDate`,
  profiles `dRegisterDate`, applications `ApplicationDate`; Jobs By Email undated), so edits to older rows need a
  full-range pull (27 Nov: jobs ~83 min per site, the rest 2-6 min). With commit B live and a Resend sending key set, the
  Worker cron mails real recipients without any visitor (expiry reminders, digests to consented imported alerts): the two
  sending keys go in right after the DNS flip (CUTOVER_RUNBOOK row 7c). An importer that keeps 0 rows writes no SQL file.
  Production has `workers_dev = false`: before the flip nothing can reach the Worker.

## Continuity layers from a D1 export (2026-12-28)

Register `docs/continuity/greenjobs.json`, open layers and drill steps `docs/continuity/greenjobs_layer_plan.md`. `--sqlite DB` is the
daily export turned into SQLite by `ops/d1_dump_to_sqlite.py`, inside `$GJ_RUN_DIR`.
- `ops/mirror_deploy.py [--sqlite DB [--at ISO]] [--live]`: read-only boards for Vercel, live jobs only, application forms replaced
  by an email link. Dry run by default. Since 29 Dec the jobs come from the public board API of each edition; `--sqlite` is the
  source when Cloudflare is down, and the only one with full adverts and employer apply links (the API cuts an advert at 1,500
  characters; the mirror ends it with an ellipsis).
  - Exit 2, nothing published, last copy stays: a board cannot be read after 3 tries, returns 0 jobs or fewer than its own
    `total`, or is not dated today; under 50 jobs or under half of the published copy's; a live job without a page. Exit 1: the
    build or the deployment failed. With `--sqlite` the two size checks run only with `--live`.
  - The published `gj-mirror.json` (job counts, time, tree hash) is what the size check compares with; 404 means no earlier
    copy to compare with. An unchanged tree is not deployed again.
  - The UK board lists jobs located in Ireland and abroad (85 of 169 on 29 Dec) that `build_site.py`'s location rule drops. The
    mirror marks its jobs `on_live_board`, which `build_site.py` and `validate_site.py` accept; no other build sets it.
  - Nothing schedules it: the public copy is as old as the last `--live` run (30 Nov until the next one). Re-run the dry run
    after any `build_site.py` change.
- `ops/staff_exports.py --sqlite DB --out DIR [--days 30]`: `jobs_live.csv` and `applications.csv` for staff. Personal data:
  written only inside the run folder.
- `ops/drill_application_retry.mjs --wrangler PATH [--evidence FILE]`: local drill, about 13 minutes: mail provider down, Worker restarted,
  cron delivers the stored application once. Synthetic data, no credentials, no real mail.
- `ops/maintenance_page.py --out DIR`: one self-contained page (`index.html`, `404.html`) for any static host.
- A layer is `ready` only after a real drill; `shared_domain` marks one that works but stops with the primary or a sibling layer.
- Tests: `tests/greenjobs_redesign/ops/test_continuity_layers.py`, `test_mirror_live_api.py` (API source and refusals).

## Matrix runner (2026-12-09)

`matrix_run.py` turns the 97-case TEST_MATRIX.md (commit b50f955f) into code. The cases live in
`tests/greenjobs_matrix/cases.json`; `tests/greenjobs_matrix/test_cases_registry.py` pins the count (97), the 43 P0 ids,
the schema and the counts by journey, status and needs.
- Inputs: `--env live|staging|staging-gj` (hosts from `deploy/environments.json`), `--needs` (default `live_ro`),
  `--ids`, `--sites ie,uk`, `--out` (extension optional), `--gap` (floor 1.0 s), `--sample-jobs` (default 6),
  `--plan` (offline counts). On staging-gj it sends the Access service-token headers from
  `GREENJOBS_SMOKE_ACCESS_CLIENT_ID/SECRET`, and only to board hosts.
- Outputs: `<out>.json` (meta, summary, one row per case and site) and a self-contained `<out>.html`. Rows have
  `{case_id, env, site, status, reason, evidence{url, assertion, screenshot, checks}, ran_at, duration_ms}`.
  Screenshots go to `.tmp/matrix/<date>/`. Default out: `deliverables/greenjobs_migration_2026-11-06/qa/evidence/matrix_<needs>[_<env>]_<date>`.
  Exit codes: 0 means everything passed or was NOT_AUTOMATED; 1 means any FAIL or BLOCKED; 2 means the runner broke.
- Status rules:
  1. PASS needs at least one assertion that executed and no failures.
  2. FAIL quotes the first failed assertion.
  3. BLOCKED quotes the sub-run error, or notes that no assertion ran. An answer marked `x-gj-render: stale-copy`,
     `static-fallback` or `static-unstamped` is a stored copy, not evidence: its row is BLOCKED.
  4. NOT_AUTOMATED names the case's `needs`: live_signin, inbox, staging_write, live_write, ci, or NOT-BUILT.
- Read-only by construction:
  1. Every browser request that is not GET/HEAD/OPTIONS is aborted. A POST self-test to a `.invalid` host must be aborted
     before the first page, or the run exits.
  2. Analytics hosts are aborted.
  3. The HTTP client refuses write methods.
  4. The only form submitted is the GET hero search. Alert and newsletter forms are never touched. The apply form is
     only rendered and checked.
  5. The expired-token probe uses a forged JWT for `expired-probe@example.invalid`, with no real user.
- Politeness: at most 2 browser contexts (laptop 1366x900, phone 390x844), one shared pacer of at least 1 s between
  navigations and HTTP requests, and a 6-job sample per site.
- Counts are checked against an independent recompute: a Python port of lib.js `filterJobs` (q, loc, sector) over the
  paginated `/api/jobs?view=board`, with closed jobs dropped by closing date. Counts are also checked against `/api/stats`.
- Edge cases:
  1. Staging has one host per site, so apex sub-runs are skipped with a note.
  2. Legacy sector domains (`build/dns/network_forward_map.json`) are checked on live only. Each must end at its map
     target with 200 and a valid certificate, the sector select must hold the sector, and the count must equal the
     recompute (conservation is the GRE-6 check).
  3. The closed-job check uses seed ids from `src/data/<site>.json` that are no longer listed and answer 410.
  4. Timings run from the cloud container through its egress proxy, so a PERF FAIL is a signal, not proof. Budgets:
     load 3 s on laptop and 4 s on phone, TTFB 800 ms, API max 800 ms (PERF_TEST_2026-11-22).
  5. Evidence masks `q`/email/name URL values and employer slugs (`/employers/*/`, `/browse-jobs/*/`), and never
     stores names, emails or CV text.
  6. The hero search is submitted with Enter in `#s-q`. Escape clears it, because it is `type=search`. A click on the
     button can land on an open typeahead suggestion on a phone, and a "place" pick empties `q`. Both were seen 9 Dec.
  7. Company pages are `/{ed}/employers/<employerSlug>/`. The job page is checked for a link to one. If there is no
     link, the company route for that job's employer is opened directly. The role links on the page are diffed as an
     id set against that employer's live roles. Live 9 Dec: job pages have no employer link, and company pages leave
     out roles posted that day. The page is not edge-cached (`cf-cache-status: DYNAMIC`).

Real state per case (2026-12-28): edit `tests/greenjobs_matrix/case_state.json`, then run `matrix_state.py --write`; it
generates `deliverables/greenjobs_migration_2026-11-06/qa/TEST_MATRIX_STATE.md` (`--check` fails when they differ). The
nightly job `matrix-offline` runs the `ci` cases whose files are on main; add an id there when its file is merged.
`test_case_state.py` also checks every code line and test title cited in `qa/B9_PARITY_SPEC.md`.

## H5: edge, boundary and negative cases on staging (2026-12-29)

`h5_staging_cases.py` runs the staff company, logo and job cases, and one regression case for each of the 9 defects of
2026-12-28, on both staging boards. `python3 execution/gtm_client_workflows/greenjobs_redesign/h5_staging_cases.py`
lists the cases and sends nothing.

  1. Mint BOTH sessions first (`mint_staging_sessions.md`, `--role both`). They last 2 hours, and a staging release signs
     the staff session out and uses up the handoff copy, so mint after the release, not before.
  2. Actions > `greenjobs-h5-staging` > Run workflow, from main. Input `release` (optional): the full sha staging must
     serve. Do not start it while one staging release runs and another waits: GitHub keeps only one waiting run per
     group and cancels the other.
  3. It takes about 5 minutes. Green = every case ran and passed and the clean-up counted 0 open test jobs and 0 enabled
     test companies. A missing session or service token gives NOT RUN, which fails the run.
  4. The result (`h5_results.md` and `.json`, no personal data) is on the run page and in the artifact for 90 days.
  5. Test data is named `ZZ H5 <run tag> ...` and stays on staging, closed and disabled. A run that was killed is
     cleaned by the next run. No email is sent: case `create.mail` checks it.
  6. A new case is one row in `CASES` (or in a table above it) plus the line that records its answer; a declared case
     that nothing records is NOT RUN. Change an expected answer only when the site was changed on purpose.

## Removing our own test data from production (A13, H16; 2026-12-29)

`ops/test_data_cleanup.py` (shared parts in `ops/cleanup_common.py`) removes the closed test jobs of the four internal
test companies, the applications made to them and their test CV files. Companies are matched by exact id, never by name.

  1. Dry run (default, about 5 minutes): `python3 execution/gtm_client_workflows/greenjobs_redesign/ops/test_data_cleanup.py`.
     It prints ids and counts, and writes `list.json` plus an undo export (full rows and test files, owner-only) to
     `.tmp/greenjobs_ops/test_data_cleanup/`. The export holds personal data of the test account: delete it when no
     longer needed, never commit it.
  2. An application from anyone but our test account goes on the ASK list and holds its whole job. When the owner says it
     is a test, repeat both steps with `--include-application <id>`.
  3. Also held: a job that is not closed, changed in the last 2 hours, saved by another account or linked to an import,
     or whose CV file is used elsewhere.
  4. Rows tied by a foreign key go with the job. Rows that only name the job (counters, saves of the test account, the
     list of jobs closed with a company) stay unless `--include-orphans` is given to the delete.
  5. Always kept: the companies, the test account and its CVs, `audit_log`, the credit and mail ledgers. Release checks
     use those companies and that account. `--show-kept` counts what hangs on them; there is no delete for them.
  6. Delete: `--execute --expect-count JOBS/APPLICATIONS/FILES` from the dry run. Each job is one all-or-nothing batch that
     does nothing if the job changed. It refuses while a backup or release runs. After a stop, run the same command again.
  7. A new table that refers to jobs or applications stops the script: add it to `JOB_REFS` or `APP_REFS` first.
  8. Tests: `tests/greenjobs_redesign/ops/test_test_data_cleanup.py`, `test_cv_duplicate_cleanup.py`.
  9. Rows left behind by a job that is already gone cannot be reached this way. `ops/test_data_leftovers.py` deletes the
     one reviewed list of 11 such rows (A13, 2 Jan 2027; dry run by default, undo export, a re-run finds 0). To avoid new
     ones, use `--include-orphans` with the delete above. Never put a time limit on a delete run: Cloudflare may slow it.

## Maintenance release gate (2026-12-15)

`release_count_gate.py` has two gate modes. `strict` (default) needs all 97 cases PASS. `maintenance` (staging CD, promote, post-deploy) still reports all 97 cases and makes them non-blocking only through the reviewable policy `deploy/release_impact.json`.

1. **Policy file.** It holds capabilities (paths, cases, tests, ci_jobs, deployed_by_promote, tooling), 15 baseline safety cases, non_runtime globs, migrations paths, production_only protections and the required CI jobs. In globs, `**` matches anything; `*` and `?` stay inside one path segment. A capability match wins over non_runtime.
2. **Impact rule (`impact BASE SHA`).** `git diff -z -M` from the last-known-good sha to the payload; both sides of a rename count. These block: an unmapped file (there is no "harmless" path); any migration; a capability whose tests are absent, unlisted or carry a skip marker; `blocks_in_maintenance`; and a capability that is neither deployed by promote nor tooling (for example `legacy_domain_redirects`, which promote does not deploy). Required cases = the baseline set plus the pre_deploy cases of every touched capability.
3. **Test harness.** Capability `ci_config` is `blocks_in_maintenance`. `greenjobs_ci.yml` runs from the payload checkout, so a payload that edits any file defining how the mandatory tests run could turn its own checks green. Those files are the greenjobs workflows, run_tests.sh, the worker package.json, package-lock.json and vitest.config.mjs, test/setup.mjs, requirements-greenjobs.txt, the security worker setup, conftest.py files and the pytest config files. Worker `platform_worker/test/**` files are test files (non_runtime).
3a. **Unowned cases.** A pre_deploy case that is in no capability must have its reason in `unmapped_pre_deploy_cases` (today: 4 cases for features that are not built yet).
3b. **Import rule.** A change to a worker source file also touches every module that imports it, through static, side-effect and dynamic relative imports, at both the base and the payload sha.
4. **Skip markers and assertions.** A listed test cannot vouch if it has any skip, conditional skip or todo marker: `.skip`, `.skipIf`, `.todo(`, `xdescribe`/`xit`/`xtest`, `pytest.skip(`, `pytest.mark.skip`, `skipif`, `@unittest.skip`, `pytest.importorskip`, or a node:test options object such as `{ skip: X }` or `{ todo: true }`. It also cannot vouch if it is empty or has no assertion (no `expect(` and no `assert`). That is why `test_sanitise_xss.py` is not listed for rendering_sanitisation: its node guard is a `skipif`.
5. **COVERED_BY_TEST.** A required BLOCKED, NOT_AUTOMATED or NOT_RUN case passes only if three things hold for every touched capability that lists it: its tests are OK; none of those tests, and no helper they import, changed between baseline and sha (the payload wrote them); and its CI jobs succeeded on the sha. Baseline cases can never be covered this way. Cases outside the required set are reported as `trend` and never counted as PASS.
6. **Protections.** J1-SIGNIN-006, J2-SIGNIN-001 and J3-PROFILE-001 are always PROTECTED_NOT_VERIFIED. A missing or failed staging protection blocks before deploy; a failed production post check fails `post-deploy`, which rolls the release back. J6-SMOKE-001 must PASS after deploy.
7. **Fail closed.** The whole evidence impact must equal the recomputed one. These all fail the gate: missing, stale, partial or failed evidence; a wrong sha, environment or artifact; a staging smoke run that is not `full`, not passing or has skips; an evidence impact that differs from the recomputed one; and a required CI check that is absent or not `success` (fetched per page, newest run per name).
8. **Dispatch input.** `greenjobs_cd_staging.yml` needs `baseline_sha` (the live LKG sha). `release.py promote --gate-mode maintenance` checks it against `lkg.json`.
9. **Ledger pull (fixed 15 Dec, D4).** Promote CI pulls `lkg.json` and `promotion_intent.json` from R2 into `$LEDGER` before `enforce_release_gate`; with no stored LKG it stops and names the `bootstrap_lkg: true` dispatch.
10. **Trusted CI fails closed (16 Dec).** `.github/workflows/greenjobs_trusted_ci_run.yml` runs the six mandatory jobs from pinned tooling against one exact candidate (`deploy/trusted_ci_candidate.txt`, or dispatch input `candidate_sha`). Suites record and continue, the evidence always uploads, then `trusted_ci.py verify --in-job` ends the job: a failed or errored job, a skip outside `trusted_ci.allowed_skips`, a missing record or report, a digest or overlay mismatch, a wrong sha, or a source-integrity violation fails it. Source integrity = payload hash manifests before the overlay, after it and after the suites plus the payload git status; the only tolerated non-harness change is ADDED files under `trusted_ci.scratch_allowlist` (`.tmp/**`, git-ignored, absent at checkout). The `verify` job repeats the check bound to GitHub (run, job conclusion, job log counts, artifact digest); only that PASS is authoritative. The `controls` job proves the gate fails for the right reason (a really-run broken candidate plus tampered copies of the real evidence). Edge: a test that prints `SKIP` and exits 0 counts as a skip, so the harness sets `PW_CHROMIUM`; a new legitimate skip must be declared by exact name with a reason, never tolerated by count.

## Presentation release lane (2026-12-20)

Operator-approved (19 Dec 2026) lane for presentation-only changes. `deploy/presentation_lane_guard.py` gates it in `greenjobs_cd_staging.yml` and `greenjobs_promote.yml`; both take dispatch input `lane` (`full`, default, or `presentation`) plus `baseline_sha` (production's last-known-good, full 40-char sha).

1. **Purpose.** Ship presentation files without the full test matrix: `deliverables/greenjobs_redesign_2026-09-22/`, `site/`, `build_site.py`, `templates/`, and the two worker files `platform_worker/src/render/pages.js` and `site_assets.gen.js`.
2. **Inputs.** `check --repo --baseline <sha> --sha <sha> [--out scope.json]` diffs `baseline..sha` (`git diff --name-only`) and writes `scope.json` (changed, refusals, tests, unmapped, ok). `tests --scope scope.json` prints the mapped node test files, one per line; exit 1 if the scope is not ok.
3. **Refusals (exit 1, `::error` per path).** A sha that is not a full 40-char hex; any path under `migrations/` or ending `.sql`; any `platform_worker/src/` file other than the two above; an empty diff. Unmapped paths are listed as evidence, not refused. `wrangler.toml` and `tests/` map to no test.
4. **presentation-tests job (staging CD).** Runs only when `lane == presentation`, after `authorize`, not a deploy dependency. Runs the guard, then the mapped tests (today all map to `tests/greenjobs_redesign/layout.test.mjs`) on both the baseline and the candidate after `build_site.py`. Only failures new versus the baseline fail the job; new R12 (screenshot) deltas go to `screenshot_review.txt` for a reviewer and never auto-pass. Artifact `greenjobs-presentation-scope-<sha>`.
5. **Deploy gates.** Staging deploy re-runs the guard before deploying. Promote re-runs the guard and then requires the newest successful cd-staging run of the sha to have a `presentation-tests` job with conclusion `success`, else it refuses. The full lane skips both.
6. **Unchanged.** Staging deploy, smoke and sanity, production smoke and rollback run exactly as in the full lane.
