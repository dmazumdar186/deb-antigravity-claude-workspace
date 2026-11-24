# Review of the GreenJobs DPA: advice for Debanjan (internal, do not send)

Reviewed 2026-11-24. File reviewed: `DPA_GREENJOBS_PRODCRAFT.md` (same folder). I act for ProdCraft (Debanjan), not GreenJobs. This is practical guidance from the repo's own records. It is not a substitute for a qualified lawyer, and one point below (section 0) truly needs one.

## Verdict

**Not OK to send today. It becomes OK with changes, once section 0 is cleared.**

The draft itself is a decent, compliant Article 28 contract. The problem is what is missing (no liability cap anywhere) and one risk outside the document: your residence-permit file.

---

## 0. Stop point: your permit file says you are not working yet

What the repo shows:
1. The business plan for the Préfecture says ProdCraft is an *entreprise individuelle* to be registered later, with "aucune prestation ni facturation avant la délivrance" of the new titre de séjour (`deliverables/titre_sejour_entrepreneur_2026-11-10/business_plan_ProdCraft.md:182,294`).
2. The letter of intent drafted for Keith to sign for the Préfecture says: "Aucune prestation n'a été réalisée ni facturée à ce jour… Le contrat définitif sera signé après l'immatriculation", with work starting only once you are authorised (`lettre_intention_GreenJobs.md:14,16`).
3. Your current card is "passeport talent, salarié qualifié" (business plan:37). There is no SIRET in the repo.
4. The lawyer call planned for 18/19 Nov has no recorded outcome (`engagement_record_2026-11-20/C_greenjobs_migration_nov.md:24,75`).

Why it matters: a DPA signed on 26 Nov that says you will download, import, host and support GreenJobs' data from 27 Nov is a signed document showing you providing a service to GreenJobs before you are authorised or registered. It contradicts the letter of intent and the business plan. That is a bigger risk to you than anything in the GDPR.

**Needs a lawyer:** a French immigration lawyer (*avocat en droit des étrangers*) must confirm, before you sign, whether you may do this work now and in what capacity (unpaid? via portage salarial? only after the titre?). Ask that one question; everything else in this review you can handle yourself.

If the answer is "not yet", the cleanest fallback already in the plan is: GreenJobs' own staff run the Strategies downloads into GreenJobs' own storage (PLAN_CONTINUITY_v2.md:69), and you touch no member data until you are authorised.

---

## 1. Do you need a DPA at all?

**Yes.** You will download, transform and import about 178k member records, CVs and applications, then run the boards. That makes GreenJobs the controller and you its processor. GDPR Article 28(3) (EU, for greenjobs.ie) and UK GDPR Article 28(3) (for greenjobs.co.uk) both require a written processor contract. The duty falls on both sides; the processor can be fined for processing without one.

**Is it already covered elsewhere? No.**
1. Nothing is signed: no contract, DPA or invoice (`engagement_record_2026-11-20/B_greenjobs_redesign_proposal.md:40`).
2. The 30 Sep proposal's terms (`greenjobs_redesign_2026-09-22/proposal/GreenJobs_Proposal_v1.0_2026-09-30.md:159-163`) cover price, cancellation, "all infrastructure, data and source code belong to GreenJobs Ltd" and response time. They say nothing about data protection, liability, governing law or insurance. And they were never signed.
3. Your 9 Nov email and the Keith email in this folder both promise "no export until the DPA is signed". Keep that promise.

**The three countries:**
- **Ireland:** GreenJobs is Irish, so the Irish Data Protection Commission is its regulator. Irish law is the natural governing law.
- **UK:** UK members are covered by UK GDPR. The UK treats France/EEA as adequate, so data can flow to you. That still holds in 2026; delete the "operator should confirm" note.
- **France:** as an EU-based processor you are directly bound by the GDPR and answer to the CNIL for your own duties (security, breach notice, records). Keep a short internal record of processing (Article 30(2)); one page is enough.

**Important consequence of the missing contract:** with no services contract, the DPA is the only document between you and GreenJobs. Clause 12.2 says the law "matches the main services contract", which does not exist. So the DPA must carry its own liability cap and governing law.

