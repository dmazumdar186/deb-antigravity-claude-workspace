# Data Processing Agreement

**Between**

1. **GreenJobs Ltd**, company number **[fill in]**, registered office **[fill in]** (the **Controller**); and
2. **Debanjan Mazumdar, entrepreneur individuel, trading as ProdCraft**, **[fill in address]**, France, debanjan@prodcraft.fyi (the **Processor**).

This agreement meets Article 28(3) of the UK GDPR (greenjobs.co.uk members) and of the EU GDPR (greenjobs.ie members).

## 1. Subject matter

1. The Processor moves the Controller's job boards greenjobs.ie and greenjobs.co.uk from the current supplier, Strategies, to new boards in the Controller's own accounts, and then hosts, maintains and supports those boards.
2. The switch to the new boards is planned for Thursday 3 December 2026. Strategies switches the old sites off on Sunday 6 December 2026.
3. The Processor downloads no personal data until both parties have signed this agreement.

## 2. Duration

From signature until either party ends the services by 30 days' written notice, plus the time needed to return and delete data under clause 10.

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
6. **Technical data:** password hashes, sign-in and session records, IP addresses, and unsubscribe and bounce lists.
7. **Controller staff:** names and email addresses used to sign in to the staff console.

## 5. Categories of data subjects

Candidates and registered members of both boards; recruiters and their contact people; job alert subscribers; people who apply for jobs; the Controller's staff.

## 6. Processor obligations

The Processor shall:

1. **Instructions.** Process the personal data only on the Controller's documented instructions (this agreement and written emails from Keith Molony or a person he names in writing), including on transfers outside the UK/EEA, unless the law requires otherwise, in which case it tells the Controller first unless the law forbids that. It tells the Controller at once if it thinks an instruction breaks data-protection law.
2. **Confidentiality.** Ensure that anyone it authorises to process the data is bound by confidentiality. Today that is Debanjan Mazumdar only; any addition follows clause 6.4.
3. **Security.** Take the measures in clause 8.
4. **Sub-processors.** Use only the sub-processors listed in Schedule 2. Give the Controller at least 10 days' written notice of any addition or change, so it can object. Bind each such sub-processor to the same data-protection duties, and remain liable for them. The providers in Schedule 1 are the Controller's own providers and are not the Processor's sub-processors.
5. **Data subjects' rights.** Help the Controller, by appropriate technical and organisational measures, to answer requests to access, correct, delete, restrict, move or object to processing of personal data. Pass on any request received directly within 2 working days and not answer it without the Controller's instruction.
6. **Assistance.** Help the Controller with security, breach notification, data protection impact assessments and prior consultation, taking into account the information available to the Processor. Assistance beyond the routine operation of the boards is charged only if the Controller agrees the cost in writing first.
7. **End of services.** Delete or return all personal data when the services end, as set out in clause 10.
8. **Information and audit.** Make available the information needed to show compliance with this clause. Audits are first by written questionnaire and documents. An inspection needs 30 days' notice and takes place at most once a year unless a breach or a regulator requires it, in working hours, at the Controller's cost.

## 7. Controller obligations

1. The Controller has a lawful basis for the data and for transferring it to the Processor, and decides retention periods in writing.
2. The Controller decides how subscribers without recorded consent are treated.
3. The Controller authorises the Processor to use the logins to the Strategies admin area and to run the export script there on its behalf, and confirms this is allowed under its contract with Strategies.
4. The Controller opens and holds the accounts listed in Schedule 1 in its own name and accepts each provider's terms and data processing agreement, including its transfer mechanism.

## 8. Security measures

1. **Where data first lands.** Every download and every CV file from Strategies first lands in one place: an encrypted volume on the Processor's own computer, readable only by the Processor and excluded from any cloud sync or backup. The download scripts run on that computer; no other cloud host is used. Each file is then copied into the Controller's own Cloudflare storage and the local copy is deleted once its checksum matches. Once in the Controller's account, the data stays there (database, file storage and backups).
2. **Every copy is covered.** Clauses 8 and 10 apply to the downloads and to every file made from them: exports, SQL files, database backup files, scratch or test databases, rollback exports and forwarded emails. Each copy is listed, deleted under Schedule 3 and each deletion is logged.
3. **AI tools.** AI tools may run the migration scripts; they do not receive the content of the personal data. No member data is entered into an AI tool. The "Ask GreenJobs" assistant stays switched off for member data unless this agreement is first amended.
4. **Code, logs and tests.** No personal data in source code or the code repository. Logs and reports hold counts and masked identifiers (such as masked email addresses) only; working lists for the Controller's staff are sent to them and not kept. Rehearsal imports run only on the encrypted volume or in the Controller's own database; staging and test sites use test data only.
5. **Access.** Two-factor sign-in on every account the Processor controls that holds or reaches the data; the Controller turns on two-factor sign-in for its own accounts listed in Schedule 1. Least-privilege roles; credentials kept in a password manager and not shared further.
6. **Encryption.** Encryption in transit (HTTPS/TLS) everywhere; encryption at rest as provided by Cloudflare.
7. **Sign-in.** Sign-in by single-use emailed link; staff console behind Cloudflare Access limited to named staff emails.
8. **Backups.** Daily database backups to the Controller's storage; a restore tested each quarter.
9. **CV transfer.** CV files transferred by secure link with a checksum manifest.

