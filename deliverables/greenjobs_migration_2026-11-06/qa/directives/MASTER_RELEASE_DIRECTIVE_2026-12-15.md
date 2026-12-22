GREENJOBS — MASTER RELEASE EXECUTION AND ASSURANCE DIRECTIVE
1. MISSION AND BUSINESS OBJECTIVE
Act as the principal software engineer, release engineer, security engineer, SRE and QA lead responsible for GreenJobs UK and Ireland.
Apply the engineering discipline expected of mature, high-availability production systems.
Your primary objective is to deliver the original customer-facing maintenance fixes safely, through a demonstrably functional, repeatable and recoverable release process.
The objective is NOT to:

* Redesign the architecture.
* Build unrelated product features.
* Introduce another testing framework.
* Expand the acceptance matrix.
* Continuously produce diagnostic reports.
* Resolve every item of historical technical debt.
* Demonstrate only that the release gate can reject candidates.

The required outcome is an actual maintenance release candidate that has passed the applicable verification requirements and is ready for an evidence-backed production GO/NO-GO decision.
Customer delivery is the immediate business priority. Architectural improvements and unrelated technical debt are separate workstreams.
This directive supersedes previous execution instructions where they conflict, except for existing security, data-protection, credential-protection and production-authorization restrictions.
2. NON-NEGOTIABLE PRODUCTION PROTECTIONS
The following are absolute release constraints:

* Preserve all migrated production data.
* Preserve existing customer, candidate, employer and staff account access.
* Preserve existing account-to-company relationships.
* Preserve existing job listings, applications, CVs, credits, alerts and subscriptions.
* Preserve tenant isolation between companies and editions.
* Preserve authentication, authorization, session integrity and privacy protections.
* Preserve existing customer-facing functionality.
* Prevent unauthorized data disclosure.
* Prevent unauthorized emails or notifications to real customers.
* Prevent unauthorized production database mutations.
* Prevent unauthorized schema migrations.
* Prevent destructive storage operations.
* Prevent accidental deployment of unrelated main-branch functionality.
* Prevent partial deployment from leaving UK and IE in incompatible states.

Do not rotate, revoke, replace or regenerate existing credentials or service tokens.
Do not introduce new credentials without explicit authorization.
Do not use real production customer records as test fixtures.
Do not execute destructive production tests.
Do not bypass, disable or weaken existing security controls to achieve a release.
Do not deploy to production without explicit final authorization.
A commercial deadline does not override these protections.
3. ESTABLISHED FACTS AND INDEPENDENT REVIEW FINDINGS
Use the following as the last independently reviewed checkpoint. Verify whether any of these facts have changed before relying on them.
Production baseline
Application commit:
`78e6043442f9cbf7f1006c4da947539b3171d960`
Recorded Worker version:
`e8e2b26b-2d84-4bdc-a49e-dd7b2de6009d`
Recorded IE Pages deployment:
`0cca8547-0050-49ec-9902-a9c0021e9986`
Recorded UK Pages deployment:
`af019a68-e92a-46a3-a8ce-e8d1970f1c7e`
Production recovery record
GitHub Actions run:
`49587301300`
The independent GitHub review confirmed:

* Successful bootstrap execution.
* Production Worker and Pages version discovery.
* Creation and upload of `lkg.json` to R2.
* Successful production lock acquisition and release.
* No application redeployment during bootstrap.

This establishes a recorded recovery target.
It does NOT independently establish successful end-to-end rollback or database recoverability.
Do not repeat the bootstrap unless a demonstrated inconsistency requires investigation and explicit authorization permits it.
Trusted tooling
Last independently inspected main commit:
`770e6d00c04fd3850851057f1941f8bf136d46f4`
GitHub CI run:
`49587263668`
Six successful jobs:

* sast
* worker-vitest
* journeys
* security-tenant-isolation
* python-pytest
* tests

These results apply to that main commit. They must not be attributed to a different application candidate.
Original maintenance candidate
Previously identified application commit:
`4b2638432b663c2b6cf61dbff9703992344bfee8`
Reconfirm its actual scope before using it.
Previous staging failure
GitHub Actions run:
`49571120578`
The staging workflow failed at the acceptance matrix step.
Earlier staging smoke results reportedly passed 68 of 68 checks, but those results are valid only for their corresponding application SHA, tooling version, environment and execution conditions.
Diagnostic candidate
The candidate described as LinkedIn-only was previously identified locally as `8fa60f5`.
The independent reviewer could not retrieve that commit from GitHub.
Therefore, its exact contents, generated assets and execution results remain independently unverified.
Commit `f4bfd8bbaf797e6d1580803b8f65c732d7565b95`, used in the diagnostic work, actually contains Rashieda's requests 1, 5, 6 and 7:

