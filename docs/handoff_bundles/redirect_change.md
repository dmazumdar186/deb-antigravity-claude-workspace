# GreenJobs specialist domains: Cloudflare redirect change (prepared, NOT applied)

Prepared 2026-12-18, read-only. No Cloudflare write, DNS change or push was made. Needs operator approval to apply.

## 1. Live configuration (Cloudflare API GETs, account 6b0991735e0b119bf486ac8a99291402)

- Bulk Redirect lists in the account: exactly one, `greenjobs_network_forwards` (id `af0ca4b2df5649c5bb9b1ac394ab9d4a`, kind redirect, 8 items, modified 2026-12-03T10:29:03Z).
  The 1,292-item `greenjobs_legacy_redirects` list in `ops/generated/bulk_redirects.json` is NOT loaded in the account (it is not what serves these domains).
- Account `http_request_redirect` entrypoint ruleset `b7afd01d04fb42b9b3bdabcb7fb29e26` (version 1, 2026-12-03T10:11:00Z): one rule `e9dba80c0aa2424ea17517f9c6a42ef3`, enabled,
  expression `http.request.full_uri in $greenjobs_network_forwards`, action redirect from_list {key http.request.full_uri, name greenjobs_network_forwards}. The rule needs no change.
- Each item covers bare + www via `include_subdomains: true`. All 8 items share: status_code 301, preserve_query_string false, include_subdomains true, subpath_matching true, preserve_path_suffix false.

| item id | source_url | target_url (current) |
|---|---|---|
| aa7bfd00951645e28a12aaa4d54c03cc | conservationjobsuk.com/ | https://www.greenjobs.co.uk/uk/jobs/?sector=Ecology%2C%20nature%20recovery%20%26%20biodiversity |
| 7999cd4c412b42279784ae0de414881d | ecologyjobsuk.com/ | https://www.greenjobs.co.uk/uk/jobs/?sector=Ecology%2C%20nature%20recovery%20%26%20biodiversity |
| 214ea5e73d664d219e974fd15b73a9b5 | environmentaljobsuk.com/ | https://www.greenjobs.co.uk/uk/jobs/?sector=Environmental%20science%20%26%20consulting |
| 88e6b4ac889d43d18d605a669808d067 | renewableenergyjobsuk.com/ | https://www.greenjobs.co.uk/uk/jobs/?sector=Renewable%20energy%20%26%20storage |
| 266998dcd92d4cb68e4afafd49fbc0d0 | solarjobsuk.com/ | https://www.greenjobs.co.uk/uk/jobs/?sector=Solar%20energy |
| 42461b1b0e8c4eff9f9ac8c7ca071b41 | wastejobsuk.com/ | https://www.greenjobs.co.uk/uk/jobs/?sector=Waste%20%26%20circular%20economy |
| 31248adf12d342778984ea2bf9d5a77a | waterjobsuk.com/ | https://www.greenjobs.co.uk/uk/jobs/?sector=Water%20%26%20flood |
| e470e9b534e34589bdf7cca729dc39c2 | windjobsuk.com/ | https://www.greenjobs.co.uk/uk/jobs/?sector=Wind%20energy |

## 2. Live check (curl, 2026-12-18)

All 32 probes (16 hosts x http/https) answer **301** with Location equal to the item's target_url above (bare and www identical; http and https identical). No host differs from the list. Raw: `cf/live_hosts.tsv`, `cf/live_https.tsv` in this scratchpad.

## 3. Proposed change

Source of the intended value: commit 01527b5bd (`ops/common.py sector_forward_path` + `board_key`, generated `build/dns/network_forward_map.json` list items), also what origin/main carries today. Only `target_url` changes; every flag stays identical (verified programmatically against the candidate map).

| host (bare + www) | current -> intended | intended answers today | depends on release |
|---|---|---|---|
| conservationjobsuk.com, www.conservationjobsuk.com | `/uk/jobs/?sector=Ecology%2C%20nature%20recovery%20%26%20biodiversity` -> `/uk/jobs/?board=conservationjobs&sector=Ecology%2C%20nature%20recovery%20%26%20biodiversity` | 200 | Y (logo effect only) |
| ecologyjobsuk.com, www.ecologyjobsuk.com | `/uk/jobs/?sector=Ecology%2C%20nature%20recovery%20%26%20biodiversity` -> `/uk/jobs/?board=ecologyjobs&sector=Ecology%2C%20nature%20recovery%20%26%20biodiversity` | 200 | Y (logo effect only) |
| environmentaljobsuk.com, www.environmentaljobsuk.com | `/uk/jobs/?sector=Environmental%20science%20%26%20consulting` -> `/uk/jobs/?board=environmentaljobs&sector=Environmental%20science%20%26%20consulting` | 200 | Y (logo effect only) |
| renewableenergyjobsuk.com, www.renewableenergyjobsuk.com | `/uk/jobs/?sector=Renewable%20energy%20%26%20storage` -> `/uk/jobs/?board=renewableenergyjobs&sector=Renewable%20energy%20%26%20storage` | 200 | Y (logo effect only) |
| solarjobsuk.com, www.solarjobsuk.com | `/uk/jobs/?sector=Solar%20energy` -> `/uk/jobs/?board=solarjobs&sector=Solar%20energy` | 200 | Y (logo effect only) |
| wastejobsuk.com, www.wastejobsuk.com | `/uk/jobs/?sector=Waste%20%26%20circular%20economy` -> `/uk/jobs/?board=wastejobs&sector=Waste%20%26%20circular%20economy` | 200 | Y (logo effect only) |
| waterjobsuk.com, www.waterjobsuk.com | `/uk/jobs/?sector=Water%20%26%20flood` -> `/uk/jobs/?board=waterjobs&sector=Water%20%26%20flood` | 200 | Y (logo effect only) |
| windjobsuk.com, www.windjobsuk.com | `/uk/jobs/?sector=Wind%20energy` -> `/uk/jobs/?board=windjobs&sector=Wind%20energy` | 200 | Y (logo effect only) |

