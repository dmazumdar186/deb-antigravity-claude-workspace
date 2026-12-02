# GreenJobs DNS rollback runbook (nameserver move to Cloudflare, 26 Nov 2026)

Internal, operator only. Written 26 Nov 2026 while the 123 Reg domains were moving. The guard that tells you when to use this page is `execution/gtm_client_workflows/greenjobs_redesign/ops/dns_watcher.py --parity` (one line per domain, OK or DRIFT, exit 2 on drift; state in `.tmp/greenjobs_guard/parity_state.json`). Nothing in this runbook is sent by code. Every message to Diana is written by the operator and goes through `/redteam` and `ask_lint.py` first.

## From the switch on (Thu 3 Dec): the fallback holds on its own (added 28 Nov)

Strategies' contract ends on 3 Dec: no access, no requests, no rollback to Strategies. The DNS rollback below would
point visitors back at Strategies' servers, so it is **not** a fallback for the new platform; use it only for a
mail-record problem during the nameserver move. Hard stop 14:00 UTC (self-imposed; no certificate-expiry time is backed by stored evidence, panel F06 2 Dec):
the switch must be complete before 14:00 UTC. The self-contained fallback, all inside GreenJobs' own accounts:

1. **Code:** `deploy/rollback.sh --record <deploy_record.json> [--execute]` restores the previous Worker version and
   both Pages deployments (staging drills 7.6 s and 10.4 s). The first production deploy has no previous version
   (the record says `previous.first_deploy: true`): for that record `rollback.sh` runs
   `release.py unroute --env production --record <deploy_record.json> [--execute]` instead, which deletes the
   `greenjobs-platform` Worker routes on both zones so every request falls through to the Pages sites (dry run by
   default; idempotent). Re-routing = promoting a fixed commit. Detail: `build/CUTOVER_RUNBOOK.md` §4.
   For NON-mail Worker faults only: a mail fault uses the kill switch (`wrangler secret delete RESEND_API_KEY`,
   CUTOVER §4 "Mail misbehaves"), because the A version drops applicants' CVs and refuses accounts@gaiatalent.com
   on the console (panel F03).
2. **Data, minutes old:** D1 Time Travel (30 days, point in time; bookmark readable on 28 Nov:
   `wrangler d1 time-travel info greenjobs --env production`); `release.py promote` records a bookmark before every
   migration.
3. **Data, daily:** `ops/d1_backup.py --live` dump in R2 `greenjobs-backups` (first live backup and live restore
   drill passed 28 Nov; it runs daily at 02:23 UTC as a scheduled task in the "GreenJobs ops runner" cloud session;
   the `greenjobs_backup.yml` workflow stays dormant). Restore minutes-old data with
   `wrangler d1 time-travel restore greenjobs --bookmark <bookmark> --env production`.
   To replay a daily dump into a new, empty D1, reorder it first (the raw export puts child tables before the
   rebuilt `jobs` table and fails with `no such table: main.jobs`):
   `python3 ops/d1_dump_order.py --in dump.sql --out dump.ordered.sql`, then
   `wrangler d1 execute <new db> --remote --file dump.ordered.sql`. Time Travel restore of the same database is
   unaffected and needs no reorder.
4. **Data, from scratch:** the full Strategies archive in R2 `greenjobs-archive` (288 files, sha256-checked);
   `ops/import_rehearsal.py` rebuilt every job, application and account from it with 0 missing on 28 Nov (~45 min).
5. **DNS:** both zones and every record live in GreenJobs' Cloudflare account; a record fix is made there.

## Guardrail

1. No old hosting or DNS account at Hosting Ireland, LetsHost, 123 Reg or Strategies is cancelled, downgraded or allowed to lapse until at least 14 days after the 3 Dec switch, so not before Thu 17 Dec 2026. The old zones and the old web and mail hosts are the rollback target until then.
2. A rollback only moves nameservers back. It never deletes the Cloudflare zones; they stay as they are so the move can be retried.

## When to roll back (triggers, any domain)