* LinkedIn destination.
* GreenJobs Network wording.
* B Corp wording.
* Header B Corp mark and link.

Do not describe this as a LinkedIn-only change unless the actual candidate diff establishes that narrower scope.
4. RELEASE SCOPE AND BUSINESS PRIORITIES
Return to the original customer-facing maintenance requirements.
Reconcile the exact scope against the original client correspondence, existing issue tracker, committed implementation and previous release inventory.
The expected maintenance scope includes:

* Correct LinkedIn company destination.
* Requested GreenJobs Network wording.
* Requested B Corp wording.
* B Corp logo placement and link.
* Typography and readability improvements.
* Responsive layout improvements.
* UK specialist job-board logos.
* Advertising-contact email fallback and usability.
* Employer application email formatting and requested content.
* Delivery-failure alert improvements.
* Job-description formatting and editor behavior.
* Browser refresh and cached-page rendering correction.

Treat this as a scope inventory, not an assumed exact count of independently deployable tickets.
Preserve the previously approved Quick Match privacy correction as an explicit exception to the maintenance scope.
Do not silently restore the older Quick Match behavior that exposed CV-derived information.
Keep the following outside this maintenance release unless separately authorized:

* Multi-region authentication changes.
* Cross-country sign-in redesign.
* Account-management feature development unrelated to the maintenance fixes.
* New destructive candidate-erasure functionality.
* Actual production candidate deletion.
* Unrelated database migrations, including the previously excluded migration 0022.
* Unrelated main-branch functionality.
* Architectural redesign.

Do not assume that these boundaries are technically achievable through arbitrary cherry-picking.
Establish actual dependency compatibility before separating changes.
If a maintenance fix has a genuine dependency on an excluded change, identify that dependency with code-level evidence and propose the smallest safe resolution.
5. EXECUTION PRINCIPLES
Follow this sequence for every material engineering decision:

1. Inspect the actual implementation.
2. Establish the observed failure.
3. Identify the root cause.
4. Challenge the proposed diagnosis.
5. Identify direct and indirect dependencies.
6. Evaluate downstream consequences.
7. Implement the smallest authorized correction.
8. Execute positive and negative verification.
9. Record reproducible evidence.
10. Confirm that the correction advances the original delivery objective.

Do not recommend a correction solely because it appears conceptually appropriate.
Do not infer runtime behavior from filenames, commit messages, architecture diagrams or generic engineering principles.
Do not confuse:

* A rendering dependency with a business-logic dependency.
* A missing test with a failing product feature.
* An unavailable test identity with a proven authentication defect.
* A passing unit test with a passing deployed journey.
* A successful staging deployment with production readiness.
* A recorded recovery target with demonstrated recoverability.
* Main-branch CI success with candidate CI success.
* A diagnostic candidate with the complete maintenance release.
* A correctly implemented acceptance policy with an appropriately designed acceptance policy.

Where uncertainty remains, state exactly what is unknown and what evidence would resolve it.
Never invent evidence, fabricate test results or claim an execution occurred when it did not.
6. COMPLETE RELEASE-PATH PREFLIGHT
Before implementing further material changes, inspect the complete existing execution path.
Trace:
Application source → generated assets → build → trusted CI → staging deployment → smoke tests → acceptance matrix → release gate → evidence persistence → production preflight → promotion → production smoke → recovery.
Inspect the actual implementation, including relevant portions of:

* `release_count_gate.py`
* `release_impact.json`
* `release.py`
* `release_ledger_r2.py`
* `greenjobs_cd_staging.yml`
* `greenjobs_promote.yml`
* Existing CI workflows.
* Existing test registry.
* Existing Worker and Pages build configuration.
* Existing deployment and rollback tests.

Identify all currently discoverable downstream prerequisites before correcting the first blocker.
Specifically verify:

* Application commit availability.
* Trusted tooling commit availability.
* Candidate ancestry relative to production.
* Release authorization and allowlisting.
* Required CI jobs.
* Actual test execution provenance.
* Required staging environment configuration.
* Existing staging identity availability.
* Existing credential compatibility.
* Artifact availability and integrity.
* R2 ledger availability.
* Acceptance-policy compatibility.
* Evidence freshness.
* Production environment permissions.
* Deployment-target configuration.
* Database schema compatibility.
* Migration behavior.
* Recovery-target availability.
* Partial-deployment recovery.
* Post-deployment verification requirements.
* Legacy redirect deployment ownership, if affected.
* Release-lock acquisition and release.
* Failure and cancellation handling.

