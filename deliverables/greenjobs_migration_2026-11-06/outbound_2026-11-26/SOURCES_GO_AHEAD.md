# Sources for EMAIL_DIANA_GO_AHEAD.txt (internal, never sent)

1. Records copied: `cf_zone_copy.py --verify` 26 Nov 2026: 10 zones, expected = found, missing 0, extra 0 (greenjobs.ie 15, greenjobs.co.uk 11, each sector domain 6; includes 8 Resend send.* records). Independent checker against the raw 2026-11-20 inventory: 0 real misses (A/MX behind CNAMEs only; DKIM byte-equal). Output `.tmp/cf_zone_copy_verify.json`.
2. Nameservers: Cloudflare API zone `name_servers`, 26 Nov 2026: greenjobs.ie brenda/lex; greenjobs.co.uk clark/maria; all 8 sector zones brenda/lex.
3. Registrars: build/dns/ZONE_INVENTORY_2026-11-20.md table (greenjobs.co.uk Team Blue = LetsHost; 8 sector domains 123-Reg Limited; greenjobs.ie Hosting Ireland per guides/hosting_ireland.md).
4. "within one working day, by 12:00 on Tue 1 Dec": guides/hosting_ireland.md and letshost.md Step 2; 123reg.md Step 2 (one working day).
5. "Nothing changes ... until the switch on Thu 3 Dec": the three guides' Step 2 closing paragraph. Live NS checked unchanged 26 Nov (old NS on all 10).
6. "reply done with screenshots": point 13 (Hosting Ireland, LetsHost), point 16 (123 Reg).
7. Eight sector domains: Keith's question (keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt:36, silence by Wed 25 = forward); Diana 26 Nov: no email addresses on the sector domains ("no as I am aware"). renewablejobsuk.com is not registered (RDAP 404, NXDOMAIN) and is left out.
8. Preconditions not yet seen in the inbox: Diana's Step 1 reply for each guide. Operator decides when to send.
