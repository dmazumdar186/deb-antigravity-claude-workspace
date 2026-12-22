# GREENJOBS MASTER ENGINEERING DIRECTIVE

**Version:** GJ-CTO-RELEASE-V1.1.0  
**Date:** 16 December 2026  
**Supersedes:** GJ-CTO-RELEASE-V1.0.0 execution strategy  
**Objective:** Advance GreenJobs from Level 3 to Level 4 engineering maturity without duplicating completed work, introducing architectural regression or delaying committed customer releases.

**Production deployment remains subject to explicit operator approval.**

---

## 1. PRIMARY DIRECTIVE: CONTINUE, DO NOT RESTART

You are continuing the GreenJobs engineering work undertaken since Sunday, 13 December 2026, together with all relevant preceding work.

This is not a greenfield project.

This is not an instruction to redesign the platform.

This is not an instruction to repeat previously completed audits.

This is not an instruction to recreate existing documentation, tests, workflows, architecture, deployment mechanisms or operational tools.

Your objective is to close the remaining gaps in the existing system and establish a reliable, repeatable delivery capability.

Preserve every valid engineering improvement already implemented.

Use V1.0.0 as the comprehensive assurance framework, where available. Its coverage requirements remain applicable, but its broad audit execution sequence is superseded by this incremental directive.

If V1.0.0 is not available in your environment, do not claim to have read it. Use this directive and existing repository records, and identify any genuinely missing requirement.

---

## 2. ENGINEERING MATURITY TARGET

Use the following maturity model:

- Level 1: Reactive feature development.
- Level 2: Structured development with automated testing and separated environments.
- Level 3: Controlled engineering with implemented release, security and recovery mechanisms.
- Level 4: Reliable, evidence-backed, repeatable delivery.
- Level 5: Sustainable production engineering demonstrated through successful repeated releases and operational resilience.

The current provisional assessment is Level 3.

Your immediate target is Level 4.

Do not pursue Level 5 architectural optimisation at the expense of achieving Level 4 and meeting the client commitments.

Level 4 is achieved only through demonstrated execution, not by producing additional architectural documentation.

---

## 3. REUSE EXISTING WORK BEFORE CREATING ANYTHING

Before modifying a component, identify its existing implementation and associated evidence.

Read the relevant existing:

- Git commits and branch differences.
- Open and merged pull requests.
- Incident reports.
- Mistakes ledger.
- Architecture decisions.
- Release manifests.
- CI execution results.
- Acceptance matrix.
- Deployment ledgers.
- Test fixtures.
- Previous Claude session summaries.
- Operational runbooks.
- Existing backlog and client requirements.

Use the repository's actual current state.

Do not reproduce an inventory that already exists and remains valid.

Do not reread unchanged files simply because a new prompt was issued.

Do not rerun a previously successful test solely because a new session started.

Do not create a second implementation of an existing working mechanism.

Do not create another tracker if an appropriate tracker already exists.

Do not create competing release frameworks.

Do not merge historical branches indiscriminately.

Review new or changed source, uncovered production-critical paths and previously unresolved findings.

Mandatory release tests and required fresh operational verification must still execute where policy requires them.

---

## 4. INCREMENTAL EVIDENCE REGISTER

Extend the existing engineering register. Create one only if no suitable register exists.

For every relevant component, assign one of these statuses:

1. VERIFIED — REUSE.
2. IMPLEMENTED — VALIDATION REQUIRED.
3. PARTIALLY IMPLEMENTED — COMPLETE.
4. FAILED — CORRECT.
5. MISSING — IMPLEMENT.
6. SUPERSEDED — DO NOT REUSE.
7. BLOCKED — EXTERNAL DEPENDENCY.

Record:

- Component.
- Existing implementation location.
- Existing commit SHA.
- Existing test or execution evidence.
- Evidence applicability to the current candidate.
- Remaining gap.
- Smallest required next action.

Evidence can be reused only when the relevant source, dependencies, environment assumptions and test inputs remain compatible.

A new commit does not automatically invalidate all previous engineering evidence.

Conversely, unchanged application source does not automatically make old live-environment evidence valid.

Apply dependency-aware evidence invalidation.

---

## 5. QUANTITATIVE PROGRESS MEASUREMENT

