# GreenJobs engineering directives: changelog

History is append-only. Earlier directives are never erased.

## 2026-12-15: master release execution and assurance directive
- Text: `MASTER_RELEASE_DIRECTIVE_2026-12-15.md` (as received).
- Note: the V1.1.0 directive names a "GJ-CTO-RELEASE-V1.0.0". No text carrying that label was found in the repository or the session records on 16 Dec. It has not been read under that label; this 15 Dec directive is the closest earlier record.

## 2026-12-16: GJ-CTO-RELEASE-V1.1.0
- Text: `GJ-CTO-RELEASE-V1.1.0.md` (verbatim).
- Recorded as:
  1. Retains comprehensive architecture and engineering assurance.
  2. Replaces broad re-auditing with incremental gap closure.
  3. Introduces explicit reuse and non-regression rules.
  4. Introduces quantitative maturity gates.
  5. Introduces measurable blocker closure.
  6. Protects existing work completed since Sunday 13 Dec.
  7. Separates immediate release eligibility from longer-term engineering optimisation.
- What changed: execution order (continue and close gaps, no re-audit); ten Level 4 gates scored 0/5/10; three dated client releases (21 Dec, 23 Dec, 7 Jan).
- Why: avoid repeating completed work while meeting the client dates in the operator's 15 Dec email (Gmail id 1a27ac89ff723b76).
- Completed work that stays valid: blocker register R1-R18, the 97-case registry, trusted-CI correction branch, synthetic corpus branch, backup and restore drill evidence of 14 Dec.
- Evidence needing revalidation: anything bound to candidate 3f5e336 (the candidate is now 11216ec); all staging evidence (staging is split across two SHAs).
- Impact on delivery: Release A and B ride one maintenance candidate; Release C stays isolated.

## 2026-12-16: GJ-CTO-RELEASE-V1.3.0
- Text: `GJ-CTO-RELEASE-V1.3.0.md` (verbatim, as received 16 Dec).
- Predecessor named in the text: GJ-CTO-RELEASE-V1.2.0. Not found and not read: 0 hits in the repository (main and remote branches), 0 operator messages in the session record, 0 threads in the operator's Gmail (searched 16 Dec about 15:55 UTC). Missing context: the "V1.2.0 engineering register" (taken to be section 5 of `../GO_NOGO_2026-12-15_maintenance.md`, the only register that reported 40/100) and the "approved candidate visibility contract" for R19 (no record states it).
- What changed: final target raised from Level 4 to Level 5 (L5-01 to L5-08, each NOT STARTED / IN PROGRESS / BLOCKED / VERIFIED); Level 4 workstreams A to G ordered with Actions billing first; loop prevention and per-session checkpoint; production approval per immutable release identity.
- Why: finish Level 4 without rework, deliver the three dated client releases, then show sustained operation.
- Completed work that stays valid: everything in section 5 of the GO/NO-GO register (candidate 11216ec, trusted-CI runs 49825292508 and 49821977707, PR #81 to #84 heads, 97-case classification, backup and nightly corrections).
- Evidence needing revalidation: Actions availability (billing block since 15:17 UTC 16 Dec); all staging evidence (IE and UK still on different SHAs).
- Impact on delivery: dates unchanged (21 Dec, 23 Dec, 7 Jan). Level 5 is not a precondition for the maintenance release.
