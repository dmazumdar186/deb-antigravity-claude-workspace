---
id: 2026-11-29-promised-count-client-met-items-still
triggers: promised count, batch, replace, fewer, re-verification, weekly list
scope: all
strength: 3
status: active
created: 2026-11-29
confirmed: 2026-12-06
source: execution/gtm_icp_filters/jt_trigger_candidates.py
gate: cmd: python3 execution/gtm_client_workflows/jt_campaign.py count-check --email {draft} --expect 10 --if-batch
supersedes:
---
When a promised count to a client can't be met from items that still verify, replace the failures with newly verified items to hit the count; never deliver fewer without the operator's explicit word

Why: 2026-11-29: 5 of a referral partner's 10 promised prospect emails failed live re-verification and I drafted a 5-email reply; operator: 'nothing less than 10 ... non compromisable'. The trigger finder at the source path was built to refill such gaps. Repeated 2026-12-06: a sub-agent returned 7 of 10 JT companies for Les's verification email; brief lacked the lesson