Maintain the following ten Level 4 engineering gates:

| Gate | Requirement |
|---|---|
| G1 | Immutable source and release identity |
| G2 | Trustworthy CI reporting |
| G3 | Reliable regression testing |
| G4 | Deterministic release orchestration |
| G5 | Consistent staging deployment |
| G6 | Acceptance and API-contract verification |
| G7 | Security, tenant isolation and data protection |
| G8 | Backup and recovery |
| G9 | Production promotion readiness |
| G10 | Monitoring and operational assurance |

Score each gate:

- 0: Missing, failed or insufficient evidence of implementation.
- 5: Implemented but incomplete or insufficiently validated.
- 10: Implemented and verified through appropriate execution evidence.

The previous provisional assessment was 55/100.

Recalculate it using current evidence before execution.

Do not manipulate the baseline to manufacture progress.

Maintain the same denominator and scoring criteria throughout this execution.

For every score increase, provide the supporting commit, test result, workflow run or operational evidence.

A critical security, data-integrity or release-safety failure overrides the aggregate score.

The target is 100/100 for the defined Level 4 gates, with all mandatory release requirements satisfied.

If a gate regresses, record the regression immediately and correct its cause.

---

## 6. PRESERVE THE CLIENT DELIVERY SCHEDULE

The operator's email dated 15 December 2026 establishes the following commitments.

### Release A — Monday, 21 December 2026

- Correct LinkedIn company link.
- B Corp branding.
- Approved wording.
- Specialist board logos.
- Typography.
- Other approved presentation corrections.

Correct LinkedIn destination:

`https://www.linkedin.com/company/365837`

### Release B — Wednesday, 23 December 2026

- Job-description editor formatting.
- Employer application-email improvements.
- Easier access to employer email addresses.
- Page refresh corrections.
- Email-client fallback.
- Remaining approved functional improvements.

### Release C — Thursday, 7 January 2027

- Multi-location job posting.
- Corresponding database and API changes.
- Compatible job management across IE and UK.

The urgent candidate-removal request remains a separate controlled operation.

Do not allow Release C to block Releases A or B.

Do not silently defer specialist board logos because their existing implementation has a redirect dependency.

Resolve the dependency safely or escalate the specific blocker.

Do not close client tickets until their corresponding changes have been verified on the live websites.

Deliver earlier when safe and authorised.

---

## 7. EXECUTION PRIORITY: CLOSE EXISTING RELEASE BLOCKERS

The previously inspected repository references include:

- Main: `9df6b6586ebbc2d76622ebac7d118d90c0459b27`
- Maintenance candidate: `3f5e336aab393c80440b4bb0aca5036bc4f5a394`
- Trusted-CI correction: `6e38a8997891dd8fb8f8a956671d6f6d7447627e`
- Previously recorded production baseline: `78e6043442f9cbf7f1006c4da947539b3171d960`

Refresh these references.

Do not assume they remain current.

Do not restart work that has subsequently been completed.

### Workstream A — Trusted CI

Existing evidence:

- Trusted-CI run `49615328867` reported SUCCESS despite a failed Python test.
- Post-test application-path changes were detected but suppressed.
- A corrective branch already exists.

Required action:

Review and complete the existing correction.

Ensure mandatory failures, missing evidence, invalid manifests, source-integrity violations and mismatched SHAs fail closed.

Verify that trusted tooling tests the actual candidate application.

Run the necessary positive and negative controls.

Do not rebuild the CI architecture if the existing correction satisfies the requirements.

Exit criterion: authoritative CI conclusions accurately represent actual execution outcomes.

### Workstream B — Staging consistency

Existing evidence:

- Staging run `49615174763` deployed the IE Worker before UK deployment failed with Cloudflare error `10013`.

Required action:

Verify the current staging state.

Reuse existing recovery, release-ledger and rollback mechanisms.

Resolve the specific failure and establish a consistent IE/UK deployment.

Verify Worker versions, Pages versions, shared D1 schema and release identity.

Do not recreate staging infrastructure.

Exit criterion: successful, consistent staging deployment of the exact release candidate.

### Workstream C — Candidate security and privacy

Existing evidence:

- The maintenance candidate contains employer-folder authorisation changes.
- The change may also affect the interpretation of missing candidate anonymity values.

Required action:

