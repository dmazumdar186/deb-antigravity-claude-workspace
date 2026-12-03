# GreenJobs staff questions: facts (2026-12-03)

Code read at B4 = 07ec63d6 (live), B5 = 09728b99 (staged). `W` = execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src, `BS` = execution/gtm_client_workflows/greenjobs_redesign/build_site.py. `greenjobs/commit-b5` has no commits past 09728b99 yet. Live checks are GETs made on 3 Dec.

## D1. How jobs reach the sector websites
- (a) There are 2 boards plus 8 sector domains. A job appears on greenjobs.ie or greenjobs.co.uk according to the "Post to" ticks in the console (console.js:33-35). A cross-post creates `ie:gj:<u>` and `uk:gj:<u>` (admin.js:118-126). The sector domains are not separate sites. Each one 301s to the LIVE UK board filtered by one sector (ops/common.py:44-53 and 119-124 at 4487f2d9). Verified live for all 8: conservationjobsuk and ecologyjobsuk go to "Ecology, nature recovery & biodiversity", environmentaljobsuk to "Environmental science & consulting", renewableenergyjobsuk to "Renewable energy & storage", windjobsuk to Wind, solarjobsuk to Solar, wastejobsuk to "Waste & circular economy" and waterjobsuk to "Water & flood". The rule: the job is on greenjobs.co.uk, it is live (status live and not past its closing date, board.js:114), and ANY of its 1-3 sectors matches (board.js:135).
- Consequences: IE-only jobs never show on a sector site. "Environmental science & consulting" is also the classifier's default sector (taxonomy.json `default_sector`), so environmentaljobsuk is the catch-all.
- (b) B5: no change.
- (c) Old site: "network-site display" was a paid add-on (DATA_INVENTORY:55). The old selection rule is not in our evidence.
- (d) No gap in function. The rule above is the answer.

## D2. Creating new clients
- (a) B4: typing a new employer name in the console creates a bare employer row: name only, with no login, logo or website (admin.js:188-192). Staff cannot create a company login. /admin/accounts only adds a colleague to an EXISTING (imported) recruiter account (accounts/admin.js:11-17 and 257). Employer self-posting is ON in production (wrangler.toml:641; live /employer/ answers 401), but only for imported Strategies recruiter logins.
- (b) B5 adds /{site}/account/register-company. The company verifies by email; this creates an employer row per board, a login and `pending=1, job_credits=0`. Staff then approve or reject under "Pending companies" in /admin/accounts with an optional job_credits value, and approval mails the company (accounts/register.js:1-30). Approval mails go to Diana, Rashieda and ops (09728b99). Not live: /ie/account/register-company returns 404 today.
- (c) Old site: companies self-registered, and Strategies admin approved "Pending" ones (DATA_INVENTORY:55-56).
- (d) GAP in B4: yes, closed by B5. One gap remains: staff cannot create a company and its login themselves (for example when a client phones in). There is also a risk to check: B5 always makes a new `{site}:gj:` employer row, so a re-registering imported client may end up duplicated.
- (e) Fix: a staff "Create company" form in /admin/accounts that reuses register.js's employer path pre-approved and sends the sign-in link. Size M.

## D3. Company page
- (a) Pages exist: `/{ed}/employers/<slug>/` (BS:3693-3701, static). They show the name and the employer's roles, plus profile text only when `employer_profiles` has it. Live examples: /uk/employers/ofwat/ and /ie/employers/mattinson-partnership/ return 200. The pages are a BUILD SNAPSHOT (served without the `x-gj-render: worker` header): the Ofwat page lists job 11500164, which now returns 410. /ie/employers/eirgrid/ returns 404. Profile text was never exported (DATA_INVENTORY E15: "Profile text lost / NEED"). No job page links to the employer page; job pages link only to /uk/employers/index.html. The Worker has a live version of the page (board.js:246-266), but production does not route to it. Old URLs: /browse-jobs/<slug>/ 301s to a board SEARCH (/ie/jobs/?q=Mattinson+Partnership), not to the employer page. Without the trailing slash or in another case it returns 404 (/browse-jobs/eirgrid, /browse-jobs/Ofwat), even though ops/redirects.py:447 intends a 301.
- (b) B5: no change.
- (c) Old site: a company profile per employer (logo, profile text, live jobs) at /browse-jobs/<employer> (DATA_INVENTORY:50 and 55; brand_live.json href_live).
- (d) GAP: yes.
- (e) Fix: route `/{ed}/employers/<slug>/` to the Worker's employerRoute so it is live, link the employer name on job pages and featured tiles to it, and point the /browse-jobs/<slug> redirects at it (all case and slash forms). Size M. Profile text has to come from Strategies or be typed in again; a staff field for it is another M.

## D4. Featured logos leave the site; stats
- (a) The "Featured employers" tiles come from BS:1657-1697. The href is `banner_href` (BS:1609-1618): the board search for the employer only while it has live roles, otherwise the advertiser's own website ("away"). Live IE home today: Power NI goes to powerni.co.uk, and Meath, EirGrid and Veolia also go to external sites. Gaia Talent goes to the search. There is no click tracking. GA4 (G-ZQPJGM484J) loads only after cookie consent and records only these events: job_view, apply_click, apply_submit, search, save_role, alert_signup, newsletter_signup, post_job_click, request_rates and send_details (main.js:176-202, analytics.js:12). Nothing is recorded for an ad. For employers, the employer console shows views and searches per job (employer.js:115-147; Worker-counted, humans only, board.js:162-172) and applicant counts per job (applications.js:130-147). Staff have no stats page per employer.
- (b) B5: no change.
- (c) Old site: every one of those tiles pointed ON-site to /browse-jobs/<employer> (brand_live.json href_live: power-ni, eirgrid, meath-county-council, veolia and others). Strategies counted banner clicks through adredirect.asp?b= (DATA_INVENTORY E23).
- (d) GAP: yes.
- (e) Fix: send a tile to the employer page (D3), or to the employer search, and never off-site. Size S. Add a server-side `/go/ad/<id>` counter, or a GA4 `ad_click` event (add `ad_id` to ALLOW), plus a per-advertiser stats view for staff. Size M.

