# GreenJobs go-live guardrails: what breaks, how we know, who hears (Thu 26 Nov 2026)

Internal, operator only. Never sent. Answers the operator's question: "have we tested the negative test cases? If
something breaks, how do we know, and what guardrails do we have in place?" for the Thu 3 Dec switch to Cloudflare
(Worker + Pages + D1 + R2). Paths: `GJ/` = `execution/gtm_client_workflows/greenjobs_redesign/`, `D/` =
`deliverables/greenjobs_migration_2026-11-06/`. Every result below was run in this session (26 Nov, 16:00-17:00 UTC);
exit codes are quoted. Nothing was sent, drafted or written to production.

## 0. Short answer

1. **Negative tests: yes for most failure modes, and they pass, with one regression.** At HEAD: ops pytest 131
   passed / **2 failed** (both `test_ask_lint.py`; 133/133 earlier in the session, before commit 648184ee changed
   `CLIENT_STEPS.json` at 16:40); `ask_lint.py --self-test` **exit 1** (it gates client email, not the site).
   `dns_watcher.py --self-test` exit 0 (10 fault fixtures); Worker uptime cron 6/6; Worker suite 364 + 26 pass / 0
   fail (delivery failure, cap, bounce/complaint suppression, D1 errors); release/rollback smoke pytest 106 passed,
   exit 0. Full suite `run_tests.sh` **exit 1**, only from the 2 ask_lint failures. Four modes had **no committed
   test** (redirect loop, 5xx, TLS failure, R2 write failure). I proved each with an ad hoc fault-injection run
   (Appendix A, all PASS, exit 0).
2. **How we would know: today, only through the hourly phone-push task** (decided, `trig_018DZQWcu9rX7B65ibMGK4u8`,
   created 16:41Z, first run 17:41Z; at 16:52Z `get_trigger` still shows no `last_run`, so it **has not fired yet**). It covers DNS/mail parity now and HTTP/posting
   checks from 3 Dec. **No GitHub Action, no Worker cron and no machine schedule runs any probe.** The only scheduled
   GitHub job is the weekly dependency audit. The Worker uptime cron is off (`UPTIME_ENABLED = "0"` in every env).
3. **Nobody is alerted for:** application emails failing, Resend bounces or cap hits, Worker exceptions, backup age,
   legacy URL 404s, certificate expiry. Section 2 ranks these with the smallest fix for each.

## 1. Failure-mode table

Legend. Negative test: **C** = committed test that injects the fault (file::test), **A** = ad hoc fault injection run
today (Appendix A), **none**. "Runs" = where and how often it actually runs today, not what the docs intend.

