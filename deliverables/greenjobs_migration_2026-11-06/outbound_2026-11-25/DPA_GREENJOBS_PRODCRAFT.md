# Data Processing Agreement (UK GDPR / EU GDPR Article 28)

**DRAFT for the operator to check; not legal advice. Not for the client until the operator approves.**

## Operator flags (delete before sending)

1. **Controller entity is uncertain.** The sites and the Strategies request use "GreenJobs Ltd" (rethink_2026-11-20/DECISION.md:86); Keith forwarded Paul's email under a "Gaia Talent Ltd" signature (replies_2026-11-20/SOURCE_strategies_2026-11-24.txt:1); the record says "GreenJobs Ltd on the sites; Gaia Talent Ltd pays" (REVIEW_2026-11-16_keith_answers.md:27). The Keith email asks him which to name. The controller should be the company that holds the member relationship and the Strategies contract. Company number and registered address are not in the repo.
2. **Processor form.** ProdCraft is a trading name of Debanjan Mazumdar, entreprise individuelle (micro-entreprise), France (deliverables/titre_sejour_entrepreneur_2026-11-10/business_plan_ProdCraft.md:40,87). That file describes it as a *projet*; confirm the registration (SIRET) before signing. Address left blank on purpose.
3. **Two regimes.** greenjobs.co.uk members fall under UK GDPR; greenjobs.ie members fall under EU GDPR. The clauses below are written to satisfy Article 28(3) of both, which are worded the same.
4. **Sub-processors.** Cloudflare and Resend accounts are opened in GreenJobs' own name and billed to GreenJobs (handover/ACCOUNTS.md:3-6). That arguably makes them GreenJobs' direct processors under their own terms, not ProdCraft's sub-processors. They are listed in Schedule 2 for transparency either way. The bulk sender (Amazon SES) appears only if Keith picks the split option.
5. **Transfers.** Cloudflare, Resend and Amazon are US companies. The transfer mechanism (UK Extension to the EU-US Data Privacy Framework if each is certified, otherwise the provider's own SCCs with the UK Addendum) is **not verified here**; check each provider's current DPA.
6. **Timing.** The data downloads wait on this agreement (DECISION.md:56). Target signature Thu 26 Nov 2026, before the first download on Fri 27 Nov.

---

**Between**

1. **[GreenJobs Ltd / Gaia Talent Ltd]**, company number [ ], registered office [ ] (the **Controller**); and
2. **Debanjan Mazumdar, trading as ProdCraft**, [address], France, debanjan@prodcraft.fyi (the **Processor**).

## 1. Subject matter

The Processor moves the Controller's job boards greenjobs.ie and greenjobs.co.uk (including the sector domains that are part of greenjobs.co.uk) from the current supplier, Strategies, to new boards in the Controller's own accounts, and then hosts, maintains and supports those boards.

## 2. Duration

From signature until the services end, plus the time needed to return and delete data under clause 10.

## 3. Nature and purpose of processing

1. Downloading the Controller's data from the Strategies admin "Download Reports" pages and receiving the Controller's CV files from Strategies.
2. Checking, transforming and importing that data into the new boards, and reconciling counts.
3. Operating the boards: job posting, applications, sign-in links, job alerts and service emails.
4. Backups, monitoring, support and fixing faults.
5. No other purpose. No marketing, profiling, sale or AI model training on the data.

## 4. Types of personal data

1. **Recruiters:** company name, contact name, email, phone, address, account and credit balances, jobs posted.
2. **Candidates / members:** name, email, phone, location, registration and profile details, consent and marketing flags, sign-in history.
3. **CVs:** the files candidates uploaded. These may contain information about health, ethnicity or other special categories that the candidate chose to include; the Processor does not read or extract it.
4. **Applications:** job applied for, date, applicant name and email, cover note, attached files.
5. **Job alert subscriptions:** email, search criteria, consent status, unsubscribe and bounce status.
6. **Controller staff:** names and email addresses used to sign in to the staff console.

## 5. Categories of data subjects

1. Candidates and registered members of both boards.
2. Recruiters and their contact people.
3. Job alert subscribers.
4. People who apply for jobs.
5. The Controller's staff.

## 6. Processor obligations (Article 28(3))

The Processor shall:

1. **(a) Instructions.** Process the personal data only on the Controller's documented instructions (this agreement and the Controller's written emails), including on transfers outside the UK/EEA, unless the law requires otherwise, in which case it tells the Controller first unless the law forbids that. It tells the Controller at once if it thinks an instruction breaks data-protection law.
2. **(b) Confidentiality.** Ensure that anyone it authorises to process the data is bound by confidentiality. Today that is Debanjan Mazumdar only.
3. **(c) Security.** Take the measures in clause 8 (Article 32).
4. **(d) Sub-processors.** Use only the sub-processors in Schedule 2. Give the Controller at least 10 days' written notice of any addition or change, so it can object. Bind each sub-processor to the same data-protection duties, and remain liable for them.
5. **(e) Data subjects' rights.** Help the Controller, by appropriate technical and organisational measures, to answer requests to access, correct, delete, restrict, move or object to processing of personal data. Pass on any request received directly within 2 working days and not answer it without the Controller's instruction.
6. **(f) Assistance.** Help the Controller with security, breach notification, data protection impact assessments and prior consultation (Articles 32 to 36), taking into account the information available to the Processor.
7. **(g) End of services.** At the Controller's choice, delete or return all personal data when the services end, and delete existing copies unless the law requires storage (clause 10).
8. **(h) Information and audit.** Make available all information needed to show compliance with this clause, and allow and contribute to audits, including inspections, by the Controller or an auditor it appoints, on reasonable notice.

