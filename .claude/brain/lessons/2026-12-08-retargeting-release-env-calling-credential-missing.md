---
id: 2026-12-08-retargeting-release-env-calling-credential-missing
triggers: staging-gj smoke access token cloudflare credential retarget release env service token 401
scope: all
strength: 2
status: active
created: 2026-12-08
confirmed: 2026-12-08
source:
supersedes:
---
Before retargeting a release env or calling a credential missing, test every env credential against that env's live Access that turn and show the codes; never ask the operator to create, rotate or paste a token.

Why: 8 Dec 2026: 64f2acdd moved GreenJobs cloud stage to staging-gj; env smoke creds (ProdCraft-era ...cef5702) get 401 there, staging-gj token ...c88cef8 secret unstored; CLOUDFLARE_* is the GreenJobs deploy token, not an Access login. cd_stagi