---

## 2. What protects or exposes you

| Topic | What the draft says | Effect on you | Fix |
|---|---|---|---|
| Liability cap | None | **Exposed.** You sign personally (sole trader, not yet registered, so no separation of personal and business assets). Any claim by GreenJobs for a data incident is unlimited. | Add a cap tied to fees (change 1) |
| Indemnities | None | Good. Do not add any. If Keith asks for one, it must sit under the cap. | Keep as is |
| Insurance | Not mentioned | Neutral. Professional liability (RC Pro) is not compulsory for you (business plan:188). Do not promise insurance in the DPA. Get a quote for RC Pro with cyber cover anyway; a single breach of 178k records could exceed a year of fees. | Nothing in the DPA |
| Sub-processors | Cloudflare, Resend, SES listed; you "remain liable for them" (6.4) | **Exposed.** These accounts are in GreenJobs' name and billed to GreenJobs (handover/ACCOUNTS.md:3-6). They are GreenJobs' own providers, not yours. Clause 6.4 makes you answer for Cloudflare's and Resend's failures. | Change 3 |
| Missing sub-processors | The plan runs the export bot and the CV transfer "from a cloud host" (PLAN_CONTINUITY_v2.md:72,83), and "us" includes your AI agents (:109) | **Exposed.** If that cloud host is in your account, or an AI tool sees member data, it is your sub-processor and is not listed. That would breach clause 6.4 on day one. | Change 4 |
| Transfers to the US | Schedule 2 says "To verify" | Exposed only if you are the one engaging the US providers. Once they are GreenJobs' providers (change 3), GreenJobs relies on its own contracts with them (their DPAs, the EU-US Data Privacy Framework or standard clauses). | Change 3; delete "To verify" |
| Breach notice | 24 hours | Tight for one person who may be asleep, travelling or ill. Not required by law: the processor must notify "without undue delay"; 72 h is the controller's deadline to the regulator, so 72 h for you is too long. 48 h is normal and realistic. | Change 5 |
| Audits | Audits and inspections "on reasonable notice", no limits | Exposed to cost and time. | Change 6 |
| Return and deletion | 30 days, written confirmation | Fine. Almost all data already sits in GreenJobs' accounts; only your local copies need deleting. | Keep 30 days |
| Assistance (rights requests, impact assessments) | Unlimited, free | Small risk of unpaid work. | Change 7 |
| Instructions | "This agreement and the Controller's written emails" | Fine, but anyone at GreenJobs could instruct you. | Change 8 |
| Strategies access | Not mentioned | **Exposed.** You will log in to Strategies' admin area and run an overnight bot. Nobody has checked this fits GreenJobs' contract with Strategies (C_greenjobs_migration_nov.md:86). If Strategies complains, it should be GreenJobs' problem, not yours. | Change 9 |
| Security promises | Clause 8 | Mostly fine, and you can deliver them. "Restore tested" next to daily backups reads as a daily test; the proposal says quarterly. | Change 10 |
| Governing law | "[England and Wales / Ireland] to match the main contract" | Unfinished; there is no main contract. | Change 2 |
| Which entity | "[GreenJobs Ltd / Gaia Talent Ltd]" | GreenJobs Ltd is named in the proposal, on the sites and in the letter of intent; it holds the member relationship. Gaia Talent Ltd only pays. | Change 11 |
| Who signs | Blank title | Keith signs as a director of the controller. You sign as yourself. | Change 11 |

What already protects you (keep it):
1. Clause 7: GreenJobs confirms it has a lawful basis and decides retention and the consent question. Good.
2. Clause 3.5 and 4.3: no marketing, profiling or AI training; you do not read special-category data in CVs. Good.
3. Clause 10: data in GreenJobs' accounts stays with GreenJobs; your access is simply removed. Good.
4. Clause 6.2: confidentiality limited to you alone. Good, as long as change 4 is true.

---

## 3. Minimum changes (one sentence each)