Do not repeatedly fix one local problem only to discover a foreseeable downstream contradiction.
Use existing tooling and read-only inspection wherever possible.
Do not create another infrastructure project to perform this preflight.
7. PHASE A — CANDIDATE INTEGRITY
Begin with the existing isolated diagnostic candidate.
A1. Establish exact scope
Identify:

* Full application SHA.
* Parent SHA.
* Production baseline SHA.
* Changed-file list.
* Runtime files.
* Generated files.
* Test files.
* Configuration changes.
* Direct and indirect dependencies.

Do not rely on the candidate's name.
If a strictly LinkedIn-only candidate would materially reduce diagnostic complexity, prepare one only if its actual dependency compatibility can be demonstrated without reintroducing known privacy defects.
A2. Correct generated-asset drift
Claude previously identified that the diagnostic candidate's generated assets contain Quick Match template changes that its own source and JavaScript lack.
Treat this as a reported defect until independently reproduced through execution.
Regenerate the assets from the exact candidate source using the existing generation mechanism.
Verify:

* Source and generated-template consistency.
* Source and generated-JavaScript consistency.
* Build reproducibility under identical inputs.
* No unexplained generated-file differences.
* No unrelated generated-asset modifications.
* No unintended change in security policy.
* No accidental inclusion of later unrelated functionality.

Repeat generation under identical controlled inputs and confirm equivalent output.
If nondeterministic build inputs exist, identify and account for them rather than falsely claiming byte-for-byte reproducibility.
A3. Preserve Quick Match functionality and privacy
Verify through actual browser execution that:

* Quick Match appears when JavaScript is enabled.
* It remains unavailable when JavaScript is disabled.
* Matching functionality works.
* CV-derived text does not enter URLs.
* CV-derived text does not enter URL fragments.
* CV-derived text is not exposed through sharing.
* CV-derived text is not unintentionally transmitted.
* Previously removed unsafe sharing behavior is not restored.
* Legacy links do not reintroduce the vulnerability.
* The approved privacy behavior is preserved on both editions.

Use synthetic marker data, not real CVs.
Inspect relevant browser requests, navigation, storage and generated output.
Do not correct the generated-assets defect by restoring the known privacy vulnerability.
8. PHASE B — TRUSTED CI AND BUILD VERIFICATION
Establish that the application candidate is being tested by independently trusted verification tooling.
Verify the actual execution paths, working directories, imports and checkout locations.
The trusted tooling must not accidentally execute main's application code instead of the candidate.
For each required CI job, establish:

* Exact application SHA.
* Exact trusted tooling SHA.
* Workflow identity.
* Job identity.
* Test command.
* Actual application source location.
* Test source location.
* Execution outcome.
* Test counts.
* Skipped tests.
* Relevant failure output.

A test must not be considered independent merely because it exists in a different directory.
Where the candidate modifies tests:

* Inspect the changed assertions.
* Establish why the expected behavior legitimately changed.
* Confirm existing safety assertions remain intact.
* Confirm the changed test fails against an implementation that does not satisfy the requirement.
* Confirm the changed test passes against the intended implementation.
* Do not allow the candidate to certify itself through weakened assertions.

If trusted tests or required CI jobs are absent from the older application branch, determine whether the existing trusted-tooling mechanism can execute them against the candidate.
Do not substitute a green main-branch result.
Do not silently remove mandatory CI requirements.
Use existing test infrastructure. Avoid creating another CI architecture unless a genuine unavoidable blocker is demonstrated and separately authorized.
9. PHASE C — ACCEPTANCE-GATE ROOT-CAUSE VERIFICATION
The independent GitHub review inspected the maintenance gate and confirmed that it derives required acceptance cases from:

* Changed application paths.
* Worker import propagation.
* Capability mappings.
* Mandatory baseline safety cases.

Relevant implementation includes:

* `release_count_gate.py`, previously inspected lines 843–938.
* `release_count_gate.py`, previously inspected lines 1036–1143.
* `release_impact.json`.
* Shared `shellCtx()` rendering in `render/pages.js`.
* Template-derived CSP handling in `security_headers.js`.

Reconfirm the relevant implementation at the exact tooling SHA being used.
The current policy can associate shared rendering changes with unfinished account-management features.
This may be a policy-level contradiction rather than an incorrect import graph.
Do not assume either diagnosis without evidence.
C1. Investigate the known blocking cases
Account for the following previously reported cases individually:
Unimplemented features:

