---
id: 2026-11-30-never-move-session-working-credential-path
triggers: environment, switch, network secret, token, credential, proxy, cloudflare, deploy
scope: all
strength: 2
status: active
created: 2026-11-30
confirmed: 2026-11-30
source: db2b76e
supersedes:
---
Never move a session off a working credential path (environment switch, secret removal) until the replacement credential is proven live in a read-only call; prove first, then switch

Why: 30 Nov 2026: switched to greenjobs-deploy before testing its token vars, which were stale; the session lost its only working Cloudflare credential