1. **Add a liability cap:** add "Each party's total liability under this agreement is limited to the fees paid or payable by the Controller to the Processor in the 12 months before the claim, and neither party is liable for indirect or consequential loss, loss of profit or loss of business", because today your personal exposure is unlimited and there is no other contract to cap it. (This cannot stop a regulator's fine or a member suing you directly, but it caps what GreenJobs can recover from you.)
2. **Fix governing law:** change clause 12.2 to "This agreement is governed by the laws of Ireland and the Irish courts have exclusive jurisdiction", because there is no main contract to "match" and Ireland is where the client and its regulator are.
3. **Make Cloudflare, Resend and SES GreenJobs' own providers:** retitle Schedule 2 "Service providers contracted directly by the Controller", state that the Controller holds these accounts, accepts each provider's terms and data processing agreement (including its transfer mechanism), and that the Processor is not liable for them, and limit clause 6.4 "remain liable" to sub-processors the Processor itself engages, because the accounts are in GreenJobs' name and you should not answer for Cloudflare's or Resend's failures.
4. **List or remove your own tools:** either run the export bot and the CV transfer inside GreenJobs' own Cloudflare account, or add the actual cloud host to a new "Processor's sub-processors" list, and either keep member data out of AI tools or list that provider too, because an unlisted sub-processor would breach the contract on day one.
5. **Breach notice:** change "within 24 hours" to "without undue delay and in any case within 48 hours", because 24 h is unrealistic for one person and 48 h still leaves GreenJobs a full day for its 72-hour duty.
6. **Audits:** add "Audits are first by written questionnaire and documents; an inspection needs 30 days' notice, at most once a year unless a breach or a regulator requires it, in working hours, at the Controller's cost", because open-ended audits cost you time you cannot bill.
7. **Assistance:** add "Assistance beyond the routine operation of the boards is charged at the Processor's agreed rate", because rights requests and impact assessments can take days.
8. **Instructions:** in clause 6.1 change "the Controller's written emails" to "written emails from Keith Molony or a person he names in writing", because you need to know whose instruction counts.
9. **Strategies access:** add to clause 7 "The Controller authorises the Processor to access the Strategies admin area and run the exports on its behalf, and confirms this is allowed under its contract with Strategies", because a dispute with Strategies over the bot should land on GreenJobs.
10. **Backups:** change clause 8.6 to "Daily database backups to the Controller's storage; a restore tested each quarter", because that is what the proposal promises and what you can prove.
11. **Parties and signature:** name "GreenJobs Ltd, company number [from the Irish Companies Registration Office], registered office [ ]", and sign as "Keith Molony, Director, duly authorised", because GreenJobs Ltd holds the members and the proposal is addressed to it; add Gaia Talent Ltd only if Keith says it holds the member data.
12. **Your own details:** write "Debanjan Mazumdar, entrepreneur individuel, trading as ProdCraft, [address], France" and add the SIRET only once it exists, because you cannot sign as a registered business that is not yet registered (and see section 0).
13. **Tidy-up:** rename "Schedule 2" to "Schedule 1" (there is no Schedule 1), because a sloppy contract invites questions.

---

## 4. Must NOT go to the client

1. The line "DRAFT for the operator to check; not legal advice. Not for the client until the operator approves."
2. The whole "Operator flags (delete before sending)" block, including the internal file paths and the line that ProdCraft is still a *projet* and the SIRET is unconfirmed.
3. Clause 11.1's "the operator should confirm this still holds". Replace with: "The UK recognises EEA states as adequate for UK GDPR transfers."
4. Every "To verify" cell in Schedule 2.
5. Anything about the permit, the Préfecture, the letter of intent or registration timing. That is your business, and it is handled with your lawyer, not in a GreenJobs contract.
6. This review.

---

## 5. Order of play

1. Ask the immigration lawyer the section 0 question (today or tomorrow).
2. If cleared: make changes 1-13, delete the items in section 4, get GreenJobs Ltd's company number from Keith or the CRO, send for e-signature.
3. If not cleared: tell Keith the downloads will be run by GreenJobs' staff into GreenJobs' storage, and hold the DPA until you are authorised. The PLAN_CONTINUITY_v2 fallback (unsigned Mon 30 12:00 = release blocker) already covers the timing.
