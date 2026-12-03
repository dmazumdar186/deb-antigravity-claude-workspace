"""Privacy policy text for the new GreenJobs boards (B5.2, 3 Dec 2026): replaces the captured Strategies-era page.

description: The /{ed}/privacy/ page used to be the old live text (ops/cms_pages.json, captured 22 Nov), which describes
  the retired Strategies site. This module holds the replacement, written so that every sentence is true of the
  platform that is live today. Each block carries `src`: the evidence (path:line) it was written from, so the text
  stays traceable; `sources_markdown()` prints the sentence -> evidence map. The old page's headings are kept where
  they are still true. cms_pages.bodies() uses blocks(ed) for the privacy slug; a re-capture of the old pages never
  overwrites it. Paths in `src`: E/ = execution/gtm_client_workflows/greenjobs_redesign/, W/ = E/platform_worker/,
  S/ = W/src/, D/ = deliverables/greenjobs_redesign_2026-09-22/src/, M/ = deliverables/greenjobs_migration_2026-11-06/,
  DPA = M/outbound_2026-11-25/DPA_GREENJOBS_PRODCRAFT_FINAL.md (wording = the signed "GreenJobs - Data Processing
  Agreement.pdf" in the same folder), OLD#n = block n of the captured old privacy page (ops/cms_pages.json
  {ed}.privacy.blocks[n]).
inputs: none (library); `python3 ops/privacy_notice.py sources` prints the evidence map, `text` the plain page text
outputs: blocks for src/templates/cms.html via cms_pages.bodies()
"""

from __future__ import annotations

import sys

UPDATED = "3 December 2026"
SOURCE_LABEL = "ops/privacy_notice.py (new platform, B5.2)"

# OPERATOR DECISIONS (B5.2, decided 3 Dec 2026): each is a one-line change here.
# CV_SEARCH_IMPORTED: "off" = the page does not describe employer CV search of imported members (ship only with that
#   search switched off in the worker); "legitimate_interests" = the "Employer CV search" section is shown and the
#   legitimate-interests basis names it.
# Decided 3 Dec 2026 (operator: "there is definitely a legal basis" for employer CV search of imported members).
CV_SEARCH_IMPORTED = "legitimate_interests"
# BACKUP_RETENTION_DAYS: None = backup copies named without a period; an int N = "... for up to N days".
# Decided 3 Dec 2026 (operator: "the database backups we need to keep for 45 days"); enforced by R2 lifecycle rule
#   d1-backups-expire-45d on greenjobs-backups, prefix d1/ (backup_lifecycle_45d.txt).
BACKUP_RETENTION_DAYS: int | None = 45

CV_SEARCH_VARIANTS = ("off", "legitimate_interests")

EDITION = {
    "ie": {
        "gdpr": "gdpr@greenjobs.ie",
        "help": "gdpr@greenjobs.ie",
        "complaint": "You also have the right to complain to the supervisory authority in Ireland, the Data Protection Commission.",
    },
    "uk": {
        "gdpr": "gdpr@greenjobs.co.uk",
        "help": "info@greenjobs.co.uk",
        "complaint": "You also have the right to complain to the UK supervisory authority, the Information Commissioner's Office (ICO), or to the Data Protection Commission in Ireland.",
    },
}
_GDPR_SRC = "M/outbound_2026-11-26/SOURCES_DIANA_STEP1_2026-11-25.md:22 (gdpr@greenjobs.ie and gdpr@greenjobs.co.uk exist)"
_HELP_SRC = (
    "role addresses only, no personal mailbox (B5.2 fix): ie = the GDPR role address, "
    + _GDPR_SRC
    + "; uk = info@greenjobs.co.uk as S/accounts/core.js:28 (SIGNIN_HELP.uk)"
)
_OFFICE = (
    "Gaia Talent Ltd, Quin Road Business Park, Ennis, County Clare, V95 VW74, Ireland"
)

_CV = "cv"  # block shown only when CV_SEARCH_IMPORTED == "legitimate_interests"

