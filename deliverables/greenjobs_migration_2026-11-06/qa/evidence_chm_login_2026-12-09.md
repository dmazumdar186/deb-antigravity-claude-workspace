# CHM login evidence (production D1, read 2026-12-09)
1. The CHM login email (acct:67224b9dd9b102aef40a7212) was mapped in employer_accounts only to ie:strat:64740 "CHM Recruit" (site ie, AdAccess EXPIRED, JobCredits 0).
2. Its sign-ins today were on site uk (sessions 11:49:09Z, 11:58:02Z). EMPLOYER_SCOPE requires e.site = session site, so the UK account page showed no employer section (looked like a candidate account).
3. Active CHM employer is uk:strat:64739 "CHM Recruit" (site uk, AdAccess ON, AdExpiry 01/06/2027, JobCredits 22, pending 0).
4. Fix applied 2026-12-09 12:40Z: employer_accounts row (CHM login email, uk:strat:64739, active, expires_at NULL), audit_log request_id ops:chm-uk-login-2026-12-09. Re-run inserted nothing (idempotent).
5. After the fix, the EMPLOYER_SCOPE query returns for that account: site ie -> ie:strat:64740 CHM Recruit; site uk -> uk:strat:64739 CHM Recruit.
6. Mattinson Partnership login (acct:e39191532f74ada1a4bc7213): scope on site ie -> ie:strat:18157 Mattinson Partnership (pending 0); site uk -> uk:strat:8800 Mattinson Partnership (pending 0).
7. Production wrangler.toml: EMPLOYER_POSTING_ENABLED = "1"; PASSWORD_SIGNIN_ENABLED = "0" (email link only).
8. Account page code (src/accounts/routes.js:402): button text "Post and manage your jobs", href /employer/, shown when posting is enabled and scope is non-empty.
9. Sign-in form (routes.js:176): button "Email me a sign-in link". Sent message (routes.js:63): "it works once, for 15 minutes ... Nothing within 5 minutes? Check your spam or junk folder".
10. Live: https://www.greenjobs.co.uk/uk/account/ 200 and https://www.greenjobs.ie/ie/account/ 200 with "Email me a sign-in link"; https://www.greenjobs.co.uk/employer/ 401 without a session.
11. Not proven live: an actual signed-in CHM session clicking through to /employer/ (needs the client's inbox).
12. Sites: greenjobs.co.uk is the UK site; greenjobs.ie is the Ireland site.

## Rashieda 20:33 ask (which addresses sign in to CHM), production D1 read 9 Dec
1. Employer uk:strat:64739: 2 active login links (chm.co.uk contact address, added 12:40:00Z; chmrecruit.co.uk address, added 2 Dec). Profile contact email = the chmrecruit.co.uk address.
2. Employer ie:strat:64740 (expired IE profile): 1 active link (the chm.co.uk contact address).
3. Duplicate uk:gj:7efbea8d: chmrecruit link disabled.
4. 4 active CHM-domain accounts; 2 linked to CHM, 2 unlinked (offered to link on client confirmation).
5. Sessions for acct:67224b9dd9b102aef40a7212 re-read 19:45Z and 19:46Z: 2 total, 0 after the 12:40:00Z link.
6. Reply draft sha d614d9e7f33e: round 2 lenses grounding PASS; reputation, counterparty, downside FAIL on 1 shared MAJOR (unanchored "not used since"), fixed in this sha. Gate round cap reached: operator waiver needed before sending.

## Post-send re-verification (production D1 19:52:19Z, live site, code)
1. Point 1: active links on uk:strat:64739 = exactly the 2 addresses in the reply (set equality, True).
2. Point 2: uk:strat:64739 email field = the chmrecruit address, AdAccess ON to 01/06/2027; ie:strat:64740 email = the chm.co.uk address, AdAccess EXPIRED 31/03/2021.
3. Point 3: 4 job.update rows by the chmrecruit address, 13:37:08Z to 13:59:36Z, all on ONE job (uk:gj:befa6515-1e03-4780-9c4c-70267266b981, employer uk:strat:64739). Reply said "CHM jobs" (plural): imprecise, 1 job.
4. Point 4: gabriella sessions 11:49:09Z and 11:58:02Z, both site uk, before the 12:40:00Z UK link; 0 sessions after. Button shown iff EMPLOYER_SCOPE non-empty for the site (accounts/routes.js:382,406; sql_0003.js:84); link is active, no expiry, site uk.
5. Point 5: both other chm.co.uk accounts active, 0 employer links.
6. Point 6: live /uk/account/ HTTP 200 and contains "Email me a sign-in link"; TOKEN_TTL_MIN = 15, single use via used_at IS NULL (accounts/core.js:19,113).
7. Name search "chm" also matched uk:strat:81807 (London Borough of Richmond, "ri-chm-ond"): not CHM, no link to any of the 4 addresses.
