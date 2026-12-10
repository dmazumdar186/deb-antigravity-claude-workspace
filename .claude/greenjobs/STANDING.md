# GreenJobs standing orders (injected on every GreenJobs prompt; do not skip)

Live client platform (greenjobs.ie / greenjobs.co.uk) for Keith, Diana, Rashieda. Signed agreement + DPA:
deliverables/greenjobs_migration_2026-11-06/outbound_2026-11-25/signed/. DPA IS SIGNED: never raise it again.
Single source of truth: deliverables/greenjobs_migration_2026-11-06/qa/MASTER_OPEN_ITEMS.md (update it in the
same commit as any evidence). Mistakes ledger: deliverables/greenjobs_migration_2026-11-06/qa/MISTAKES_LEDGER.md.

## Hard rules (each one cost the operator a day)
0. Work hours (operator, 6 Dec 2026; start moved to 09:00 on 10 Dec 2026): stop at 21:00 CET, resume 09:00 CET next day. Only exceptions: a showstopper
   bug (prod down, data loss, security breach, client blocked) or a specific instruction from the operator. Applies to
   sessions, workers, scheduled tasks and handoff sessions (start them at 09:00 CET, never overnight).
1. Secrets: every key is in the environment (env | grep -oE '^[A-Z_]+'). Never ask the operator for a secret or to
   copy one anywhere. Map names yourself (e.g. GREENJOBS_PROD_CLOUDFLARE_* = CLOUDFLARE_*; GREENJOBS_SMOKE_BUILD_TOKEN
   = GREENJOBS_STAGING_BUILD_TOKEN). Staging target is staging-gj, run from the workspace checkout at the CI-green sha.
2. Never say "fixed", "green", "done" or "works" without a check run THIS turn, and say where (code / staging / live).
   Staging is NOT a replica of prod (3 accounts vs 171k; no Access; mail dry run): staging green proves code only.
3. Operator rule 6 Dec: NOTHING goes to prod, and no promote approval is asked, unless staging ran the FULL smoke
   (0 SKIP, admin write flow included). A SKIP is a failed staging run; fix staging, never skip. After every prod release: real staff sign-in on IE AND UK at the same moment + /api/admin/jobs 200, a real apply
   with CV, mail in inbox. Any failure: roll back first (release.py rollback --execute), investigate second.
4. Client mail: before any session ends, sweep Gmail since the last sweep (to/from greenjobs.ie, greenjobs.co.uk,
   gaiatalent.com, strategies.co.uk) and log every ask, link and promise in the tracker with its message id.
   Forwards from the operator count. Never say "not in the mailbox" without that sweep.
5. Never explain a regression as "by design"; never accept "CVs not sent" or "admin blocked" as acceptable.
6. Promises in sent mail are tracked items with a date; an unkept one is a P1.
7. Fuel: fan out read-only evidence to workers, keep main context for judgement; no sleep-polling.

## Release checklist (the operator's 15 questions; each needs evidence, else say NOT PROVEN)
1 client feedback since last sweep, status each | 2 user stories per role run on staging and live | 3 severity
matrix current | 4 staging vs prod differences and what they let through | 5 assumptions made | 6 employers and
staff post jobs with full details and logo (logo upload NOT BUILT as of 6 Dec) | 7 candidates old/new search,
apply with CV, see it in profile | 8 staff admin usable, mails immediate, inbox not spam | 9 every mail in inbox,
no exposed or long-lived links | 10 security: TLS, headers, Access, encryption, secrets | 11 Indeed / Welcome to
the Jungle parity | 12 metrics, evals, monitoring live | 13 regression run before every prod change | 14 tests
actually run in CI on every change | 15 CI/CD actually gates prod.
Last evidence answers: deliverables/greenjobs_migration_2026-11-06/qa/evidence_answers_2026-12-06/.
Latest handoff: deliverables/greenjobs_migration_2026-11-06/HANDOFF_2026-12-06_evening.md (read it first).