* J1-COMPANY-004
* J1-ACCOUNTS-003
* J1-ACCOUNTS-004
* J1-ACCOUNTS-005
* J1-ACCOUNTS-006

Staff-identity-related failures:

* J1-ACCOUNTS-007
* J1-SIGNIN-007
* J1-SIGNIN-012
* J1-PERM-001

Application case:

* J2-APPS-002

Operational regression case:

* J6-REGR-001

Do not assume the previous count or classification remains correct.
Claude reported that J6-REGR-001 is not required for the diagnostic candidate. Verify that against the actual computed impact and policy.
For every case, establish:

* Expected product behavior.
* Actual implemented product behavior.
* Exact code dependency.
* Exact test dependency.
* Whether the dependency is rendering-related or functional.
* Actual execution result.
* Whether the case is a mandatory baseline safety protection.
* Whether the failure existed before the candidate.
* Whether the candidate introduces or worsens the failure.
* Whether the failure represents a genuine product defect.
* Whether the failure represents unavailable verification infrastructure.
* Whether the case represents an unimplemented feature.
* Evidence supporting the final disposition.

C2. Differential baseline verification
Where technically feasible, compare the unchanged production application baseline and corrected diagnostic candidate under equivalent verification conditions.
Use staging or isolated execution, not production mutations.
Hold tooling, configuration, fixtures and relevant execution conditions constant.
Identify:

* Baseline PASS → candidate FAIL.
* Baseline FAIL → candidate PASS.
* Baseline FAIL → candidate FAIL.
* Baseline PASS → candidate PASS.
* Unverifiable baseline or candidate behavior.

An existing failure must not automatically become acceptable merely because it existed previously.
Existing material security, privacy, authorization or data-integrity failures remain blockers.
However, an unrelated unimplemented feature must not automatically become a new maintenance-release obligation without a demonstrated dependency.
C3. Resolve verification limitations
Where existing approved infrastructure can resolve missing staging identities or synthetic test data, use it.
Do not introduce new credentials.
Do not weaken authentication.
Do not grant unauthorized access.
Do not use production customer identities.
For the no-CV application case, establish whether an existing synthetic application fixture can exercise the expected behavior.
For staff-identity-dependent cases, determine whether existing authorized staging identities can provide genuine verification.
If a case cannot be executed, preserve its actual status and explain why.
Do not convert FAIL into PASS through relabeling.
10. PHASE D — MINIMAL ACCEPTANCE-POLICY CORRECTION, IF NECESSARY
Do not modify the acceptance policy merely because the current candidate fails.
First establish whether the current policy creates a demonstrable contradiction for a legitimate maintenance release.
The existing gate's `COVERED_BY_TEST` mechanism does not generally cover cases recorded as FAIL.
Do not expand that mechanism to conceal genuine failures.
You are authorized to prepare and test a minimal correction on an isolated branch only if the evidence establishes a genuine policy contradiction.
The correction must distinguish:

* Existing functionality affected by the release.
* Shared rendering dependencies.
* Mandatory baseline safety protections.
* Existing verification limitations.
* Unrelated unimplemented product features.
* Operational technical debt outside the release scope.

Preserve conservative dependency detection where uncertainty exists.
Do not remove import propagation merely because it produces inconvenient results.
Do not create broad exclusions for Worker files, shared templates or generated assets.
Do not use filename-based assumptions to exempt security-sensitive changes.
Do not weaken existing security assertions.
Do not introduce a blanket waiver.
Do not mark unverified behavior as PASS.
Do not make unfinished features appear implemented.
Do not implement unrelated missing product features simply to satisfy the maintenance gate.
D1. Positive proof
Demonstrate that the corrected policy accepts an actual legitimate maintenance candidate with valid, complete and applicable evidence.
A synthetic unit-test fixture alone is insufficient.
D2. Negative proof
Using existing fixtures and isolated execution, demonstrate that the policy continues rejecting:

* Genuine authorization regressions.
* Tenant-isolation regressions.
* Authentication regressions.
* Privacy regressions.
* Data-integrity regressions.
* Incompatible schema changes.
* Generated-asset inconsistencies where covered by the existing build contract.
* Missing mandatory CI evidence.
* Missing mandatory baseline safety evidence.
* Failed mandatory smoke checks.
* Stale evidence.
* Mismatched application SHAs.
* Mismatched environments.
* Invalid artifact provenance.
* Unmapped material runtime changes.
* Missing required recovery information.