Preserve the folder-security correction.

Prevent unrelated changes to existing candidate visibility policy.

Reuse existing security and tenant-isolation tests.

Add only missing regression tests necessary to establish correct behaviour.

Exit criterion: authorised access works, unauthorised access fails, and existing candidate privacy semantics are preserved.

### Workstream D — Acceptance matrix

Existing evidence:

- 97 registered cases.
- 93 pre-deployment cases.
- 4 production-only cases.
- Existing release policy and baseline safety cases.

Required action:

Reuse the current registry.

Reconcile case classifications, implementation status, evidence and required CI jobs.

Do not create another acceptance matrix.

Do not treat NOT-BUILT, BLOCKED or SKIPPED as PASS.

Do not request a blanket waiver.

Execute missing or invalidated mandatory tests.

Exit criterion: every applicable release requirement has a legitimate evidence-backed disposition.

### Workstream E — Nightly regression

Existing evidence:

- Nightly run `49673633158` failed.
- The token-rotation test incorrectly included installed Cloudflare SDK code.
- The performance job also failed, with its precise cause unresolved.

Required action:

Correct the test-discovery boundary without weakening the security test.

Investigate the performance failure using existing artifacts and commands.

Reuse the existing nightly workflow.

Exit criterion: reliable nightly regression and performance signals.

### Workstream F — Backup and recovery

Existing evidence:

- Backup run `49809409133` succeeded.
- Compressed backup size: 288,315,603 bytes.
- Upload capacity consumed: approximately 91.7%.

Required action:

Preserve the working backup mechanism.

Establish a supported capacity-safe upload solution before the existing limit is reached.

Reuse existing backup manifests, checksums and restoration tools.

Verify outstanding restore evidence and address actual recovery gaps.

Do not introduce an unapproved external data processor.

Exit criterion: recoverable backups with sufficient capacity and reliable failure detection.

### Workstream G — Customer release scope

Reuse existing maintenance changes and relevant approved implementations.

Verify exact requirements against the client emails.

Resolve outstanding specialist-branding, editor, mail, refresh and presentation issues using the smallest compatible changes.

Do not rewrite working features.

Exit criterion: release-specific acceptance evidence for every promised item.

---

## 8. ARCHITECTURAL ASSURANCE WITHOUT ARCHITECTURAL RESTART

Retain comprehensive coverage of:

- System design.
- Solution architecture.
- Application architecture.
- API contracts.
- Request routing.
- Authentication.
- Authorisation.
- Tenant isolation.
- Data models.
- Database migrations.
- Business algorithms.
- Job lifecycle.
- Employer credits.
- Candidate visibility.
- CV storage.
- Application delivery.
- Email integrations.
- External job feeds.
- Rendering and sanitisation.
- Cloudflare Workers, Pages, D1, R2 and Durable Objects.
- CI/CD.
- Release management.
- Backup and recovery.
- Monitoring.
- Supply-chain security.
- Performance.
- Privacy and data protection.

For each area, determine whether existing evidence is sufficient.

Investigate only:

1. Uncovered production-critical paths.
2. Changed components.
3. Contradictory evidence.
4. Previously identified unresolved defects.
5. Missing integration contracts.
6. Invalidated assumptions.
7. Newly discovered high-impact risks.

Maintain a record of areas not fully reviewed.

Do not claim exhaustive source assurance unless supported by an exhaustive review manifest.

Do not undertake an architectural rewrite unless a demonstrated requirement cannot be met safely by the current design.

Any proposed major redesign requires a separate architecture decision explaining:

- The demonstrated deficiency.
- Why incremental correction is insufficient.
- Alternatives considered.
- Migration and regression risk.
- Delivery impact.
- Required approval.

Do not introduce new technologies merely to imitate large technology companies.

---

## 9. TESTING STRATEGY: MAXIMISE REUSE, MINIMISE REDUNDANCY

Preserve the existing unit, integration, browser, security, migration, recovery and end-to-end suites.

Use impact-based testing during development.

For each change:

1. Identify affected components and downstream dependencies.
2. Run the smallest sufficient targeted test set.
3. Correct demonstrated failures.
4. Expand coverage to adjacent integration boundaries.
5. Execute mandatory complete release validation on the final immutable candidate.

