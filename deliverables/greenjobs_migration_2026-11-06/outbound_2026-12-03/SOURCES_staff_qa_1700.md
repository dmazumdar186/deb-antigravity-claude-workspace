# Sources: staff_qa_1700.txt (checked 2026-12-03 16:00-16:15 UTC; code at a774da13 = live release B5.1)
W = execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src (read via `git show a774da13:$W/...`). EV = deliverables/greenjobs_migration_2026-11-06/qa/evidence/switch_2026-12-03.

1. Sector sites open .co.uk list filtered to one sector -> curl -sI https://www.{conservation,ecology,environmental,renewableenergy,wind,solar,waste,water}jobsuk.com/ : all 301 to https://www.greenjobs.co.uk/uk/jobs/?sector=<one sector> (8/8, 16:1x UTC).
1. Shows when live on .co.uk and a sector matches; .ie-only jobs never appear -> EV/staff_questions_facts.md D1 (board.js:114,135; forwards target the UK board only, verified live above).
2. "Register your company" on account sign-in page -> curl https://www.greenjobs.ie/ie/account/ contains <a href="/ie/account/register-company">Register your company; /ie and /uk register-company both 200, <h1>Register your company.
2. Staff approve/reject under "Pending companies" on admin Accounts page and set job credits -> a774da13 $W/accounts/admin.js:264 (Pending companies section), :302 (credits input); $W/accounts/register.js header (approve {job_credits}, reject).
2. Cannot post until approved and has credits -> $W/routes/console.js:93-94 (no_job_credits, pending_approval messages); $W/accounts/core.js:338.
2. Staff cannot create a company login directly -> $W/accounts/admin.js:11-17 (adds a colleague to an existing recruiter account only); EV/staff_questions_facts.md D2(d).
3. Company pages are an out-of-date copy; Ofwat page lists a closed job -> curl https://www.greenjobs.co.uk/uk/employers/ofwat/ 200, links /jobs/11500164/; curl /uk/jobs/11500164/ -> 410.
4. Every "Featured employers" logo opens that company's jobs on GreenJobs -> curl home pages, section h-fea-emp, a.ad--fea hrefs: IE 6/6 ../ie/jobs/index.html?q=<employer>; UK 4/4 ../uk/jobs/index.html?q=<employer>.
4. Banner adverts still go off-site, e.g. Thomson on .co.uk -> uk home a.ad--ban data-ad=22676 href=https://www.thomsonec.com/ (also cv-writers.org.uk hidden rotation; IE banner -> facebook.com/GreenJobsIreland).
4. Click statistics for adverts not available -> EV/staff_questions_facts.md D4(a) (no click tracking; GA4 event list has no ad event); no ad-click route found.
4. Company account shows views and applicants per job -> $W/routes/employer.js:16, :107-116 (views per job, applicants per job).
5. Several places as text in Location; one Region per website used by search -> $W/routes/console.js:122 (single free-text Location, maxlength 120), :105,123-124 (one region select per site); board.js:6 (?loc=/?region= filter).
5. Several regions per job not available -> $W/facets.js validatePicks: region is a single value checked against regionChoices(site).
5. Imported jobs show locations as a plain list -> curl /api/jobs ie (106) and uk (84): 0 locations containing "||"; EV/live_checks_after_b51.txt (job 11519644 "Dublin, Louth, Cork, Limerick").
6. 70 IE / 19 UK deleted or expired jobs made live by import -> commit b15c78fc message ("DELETED and EXPIRED jobs went live (70 IE + 19 UK on production)"), strategies_import.py diff.
6. Taken down; .ie now 106 live, 90 old system + 16 new -> curl "https://www.greenjobs.ie/api/jobs?site=ie&limit=1000" at 16:00:37 UTC: 106 jobs, next=null; id prefixes strat=90, gj=16 (admin.js:118-119: gj = console posts, strat = imported). /api/stats live_jobs=106; EV/live_checks_after_b51.txt had 173 at 15:05Z.
6. Home page now shows 106 -> /js/live.js:8,20-22 replaces every [data-live=n_jobs] and the page title from /api/stats (live_jobs 106, salary.n_jobs 106). NOTE: raw HTML still has 168 until JS runs.
6. [CUT from email] Import-fix sentence: commit b15c78fc on branch claude/fervent-galileo-nmmm0j; not verified that the scheduled importer runs it.
7. No reference field on job form -> git show a774da13:$W/routes/console.js | grep -ciE 'job_?ref|attach' = 0; form fields console.js:116-145.
8. Up to 3 of 15 sectors -> $W/facets.js validatePicks (sectors.length > 3 -> error); console.js:125-127 (three sector selects); /api/stats ie: 15 sectors; max sectors per live job = 3.
8. No Conservation sector; conservation under "Ecology, nature recovery & biodiversity"; conservationjobsuk shows those -> /api/stats sector names (only match 'Ecology, nature recovery & biodiversity'); conservationjobsuk.com 301 -> ?sector=Ecology%2C%20nature%20recovery%20%26%20biodiversity; EV/staff_questions_facts.md R2 (taxonomy.json:111 keyword).
9. Toolbar buttons B, I, bulleted, numbered, Link; Ctrl+B/I; link schemes -> $W/routes/console.js:24-25 (DESC_TOOLS), :136, :138 (hint text), :69 (link validation). EV/live_checks_after_b51.txt (Playwright toolbar check).
10. Attachments not available; link workaround -> console.js grep = 0; EV/staff_questions_facts.md R4 (no column/route/field; links allowed by sanitiser).
11. Edit then Save -> $W/routes/console.js:210 (Edit, Copy buttons), :145 (Save).
11. Both-site post updated on both except Region/Location -> $W/routes/admin.js:52-55 (twin edit: own region, location); :118-119 (only console posts twinned).
11. Imported jobs separate per site -> $W/routes/admin.js:119 ("imported ids ('strat') are per-site numbers").
11. Closed job reopened with new closing date -> $W/routes/console.js:225 ("set a new one and Save to reopen"), :285.
11. Copy for a similar job -> $W/routes/console.js:4, :287-292.
12. Most jobs give no salary figure; 5 IE jobs give a range; summary counts none -> /api/jobs ie: 76 sal_text, 5 with digits (e.g. "€48,000–€65,000"); uk 0 with digits; /api/stats ie and uk salary.n_disc = 0.
12/13/14/15. Not fixed / not changed on live site -> curl ie home: B Corp logo is <span class="hdr__bcorp"> and <img class="hero__bcorp"> with no <a> (lines 31, 66); h-why text unchanged (line 104); ads--top aside at line 50, h-latest at line 75. No commit for these changes found in git log --all today (so the email does NOT say "being prepared").

