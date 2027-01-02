# Continuity drills on staging-gj, 2 Jan 2027

All times UTC. No secret values here. Order run: G, F, C.

| Drill | Result |
|---|---|
| G. Time Travel (`data_store.workarounds[2]`) | PASS |
| F. Pages-only boards (`public_boards.backups[0]`) | NOT RUN: `unroute` does not support staging |
| C. Failed delivery retried (`applications.backups[0]`) | NOT RUN: the mail key cannot be read, so it cannot be put back |

## Target check

1. Account `6b0991735e0b119bf486ac8a99291402`. Production uses the same account, so the database id is the safeguard.
2. Staging D1 id `d7358cab-85f3-45cd-b926-24b58f59c991`, from `environments.json` (`staging-gj`) and read back from the
   live bindings of both staging Workers (`greenjobs-platform-staging`, `-staging-uk`). Production D1 is `80afd052-...`.
3. **Name trap:** the account calls this database `greenjobs-staging-2`. The name `greenjobs-staging` in
   `environments.json` belongs to the retired copy `0fdfac64-...`. Use a config that pins the id, or the `-2` name.
4. Both staging Workers run with `DRY_RUN=1` and `MAIL_PROVIDER=none` (read back from the live bindings).
5. wrangler 4.173.1, run from a scratch folder whose config held only the staging account and database id.

## G. Time Travel: PASS

| Time | Step | Result |
|---|---|---|
| 14:43:07 | Row count of 65 tables (all but Cloudflare's internal `_cf_KV`) | 1,555,663 rows |
| 14:43:09 | `wrangler d1 time-travel info greenjobs-staging-2 --json` | bookmark `00000016-000075cc-00005154-4960ca3084556b4cbb69b8d9c40f9107` |
| 14:43:14 | `UPDATE jobs SET title='DRILL G 2027-01-02 changed row'` on job `ie:gj:bb4d0179-2272-4737-b424-86ece84fa467` (closed smoke-test job) | 1 row changed |
| 14:43:38 | Read back | title changed, row sha256 `a7ed43b9...` |
| 14:43:53 | `wrangler d1 time-travel restore greenjobs-staging-2 --bookmark <above> --json` | returned by 14:44:22 (29 s, command included) |
| 14:44:42 | Read back | title `Smoke test link-apply 12484a5f512d`, row sha256 `66751f2c...`, same as before |

1. All 65 table counts equal the counts before; difference 0.
2. Undo point of the restore itself: `00000016-ffffffff-00005154-afb4f3202520e5b1883444fa1e954533`.
3. Other writes: none found. No audit rows after 31 Dec 08:57:30. The staging cron runs every minute and moves the
   bookmark; anything it wrote between 14:43:09 and the restore was rewound too.

## F. Pages-only boards: NOT RUN

1. `deploy/release.py` line 2985 refuses any environment but production: "unroute targets production only (staging has
   no zone routes)". This was read in the code. The plan command itself was refused by a session hook
   (`cc-plugin-privacy`) before it started, and was not retried.
2. Staging boards reach the Worker through a Pages proxy file (`deploy/pages_proxy/_worker.js`) and a service binding,
   not through zone routes, so there is nothing for `unroute` to remove. Nothing was deployed or changed.
3. The layer plan's "staging first" for this drill cannot be done as written.
4. Nearest staging equivalent, not built: deploy the same release's static files to the two staging Pages projects
   without the proxy file, check, then redeploy. It would test the static boards, not the `unroute` command.

## C. Failed delivery retried: NOT RUN

1. `RESEND_API_KEY` is a Worker secret on staging. Cloudflare does not return secret values, so a key made invalid could
   not be restored exactly. It was not touched.
2. Staging mail is a dry run by configuration (Target check, item 4) and had to stay so.
3. Safe alternative that exists: `ops/drill_application_retry.mjs`, the real Worker run locally with a stand-in mail
   provider (passed 29 Dec). Not re-run today.

## Staging before and after

| Check | Before (14:40) | After (14:44) |
|---|---|---|
| Release, both Workers | `12484a5f512d53c6739ac78969a3c797fba5bd0d` | same |
| Worker version IE | `a4ced6bc-8339-440e-9681-9a1ac9b76349` | same |
| Worker version UK | `e80e4a4d-231d-41a8-9239-6347e173ca22` | same |
| D1 reachable and migrated | yes | yes |
| Home, job list, one job page, account page on both boards | not checked | 200, all 8 |

Production was only read (`/api/health` on both boards, 14:44:57): ok, same release.

## What this does not prove

1. G covers one changed row on staging. It does not prove a restore under live traffic, after a bad migration, or with a
   bookmark older than a minute, and it does not help if D1 itself is lost.
2. Equal counts plus one row hash are not a comparison of every row.
3. CV files in R2 and the rate-limit counters are outside D1 and are not rewound by Time Travel.
4. F and C remain unproven on staging.

## Continuity gate

Before and after are identical: exit 1, "GAPS (12 of 12 with gaps)", `data_store` workarounds 2/2. Time Travel stays
`shared_domain` because it runs on the same database as the primary, so its drill date adds no counted layer.
