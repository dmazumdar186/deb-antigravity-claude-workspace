---
id: 2026-12-11-phase-0-chm-login-colleague-linked
triggers: chm, colleague login, wrong site, employer scope, no job credits, last_sign_in_at
scope: all
strength: 2
status: active
created: 2026-12-11
confirmed: 2026-12-11
source:
supersedes:
---
Phase 0 CHM login: a colleague linked only to an employer row on one site must be linked to the active row on the site they sign in on; check both sites' scope before calling login broken

Why: CHM Recruit colleague login, 9 Dec 2026: sign-in was linked only to expired ie:strat:64740; the colleague signed in on uk, where EMPLOYER_SCOPE showed no employer section. Fixed by a link to uk:strat:64739 at 12:40Z on 9 Dec (operator-confi
