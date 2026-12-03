# GreenJobs: operator test requirements (verbatim intent, recorded 3 Dec 2026 ~21:45Z; first stated the morning of 3 Dec)

Non-negotiable. Release is blocked until every item is met with evidence.

## Journeys to verify (both boards .ie / .co.uk, www and apex, laptop and phone)
1. All admin roles and non-admin roles with different permissions, for every single GreenJobs user (enumerate from production data, not memory).
2. User journey of an existing employer.
3. User journey of an existing candidate.
4. User journey of a new employer.
5. User journey of a new candidate.

## Coverage
Every single use case, positive and negative: functional, non-functional, business end-to-end; performance, security, usability, smoke, sanity, regression.
Must include real sign-in for every role (code/link arrives in a real inbox and the session opens), and every outbound email actually delivered.

## Pipeline
All of the above added to the CI/CD pipeline; a failure blocks release and alerts the operator. Daily run in production.

## Review
Matrix and results audited by an independent senior full-stack developer and a senior QA engineer (30+ years, same stack and sector), blind to the builders' notes, plus the 11-expert panel lens.

## Measure
Quantitative: cases enumerated, cases executed, cases passed, each with stored evidence (page text, email message id, HTTP status). Target: 100% executed and 100% passed on the approved matrix.
