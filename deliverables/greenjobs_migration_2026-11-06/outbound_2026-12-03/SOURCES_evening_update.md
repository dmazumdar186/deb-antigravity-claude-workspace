# Sources: evening update, 3 Dec 2026 (reply on "Re: GreenJobs: answers to today's questions")
Envelope: reply on Gmail thread 1a23cbd77fe7fbff. Subject "Re: GreenJobs: answers to today's questions".
To: accounts@gaiatalent.com (Diana Lupu), keith@gaiatalent.com (Keith Molony), rashieda.ely@greenjobs.ie (Rashieda). Cc: none.
Addresses from get_thread headers: 1a23cbd77fe7fbff (Diana 16:29 UTC, Keith 16:47 UTC; both cc rashieda@greenjobs.ie), 1a23cc5c28287731 "No Logo" (cc rashieda.ely@greenjobs.ie), 1a23caca108027c1 "Filter on jobs name for employers". rashieda@ is not a mailbox (commit 0f8926ae): the reply must not keep rashieda@ in Cc.
Draft sha12 bef4773ebfaf. All reads made 3 Dec ~17:20-17:30 UTC.

## 1. Salary correction
Our 4:13 PM email answer 12 (quoted in Diana's 16:29 reply): "Only 5 of the 106 live greenjobs.ie jobs give a salary figure, and the salary summary wrongly counts none of those 5."
Cause: commit 713ab4a9 "Strategies salaries in minor units (stats 0% disclosed, "€5000k"/"€0" labels)": old-system salaries stored in minor units, i.e. 100 times too large.
/api/stats: greenjobs.ie live_jobs 106, salary n_disc 41, disc_pct 39, median €70k; greenjobs.co.uk live_jobs 82, n_disc 38, disc_pct 46, median £49k.
Job pages sampled: /ie/jobs/11519522/ Senior Energy Engineer €50k–75k (advert €50,000–€75,000); /uk/jobs/11519571/ £38.9k–42.9k (advert £38,910–£42,878); /uk/jobs/11519376/ £45k–55k.

## 2. 168 jobs
Home page <title>: "GreenJobs IE — 106 live green roles across Ireland"; "GreenJobs UK — 82 live green roles across the UK". D1 live count (status live, closing in future): ie 106, uk 82.

## 3. Title filter (production branch greenjobs/commit-b54 at 67a8d435; feature commit 2c266205)
routes/console.js 149-152: section "Jobs" under "Post a job": "Search job titles" box, Status select (All, Live, Draft, Closed), "Select every open job shown", "Close selected" (confirm: "They leave the public board. You can reopen each one later."). Server-side search over every page (admin.js titleQuery/TITLE_MATCH).
routes/employer.js 322-329: company accounts get the same console page with Views and Applications columns; 141-160: own jobs on the site, all statuses unless filtered, ?q= and ?status=.

## 4. Gaia Talent counts (prod D1 80afd052..., read-only REST /query)
Employer "Gaia Talent": one record per site. Live: ie 86 (77 distinct titles; 16 posted on the new system 3 Dec, 70 from the old system), uk 41 (30 distinct; 14 new, 27 old). Closed: ie 3,005, uk 3,715.

## 5. RSSB logo
Before (D1 snapshot 16:54 UTC): job Emissions Analyst under console-created employer "Rail Safety and Standards Board". Now: under "Rail Safety and Standards Board (RSSB)" (13 jobs); console record has 0 jobs.
greenjobs.co.uk /api/jobs?view=board id gj-d3de8c87-5470-4a02-a0dd-1aba0e3e5b3e: logo Logo_80977.jpg; job page img /assets/logos/Logo_80977.jpg returns 200 image/jpeg. No logo upload exists in the routes today (git grep). Next update (operator brief): pick existing company, upload logo.

## 6. Views and clicks
employer.js 107-118 jobCounts: views = imported baseline + counted since the switch; applications. D1 tables job_counters, applications; no table records clicks on external application links. Click counts + per-client report with download: operator brief (next update, no date).

## 7-8. Keith's answers (his 16:47 UTC message, verbatim in thread)
A clarify with Rashieda; B more key words; C just GJ site; D yes; E yes; F yes; G staff create company page and post a job, plus self-post with a direct payment link; H just the ones requested in the job. A and G wording per operator brief (pages rebuilt, nothing taken down; one question on Gaia's payment account).

## Open data point (not in the email)
greenjobs.ie job 11509962 "Technical Director - Mine Waste" (Gaia Talent, old system) has sal_min 80, sal_max 100000; the page shows "€80–100k" and the stats count 41 of 42 salaried jobs, so it is outside the summary.

## Gate
fact_register: contradictions 0, format 0 (must-check F12 logos: consistent, upload is next update; F14 sign-in: untouched).
ground round 1: 35/35 grounded, 0 weak; round 2 (diff): 0 ungrounded, 0 weak.
