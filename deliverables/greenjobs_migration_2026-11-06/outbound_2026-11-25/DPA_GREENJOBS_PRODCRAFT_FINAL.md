# Data Processing Agreement

**Between**

1. **Gaia Talent Ltd, trading as GreenJobs**, a company incorporated in **Ireland**, company number **[fill in]**, registered office **Quin Road Business Park, Ennis, County Clare, V95 VW74, Ireland**, VAT number **IE 3553763UH** (the **Controller**); and
2. **Debanjan Mazumdar, trading as ProdCraft**, acting in the course of his trade, 6 rue des Malassis, 94400 Vitry-sur-Seine, France, debanjan@prodcraft.fyi (the **Processor**).

This agreement meets Article 28(3) of the UK GDPR (greenjobs.co.uk members) and of the EU GDPR (greenjobs.ie members).

'Services' and 'fees' mean the services and fees in "GreenJobs – Proposal and Agreement" between the same parties, signed with this agreement (the **Proposal and Agreement**). 'Member data' means the personal data described in clause 4. On data protection, this agreement prevails over the Proposal and Agreement.

## 1. Subject matter

1. The Processor builds, migrates and maintains the Controller's job boards greenjobs.ie and greenjobs.co.uk inside the Controller's own accounts, moving them from the current supplier, Strategies.
2. The Controller holds the data. All member data stays in the Controller's own accounts. The Processor keeps no lasting copies on its own devices or accounts; the only exceptions are the temporary working folder and the emails described in clause 8.2, and working lists under clause 8.4.
3. The switch-over is planned for Thursday 3 December 2026, as the Proposal and Agreement sets out. Strategies has said it will switch the old sites off on Sunday 6 December 2026.
4. The Processor downloads no member data until both parties have signed this agreement.

## 2. Duration

From signature, for as long as the Proposal and Agreement runs and the Processor processes the Controller's personal data, plus the time needed to return and delete data under clause 10. Either party may end the services by 30 days' written notice, as the Proposal and Agreement says, or under clause 6.4.

## 3. Nature and purpose of processing

1. Downloading the Controller's data from the Strategies admin "Download Reports" pages and receiving the Controller's CV files from Strategies.
2. Checking, transforming and importing that data into the new boards, and reconciling counts.
3. Maintaining the boards: job posting, applications, sign-in links, job alerts and service emails.
4. Backups, monitoring, support and fixing faults.
5. If the switch-over has to be reversed, preparing the data the Controller's staff need to re-enter in the old system.
6. No other purpose. No marketing, profiling, sale or AI model training on the data.

## 4. Types of personal data

1. **Recruiters:** company name, contact name, email, phone, address, account and credit balances, jobs posted.
2. **Candidates / members:** name, email, phone, location, registration and profile details, consent and marketing flags, sign-in history.
3. **CVs:** the files candidates uploaded. These may contain information about health, ethnicity or other special categories that the candidate chose to include; the Processor does not read or extract it.
4. **Applications:** job applied for, date, applicant name and email, attached files.
5. **Job alert subscriptions:** email, search criteria, consent status, unsubscribe and bounce status.
6. **Technical data:** sign-in and session records, IP addresses, and unsubscribe and bounce lists.
7. **Controller staff:** names and email addresses used to sign in to the staff console.

## 5. Categories of data subjects

Candidates and registered members of both boards; recruiters and their contact people; job alert subscribers; people who apply for jobs; the Controller's staff.

## 6. Processor obligations

The Processor is one person working inside the Controller's accounts. Its duties cover what it does and the systems it controls, not the Controller's own accounts or providers. The Processor shall:

