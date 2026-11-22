# GreenJobs staging rollback drill, 2026-11-22

Driver: `tests/greenjobs_redesign/drill/rollback_drill.py` (staging only) around
`execution/gtm_client_workflows/greenjobs_redesign/deploy/rollback.sh --env staging --execute`. Raw log:
`qa/evidence/rollback_drill_2026-11-22.json`. Production was not touched.

## Setup

| | Current (rolled back from, then forward to) | Previous (rolled back to) |
|---|---|---|
| Release | 461e25c8 (deployed 11:47-11:49 UTC) | 67967601 (deployed 10:21-10:23 UTC) |
| Worker IE `greenjobs-platform-staging` | bf43f225 | 2b407403 |
| Worker UK `greenjobs-platform-staging-uk` | 234c2897 | 6534eea1 |
| Pages `greenjobs-stg-ie` | 267d5dfa | 6b81948c |
| Pages `greenjobs-stg-uk` | 77ce8878 | d10b6e14 |

Versions and deployment ids were read from the Cloudflare API before the drill. The record passed to rollback.sh has
the shape `release.py` writes (`previous.worker_version_id`, `previous.pages_deployments`). D1 is not rolled back by
design (rollback.sh prints the Time Travel command); migration 0009 is additive, so the older Worker ran on the newer
schema without error.

## Timings (12:10:29-12:10:56 UTC)

| Phase | rollback.sh (Worker IE + 2 Pages) | UK Worker (manual wrangler) | converged (`/api/health` release on both) | to previous / forward | smoke | total |
|---|---|---|---|---|---|---|
| Roll back | 3.8 s, exit 0 | 2.4 s, exit 0 | +0.7 s | **7.6 s** | 5.5 s, 10/10 PASS | **13.1 s** |
| Roll forward | 3.9 s, exit 0 | 2.3 s, exit 0 | +4.1 s | **10.8 s** | 2.6 s, 10/10 PASS | **13.4 s** |

Smoke per edition: `/api/health` ok + D1 reachable, `/api/jobs` non-empty, board home 200, job list 200, a job page 200
with JobPosting JSON-LD. Pages canonical deployment confirmed by the API after each phase. After roll forward:
`deploy/smoke.py --env staging --mode read_only` (incl. real-browser apply and layout checks) **PASS**
(`qa/evidence/smoke_staging_read_only_2026-11-22.json`). Staging ended on 461e25c8 / bf43f225 / 234c2897.

## Defects found

1. **RB-1 (major): rollback.sh does not roll back the extra Workers it deploys.** `release.py rollback()` restores the
   primary Worker and the Pages deployments only; `stage()` also deploys `extra_workers` (staging-uk) and records
   `extra_worker_versions`, but rollback ignores them. Without the manual step, the UK edition would have kept the bad
   release. Production has one Worker today, so this bites staging drills first, and production as soon as a second
   Worker is added. Fix: record `previous.extra_worker_versions` in `record_previous()` and roll each back.
2. **RB-2 (minor): `summary_md()` raises `KeyError` on a record without `smoke` / `started_at`.** In `--execute` mode
   that crash would come after the Cloudflare calls, so the rollback happens but the ledger row is not written. Real
   records carry both keys (new_record), so this only hits hand-made records; use `.get()`.
3. **RB-3 (note): the ledger in `.tmp/greenjobs_release/staging/` (main checkout) still holds the 21 Nov record
   (sha 2be4cd7a, `previous` all null)**, while staging was deployed twice on 22 Nov from other sessions. A rollback
   driven from that ledger would have answered "rollback target missing". The drill read the versions from the
   Cloudflare API instead; the release ledger needs to live with the deploys (CI artifact), not in one checkout.

Re-run (staging only): build back/forward records from the Cloudflare API, then
`python3 tests/greenjobs_redesign/drill/rollback_drill.py --execute --back B.json --forward F.json --uk-back <ver> --uk-forward <ver> --expect-back <sha> --expect-forward <sha> --out qa/evidence/rollback_drill_<date>.json`.