## R1. Job reference numbers
- (a) The console has no job reference field (console.js:36-60), and `jobs` has no column for it. Imported jobs keep `JobRef` in `job_strategies_meta.job_ref` (migration 0009:30). It is shown only in the employer applicants pages (applications.js:143-164). The public page says "reference <our id>" (pages.js:151); on live job 11519571 that is "reference 11519571". The reference is not in application emails (apply.js has no job_ref).
- (b) B5: no change.
- (c) Old site: every job carried a client reference, shown on the job page (98/98 UK and 88/88 IE in the Sept corpus, e.g. "1709J"). Employers could filter by it (DATA_INVENTORY E07).
- (d) GAP: yes.
- (e) Fix: a nullable `job_ref` on jobs (migration), back-filled from meta for imported jobs, entered in the console and employer form, shown on the job page and in the application email subject. Size M.

## R2. Sectors
- (a) The 15 sectors are: Wind energy; Solar energy; Renewable energy & storage; Water & flood; Waste & circular economy; Ecology, nature recovery & biodiversity; Environmental engineering; Sustainable infrastructure & transport; Health, safety & environment; Climate & carbon; Environmental science & consulting; Sustainability & ESG; Built environment & energy efficiency; Energy networks & utilities; Policy, planning & advisory (taxonomy.json). The cap of 1-3 is enforced (facets.js:32). "conservation" is a keyword of Ecology (taxonomy.json:111), and conservationjobsuk.com forwards to Ecology. Imported jobs were re-classified by keyword (`assign_sectors`, up to 3, title-weighted; default "Environmental science & consulting"). The old labels were not carried 1:1.
- (b) B5: no change.
- (c) Old site: free "categories", up to 16 per job (Sept corpus: 1-16, many with 7-10).
- (d) GAP: a policy choice rather than a defect.
- (e) Raising the cap to 5: facets.js check, 2 more selects and the classifier limit. Size S. Renaming Ecology to "Ecology, conservation & biodiversity" touches the frozen taxonomy, the sector forwards and the landings. Size M.

## R3. Description formatting
- (a) The console has a plain textarea and no editor (console.js:56). Plain text renders as escaped paragraphs and line breaks (validate.js:140-148), so "- item" stays text. Hidden behaviour: if the text contains HTML tags, it goes through the allow-list sanitiser instead (sanitise.js:220-226). The allow-list is p, br, ul, ol, li, b, strong, i, em, u, h1-h6, a (absolute http(s)/mailto/tel only), div, span, table parts, blockquote, hr, sup and sub (sanitise.js:9-10). So typed `<ul><li>`, `<strong>`, `<em>` and `<a href>` work today. Imported descriptions keep their HTML through the same allow-list; the corpus is mostly li, strong, p and br, with 13 `<a>`. Editing an imported job shows raw HTML in the textarea.
- (b) B5: no change.
- (c) Old site: a formatted editor, judging by the HTML corpus.
- (d) GAP: yes, for usability.
- (e) Fix: a small toolbar (Bold, Italic, Bullets, Link) that wraps the selection in allow-listed tags. Same-origin JS, CSP-safe. Size S-M.

## R4. Attachments
- (a) No job attachment feature: there is no column, route or console field. `application_files` covers candidate CV and cover-letter files only (schema.sql:468-473). Workaround: link to a document hosted elsewhere through an `<a href>` in the description.
- (b) B5: no change.
- (c) Old site: there is no evidence of job attachments. The Strategies job report has no file column (IMPORT_MAPPING:149, which lists only JobLogo). There are 0 attachment links in 186 old job pages; one advert names a PDF in its text (job 11499841).
- (d) GAP versus the old site: not shown. It is a new request.
- (e) Fix: staff upload to R2 (PDF/DOCX, size cap), listed as links on the job page. Size M-L.

## R5. Editing after posting
- (a) Console: Edit loads any job, and every create field is editable (admin.js:42-50 and 64). Featured can be changed by staff only (employers cannot, admin.js:263-279). A version lock catches clashes ("Someone else edited..."). Closed jobs can be reopened. After saving, the console says "on the public board within 5 minutes". A console cross-post (`gj` ids) updates its twin on the other board in the same batch, for title, employer, description, summary, sectors, type, workplace, salary, closing, apply settings and status; region and location stay per board (admin.js:52-55, 118-126, 303-316). Close also closes the twin (closeJob). IMPORTED jobs (`strat` ids) are separate per board: editing the IE copy does NOT change the UK copy, and each board's /admin console lists only its own jobs. An edit marks an imported job `source='console'`, so a re-import never overwrites it (admin.js:38-41).
- (b) B5: no change.
- (c) Old site: Job Manager could edit, copy, renew and archive (DATA_INVENTORY:46).
- (d) GAP: small, for imported cross-posted jobs only.
- (e) Fix: link imported IE/UK pairs (same title + employer + closing) as twins, or show an "also on the other board" hint. Size M.