# (type, text, evidence[, condition]). {gdpr} / {help} / {complaint} are filled per edition; [[...]] tokens per decision
# by build_blocks().
_RAW: list[tuple[str, ...]] = [
    (
        "p",
        f"Last updated: {UPDATED}",
        "operator brief B5.2 (publication date of this version); DPA:16 (switch-over 3 December 2026)",
    ),
    (
        "p",
        "This privacy policy explains how GreenJobs collects, uses and protects personal data on the GreenJobs job boards, www.greenjobs.ie and www.greenjobs.co.uk.",
        "DPA:5, DPA:14, DPA:143 (controller and its boards greenjobs.ie, greenjobs.co.uk)",
    ),
    (
        "p",
        'In this policy "GreenJobs", "we", "us" and "our" mean Gaia Talent Ltd, trading as GreenJobs, a company incorporated in Ireland (company number 615983) with its registered office at Quin Road Business Park, Ennis, County Clare, V95 VW74, Ireland.',
        "DPA:5; signed PDF M/outbound_2026-11-25/GreenJobs - Data Processing Agreement.pdf p.1 (same wording)",
    ),
    (
        "p",
        "GreenJobs is the controller of the personal data described in this policy.",
        'DPA:5 ("the Controller"), DPA:143',
    ),
    (
        "p",
        "Personal data of greenjobs.ie members is covered by the EU General Data Protection Regulation (GDPR), and personal data of greenjobs.co.uk members by the UK GDPR.",
        "DPA:8",
    ),
    (
        "p",
        "You can search and read job adverts without creating an account or telling us who you are.",
        "S/routes/board.js:1-9 (public job list and job pages, no sign-in); OLD#6",
    ),
    ("h2", "The services we provide", "OLD#38 (heading kept, sentence case)"),
    ("h3", "Your account and signing in", "S/accounts/routes.js:1-15"),
    (
        "p",
        "You can create an account with your name and email address, and we email you a link to finish creating it.",
        "S/accounts/register.js:3, :116-119 (form: name, email), :128",
    ),
    (
        "p",
        "You must give your name and email address to create an account or send an application; without them we cannot provide that service.",
        "GDPR / UK GDPR Art. 13(2)(e); S/accounts/register.js:118-119 (name, email required); S/validate.js:288, :291 (application: name and email required)",
    ),
    (
        "p",
        "You sign in with a link that we email to you; each link works once and expires after 15 minutes.",
        'S/accounts/core.js:3-7, :19 (TOKEN_TTL_MIN 15, single use); W/wrangler.toml:669 (PASSWORD_SIGNIN_ENABLED "0" in production)',
    ),
    (
        "p",
        "While you are signed in, a cookie keeps you signed in for up to 30 days; signing out ends the session and removes the cookie.",
        "S/accounts/core.js:9-10, :20 (SESSION_DAYS 30), :160 (session deleted); S/accounts/routes.js:445 (cookie cleared)",
    ),
    (
        "p",
        "If you need help signing in, email {help}.",
        _HELP_SRC + "; S/accounts/routes.js:185",
    ),
    (
        "p",
        "If you registered on the old GreenJobs website, your account, profile details and past applications have been moved to this website, and you can sign in with the email address you used there.",
        "DPA:14, DPA:25-26 (download from the old site, import into the new boards); S/accounts/register.js:132; S/accounts/profile.js:1-3; S/routes/applications.js:15-16 (imported and new applications)",
    ),
    (
        "p",
        "CVs from the old website are moved as the previous supplier delivers them; if yours has not arrived, your account page tells you and you can upload it again.",
        "DPA:25 (CV files received from Strategies); S/accounts/routes.js:47-50 (CV_AWAITING_TEXT)",
    ),
    ("h3", "Your profile and saved jobs", "S/accounts/routes.js:3"),
    (
        "p",
        "In your account you can add and change profile details such as your contact details and home address, salary, current role and experience, education, certifications, what you are looking for and your right to work.",
        "S/accounts/profile_fields.json:13 (groups); S/accounts/profile.js:1-3",
    ),
    ("p", "You can also save up to 200 jobs.", "S/accounts/routes.js:499"),
    ("h3", "CV storage", "OLD#50 (heading shortened, sentence case)"),
    (
        "p",
        "When you upload a CV to your account (PDF or Word, up to 5 MB), we store it in GreenJobs' own file storage at Cloudflare (Cloudflare R2).",
        'S/accounts/routes.js:410, :547-575; W/wrangler.toml:631 (MAX_CV_BYTES 5 MB), :665 (ACCOUNT_CV_STORE "r2"), :692-694 (R2 bucket greenjobs-cvs); S/accounts/core.js:182-195; DPA:68',
    ),
    (
        "p",
        "We keep your current CV and the one before it; older versions are deleted when you upload a new one.",
        "W/wrangler.toml:667 (ACCOUNT_CV_KEEP_VERSIONS 2); S/accounts/routes.js:580-585",
    ),
    (
        "p",
        "You can download or delete your stored CV from your account at any time.",
        "S/accounts/routes.js:13-14, :411, :599-605, :624-630",
    ),
    ("h3", "Employer CV search", "S/accounts/entitlements.js:5-10", _CV),
    (
        "p",
        "Employers whose GreenJobs account includes CV search access, and GreenJobs staff, can search members who registered on the old GreenJobs website and have a CV stored in their account on this website.",
        "S/accounts/entitlements.js:9-10, :17-20, :171-178, :188-194 (cv_access and expiry; staff); E/accounts_import.py:1332 (account_sources written by the import only)",
        _CV,
    ),
    (
        "p",
        "Search results show your first name, the initial of your last name, your headline or desired job title, your location, your preferred sector and when your CV was last updated, and the employer can open your current CV.",
        "S/accounts/entitlements.js:205-211 (result fields), :217-233 (CV view)",
        _CV,
    ),
    (
        "p",
        "We record each time an employer opens a CV.",
        "S/accounts/entitlements.js:235 (audit row cv.view)",
        _CV,
    ),
    (
        "p",
        'You are left out of CV search if you tick "Hide my profile and CV from employer CV search" in your account settings, or if your profile on the old website was marked as not active.',
        "S/accounts/profile_fields.json:700 (editable); S/accounts/entitlements.js:180-186 (cvVisible)",
        _CV,
    ),
    (
        "p",
        "Accounts created on this website are not included in CV search.",
        "S/accounts/entitlements.js:177 (requires an imported account_sources row); S/accounts/register.js:302-321 (self-registration writes no account_sources row); E/accounts_import.py:1332",
        _CV,
    ),
    ("h3", "Candidate application", "OLD#39 (heading kept, sentence case)"),
    (
        "p",
        "When you apply for a job, you tick a box to send your application to the advertiser, and we save your application in our database: your name, email address, phone number if you give one, your cover note, the job and the address it was sent to.",
        'S/render/pages.js:133 ("Send my application to the advertiser of this job"); S/validate.js:302; S/routes/apply.js:24-26 (SQL_APP_INSERT columns)',
    ),
    (
        "p",
        "We email your application, with your CV if you include one, to the email address the employer gave for the job; if there is none, to the email address on the employer's company profile; otherwise to a GreenJobs inbox.",
        "S/routes/apply.js:61-75 (routeApplication); W/wrangler.toml:579-580 (APPLY_INBOX_*)",
    ),
    (
        "p",
        "A CV you attach on an application form is sent with that email and is not stored on this website.",
        'W/wrangler.toml:632 (CV_STORAGE "attach"); S/routes/apply.js:30-32, :166-168',
    ),
    (
        "p",
        "When you apply in one click from your account, the CV stored in your account is sent.",
        "S/accounts/routes.js:78, :657-664",
    ),
    (
        "p",
        "If the email cannot be sent at once, we try again for up to 48 hours; if an application form with an attached CV cannot be sent, we tell you straight away so you can send it again.",
        "S/index.js:322-326; S/opscheck.js:17 (RETRY_WINDOW_H 48); S/routes/apply.js:218-224",
    ),
    (
        "p",
        "Employers can see the applications made to their own jobs, including the applicant's name, email address, the date and any files we hold, in their GreenJobs employer account.",
        "S/routes/applications.js:5-13",
    ),
    (
        "p",
        "You can see your own applications, including those made on the old website, in your account.",
        "S/routes/applications.js:15-16",
    ),
    ("h3", "Employers and recruiters", 'OLD#45 ("Recruiter Profiles", retitled)'),
    (
        "p",
        "When a company registers, we collect the company name, the contact person's name, email address and phone number, the company website and the board or boards it wants to use.",
        "S/accounts/register.js:5-6",
    ),
    (
        "p",
        "GreenJobs staff approve each company registration before the company can post jobs.",
        "S/accounts/register.js:22-25, :28-31",
    ),
    (
        "p",
        "We hold the details of each employer account, such as contact details, credit balances and the jobs it has posted.",
        "DPA:34; S/accounts/entitlements.js:1-3",
    ),
    (
        "p",
        "Employer users sign in with an emailed link in the same way as members, and, where their old GreenJobs account asked for it, we email them a reminder shortly before one of their job adverts expires.",
        "S/accounts/core.js:3-5; S/listmail/expiry.js:1-6 (only employer_mail_prefs.expiry_reminder = 1, written from the old site's expiryEmail column), :22",
    ),
    ("h3", "Job alerts", "OLD#47 (heading kept, sentence case)"),
    (
        "p",
        "You can ask for a job alert for a search; we send one email asking you to confirm, and nothing else is sent unless you confirm.",
        "S/listmail/alerts.js:2-5, :130",
    ),
    (
        "p",
        "Once you confirm, we email you the new jobs that match your search once a day, and you can have up to 10 job alerts on each website.",
        "S/listmail/alerts.js:15-20",
    ),
    (
        "p",
        "Every job alert email has an unsubscribe link, which stops all your job alerts on that website at once.",
        "S/listmail/alerts.js:6; S/listmail/core.js:124, :136",
    ),
    (
        "p",
        "If you do not confirm, your request is deleted after 30 days.",
        "S/listmail/alerts.js:8, :307-311; S/listmail/core.js:25",
    ),
    (
        "p",
        "Job alerts moved from the old website are sent only where the old website recorded your consent.",
        "S/listmail/alerts.js:10-15; W/wrangler.toml:633 (comment: without consent held 'pending' and unmailed), :658 (ALERT_RECONFIRM_ENABLED \"0\")",
    ),
    ("h3", "Newsletter", "S/listmail/newsletter.js:1-2"),
    (
        "p",
        "We send the GreenJobs newsletter only to people who ask for it: by ticking the box when they create an account (it is not ticked unless you tick it), or by signing up and confirming the email we send.",
        "S/listmail/newsletter.js:1-5; S/accounts/register.js:3-4 (OFF by default), :19-21, :114, :120",
    ),
    (
        "p",
        "Every newsletter has an unsubscribe link; unsubscribing from the newsletter does not affect your job alerts.",
        "S/listmail/newsletter.js:2, :6; S/listmail/core.js:124",
    ),
    (
        "p",
        "Newsletter sign-ups that are not confirmed are deleted after 30 days.",
        "S/listmail/newsletter.js:94, :318; S/listmail/core.js:25",
    ),
    ("h3", "Quick job match", 'D/templates/_fit.html ("Quick job match")'),
    (
        "p",
        'The quick job match compares the text you paste with the live jobs inside your browser; we do not store that text. If you click "Copy shareable link", the text becomes part of that link\'s address.',
        "D/js/fit.js:1-7 (never persisted; fit.js makes no network request; the text goes into the link only when the visitor clicks \"Copy shareable link\"), :85, :100-104 (#fit= in the address)",
    ),
    ("h2", "Information we collect", "OLD#57 (heading kept, sentence case)"),
    (
        "p",
        "Depending on how you use the websites, we hold:",
        "DPA:32-40 (types of personal data)",
    ),
    (
        "li",
        "account and profile details: your name, email address and the profile details you add or that were moved from the old website;",
        "DPA:35; S/accounts/profile.js:1-3",
    ),
    ("li", "CVs you store in your account;", "DPA:36; S/accounts/routes.js:547"),
    (
        "li",
        "applications: the job, the date, your name, email address, phone number and cover note, and any files we hold;",
        "DPA:37; S/routes/apply.js:24-26",
    ),
    (
        "li",
        "job alert and newsletter subscriptions: your email address, your search, and your consent and unsubscribe status;",
        "DPA:38; S/accounts/register.js:316-319",
    ),
    (
        "li",
        "employer details: company name, contact name, email address, phone number, address, account and credit balances, and jobs posted;",
        "DPA:34",
    ),
    (
        "li",
        "technical data: sign-in and session records, and records of bounced emails and unsubscribes.",
        "DPA:39; S/mail_events.js:9-15",
    ),
    (
        "p",
        "We do not ask for sensitive information such as health, ethnicity, religious beliefs or political opinions, but you may choose to include it in your CV.",
        "DPA:36; OLD#61; registration and profile fields: S/accounts/register.js:116-119, S/accounts/profile_fields.json:13",
    ),
    ("h3", "Automatically logged information", "OLD#66 (heading kept, sentence case)"),
    (
        "p",
        "We use your IP address, as passed to us by our hosting provider Cloudflare, to limit how many requests one connection can make, which protects the websites from abuse.",
        "S/util.js:75-77 (CF-Connecting-IP); S/accounts/register.js:101-105; S/index.js:150; S/routes/apply.js:121",
    ),
    (
        "p",
        "These counters are deleted automatically within two days.",
        "S/rate_counter.js:8-10, :16 (alarm two windows out; window at most 1 day); S/ratelimit.js:39",
    ),
    (
        "p",
        "Our code does not write your email address, sign-in links or the contents of your CV to its logs.",
        "S/accounts/core.js:11; S/routes/apply.js:168 (claim limited to our own code: the hosting provider's request logs are not covered by this sentence)",
    ),
    ("p", "We do not sell your personal data.", "OLD#68; DPA:30"),
    ("h2", "Legal basis for processing personal data", "OLD#76 (heading kept, sentence case)"),
    ("p", "GreenJobs processes personal data on the following legal bases:", "OLD#77"),
    (
        "li",
        "Consent: for job alerts, the newsletter and analytics cookies. You can withdraw your consent at any time; every job alert and newsletter email has an unsubscribe link.",
        "OLD#78; S/listmail/core.js:124; D/js/analytics.js:1-5",
    ),
    (
        "li",
        "Contract: to provide the services you ask for, such as your account and sending your applications to employers.",
        "OLD#79",
    ),
    (
        "li",
        "Legitimate interests: to keep the websites and your data secure, for example by limiting requests from one connection[[LI_CV]].",
        "OLD#80, OLD#82; CV search clause: legal basis = operator decision 3 Dec 2026 (\"there is definitely a legal basis\"), CV_SEARCH_IMPORTED = \"legitimate_interests\" (S/accounts/entitlements.js:171-194)",
    ),
    ("li", "Legal obligation: where the law requires us to process data.", "OLD#84"),
    (
        "h2",
        "Disclosure: who do we share your personal information with?",
        "OLD#85 (heading kept, sentence case)",
    ),
    (
        "p",
        "We share your data with an employer when you apply for one of its jobs[[DISCLOSE_CV]].",
        "OLD#87; S/routes/apply.js:61-75; CV search clause shown: CV_SEARCH_IMPORTED = \"legitimate_interests\", operator decision 3 Dec 2026 (S/accounts/entitlements.js:171-178)",
    ),
    (
        "p",
        "We use these service providers to run the websites:",
        "DPA:104-113 (Schedule 1), DPA:6, DPA:53",
    ),
    (
        "li",
        "ProdCraft (Debanjan Mazumdar, trading as ProdCraft, in France), which builds and maintains the websites for us under a data processing agreement and works inside our own accounts;",
        "DPA:6, DPA:14-15, DPA:85",
    ),
    (
        "li",
        "Cloudflare, which hosts the websites, our database (Cloudflare D1) and our file storage (Cloudflare R2), and controls access to our staff console;",
        "DPA:110, DPA:68, DPA:73; W/wrangler.toml:687-694 (D1 and R2 bindings)",
    ),
    (
        "li",
        "Resend, which sends our emails: sign-in links, applications, job alerts and the newsletter;",
        'DPA:111; W/wrangler.toml:584 (MAIL_PROVIDER "resend"), :640 (LIST_MAIL_PROVIDER "resend")',
    ),
    (
        "li",
        "Google Analytics, only if you accept analytics cookies (see Cookies and tracking below).",
        "DPA:113; D/analytics.json:4-5; D/js/analytics.js:1-5; S/render/pages.js:43-55",
    ),
    (
        "p",
        "Our staff, and ProdCraft when maintaining the websites, can see member data in a staff console that only named people can open.",
        "DPA:73 (staff console behind Cloudflare Access limited to named staff emails); W/wrangler.toml:576 (STAFF_EMAILS)",
    ),
    (
        "p",
        "We may also have to share data where the law, a court order or a regulator requires it.",
        "OLD#89",
    ),
    ("h2", "Data storage and transfer", "OLD#91 (heading kept, sentence case)"),
    (
        "p",
        "Member data is held in GreenJobs' own Cloudflare account: the database in Cloudflare D1 and files, including CVs, in Cloudflare R2.",
        "DPA:15, DPA:68, DPA:127-130 (Schedule 3); W/wrangler.toml:687-694",
    ),
    ("p", "ProdCraft is in France, in the European Economic Area (EEA).", "DPA:85"),
    (
        "p",
        "Our service providers may process data outside the UK and the EEA under the safeguards in Chapter V of the GDPR and the UK GDPR; email {gdpr} for details of the safeguard each provider uses.",
        "DPA:86; GDPR / UK GDPR Chapter V (Art. 44-49), Art. 13(1)(f) (means to obtain a copy of the safeguards); " + _GDPR_SRC,
    ),
    ("h2", "Data security", "OLD#108 (heading kept, sentence case)"),
    (
        "p",
        "All pages are served over an encrypted connection (HTTPS).",
        "DPA:73 (encryption in transit, HTTPS/TLS)",
    ),
    (
        "p",
        "Sign-in links work once, expire after 15 minutes and are stored only in a scrambled (hashed) form.",
        "S/accounts/core.js:6-7, :19",
    ),
    (
        "p",
        "The staff console is protected by Cloudflare Access and open only to named people.",
        "DPA:73; S/auth.js:1-5; W/wrangler.toml:576",
    ),
    (
        "p",
        "While we work to protect your personal data, we cannot guarantee the security of information you send to us over the internet.",
        "OLD#112",
    ),
    ("h3", "Cookies and tracking", "OLD#113 (heading kept, sentence case)"),
    (
        "p",
        "When you sign in, we set one cookie that keeps you signed in; it lasts up to 30 days and is removed when you sign out.",
        "S/accounts/core.js:9-10, :20; S/accounts/routes.js:445",
    ),
    (
        "p",
        "Your browser also stores your cookie choice and settings such as your saved jobs and theme.",
        'D/js/popups.js:4; S/render/pages.js:52 ("your theme, saved roles, and this choice")',
    ),
    (
        "p",
        "Google Analytics is not loaded unless you accept analytics; it then counts which pages are visited and which jobs, sectors and regions are viewed, with Google signals and ad personalisation turned off.",
        "D/js/analytics.js:1-5, :12 (event keys job_id, sector, region), :23; S/render/pages.js:55",
    ),
    ("h2", "Links to third-party websites", "OLD#119 (heading kept, sentence case)"),
    (
        "p",
        "Some employers take applications on their own website, and job adverts may link to employers' websites; when you follow these links you leave our website and that website's own privacy policy applies.",
        "OLD#120; S/routes/apply.js:77-81 (isLinkMode: external apply)",
    ),
    ("h2", "Data retention", "OLD#122 (heading kept, sentence case)"),
    (
        "p",
        "Your account, profile, CV and saved jobs stay until you delete them, delete your account or ask us to delete them.",
        "S/accounts/routes.js:599-605, :681-713 (deletion paths; no automatic purge of these tables in W/src)",
    ),
    (
        "p",
        "Job alert and newsletter sign-ups that are not confirmed are deleted after 30 days.",
        "S/listmail/alerts.js:8; S/listmail/newsletter.js:318",
    ),
    (
        "p",
        "Details typed into a registration form are cleared once its link is used, or shortly after it expires.",
        "S/accounts/register.js:35-36, :70 (expired details cleared by the next registration, not at the moment of expiry)",
    ),
    (
        "p",
        "When you delete your account, we delete your profile, saved jobs, job alerts and stored CVs, and remove your name, email address and phone number from your account record.",
        "S/accounts/routes.js:412, :681-704",
    ),
    (
        "p",
        "Applications you have already sent stay with the employers you sent them to, and our record of them stays in our database unless you ask us to delete it.",
        "S/accounts/routes.js:412, :705 (application rows kept; candidate link removed)",
    ),
    (
        "p",
        "After you unsubscribe, or if an email to you bounces permanently, we keep a scrambled (hashed) form of your email address so that we do not send you those emails again.",
        "S/listmail/suppression.js:7; S/mail_events.js:9-15; S/accounts/routes.js:711",
    ),
    (
        "p",
        "Deleted data can remain in the database's recovery points for up to 30 days, and in backup copies of the database[[BACKUP]].",
        "S/uptime.js:7 (D1 Time Travel 30 days); E/ops/d1_backup.py:1-5 (daily backup to R2); DPA:73; 45 days = operator decision 3 Dec 2026, enforced by R2 lifecycle rule d1-backups-expire-45d (greenjobs-backups, prefix d1/, expire after 45 days; M/qa/evidence/switch_2026-12-03/backup_lifecycle_45d.txt)",
    ),
    ("h3", "Your rights as a data subject", "OLD#127 (heading kept)"),
    ("p", "You have the following rights:", "OLD#128; DPA:54"),
    (
        "li",
        "Right of access: to ask for a copy of the personal data we hold about you.",
        "OLD#129; DPA:54",
    ),
    (
        "li",
        "Right of rectification: to have inaccurate or incomplete data corrected.",
        "OLD#130; DPA:54",
    ),
    (
        "li",
        "Right to erasure: in certain circumstances, to have your data deleted.",
        "OLD#131; DPA:54",
    ),
    (
        "li",
        "Right to restriction of processing: where certain conditions apply, to restrict how we use your data.",
        "OLD#132; DPA:54",
    ),
    (
        "li",
        "Right of portability: to have your data transferred to another organisation.",
        "OLD#133; DPA:54",
    ),
    (
        "li",
        "Right to object: to object to certain types of processing, such as direct marketing.",
        "OLD#134; DPA:54",
    ),
    (
        "li",
        "Right not to be subject to decisions based solely on automated processing, including profiling.",
        "OLD#135",
    ),
    (
        "p",
        "You can do some of this yourself on your account page: change your profile, download or delete your CV, manage your job alerts and delete your account.",
        "S/accounts/routes.js:3, :13-14, :185, :408-413",
    ),
    ("p", "For anything else, email {gdpr}.", _GDPR_SRC),
    ("h3", "Contact information", "OLD#154 (heading kept, sentence case)"),
    (
        "p",
        "For any question about this policy or your personal data, email {gdpr} or write to GreenJobs, "
        + _OFFICE
        + ".",
        _GDPR_SRC + "; DPA:5",
    ),
    ("h3", "Complaints", "OLD#158 (heading kept)"),
    (
        "p",
        "If you have a complaint about how we handle your personal data, please contact us first at {gdpr}.",
        "OLD#159; " + _GDPR_SRC,
    ),
    (
        "p",
        "{complaint}",
        "ie: OLD#148, OLD#160-161 (Data Protection Commission); uk: UK GDPR Art. 13(2)(d), 14(2)(e), DPA 2018 s.115 (ICO), plus the DPC (controller established in Ireland)",
    ),
    ("h3", "Changes to this policy", "OLD#163"),
    (
        "p",
        "We may change this policy; the date at the top shows when it was last updated.",
        "OLD#163",
    ),
    (
        "p",
        "Please also read our Terms and conditions and Cookie policy.",
        "OLD#164; E/ops/cms_pages.py PAGES (terms, cookies)",
    ),
]