1. **Instructions.** Process the personal data only on the Controller's documented instructions (this agreement and written emails from Keith Molony or a person he names in writing), including on transfers outside the UK/EEA, unless the law requires otherwise, in which case it tells the Controller first unless the law forbids that. It tells the Controller at once if it thinks an instruction breaks data-protection law.
2. **Confidentiality.** Ensure that anyone it authorises to process the data is bound by confidentiality. Today that is Debanjan Mazumdar only; any addition follows clause 6.4.
3. **Security.** Take all measures required by Article 32, including those in clause 8.
4. **Sub-processors.** Use only the sub-processors listed in Schedule 2. Give the Controller at least 10 days' written notice of any addition or change, so it can object. Bind each such sub-processor to data-protection duties no less protective than this agreement (for Google, its standard data processing terms), and remain liable for them. The Controller gives general written authorisation for the sub-processors in Schedule 2. If it objects to a new one on reasonable grounds and the parties do not agree a solution, either party may end the services, and the Proposal and Agreement, on written notice. The providers in Schedule 1 are the Controller's own providers and are not the Processor's sub-processors.
5. **Data subjects' rights.** Help the Controller, by appropriate technical and organisational measures, to answer requests to access, correct, delete, restrict, move or object to processing of personal data. Pass on any request received directly within 2 working days and not answer it without the Controller's instruction, except sign-in help, including a sign-in address change, handled under the standing instruction in clause 8.2.
6. **Assistance.** Help the Controller with security, breach notification, data protection impact assessments and prior consultation, taking into account the information available to the Processor. Assistance beyond routine operation is agreed in writing before it starts. Urgent breach assistance is given first and invoiced after, at a price agreed in writing or, failing agreement within 14 days of the Processor's written estimate, at a fair market rate.
7. **End of services.** At the end of the services, at the Controller's choice, delete or return all personal data, and delete existing copies unless EU, Member State or UK law requires storage.
8. **Information and audit.** Make available the information it holds that is needed to show compliance with this agreement and Article 28, and allow audits by the Controller or an auditor it mandates. Audits are first by written questionnaire and documents. An inspection needs 30 days' notice and takes place at most once a year unless a breach or a regulator requires it, in working hours, at the Controller's cost.

## 7. Controller obligations

1. The Controller has a lawful basis for the data and for transferring it to the Processor, and decides retention periods in writing.
2. The Controller decides how subscribers without recorded consent are treated.
3. The Controller authorises the Processor to use the logins to the Strategies admin area and to run the export script there on its behalf, and confirms this is allowed under its contract with Strategies.
4. The Controller opens and holds the accounts listed in Schedule 1 in its own name and accepts each provider's terms and data processing agreement, including its transfer mechanism.

## 8. Security measures