### What production does with ?board= (78e6043442f9cbf7f1006c4da947539b3171d960, and the live site)

- Production has NO ?board= support: no `BOARDS` in src/js/main.js at 78e6043; live `/js/main.js` has no `BOARDS`/`gj-board`; `/assets/boards/*.jpg` answer 404 live.
- Live `/js/lib.js` keeps only known KEYS (q, loc, sector, type, sal, wp, level, ct, smin, smax, only, close, emp, sort, view) and `jobs.js` rewrites the URL with `history.replaceState`, so `board=` is silently dropped. Every intended URL answers 200 today and shows the same sector-filtered board as now.
- Therefore the change is **safe to apply before the release** (functional no-op on production) but **has no visible effect until the release** ships main.js `BOARDS` + the board JPEGs.
- Support exists only in the candidate: origin/release/2026-12-15-small-fixes tip 08ee303a5 (via 11216ec51) reads `?board=` in main.js and, without it, infers the board from `?sector=`.
  With today's forwards the candidate already shows the right logo for 6 domains (environmental, renewableenergy, solar, waste, water, wind). Conservation and Ecology share one sector URL, so the candidate shows the neutral GreenJobs logo for both (no wrong logo). **Only the conservationjobs and ecologyjobs items are needed for request 9 to be complete**; the other 6 are consistency only.
- Note the release tip's own forward map / common.py are still sector-only (eea8efdd6 reverted the map; 11216ec51 re-applied only the site code). origin/main has the board-named map.

Interim-safe target (until the release is verified live): keep the current target (no change). Applying the intended targets early is also safe (200, param inert).

### Not proposed: landing pages
Working-branch HEAD (claude/admiring-albattani-8ooel1) `ops/common.py` still has the pre-3-Dec `SECTOR_LANDING` forwards (`/uk/ecology-jobs-uk/` for conservation + ecology, `/uk/renewable-energy-jobs-uk/` for renewable energy), and `ops/uptime_probe.py` targets() derives its "want" from that function. Both pages answer 200 live, but the 3 Dec decision (docstring in production common.py) moved forwards to the live board because the landing pages are build-time snapshots that miss console-posted jobs. Production, the release tip and origin/main all use `/uk/jobs/?...`. The HEAD version is stale; if that probe runs from this branch it would expect the wrong URL for 3 domains (6 hosts). `deploy/pages_domains.py` holds no specialist-domain URLs (only greenjobs.ie / greenjobs.co.uk Pages custom domains).

## 4. Apply and rollback (written, NOT run)

Bodies: `redirect_proposed.json` (apply) and `redirect_rollback.json` (exact current 8 items, restorable PUT body), both in this scratchpad. PUT replaces ALL items in the list atomically (async bulk operation). Token needs Account Filter Lists Edit. Equivalent tool path: `python3 execution/gtm_client_workflows/greenjobs_redesign/ops/sector_redirects.py --phase list` (dry run) then `--live --confirm-account-name NAME` after regenerating the map; it computes the same PUT from the committed map.

```bash
ACC=6b0991735e0b119bf486ac8a99291402
LIST=af0ca4b2df5649c5bb9b1ac394ab9d4a
# 0. Pre-check: snapshot must still equal redirect_rollback.json
curl -s -H "Authorization: Bearer $CF_TOKEN" "https://api.cloudflare.com/client/v4/accounts/$ACC/rules/lists/$LIST/items?per_page=500"
# 1. Apply
curl -s -X PUT -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
  --data @redirect_proposed.json "https://api.cloudflare.com/client/v4/accounts/$ACC/rules/lists/$LIST/items"
#    -> result.operation_id; poll until status "completed":
curl -s -H "Authorization: Bearer $CF_TOKEN" "https://api.cloudflare.com/client/v4/accounts/$ACC/rules/lists/bulk_operations/$OP_ID"
# 2. Verify: 16 hosts x http/https -> 301, Location == new target_url; each target 200
for h in conservation ecology environmental renewableenergy solar waste water wind; do for p in "" www.; do
  curl -s -o /dev/null -w "%{http_code} %{redirect_url}  $p${h}jobsuk.com\n" "https://$p${h}jobsuk.com/"; done; done
# 3. Rollback (same call, rollback body)
curl -s -X PUT -H "Authorization: Bearer $CF_TOKEN" -H "Content-Type: application/json" \
  --data @redirect_rollback.json "https://api.cloudflare.com/client/v4/accounts/$ACC/rules/lists/$LIST/items"
```
The ruleset rule needs no write in either direction. Item ids change on PUT (cosmetic).

## 5. Risks / continuity
1. 301 is browser-cacheable: visitors who received the new 301 keep it after a rollback. Both old and new targets answer 200 and render the same board, so the exposure is cosmetic.
2. Free-plan ceiling: 8 items total in the account (limit 20); unchanged by this change.
3. Backups: `redirect_rollback.json` here + the committed generator (production common.py regenerates the current targets). Workarounds: Cloudflare dashboard edit of the list; `ops/sector_redirects.py`. Fallback: current targets (sector-only) keep every domain working with the neutral or sector-inferred logo.
4. Order: release verified live (BOARDS + /assets/boards/*.jpg 200) -> apply -> verify step 2 -> browser check of conservationjobsuk.com showing the ConservationJobs logo. Do not close request 9 before that live check.

