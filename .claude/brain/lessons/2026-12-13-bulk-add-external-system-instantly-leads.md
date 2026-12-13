---
id: 2026-12-13-bulk-add-external-system-instantly-leads
triggers: add leads, upload leads, apply live, instantly leads, bulk add, added count
scope: all
strength: 2
status: active
created: 2026-12-13
confirmed: 2026-12-13
source:
gate:
supersedes:
---
After any bulk add to an external system (Instantly leads, CRM rows), read the target back and assert every intended record is there; never count adds from the POST call alone

Why: 2026-12-13 JT v2 apply reported added 7 but 4 leads already sat in old JT draft campaigns, so Instantly kept them there; caught only by a manual recount
