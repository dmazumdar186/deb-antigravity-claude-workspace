---
id: 2026-12-21-compartmentalise-releases-build-test-ship-fix
triggers: compartmentalize release scope containers isolate fixes
scope: all
strength: 2
status: active
created: 2026-12-21
confirmed: 2026-12-21
source:
supersedes:
---
Compartmentalise releases: build, test and ship each fix in its own branch from the live sha; merge to main only after it ships; state the measured cost the moment scope grows

Why: 21 Dec 2026: operator asked for isolated containers; I reduced it to 'merge everything to main' and let 6 PRs strand on a dead release branch
