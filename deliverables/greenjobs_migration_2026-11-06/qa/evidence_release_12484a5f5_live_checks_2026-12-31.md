# Release 12484a5f5: checks on the live sites, 31 December 2026

Staging run 52932137393: full smoke pass, every required case pass. Promotion run 52935619421, live before 09:07 UTC on both boards. Worker version d88426a8 (previous release 15f9161f5, worker version c37273e2, is the rollback target).

1. Staff sign-in with an emailed code on greenjobs.ie and greenjobs.co.uk: signed in on both, staff job list answered 200 on both (code mails 1a2cb5afc1174217, 1a2cb5be2208183b).
2. Test job "Internal release check r8" with a job description file on both boards: file uploaded, public download identical, application with a CV accepted (201) on both at 09:09:29 UTC, job closed at 09:09:31, page 410 and file 404 afterwards.
3. All four application mails are in the inbox: two to the advertiser (1a2cb5c9654d1217, 1a2cb5c99d02f96f), one applicant confirmation per site (1a2cb5ca351095d6 Ireland, 1a2cb5c9a74bd19f UK).
4. UK sign-in mail requested at 09:10:24 UTC: in the inbox (1a2cb5d893169b2c). No UK mail of 31 December is in spam; six from the three days before are.
5. ConservationJobs: conservationjobsuk.com opens the UK board on its sector at phone and desktop width; the job feed holds 37 UK and 23 Irish adverts in that sector.
6. Closing dates: the first UK advert left the board at its closing time (174 adverts at 09:10, 173 at 09:20 UTC); no advert past its closing time is still shown. Ireland 160.
7. Alert matching with the code now live, on this morning's alerts and jobs: 2 of 75 alerts gain jobs, none loses one.

Not proven: a digest from an alert in the old format has not been seen in the test inbox. The test job, its two applications and CV files wait for the clean-up tool, which leaves anything younger than two hours.
