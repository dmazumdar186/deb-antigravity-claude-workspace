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
