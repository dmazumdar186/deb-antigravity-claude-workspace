---
id: 2026-12-08-transient-throttle-rate-limit-cloudflare-971
triggers: throttle, rate limit, 971, 429, retry, backoff, wait for go, release
scope: all
strength: 2
status: active
created: 2026-12-08
confirmed: 2026-12-08
source:
supersedes:
---
On a transient throttle or rate limit (e.g. Cloudflare 971, HTTP 429) during an authorised run, back off and retry automatically; never pause for the operator's go-ahead

Why: GRE-4 release 8 Dec: stopped and asked for GO after a 971 throttle although the operator had said keep going; operator stuck ~15 min
