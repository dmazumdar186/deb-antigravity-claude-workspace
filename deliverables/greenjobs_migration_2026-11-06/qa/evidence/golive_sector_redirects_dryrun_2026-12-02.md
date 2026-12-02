# Flow 12: sector-domain redirects, runbook dry run (CUTOVER row 7b [READ-ONLY]), 2 Dec 2026 ~18:00 UTC

Verdict: **PASS** (dry run matches every expectation CUTOVER row 7b lists).

Command: `python3 $GJ/ops/sector_redirects.py` (no `--live`: GET only, nothing written). Exit **0**.
Token: first usable of the `common.cf_token` order (active, verified via `/user/tokens/verify`). Spend 0.00.

| Row 7b expectation | Seen |
|---|---|
| account resolves | `account: Accounts@greenjobs.ie's Account` |
| `writes planned: 19` | `writes planned: 19` (1 list create with 8 items, 1 ruleset create, 14 overwrites of Strategies A/CNAME, 2 creates for bare wastejobsuk.com / waterjobsuk.com) |
| no `REFUSED` line | 0 |
| 6 `WARN ... SPF uses the 'a' mechanism` | 6 (conservation, ecology, environmental, renewableenergy, wind, solar) |
| MX/TXT/SRV untouched | every zone lists `untouched: 6` or `7 (CNAME, MX, SRV, TXT)` |
| `spend: 0.00` | yes |
| ceiling | `other redirect items 0, ceiling 20` |

Plan file: `.tmp/sector_redirects_plan.json` (uncommitted scratch, the path the runbook names).

Not covered (by design, operator-only on switch day): `--phase list --live`, `--phase dns --live`, the 16-host curl of row 7c.

## Output (verbatim)

```
account: Accounts@greenjobs.ie's Account
list greenjobs_network_forwards: create (8 items; other redirect items 0, ceiling 20); diff {'add': ['conservationjobsuk.com/', 'ecologyjobsuk.com/', 'environmentaljobsuk.com/', 'renewableenergyjobsuk.com/', 'solarjobsuk.com/', 'wastejobsuk.com/', 'waterjobsuk.com/', 'windjobsuk.com/'], 'remove': [], 'change': []}
rule greenjobs_sector_domains: create_ruleset (http.request.full_uri in $greenjobs_network_forwards)
  conservationjobsuk.com           overwrite have: A 212.250.3.80 proxied=False
  www.conservationjobsuk.com       overwrite have: CNAME www-greenjobs-co-uk.cname.strategiesuk.net proxied=False
  conservationjobsuk.com           untouched: 6 (CNAME, MX, SRV, TXT)
  ecologyjobsuk.com                overwrite have: A 212.250.3.80 proxied=False
  www.ecologyjobsuk.com            overwrite have: CNAME www-greenjobs-co-uk.cname.strategiesuk.net proxied=False
  ecologyjobsuk.com                untouched: 6 (CNAME, MX, SRV, TXT)
  environmentaljobsuk.com          overwrite have: A 212.250.3.80 proxied=False
  www.environmentaljobsuk.com      overwrite have: CNAME www-greenjobs-co-uk.cname.strategiesuk.net proxied=False
  environmentaljobsuk.com          untouched: 6 (CNAME, MX, SRV, TXT)
  renewableenergyjobsuk.com        overwrite have: A 212.250.3.80 proxied=False
  www.renewableenergyjobsuk.com    overwrite have: CNAME www-greenjobs-co-uk.cname.strategiesuk.net proxied=False
  renewableenergyjobsuk.com        untouched: 6 (CNAME, MX, SRV, TXT)
  windjobsuk.com                   overwrite have: A 212.250.3.80 proxied=False
  www.windjobsuk.com               overwrite have: CNAME www-greenjobs-co-uk.cname.strategiesuk.net proxied=False
  windjobsuk.com                   untouched: 6 (CNAME, MX, SRV, TXT)
  solarjobsuk.com                  overwrite have: A 212.250.3.80 proxied=False
  www.solarjobsuk.com              overwrite have: CNAME www-greenjobs-co-uk.cname.strategiesuk.net proxied=False
  solarjobsuk.com                  untouched: 6 (CNAME, MX, SRV, TXT)
  wastejobsuk.com                  create    have: none
  www.wastejobsuk.com              overwrite have: CNAME www-greenjobs-co-uk.cname.strategiesuk.net proxied=False
  wastejobsuk.com                  untouched: 7 (CNAME, MX, SRV, TXT)
  waterjobsuk.com                  create    have: none
  www.waterjobsuk.com              overwrite have: CNAME www-greenjobs-co-uk.cname.strategiesuk.net proxied=False
  waterjobsuk.com                  untouched: 7 (CNAME, MX, SRV, TXT)
WARN conservationjobsuk.com: SPF uses the 'a' mechanism and the apex A changes to Cloudflare; mail sent from the old apex IP would lose SPF (TXT left untouched)
WARN ecologyjobsuk.com: SPF uses the 'a' mechanism and the apex A changes to Cloudflare; mail sent from the old apex IP would lose SPF (TXT left untouched)
WARN environmentaljobsuk.com: SPF uses the 'a' mechanism and the apex A changes to Cloudflare; mail sent from the old apex IP would lose SPF (TXT left untouched)
WARN renewableenergyjobsuk.com: SPF uses the 'a' mechanism and the apex A changes to Cloudflare; mail sent from the old apex IP would lose SPF (TXT left untouched)
WARN windjobsuk.com: SPF uses the 'a' mechanism and the apex A changes to Cloudflare; mail sent from the old apex IP would lose SPF (TXT left untouched)
WARN solarjobsuk.com: SPF uses the 'a' mechanism and the apex A changes to Cloudflare; mail sent from the old apex IP would lose SPF (TXT left untouched)
writes planned: 19

plan -> /home/user/deb-antigravity-claude-workspace/.tmp/sector_redirects_plan.json (dry run: GET only, nothing written)
spend: 0.00
EXIT=0
```