1. **Where the data is held.** All member data is held in the Controller's own accounts: the database (Cloudflare D1), file storage (Cloudflare R2), and Resend or any other email provider the Controller chooses for email. Strategies exports are downloaded straight into the Controller's R2 storage, once the Controller has turned it on; nothing is downloaded before then. CV files go straight from Strategies' link to the Controller's R2 storage, once the Controller has turned it on. Backup exports are kept in the Controller's R2 storage, once the Controller has turned it on.
2. **Transient processing only.** Scripts that handle member data run only on the Processor's own computer or inside the Controller's Cloudflare account. While a script runs, data may pass through memory or a temporary working folder on the machine running it. That folder is deleted at the end of each run, including a failed run; if a run is interrupted, its temporary folder is deleted when the next run starts. Emails the Controller forwards that hold member data, sign-in help and other requests members send directly to the Processor's mailbox, and the Processor's replies to those emails in its Sent folder, are deleted from the mailbox, including its bin, within 2 working days of receipt (for replies, of receipt of the member's email). A request about a member's data-protection rights is first passed on under clause 6.5. Sign-in help is answered directly as support under the Proposal and Agreement, on the Controller's standing instruction, including changing an account's sign-in address once the member confirms from the old address or the Controller's staff confirm who they are. The Controller sends member data by secure link, not by email, wherever possible. Apart from these and working lists under clause 8.4, no other copy is kept on the Processor's devices or accounts (Schedule 2 and Schedule 3).
3. **AI tools.** AI tools see counts and masked identifiers only, never member records, CSV rows or CV files. If a member record or CV file reaches an AI tool, the Processor treats it as a personal data breach under clause 9.
4. **Code, logs and tests.** No member data in source code or the code repository. Logs and reports hold counts and masked identifiers (such as masked email addresses) only; working lists for the Controller's staff are sent to them and deleted from the Processor's mailbox, including its bin, within 7 days. Rehearsal imports run only in the Controller's own database; staging and test sites use test data only.
5. **Access.** Two-factor sign-in on every account the Processor controls that holds or reaches the data; the Controller turns on two-factor sign-in for its own accounts listed in Schedule 1. Least-privilege roles; credentials kept in a password manager and not shared further.
6. **Set-up.** The Processor sets up the boards with encryption in transit (HTTPS/TLS), sign-in by single-use emailed link, the staff console behind Cloudflare Access limited to named staff emails, point-in-time recovery of the database as Cloudflare D1 provides in the Controller's account, and the backup exports in the Processor's runbook, once the Controller has turned on its storage. A restore is tested before switch-over and each quarter after that, once the Controller has turned on its storage. Encryption at rest and the providers' own security are as provided by those providers under their terms with the Controller.

## 9. Personal data breach

The Processor notifies the Controller of a breach affecting the data it processes without undue delay, and in any case within 48 hours of becoming aware, with what is known (nature, categories and approximate numbers, likely consequences, measures taken), and updates as more is learned, so the Controller can meet its own 72-hour duty. If the Processor is incapacitated, it notifies as soon as it is able.

## 10. Return and deletion

When the services end, the Processor's access is removed. If the Controller asks, the Processor returns any copy it still holds before deleting it. Within 30 days the Processor deletes anything it still holds (including the mailbox copies in Schedule 2) and confirms deletion in writing.

## 11. International transfers

1. The Processor is in France (EEA). The UK recognises EEA states as adequate for UK GDPR transfers.
2. The providers in Schedule 1 and Schedule 2 can process data outside the UK/EEA, each under its own transfer mechanism. No other transfer outside the UK/EEA without the Controller's written instruction.

## 12. Liability and indemnity

This clause applies to all claims under or in connection with this agreement and the Proposal and Agreement. In it, the parties are the Controller (Gaia Talent Ltd, trading as GreenJobs, "GreenJobs" in the Proposal and Agreement) and the Processor (ProdCraft).

1. The Processor's total liability for all those claims together is limited to €3,600 (six times the monthly fee). This is one cap shared by both documents. It does not apply to the Controller's indemnity in 12.3 or to fees owed.
2. To the extent the law allows, neither party is liable for indirect or consequential loss, loss of profit, loss of business or loss of data, and the Processor is not liable for regulatory fines and penalties imposed on the Controller.
3. The Controller indemnifies the Processor, without limit, against claims, fines and costs arising from: (a) the Controller's instructions; (b) data the Controller or Strategies supplies; (c) the Controller's own accounts, providers (Cloudflare, Resend, any other email provider it chooses) and staff; (d) Strategies; and (e) the Controller's own breach of data-protection law; except to the extent caused by the Processor's breach of either document.
4. Nothing in either document limits or excludes liability for fraud, or for death or personal injury caused by negligence.
5. Terms implied by statute or common law are excluded to the extent the law allows.

## 13. General

1. This agreement prevails over any other agreement between the parties on data protection.
2. This agreement and the Proposal and Agreement are governed by the laws of Ireland and the Irish courts have exclusive jurisdiction.
3. Clauses 9, 10, 12 and 13 survive termination. An invalid term is read down to the extent the law allows, and the rest stands.

## Schedule 1: Service providers contracted directly by the Controller

The Controller holds these accounts in its own name, and the Processor is not liable for them.

| # | Provider | Purpose |
|---|---|---|
| 1 | Cloudflare | Hosting, database and its recovery, file storage (R2), backup exports, staff access control |
| 2 | Resend | Sign-in, application and service emails, and job alerts unless another email provider is used for them |
| 3 | Any other email provider the Controller chooses | Daily job-alert emails |
| 4 | Google Analytics, in the Controller's own Google account | statistics for both boards |

## Schedule 2: The Processor's sub-processors

| # | Sub-processor | Purpose |
|---|---|---|
| 1 | Google (Gmail mailbox debanjan@prodcraft.fyi) | the mailbox that receives Strategies sign-in codes and any email the Controller forwards; forwarded member emails are deleted from the mailbox, including its bin, within 2 working days of receipt |
| 2 | Google (same mailbox) | working lists sent to the Controller's staff under clause 8.4; deleted from the mailbox, including its bin, within 7 days |
| 3 | Google (same mailbox) | sign-in help and other requests members send directly to debanjan@prodcraft.fyi, and the Processor's replies in its Sent folder; handled as under clause 8.2 and deleted from the mailbox, including its bin, within 2 working days of receipt (for replies, of receipt of the member's email) |