## Cut (could not verify)
- "Being prepared / next update" for Keith's four items and for salary (no commit or branch found).
- 66 deleted + 4 expired split (only the 70 total is in a source).
- "The import fix cannot recur" (fix not verified as deployed to the scheduled import).

## Questions and addresses (added in the fix pass; read from the connected inbox 3 Dec 16:0x UTC)
1. Gmail thread 1a237af6e268d1c0 ("GreenJobs: Thursday's switch, email sending, and one request on backups"): Diana Lupu <accounts@gaiatalent.com> 14:33Z "Why GJ.ie have 168 live jobs? In the morning it was under 90?"; 12:59Z "can we still choose multiple locations?"; rashieda.ely@greenjobs.ie 12:15Z (signature "Email: rashieda.ely@greenjobs.ie"): job reference numbers, sectors 3 / conservation, bullet points+bold/italics+links, attach documents, edit jobs after posting; Keith Molony <keith@gaiatalent.com> 15:38Z "Why does it say zero for salary insights on all jobs? ... can be have the BCorp logo actually connect to the BCorp site on opening page".
2. Gmail thread 1a23c92db644daff ("Small changes"), Keith Molony <keith@gaiatalent.com> 15:42Z: change the "Why GreenJobs" text.
3. Keith Molony 16:57 (UK time) email to the team, pasted into the session by the operator: move the advertisers' ticker above the "Latest Roles" heading.
4. Diana's earlier questions (sector-site criteria, create new clients, company page gone, featured logos stay on GreenJobs): qa/evidence/switch_2026-12-03/staff_questions_facts.md and staff_questions_audit.md (from the same thread).
5. "We are making all three changes" / "We are correcting the summary" (round-2 fix pass, 16:2x UTC): the work is under way on release branch greenjobs/commit-b53 (worktree .tmp/gj_b53, created 3 Dec from the live release a774da13; brief covers salary summary, B Corp link, "Why GreenJobs" text, ticker above "Latest roles"). Not live; no date given.
6. Panel fix pass (16:4x UTC): "No candidate applied to any of those 89 jobs after this morning's switch": D1 production, applications with job_id in the 89 closed ids (audit_log request_id fix-close-nonlive-strategies-2026-12-03, 89 rows) and coalesce(submitted_at,created_at) >= 2026-12-03T10:10:00Z = 0; control: all applications since 10:10Z = 4; all-time applications on those 89 ids = 209 (old-site history). "168" in title and spans of greenjobs.ie/ie/ raw HTML and "92" on greenjobs.co.uk vs API 84: panel live curl 16:3x UTC. "a mistake in our import": strategies_import.py:950-951 at a774da13 (diagnosis scratchpad ie_live_count.md). Region filter uses one region per board: console.js at a774da13 (SOURCES line for answer 5).
