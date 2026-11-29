---
id: 2026-11-29-telling-client-partner-sent-listing-prospect
triggers: sent count, nothing sent, no emails have gone, prospect list, batch, already contacted, status doc
scope: all
strength: 2
status: active
created: 2026-11-29
confirmed: 2026-11-29
source: execution/infrastructure/instantly_thread_read.py
supersedes:
---
Before telling a client or partner what has or hasn't been sent, or listing a prospect as new, check the send log per recipient domain (instantly_thread_read.py --search <domain>); a status doc's sent count is a lead, not a fact

Why: 2026-11-29: a status doc said 0 prospect emails sent, a partner was told none had gone, but the Instantly log showed two sends to one prospect (Nov 16 and Nov 23); caught only before the next batch email
