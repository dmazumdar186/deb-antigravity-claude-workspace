# Six UK-board jobs moved from region "London" to "Ireland & abroad" (24 Dec 2026)

Operator instruction, 24 Dec: "You make the 6 edits". Where it ran: LIVE production, UK board (live sha 3bfc9093).

Route: the app's own staff route `PUT /api/admin/jobs/<id>`, signed in as the operator's own staff test address.
No direct database write. Body: version, region, regions only. Each write left the app's own `job.update` audit row.

| Job id | Title | Location | Region before | Region after | Version | HTTP | Time (UTC) | Idempotency-Key |
|---|---|---|---|---|---|---|---|---|
| uk:gj:ccd7cdc2-4e52-4959-8044-57c9b916eb50 | Renewable Power Generation Lead | Dublin | London | Ireland & abroad / ['Ireland & abroad'] | 1 -> 2 | 200 | 2026-12-24T07:49:34Z | c4c0c3bc-e598-4d02-8b10-0eb9a49ba1a7 |
| uk:gj:e4a589d8-1c9b-4d71-a276-c22a1435ab63 | Associate Director / Technical Director – Acoustics | Dublin or Naas, Ireland | London | Ireland & abroad / ['Ireland & abroad'] | 1 -> 2 | 200 | 2026-12-24T07:49:46Z | 35c6cbb0-8846-43d0-abf5-58dc3b0ad97f |
| uk:gj:ad0047d2-1126-45a8-a417-070f0b7fcaa8 | Head of Mine Water Treatment | Dublin | London | Ireland & abroad / ['Ireland & abroad'] | 1 -> 2 | 200 | 2026-12-24T07:49:47Z | ce352df7-1b8e-4e15-8ffc-ce350779b54d |
| uk:gj:8a88e9cb-d534-4acf-8df0-e801e29303c4 | Senior Utilities Engineer | Dublin, Naas or Limerick | London | Ireland & abroad / ['Ireland & abroad'] | 1 -> 2 | 200 | 2026-12-24T07:49:48Z | a74dc2c5-f82c-4254-a812-7b2fba96d405 |
| uk:gj:ba18d56a-d6c6-49a9-ba73-f26f015c29d9 | Water Process Engineer | Sligo | London | Ireland & abroad / ['Ireland & abroad'] | 1 -> 2 | 200 | 2026-12-24T07:49:50Z | 833790c3-7ae8-4d54-a549-5ab41fa2330e |
| uk:gj:32fff697-a03a-4912-bf38-1442e5735bac | Project Engineer – Water & Utilities | Galway | London | Ireland & abroad / ['Ireland & abroad'] | 2 -> 3 | 200 | 2026-12-24T07:49:51Z | a8102c23-e0d5-4d90-97fa-1219eb270d46 |

## Checks (all on LIVE UK, 24 Dec)

| Check | Result |
|---|---|
| Signed-in read of each job before the edit | 6 of 6 HTTP 200, region London |
| First job edited alone, then re-read, before the other 5 | region "Ireland & abroad", no other field changed |
| Signed-in re-read of each job after the edit | 6 of 6 "Ireland & abroad", version +1, other fields changed: 0 |
| Public feed `/api/jobs` before vs after | 171 jobs both times; London 20 -> 14; Ireland & abroad 88 -> 94; other jobs with a changed region: 0 |
| Jobs page filtered to London, desktop 1280 and mobile 390 | 0 of the 6 shown |
| Jobs page filtered to Ireland & abroad, desktop 1280 and mobile 390 | 6 of 6 shown ("94 roles of 171") |

## Limits

1. Staging-first was NOT done: signed-in staging calls cannot be made from the cloud session, and staging does not hold these jobs. Mitigation: before-values and versions recorded, 1 job edited and checked first, then 5.
2. Rollback: set `region` and `regions` back to "London" on the 6 ids above through the same route.
3. Not touched: the 3 "Ireland (nationwide)" jobs stored under "UK-wide / remote".
4. One more unread sign-in code mail sits in the operator's test inbox from this sign-in.
