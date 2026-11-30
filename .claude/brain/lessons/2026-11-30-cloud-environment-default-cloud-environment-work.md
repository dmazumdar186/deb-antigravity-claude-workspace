---
id: 2026-11-30-cloud-environment-default-cloud-environment-work
triggers: environment, create_environment, network secret, cloud environment, switch environment, variables
scope: all
strength: 2
status: active
created: 2026-11-30
confirmed: 2026-11-30
source: db2b76e
supersedes:
---
Use ONE cloud environment (Default Cloud Environment) for all work; never create another environment without the operator's explicit word; fix network or secret problems inside that one

Why: Operator correction 30 Nov 2026: a second environment greenjobs-deploy was created to dodge the injected Cloudflare secret, risking confusion over which holds which credential
