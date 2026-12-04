# Live CV end-to-end check, www.greenjobs.co.uk, release 8c2112cd (4 Dec 2026)

Verdict: **FAIL at step 1** (stopped there per the P0 brief). Detail: `results.json`.

| # | Step | Result |
|---|---|---|
| 1 | Staff sign-in via Cloudflare Access PIN for debanjan@prodcraft.fyi | FAIL: code requested 15:17:24Z and 15:19:12Z (page: "A code has been emailed to debanjan@prodcraft.fyi"); 0 Cloudflare emails visible in Gmail by 15:26:31Z (in:anywhere, in:spam searches); the connector cannot read spam |
| 2 | Post ZZ TEST job (UK) | NOT RUN |
| 3 | Candidate applies with PDF CV | NOT RUN (PDF prepared: 618 B, sha256 495271334b88f90ec8657f19e5d7e6c3e2dcdaa42ea17a6299c2cb8b053e51f7) |
| 4 | Email attachment, employer download, D1 cv_key | NOT RUN |
| 5 | Clean-up | NOT NEEDED: no job created |

Left in prod: nothing from this run.

Unblock: the operator reads the PIN live (Gmail spam folder for debanjan@prodcraft.fyi), or the production staff email-code IdP is enabled (`qa/STAFF_SIGNIN_FALLBACK.md`), then re-run this check.
