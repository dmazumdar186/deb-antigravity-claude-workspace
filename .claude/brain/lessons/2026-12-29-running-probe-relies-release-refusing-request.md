---
id: 2026-12-29-running-probe-relies-release-refusing-request
triggers: live check, probe, baseline, release, refused request, sign-in
scope: all
strength: 2
status: active
created: 2026-12-29
confirmed: 2026-12-29
source:
supersedes:
---
Before running a probe that relies on a new release refusing a request, make the script check that the new release is on the page first; on the old release the same request is accepted

Why: 2026-12-29: a baseline run of the release 3 live check posted two real sign-in requests on the live boards, accepted by the old release; only the mail cap stopped the mails
