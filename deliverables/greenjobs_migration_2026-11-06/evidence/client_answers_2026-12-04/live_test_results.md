# GreenJobs live new-client journey, 2026-12-04 (UTC)

| Step | Result | Evidence |
|---|---|---|
| 1 Register company | PASS | GET 200 (958 ms); POST 303 (2.57 s) 11:51:29Z -> /uk/account/ "an email from GreenJobs is on its way". Coordinator re-ran it ~11:53. |
| 2a Confirm email | PASS | msg 1a240e53fd6d799d 11:51:31Z (2 s); 2nd run msg 1a240e6c63ef95d6 11:53:13Z. To debanjan@ only. |
| 2c Finish registering | PASS (coordinator) | POST 303 11:53:38Z -> ?m=company_registered, pending (step2c.log) |
| 2 staff notification | DELIVERED x2 | thread 1a240e5a09531816: msg 1a240e5a09531816 11:51:58Z AND msg 1a240e72e3e9bb4d 11:53:40Z, each to diana@greenjobs.ie, rashieda.ely@greenjobs.ie, debanjan@. The 11:51:58Z one means the FIRST link was also finished (~11:51:57Z) by another actor (this worker only GET the page at 11:51:51Z) -> 2 pending ZZ Test registrations. |
| 3 Staff sign-in | PASS | Access OTP msg 1a240e7d16c6fb23 11:54:21Z (0 s); /admin/ 200 at 11:54:50Z. Pending list is at /admin/accounts#pending-companies (linked from /admin/). |
| 3 Approve 1 credit | PASS | POST /api/admin/registrations/uk:gj:a1414caa-.../approve 200 (734 ms) 11:56:21Z {"job_credits":1,"mail":"sent"}; email msg 1a240e9ab9c0acf0 11:56:22Z "Your GreenJobs company account is approved" (1 s), to debanjan@ only |
| 4 Employer sign-in | PASS | link msg 1a240e9ee817b93b 11:56:40Z (0 s); "Sign in to GreenJobs" -> ?m=signed_in 11:56:55Z; "Post and manage your jobs" -> /employer/ |
| 4 Employer post | PASS | POST /api/employer/jobs 201 (1.25 s) 11:57:38Z, job uk:gj:4e2cefe1-...; credits 1 -> 0 ("approved, but has no job credits left"); page 200; in /api/jobs + browser search "ZZ TEST"; logo = letter tile "Z" (div.job__logo role__logo--t) |
| 5 Staff post | PASS | POST /api/admin/jobs 201 (1.20 s) 11:58:36Z, job uk:gj:8b8113cc-...; page 200, in /api/jobs + search; also appears in the employer's console list (linked to ZZ Test by name) |
| 6 Close employer job | PASS | employer console Close selected: POST .../4e2cefe1.../close 200 11:59:45Z |
| 6 Close staff job | PASS | admin Close selected: POST .../8b8113cc.../close 200 12:00:10Z |
| 6 After close | PASS (pages/API) | both job pages 410; /api/jobs?site=uk has neither (12:00:35Z); search page: see below |
| 6 Reject/disable | NOT DONE | Reject of the duplicate pending row was blocked by this session's permission classifier. Admin offers no disable for an approved company (/admin/accounts: Find, Open recovery, Add colleague, Approve/Reject only). |
| 6 Search after close | PASS | browser /uk/jobs/?q=ZZ TEST at 12:02:50Z: 200, no ZZ TEST jobs listed (search_after_close.png); still listed at 12:01:28Z (cache s-maxage 300) |

Labels differing from brief: Pending companies is on /admin/accounts (link text "Pending companies (self-registered, awaiting approval)" on /admin/); its heading is "Pending companies". Credit box has no visible label (aria-label "Job credits"). Employer field is not prefilled in the employer console.

Left in prod: account debanjan@prodcraft.fyi (active, origin signup); employer uk:gj:a1414caa-5220-4028-b5b9-78269992a2f8 "ZZ Test – GreenJobs QA" approved, 0 credits (ledger: +1 adjust, -1 post); a second ZZ Test employer row still PENDING in /admin/accounts (duplicate registration); 2 closed jobs (uk:gj:4e2cefe1-5968-44ee-8794-93014d94c66a, uk:gj:8b8113cc-58eb-433d-bd29-2c3a93ea37bd); audit rows.
