# Giving an account a new email address: staff identity check

Internal, for GreenJobs staff. 198 imported accounts have no email address we can use (greenjobs.ie: 20 with no address, 170 with an address that does not work; greenjobs.co.uk: 8 that do not work). These members cannot sign in, because the sign-in link goes by email. When one of them gets in touch, follow these steps.

## Before you start

1. Ask the member to email you from the address they want to use from now on. The sign-in page already tells them to do this, with their name (and company, for employers). A phone call is fine for talking it through, but the change itself starts only from that email.
2. Open the account recovery console at `/admin/accounts` (staff only; you sign in with your GreenJobs staff email). Search for the account by its account id or old-site member id (for example `ie:candidate:12345`). Searching `needs_recovery` shows at most 100 accounts, so use the list of all 198 that Debanjan sends you before the switch.

## What the member must prove

3. The member tells you the details. You do not tell them. They must get at least **two** of these right:
   1. the full name on the account;
   2. the old email address, or an earlier address they used;
   3. a job they applied to, and roughly when;
   4. their location or the headline on their profile.
4. The console shows the name, the site, the account type and the dates. If you cannot check a detail there, ask Debanjan to check it against the imported record. The answer is only "matches" or "does not match".
5. If fewer than two details match, do not change anything. Reply that you could not confirm the account, and ask for more details.

## What you must never do

6. Never change an address after a phone call alone.
7. Never read out, email or confirm anything that is on the account (address, name, jobs, location, CV), and never say whether an account exists. Only compare what the member tells you.
8. Never attach an address because it appears somewhere else, for example as the contact address on an employer's job. A member, or the employer's main contact, has to ask for it.
9. Never put the member's name or email address in the ticket reference.

## Record it and send the link

10. In the console, fill in "Re-attach to a new verified email": the account id, a ticket reference (3 to 64 letters, numbers, dots, dashes, `_` or `#`, for example the date, your initials and a number, `20261203-RE-01`), kind "New email address", and the new address from the member's email.
11. Click "Open recovery". The console records the ticket under your staff email and writes it to the audit log.
12. The sign-in link goes **only to the new address**. Nothing changes on the account until the member opens that link. When they do, the account moves to the new address (an employer's logins move with it) and any other pending address changes for that account are cancelled.
13. The link works once and expires after 15 minutes. If it expires, open a new recovery with a new ticket reference.
14. If the console says the address is already in use, stop: that address belongs to another account. Do not merge accounts. Pass it to Debanjan.
15. Reply to the member: "We have sent a sign-in link to this address. It works for 15 minutes." Keep their email in your normal ticket record.