## 9. Personal data breach

The Processor notifies the Controller without undue delay, and in any case within 48 hours of becoming aware of a breach, with what is known (nature, categories and approximate numbers, likely consequences, measures taken), and updates as more is learned, so the Controller can meet its own 72-hour duty.

## 10. Return and deletion

1. Every copy held by the Processor is deleted under Schedule 3, and each deletion is logged.
2. When the services end, the Processor, at the Controller's choice, returns all personal data it still holds in CSV and original file formats, or deletes it, within 30 days, and confirms deletion in writing. Data already in the Controller's own accounts stays with the Controller; the Processor's access is removed.

## 11. International transfers

1. The Processor is in France (EEA). The UK recognises EEA states as adequate for UK GDPR transfers.
2. The providers in Schedule 1 and Schedule 2 can process data in the United States, each under its own transfer mechanism. No other transfer outside the UK/EEA without the Controller's written instruction.

## 12. Liability

Each party's total liability under this agreement is limited to the fees paid or payable by the Controller to the Processor in the 12 months before the claim. Neither party is liable for indirect or consequential loss, loss of profit or loss of business.

## 13. General

1. This agreement prevails over any other agreement between the parties on data protection.
2. This agreement is governed by the laws of Ireland and the Irish courts have exclusive jurisdiction.

## Schedule 1: Service providers contracted directly by the Controller

The Controller holds these accounts in its own name, and the Processor is not liable for them.

| # | | Purpose |
|---|---|---|
| 1 | Cloudflare, Inc. | Hosting, database, file storage (R2), backups, staff access control |
| 2 | Resend | Sign-in, application and service emails, and job alerts unless Amazon SES is used for them |
| 3 | Amazon Web Services (Amazon SES), only if the Controller chooses it | Daily job-alert emails |

## Schedule 2: The Processor's sub-processors

| # | Sub-processor | Purpose |
|---|---|---|
| 1 | Google (Gmail mailbox debanjan@prodcraft.fyi) | the mailbox that receives emails the Controller forwards and Strategies sign-in codes; forwarded member emails are deleted after use |

## Schedule 3: Every copy and its deletion rule

| | Held on | Delete |
|---|---|---|
| CSV exports from Strategies | the encrypted volume | once copied to the Controller's storage and the checksum matches |
| SQL import files | the encrypted volume | after the import is reconciled |
| CV files | the encrypted volume | once in the Controller's storage and the checksum matches |
| backup files made during a database backup or restore test | the encrypted volume | at the end of that backup or test |
| scratch or test databases holding member data | the encrypted volume | at the end of that rehearsal |
| rollback exports | the encrypted volume | when the rollback window closes, which is Monday 7 December 2026 at the latest |
| emails forwarded by the Controller holding member data | the Processor's mailbox | after use |

All local copies are deleted by Monday 7 December 2026 unless the Controller asks in writing to keep a named copy longer; any copy made later is deleted the same way.

## Schedule 4: Record of processing

| | |
|---|---|
| Processor | Debanjan Mazumdar, trading as ProdCraft, France, debanjan@prodcraft.fyi |
| Controller | GreenJobs Ltd (greenjobs.ie, greenjobs.co.uk) |
| Purpose | Clause 3: migration from Strategies, operation, backups and support of the boards |
| Data subjects | Clause 5 |
| Types of data | Clause 4, including CVs that may hold special-category data |
| Service providers and sub-processors | Schedule 1 and Schedule 2 |
| Transfers | Clause 11 |
| Security | Clause 8: one encrypted landing volume, storage in the Controller's own account, two-factor sign-in, encryption in transit and at rest, daily backups, no member data in AI tools |
| Each copy the Processor holds | Schedule 3; deletion log kept |
| Breach notice | to the Controller in 48 hours at most (clause 9) |

## Signatures

**For the Controller, GreenJobs Ltd**
Name: Keith Molony
Title: Managing Director, duly authorised
Signature: **[fill in]**
Date: **[fill in]**

**For the Processor**
Name: Debanjan Mazumdar, trading as ProdCraft
Signature: **[fill in]**
Date: **[fill in]**