## 7. Controller obligations

1. The Controller has a lawful basis for the data and for transferring it to the Processor, and decides retention periods in writing.
2. The Controller decides how subscribers without recorded consent are treated.

## 8. Security measures

1. All data stays in the Controller's own Cloudflare account (database, file storage and backups) once that account is open. Before then, downloads are kept only on an encrypted volume on the Processor's computer, readable only by the Processor, and deleted once copied to the Controller's storage and checked by checksum; each deletion is logged.
2. No personal data in source code, the code repository, logs or test environments. Test sites use test data only.
3. Two-factor sign-in on every account holding the data; least-privilege roles; no shared passwords.
4. Encryption in transit (HTTPS/TLS) everywhere; encryption at rest as provided by Cloudflare.
5. Sign-in by single-use emailed link; staff console behind Cloudflare Access limited to named staff emails.
6. Daily database backups to the Controller's storage; restore tested.
7. CV files transferred by secure link, downloaded directly into the Controller's storage where possible, with a checksum manifest.

## 9. Personal data breach

The Processor notifies the Controller without undue delay, and in any case within 24 hours of becoming aware of a breach, with what is known (nature, categories and approximate numbers, likely consequences, measures taken), and updates as more is learned, so the Controller can meet its own 72-hour duty.

## 10. Return and deletion

When the services end, the Processor, at the Controller's choice, returns all personal data in CSV and original file formats, or deletes it, within 30 days, and confirms deletion in writing. Data already in the Controller's own accounts stays with the Controller; the Processor's access is removed.

## 11. International transfers

1. The Processor is in France (EEA). The UK recognises EEA states as adequate for UK GDPR transfers; the operator should confirm this still holds.
2. The sub-processors in Schedule 2 may process data in the United States. Each transfer relies on the mechanism named in Schedule 2. No other transfer outside the UK/EEA without the Controller's written instruction.

## 12. General

1. This agreement prevails over any other agreement between the parties on data protection.
2. Governing law: [England and Wales / Ireland], to match the main services contract.

## Schedule 2: Sub-processors

| # | Sub-processor | Purpose | Location | Transfer mechanism |
|---|---|---|---|---|
| 1 | Cloudflare, Inc. | Hosting, database, file storage (R2), backups, access control | Global network; US company | To verify: DPF / SCCs + UK Addendum |
| 2 | Resend | Sign-in, application and service emails (and alerts unless the split is chosen) | US | To verify |
| 3 | Amazon Web Services (Amazon SES), only if the split option is chosen | Daily job-alert emails | Region to choose (EU region preferred) | To verify |

## Signatures

For the Controller: name, title, signature, date

For the Processor: Debanjan Mazumdar, trading as ProdCraft, signature, date
