---
id: 2026-12-10-never-ship-client-visible-wrong-message-known
triggers: residue, known issue, message only, not a blocker, client sees
scope: all
strength: 2
status: active
created: 2026-12-10
confirmed: 2026-12-10
source:
supersedes:
---
Never ship a client-visible wrong message as a known residue: a test that pins wrong text the client sees is a release blocker; fix it or put it in the client reply and MASTER the same turn

Why: 10 Dec CHM: 9 Dec test asserted the false 'no job credits' notice stays after the unlink ('message only, not a blocker'); client hit it again next morning