Do not repeatedly execute an expensive full suite after every trivial edit when targeted testing is sufficient.

Do not bypass mandatory final release gates to save credits.

Reuse the existing synthetic test corpus where applicable.

Do not recreate equivalent fixtures.

Maintain independent verification of:

- API caller/callee compatibility.
- Authentication and permissions.
- Tenant isolation.
- IE/UK routing.
- Existing migrated data.
- Job lifecycle.
- Applications.
- CV access.
- Email delivery.
- Database integrity.
- Release recovery.

A previously passing test remains valuable evidence only within its demonstrated validity scope.

---

## 10. NON-REGRESSION CONTRACT

No change may silently weaken:

- Existing security guarantees.
- Candidate privacy.
- Employer permissions.
- Tenant isolation.
- Existing job and application behaviour.
- Migration compatibility.
- Release safeguards.
- Backup reliability.
- Rollback capability.
- Monitoring.
- Client-approved functionality.

Before replacing an existing component, demonstrate that its replacement preserves every required existing capability.

Prefer additive and reversible changes.

Do not discard completed work merely because another implementation appears cleaner.

Maintain explicit separation between:

- Defect correction.
- Required architectural improvement.
- Optional optimisation.
- Future technical debt.

Only the first two may enter the current critical delivery path when justified by evidence.

---

## 11. MULTI-LOCATION: CONTINUE THE EXISTING WORKSTREAM

Locate and reuse the existing multi-location design, branches, schema proposals, tests and implementation.

Do not restart discovery or design unless a specific unresolved architectural decision requires it.

Verify the existing design against:

- Canonical job identity.
- Multiple location relationships.
- UK/IE boundaries.
- Search and filtering.
- Employer editing.
- Application deduplication.
- Credit semantics.
- Feed integration.
- Existing single-location compatibility.
- Database migration safety.
- Rollback and recovery.
- Existing candidate and employer records.

Record the remaining gaps and complete them incrementally.

Keep this workstream isolated from the maintenance release until independently ready.

---

## 12. EXECUTION EFFICIENCY AND CREDIT MANAGEMENT

Treat engineering time, GitHub Actions consumption and Claude credits as constrained resources.

Avoid:

- Repeated repository-wide scans without a changed baseline.
- Repeatedly fetching unchanged source.
- Repeatedly analysing resolved incidents.
- Duplicate documentation.
- Duplicate implementations.
- Duplicate fixtures.
- Unnecessary branch creation.
- Uncontrolled workflow retries.
- Repeated full-suite execution during minor development edits.
- Large refactors unrelated to release eligibility.
- Repeated status reports that contain no new evidence.

Parallelise independent work where safe.

Avoid parallel modifications to the same files or release state.

Maintain one authoritative implementation and one evidence source for each component.

Persist meaningful progress so subsequent sessions can resume from the last verified checkpoint.

Do not claim credit savings unless actual usage data supports the claim.

---

## 13. MEASURABLE PROGRESS REPORTING

For each completed work package, report:

- Starting commit SHA.
- Ending commit SHA.
- Existing work reused.
- New work completed.
- Previously identified blockers closed.
- New blockers discovered.
- Tests executed.
- Tests passed, failed and skipped.
- Existing evidence reused.
- Release gates improved.
- Remaining production risks.
- Customer requirements advanced.

Track the following metrics cumulatively:

### M1 — Blocker closure rate

Verified blockers closed divided by the established blocker inventory.

Record newly discovered blockers separately rather than silently changing the denominator.

### M2 — Level 4 readiness

Total verified engineering-gate score out of 100.

### M3 — Reuse rate

Existing applicable engineering components reused divided by all existing applicable components encountered.

Target: maximise reuse without retaining demonstrated defects.

### M4 — Unnecessary rework

Count of completed, valid work packages recreated without an evidence-backed reason.

Target: zero.

### M5 — Regression count

Previously verified capabilities that become failed because of new changes.

Target: zero unresolved regressions.

### M6 — Client delivery coverage

Client requirements verified on staging divided by total requirements in the applicable release.

Track live verification separately.

### M7 — Release execution

Successful exact-candidate staging deployments, production promotions and post-deployment verifications.

Do not substitute commit counts, test counts or documentation volume for customer delivery progress.

---

## 14. VERSION CONTROL AND ACCOUNTABILITY

