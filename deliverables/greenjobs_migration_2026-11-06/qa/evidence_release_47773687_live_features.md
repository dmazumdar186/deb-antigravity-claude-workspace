# Release 47773687: reported fixes verified on production, 2026-12-09 (evening)

Method: Playwright against www.greenjobs.ie and www.greenjobs.co.uk with the staff Access session from the
15:34Z sign-in (evidence_release_47773687_staff_apply.md), plus curl on public pages and read-only prod D1 queries.
Nothing was saved: 0 non-GET requests to either host during the admin checks. Script: scratchpad lvjs/admin_check.mjs.

| Fix (who reported) | Check on live | IE | UK |
|---|---|---|---|
| F23 GRE-5 editor (Diana / Rashieda) | /admin/ Edit on a job: description shows no raw codes (no tags, entities), 0 runs of 3+ blank lines; typed ' ZQ' then 'X' at end lands contiguous (caret stays); Ctrl+Z removes it | PASS (desc 2,999 chars) | PASS (2,398 chars) |
| F31 Edit scrolls to form (Kirsty via Rashieda; Keith) | Scrolled to page bottom (scrollY 5,694 / 7,621), clicked the last of 50 Edit buttons: form top at 0 px in an 800 px viewport | PASS | PASS |
| F29 salary currency (Gaia) | select[name=currency] options EUR,GBP (IE) / GBP,EUR (UK), own currency selected | PASS | PASS |
| F30 salary note (Gaia) | All 83 live jobs with salary text and no figures (prod D1): page 200, 0 contain "hasn't published"/"has not published" | 50/50 PASS | 33/33 PASS |
| G71 new logo (Rashieda) | Home page logo src fetched: HTTP 200, byte-identical to repo src/assets/greenjobs-logo.png | PASS | PASS |

Live /admin/console.js vs repo at 47773687: same code; the only differences are the deploy bundler's
`__name(...)` wrappers and a renamed local (esc -> esc4) in the inlined serialiseEditor helper (diff by statement).
Not covered here: a real save of an edited job (would write to a client job); real apply with CV (still BLOCKED, see G74).

## UK CV import, production (9 Dec evening)
1. Link verify: 74,800 accounts; 74,798 current CVs; 0 missing in R2; 0 sha mismatch in 500 sampled; 0 accounts without a current CV.
2. Right-person check, 3 seeds x 300 sampled: wrong_person 0 in every seed; ambiguous 0, 0, 1 (limit 1%); match 288, 283, 281 of 300 (96.3%, 94.7%, 94.3%; floor 80%); baseline 0. IDENTITY PASS x3.
3. Serve check on www.greenjobs.co.uk: 10/10 served byte-identical to the stored CV; anonymous request 401. SERVE PASS.
