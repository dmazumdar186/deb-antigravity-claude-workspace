# Sources for Diana's domain guides (internal; never sent)

Moved out of the guides on 2026-11-23 so the sent text carries no internal paths.

## hosting_ireland.md

Provider docs (all read 2026-11-24 via WebFetch; the site blocks plain curl):
- https://clients.hostingireland.ie/index.php?rp=/knowledgebase/2440/How-to-access-your-Client-Area.html : "Log in" top right of hostingireland.ie goes to /clientarea.php (https://clients.hostingireland.ie/clientarea.php); enter email address and password; click **Login**; "Forgot Password?"; then the Client Area dashboard ("manage your services, domains, invoices, billing details and support tickets").
- https://clients.hostingireland.ie/index.php?rp=/knowledgebase/2456/How-to-manage-DNS-records-in-the-Hosting-Ireland-Client-Area.html : top menu **My Domains** > **DNS Manager**; pick the domain from the drop-down list; **Continue**; DNS management page lists records (A, CNAME, MX, TXT), **Add New Record** section, **Add**, **Save**, **Delete**. No export option mentioned. Support 01 9020020.
- https://clients.hostingireland.ie/index.php/knowledgebase/2231/DNS-Record-and-Nameserver-Amendments.html (older article, re-read 2026-11-24): Domain > My Domains > Manage Domain > Management Tools > DNS Manager. Used as the fallback path in Step 1 point 6 (spanner icon from article 2461).
- https://clients.hostingireland.ie/index.php?rp=/knowledgebase/2455/How-to-update-nameservers-for-your-domain.html : dashboard "Domains" box or top menu "My Domains"; on the domain's row the drop-down menu beside the spanner icon > **Manage Nameservers**; "Use default nameservers"; "Use custom nameservers (enter below)"; delete existing entries; boxes Nameserver 1, 2, 3, "You don't need to fill every box"; **Change Nameservers**; often working within a few hours, up to 24 hours; during propagation some visitors see the old service and others the new one.
- https://clients.hostingireland.ie/index.php?rp=/knowledgebase/2461/How-to-Disable-the-Registrar-Lock-on-Your-Domain.html : My Domains > spanner icon > **Manage** menu on the left > **Registrar Lock**; "Registrar Lock Status"; **Disable Registrar Lock**; **Enable Registrar Lock** to protect it again.
- NOT VERIFIED (worded with an alternative or a screenshot stop): the success message after Change Nameservers ("a message that the change was made"); whether a .ie domain shows a lock at all (lock section is conditional); whether the top menu reads "My Domains" or "Domain" on her account (both given); Login page field labels.
- Old nameservers: build/dns/ZONE_INVENTORY_2026-11-20.md:11, :142-145.
- Timing: outbound_2026-11-25/EMAIL_DIANA_UPDATE.txt:12 (within one working day of the go-ahead email, by 12:00 on Tue 1 Dec at the latest); rethink_2026-11-24/PLAN_CONTINUITY_v2.md:130.
- Addresses in use: replies_2026-11-20/SOURCE_diana_2026-11-19.txt:11 (info@greenjobs.ie, rashieda.ely@greenjobs.ie, diana@greenjobs.ie; email of 19 Nov).

## letshost.md

