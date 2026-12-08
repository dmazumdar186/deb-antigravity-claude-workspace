---
id: 2026-12-08-never-ask-operator-github-cloudflare-other
triggers: secret, secrets, cloudflare_api_token, preflight, github actions, empty secret
scope: all
strength: 3
status: active
created: 2026-12-08
confirmed: 2026-12-08
source:
supersedes:
---
Never ask the operator for GitHub, Cloudflare or other secrets: they exist. When a workflow sees an empty secret, fix the workflow's secret-name mapping or environment, not the operator's settings

Why: 8 Dec 2026: cd-staging preflight saw CLOUDFLARE_API_TOKEN empty; I asked the operator to add it; operator: secrets exist, stop asking
