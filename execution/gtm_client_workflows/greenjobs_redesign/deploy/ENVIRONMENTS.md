# GreenJobs release environments

Source of truth: `environments.json` (read by `release.py` and `smoke.py`) and the `[env.staging]` /
`[env.production]` sections of `platform_worker/wrangler.toml`. `release.py check-config` fails CI if they
disagree, or if an env section is missing a var (wrangler does not inherit vars or bindings into envs). It also fails on a staging/production difference that is not in `env_exceptions.json`, and on an entry there that no longer differs.

## Staging (our Cloudflare account)

| Resource | Name |
|---|---|
| Worker | `greenjobs-platform-staging` on `greenjobs-platform-staging.debanjan186.workers.dev` (IE), `greenjobs-platform-staging-uk` on `greenjobs-platform-staging-uk.debanjan186.workers.dev` (UK) |
| D1 | `greenjobs-staging` (`database_id` = `REPLACE_WITH_STAGING_D1_ID` in wrangler.toml) |
| R2 (CVs) | `greenjobs-cvs-staging` (smoke applies send no CV, so it stays empty) |
| Pages | `greenjobs-stg-ie` -> `https://greenjobs-stg-ie.pages.dev`, `greenjobs-stg-uk` -> `https://greenjobs-stg-uk.pages.dev` (each hosts the full two-edition build) |
| Mail | `DRY_RUN="1"`, `LIVE_CONFIRM=""`, `MAIL_PROVIDER="none"`, `MAIL_DAILY_CAP="0"`, pinned and checked by `check-config` |
| Data | Public job data only: `release.py` seeds `jobs` + employer names from `deliverables/greenjobs_redesign_2026-09-22/src/data/{ie,uk}.json`, link-mode, no apply email, no contacts (`assert_seed_safe` fails closed). No candidate or application data ever goes to staging; the only applications there are the smoke test's synthetic `smoke-test@example.com` and the real-browser smoke's `smoke-browser-{ie,uk}@example.com` (deploy/browser_smoke.mjs submits the on-page form; DRY_RUN, routed to the reserved `staging-applications-{ie,uk}@example.com` inbox, never mailed). |

### UK Worker (2026-11-20)

The Worker picks its site from the Host (`HOST_SITE_MAP`), and a workers.dev hostname belongs to one script, so
UK gets a second deployment of the same Worker: wrangler `[env.staging-uk]` (`environments.json`
`extra_workers`), name `greenjobs-platform-staging-uk`, `HOST_SITE_MAP` = only its own host -> `uk`, the same
D1 binding as `[env.staging]`. Chosen over a Worker route on a staging hostname because we own no spare zone
on this account and a route needs one; a second script needs nothing but a second deploy, and production
keeps its single Worker with zone routes (no production config changes).

- No cron (`triggers.crons = []`): the IE Worker's `*/10` cron already drains the shared D1; two would race.
- No Access app and empty `ACCESS_*` vars: `/admin` and `/api/admin` on the UK host answer `not_configured`
  (fail closed). Staff and the smoke write flow use the IE host; the admin payload names the site.