def build_blocks(
    cv_search: str = CV_SEARCH_IMPORTED, backup_days: int | None = BACKUP_RETENTION_DAYS
) -> list[tuple[str, str, str]]:
    """The page's (type, text, evidence) blocks for one choice of the two pending decisions."""
    if cv_search not in CV_SEARCH_VARIANTS:
        raise ValueError(f"CV_SEARCH_IMPORTED must be one of {CV_SEARCH_VARIANTS}, got {cv_search!r}")
    if backup_days is not None and (isinstance(backup_days, bool) or not isinstance(backup_days, int) or backup_days < 1):
        raise ValueError(f"BACKUP_RETENTION_DAYS must be None or a positive int, got {backup_days!r}")
    cv_on = cv_search == "legitimate_interests"
    tokens = {
        "[[LI_CV]]": (
            ", and, for members of the old website who have not hidden their profile, to let employers with CV search access find them"
            if cv_on
            else ""
        ),
        "[[DISCLOSE_CV]]": (
            ", or, if you were a member of the old website, through employer CV search as described above" if cv_on else ""
        ),
        "[[BACKUP]]": f" for up to {backup_days} days" if backup_days is not None else "",
    }
    out = []
    for t, text, src, *cond in _RAW:
        if cond and cond[0] == _CV and not cv_on:
            continue
        for k, v in tokens.items():
            text = text.replace(k, v)
        out.append((t, text, src))
    return out