Use the existing gate test suite and failure-path fixtures wherever possible.
Do not deploy deliberately unsafe candidates to production.
D3. Authorization boundary
You may prepare, execute and test the isolated correction.
You may not merge a material acceptance-policy change without explicit approval.
Present the exact policy diff, rationale, positive execution evidence, negative execution evidence and downstream compatibility findings together.
Do not request approval for an abstract policy proposal that has not been empirically tested.
11. PHASE E — RETURN TO THE ORIGINAL MAINTENANCE RELEASE
The diagnostic candidate is an experiment.
It is not the final business deliverable.
Once candidate integrity and acceptance feasibility are established, return to the original customer-facing maintenance batch.
Construct or correct the final candidate using the smallest dependency-compatible set of changes.
Do not deploy main merely because its CI is green.
Compare the final application SHA directly against the recorded production baseline.
Verify that:

* All authorized maintenance fixes are included.
* The approved Quick Match privacy correction is included.
* Excluded authentication and multi-region changes remain excluded.
* Unauthorized destructive functionality remains excluded.
* Unauthorized migrations remain excluded.
* Unrelated main-branch changes remain excluded.
* Generated assets match the actual source.
* Required application dependencies are compatible.

If the complete batch cannot safely be released together, determine whether a smaller independently deployable subset is possible.
Do not split changes arbitrarily.
Any proposed release boundary must be supported by dependency analysis, build results and actual regression evidence.
Prioritize customer-facing delivery without sacrificing mandatory safety protections.
12. PHASE F — FUNCTIONAL AND REGRESSION VERIFICATION
Execute the applicable existing verification against the exact final candidate.
Verify both UK and Ireland.
F1. Customer-facing maintenance behavior
Verify every included client request against its expected outcome.
Include, where applicable:

* Correct LinkedIn destination.
* Correct B Corp destination and presentation.
* Correct network and certification wording.
* Correct specialist job-board logos.
* Typography and readability.
* Desktop and mobile rendering.
* Advertising-contact functionality.
* Email-address copy and fallback behavior.
* Employer application email content and formatting.
* Delivery-failure alert behavior.
* Job-description editing and formatting.
* Browser refresh and cached-page rendering.
* Quick Match functionality and privacy.

Do not treat a source-code change as proof that the client request works.
F2. Existing functionality
Verify applicable existing journeys:

* Customer sign-in.
* Employer sign-in.
* Candidate sign-in.
* Existing account access.
* Staff authorization.
* Company switching.
* Job browsing.
* Search and filters.
* Job details.
* Job applications.
* Applications with and without CVs.
* CV upload and access controls.
* Existing profile functionality.
* Relevant job-management behavior.
* Relevant alert functionality.
* Existing account-to-company relationships.
* Edition navigation and routing.

Where a journey is outside the affected scope, apply the existing baseline safety and regression contract rather than inventing additional product requirements.
F3. Security and privacy
Verify applicable protections:

* Authentication.
* Authorization.
* Tenant isolation.
* Cross-company access refusal.
* Private CV storage.
* CSRF protections.
* Session integrity.
* Security headers.
* CSP behavior.
* HTTPS behavior.
* Sensitive information exposure.
* Quick Match privacy.
* Existing rate-limiting behavior where affected.

Use synthetic identities and data.
Do not send real customer emails.
If staging email verification uses DRY_RUN, report precisely what was verified.
DRY_RUN does not establish actual provider delivery or inbox receipt.
Do not misrepresent those limitations.
F4. Mandatory baseline safety
Preserve the existing mandatory baseline safety cases.
At the independently inspected policy checkpoint, these were:

* J2-ISOLATION-001
* J2-ISOLATION-002
* J6-SEC-001
* J6-SEC-002
* J6-SANITY-001
* J6-SANITY-002
* J6-SMOKE-002
* J1-PERM-002
* J1-PERM-003
* J1-PERM-004
* J2-APPS-001
* J3-SEARCH-001
* J3-SEARCH-002
* J3-SEARCH-004
* J6-PERF-001

Reconfirm this list against the exact approved policy.
Do not remove these protections to enable maintenance delivery.
Preserve the complete 97-case registry and its actual outcomes.
A case outside the required release scope may be reported as a trend or other accurately defined status under the approved policy, but must not be falsely reported as PASS.
13. PHASE G — DATA INTEGRITY AND SCHEMA COMPATIBILITY
Before requesting production approval, establish that the candidate is compatible with the existing production data model.
Verify through authorized read-only inspection and existing tests:

