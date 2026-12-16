# GJ-CTO-RELEASE-V1.2.0

Received from the operator on 16 Dec 2026 (after V1.3.0, on request). Verbatim text follows.

```text
GREENJOBS ENGINEERING EXECUTION DIRECTIVE
Version: GJ-CTO-RELEASE-V1.2.0
Date: 16 December 2026
Predecessor: GJ-CTO-RELEASE-V1.1.0
Objective: Complete the existing release architecture, integrate validated corrections, eliminate unnecessary CI expenditure and deliver the committed customer releases.
This is an incremental amendment to V1.1.0.
All existing architecture assurance, non-regression, evidence, privacy, security and production-approval requirements remain binding.
Do not restart the project, recreate existing engineering mechanisms or repeat valid completed work.
1. CURRENT VERIFIED CHECKPOINT
The latest independently retrieved GitHub state is:

* Main: 9df6b6586ebbc2d76622ebac7d118d90c0459b27.
* Maintenance candidate: 11216ec51def375cddd7d380642caf137c0519c4.
* Trusted-CI correction: 2af88bca4878cb2ac06042d568838418c8806bc3.
* Nightly correction: 0e9d18a91e1d583c7da6fe00593f5596b682a8be.
* Backup correction: ad58ab46e94855a3a4b5aafc4852ff959e53106c.
* Engineering register: 7d54446879efdb758b62d4710553647d69fa582e.

PRs #79, #80, #81, #82, #83 and #84 remain open and draft.
Refresh these references only where necessary.
Do not perform another comprehensive historical repository audit.
Continue from the existing V1.1.0 register.
2. P0 — GITHUB ACTIONS FINANCIAL AVAILABILITY
The latest three standard CI runs failed:

* 49830528622
* 49830692062
* 49831541092

The recorded annotation identifies an account payment or spending-limit problem.
Do not classify these failures as application regressions.
Do not modify application code to resolve billing failures.
Do not dispatch repeated CI attempts while billing remains blocked.
Do not generate documentation-only commits that unnecessarily trigger additional expensive CI.
Continue safe local engineering and read-only investigation while waiting for the operator to restore billing.
Do not change spending limits or payment settings yourself.
Once billing is restored, verify runner availability using the smallest appropriate existing workflow or job.
Do not launch all pending workflows simultaneously.
3. IMPLEMENT CI COST GOVERNANCE
The latest repository history contains 17 GreenJobs workflow executions between approximately 14:57 and 16:21 CET.
Investigate their actual job durations, trigger reasons and overlapping execution coverage.
Extend the existing operational register with:

* Workflow.
* Run ID.
* Trigger.
* Candidate or tooling SHA.
* Runner duration.
* Test scope.
* Whether execution was mandatory.
* Whether equivalent evidence already existed.
* Whether the run was superseded.
* Actual billed usage, where accessible.

Do not infer dollar expenditure from workflow count alone.
Identify avoidable duplicate executions.
Review:

* Push and pull-request trigger overlap.
* Documentation-only changes.
* Automatic staging attempts on unauthorised SHAs.
* Obsolete candidate executions.
* Superseded branch runs.
* Repeated full-suite testing during development.
* Dependency caching.
* Test setup overhead.
* Repeated artifact generation.
* Workflow concurrency.

Implement the smallest safe corrections where justified.
Do not cancel active deployment, migration, backup or recovery operations indiscriminately.
Do not weaken mandatory checks.
If a required workflow is intentionally avoided for a documentation-only change, ensure the required-check policy still receives a legitimate, auditable disposition.
Retain full mandatory verification for the final release candidate.
The objective is zero unnecessary duplicate executions, not zero CI expenditure.
Treat Actions availability as an operational dependency for release, backup and monitoring.
4. INTEGRATE EXISTING CORRECTIVE WORK
Do not create alternative implementations of PRs #81–#84.
Review the complete current diffs and dependency relationships.
Prepare an explicit integration order.
PR #81 — Backup capacity
Reuse the existing capacity-safe upload implementation.
Verify:

* Backup integrity.
* Manifest and checksum handling.
* Interrupted upload recovery.
* Retention.
* Restore compatibility.
* Approved storage boundaries.
* Existing backup compatibility.

Distinguish synthetic restoration tests from an actual authorised operational restore.
Do not perform destructive production restoration.
PR #82 — Nightly regression
Branch nightly run 49813969474 succeeded.
Preserve that work.
Confirm the security scan remains effective for first-party scripts and excludes third-party dependency contamination appropriately.
Review the performance reporting correction.
After authorised integration, verify the scheduled or explicitly dispatched nightly workflow on main.
Do not rerun the entire historical investigation.
PR #83 — Candidate authorisation
This PR authorises 11216ec.
Verify the exact allowlist diff and confirm that the candidate remains relevant.
Do not merge or stage an obsolete candidate if R19 resolution changes its SHA.
Staging authorisation does not constitute production approval.
PR #84 — Trusted CI
The experimental correction has demonstrated different outcomes for positive and failing candidates.
Do not redesign it.
Complete its integration into the authoritative staging and promotion paths.
PR #80
This authorises the superseded 3f5e336 candidate.
Do not merge it as the current maintenance release.
PR #79
Continue updating the existing engineering and release register.
Do not create another tracker.
Batch documentation changes where appropriate to avoid unnecessary CI triggers.
5. COMPLETE THE TRUSTED-CI ARCHITECTURE
Preserve the evidence from:

* 49817386363: initial verifier failure.
* 49821977707: final candidate rejected.
* 49825292508: positive control succeeded.

The log-reading correction is in 2af88bca.
The worker reports 11 successful negative controls.
Verify the actual individual control evidence before declaring the mechanism fully accepted.
The remaining task is integration, not another implementation.
Trace the complete contract:
Candidate → trusted test execution → structured reports → authoritative verifier → staging deployment gate → acceptance evidence → production eligibility gate.
Verify:

* Exact application SHA.
* Exact tooling SHA.
* Workflow run and attempt identity.
* Artifact integrity.
* Actual test exit codes.
* Report completeness.
* Mandatory suite results.
* Overlay integrity.
* Staging evidence consumption.
* Production evidence consumption.
* Freshness and replay protection.

Resolve the reported incompatibility between the stricter verifier and the staging workflow before declaring PR #84 ready.
Verify the production promotion consumer as well.
Do not fix one component while leaving its downstream caller incompatible.
After integration, obtain one authoritative successful execution from main and the required negative-control evidence.
Reuse valid prior evidence where the source and execution contract remain applicable.
6. RESOLVE R19 AS A SECURITY AND PRODUCT CONTRACT
The final candidate 11216ec preserves the existing production visibility interpretation.
Main's trusted security tests reportedly reject four visibility cases.
Do not delete, weaken or change these tests simply to obtain a passing release.
For each failing test, establish:

* Exact test identifier.
* Expected behaviour.
* Actual behaviour.
* Production baseline behaviour.
* Candidate behaviour.
* Relevant privacy requirement.
* Applicable client-approved product policy.
* Effect on migrated profiles.
* Employer-access implications.
* Folder-security implications.
* Cross-site and tenant implications.

Determine whether the stricter visibility rule is a required privacy protection or an unapproved product-policy change.
Present one consolidated operator decision with evidence.
Do not request an uninformed choice between four failing tests and a passing build.
Preserve P2-17 and P2-18 protections.
Do not expose real candidate information.
If a production aggregate is required, use an approved read-only mechanism and return only necessary non-identifying counts.
Do not perform production writes.
Once the policy is established, align implementation and tests with that policy and verify legitimate and unauthorised access.
Any application change requires a new immutable candidate identity and appropriate release validation.
7. RECONCILE THE EXISTING 97-CASE ACCEPTANCE REGISTRY
The latest reported classification is:

* 33 automatically runnable on staging.
* 4 identity-dependent.
* 9 NOT-BUILT.
* 4 production-only.
* 47 without an automated verifier.

Validate the counts against the existing registry.
Do not recreate the registry.
For each case, establish:

* Required or non-blocking status.
* Applicable release capability.
* Existing implementation.
* Existing verification evidence.
* Evidence validity.
* Direct and transitive impact.
* Remaining verification requirement.

Do not build 47 new end-to-end tests merely because 47 cases lack an automated verifier.
Use existing capability evidence where the policy legitimately permits it.
Do not substitute unrelated unit tests for an actual missing integration contract.
Five required NOT-BUILT cases
Prepare individual dispositions for:

* J1-COMPANY-004
* J1-ACCOUNTS-003
* J1-ACCOUNTS-004
* J1-ACCOUNTS-005
* J1-ACCOUNTS-006

For each, demonstrate baseline and candidate behaviour, release relevance, security implications and whether a case-specific carried-baseline classification is justified.
Do not introduce blanket waivers.
Do not classify absent functionality as PASS.
Identity-dependent cases
Prepare one consolidated request for the minimum authorised staging identity access required.
Explain precisely which cases need staff access and which need non-staff Access login.
Do not request credentials in chat.
Do not create or rotate credentials without authorisation.
Corpus-dependent tests
Do not request approval to declare mandatory skips merely to release.
Reuse the existing synthetic-corpus work where it provides equivalent coverage.
Identify any residual coverage limitation explicitly.
8. RECOVER STAGING AND COMPLETE INTEGRATION
Staging was previously left with mixed IE and UK Worker versions.
Verify its current state using read-only diagnostics.
Reuse the existing recovery mechanisms.
Confirm:

* Active IE Worker.
* Active UK Worker.
* Pages versions.
* Shared D1 migration state.
* Release ledger.
* Lock state.
* Known-good recovery targets.
* Environment and service-binding consistency.

Do not recreate staging.
Do not wipe staging data indiscriminately.
Do not blindly retry Cloudflare deployments.
Correct only the remaining demonstrated failure modes.
Once the final candidate, trusted tooling, authorisation and staging state are consistent, execute the mandatory staging release pipeline.
Avoid multiple deployments of intermediate candidates unless necessary to resolve a specific technical blocker.
9. PROTECT THE CLIENT DELIVERY DATES
The sent email of 15 December establishes:
21 December: presentation corrections, LinkedIn, B Corp, approved wording, specialist logos and typography.
23 December: editor formatting, employer application emails, employer email access, refresh corrections and remaining functional changes.
7 January: multi-location job posting and associated database and cross-site management changes.
These are hard external commitments.
Maintain the existing release scopes.
Do not introduce unfinished multi-location architecture into the maintenance releases.
Do not silently defer specialist board logos.
Track the 13 client requirements already identified in the existing register.
For every item, distinguish:

* Implemented.
* Locally verified.
* CI verified.
* Staging verified.
* Production verified.

The latest reported staging verification is 0/13.
Moving that metric forward is now a primary delivery objective.
Proposed internal checkpoints:

* 17 December: billing and R19 resolved; integration PRs reviewed.
* 18 December: trusted CI integrated; staging consistent.
* 19 December: presentation acceptance complete.
* 20 December: presentation release eligible for authorised production delivery.
* 22 December: functional release eligible for authorised production delivery.
* 4 January: multi-location staging and migration rehearsal complete.

Treat these as planning targets, not fabricated guarantees.
Escalate specific deadline risks early.
Do not send revised client commitments without operator approval.
10. MAINTAIN ATOMIC ARCHITECTURAL ASSURANCE
Retain the V1.0.0 and V1.1.0 coverage requirements.
Use the existing source inventory and engineering register.
For each active component, maintain:

* Source identity.
* Architecture role.
* Upstream dependencies.
* Downstream consumers.
* API or data contract.
* Security boundary.
* Runtime environment.
* Failure modes.
* Existing tests.
* Execution evidence.
* Remaining gap.

Review changes and missing production-critical coverage.
Do not repeat verified reviews of unchanged components.
Do not declare a subsystem complete solely because its individual tests pass.
Verify its actual integration boundaries.
Cover routing, authentication, authorisation, business algorithms, data integrity, application delivery, external services, build, deployment, backup, recovery and monitoring.
Preserve all valid prior engineering work.
11. FREEZE THE PROGRESS MEASUREMENT
The previous provisional score was 55/100.
The stricter recalibrated baseline was 35/100.
The latest reported score is 40/100.
Do not treat these as directly comparable without documenting the scoring change.
Freeze the ten-gate rubric now.
Maintain separate metrics for:

* Implementation maturity.
* Verified operational readiness.
* Current release eligibility.
* Client delivery coverage.
* External blockers.

A billing outage affects operational availability. It does not erase previously completed engineering.
A new finding may invalidate prior assurance, but must not be confused with a newly introduced regression.
For each gate improvement, identify the exact evidence.
Track unnecessary rework separately.
Do not increase scores because documents, commits or additional branches were created.
12. EXECUTION ORDER
While billing is blocked:

* Resolve the R19 decision package.
* Review existing integration PRs.
* Verify the trusted-CI consumer contracts.
* Reconcile acceptance evidence.
* Prepare the smallest safe staging recovery.
* Continue local customer-feature verification.
* Complete CI cost analysis.

After billing is restored:

1. Confirm runner availability.
2. Complete targeted validation of the existing corrective PRs.
3. Obtain required integration approvals in dependency order.
4. Establish the final candidate and tooling identity.
5. Reconcile staging.
6. Execute mandatory trusted CI and release validation.
7. Complete customer-facing staging acceptance.
8. Request production approval only when eligible.

Do not initiate another architecture redesign.
Do not repeat the Sunday-to-Wednesday engineering work.
13. OPERATOR DECISIONS
Consolidate genuine operator-only decisions into one evidence-backed request.
Include:

* Billing restoration.
* R19 privacy/product contract.
* Individual NOT-BUILT dispositions.
* Minimum staging identity access.
* Corrective PR integration approvals.
* Production approval when eligible.

Do not request approval for actions already authorised.
Do not request a blanket security or testing waiver.
14. SAFETY BOUNDARIES
All previous restrictions remain binding.
No unauthorised production deployment, destructive data operation, credential rotation, real customer email, gate bypass, force push, unapproved data processor or protected observation-file modification.
Protect the approximately 95,000 migrated profiles and all associated accounts, jobs, applications and permissions.
15. REQUIRED NEXT REPORT
Report only meaningful changes since the existing checkpoint:

* Corrective PRs integrated or ready.
* Blockers closed.
* Existing work reused.
* New execution evidence.
* CI usage and avoidable duplication.
* Trusted-CI integration status.
* R19 disposition.
* Staging consistency.
* Acceptance coverage.
* Client items verified out of 13.
* Remaining operator decisions.
* Current Level 4 readiness.
* GO or NO-GO.

Preserve V1.2.0 and its changelog in the existing directive history.
Do not repeatedly push documentation while billing is unavailable.
Do not repeat status messages when nothing has changed.
The objective is to convert existing engineering investment into successful integration, reliable release execution and verified customer delivery.
Continue from the current checkpoint. Do not restart.
Directive: GJ-CTO-RELEASE-V1.2.0
```
