> Internal red-team source file (never sent to anyone). Evidence for the 26 Nov GreenJobs emails.

# Thread "GreenJobs migration – data exports and timing", 26 Nov 2026 (verbatim bodies, quotes and signatures removed; times UTC)

Diana (accounts@gaiatalent.com) 09:59: "Can you please change the company details to: GAIA TALENT LTD T/A GREENJOBS, Quin Road Business Park, Ennis, County Clare, V95 VW74, VAT IE 3553763UH. Also cc me on the monthly invoices"
Debanjan 09:34 to Keith (quoted in this thread): "migration at €0, €600 a month fixed for 6 months from the switch (planned for Thu 3 Dec) ... The €600 is paid upfront on the 15th of each month; the first payment, for November, is due by Mon 30 Nov."
Debanjan 09:34 to Keith, bank details (quoted verbatim in this thread): "Regarding the bank details, for this month, please make the payment to: Name: Debanjan Mazumdar From SEPA (domestic): IBAN: BE77 9055 6474 7242 From outside SEPA (Swift): Swift/BIC: TRWIBEB1XXX"
Diana 10:05: "REG - 615983 registration number company"
Diana 10:16: "A payment of 600 is scheduled for Monday now- can I please have an invoice?"
Debanjan 10:18 (sent, to Diana cc Keith), item 6: "You don't need to find Workers Paid or R2; I'll set them up myself. My guide asked you not to give me Administrator, but Cloudflare's narrower roles don't let me add the domains to the account, which the switch needs. Please change my role: a. In Cloudflare, open the Members page. b. On my row (debanjan@prodcraft.fyi), select ... > View & Edit permission policies. c. Edit my policy to the role Administrator and save. You keep Super Administrator and the payment card, and you can remove me at any time. With it, I set up the domains, Workers Paid ($5 a month) and R2 (free to start). If any of these needs you, for example a payment card, I'll tell you."
Item 7: "Domain step 2 (nameservers): once my role is changed, I set up the domains and send you my go-ahead email with the values. If it reaches you before you finish today, please do Step 2 of the three domain guides today. If not, please do it on Mon 30 Nov if you can get to your email; the agreement's date for it is 12:00 on Tue 1 Dec."
Items 8-10 asked: applications inbox; banner/sponsorship end dates; where form messages arrive.
Diana 10:27: [screenshot] "Is this ok?"  (Cloudflare API 26 Nov: debanjan@prodcraft.fyi roles = Cloudflare R2 Admin, Workers Platform Admin, Cloudflare Access, Administrator; accounts@greenjobs.ie = Super Administrator)
Diana 10:45: "8. ... Normally, they provide an email address or a link to be redirected to their own website; if not, we use the email address from their company profile. 9. ... Please set them up until the end of December 2027 - and we can review this after. 10. ... Not sure...all info are redirected to Rashieda. Step 2 - I can not guarantee Monday, so please try to have done whatever you need on your side today, so I can do step 2 today before 5 pm"
Diana 11:02: forwarded LetsHost ticket 8022211 zone file for greenjobs.co.uk (diffed: 2 Constant Contact DKIM CNAMEs added; Cloudflare greenjobs.co.uk 14/14 vs export).
Keith 11:03: "Attached are both documents signed and dated."

# Cloudflare facts (docs fetched 26 Nov 2026)
- Billing permissions table, "Add or update payment methods": Super Administrator Yes, Administrator No (developers.cloudflare.com/billing/understand/billing-permissions/). "To both manage subscriptions and handle payments, a user needs the Super Administrator role." (same page)
- R2: "Select Storage & databases > R2 > Overview" with link https://dash.cloudflare.com/?to=/:account/r2/overview ; "Complete the checkout flow to add an R2 subscription to your account." (developers.cloudflare.com/r2/get-started/). "R2 is free to get started with included free monthly usage" (same). Docs silent on button names and on whether a card is asked for the free tier.
- Operator opening the R2 page as Administrator 26 Nov: "No Access. You don't have permission to view this page."
- Workers Paid: no dashboard path in docs; plan needs it before the switch (STATUS_2026-11-21.md D8); not in this email; Diana next works Wed 2 Dec.
- Nameserver changes: guides say changes take hours (Hosting Ireland "few hours, up to 24"; LetsHost 24-48 h; 123 Reg "within an hour, up to 48 hours"); Cloudflare zone records can be added any time by API (cf_zone_copy.py --live), so records found in Step 1 screenshots are added before most resolvers see the change.
Keith signature (every Keith email in this thread, e.g. "Signed documents" 26 Nov 11:03Z and "FYI Diana" 09:39): "*Keith Molony* *Managing Director* *Gaia Talent Ltd (BCorp)*"