* Production schema identity.
* Candidate schema expectations.
* Pending migrations.
* Required tables and columns.
* Existing account and company relationships.
* Existing application and CV relationships.
* Relevant indexes and constraints.
* Compatibility of existing records.
* Absence of unauthorized destructive operations.
* Absence of unintended data synchronization or import behavior.
* Absence of unauthorized email side effects.

Inspect the deployment scripts themselves for implicit migrations, synchronization, seed operations or other side effects.
Do not assume that the absence of a migration file in the Git diff proves that deployment cannot mutate data.
Do not perform production database writes to demonstrate compatibility.
Do not restore an older database backup merely to roll back application code.
Worker/Pages rollback and D1 recovery are distinct operations with different risks.
14. PHASE H — EVIDENCE PROVENANCE AND REPRODUCIBILITY
Bind release evidence to the exact execution conditions.
Record:

* Application SHA.
* Production baseline SHA.
* Trusted tooling SHA.
* Acceptance-policy hash.
* Test registry hash.
* Relevant configuration identity.
* Environment.
* Workflow run ID.
* Workflow attempt.
* Deployment identity.
* Artifact digest.
* Test execution time.
* Evidence freshness.
* Test command and result.
* Relevant log or artifact location.

Verify that the existing promotion mechanism consumes compatible evidence.
The current workflow's checkout of main for trusted tooling creates a potential version-drift concern.
Establish whether staging and promotion use compatible tooling and policy versions.
Do not assume that a mutable branch reference guarantees reproducibility.
Do not redesign the workflow unnecessarily. Identify the smallest safe resolution if version drift is a genuine blocker.
If application code, tooling, policy, configuration or test fixtures change, determine which evidence is invalidated and rerun the affected verification.
Do not reuse stale or mismatched evidence.
Do not rerun unaffected work merely to produce additional green results.
Use the existing evidence persistence and artifact mechanisms.
15. PHASE I — PRODUCTION PREFLIGHT AND RECOVERY ASSURANCE
Before requesting final production authorization, verify all remaining prerequisites.
I1. Production preflight
Establish:

* Current production application identity.
* Current Worker version.
* Current UK Pages deployment.
* Current IE Pages deployment.
* Compatibility with the recorded last-known-good state.
* Existing production environment authorization.
* Required deployment permissions.
* Existing credential availability.
* Correct Cloudflare account and deployment targets.
* Correct D1 and R2 bindings.
* Required staging evidence availability.
* Evidence compatibility and freshness.
* Absence of unresolved promotion intent or stale release lock.
* Expected migration behavior.
* Required post-deployment verification.

Use existing authorized read-only mechanisms wherever possible.
Do not initiate a production deployment merely to discover whether a prerequisite is satisfied.
If an exact production prerequisite cannot be verified without entering a protected environment, state that limitation and request only the specific authorization required.
I2. Recovery assurance
Verify the recorded recovery target remains available.
Inspect the actual recovery implementation and existing failure-path tests.
Demonstrate recovery behavior in staging or isolated execution for relevant scenarios:

* Failure before deployment.
* Worker deployment failure.
* Partial Pages deployment.
* UK success and IE failure.
* IE success and UK failure.
* Smoke-test failure.
* Post-deployment acceptance failure.
* Ledger persistence failure.
* Cancellation or runner interruption.
* Missing recovery record.
* Failed rollback.
* Failed post-rollback smoke.
* Release-lock cleanup.

Distinguish simulated failure-path tests from actual staging rollback execution.
Do not claim production rollback has been demonstrated unless it actually has.
Verify that recovery restores compatible Worker and Pages versions and does not automatically perform unauthorized D1 restoration.
Establish the available database recovery evidence separately.
If a prior D1 restore drill exists, inspect its actual results, scope, backup identity and limitations.
Do not assume a successful backup upload establishes recoverability.
Do not repeat expensive recovery exercises unnecessarily when valid applicable evidence already exists.
Do not execute a destructive production recovery drill.
16. PHASE J — FINAL PRODUCTION GO/NO-GO
Before requesting authorization to deploy, provide one consolidated release evidence package.
It must contain:

1. Exact final application SHA.
2. Exact production baseline SHA.
3. Complete changed-file inventory.
4. Included client requests.
5. Excluded changes.
6. Dependency compatibility findings.
7. Build and generated-asset consistency results.
8. Trusted tooling SHA.
9. Exact CI run and job outcomes.
10. Exact staging deployment run.
11. Staging smoke results.
12. Functional verification results for UK and IE.
13. Security and privacy verification results.
14. Acceptance-gate result.
15. Actual disposition of every mandatory case.
16. Accurate reporting of all remaining matrix cases.
17. Production schema compatibility findings.
18. Production preflight findings.
19. Verified recovery-target information.
20. Recovery test evidence and limitations.
21. Remaining material risks.
22. Explicit GO or NO-GO recommendation.