1. The guard prints `DRIFT www ...` for a domain, which means https://www.<domain>/ did not end on 200 on 2 consecutive runs after its nameserver change. Exceptions noted by the guard, never triggers: bare https://greenjobs.ie and https://greenjobs.co.uk (connection reset before the move, ZONE_INVENTORY_2026-11-20.md:506), every sector apex (same), www.conservationjobsuk.com (certificate name mismatch since at least 20 Nov, ZONE_INVENTORY_2026-11-20.md:505), and wastejobsuk.com and waterjobsuk.com, which have no apex A by design.
2. The guard prints a DRIFT on MX or SPF (`MX@...` or `SPF@...` differs from the baseline), or on any mail record (DKIM `_domainkey`, `_dmarc`, `mail.`, `autodiscover`).
3. The client reports bounced or missing mail on any address at the domain.
4. The guard prints `registry NS ... is neither the old set nor Cloudflare` (a typo or half-changed nameserver set). Fix forward first: ask Diana to correct the names to the Cloudflare pair. Roll back only if that cannot be done the same day.
5. First try the fix in Cloudflare: if a record is missing or wrong in the Cloudflare zone, add or correct it there from `build/dns/LIVE_BASELINE_2026-11-26.json` (minutes, no client action). Roll back the nameservers only when the fault cannot be fixed in the zone within the hour, or mail is bouncing now.

## Group 1: greenjobs.ie at Hosting Ireland

1. Old nameservers, all four:
   1. ns1.webhostingireland.ie
   2. ns2.webhostingireland.ie
   3. ns3.webhostingireland.ie
   4. ns4.webhostingireland.eu
2. Who acts: Diana, in her own Hosting Ireland login, following the undo section of `guides/hosting_ireland.md` lines 95 to 105 ("If I ask you to undo Step 2"). The operator writes the request; she never shares a password.
3. Restore source if the Hosting Ireland zone turns out empty after switching back: `build/dns/LIVE_BASELINE_2026-11-26.json` (captured 26 Nov 16:05 UTC from the old servers, method in its header), plus `build/dns/zone_inventory_2026-11-20.json` (the baseline's resolver listed the old Hosting Ireland names while its apex NS answer was already the Cloudflare pair, so cross-check against the inventory). The 14 `_<hex>` certificate validation CNAMEs are not in either; they need the Hosting Ireland zone file (ticket 081720, risk 2 below).
4. Check after: run the guard. Resolver NS for greenjobs.ie shows the four names above on both dns.google and cloudflare-dns.com (the NS TTL is 86400, so allow up to 24 hours); MX is 10 filter1.webhostingireland.ie and 20 filter2.webhostingireland.ie; SPF is unchanged; https://www.greenjobs.ie/ ends on 200; Diana confirms a test mail to an @greenjobs.ie address arrives.

## Group 2: greenjobs.co.uk at LetsHost

1. Old nameservers, all three:
   1. ns5.dnsireland.com
   2. ns6.dnsireland.com
   3. ns7.dnsireland.ie
2. Who acts: Diana, in her own LetsHost login, following the undo section of `guides/letshost.md` lines 95 to 103.
3. Restore source: the LetsHost zone file Diana forwarded on 26 Nov 11:02 (ticket 8022211, Gmail message 1a21785ece227c5e), saved verbatim at `build/dns/registrar_exports/letshost_greenjobs.co.uk_2026-11-26.zone`; it is the authority for this domain. Checked 26 Nov ~17:00 UTC: all 10 of its records (localhost excluded on purpose) are in the Cloudflare zone. Note that `LIVE_BASELINE_2026-11-26.json` for greenjobs.co.uk was captured after the move (its resolver_ns is clark and maria.ns.cloudflare.com), so for this one domain it is a copy of Cloudflare, not of LetsHost. The Resend records under send.greenjobs.co.uk were never at LetsHost and are not restored there.
4. Check after: guard run; resolver NS shows the three names above; MX is 0 mail.greenjobs.co.uk; SPF is v=spf1 +a +mx +include:spf.strategiesuk.net -all; https://www.greenjobs.co.uk/ ends on 200; a test mail to info@greenjobs.co.uk arrives.

## Group 3: the 8 sector domains at 123 Reg

1. Old nameservers, per domain (two each):
   1. conservationjobsuk.com: ns31.domaincontrol.com and ns32.domaincontrol.com
   2. ecologyjobsuk.com: ns15.domaincontrol.com and ns16.domaincontrol.com
   3. environmentaljobsuk.com: ns09.domaincontrol.com and ns10.domaincontrol.com
   4. renewableenergyjobsuk.com: ns67.domaincontrol.com and ns68.domaincontrol.com
   5. solarjobsuk.com: ns67.domaincontrol.com and ns68.domaincontrol.com
   6. windjobsuk.com: ns07.domaincontrol.com and ns08.domaincontrol.com
   7. wastejobsuk.com: ns31.domaincontrol.com and ns32.domaincontrol.com
   8. waterjobsuk.com: ns45.domaincontrol.com and ns46.domaincontrol.com
2. Who acts: Diana, in her own 123 Reg login, following the undo section of `guides/123reg.md` lines 101 to 112, one domain at a time, only for the domains named in the request. The guide says to choose "I'll use my own nameservers" and type the old names; choosing "123 Reg Nameservers" would point the domain at a different, empty 123 Reg zone.
3. Caveat, read before asking: 123 Reg's own nameserver dialog warns that existing DNS records are not copied over when nameservers change, and that the website and email may stop working until records exist at the new provider (Diana's 15:52 screenshot, `outbound_2026-11-26/SOURCES_REPLY_1552.md` item 1). So after switching back, the 123 Reg (domaincontrol.com) zone may be empty. Before asking Diana to switch back, confirm with her or 123 Reg that the zone still holds its records; if it does not, the records must be restored from `build/dns/LIVE_BASELINE_2026-11-26.json` (captured 26 Nov 16:05 UTC; for every sector domain the apex NS answer in it is the old domaincontrol.com pair, so its records came from the old servers. For ecologyjobsuk.com the resolver already listed the Cloudflare pair at capture time, so cross-check that domain against `build/dns/zone_inventory_2026-11-20.json` before restoring). The same caveat applies in principle to Hosting Ireland and LetsHost.
4. Check after: guard run. RDAP at the .com registry (`https://rdap.verisign.com/com/v1/domain/<domain>`) lists the two old names; MX is 0 smtp.secureserver.net and 10 mailstore1.secureserver.net; SPF is v=spf1 mx a include:secureserver.net -all; https://www.<domain>/ ends on 200 (except www.conservationjobsuk.com, pre-existing). For wastejobsuk.com and waterjobsuk.com, the wildcard probe `zz-wildcard-probe.<domain>` must still answer with the CNAME to www-greenjobs-co-uk.cname.strategiesuk.net.

