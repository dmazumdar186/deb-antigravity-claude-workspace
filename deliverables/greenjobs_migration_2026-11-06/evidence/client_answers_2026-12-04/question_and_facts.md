# Rashieda Ely email, 4 Dec 2026 12:36 (to Deb, cc Keith, Diana)
"I have a new client that I need to load onto GreenJobs and advertise their role – with new clients we create their accounts, upload logos, ect – again we try to make it as stress free and seamless as possible for them. Would I go onto this link? www.greenjobs.co.uk/uk/account/ How do I register a client account?"

# Verified facts (read-only check of production code b54 + live test 4 Dec 11:51-12:02Z)
1. /uk/account/ is the candidate area ("Sign in to your account", "Create my account"); it links "Register your company" under "Hiring?".
2. Employer registration: /uk/account/register-company and /ie/account/register-company (both 200). Fields: "Company name", "Contact name", "Work email address", "Phone", "Website (optional)", "Advertise on" (greenjobs.co.uk / greenjobs.ie / Both boards), "I have read the privacy notice", button "Register my company".
3. Confirmation email "Confirm your GreenJobs company registration" arrives within seconds; link works once, for 15 minutes; page button "Finish registering".
4. On finish, staff notification email goes to REGISTRATION_NOTIFY_EMAIL = diana@greenjobs.ie, rashieda.ely@greenjobs.ie, debanjan@prodcraft.fyi.
5. Staff approve at /admin/ (accounts page, heading "Pending companies"): enter job credits, press "Approve"; approval email reaches the client in ~1 s. New company starts with 0 credits.
6. Employer signs in at /uk/account/ "Email me a sign-in link", posts a job; it uses 1 credit, goes live and is searchable.
7. Staff can post a job themselves from /admin/ "Post a job" with a free-text Employer field; this creates no client login.
8. Nobody can upload a logo on the live site today; new companies show a letter tile. We add logos ourselves (done for 5 employers on staging today).
9. During our live test, two notifications "ZZ Test – GreenJobs QA" were sent to Diana and Rashieda (11:51:58Z and 11:53:40Z). It is test data.
