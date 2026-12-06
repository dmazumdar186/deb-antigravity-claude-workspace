# GreenJobs operator decisions, 4 Dec 2026

1. Staff allowlist: 6 addresses (accounts@gaiatalent.com, debanjan@prodcraft.fyi, diana@greenjobs.ie, keith@gaiatalent.com, rashieda.ely@greenjobs.ie, rashieda@greenjobs.ie).
2. Staff sign-in continuity: Cloudflare PIN + GreenJobs email code (Resend) + Google sign-in for Google-mail domains; prod Access app pinned to its current login methods (done 4 Dec).
3. GREENJOBS_CF_TOKEN_B authorised for Access changes. Both tokens lack "Access: Organizations, Identity Providers, and Groups: Edit"; operator to add it via Claude in Chrome.
4. CV becomes a required field on the application form (promised to Rashieda, 4 Dec). Not built yet; tell her when live.
5. Gold Tap Training logo: ask Rashieda for the file; adding it is a prod change on the operator's word.
6. No client reply while a P0/P1 bug it touches is open. Rashieda reply waits until CV storage and logos are fixed, live and verified as the reader; the reply then reports them fixed.
7. Promote release candidate e008869a (B5.4.1 + CV storage + CV required + 5 logos + Latest roles live-only + staff IdP code, prod IdP disabled) approved 4 Dec after blind review GO.
8. CV retention: ask Keith first; release ships without auto-delete; question goes in the next client email.
9. Live new-client test approved (ZZ Test - GreenJobs QA, debanjan@prodcraft.fyi); staff notification to Diana and Rashieda accepted.
10. Reply to Rashieda (new client steps) sent by the operator 4 Dec ~13:00 Dublin. ZZ Test pending row rejected on live admin 12:59Z (POST /api/admin/registrations/uk:gj:afd2c50a.../reject 200; Pending companies now empty). Remaining test data: approved ZZ Test company (0 credits) and 2 closed test jobs; await "delete the test data".
11. Promote 060cc0ef (release + rule A live-source fix) approved again 4 Dec after round-2 review GO.
12. Reply to Rashieda (ECIU + ELVES logos loaded, how to post) sent by the operator 4 Dec afternoon. Release 8c2112cd live ~14:40Z. As of 15:14Z no ECIU/ELVES job found in live /api/jobs yet.
13. Enable the GreenJobs staff email-code sign-in ("GreenJobs email code") on production, approved 4 Dec after live Cloudflare PIN codes for debanjan@prodcraft.fyi (15:17, 15:19 UTC) never arrived. Done 16:45Z: Worker cfb532f5 (sha 177d6b36), Access IdP 745a6768 on app 52d1469f next to PIN and Cloudflare; real sign-ins PASS on www.greenjobs.ie and www.greenjobs.co.uk (evidence/staff_signin/prod/RESULTS.md).
14. Always Use HTTPS turned ON for all 10 zones 4 Dec ~18:00Z (engineering call; operator: should not wait for approval). Verified http->301 https on jobs, API, apex.
