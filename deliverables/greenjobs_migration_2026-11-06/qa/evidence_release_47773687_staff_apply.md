# Release 47773687 post-release live checks, 2026-12-09

## Task 1 Staff sign-in: PASS
- Prod Access app "GreenJobs staff" (id 52d1469f) covers greenjobs.ie and greenjobs.co.uk (apex + www) /admin and /api/admin. Policy: allow, 6 email includes. IdPs on the app: 3 (one-time PIN, 1 oidc, 1 cloudflare).
- The operator mailbox receives mail for one of the 6 allowed staff emails (the Gmail MCP account holds the PIN mails).
- Playwright: requested One-time PIN on each host, read PIN from Gmail (IE mail id 1a25b704eedccc6a 15:33:32Z, UK mail id 1a25b714268da3c7 15:34:36Z), logged in.
- Apex /api/admin/jobs returns 301 to www (cookie is per host). On www:
  - www.greenjobs.ie /api/admin/jobs 200 (json, 280519 bytes) at 15:35:21Z; /admin/ 200
  - www.greenjobs.co.uk /api/admin/jobs 200 (json, 293187 bytes) at 15:35:23Z; /admin/ 200
- Admin console page loaded after login on both hosts (about 13 KB html each).

## Task 2 Real apply with CV: BLOCKED (not skipped)
- Effective application recipient (routeApplication: job.apply_email, else employers.contact_email, else APPLY_INBOX_IE/UK) computed in prod D1 for all 249 live jobs.
- Operator-receivable address (prodcraft.fyi or a gmail plus-alias of the operator) is the recipient for 0 of 249 live jobs. Site inbox fallback (APPLY_INBOX_IE/UK) is a GreenJobs staff mailbox, a third party.
- Per order: no apply to a real third-party employer, no job or employer creation. Nothing was submitted, no application row, no mail sent.
- Unblock: operator authorises a test job/employer with apply_email on an operator address, or names an existing job to use.
