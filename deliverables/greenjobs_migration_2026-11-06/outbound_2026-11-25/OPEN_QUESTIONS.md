# Services Agreement: open questions for the operator (internal, never sent)

**Status 24 Nov 2026: all 16 answered** (`OPERATOR_ANSWERS_SA_2026-11-24.txt`): Q2-Q4 and Q6 replaced by the operator's own terms (€1,500 due by Wed 31 Mar 2027 whatever happens; fixed 6-month term, renewal only by written agreement; fixed VAT sentence; 14 days from invoice); every other question took the default below. Still open: DPA clause 2 (30 days' notice) conflicts with the fixed term; see SERVICES_AGREEMENT_SOURCES.md, conflict 1.

Each needs an answer before the agreement goes to Keith. Replace the matching `[OPERATOR: ...]` in `SERVICES_AGREEMENT_GREENJOBS_PRODCRAFT.md`, then rebuild the PDF. Sources: `SERVICES_AGREEMENT_SOURCES.md`.

1. **When does the first €600 month start?** (clause 6.1)
   Sources conflict: "starting now" (LinkedIn, before 29 Oct), "the first month when you sign" (9 Nov email), "from the day the front end goes live" (5 Oct offer).
   Default: from the switch-over, Thu 3 Dec 2026, invoiced that day. Reason: one of the sourced options, nothing is billed for preparation, and check it first against your own start-date constraints recorded on 10 Nov.

2. **Exact due date of the €1,500 one-off fee in Q1 2027?** (clause 6.2)
   Default: invoiced Mon 4 Jan 2027, due by Wed 31 Mar 2027. Reason: Keith's budget arrives "Q1"; giving him the whole quarter matches what he agreed.

3. **Is the €1,500 still owed if the agreement ends before Q1 2027?** (clause 6.2)
   Default: yes, it falls due on the date the agreement ends if that is earlier. Reason: it pays for the switch-over already delivered; otherwise 30 days' notice in December voids it.

4. **Minimum term and 6-month price lock?** (clauses 6.1, 7.1)
   Sources: 30 Sep proposal "three-month minimum"; 5 Oct offer "€600 fixed for 6 months", no minimum; DPA 30 days' notice.
   Default: no minimum term; €600 fixed for 6 months from the switch-over. Reason: matches the offer Keith answered and the DPA; a cost-cutting MD signs faster without a lock-in, and question 3 protects the €1,500.

5. **Invoice payment period?** (clause 6.3)
   Default: 14 days from the invoice date. Reason: the monthly fee is already agreed as upfront; 14 days is short but normal for a sole trader.

6. **VAT wording on the fees?** (clause 6.3)
   Default: "Fees are stated without VAT; VAT is added or the reverse charge applies as the invoice states." Confirm your VAT status before choosing. Reason: no source states it, and a wrong line on a cross-border invoice is costly to fix.

7. **Which company is invoiced?** The DPA names GreenJobs Ltd; Keith's team said Gaia Talent Ltd pays (16 Nov review, Q12).
   Default: GreenJobs Ltd, as in both agreements, unless Keith asks in writing for Gaia Talent Ltd. Reason: the payer should be the contracting party.

8. **Late payment and suspension?** (not in the draft)
   Default: add "If an invoice is unpaid 14 days after it is due, the Supplier may pause maintenance (not the running boards) after 7 days' written notice." Reason: the only lever a one-person supplier has; the boards stay live so there is no harm to members.

9. **Deemed acceptance: N working days?** (clause 5.3)
   Default: 10 working days after the switch-over (Wed 16 Dec 2026). Reason: it ends with the 10 working days of daily checks already promised (9 Nov plan, runbook 3-16 Dec).

10. **Service levels: targets or commitments?** (Schedule 2.8)
    The 30 Sep proposal made them commitments (99.9% uptime, 1 day / 4 h response, 2-day changes).
    Default: targets, reported monthly, no service credits, remedy is to fix. Reason: hosting is Cloudflare's, and one person cannot guarantee a 4-hour response on every day of the year.

11. **Intellectual property details?** (clause 8.1) Sourced: "All infrastructure, data and source code belong to GreenJobs Ltd."
    Default: ownership of the source code passes on payment of the €1,500; the Client may use everything meanwhile; the Supplier keeps its general tools, scripts and know-how not specific to GreenJobs. Reason: the €1,500 is deferred to Q1, and reusable tooling should not be given away.

12. **Handover date for the runbook, test register and source repository?** (clause 8.2)
    Default: within 10 working days after the Client opens a code account in its own name (internal target was Fri 11 Dec). Reason: the date depends on a Client step, so it should not be fixed alone.

13. **The eight other network domains: in or out?** (clause 1.4)
    Proposal and DPA ruling: out of scope, "quoted separately"; the run plan forwards them at the switch and Diana's 123 Reg guide already covers it.
    Default: forwarding to greenjobs.co.uk set up once at the switch-over, no extra fee; no separate sites. Reason: it is already built and keeps those domains from going dark on 6 Dec; saying so closes the "quoted separately" promise.

14. **Working days: whose public holidays?** (clause 11.2)
    Default: Ireland and France both. Reason: the Supplier works from France, the Client from Ireland; response targets should not run on either's holidays.

15. **One cap: add a sentence to the DPA?** (DPA clause 12.1)
    Default: yes, before sending: "This cap is shared with the Services Agreement between the parties; it is one cap for both." Reason: the DPA prevails on data protection, so read alone it could carry a second cap.

16. **Publicity for the migration?** The 5 Oct offer made the migration €0 against a LinkedIn post, page posts and a testimonial; the LinkedIn deal restated no scope.
    Default: leave it out of the contract and ask Keith for a testimonial after acceptance. Reason: a condition nobody can measure only invites dispute.
