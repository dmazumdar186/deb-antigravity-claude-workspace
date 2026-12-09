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
