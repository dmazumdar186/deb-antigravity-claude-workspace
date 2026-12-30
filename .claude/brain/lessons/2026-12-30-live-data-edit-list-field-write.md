---
id: 2026-12-30-live-data-edit-list-field-write
triggers: live edit region production write side effect derived field loc_class recompute
scope: all
strength: 2
status: active
created: 2026-12-30
confirmed: 2026-12-30
source:
supersedes:
---
Before a live data edit, list every field the write recomputes; after it, compare the whole public record (labels, JSON-LD, API) before and after, not only the edited field.

Why: 30 Dec 2026: changing the region of 3 live UK adverts also recomputed loc_class from ie to intl, so Irish jobs read International with country GB until repaired about 30 minutes later.
