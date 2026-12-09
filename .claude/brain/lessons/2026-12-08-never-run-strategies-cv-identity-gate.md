---
id: 2026-12-08-never-run-strategies-cv-identity-gate
triggers: identity gate, staging uk, strategies cv, synthetic
scope: all
strength: 2
status: active
created: 2026-12-08
confirmed: 2026-12-08
source:
supersedes:
---
Never run the Strategies CV identity gate on staging UK: its candidate accounts are synthetic (0 of 147,847 emails overlap production). Run it on staging IE with --single-site, and on production without it.

Why: 2026-12-08: staging UK identity gate failed on synthetic accounts, not on bad links