- No `BUILD_TOKEN` secret: export / import answer 503 / 401 on the UK host (the smoke's export check uses IE).
- `release.py stage` deploys it right after the primary (same `RELEASE_SHA`); `check-config` pins name,
  workers_dev, the D1 binding, the mail pins, every var, the single-host `HOST_SITE_MAP` and the empty cron.
- The UK Pages project builds with `--api-base` = the UK Worker host; its IE edition reads it with `?site=ie`.
- First deploy only: if wrangler fails with code 10007, enable workers.dev for the new script once
  (`POST .../workers/scripts/greenjobs-platform-staging-uk/subdomain {"enabled":true}`), as for the IE script.

## Production (GreenJobs' own Cloudflare account)

| Resource | Name |
|---|---|
| Worker | `greenjobs-platform`, routes `greenjobs.ie/api/*`, `/admin*`, same on `greenjobs.co.uk` (zones must be on the client's account first) |
| D1 | `greenjobs` (`database_id` = `REPLACE_WITH_PRODUCTION_D1_ID`) |
| R2 | `greenjobs-cvs` (CVs), `greenjobs-backups` (daily D1 backups from ops/d1_backup.py; create it with a lifecycle rule; promote takes a D1 Time Travel bookmark instead of an export) |
| Pages | `greenjobs-ie` -> greenjobs.ie, `greenjobs-uk` -> greenjobs.co.uk |
| Mail | `DRY_RUN="1"` until the operator says go-live (CUTOVER_RUNBOOK); the pipeline never flips it |

## Secrets (names only; values live in GitHub environments, never in the repo or logs)

| Name | GitHub environment | Used by |
|---|---|---|
| `CLOUDFLARE_API_TOKEN` | `staging` | stage: Workers Scripts Edit, D1 Edit, Pages Edit, R2 Edit on OUR account |
| `CLOUDFLARE_ACCOUNT_ID` | `staging` | stage |
| `GREENJOBS_SMOKE_ACCESS_CLIENT_ID` / `GREENJOBS_SMOKE_ACCESS_CLIENT_SECRET` | `staging` | smoke write flow: Cloudflare Access service token for the staging admin API only |
| `GREENJOBS_STAGING_BUILD_TOKEN` | `staging` | smoke export check; same value as the staging Worker's `BUILD_TOKEN` secret |
| `GREENJOBS_PROD_CLOUDFLARE_API_TOKEN` | `production` | promote / rollback, scoped to the client's account |
| `GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID` | `production` | promote / rollback (the client's account id) |
| `GREENJOBS_PROD_BUILD_TOKEN` | `production` | optional. Unset (today): each promote gives the Worker a fresh random `BUILD_TOKEN` and checks the export with it (H14, below). Set: must equal the Worker's `BUILD_TOKEN`; nothing is replaced |
| `GREENJOBS_PROD_ACCESS_CLIENT_ID` / `_SECRET` | `production` | optional: only when the hidden canary is switched on |

Worker runtime secrets (`RESEND_API_KEY`, `BUILD_TOKEN`, `LIST_MAIL_SIGNING_KEY`, `ACCOUNT_SIGNING_KEY` (accounts sign-in links; set on both staging Workers 2026-11-21, production before go-live)) are set per env with
`wrangler secret put NAME --env staging|production`; the pipeline never reads or writes them, with one exception.
Exception (H14, 29 Dec): `greenjobs_promote.yml` makes a random production `BUILD_TOKEN` per run, masked, and `release.py`
passes it to its own `wrangler deploy --secrets-file`, so it is part of the version `lkg.json` records (a separate
`secret put` would make a version the ledger does not know, and the next promote would be refused). The smoke then runs
`export_auth` with it and the value is gone when the job ends; a rollback brings back the older version's own value.
Rollback and recover smokes have no value, so they still say SKIP. A script that needs a lasting production token:
put it on the Worker and in `GREENJOBS_PROD_BUILD_TOKEN`, otherwise the next promote replaces it.
GitHub setup: environment `production` with a required reviewer and deployment branch `main` only.
Repository variable `GREENJOBS_STAGING_READY=true` switches CD to staging on (skipped until then).

## Gates, in order

1. `greenjobs-ci` (push to `main` on GreenJobs paths; not on branches or PRs since 29 Nov): secret scan, workspace SAST (ruff + semgrep + native rules)
   on changed Python, `node --check` on changed JS, `release.py check-config`, then `run_tests.sh` (all tiers)
   and `pytest tests/greenjobs_redesign/smoke`. SAST failure stops before tests.
2. `greenjobs-cd-staging` (CI green on a push to main): deploys that exact sha: D1 schema, migrations,
   public seed, Worker, both boards; then `smoke.py --mode full`; ledger artifact
   `greenjobs-staging-ledger-<sha>`.
3. `greenjobs-promote` (manual, `production` reviewer): the sha must be on main and its staging record a full
   smoke pass; records the previous Worker version, Pages deployments and D1 Time Travel bookmark; D1 export
   to `greenjobs-backups` (must contain `CREATE TABLE`; the runner copy is deleted); destructive pending
   migrations need `allow_destructive`; migrate, deploy Worker, deploy boards; read-only smoke (canary off by
   default); on failure, automatic rollback of the Worker and both Pages projects, then smoke again.
   D1 is never restored automatically; the rollback prints the Time Travel restore command for a human.
   Replaying a `greenjobs-backups` export into a new, empty D1 needs `ops/d1_dump_order.py --in dump.sql
   --out dump.ordered.sql` before `wrangler d1 execute <db> --remote --file dump.ordered.sql` (the raw export
   fails with `no such table: main.jobs`); Time Travel restore of the same database is unaffected.
   A first production deploy (no earlier Worker: wrangler code 10007) is recorded as `previous.first_deploy`;
   there is no version to roll back to, so `rollback` refuses it (exit 3) and `rollback.sh` runs
   `release.py unroute` instead (dry run unless `--live`; deletes only this Worker's routes on the two zones).

## Smoke checks (`smoke.py`)

health, job list (API, paginated) and board list page, KPI dashboard, security headers (Worker + boards),
`/api/stats` parity with the paginated list and every `data-stat` figure on the board's home page and KPI
dashboard (`data-stat="<path into /api/stats>"`, e.g. `salary.n_jobs`, `kpis.live`; a key the API lacks or a
different value fails, and zero marked figures fails), `job_page[site]` (each Worker host renders its first
board job at `/{site}/jobs/<slug>/` with JobPosting data), 20 sampled
redirects from `redirect_map.json` (deterministic per sha) answering 301 to the mapped target, which
answers 200, export auth (401 anonymous, 200 with token), `live_wiring[site]` (each board's API origin from
`environments.json` `api_base`, "" = the board's own host: `/api/config` answers the board Origin with CORS, and
the paginated `/api/jobs?view=board` set equals `/api/stats` `live_jobs`; the detail line shows the alert /
newsletter flags). Staging adds: create an email-mode and a link-mode
job (Access service token), poll until public (15 min ceiling, 30 s poll), apply in both modes (link: 409
`apply_externally`; email: 201 `dry_run`), close both (always, even after a failed check), expect 410.

## Closed at integration (2026-11-20)

- `GET /api/health` (no auth: release sha, Worker version, D1 reachability) and `/api/stats` `live_jobs` exist.
- A closed job answers 410 from `GET /api/jobs/{id}` (a draft stays 404).
- Access service tokens: a JWT whose `common_name` is on `ACCESS_SERVICE_TOKEN_IDS` reaches only the smoke paths
  (create, read, close a job) and `/api/admin/import`; everything else stays staff-only.
- The boards ship `_redirects` (this board's legacy URLs from `ops/generated/bulk_redirects.json`; the smoke
  samples the same rules) and `_headers` (CSP with inline-script hashes, HSTS, nosniff, Referrer-Policy,
  frame-ancestors; `X-Robots-Tag: noindex` unless `robots_index`). Query-string legacy URLs (`*.asp?...`) are
  the Worker table's job in production; Pages matches paths only.
- Staging is noindex (`robots_index: false`); production builds with `--robots-index --live-api --analytics production`.
- Boards -> Worker (2026-11-20): staging boards build with `--api-base <workers.dev origin>` (`api_base` in
  environments.json; one Worker host serves both editions through `?site=`; the Worker's `ALLOWED_ORIGINS` lists
  both Pages origins; `_headers` `connect-src` adds exactly that origin). Production: same host, no flag. GA4 is
  `analytics: "off"` on staging and `"production"` in production only (the Worker adds the tag only on the
  production hosts in `src/analytics.json`).

## Staging as deployed (2026-11-20, ledger: build/release_ledger/staging_2026-11-20.jsonl)

- Worker `https://greenjobs-platform-staging.debanjan186.workers.dev` (IE host), D1 `greenjobs-staging` (WEUR),
  boards `https://greenjobs-stg-ie.pages.dev`, `https://greenjobs-stg-uk.pages.dev`. Staff console path
  `/admin/` is behind Cloudflare Access (team `prodcraft.cloudflareaccess.com`, staff OTP; fail closed without it).
- First deploy: wrangler 4.166 uploaded the Worker, then failed on a follow-up API call (code 10007) because
  workers.dev was not yet enabled for the new script; enabling it once (`POST .../workers/scripts/<name>/subdomain`
  `{"enabled":true}`) fixed every later run.
- Access (enabled 2026-11-21): Zero Trust team `prodcraft.cloudflareaccess.com`, one Access app on the staging
  admin paths, staff by email OTP, and a smoke service token whose Client ID is on `ACCESS_SERVICE_TOKEN_IDS`.
  Token values live outside the repo; export `GREENJOBS_SMOKE_ACCESS_CLIENT_ID/_SECRET` before `stage.sh --execute`.
  CVs are attached to the application email and, with `CV_STORAGE=r2` (every env since 4 Dec, old-site parity) and a CVS binding, also stored with the application so the employer's applicants page lists them; without a binding (staging today) attach only.
- The staging BUILD_TOKEN secret is set on the Worker; its value is held outside the repo (pass it to smoke as
  `GREENJOBS_SMOKE_BUILD_TOKEN`).

## Staging in GreenJobs' account (`staging-gj`, 2026-11-30)

Why: the switch-day promote needs a staging record for the release sha, and the cloud session can reach only
GreenJobs' account. `staging-gj` is a second staging target (`kind: staging`) with the same code, pins and seed as
`staging`; ProdCraft's `staging` is unchanged and still works.

| Resource | Created 2026-11-30 (id) |
|---|---|
| Account | `Accounts@greenjobs.ie's Account` `6b0991735e0b119bf486ac8a99291402` (pinned: `release.py --execute` refuses another `GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID`) |
| workers.dev subdomain | `greenjobs` (account-wide; created by this run, none existed; production has `workers_dev = false`) |
| Worker IE | `greenjobs-platform-staging` -> `https://greenjobs-platform-staging.greenjobs.workers.dev` (first version `5164ce68-5089-4c7a-9249-2fbb92bfafb8`) |
| Worker UK | `greenjobs-platform-staging-uk` -> `https://greenjobs-platform-staging-uk.greenjobs.workers.dev` (first version `27f07f43-13f1-4ee1-b13a-bcc7d5ec20f0`) |
| D1 | `greenjobs-staging-2` `d7358cab-85f3-45cd-b926-24b58f59c991` (since 28 Dec 2026, a copy of `greenjobs-staging`, which stalled ~37 s at a time and is kept; `wrangler.toml` still says `greenjobs-staging` so the release checks match) (schema + migrations to `0012_mail_events.sql`, staging seed: 132 IE / 77 UK live jobs) |
| Pages | `greenjobs-gj-stg-ie` `7b6bc11a-7524-4ebf-8f25-ddfdf759e8c4`, `greenjobs-gj-stg-uk` `74f437ef-2ca5-4ab7-a0d5-7e5b5808bb5a` (`greenjobs-stg-*` and `greenjobs-staging-*` are taken on pages.dev) |
| Worker secrets | `LIST_MAIL_SIGNING_KEY`, `ACCOUNT_SIGNING_KEY` (both Workers), `BUILD_TOKEN` (IE): fresh random values, held outside the repo; rotate with `wrangler secret put NAME --env staging-gj` and store the BUILD_TOKEN as `GREENJOBS_SMOKE_BUILD_TOKEN` wherever the smoke runs |

No route, custom domain or DNS record; nothing named like a production resource. Run:
`GREENJOBS_STAGING_ENV=staging-gj GREENJOBS_RELEASE_TARGET=staging-gj bash deploy/stage.sh --execute` with
`GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID` / `_API_TOKEN` set (in the cloud session any token value: the proxy
injects GreenJobs' token).

**No Access yet (Zero Trust on GreenJobs' account from Wed 2 Dec).** `environments.json` `access: "none"`;
check-config requires every `ACCESS_*` var and `STAFF_EMAILS` empty and `ACCOUNT_DEBUG_HOOK="0"`, so `/admin` and
`/api/admin` fail closed (401 without a JWT, 503 `auth_unavailable` with any JWT). The smoke runs `full_no_access`:
every `full` check except the admin write flow, which is recorded as `SKIP write_flow` (`SKIPPED-no-access`, never
a pass), plus `admin_fail_closed[site:probe]` (anonymous console, anonymous API read and write, forged JWT, smoke
hook, dummy service-token headers: each must answer 401/403/503, else FAIL). `record-smoke` stores the skips and
`admin_fail_closed: pass|fail`; `verify-promotable` / `promote` refuse that record unless
`--accept-no-access-staging` is passed AND `admin_fail_closed` is `pass`, and the production record then carries
`staging: {env, smoke_mode, admin_checks: "skipped_no_access"}`. Once Access is on: fill the `ACCESS_*` vars of
`[env.staging-gj]`, set `access` to the team and `smoke_mode` to `full` (check-config ties the two).

**First live run (sha 22e25d1, 30 Nov): Workers + D1 deployed; Pages BLOCKED from the cloud session.** Pages direct
upload authenticates `/pages/assets/*` with a per-project upload JWT; the session proxy overwrites the
Authorization header with the account token, so wrangler fails `A request to the Cloudflare API
(/pages/assets/check-missing) failed. Authorization failed [code: 8000013]` (reproduced with curl). The Pages step
must run where the real token is held (GitHub CD with the token as a secret, or a local terminal). Smoke of that
run: FAIL (record `.tmp/greenjobs_release/staging-gj`): 23 pass incl. `health[ie|uk]`, `live_wiring[ie|uk]` (132 /
77 jobs, stats = list), `export_auth`, all 12 `admin_fail_closed` probes; 1 skip (`write_flow`); 26 fail, every one
a board check answering 522 because the Pages projects have no deployment yet.

## staging-gj at prod scale (6 Dec 2026)

**Data (done).** `ops/staging_synthetic_seed.py --env staging-gj --execute` loaded generated rows at production's
row counts (read-only COUNTs on D1 `greenjobs`, 6 Dec): jobs 19,499 IE / 53,678 UK (all `closed`, as 99.7% of prod,
so the public boards and stats are unchanged) + one job_facets and job_flags row each; employers 423 / 1,626;
applications 24,113 / 254,248; accounts 171,527 + 180,075 account_sources. Every address is `@example.com`, every id
carries `syn`; no production value was read or copied. 11 files, ~490 MB, loaded with `wrangler d1 execute --file`
(D1 serves no queries while a file imports). Marker: `audit_log` action `staging.synthetic_seed`, entity_id
`syn-v1-2026-12-06`; a re-run with the marker and 73,177 synthetic jobs present is a no-op. Re-run it after any
fresh staging D1. Migration 0016 (`jobs_site_updated`) is applied on staging-gj; the console list SQL on this data,
IE + UK x5 all at once straight against D1: 10/10 ok, burst 0.95 s, page 204 rows read, count 19,638 / 53,762 rows
(covering index). Deployed + smoked at `ae400a7` (stage.sh, 6 Dec): `smoke staging-gj (full_no_access): PASS`,
55 PASS / 2 SKIP (`write_flow`, `admin_list_concurrency`: both need the service token) / 0 FAIL; public boards
unchanged by the synthetic rows (stats 133 IE / 81 UK = list).

**Access with a service token (DONE 6 Dec, `access: board_service_token`, `smoke_mode: full`).** Access app
`e41ed8c2…` (pages.dev `/admin`, `/api/admin` of both boards; staff OIDC IdP + PIN for people) has a Service Auth
policy for the staging-only smoke service token. Since 15 Dec that is `greenjobs-staging-gj-github-actions`
(client id `77fce93529c875b10d5f39cbc79dcaa9.access`, Access policy "GreenJobs staging GitHub Actions" on the
STAGING-GJ app only, expires 15 Dec 2027); its pair lives only in the GitHub `staging-gj` environment secrets
`GREENJOBS_STAGING_GJ_ACCESS_CLIENT_ID` / `_SECRET` and must override the env's ProdCraft `GREENJOBS_SMOKE_ACCESS_*`.
No script rotates it (MISTAKES_LEDGER 22). The earlier token `bf831f2c…c88cef8.access` stays in Access but is no
longer allowlisted. `[env.staging-gj]` + `[env.staging-gj-uk]` list that id
in `ACCESS_SERVICE_TOKEN_IDS` (the Worker still limits it to `SERVICE_SCOPES`: create / read / close a job, the
console list, the smoke sign-in hook, the CV manifest; staff routes answer 403); `ACCOUNT_DEBUG_HOOK = "1"` on IE
only (the account flow runs on the IE board; `debugHookOn` also needs DRY_RUN + MAIL_PROVIDER none). Production's
`ACCESS_SERVICE_TOKEN_IDS` stays `""`. `release.py` check-config: `board_service_token` needs team domain, AUD,
staff list and exactly one `<id>.access`, goes with `smoke_mode: full`, and is refused on a production-kind or
live-mail environment. `smoke.py`: for that kind the write flow's admin calls and the account sign-in hook go
through the board hosts (Access is there; workers.dev keeps refusing every admin request); public reads and API
applies stay on workers.dev; ProdCraft staging is unchanged.

**Smoke full (6 Dec, 20:08 CET).** `stage.sh --execute` at `8f248ab` (code `61124c5`): `smoke staging-gj (full):
PASS`, 63 PASS / 0 SKIP / 0 FAIL, first run. `admin_list_concurrency` 10/10 200 (IE + UK x5), burst 0.7 s
(budget 15 s); admin create/close (email + link), job visible after 0 s, account sign-in on the IE board host, save
job, CV upload, stored-CV apply, sign-out all pass. Record `.tmp/greenjobs_release/staging-gj/deploy_record.json`
(+ `smoke.json`). Promote no longer needs `--accept-no-access-staging` for a staging-gj record.

**Mail (unchanged, gap).** DRY_RUN=1, MAIL_PROVIDER none: `apply[email]` and `account_apply_stored_cv` pass on
`delivery: dry_run` (recorded, never sent), so the full smoke proves no mail delivery. No test inbox the smoke can read exists (Resend's
`delivered@resend.dev` sink accepts mail but proves no inbox placement), `debugHookOn` (smoke sign-in hook) requires
MAIL_PROVIDER none, and the operator ruled on 2 Dec: no staging live-mail window. Real mail is first proven at the
prod release checklist (STANDING.md rule 3).

## Placeholders to fill before the first live run

`REPLACE_WORKERS_SUBDOMAIN` (environments.json + wrangler.toml), `REPLACE_WITH_STAGING_D1_ID`,
`REPLACE_WITH_PRODUCTION_D1_ID`. `release.py --execute` refuses while any is present.

## Local equivalents (dry-run by default; print the exact wrangler commands)

```bash
bash execution/gtm_client_workflows/greenjobs_redesign/deploy/stage.sh
bash execution/gtm_client_workflows/greenjobs_redesign/deploy/promote.sh --staging-record <staging deploy_record.json>
bash execution/gtm_client_workflows/greenjobs_redesign/deploy/rollback.sh --record <deploy_record.json>
# live: CI only (below). --execute outside GitHub Actions on main / release/* exits 3.
```

## CI-only deploys and hard gates (operator, 7 Dec 2026)

Staging and production are deployed only by GitHub Actions. `release.py stage|promote --execute` refuses unless
`GITHUB_ACTIONS=true` and `GITHUB_REF` is `refs/heads/main` or `refs/heads/release/*`; dry runs work anywhere.
Each prevents one failure seen on 7 Dec:

| Failure | Prevented by |
|---|---|
| (a) a stale branch's sha deployed by hand from a session | CI-only `--execute` (`ci_deploy_problem`); cd-staging checks the sha is on `origin/main` |
| (b) two sessions deployed one staging at once | primary: `concurrency: greenjobs-deploy-<env>` (cancel-in-progress false). Secondary guard only, against runs outside that group: R2 lock `release/<env>/deploy.lock` (`release_ledger_r2.py lock/unlock`, ttl 120 min, read-back; get→put→read-back is not atomic, so it is not a mutex; an unreadable lock fails closed: lock refuses, unlock exits 1) |
| (c) the stage chain exited 0 over a failed smoke | `smoke.py`: any SKIP in mode `full` fails; `record-smoke` exits 1 unless the smoke passed; `stage.sh` exits non-zero on either; `verify-promotable` needs 0 FAIL / 0 SKIP |
| (d) deploy records lost with the container | every run pushes `deploy_record.json` + `smoke.json` to R2 `greenjobs-backups/release/<env>/` and `<env>/<sha>/`; promote pulls the staging pair by sha inside its `production` job (fallback: the cd-staging artifact, flagged as an `::error::`; neither = promote stops) |
| (e) smoke Access token not the one staging-gj's policy allows | `release.py preflight --env <env>` (also run inside `stage/promote --execute`): toml pins, required secret NAMES, and the smoke client id must be in that env's `ACCESS_SERVICE_TOKEN_IDS` (reported by last 7 chars only) |

cd-staging order: sha on main → preflight → lock → deploy → full smoke → record-smoke → sanity
(`verify-promotable`) → R2 push → unlock. Promote: verify (sha on main) → `production` approval (once) → R2 pull of
the staging record (else the cd-staging artifact as an error; neither = stop) → `verify-promotable` (0 FAIL / 0 SKIP
for this sha) → preflight → lock → promote → read-only smoke (+canary) → automatic rollback on failure → R2 push →
unlock. The R2 pull sits in the `production` job because the ledger token exists only in environments.

Concurrency: a running deploy is never cancelled, but GitHub keeps only ONE pending run per group; a newer run
replaces (cancels) the pending one. Acceptable: each newer main sha contains the older ones, so cd-staging ships
the skipped sha's changes with the newer one; for promote, re-dispatch the sha you want if yours was replaced.

Target staging: repository variable `GREENJOBS_STAGING_ENV` (`staging` default, or `staging-gj`); the GitHub
environment of that name holds its secrets, so each environment's `GREENJOBS_SMOKE_ACCESS_CLIENT_ID/_SECRET` is
its own service token. Extra secrets: `GREENJOBS_LEDGER_R2_API_TOKEN` (R2 read/write on `greenjobs-backups` in
GreenJobs' account; in both `staging*` and `production` environments, never repository-level, so only jobs with an
`environment:` can use it); for `staging-gj`:
`GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN`, `GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID`,
`GREENJOBS_SMOKE_ACCESS_CLIENT_ID/_SECRET` (the `…c88cef8` token), `GREENJOBS_STAGING_BUILD_TOKEN`.

## Board figures from /api/stats (staging, 2026-11-20)

The static boards are built from the 2026-09-22 snapshot while D1 holds the seeded live set, so build-time
figures differ from `/api/stats` (seeded `posted_at` = the seed date, no closing dates, different salary
inputs). With `board_stats_from_api: true` (staging only) `release.py` GETs `/api/stats?site=` for each
edition right after the Worker deploy and passes it to `build_site.py --stats-json ie=... --stats-json
uk=...`; the build writes those values into every `data-stat` slot and the dashboard's `gj-dash` payload
(after validation, before `_headers`, so the CSP hashes cover the final HTML). The no-JS page then shows what
the live scripts show, and smoke `stats_parity` re-checks every marked figure. A figure that changes after the
deploy (a job closes, the date rolls over) fails the next smoke until the next deploy: the static fallback is
stale then, which is what the check is for. Production takes the same step since B5.3 (3 Dec 2026: the raw
HTML title said 168 / 92 live while the list showed 106 / 84): `board_stats_from_api: true` with `stats_base`
= the www origins, read right after the Worker deploy.

## Retired staging Pages projects (2026-11-21)

`greenjobs-staging-ie` and `greenjobs-staging-uk` are RETIRED (not deleted, left untouched). Their `pages.dev` edge cache
held week-long copies of the removed `/ie/for-keith/` and `/uk/for-keith/` pages (s-maxage=604800, set before the
2026-11-21 cache fix) and a `pages.dev` host cannot be purged. Staging boards now live on fresh projects
`greenjobs-stg-ie` / `greenjobs-stg-uk` (created with `wrangler pages project create --force`); the staging Workers'
`ALLOWED_ORIGINS` are exactly those two origins.

## Canonical host and www routes (GAP 2, 2026-11-21)
The live sites are canonical on **www.** (`http://greenjobs.ie/` and `http://greenjobs.co.uk/` answer 301 to
`https://www.<zone>/`; the apex has no HTTPS today; every absolute link on the live homepages is www). So
`[env.production]` routes every board path on `www.<zone>` and keeps each apex twin, plus an apex catch-all
`<zone>/*`; `CANONICAL_ORIGIN_IE/UK` = `https://www.greenjobs.ie` / `https://www.greenjobs.co.uk`. The Worker answers
any apex request with 301 (308 for writes) to the same path on www (`index.js twinRedirect`); `/api/health` answers on
any host. There is no `www.<zone>/*` route: www home, guides and assets stay on Pages. The apex DNS record must be
proxied (orange cloud) for the catch-all to see it. `tests/greenjobs_redesign/platform/routes.test.mjs` fails if a
production route lacks its www twin, if the apex catch-all is missing, or if a www catch-all appears.

## Staging board host is Worker-rendered (GAP 1, 2026-11-21)
Before: staging's board host (`greenjobs-stg-*.pages.dev`) served the static `build_site.py` job pages and the Worker
301'd its HTML to them, so D1-rendered job pages were never exercised. Now each staging Pages project carries
`pages_proxy/_worker.js` plus a `_routes.json` that `release.py` generates from `[env.production]` routes (exactly the
paths production routes to the Worker for that edition: `/api/*`, `/admin*`, `/employer*`, `/jobs*`, `/{ed}/jobs*`,
`/{ed}/sectors/*`, `/sitemap-jobs.xml`; the static `/{ed}/sectors/` overview excluded). Those paths go to the
edition's staging Worker through the Pages service binding `GJ_WORKER` (release.py PATCHes the project config; no
binding = a loud 502 `x-gj-render: proxy-unbound`), with method, body, headers and the board host intact; the Workers
map their pages.dev host in `HOST_SITE_MAP`. Every other path is plain Pages (`_headers`, `_redirects`), as on the
production zone. Worker board pages carry `x-gj-render: worker`. Smoke: `job_page[*]` requires that header at the
board host; `board_job_page[open-*]` / `[closed-*]` require a job posted through the admin API to answer 200
(JobPosting) and then 410 at `https://greenjobs-stg-ie.pages.dev/ie/jobs/<slug>/`, both from the Worker; the browser
apply now posts same-origin to the board host, as production will.

Finding from the first run: `/jobs*` routed to the Worker shadows the Pages rules for old job URLs
(`/jobs/<n>/<title>.asp`; the Worker sent them to `/uk/jobs/<n>/<title>.asp`, a 404). Fixed in `index.js`: such a
URL 301s to `/{ed}/jobs/<n>/` while the job is live, else `/{ed}/jobs/`, the same targets `build_site.py` writes.

## Worker CPU on staging (measured 2026-11-21)
`wrangler tail greenjobs-platform-staging --format json` (cpuTime / wallTime per request), staging D1 with ~150 live IE
jobs, 40 list requests (`/ie/jobs/?r=N`) and 56 job-page requests (30 jobs x 2) at the board host via the binding;
no edge cache (unique queries):

| Path | n | CPU p50 | CPU p99 | wall p50 | wall p99 |
|---|---|---|---|---|---|
| job list `/ie/jobs/` | 40 | 19 ms | 37 ms | 495 ms | 870 ms |
| job page `/ie/jobs/<slug>/` | 56 | 16 ms | 26 ms | 227 ms | 800 ms |

Both p50s are above the Workers **Free** plan's 10 ms CPU limit per request: plan production (GreenJobs' account) on
Workers Paid (30 s default CPU limit); on Free, these pages risk error 1102 under load (staging's plan not checked). Whole-script figures are also in the
GraphQL Analytics API (`workersInvocationsAdaptive`, `quantiles { cpuTimeP50 cpuTimeP99 }`, microseconds; no path
dimension, so per-path needs tail). Re-measure: run the tail, request the paths, parse `cpuTime` by path.

## Accounts on staging (2026-11-21)

`ACCOUNTS_ENABLED="1"`, `EMPLOYER_POSTING_ENABLED="1"` and `ACCOUNT_CV_STORE="d1"` (R2 is still not enabled on our
account, code 10042) on both staging Workers; `ACCOUNT_DEBUG_HOOK="1"` on the IE Worker only (the hook needs the
Access service token and the dry-run pins). `release.py stage` imports the synthetic smoke account
(`tests/greenjobs_redesign/fixtures/strategies/accounts_smoke/`, every address @example.com or the step stops)
through the real accounts importer; `smoke.py` then signs in, saves the smoke job, uploads a CV and applies with it
(DRY_RUN) on the board host (`/ie/account/*` is a production route, so the Pages proxy sends it to the Worker).
Production: `ACCOUNTS_ENABLED="1"`, `ACCOUNT_CV_STORE="r2"`, `ACCOUNT_DEBUG_HOOK="0"`, `EMPLOYER_POSTING_ENABLED="1"`
(check-config refuses the hook or the D1 store there).

Switch flags (2026-11-22): `ALERTS_ENABLED`, `NEWSLETTER_ENABLED`, `EMPLOYER_POSTING_ENABLED` and `ACCOUNTS_ENABLED` are
`"1"` in every Worker section of staging and production (`release.py` `SWITCH_FLAGS`; check-config refuses a
difference), so a staging smoke PASS covers the production feature set. Staging mail stays off through `DRY_RUN="1"`
and `MAIL_PROVIDER="none"`.

## Mail capacity (2026-11-22, production caps in `wrangler.toml`)

**Superseded 1 Dec 2026 by the real export** (`deliverables/greenjobs_migration_2026-11-06/qa/evidence/mail_volume_2026-12-01.json`):
4,515 applications in the last 12 months (peak month 597, busiest day 46, both boards) and 109 alert subscriptions
(80 addresses), not 76,191. Both streams run on GreenJobs' one Resend Pro team (50,000/month shared, overage off),
each on its own domain and key: `MAIL_DAILY_CAP` 1,300 (`APPLY_MAIL_RESERVE` 200, `OPS_ALERT_MAIL_RESERVE` 50) +
`LIST_MAIL_DAILY_CAP` 300; 31 x 1,600 = 49,600 <= 50,000 (`release.py check-config` enforces it). The table below is
the 22 Nov estimate, kept for the record.

**Inputs.** No live "Jobs By Email" count exists yet: `DATA_INVENTORY_2026-11-21.md` E38 has no figure and
`rethink_2026-11-20/FACTS.md:20` says the alert subscriber count is unknown. Until the full export arrives the
ratio comes from the REAL_HEADERS fixtures (`tests/greenjobs_redesign/fixtures/strategies/accounts/`: IE + UK = 7
members, 2 subscribers, 3 alerts = 0.4286 alerts per member) times the live membership (KA:24: 147,681 UK + 30,097 IE
= 177,778 candidates). Re-run on the real export, per site, and replace the numbers below:
`python3 execution/gtm_client_workflows/greenjobs_redesign/accounts_import.py --site ie --registration-csv ... --alerts-csv ... --mail-capacity [--members-total N]`
(test: `test_accounts_import.py::test_mail_capacity_from_the_real_header_fixtures`).

| Figure | Value | How |
|---|---|---|
| Alerts at the switch | 76,191 | 3 / 7 x 177,778 |
| Peak digests per day | 76,191 | one daily digest per alert (as live), every alert with a match that day |
| `LIST_MAIL_DAILY_CAP` | 95,239 | peak x 1.25 headroom |
| Transactional per day (switch week) | 8,889 | sign-in links: 5% of members a day, plus applications |
| `MAIL_DAILY_CAP` | 106,350 | (76,191 + 8,889) x 1.25 |
| `LIST_MAIL_RUN_CAP` | 95 per tick | cron `* * * * *` in production: 95 x 1,020 ticks (07:00-24:00 UTC) = 96,900 a day >= 95,239 |
| `LIST_MAIL_SEND_INTERVAL_MS` | 600 | 95 x 0.6 s = 57 s, inside the minute; ~1.7 requests/s, under Resend's default 2/s |
| D1 per tick | ~7 queries per mail, ~665 | under the 1,000 queries per Worker invocation (Workers Paid); Free (50) cannot run this |
| Peak per month | 2,285,730 | 76,191 x 30 (+ ~62,000 one-off sign-in links in the switch week = 2,347,953) |

A day's digests the cap cuts are not lost: the watermark (`alert_meta.last_digest_at`) only moves when a digest goes,
so the next day's digest carries those jobs. Application retries now run every minute too (still inside their 48 h
window, `Idempotency-Key` = application id: never a double send).

**Resend plan check (pricing page read 2026-11-22).** Pro $20/month = 50,000 emails/month, no daily limit. Peak need
2,285,730 a month is **2,235,730 over Pro**. The plan that covers it is **Scale 2.5M: $1,150/month for 2,500,000
emails** (Scale 1.5M, $825, is 785,730 short at peak; Enterprise is custom above 2.5M). The average month is lower
(a digest with no new matching job is never sent; ~15 hand-posted jobs a month, KA:24, plus the feed), so: start on
the plan the measured month needs, keep the caps as the ceiling, and re-check the first live week from the
`mail.send` audit rows. Also ask Resend to raise the API rate limit above 2 requests/s before the switch (the
600 ms interval keeps us under it meanwhile). Spend is a go-live decision with the operator's word; nothing here is
deployed.

## Password sign-in and suppression (migration 0008, 2026-11-22)

- `PASSWORD_SIGNIN_ENABLED="1"` on staging and production: members and recruiters sign in with their Strategies
  password (email or recruiter username); the email link stays as fallback; an account with no imported hash uses
  the link only. `LEGACY_PASSWORD_SCHEMES=""` until Strategies states its scheme (then e.g. `"sha1"`, with
  `LEGACY_PASSWORD_TEXT_ENCODING` / `LEGACY_PASSWORD_SALT_ENCODING`); the importer takes the same scheme
  (`--passwords-csv ... --legacy-hash-scheme <scheme>`). First good sign-in re-hashes to PBKDF2-SHA256 at 100,000
  iterations (the Workers WebCrypto maximum) and deletes every legacy hash of the account. 5 failures per login per
  15 min, 10 attempts per IP per 10 min, one answer for every miss.
- Suppression: `accounts_import.py --suppression-csv` (email + type [+ list, date]) -> `mail_suppression`. Hard
  bounces block every mail (sign-in links and applications included); unsubscribes and complaints block every list
  mail (alerts, confirmations, newsletter) but never a sign-in link the holder asks for. Import the suppression file
  before (or with) the alerts: a suppressed address's alerts are kept as 'unsubscribed'.

## QA fixes (2026-11-22: Q-RL, Q-HDR / P25, Q-PERF-APPLY, Q-RB-UK, Q-DEPS, U-E3)

- **Shared rate limits (Q-RL).** Every limit (`RATE_APPLY_PER_10MIN` per IP and per address, `RATE_SIGNIN_PER_10MIN`,
  `RATE_PASSWORD_PER_10MIN`, `RATE_ALERTS_PER_10MIN` for alerts + newsletter, `RATE_ADMIN_PER_MIN`, the 20/10 min
  sign-in verify limit) counts in one Durable Object per (scope, hashed key): `src/rate_counter.js`, class
  `RateCounter`, binding `RATE_COUNTER`, SQLite-backed migration `v1-rate-counter`, declared in `[env.staging]`,
  `[env.staging-uk]` and `[env.production]` (each Worker its own class: no cross-script binding, so rolling one back
  never breaks the other). `release.py check-config` refuses an env without the binding or the migration. A DO
  outage falls back to the per-isolate window (logged), never to a blocked request. Per-address caps that were
  already in D1 stay there (3 sign-in links per address per hour, 5 password failures per login per 15 min).
  Rollback note: Cloudflare does not roll a Worker back across a Durable Object migration, so the first rollback
  target for production is the first release that carries `v1-rate-counter`; deploy that release to production
  before relying on `rollback.sh` there.
- **Security headers (Q-HDR, P25).** `src/security_headers.js` adds HSTS (1 year, includeSubDomains),
  `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, nosniff and a
  CSP to every Worker response (a header a route sets itself is kept: staff consoles keep `CONSOLE_CSP`). HTML gets
  the same policy as the Pages `_headers` file (`build_site.pages_headers`): `script-src 'self'` + the sha256 of each
  inline script in that response + `https://www.googletagmanager.com`; GA4 collection hosts in `connect-src` /
  `img-src`; `img-src 'self' data:` covers the self-hosted banners (`/assets/banners/`) and logos; `frame-ancestors
  'none'`. Other responses get `default-src 'none'; frame-ancestors 'none'`. The staging Pages proxy
  (`pages_proxy/_worker.js`) passes the Worker's headers through and sends the same set on its own 502.
  Production zones can additionally set HSTS zone-wide (SSL/TLS > Edge Certificates); not required.
- **Apply latency (Q-PERF-APPLY).** `/api/apply` runs the IP limit with the form parse, the job / dedupe lookups with
  the per-address limit, then the insert, and answers; the audit rows and the delivery (mail + `delivery_status`) run
  in `ctx.waitUntil`. Answer `delivery`: `dry_run` on staging, `queued` for a live send (the cron retries a failed one
  for 48 h). A live application with an attached CV that is not stored (`CV_STORAGE=attach`) still sends before it
  answers, because the cron cannot re-attach the CV (502 `delivery_failed` on failure, as before).
- **Rollback of every Worker (Q-RB-UK).** `release.py` records `previous.extra_worker_versions` (staging-uk) on
  stage and promote, and `rollback` rolls each extra Worker back after the primary; a record without a target for
  every extra Worker is refused ("rollback target missing") instead of rolling back half the environment. Stage now
  records `previous` too, so a staging ledger row is a rollback target.
- **pillow 13.0.0 (Q-DEPS).** `requirements-greenjobs.txt` pins the fixed release (12.3.0 had 42 advisories);
  `pip-audit -r requirements-greenjobs.txt`: no known vulnerabilities (2026-11-22).
- **Resend sending subdomain (U-E3).** Resend sends only from **`send.greenjobs.ie`** and **`send.greenjobs.co.uk`**
  (DKIM, SPF and return-path records on those names). Never `mail.*` / `webmail.*`: `mail.greenjobs.ie` and
  `mail.greenjobs.co.uk` are the existing mail-server hosts (A 185.43.232.13; `mail.greenjobs.co.uk` is the .co.uk
  MX). `MAIL_FROM`, `LIST_FROM_IE`, `LIST_FROM_UK` (e.g. `GreenJobs.ie <alerts@send.greenjobs.ie>`) are checked by
  `release.py check-config`: any other sender domain fails the release. CUTOVER_RUNBOOK T-2 carries the DNS step.

## Release branches (release/*, operator approval 14 Dec 2026)

Completed fixes can ship from a `release/<name>` branch without shipping unrelated work on main.

1. Authorize on main first. `deploy/release_branches.json` on main lists the branch and the EXACT 40-hex shas allowed to
   deploy (`{"releases": {"release/<name>": ["<sha>"]}}`). Pinning the sha is the review of everything the branch
   controls: its own `greenjobs_ci.yml`, tests and `platform_worker/package-lock.json`.
2. Push the branch. greenjobs-ci runs from the branch; greenjobs-cd-staging (always main's YAML) runs the `authorize`
   job (no secrets, no deploy queue), then the staging deploy and full smoke for that sha.
3. Promote from main with `release_branch=release/<name>` and `sha=<sha>`. The verify step runs
   `release_branch_gate.py` from main: branch allowlisted, sha authorized and on the branch, and the 11 release-tooling
   files identical to main. Production environment approval, the R2 deploy lock and automatic rollback are unchanged.
4. Staging is shared: main and release/* use one concurrency group and one staging database; evidence is keyed by sha.
5. After the production release, reconcile the fixes forward into main by a normal PR.