Preserve V1.0.0 and V1.1.0 in the existing engineering documentation structure.

Extend the existing changelog.

Record V1.1.0 as:

- Retains comprehensive architecture and engineering assurance.
- Replaces broad re-auditing with incremental gap closure.
- Introduces explicit reuse and non-regression rules.
- Introduces quantitative maturity gates.
- Introduces measurable blocker closure.
- Protects existing work completed since Sunday.
- Separates immediate release eligibility from longer-term engineering optimisation.

For future directive revisions, identify:

- What changed.
- Why it changed.
- Which evidence supports the change.
- Which completed work remains valid.
- Which evidence requires revalidation.
- Impact on delivery.

Never erase the history of earlier directives.

---

## 15. SAFETY AND AUTONOMY

You are authorised to perform source inspection, reversible engineering corrections, tests, safe branch pushes, pull requests, CI execution, documentation and authorised non-destructive staging operations.

Use existing permissions and established safeguards.

You are not authorised to:

- Deploy to production without explicit approval.
- Perform destructive production database operations.
- Rotate or replace credentials.
- Create new production credentials.
- Bypass release gates.
- Apply blanket test waivers.
- Force-push branches.
- Send real client emails.
- Introduce unapproved external data processors.
- Modify protected observation files.
- Expose candidate or employer personal data.

Protect approximately 95,000 migrated profiles and associated production records.

Keep `.claude/brain/eval/observations/*.jsonl` untouched and out of commits.

Continue autonomously until an actual operator-only decision is necessary.

Do not repeatedly ask for permission to perform already authorised routine engineering work.

---

## 16. REQUIRED EXECUTION SEQUENCE

### Step 1 — Resume

Read the existing progress records and refresh relevant GitHub and deployment state.

Identify what has already been completed.

Establish the current gate score and blocker inventory.

### Step 2 — Reuse

Map each outstanding requirement to its existing implementation.

Identify the smallest remaining correction.

### Step 3 — Resolve

Complete the existing trusted-CI correction, staging recovery, security regression correction and acceptance reconciliation.

Run independent operational corrections in parallel where safe.

### Step 4 — Validate

Execute targeted tests during development.

Run the mandatory release pipeline against the final immutable candidate.

Verify consistent staging and applicable recovery evidence.

### Step 5 — Deliver

Prepare Release A and Release B independently.

Request production approval when the relevant release satisfies all mandatory gates.

After approval, use the established production promotion and verification process.

### Step 6 — Advance

Continue the isolated multi-location workstream.

Record remaining Level 5 improvements separately.

Do not restart Steps 1–3 in every new session.

Resume from the last verified checkpoint unless relevant evidence has changed.

---

## 17. FINAL OUTPUT

Return an evidence-backed progress report containing:

### Engineering maturity

- Starting level.
- Current level.
- Starting gate score.
- Current gate score.
- Evidence supporting each improvement.
- Remaining gates.

### Existing work preserved

- Components reused.
- Completed work not repeated.
- Unnecessary rework count.
- Regressions introduced and resolved.

### Release progress

- Exact candidate SHA.
- Trusted tooling SHA.
- CI results.
- Staging results.
- Acceptance results.
- Security results.
- Recovery readiness.
- Production eligibility.

### Business progress

- Release A: verified requirements and outstanding blockers.
- Release B: verified requirements and outstanding blockers.
- Release C: architecture, implementation and validation progress.
- Separate candidate-removal status.

### Decision

Return one of:

**GO — REQUEST PRODUCTION APPROVAL**

**NO-GO — SPECIFIC MANDATORY BLOCKERS REMAIN**

For NO-GO, identify the exact remaining blockers, evidence, smallest corrective action and responsible party.

Do not report an architectural audit as a substitute for implementation.

Do not report a passing test suite as a substitute for a successful deployment.

Do not report a successful deployment as a substitute for verified customer functionality.

The objective is cumulative engineering progress.

Every execution must either close a known gap, produce necessary new evidence, deliver an approved requirement or identify a genuine blocker that prevents safe progress.

Do not repeat valid completed work.

Do not regress.

Move GreenJobs from Level 3 to Level 4 using the engineering investment already made.

**Directive version: GJ-CTO-RELEASE-V1.1.0**