| # | Failure mode | Detects it | Negative test + result | Runs where / how often (today) | Alerts whom, how | Response + rollback |
|---|---|---|---|---|---|---|
| 1 | Site down / 5xx | `GJ/ops/uptime_probe.py` http checks (20 hosts, final answer must be 200 on the right host); Worker `src/uptime.js` (2xx/3xx) | C `test_probe_incidents.py::test_wrong_host_wrong_sector_path_and_errors_fail` (timeout) PASS; A "503 on UK -> fail" PASS; C `uptime_cron.test.mjs` down URL 6/6 PASS | Probe: by hand (RUNBOOK 2: "Daily, by hand"); hourly push task from 3 Dec. Worker cron: **off** | Probe: local incident + outbox draft only (sending refused). Push task: phone push. Worker cron: would email `OPS_ALERT_EMAIL` if switched on | RUNBOOK 8 triage: `/api/health`, last deploy in ledger; `GJ/deploy/rollback.sh --record` (Worker + both Pages); DNS fallback ROLLBACK_RUNBOOK |
| 2 | Wrong host or redirect loop | Probe `follow()` (max 5 hops, final host must match) | C wrong host / old host PASS; A redirect loop -> "too many redirects" PASS (no committed loop test) | As row 1 | As row 1 | As row 1; Bulk Redirect or Worker table fix forward |
| 3 | Sector domain redirects broken | Probe: must land on `/sectors/<slug>/`; `redirects.py` build aborts exit 2 on an unserved target | C `test_redirects.py::test_sector_domains_forward_to_sector_pages`, `test_redirect_targets_resolve.py::test_sector_forwards_cover_bare_and_www_for_all_8` PASS; A "sector to homepage -> fail" PASS | Probe as row 1. **Sector rows are `optional` scope: they never open an incident** (`test_optional_network_domains_never_open_incidents`) | Push task only if its prompt treats them as failures (see 3.4) | Fix Bulk Redirect list in Cloudflare; 123 Reg NS rollback ROLLBACK_RUNBOOK group 3 |
| 4 | Legacy URL 404s | `redirects.py crawl --live` (M2: two-hop 200s only); build-time route check | C `test_crawl_counts_two_hop_200s_only`, `test_unserved_target_aborts_the_build`, `test_resolver_catches_the_x3_and_j14_failures` PASS | Crawl: **by hand only, never scheduled** | Nobody (crawl writes `redirect_crawl.json`; metrics M2 graded only when metrics is run by hand) | Add rows to Worker fallback table / Bulk list, redeploy |
| 5 | Job posting / staff console / jobs API / apply endpoint down | Probe posting checks: `/admin/` not 5xx/404, `GET /api/jobs` 200, `OPTIONS /api/apply` 2xx; sev-1 incident | C `test_posting_outage_opens_one_sev1_incident_and_alerts_immediately` PASS; A 500/404/502 all fail + map to sev-1 PASS; C `integration_gaps.test.mjs` "/api/health answers 503 when D1 is unreachable" and `worker.test.mjs` "errors are JSON codes" (DB throws -> 500) PASS | Probe by hand; push task from 3 Dec. Live today: exit 1 (expected: www hosts still Strategies, `/api/jobs` 404) | Push task phone push; incident file local | Rollback Worker (`rollback.sh`); go/no-go item 7 is the pre-switch proof |
| 6 | Application emails not delivered | Worker `deliverApplication`: `delivery_status = failed`, `delivery.failed` audit row, cron retries 48 h; `opsAlert` mail to `OPS_ALERT_EMAIL` | C `audit_fixes.test.mjs` #21 (hung provider -> failed + one alert), `worker.test.mjs` scheduled retry, `eye_review_r3` R3-1 (502 delivery_failed, no silent CV loss) PASS | Worker, on every apply + every-minute cron (production) | **Nobody**: `OPS_ALERT_EMAIL = ""` in production, and code-sent alert mail conflicts with the 26 Nov rule. Audit row + `console.error` only | Staff read applications in the console; fix provider; cron re-sends within 48 h. Note production is `DRY_RUN = "1"`, `MAIL_PROVIDER = "none"` until the Thu 09:00 flip |
| 7 | DNS / MX drift | `dns_watcher.py --parity` (`dns_parity.py`): baseline == Cloudflare == dns.google == cloudflare-dns.com; delegation; www 200 (2 runs); MX + SPF | `--self-test` exit 0, 10/10 fixtures (wrong MX, missing record, TXT split no-alert, different TXT, wildcard, wrong wildcard target, exclusion, extra record, mixed NS, www streak); C `test_dns_watcher.py` + `test_dns_parity.py` PASS. Live today with the operator token: **exit 0, all 10 OK** | Hourly push task (from 17:41Z today) | Phone push | ROLLBACK_RUNBOOK triggers 1-5: fix in Cloudflare zone first; NS rollback by Diana per registrar group |
| 8 | Certificate failure | Probe: TLS error fails the check with the error type | A `SSLCertVerificationError -> fail` PASS (no committed test) | As row 1 | As row 1 | Cloudflare Universal SSL (go/no-go 12). **Expiry is not monitored**: `*.greenjobs.ie` mail cert expires 2027-01-04 and cannot auto-renew (ROLLBACK_RUNBOOK risk 1) |
| 9 | D1 data loss or bad migration | Pre-deploy: run_tests tier 1 (every migration twice, fresh + old schema); `release.py` destructive detection; promote records a D1 Time Travel bookmark before migrating; post: restore drill | C `test_release.py::test_destructive_detection`, `test_promote_refuses_destructive_without_flag`, `test_promote_without_bookmark_blocks_migration`, `test_promote_failed_bookmark_call_blocks_migration` (smoke pytest 106 passed, exit 0); `test_backup_acceptance.py::test_restore_drill_passes_on_a_good_dump_and_fails_on_a_short_one`, `test_backup_live_without_credentials_fails_loud` PASS | CI on push; promote on manual dispatch. `d1_backup.py --live`: **by hand** (dry run exit 0 today). Restore drill: by hand, **never run live** (RUNBOOK 6) | CI failure: red run in GitHub Actions (email only if the account's notification settings have it on). Backup age (metrics B1): nobody (metrics run by hand) | D1 Time Travel restore by a human (`wrangler d1 time-travel restore --bookmark`), RUNBOOK 6 |
| 10 | R2 CV upload failure | Worker apply: `CVS.put` throws -> request fails 500 (candidate sees an error; no row written) | A "R2 put throws -> 5xx, 0 application rows" PASS (no committed test) | Worker, per request. **Production is `CV_STORAGE = "attach"`**, so R2 is not on the apply path at all (RUNBOOK 1 says production stores CVs in R2: they disagree) | Nobody (Worker log only; no observability/logpush in `wrangler.toml`) | Fix binding / flag; candidate re-applies |
| 11 | Resend quota / bounce | `MAIL_DAILY_CAP` stops sends (`delivery_failed daily_cap`); signed webhook writes bounces/complaints to `mail_suppression`; list ramp pauses on a spike | C `panel_2026_11_24.test.mjs` fix 11 (webhook, ramp pause), `listmail.test.mjs` guards (caps, retry then stop), `legacy_auth_mail.test.mjs` suppression PASS | Worker, per send and per cron tick | **Nobody**: suppression and pause are silent; metrics M-M* graded only by hand | "Pause list mail" switch (tested go/no-go 3); raise cap / fix domain |
| 12 | Worker errors / exceptions | Top-level catch -> JSON `{error:"internal"}` 500, `console.error` | C `worker.test.mjs` "errors are JSON codes with no stack or PII" PASS | Worker, per request | **Nobody**: no Workers observability, Logpush or tail consumer configured; only `wrangler tail` by hand. Probe catches it only if `/api/jobs` or a home page breaks | `rollback.sh`; automatic rollback on a failed production smoke at promote time only |
| 13 | Rollback needed | Triggers: ROLLBACK_RUNBOOK (DNS), RUNBOOK 7.4 (deploy), PLAN v2 go/no-go rule | C `test_rollback_restores_previous_worker_and_pages`, `test_rollback_without_previous_is_loud`, `test_rollback_sh_dry_run_covers_both_workers_and_both_pages_projects` PASS (smoke pytest exit 0); staging drill `tests/greenjobs_redesign/drill/rollback_drill.py` exists (not run here: live staging) | Manual, operator decides | Push task tells the operator; he acts | Deploy: `rollback.sh --execute`; DNS: Diana per registrar guide; old hosts kept until Thu 17 Dec (guardrail 1) |

Also run: `acceptance_score.py --offline` exit 1 (99.2% excl. blocked; one FAIL, E47, which needs a fresh green suite
log in `qa/evidence/`); `acceptance_check.py` exit 0 (outside the 3-16 Dec window, no-op); `keith_items_live.py`
exit 0 (29 PASS, 0 FAIL, 9 not verifiable on staging); `metrics.py` with no inputs exit 0, 24/24 UNMEASURED;
`--send` on `uptime_probe`, `dns_watcher`, `metrics` exit 3 each; `Notifier(send=True)` raises `SendingDisabled`.
Full offline suite (`D/build/run_tests.sh`): see the end of Appendix B.

## 2. Gaps ranked by risk for Thu 3 Dec

| Rank | Gap | Why it matters on 3 Dec | Smallest fix | Effort |
|---|---|---|---|---|
| 1 | **Go/no-go item 14 and `PRE-MON` require code-sent alert email** (`OPS_ALERT_EMAIL`, `MAIL_PROVIDER = "resend"`, "first alert received from a deliberately wrong target"). The Worker's `mail.js` `opsAlert` is not covered by the 26 Nov hard-disable. | Under the push-channel decision item 14 can never pass and `PRE-MON` fails every acceptance day 3-16 Dec, or someone switches on code-sent email against the rule. | Operator ruling (section 3, decision B). Then amend PLAN v2 item 14 and `acceptance_list.json` `PRE-MON` to "push task fired once on a forced failure". | 15 min after the ruling |
| 2 | **The push channel has never been observed firing.** No heartbeat: an OK run is silent, so a dead task, session or container looks the same as "all fine". | The only alert path for the switch has not been proven end to end. | Today: one forced-failure run (e.g. point at a wrong baseline) and confirm the push arrives. Add one daily push "monitor alive, N/N runs OK". | 15 min |
| 3 | **Application delivery failures alert nobody.** | Lost applications are the failure the customer feels first. | In the hourly task, read-only D1 count of `applications` with `delivery_status = 'failed'` in the last 2 h; push if > 0. | 30 min |
| 4 | **Hourly cadence** plus "www DRIFT after 2 consecutive failures" means up to about 2 h to alert. | The switch window is 09:00-12:00 Thu. | Run the probe and parity by hand (or a 10-minute in-session loop) Wed 17:00-03:00 and Thu 06:00-18:00. | 0 (process) |
| 5 | **Exit-code gating fails both ways after 3 Dec.** Today's probe exits 1 on bare apex `URLError` (core) and on sector domains (optional scope, never an incident). | Gating on exit code = an hourly false push; gating on incidents = sector breakage unseen. | Give the task prompt an explicit per-target known-failure list and push on any other failure, sector rows included. | 15 min |
| 6 | **Token fragility.** The task reads the Cloudflare token from `.cf` in the session scratchpad (reboot or cleanup clears it). This container's own `GREENJOBS_CF_TOKEN` is invalid: parity without the file **exit 2**, `HTTP 403: 9109 Invalid access token`. | Losing the file turns every run into a false DRIFT push. Real drift alerts then get ignored. | Save the read-only token as an environment credential for the Cloudflare API host. First find what is injecting the invalid token. | 10 min |
| 7 | **No Worker error visibility** (no observability or Logpush). | 500s on routes the probe does not hit stay invisible. | Turn on `[observability] enabled = true` in `wrangler.toml` production (logs in the dashboard, no mail). Optionally a Cloudflare notification (see 3C). | 10 min + deploy |
| 8 | **Config disagreement on CVs**: production `CV_STORAGE = "attach"` vs RUNBOOK 1 / DPA plan "CVs in R2". | Either CVs stay mail-only (lost if a mail fails after the retries) or R2 is assumed but unused. | Operator decides one; align `wrangler.toml` or the RUNBOOK. The R2 failure test (A) only applies with `r2`. | 10 min |
| 9 | **Nothing verifies the Thu 09:00 live-vars flip held** (`DRY_RUN`, `MAIL_PROVIDER`, `LIVE_CONFIRM`). | A missed flip means every application is stored but none is emailed (dry_run). | Add a check to the hourly task: `/api/health` or a D1 count of `delivery_status = 'dry_run'` after 09:00 Thu = 0. | 15 min |
| 10 | **Backups and restore**: `d1_backup.py --live` is by hand only; restore drill never run live; metrics B1 never graded unless run. | D1 Time Travel (30 days) is the real safety net; R2 dumps are secondary. | Keep go/no-go items 9 and 18 as they are; take the first export Wed 2 and run the drill once. | 30 min |
| 11 | **Legacy 404s and cert expiry unmonitored.** | 404s cost SEO and old bookmarks; the mail cert expires 4 Jan 2027. | Run `redirects.py crawl --live` once on Thu after the switch and once Fri; calendar reminder for the cert by 20 Dec (risk register 1). | 20 min |
| 12 | **Resend bounce or cap hits are silent.** | Sign-in links are transactional mail: a cap hit locks people out. | Add to the hourly task a D1 count of `delivery_failed daily_cap` audit rows and `mail_suppression` growth; push on a jump. | 20 min |
| 13 | `ask_lint.py --self-test` exit 1; `test_ask_lint.py` 2 failed. | Gates client emails, not the site; it red-flags the CI suite from now on. | Make the self-test fixtures use a frozen copy of `CLIENT_STEPS.json`, not the live register. | 20 min |
| 14 | Missing committed negative tests: redirect loop, 5xx, TLS, R2 write failure. | They pass today ad hoc only. | Move Appendix A into `tests/greenjobs_redesign/ops/` and `platform/`. | 30 min |
| 15 | No metric has a dead-man check: `metrics.py` with no inputs exits 0 with 24/24 UNMEASURED. | A stopped probe shows as "no data", not as a failure. | Exit non-zero when M3 is UNMEASURED during 3-16 Dec. | 15 min |

## 3. Alert channel

### 3A. Decided: phone push (operator, 26 Nov)

Hourly scheduled task `trig_018DZQWcu9rX7B65ibMGK4u8` ("GreenJobs live monitor (phone alerts)"), cron `41 * * * *`,
24/7, bound to session `session_01MJWNLjWb8HpS3zCiY7sMAz`. It runs `dns_watcher.py --parity` now and
`uptime_probe.py --live` from Thu 3 Dec, and calls PushNotification only on a failure, or when a check cannot run
two runs in a row. No email is involved, so it fits the 26 Nov rule.

Remaining gaps of this channel and the smallest mitigation for each:

1. **Hourly granularity** (up to about 2 h with the www streak rule). Mitigation: manual or 10-minute in-session runs
   during the switch windows (gap 4).
2. **Depends on the session and container being alive.** A persistent session that cannot resume, or a container
   rebuild, makes the task fail silently. Mitigations: daily heartbeat push (gap 2). After the token is an
   environment credential (gap 6), switch to a fresh session per fire with a standalone prompt. That also stops
   hundreds of hourly turns piling up in one session.
3. **Token file in the scratchpad** (`.cf`): cleared by reboot or cleanup; the fallback env token is invalid (403
   9109). Mitigation: gap 6.
4. **Phone push needs the Claude app** installed and signed in, with notifications allowed on the phone. Mitigation:
   the forced-failure test in gap 2 proves the whole path once. Add one fallback the operator already watches
   (decision C).
5. **Never observed yet.** First fire is 17:41Z today; as of 16:46Z `last_run` is absent. Mitigation: check
   `last_run` after 17:41Z and do the forced-failure test (`.claude/rules/automation-boundaries.md`: wire-up is not
   done until a sample alert has been seen in the channel).
6. **Coverage**: DNS, mail records and HTTP/posting only. Applications, mail quota, Worker errors, backups, 404s and
   cert expiry are not covered (gaps 3, 7, 9-12).

### 3B. Decided 26 Nov: option 1 (push channel)

Applied 26 Nov: go/no-go item 14 (PLAN_CONTINUITY_v2), RUNBOOK 2.1, CUTOVER_RUNBOOK and `PRE-MON` (`acceptance_check.py` type
`alert_channel`) now test the operator alert
channel (forced-failure alert + alive alert within 26 h), not `OPS_ALERT_EMAIL`. Later on 26 Nov the channel moved from
phone push to Telegram (`GJ/ops/telegram_alert.py`); the check is channel-neutral. The text below is kept as the record of the choice.


Go/no-go item 14, RUNBOOK 2.1 and `PRE-MON` assume the Worker cron emails `OPS_ALERT_EMAIL` (code-sent email,
operator-only recipient). Choose one:

1. **Amend the plan to the push channel** (recommended, simplest). Item 14 becomes "push task fired once on a forced
   failure; heartbeat received". `PRE-MON` checks for the task instead of `UPTIME_ENABLED`. The Worker cron stays
   off. Cost: everything depends on one session (3A.2).
2. **Allow operator-only alert mail from the Worker as an exception to the 26 Nov rule**: `OPS_ALERT_EMAIL` = the
   operator's own address, `UPTIME_ENABLED = "1"`. It runs inside Cloudflare every 10 minutes with no session
   dependency, but it is email sent by code. Only with your explicit word.

### 3C. Optional second channel needing no code

**Cloudflare notifications to the operator's own address**, set up in the dashboard by the account owner. Health
checks or Workers error alerts depend on what the plan offers; that has to be checked in the dashboard first. Cloudflare
sends the email, not our code, and it does not depend on the Claude session. This covers 3A.2 and gap 7. Cost: one
dashboard setup on GreenJobs' account (Diana as owner, or the operator if invited as a member).

## Appendix A. Ad hoc fault injection run today (offline, no network)

`python3 fault_inject.py` (from the repo root), exit 0, output:

```
PASS baseline healthy all ok
PASS redirect loop -> fail 'too many redirects'
PASS 503 on UK -> fail
PASS TLS cert error -> fail with SSLCertVerificationError
PASS sector domain to homepage not /sectors/ -> fail
PASS posting: jobs_api 500, apply 404, console 502 all fail
PASS posting failures map to sev-1
PASS Notifier(send=True) raises SendingDisabled
FAULT_INJECTION_MISSES 0
```

```python
import sys, ssl, tempfile
from pathlib import Path
sys.path.insert(0, "execution/gtm_client_workflows/greenjobs_redesign/ops")
import uptime_probe as P, notify
fails = 0
def check(name, cond):
    global fails
    print(("PASS " if cond else "MISS ") + name); fails += (not cond)
def healthy(url, t):
    from urllib.parse import urlsplit
    h = urlsplit(url).hostname
    for host, want, path in P.targets():
        if h == host and host != want: return 301, f"https://{want}{path or '/'}"
        if h == want and urlsplit(url).path in ("/", path or "/"): return 200, None
    return 200, None
rows = {r["target"]: r for r in P.http_checks(healthy)}
check("baseline healthy all ok", all(r["ok"] for r in rows.values()))
loop = lambda u, t: (301, "https://www.greenjobs.ie/x") if "greenjobs.ie" in u else healthy(u, t)
r = {x["target"]: x for x in P.http_checks(loop)}
check("redirect loop", r["www.greenjobs.ie"]["ok"] is False and r["www.greenjobs.ie"]["detail"]["error"] == "too many redirects")
r = {x["target"]: x for x in P.http_checks(lambda u, t: (503, None) if "greenjobs.co.uk" in u else healthy(u, t))}
check("503 on UK -> fail", r["www.greenjobs.co.uk"]["ok"] is False)
def certbad(u, t):
    if "greenjobs.ie" in u: raise ssl.SSLCertVerificationError("bad cert")
    return healthy(u, t)
r = {x["target"]: x for x in P.http_checks(certbad)}
check("TLS cert error", r["www.greenjobs.ie"]["ok"] is False and "SSL" in r["www.greenjobs.ie"]["detail"]["error"])
r = {x["target"]: x for x in P.http_checks(lambda u, t: (301, "https://www.greenjobs.co.uk/") if "windjobsuk" in u else healthy(u, t))}
check("sector to homepage -> fail", r["windjobsuk.com"]["ok"] is False)
def st(method, url, h, t):
    return 500 if url.endswith("/api/jobs") else 404 if url.endswith("/api/apply") else 502
pr = P.posting_checks(st)
check("posting 500/404/502 fail", all(not x["ok"] for x in pr))
failing, _ = P.incident_input(pr)
check("posting -> sev-1", failing and all(v[0] == 1 for v in failing.values()))
try:
    notify.Notifier(Path(tempfile.mkdtemp()), send=True); check("send refused", False)
except notify.SendingDisabled:
    check("Notifier(send=True) raises SendingDisabled", True)
print("FAULT_INJECTION_MISSES", fails); sys.exit(1 if fails else 0)
```

Worker faults, `node --test r2_fault.test.mjs`, 2 pass / 0 fail:

```js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { PDF_BYTES, applyRequest, makeWorld, seedJob } from '<repo>/tests/greenjobs_redesign/platform/helpers.mjs';
test('R2 put throws: apply answers 5xx (not a silent 201), no application row', async () => {
  const w = await makeWorld({ CV_STORAGE: 'r2' });
  w.env.CVS = { put: async () => { throw new Error('R2 down'); }, get: async () => null, delete: async () => {} };
  seedJob(w, { id: 'ie:strat:1' });
  const r = await w.fetch(applyRequest({ job_id: 'ie:strat:1' }, { cv: PDF_BYTES }));
  assert.ok(r.status >= 500);
  assert.equal(w.db.q('SELECT count(*) n FROM applications')[0].n, 0);
});
test('D1 down: /api/health 503 and /api/jobs 500 internal', async () => {
  const w = await makeWorld();
  w.env.DB = { prepare() { throw new Error('d1 down'); } };
  assert.equal((await w.fetch(new Request('https://greenjobs.ie/api/jobs'))).status, 500);
  assert.ok([500, 503].includes((await w.fetch(new Request('https://greenjobs.ie/api/health'))).status));
});
```

## Appendix B. Read-only live checks today, and the full suite

1. `dns_watcher.py --parity` with the operator token: **exit 0**, all 10 domains OK (delegation still mixed on some
   resolvers for greenjobs.ie, windjobsuk.com and wastejobsuk.com while caches turn over; new `send.` MX records not
   yet visible). With the container's own env token: **exit 2**, 403 9109.
2. `uptime_probe.py --live` (scratch state dir): **exit 1**, 14/36 OK. Expected before the switch: bare apex
   `URLError` on both boards (pre-existing), sector domains still serve Strategies pages, `/admin/` and `/api/jobs`
   404 on the current Strategies hosts. This is what the hourly task would push on if it ran the probe before 3 Dec,
   which is why the prompt skips it until then.
3. Full offline suite `bash D/build/run_tests.sh`: tiers 1-3 green (Worker 364 + 26 pass / 0 fail, uptime cron 6/6);
   tier 4 ops: 131 passed, **2 failed** (`test_ask_lint.py`, gap 13; the same tier passed 133/133 earlier in the
   session, before commit 648184ee changed `CLIENT_STEPS.json`); tier 5: Unit+Integration 1325 passed / 0 failed,
   smoke 140 passed, dashboard DOM 15/15; tier 6 clean. **Final `FULL_SUITE_EXIT=1`** (16:51Z), caused only by the
   2 ask_lint failures, which reproduce when run alone. Note: other workers were running `run_tests.sh` and
   `test_build.py` in the same working tree at the same time and committing to this branch.

## Status update, Sat 28 Nov 2026 (every line checked live or by a committed test the same day)

| Gap | Status | Evidence (28 Nov) |
|---|---|---|
| 1 Alert email for go/no-go 14 | **Possible now; address open** | Resend team live, `send.greenjobs.ie` and `send.greenjobs.co.uk` **verified** (eu-west-1) after `ops/resend_domains.py --live --verify`. `OPS_ALERT_EMAIL` stays empty until the operator names the address; Telegram stays the primary channel (3A). |
| 2 Push channel never seen firing | **Done (receipt to confirm)** | `ops/telegram_alert.py --send` 16:05Z exit 0 ("sent"). `ops/go_live_monitor.py` sends a daily heartbeat and a dead-man alert after 2 blind runs. |
| 3 Failed application deliveries | **Done** | Monitor check `failed_deliveries` (applications.delivery_status='failed', updated_at, 2 h); live run against production D1: ok, 0. |
| 4 Hourly cadence | **Done (config)** | Worker uptime cron ON in production (every minute, 4 board URLs; `uptime_cron.test.mjs` 6/6) + monitor workflow every 10 min. Effective at the promote deploy / once the workflow is enabled. |
| 5 Exit-code gating | **Done** | `ops/monitor_known_failures.json` downgrades named checks; a "monitor blind" alert is never downgraded. |
| 6 Token fragility | **Done** | GreenJobs token saved as a network secret on the cloud environment (survives restarts; proxy-injected); GitHub workflows read `GREENJOBS_PROD_CF_TOKEN`. |
| 7 No Worker error visibility | **Done (config)** | `[env.production.observability] enabled = true`; production dry-run build ok; effective at the promote deploy. |
| 8 CV config disagreement | **Closed: no conflict** | Migrated CVs go to R2 (`ACCOUNT_CV_STORE = "r2"`, the DPA's "CV files in R2"); `CV_STORAGE = "attach"` is new application CVs only (eye r3 R3-1). A failed CV mail now alerts (gap 3). |
| 9 Live-vars flip | **Done** | Monitor check `dry_run_after_switch` (dry_run applications after 3 Dec 09:00Z). |
| 10 Backups and restore | **Done** | First live backup 16:12Z ok (fixed: D1 refused the 35-term count query); live restore drill 16:12Z ok, scratch DB deleted; daily `greenjobs_backup.yml` 02:23 UTC with a Telegram alert on failure. |
| 11 404s and cert expiry | **Done (cert); crawl by hand Thu + Fri** | Monitor `cert_expiry` (alert < 21 d; refuses intercepted TLS: inside the cloud sandbox every certificate is the proxy's). **New risk:** `www.greenjobs.ie` and `www.greenjobs.co.uk` certificates (Strategies, Let's Encrypt) expire **Thu 3 Dec 14:47 UTC**; no renewal in the CT log. The switch must be complete before then, and a rollback to Strategies after 14:47 lands on an expired certificate unless Strategies renews. Cloudflare's own edge certificate could not be checked (token has no SSL read). |
| 12 Resend cap / bounce | **Done** | Monitor `mail_caps` (audit_log delivery.failed daily_cap 2 h; mail_suppression growth, alert at +5). |
| 13 ask_lint self-test | **Closed** | `ask_lint.py --self-test` exit 0; `test_ask_lint.py` 8 passed. |
| 14 Missing negative tests | **Done** | Committed: redirect loop, TLS failure, R2 put failure (`test_probe_incidents.py`, `negative_faults.test.mjs`). Found and fixed a defect: live, the probe reported a bad certificate as "URLError". |
| 15 No dead-man on metrics | **Done** | `metrics.py` exits non-zero when M3 is UNMEASURED during 3-16 Dec (`test_metrics.py`). |

To switch the scheduled jobs on (operator, once): repo secrets `GREENJOBS_PROD_CF_TOKEN`, `TELEGRAM_BOT_TOKEN`,
`TELEGRAM_CHAT_ID`, then repo variable `GREENJOBS_MONITOR_READY = true`.

### Where the scheduled jobs run (28 Nov, 17:05Z)

The operator cannot add GitHub repo secrets, so the GitHub workflows (`greenjobs_monitor.yml`, `greenjobs_backup.yml`)
stay dormant (gated on `GREENJOBS_MONITOR_READY`). The jobs run instead as scheduled tasks in one dedicated cloud
session ("GreenJobs ops runner", repo attached, same environment: Telegram env vars + the GreenJobs Cloudflare token
as a saved network secret):

| Task | Schedule (UTC) | Command | First run |
|---|---|---|---|
| Go-live monitor | hourly at :02 | `ops/go_live_monitor.py --state-r2 greenjobs-backups/monitor/state.json --send` | fired 17:02Z: EXIT 0, all checks ok, cert_expiry noted (known until 3 Dec 15:00Z) |
| D1 backup | daily 02:23 | `ops/d1_backup.py --live` (Telegram alert on failure) | fired 17:06Z |

Inside the cloud sandbox TLS is re-signed by the proxy, so the monitor grades certificates from the public CT log
(crt.sh); its state lives in R2 so every run remembers the last. If the runner session is archived, both tasks stop:
the hourly heartbeat stops arriving, which is the signal.
