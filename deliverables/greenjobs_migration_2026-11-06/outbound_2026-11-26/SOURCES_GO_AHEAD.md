# Sources for EMAIL_DIANA_GO_AHEAD.txt (internal, never sent)

1. Records copied: `cf_zone_copy.py --verify` 26 Nov 2026: 10 zones, expected = found, missing 0, extra 0 (greenjobs.ie 15, greenjobs.co.uk 11, each sector domain 6; includes 8 Resend send.* records). Independent checker against the raw 2026-11-20 inventory: 0 real misses (A/MX behind CNAMEs only; DKIM byte-equal). Output `.tmp/cf_zone_copy_verify.json`.
2. Nameservers: Cloudflare API zone `name_servers`, 26 Nov 2026: greenjobs.ie brenda/lex; greenjobs.co.uk clark/maria; all 8 sector zones brenda/lex.
3. Registrars: build/dns/ZONE_INVENTORY_2026-11-20.md table (greenjobs.co.uk Team Blue = LetsHost; 8 sector domains 123-Reg Limited; greenjobs.ie Hosting Ireland per guides/hosting_ireland.md).
4. "within one working day, by 12:00 on Tue 1 Dec": guides/hosting_ireland.md and letshost.md Step 2; 123reg.md Step 2 (one working day).
5. "Nothing changes ... until the switch on Thu 3 Dec": the three guides' Step 2 closing paragraph. Live NS checked unchanged 26 Nov (old NS on all 10).
6. "reply done with screenshots": point 13 (Hosting Ireland, LetsHost), point 16 (123 Reg).
7. Eight sector domains: Keith's question (keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt:36, silence by Wed 25 = forward); Diana 26 Nov: no email addresses on the sector domains ("no as I am aware"). renewablejobsuk.com is not registered (RDAP 404, NXDOMAIN) and is left out.
8. Preconditions not yet seen in the inbox: Diana's Step 1 reply for each guide. Operator decides when to send.
9. SEND RULE (round 1, all lenses): send only after Diana's Step 1 reply for each guide is in and its records are diffed against the Cloudflare zones (add any missing with `cf_zone_copy.py --live --extra-records`). Evidence the public copy can miss records: certificate logs on 26 Nov showed live blog.greenjobs.co.uk (CNAME) and blog.greenjobs.ie (A + TXT) absent from the 2026-11-20 inventory; added 26 Nov (greenjobs.ie 17, greenjobs.co.uk 12, verify missing 0).
10. Deadline line: guides' Step 2 "If you can't do it by then, reply to the go-ahead email straight away and tell me" (hosting_ireland.md:39, letshost.md:40). Diana works Wed and Thu (SOURCES_DIANA_2026-11-26.md:12), hence "the day you get this email".
11. "Nothing changes for visitors: the sites keep working as they are until the switch": guides' Step 2 closing line (hosting_ireland.md:62). Email claim dropped.
12. Sector order matches 123reg.md list (solar before wind).
13. Step 1, LetsHost (greenjobs.co.uk): zone export received 26 Nov 11:02 UTC (Diana fwd of ticket 8022211, LetsHost 10:43). Diffed: 2 missing (ctct1/ctct2._domainkey CNAME, Constant Contact DKIM) added; `localhost A 127.0.0.1` deliberately not copied (panel default, no function, same-origin risk). Verify greenjobs.co.uk 14/14, missing 0. Hosting Ireland (ticket 081720) and 123 Reg Step 1: still not received.
14. Keith returned both documents signed and dated, 26 Nov 11:03 UTC ("Signed documents": GreenJobs-Proposal-and-Agreement.pdf, GreenJobs-Data-Processing-Agreement.pdf).