## Risk register

| # | Risk | Owner | Action and date |
|---|------|-------|-----------------|
| 1 | The `*.greenjobs.ie` Let's Encrypt certificate (issued through DNS-01 `_acme-challenge` records at the old DNS host, most likely cPanel AutoSSL covering mail.greenjobs.ie, webmail and the other cPanel names) expires 2027-01-04. With DNS now on Cloudflare, the old host can no longer write the `_acme-challenge` TXT, so the certificate cannot renew itself. Mail clients connecting to mail.greenjobs.ie could then see a certificate error. | Operator to decide with Keith | Decide owner and action before 2026-12-20. Options: ask Hosting Ireland to switch AutoSSL to HTTP validation for those names, add a `_acme-challenge` CNAME delegation if the host supports it, or confirm the certificate is no longer needed once mail moves. The guard keeps the `_acme-challenge.greenjobs.ie` name required (values excluded, dns_parity_exclusions.json). |
| 2 | 14 `_<hex>` cPanel/Sectigo domain-control-validation CNAMEs on greenjobs.ie were cut off in the client's Step 1 screenshots and are not in Cloudflare. They validate certificates on the old host only. | Diana (Hosting Ireland support) | Still need the Hosting Ireland zone file, ticket 081720 (opened 25 Nov 16:03, "Nothing yet" on 26 Nov 09:38). When it arrives, diff it against Cloudflare and add these records. Tracked as `zonefile_hosting_ireland` in CLIENT_STEPS.json. | **Closed 27 Nov 2026:** full values from the Hosting Ireland zone file (ticket 081720, `build/dns/registrar_exports/hostingireland_greenjobs.ie_2026-11-27.zone`); all 14 added to Cloudflare by `cf_zone_copy.py --live` (14 created, 0 conflicts; resolve publicly), parity exclusions updated.
| 3 | Rollback lands on an empty registrar zone (see the 123 Reg caveat). | Operator | Restore from LIVE_BASELINE_2026-11-26.json (sector domains, greenjobs.ie) or the LetsHost zone file (greenjobs.co.uk) before or immediately after the switch back. |
| 4 | Old accounts cancelled too early, removing the rollback target. | Operator, Keith | Guardrail above: nothing cancelled before Thu 17 Dec 2026. |
