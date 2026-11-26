# Evidence for STATUS_2026-11-26 "fact N" lines (internal, never sent)

Checks run by the orchestrator on Thu 26 Nov 2026 (UTC). Output files under `.tmp/` in the workspace.

1. Fact 1, nameservers: all 10 domains delegated to Cloudflare; `dns_watcher.py --parity` 17:46Z and 18:43Z exit 0: every domain "OK", "parity ok", "www 200" (except www.conservationjobsuk.com, pre-existing certificate warning, named in EMAIL_DIANA_CONFIRM_DNS.txt), "MX+SPF = baseline". Also build/dns/POST_MOVE_CHECK_2026-11-26.json.
2. Fact 2, signed documents: THREAD_DIANA_2026-11-26.md:16 (Keith 11:03 "Attached are both documents signed and dated.").
3. Fact 3, 1% for the Planet: removed from the new site source (commit bdc310a3, merged to main 02b89db2). Preview greenjobs-redesign.pages.dev republished 26 Nov ~18:00Z (deployment 33d80b56). After the deploy, all 230 preview pages fetched: 0 contain "1% for the Planet" or the logo; logo file returns 404. Live www.greenjobs.ie and www.greenjobs.co.uk (old supplier's sites) unchanged: their "1% for the Planet Member" page still loads (200), until the switch.
4. Fact 4, hourly check: scheduled task "GreenJobs live monitor" runs at :41 every hour, checks all 10 domains (nameservers, records, www, MX/SPF) and alerts the operator's phone on a confirmed change; ran 17:41Z and 18:41Z, both OK; alert path tested 17:27Z (received by the operator).
5. Fact 5, visitors: the new site goes live only at the switch on Thu 3 Dec; the nameserver move kept every record (item 1), so the old sites serve as before.