Do not recommend GO if any mandatory safety requirement remains unsatisfied.
Do not recommend GO solely because a deadline has passed.
Do not describe the release as production-ready if the exact final candidate has not passed the applicable gate.
Do not conceal uncertainty through aggregate pass percentages.
Do not claim 100% software safety.
Instead, establish that every defined mandatory release condition has been satisfied and that remaining risks have been explicitly identified and appropriately addressed.
Wait for explicit production authorization.
17. PHASE K — AFTER PRODUCTION AUTHORIZATION
This phase is conditional on explicit approval.
Use the existing approved production promotion mechanism.
Do not bypass the production environment or release gate.
Verify the exact authorized application SHA before execution.
Do not deploy a different candidate without renewed approval.
After promotion:

* Confirm the actual serving Worker version.
* Confirm the actual UK and IE Pages deployments.
* Execute the required read-only production smoke checks.
* Verify applicable customer-facing changes on both editions.
* Verify existing critical access paths.
* Verify security headers and relevant privacy behavior.
* Verify application and deployment identity.
* Verify required post-deployment acceptance conditions.
* Confirm the production ledger reflects the actual outcome.
* Confirm the release lock is released.
* Confirm relevant monitoring and alerting remain operational.

If a mandatory post-deployment verification fails, follow the approved recovery mechanism.
Do not improvise a database restore.
Do not report the release as successful until the required production verification has completed.
If production-only behavior cannot be fully verified without an authorized real inbox or identity, report the exact limitation. Do not label protected-but-unverified behavior as fully verified.
Prepare the customer-facing completion summary only after actual live verification.
Do not close client tickets or communicate that a fix is live before confirming it.
Do not send customer communications without authorization.
18. FIXED BLOCKER REGISTER
Maintain one consolidated blocker register throughout execution.
For each blocker, record:

* Unique identifier.
* Exact failure.
* Root cause.
* Supporting evidence.
* Affected release scope.
* Safety classification.
* Whether it existed before the candidate.
* Proposed resolution.
* Required authorization, if any.
* Verification criterion.
* Current status.

Classify blockers as:
A. Genuine production safety risk.
B. Candidate-specific functional regression.
C. Release-mechanism defect.
D. Verification-infrastructure limitation.
E. Unrelated existing product defect.
F. Unimplemented feature outside the release scope.
G. Operational technical debt.
Do not reopen a resolved blocker without new contradictory evidence.
Do not silently introduce unrelated blockers into the maintenance release.
Do not defer a genuine safety risk by classifying it as technical debt.
Where a newly discovered issue materially threatens customer access, privacy, authorization, data integrity or recoverability, investigate it immediately.
Otherwise, record it in the appropriate separate backlog.
19. AUTHORIZATION AND AUTONOMY
The following routine actions are authorized:

* Read-only repository inspection.
* Read-only GitHub Actions inspection.
* Local diagnostic execution.
* Existing test execution.
* Synthetic staging verification.
* Candidate asset regeneration.
* Reversible candidate corrections within the approved scope.
* Isolated branch preparation.
* Normal candidate commits and branch pushes consistent with repository rules.
* Preparation and testing of a minimal acceptance-policy correction on an isolated branch.
* Preparation of evidence-backed PRs where appropriate.
* Use of existing approved staging infrastructure.

Do not repeatedly request permission for routine reversible engineering work.
Explicit authorization is required for:

* Production deployment.
* Material acceptance-policy changes being merged.
* Security-control changes outside the approved scope.
* New credentials.
* Credential rotation, replacement or revocation.
* Production database writes.
* Production schema migrations.
* Destructive production operations.
* Production customer-data deletion.
* Real customer email tests.
* Material release-scope expansion.
* Customer communications being sent.

If authorization is required, present the exact decision, evidence, alternatives, consequences and recommended action.
Do not present open-ended choices such as:
"Build five unrelated features or weaken the acceptance policy."
Identify the actual technical decision and the smallest defensible resolution.
Continue independent authorized work while awaiting a decision whenever possible.
20. REPOSITORY AND SESSION HYGIENE
Preserve existing unrelated work.
Do not force-push.
Do not overwrite unrelated changes.
Do not modify, stage, commit, delete, rename or add ignore rules for the protected Claude observation logs, including:

