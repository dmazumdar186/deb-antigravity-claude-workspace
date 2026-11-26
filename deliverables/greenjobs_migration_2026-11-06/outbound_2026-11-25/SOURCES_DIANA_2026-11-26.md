# Sources for EMAIL_DIANA_2026-11-26.txt (internal, never sent)

## Diana's emails, Thu 26 Nov 2026 (verbatim, signatures removed)

A. 09:38, "Re: Admin login" (cc Keith):
"Resend done -What will this Resend actually do? Can this be used as a newsletter? We are using a newsletter through Constant Contact - will Resend be the same, so we can cancel Constant Contact?
[image] Nothing yet [image][image] so, no reply yet
.com - no as I am aware   (answer to: does anyone use an email address ending in any of the eight sector domains, e.g. @windjobsuk.com)
[image] (Workers Paid) - I can not find this.... Please advise"
Context: she was asked on Wed 25 Nov to (1) open Resend, (2) answer the sector-domain email question, (3) do Workers Paid, turn on R2, and reissue the Cloudflare invitation with three roles: Workers Platform Admin, Cloudflare Access, Cloudflare R2 Admin; and to forward replies from Hosting Ireland (ticket 081720) and LetsHost (ticket 8022211).

B. 09:41, no subject: "If there is anything more from my side to be done, please let me know. My working days are Wednesday and Thursday - on other days, I have limited access to email."

C. 09:59, "Re: GreenJobs migration – data exports and timing" (to Debanjan and Keith): "Can you please change the company details to: GAIA TALENT LTD T/A GREENJOBS, Quin Road Business Park, Ennis, County Clare, V95 VW74, VAT IE 3553763UH. Also cc me on the monthly invoices."

## Facts
1. Admin login: verified working on 26 Nov via /jobboard/admin/adminLogin.asp (operator had used another page).
2. Reissued documents (SERVICES_AGREEMENT_GREENJOBS_PRODCRAFT.md, DPA_GREENJOBS_PRODCRAFT_FINAL.md in this folder) name "Gaia Talent Ltd, trading as GreenJobs", Ennis address, VAT IE 3553763UH; company number "[fill in]"; agreement says "Invoices are sent to keith@gaiatalent.com, copying accounts@gaiatalent.com."
3. Cloudflare token attempt on 26 Nov with the operator's member roles failed: "Failed common permission check against resources (Permission group: Account Rulesets Write)". Cloudflare roles page lists no narrow role documented to add a domain; "Administrator: Can access the full account and edit subscriptions". Editing a member requires Super Administrator: Members page > member row ... > "View & Edit permission policies" > Permission policies tab > ... > Edit policy (developers.cloudflare.com/fundamentals/manage-members/manage/).
4. R2: "R2 is free to get started with included free monthly usage" (developers.cloudflare.com/r2/get-started/). Workers Paid: minimum $5 per month per account (workers/platform/pricing).
5. Plan: switch Thu 3 Dec; Strategies switches old sites off Sun 6 Dec; nameserver step (Step 2 of the three domain guides: Hosting Ireland, LetsHost, 123 Reg) waits for the operator's go-ahead email; plan latest for nameservers Tue 1 Dec 12:00, fallback exists after that.
6. Open info asks to Diana since Mon 23 Nov status (unanswered): default inbox for applications when a job gives none; end dates of current banners and sponsorships. Plan adds: active sponsorship orders (Featured Employer, alert logo, Job of the week); where contact / Report a Concern / advertising form messages arrive.
7. Resend's role in the plan: transactional email (sign-in links, applications) and job alerts. Newsletter migration is not in the agreement's scope. Keith is cost-cutting.
