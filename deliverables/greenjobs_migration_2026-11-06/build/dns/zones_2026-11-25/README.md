# GreenJobs zone files, import-ready (2026-11-25)

Internal. Built 2026-11-25 16:04 UTC by `../build_zones.py` from the DNS-panel screenshot transcription (`../../../evidence/dns_step1_2026-11-25.md`, hand-copied into `../panel_records_2026-11-25.json`) and public Cloudflare DNS-over-HTTPS lookups made today. Nothing was changed at any provider; no Cloudflare or wrangler call was made. Re-run: `python3 build_zones.py` then `python3 check_zones.py --readme zones_2026-11-25/README.md` (both in `build/dns/`).

## How to use

1. Cloudflare dashboard, zone for the domain, DNS, Records, Import and Export, upload `<domain>.zone`. Leave "Proxy imported DNS records" unticked; every A/AAAA/CNAME line also carries `cf_tags=cf-proxied:false`.
2. Before the nameserver change, add every UNRESOLVED record below by hand once its full value is known (from the host's zone export), or confirm it is not needed.
3. Diff the imported zone against the live one (runbook Fri 27 Nov step); `check_zones.py` does the public half of that.

Source rules: panel value when fully readable; else a public lookup of that exact name/type, accepted only when it agrees with every readable part of the panel row; else left out and listed as UNRESOLVED. A cut-off value is never imported as if complete. TTLs: panel TTL where there is a panel row; for public-only records the highest TTL seen on 20 or 25 Nov (resolvers count TTLs down, so this can be lower than the real one).

## Record counts

| Domain | Panel rows (excl. NS/SOA) | In zone: from panel | In zone: from public DNS | UNRESOLVED (left out) | Zone total |
|---|---|---|---|---|---|
| greenjobs.ie | 67 | 45 | 9 | 13 | 54 |
| greenjobs.co.uk | 0 | 0 | 9 | 0 | 9 |
| conservationjobsuk.com | 9 | 9 | 0 | 0 | 9 |
| ecologyjobsuk.com | 8 | 8 | 0 | 0 | 8 |
| environmentaljobsuk.com | 9 | 9 | 0 | 0 | 9 |
| renewableenergyjobsuk.com | 9 | 9 | 0 | 0 | 9 |
| solarjobsuk.com | 9 | 9 | 0 | 0 | 9 |
| windjobsuk.com | 9 | 9 | 0 | 0 | 9 |
| wastejobsuk.com | 9 | 9 | 0 | 0 | 9 |
| waterjobsuk.com | 9 | 9 | 0 | 0 | 9 |

greenjobs.co.uk: source is public DNS only until LetsHost answers ticket #8022211 (Diana asked for the full zone file on 25 Nov; the LetsHost DNS Manager list is empty). Public DNS shows only names that are queried, so records under names nobody guessed (e.g. other DKIM selectors, verification TXT on odd names) can be missing. Replace this zone with LetsHost's export when it arrives.

Sector domains (123 Reg): the panel showed every row ("x of 12" / "11 of 11"), all fully readable. Page-1 images for environmentaljobsuk.com and renewableenergyjobsuk.com are attributed by their public TXT D-values (evidence section 1). `_domainconnect` and `email` CNAMEs point at GoDaddy/123 Reg services and are kept as found.

## UNRESOLVED (left out of the zone files)

### greenjobs.ie (13)

| Panel row | Type | Name (as shown) | Value (as shown) | TTL | Why |
|---|---|---|---|---|---|
| 17 | TXT | _cpanel-dcv-test-record.greenjo[cut off] | _cpanel-dcv-test-record=Rp9LQkT7DiRPosX4HhkNpCJpbNVvy1GJoeUtPJzj0KKG2G2AcIwea1YEq0O2WbP5 | 14400 | public _cpanel-dcv-test-record.greenjobs.ie TXT = '"_cpanel-dcv-test-record=dLHgA5iVni2... |
| 20 | CNAME | _b28db204b6648368613a20b409[cut off] | 172a5466b81efaf75c8ad2de[cut off] | 14400 | name cut off in the screenshot (random hash label); a cut-off name cannot be looked up ... |
| 23 | CNAME | _4dfb0a16ccceda30ef0eb0d1521e[cut off] | 938fb8896fc0da17fd0b0e97[cut off] | 14400 | name cut off in the screenshot (random hash label); a cut-off name cannot be looked up ... |
| 24 | CNAME | _e61ad71c65135a77d357d3e2aedb[cut off] | c2d84ef331ad1791a2318aa9[cut off] | 14400 | name cut off in the screenshot (random hash label); a cut-off name cannot be looked up ... |
| 25 | CNAME | _91409607f5e437af56fd5f98d93d3[cut off] | e53b7bcada2d4ce708c359[cut off] | 14400 | name cut off in the screenshot (random hash label); a cut-off name cannot be looked up ... |
| 26 | CNAME | _bd3839eb81658e0cfc2789ff36da[cut off] | 8087ac382d8c934cd9523a[cut off] | 14400 | name cut off in the screenshot (random hash label); a cut-off name cannot be looked up ... |
| 27 | CNAME | _3fa7df66daacbb0438960912b63[cut off] | d2d833cb0ec6d4bb5b1410[cut off] | 14400 | name cut off in the screenshot (random hash label); a cut-off name cannot be looked up ... |
| 28 | CNAME | _c5cb685e14a9252d7603ebd56d[cut off] | bc0cc46b988d72101a639cc[cut off] | 14400 | name cut off in the screenshot (random hash label); a cut-off name cannot be looked up ... |
| 29 | CNAME | _7e0155e7d729f97e9c7054d5cf43[cut off] | b9436819930bee8e71769b7[cut off] | 14400 | name cut off in the screenshot (random hash label); a cut-off name cannot be looked up ... |
| 30 | CNAME | _884b22bd8f93d6d75a9e8eba818[cut off] | 4df3eb61254228444dc87c3[cut off] | 14400 | name cut off in the screenshot (random hash label); a cut-off name cannot be looked up ... |
| 31 | CNAME | _2f817c6bf2a306d29e483439c46f[cut off] | a2a52908098af87339ba60[cut off] | 14400 | name cut off in the screenshot (random hash label); a cut-off name cannot be looked up ... |
| 32 | CNAME | _e7bf5f15a47b584a51866fc84b92[cut off] | 8341f5a6a2db59d968dbe0[cut off] | 14400 | name cut off in the screenshot (random hash label); a cut-off name cannot be looked up ... |
| 33 | CNAME | _bd6a450006ec6bb8bbfd7266d8[cut off] | f6f998d35ee4c2edaede707[cut off] | 14400 | name cut off in the screenshot (random hash label); a cut-off name cannot be looked up ... |

The `_<hash>` CNAMEs on greenjobs.ie have the pattern of cPanel AutoSSL (Sectigo/Comodo) domain-validation records. Their full names and targets exist only in the Hosting Ireland zone file; ask for the export. If they are AutoSSL DCV records they are not needed once certificates come from Cloudflare.

Public probe on greenjobs.ie: 134 name/type queries, wildcard test NXDOMAIN, 0 failed lookups.
Public probe on greenjobs.co.uk: 218 name/type queries, wildcard test NXDOMAIN, 0 failed lookups.

## Notes (written 2026-11-25; re-check if this README is regenerated later)

1. greenjobs.ie rows 54 and 65 (`_autodiscover._tcp` SRV): the transcription read the target as `cpanelemaildiscovery.cpar...`. The screenshots (A_14, A_17) show the last glyph clipped mid-letter at the field edge, so only `cpa` is certain; public DNS gives `cpanelemaildiscovery.cpanel.net`, which fits.
2. greenjobs.ie row 17 (`_cpanel-dcv-test-record` TXT) has a different value in public DNS today than in the screenshot, and the greenjobs.ie SOA serial moved from 2026112002 (20 Nov) to 2026112504 (four edits today). cPanel AutoSSL rewrites this test record on each run; it is not needed once Cloudflare serves the zone.
3. The two `_acme-challenge` TXT records on greenjobs.ie are leftovers of past certificate issuance; harmless to import, not needed.
4. `localhost` A 127.0.0.1 exists on greenjobs.ie (panel) and greenjobs.co.uk (public). Kept as found; if Cloudflare's import refuses a loopback address, drop that one line.
5. greenjobs.co.uk has a `blog` CNAME to `blog-greenjobs-co-uk.cname.strategiesuk.net.` that the 20 Nov inventory did not query. Like `www`, it points at Strategies and will stop working when their contract ends.
6. waste/waterjobsuk.com have no apex A record (panel and public DNS agree), so the bare domains do not resolve today; only `www` and the wildcard do.

## Changes in public DNS since the 20 Nov inventory

Every name/type queried on 2026-11-20 was queried again today. Only differences are listed.

| Name | Type | Change | 20 Nov | 25 Nov |
|---|---|---|---|---|
| greenjobs.ie | SOA | serial/contents changed (zone edited) | ns1.webhostingireland.ie. admins.hostingireland.ie. 2026112002 86400 7200 3600000 86400 | ns1.webhostingireland.ie. admins.hostingireland.ie. 2026112504 86400 7200 3600000 86400 |

## Records in the 20 Nov inventory that are not in the zone files

- wastejobsuk.com: 13 names answered on 20 Nov only through the wildcard `*` CNAME, which is in the zone (e.g. admin.wastejobsuk.com, autodiscover.wastejobsuk.com, cpanel.wastejobsuk.com). Not separate records; nothing lost.
- waterjobsuk.com: 13 names answered on 20 Nov only through the wildcard `*` CNAME, which is in the zone (e.g. admin.waterjobsuk.com, autodiscover.waterjobsuk.com, cpanel.waterjobsuk.com). Not separate records; nothing lost.


## Checker result (`check_zones.py`)

<!-- CHECKER:BEGIN -->
| Zone | Records | MATCH | DIFF | EXTRA |
|---|---|---|---|---|
| conservationjobsuk.com | 9 | 9 | 0 | 0 |
| ecologyjobsuk.com | 8 | 8 | 0 | 0 |
| environmentaljobsuk.com | 9 | 9 | 0 | 0 |
| greenjobs.co.uk | 9 | 9 | 0 | 0 |
| greenjobs.ie | 54 | 54 | 0 | 0 |
| renewableenergyjobsuk.com | 9 | 9 | 0 | 0 |
| solarjobsuk.com | 9 | 9 | 0 | 0 |
| wastejobsuk.com | 9 | 9 | 0 | 0 |
| waterjobsuk.com | 9 | 9 | 0 | 0 |
| windjobsuk.com | 9 | 9 | 0 | 0 |

Result: PASS (all MATCH).
<!-- CHECKER:END -->
