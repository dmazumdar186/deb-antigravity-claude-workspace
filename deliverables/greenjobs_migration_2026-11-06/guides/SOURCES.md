# Sources for Diana's domain guides (internal; never sent)

Moved out of the guides on 2026-11-23 so the sent text carries no internal paths.

## hosting_ireland.md

Sources (read 2026-11-22):
- https://clients.hostingireland.ie/index.php/knowledgebase/2231/DNS-Record-and-Nameserver-Amendments.html : Domain > My Domains > Manage Domain > Management Tools > DNS Manager; nameservers amended "from the same location" (no button name, no export option documented).
- Old nameservers: build/dns/ZONE_INVENTORY_2026-11-20.md.
- Plan: rethink_2026-11-20/DECISION.md; keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt line 24; qa/ACCEPTANCE_CHECKLIST.md P1-DNS.

## letshost.md

Sources (read 2026-11-22):
- https://kb.letshost.ie/how-do-i-change-my-domains-nameservers/ (legacy page; points to https://billing.letshost.ie/index.php?rp=/knowledgebase): Domains > My Domains, blue drop-down, Manage Nameservers, Save; Registrar Lock tab, Disable Registrar Lock; 24 to 48 hours, rarely 72 hours; ticket link.
- https://kb.letshost.ie/how-do-i-edit-the-dns-record-for-my-domain/ (legacy page): Domains > Managed DNS. No export option documented.
- Old nameservers: build/dns/ZONE_INVENTORY_2026-11-20.md.
- Plan: rethink_2026-11-20/DECISION.md; keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt line 24; qa/ACCEPTANCE_CHECKLIST.md P1-DNS.

## 123reg.md

Sources (read 2026-11-22):
- https://123-reg.co.uk/support/domains/how-do-i-change-the-nameservers-for-my-domain-name : unlock first; My Products > Domains > Manage; Domain Portfolio > DNS > Nameservers > Change Nameservers; "I'll use my own nameservers"; Save; 24-48 hours. No record export documented.
- https://123-reg.co.uk/support/domains/what-are-the-123-reg-nameservers-and-how-do-i-point-to-them (read 2026-11-20): "123 Reg Nameservers" option is not the old setting.
- https://www.godaddy.com/en/help/export-my-domains-zone-file-records-4166 : domain > DNS tab > Actions > Export Zone File.
- Old nameservers and GoDaddy (domaincontrol.com) DNS, secureserver.net MX: build/dns/ZONE_INVENTORY_2026-11-20.md.
- Plan: rethink_2026-11-20/DECISION.md; keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt line 24 and sector-sites note; qa/ACCEPTANCE_CHECKLIST.md P1-DNS / P12.

## Not used

The 123 Reg recovery-address pages (search summaries only, page did not load) are no longer used: the recovery-address step was dropped on 23 Nov (rethink_2026-11-20/DECISION.md, Gate round 2).

## cloudflare_account.md

Sources (read 2026-11-23):
- https://developers.cloudflare.com/fundamentals/account/create-account/ : sign-up at https://dash.cloudflare.com/sign-up; Email and Password; "Create Account"; Cloudflare "will automatically send an email to your address" (verify-email page linked).
- https://developers.cloudflare.com/fundamentals/user-profiles/2fa/ : My Profile dropdown > My Profile > Authentication > Add next to Mobile App Authentication; save backup codes.
- https://developers.cloudflare.com/workers/platform/pricing/ : "Workers Paid plan", "minimum charge of $5 USD per month for an account"; Workers & Pages page link https://dash.cloudflare.com/?to=/:account/workers-and-pages. NOT VERIFIED: the button that buys Workers Paid (no official click path found; the billing change-plan page covers domain plans only), so the guide says "look for the option to upgrade" with stop-and-screenshot.
- https://developers.cloudflare.com/fundamentals/manage-members/manage/ : Members page > Invite members > Add email addresses > Add permission policies (Scope: entire account or specific resources; Roles) > Create policy > Invite members; invitee shows Pending until accepted; inviter needs Super Administrator (the account creator).
- https://developers.cloudflare.com/fundamentals/manage-members/roles/ : "Workers Platform Admin" (edit and read Developer Platform products incl. Workers and Pages); "Cloudflare Access" (edits Access and Tunnel); "Super Administrator - All Privileges", "Administrator", "Billing" named. NOT VERIFIED: whether Workers Platform Admin covers D1 and R2 (the page does not mention D1); if the pipeline lacks a permission, ask for one more role then.
- https://developers.cloudflare.com/cloudflare-one/roles-permissions/ : Cloudflare Access role = Access Read/Edit, Billing Read, no Billing Edit.
- Not stated in the docs, so not given in the guide: where on screen the Members page and the My Profile menu sit.
- Plan and roles: engagement_record_2026-11-20/B_greenjobs_redesign_proposal.md:52 (Workers Paid $5, Resend Pro $20); handover/ACCOUNTS.md:3, :51 (GreenJobs email and billing; two-factor on; roles Workers, D1, Pages, Access edit; no Billing role); keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt items 2-3.

## resend_account.md

Sources (read 2026-11-23):
- https://resend.com/signup : Email, Password, "Create account"; "Log in with Google", "Log in with GitHub". NOT VERIFIED: whether a confirmation email is sent (the guide says "if").
- https://resend.com/pricing : transactional "Pro" "$20/mo", 50,000 emails/mo.
- https://resend.com/docs/dashboard/settings/billing : Billing page in Settings (https://resend.com/settings/billing): upgrade or modify the plan, add payment information. NOT VERIFIED: button names for the upgrade.
- https://resend.com/docs/dashboard/settings/team : Team Settings (https://resend.com/settings/team) > Invite > email address and role; Members "have access to manage emails, domains and webhooks"; Admins add "the ability to invite users, update payments, and delete the team". NOT VERIFIED: whether a Member can create API keys (docs silent); if not, ask GreenJobs to switch the role to Admin then.
- Plan: engagement_record_2026-11-20/B_greenjobs_redesign_proposal.md:52; handover/ACCOUNTS.md:76-82 (sending domain on a subdomain, set up later).