## Schedule 3: Where each copy is held

| | Held in |
|---|---|
| CSV exports from Strategies | the Controller's R2 storage, downloaded straight there once it is turned on |
| CV files | the Controller's R2 storage, sent straight there from Strategies' link once it is turned on |
| the boards' database and its recovery points | the Controller's Cloudflare D1 |
| backup exports | the Controller's R2 storage, once it is turned on |
| rollback CSVs | the Controller's R2 storage; sent to the Controller's staff as working lists (clause 8.4) |
| rehearsal and test imports | the Controller's own database; staging uses test data only |
| temporary working folder of a script run | deleted at the end of the run, including a failed run; if a run is interrupted, when the next run starts |
| emails forwarded by the Controller holding member data | the Processor's mailbox, deleted from the mailbox, including its bin, within 2 working days of receipt |
| sign-in help and other requests members send directly to the Processor's mailbox, and the Processor's replies to those emails in its Sent folder | the Processor's mailbox, deleted from the mailbox, including its bin, within 2 working days of receipt (for replies, of receipt of the member's email); a request about a member's data-protection rights is first passed on under clause 6.5; sign-in help is answered directly as support under the Proposal and Agreement, on the Controller's standing instruction, including changing an account's sign-in address once the member confirms from the old address or the Controller's staff confirm who they are |
| working lists sent to the Controller's staff | the Processor's mailbox, deleted from the mailbox, including its bin, within 7 days |

## Schedule 4: Record of processing

| | |
|---|---|
| Processor | Debanjan Mazumdar, trading as ProdCraft, France, debanjan@prodcraft.fyi |
| Controller | Gaia Talent Ltd, trading as GreenJobs (greenjobs.ie, greenjobs.co.uk) |
| Purpose | Clause 3: building, migrating and maintaining the boards inside the Controller's accounts |
| Data subjects | Clause 5 |
| Types of data | Clause 4, including CVs that may hold special-category data |
| Service providers and sub-processors | Schedule 1 and Schedule 2 |
| Transfers | Clause 11 |
| Security | Clause 8: all data in the Controller's own accounts, transient processing only, two-factor sign-in, encryption in transit; at rest as provided by the Controller's providers, database recovery as Cloudflare D1 provides, no member data in AI tools |
| Each copy and where it is held | Schedule 3 |
| Breach notice | to the Controller in 48 hours at most (clause 9) |

## Signatures

**For the Controller, Gaia Talent Ltd, trading as GreenJobs**
Name: Keith Molony
Title: Managing Director, duly authorised
Signature: **[fill in]**
Date: **[fill in]**

**For the Processor**
Name: Debanjan Mazumdar, trading as ProdCraft
Signature: **[fill in]**
Date: **[fill in]**