* `.claude/brain/eval/observations/2026-12-11-7e36568f.jsonl`
* `.claude/brain/eval/observations/2026-12-14-7e36568f.jsonl`
* `.claude/brain/eval/observations/2026-12-15-8c03af52.jsonl`

Leave protected untracked files untouched.
Do not repeatedly report their existence as an engineering blocker.
Do not bypass repository safeguards or execution restrictions.
Do not spend further execution cycles announcing that there is nothing to commit or push.
A clean committed worktree does not establish that release verification is complete.
21. REPORTING STANDARD
Every material claim must be associated with an evidence level:
E0 — REPORTED
An outcome reported by another agent or previous message but not independently verified.
E1 — SOURCE-INSPECTED
A conclusion supported by inspection of actual code or configuration.
E2 — TEST-EXECUTED
An outcome supported by actual execution and reproducible test or workflow evidence.
E3 — STAGING-OBSERVED
An outcome observed against the exact deployed staging candidate.
E4 — PRODUCTION-OBSERVED
An outcome observed against the actual serving production release.
Do not promote an E0 or E1 claim to an execution result.
Do not attribute evidence from one SHA to another.
For every material failure, report:

* What was expected.
* What actually happened.
* Why it happened, if established.
* Exact evidence.
* Impact on the original maintenance release.
* Smallest proposed correction.
* Verification required.

For every material correction, report:

* What changed.
* Why it changed.
* What could break.
* What verification was executed.
* What passed.
* What failed.
* What remains unverified.

Use concise, decision-oriented updates.
Avoid repetitive claim-objection-resolution messages that merely restate the same blocker.
Do not produce lengthy status updates unless they contain materially new evidence or require a decision.
Do not expose secrets, tokens, CV contents or customer PII in logs, reports, commits or notifications.
22. COMPLETION AND STOP CONDITIONS
The following do NOT constitute completion:

* A clean worktree.
* All work merged to main.
* A successful bootstrap.
* Green main-branch CI.
* A successful isolated build.
* A successful diagnostic candidate.
* A passing synthetic gate fixture.
* A successful staging deployment with a failing acceptance gate.
* Another architecture proposal.
* Another planning document.
* A list of decisions without supporting execution evidence.

Completion of the pre-production work requires:

* A fixed, exact maintenance application SHA.
* Verified authorized scope.
* Reproducible and consistent build output.
* Applicable trusted CI success.
* Applicable staging verification success.
* Mandatory safety and security protections satisfied.
* Applicable acceptance-gate success.
* Verified downstream production prerequisites.
* Verified recovery target and relevant recovery evidence.
* Explicitly documented remaining limitations.
* A consolidated evidence-backed GO/NO-GO decision.

Stop and request a decision only when:

* A genuine authorization boundary has been reached.
* An unresolved material safety risk prevents further progress.
* A required technical prerequisite cannot be satisfied with existing authorized infrastructure.
* The final release evidence package is ready for production approval.

Do not stop merely because a diagnostic task is complete.
Do not expand the project indefinitely.
Do not undertake unrelated architecture work.
Do not promise a delivery time that the evidence does not support.
Use parallel execution for independent verification tasks where supported, without introducing conflicting writes, concurrent deployment hazards or shared-environment contamination.
Reuse valid existing evidence rather than repeating unnecessary work.
Optimize for safe delivery, determinism, reproducibility and efficient execution.
23. FINAL EXECUTION ORDER
Execute in this order:

1. Reconfirm the current repository and production checkpoint.
2. Inspect the complete remaining release path.
3. Establish the exact diagnostic candidate scope.
4. Correct and verify generated-asset consistency.
5. Preserve and verify Quick Match privacy.
6. Execute trusted candidate verification.
7. Establish differential baseline evidence.
8. Resolve existing verification limitations where authorized.
9. Demonstrate any genuine acceptance-policy contradiction.
10. Prepare and empirically test the smallest necessary correction, if required.
11. Demonstrate positive and negative gate behavior.
12. Return to the original maintenance release.
13. Verify the exact final candidate.
14. Confirm production prerequisites and recovery readiness.
15. Produce the consolidated release evidence package.
16. Request explicit production GO/NO-GO authorization.

Do not respond with another plan describing how you intend to execute this directive.
Begin the authorized work.
The objective is not another theoretically correct recommendation.
The objective is a demonstrably safe, empirically verified, production-ready GreenJobs maintenance release.
Protect existing customers and migrated data above all else.
Deliver the original customer-facing requirements without allowing unrelated architecture, unimplemented features or historical technical debt to consume the release.
