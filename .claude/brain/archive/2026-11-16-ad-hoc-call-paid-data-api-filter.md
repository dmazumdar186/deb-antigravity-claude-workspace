---
id: 2026-11-16-ad-hoc-call-paid-data-api-filter
triggers: leadocean, lead ocean, paid api, data api, api credits, credits, people search, find email, email lookup, look up the email, enrichment, filter
scope: all
strength: 2
status: archived
created: 2026-11-16
confirmed: 2026-11-16
source: 61e90489c841 (lesson-add commit; incident not recorded elsewhere in repo)
supersedes:
---
Ad-hoc paid data API calls: use only filter keys the workspace script sends and probe with count=true or limit=1; unknown filters can be dropped and billed

Why: 2026-11-16: a guessed domain= filter on the people-search endpoint was ignored, returned 10 unrelated rows and billed 10 credits while looking up one CEO email.