Provider docs (all read 2026-11-24; current knowledgebase at https://billing.letshost.ie/index.php?rp=/knowledgebase):
- https://billing.letshost.ie/index.php?rp=/knowledgebase/39/How-do-I-edit-the-DNS-record-for-my-domain.html : log in at https://billing.letshost.ie/clientarea.php; **Domains > Managed DNS**; **Add New Zone** (not to be clicked); zone shows A, CNAME, MX records; Domains > My Domains, click **'Active'** next to the domain, then **Nameservers**, "use custom nameservers"; Registrar Lock on the left; ticket at https://billing.letshost.ie/submitticket.php. No export option mentioned.
- https://billing.letshost.ie/index.php?rp=/knowledgebase/47/How-do-I-change-my-domains-nameservers.html : Domains > My Domains; blue dropdown > **Manage Nameservers**; replace the current nameservers; "use custom nameservers"; save; 24 to 48 hours, occasionally up to 72 hours.
- https://billing.letshost.ie/index.php?rp=/knowledgebase/315/How-do-I-set-up-Cloudflare-on-my-website.html : Domains > My Domains; green **Active** button; "Registrar Lock" on the left (for locked types); otherwise "Nameservers"; enter the Cloudflare nameservers; "Click the change nameservers button"; re-enable the lock.
- https://billing.letshost.ie/index.php?rp=/knowledgebase/45/How-do-I-unlock-my-domain-name.html : Domains > My Domains; blue spanner icon; **Manage** tab on the left > **Registrar Lock**; **DISABLE REGISTRAR LOCK**; **ENABLE REGISTRAR LOCK** to lock again.
- https://billing.letshost.ie/index.php?rp=/knowledgebase/42/andsharp039Nameserver-Change-Failed---Domain-Lockedandsharp039---How-to-fix.html : error text "Nameserver Change Failed - Domain Locked"; Manage tab on the left > Registrar Lock > blue Disable Registrar Lock button; re-enable after.
- https://kb.letshost.ie/how-do-i-change-my-domains-nameservers/ : marked "legacy" by LetsHost (re-read 2026-11-24); superseded by article 47.
- NOT VERIFIED (worded with an alternative or a screenshot stop): whether greenjobs.co.uk appears under Managed DNS (it uses ns5/ns6/ns7.dnsireland.com, article 39 names ns9/ns10 for Managed DNS), so Step 1 points 8 to 11 give the support-ticket route with the exact text to type; ticket form department labels; the success message after Change Nameservers; whether a .co.uk shows a lock (lock section is conditional).
- Old nameservers: build/dns/ZONE_INVENTORY_2026-11-20.md:12, :179-181.
- Timing: outbound_2026-11-25/EMAIL_DIANA_UPDATE.txt:12; rethink_2026-11-24/PLAN_CONTINUITY_v2.md:130.
- Addresses in use: replies_2026-11-20/SOURCE_diana_2026-11-19.txt:11 (info@greenjobs.co.uk; email of 19 Nov).
- Ticket text (our wording, Step 1 point 11; same ask as the 22 Nov version's ticket fallback): "Please email me the full DNS zone file (every DNS record) for greenjobs.co.uk. Please don't change anything."

## 123reg.md

Provider docs (all read 2026-11-24). 123 Reg runs two help sets: older /support/ pages (Control Panel, My Products) and newer /help/ pages (Domain Portfolio, Domain Settings); the guide gives both.
- https://www.123-reg.co.uk/support/domains/how-do-i-change-the-nameservers-for-my-domain-name/ : unlock first; 123 Reg Control Panel at https://account.123-reg.co.uk/; My Products > Domains section > **Manage**; Domain Portfolio page > **DNS** > **Nameservers** > **Change Nameservers**; **I'll use my own nameservers**; **Save**; 24-48 hours.
- https://www.123-reg.co.uk/help/change-my-domain-nameservers-664 : sign in to the 123 Reg Domain Portfolio; select the domain to open its **Domain Settings** page; **DNS** > **Nameservers**; "123 Reg Nameservers (recommended)" or **I'll use my own nameservers**; **Save**, then **Continue**; with Domain Protection, verify with an SMS or authenticator code, or a one-time password sent to the account email; "Most DNS changes take effect within an hour but could take up to 48 hours".
- https://www.123-reg.co.uk/support/domains/how-do-i-view-the-dns-records-for-my-domain-name/ and https://www.123-reg.co.uk/help/edit-an-a-record-19239 : **DNS** tab shows "a complete list of the DNS records". Neither mentions an export.
- https://www.123-reg.co.uk/support/domains/what-are-the-123-reg-nameservers-and-how-do-i-point-to-them/ (re-read 2026-11-24): current 123 Reg nameservers are nsXX.domaincontrol.com, so the records are expected in 123 Reg's own DNS tab; the separate GoDaddy-login step of the 22 Nov version is dropped (point 7 covers "no list"). The "123 Reg Nameservers" option is not the old setting.
- https://www.godaddy.com/en/help/export-my-domains-zone-file-records-4166 : Domain Portfolio > domain > Domain Settings > **DNS** tab > **Actions** > **Export Zone File**; browser downloads the file. 123 Reg's new screens share this layout, so the guide offers it with "may not be there".
- https://www.123-reg.co.uk/support/domains/how-do-i-lock-unlock-my-domain-name/ : "All Products and Services" > **Manage All** next to Domains; tick the domain; **Lock** (or **More**); **Turn Lock Off** / **Turn Lock On**; **Continue** in the pop-up.
- NOT VERIFIED (worded with an alternative or a screenshot stop): whether Actions > Export Zone File exists at 123 Reg; whether her login lands on My Products or Domain Portfolio (both given); the lock steps on the newer screens (only the older page documents them).
- Old nameservers: build/dns/ZONE_INVENTORY_2026-11-20.md:13-21.
- Keith: keith_pack_2026-11-20/QUESTIONS_FOR_KEITH.txt:36 (sector domains forward "Unless you say otherwise by Wed 25 Nov", mailbox check first, "if one does, that domain waits for your say"); outbound_2026-11-24/EMAIL_DIANA_GUIDES.txt:10 (123 Reg Step 2 also waits for Keith's agreement). "Wed 25 Nov" dropped from the guide (it is the send date; Diana only waits for the go-ahead email).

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

## aws_backup.md

Sources (read 2027-01-02):
- https://docs.aws.amazon.com/accounts/latest/reference/manage-acct-creating.html : sign-up address, **Verify email address**, **Verify**, **Continue**, **Send SMS**, **Complete sign up**; activation usually in minutes, up to 24 hours; company mailbox and phone advised.
- https://docs.aws.amazon.com/accounts/latest/reference/sign-up-for-aws.html : the newer sign-up (existing login or Builder ID) does not let you select a specific Region, so the guide uses the other one.
- https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html : the free plan closes after six months or when credits run out; the paid plan does not.
- https://docs.aws.amazon.com/signin/latest/userguide/introduction-to-root-user-sign-in-tutorial.html : **Root user** sign-in.
- https://docs.aws.amazon.com/IAM/latest/UserGuide/enable-virt-mfa-for-root.html : **Security credentials**, **Assign MFA device**, **Authenticator app**, **Show QR code**, **MFA code 1**, **MFA code 2**, **Add MFA**; more than one device allowed.
- https://docs.aws.amazon.com/cost-management/latest/userguide/budget-templates.html : **Budgets**, **Create budget**, **Use a template (simplified)**, **Monthly cost budget**; warns on actual or forecast overspend.
- https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/ : budget monitoring and notifications are free.
- https://docs.aws.amazon.com/AmazonS3/latest/userguide/create-bucket-overview.html : bucket steps and option names; Region and name cannot be changed later; Block Public Access on by default; versioning off by default; SSE-S3.
- https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_create-console.html : **Policies**, **Create policy**, **JSON**, **Next**, **Policy Name**, **Create policy**.
- https://docs.aws.amazon.com/IAM/latest/UserGuide/getting-started-workloads.html : **Users**, **Create user**, **User name**, **Next**, **Create user**.
- https://docs.aws.amazon.com/IAM/latest/UserGuide/id_users_create.html : console access is optional for a user.
- https://docs.aws.amazon.com/IAM/latest/UserGuide/access_policies_manage-attach-detach.html : **Actions**, **Attach**, **Attach policy**.
- https://docs.aws.amazon.com/IAM/latest/UserGuide/access-keys-admin-managed.html : **Create access key**, **Other**, **Show**; **Deactivate** (reversible) and **Delete** (final).
- https://docs.aws.amazon.com/AmazonS3/latest/userguide/how-to-set-lifecycle-configuration-intro.html : lifecycle rule steps and field names.
- https://docs.aws.amazon.com/AmazonS3/latest/userguide/DeletingObjectVersions.html : expiry makes the current copy noncurrent; the second setting removes it for good.
- https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html and https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectsV2.html : the check after upload needs `s3:GetObject` (plus `s3:ListBucket` to tell "missing" from "refused"); listing needs `s3:ListBucket`.
- https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/eu-west-1/index.json : official price list (published 2026-12-14), EU (Ireland) Standard storage $0.023 per GB a month; upload and list requests $0.005 per 1,000.
- https://docs.onetimesecret.com/en/share/ : no account needed; passphrase (send it by another channel, such as a phone call); "Expires in 7 days" wording; `/secret/` link versus `/receipt/` link; revealed once.
- NOT VERIFIED: no AWS account was opened, so no screen was seen live. Worded in plain words because the pages read give no exact label: the plan choice, the free support plan (the sign-up page only says to choose one), the budget template's fields, the console-access option for a user. Also open: what the sign-up page offers first (stop and screenshot), whether the bucket name is free (the guide gives a way round), and whether 7 days is offered on the one-time link site without an account ("or the nearest choice offered").
- Costs are worked out, not quoted: 0.2885 GB x 30 x $0.023 = $0.20; 0.2885 GB x 49 (35 + 14 days) x $0.023 = $0.33. Storage only, before tax.
- File size: qa/evidence/drill_backup_to_standby_2026-12-29.json (288,510,807 bytes, compressed).
- Bucket name, region and the calls the key must allow (put, then head; no deletes): execution/gtm_client_workflows/greenjobs_redesign/ops/d1_backup.py:378-442. If the bucket gets another name, set `GREENJOBS_OFFSITE_BUCKET` to it.
- What the copy covers: `ops/d1_backup.py` exports the D1 database only (accounts, adverts, applications). Uploaded CV files sit in the R2 bucket `greenjobs-cvs` (platform_worker/wrangler.toml:835-837) and are not in the export.
- Choices of ours, not Amazon's: the $5 budget warning, 7 days for the one-time link, 35 + 14 = 49 days (about seven weeks) of copies. MFA codes change every 30 seconds.
- Agreed with the client: outbound_2026-12-01/EMAIL_KEITH_GO_LIVE.txt point 1 (account in GreenJobs' name, step-by-step guide for Diana, one key by one-time link, "under $2 a month" at a 2 GB copy); Keith's "AWS Yes", 2 Dec 2026, Gmail 1a237af6e268d1c0.
- Addresses opened on 2 January 2027, 14:37 UTC (not only read about): https://signin.aws.amazon.com/signup?request_type=register answered 200, page title "AWS Console - Signup"; https://eu.onetimesecret.com/ answered 200, page title "eu.onetimesecret.com".
- Cost in the guide and mail: 0.2885 GB x 49 copies x $0.023 = $0.33 a month, the setup the guide creates (35 days, then 14).