BLOCKS: list[tuple[str, str, str]] = build_blocks()


def _fill(text: str, ed: str) -> str:
    return text.format(**EDITION[ed])


def blocks(ed: str) -> list[dict[str, str]]:
    """The page as cms_pages render blocks for one edition (ie | uk)."""
    if ed not in EDITION:
        raise ValueError(f"edition must be ie|uk, got {ed!r}")
    return [{"t": t, "text": _fill(text, ed)} for t, text, _src in BLOCKS]


def plain_text(ed: str) -> str:
    out = []
    for b in blocks(ed):
        prefix = {"h2": "## ", "h3": "### ", "li": "- "}.get(b["t"], "")
        out.append(prefix + b["text"])
    return "\n\n".join(out)


def sources_markdown() -> str:
    head = __doc__.split("description:")[1].split("inputs:")[0].strip()
    rows = [
        f"Variants: CV_SEARCH_IMPORTED = {CV_SEARCH_IMPORTED!r}, BACKUP_RETENTION_DAYS = {BACKUP_RETENTION_DAYS!r}.",
        "",
        "| # | Type | Text (IE edition; UK differs in the addresses and the complaint sentence) | Evidence |",
        "|---|---|---|---|",
    ]
    for i, (t, text, src) in enumerate(BLOCKS):
        cell = _fill(text, "ie").replace("|", "\\|")
        rows.append(f"| {i} | {t} | {cell} | {src.replace('|', '/')} |")
    return (
        "# Privacy page: sentence -> source map\n\n"
        + head
        + "\n\n"
        + "\n".join(rows)
        + "\n"
    )


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "text"
    if cmd == "sources":
        print(sources_markdown())
    else:
        for ed in EDITION:
            host = "www.greenjobs.ie" if ed == "ie" else "www.greenjobs.co.uk"
            print(f"# Privacy policy, {host}\n\n{plain_text(ed)}\n")
