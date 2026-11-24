# Advisory memo: what each seat requires before the Phase-1 launch

Date: 2026-11-24. Scope: AFV Property Services core website (Home, About Us, Sell Your Home, Homes for Sale, Areas We Cover, Blog, Contact) and six lead pages (First-Time Buyers, Buy a Home, Sell a Home, Property Wholesaling, Facing Repossession, Rentals). Panel: `EXEC_PANEL.md`. Client facts: `../research/client_facts.md`.

**Not legal advice.** This memo is an operational checklist built from public regulator and government sources, checked on 2026-11-24. Where AFV's obligations turn on facts only Axel holds, it says so and adds a client question. AFV should confirm its regulatory position with a solicitor or the relevant regulator.

Format: every requirement is a testable line `[ID] requirement | test`. Sources follow each section. Where the source was a secondary summary rather than the regulator's own text, it is marked (secondary).

---

## A. The regulatory picture that drives the site

These findings decide which pages can go live and what they may say.

1. **Estate agency work is defined by acting for a client.** The Estate Agents Act 1979 applies to things done in the course of a business "pursuant to instructions received from another person ... who wishes to dispose of or acquire an interest in land" (s.1(1)). Reading: when AFV buys a house for itself as principal, that purchase alone is not done on a client's instructions; when AFV introduces a seller's house to an investor (wholesaling/sourcing), or finds a property for a buyer, it is acting for someone else. Source: https://www.legislation.gov.uk/ukpga/1979/38/section/1
2. **Property sourcing is estate agency work.** Trading Standards (NTSELAT) lists a business that introduces buyers or investors to a "property deal" ("property sourcing") as estate agency work, including with no physical premises. Sources: https://www.businesscompanion.info/focus/ntseat-advice-for-estate-agents/information-for-people-who-are-working-as-an-estate-agent ; Property Redress guide: https://www.propertyredress.co.uk/resources/property-sourcing
3. **Redress scheme membership is mandatory for residential estate agency work** (Estate Agents (Redress Scheme) Order 2008 made under s.23A), and there are two approved schemes: The Property Ombudsman and Property Redress. Sources: https://www.legislation.gov.uk/ukpga/1979/38/section/23A ; https://www.businesscompanion.info/focus/ntseat-advice-for-estate-agents/information-for-people-who-are-working-as-an-estate-agent
4. **Lettings agency and property management work in England also require redress membership** (SI 2014/2359, in force 1 October 2014; penalty up to £5,000). Sources: https://www.legislation.gov.uk/uksi/2014/2359/contents/made/data.pdf ; https://www.gov.uk/government/publications/lettings-agents-and-property-managers-redress-schemes/lettings-agents-and-property-managers-which-government-approved-redress-scheme-do-you-belong-to
5. **Client money protection** is required for property agents in England's private rented sector who hold client money (SI 2019/386, from 1 April 2019; enforced by local authorities, no transitional period). Sources: https://www.legislation.gov.uk/uksi/2019/386/made ; https://www.gov.uk/government/publications/mandatory-client-money-protection/mandatory-client-money-protection-enforcement-guidance-for-local-authorities
6. **HMRC AML supervision**: trading as an estate agency business without HMRC registration is a criminal offence; letting agency businesses are in scope since 10 January 2020; HMRC's guidance puts property sourcing / deal packaging in the estate agency scope; register before trading and complete a risk assessment first. Sources: https://www.gov.uk/guidance/registration-guide-for-estate-agency-businesses ; https://www.gov.uk/guidance/money-laundering-supervision-for-letting-agency-businesses ; https://www.gov.uk/hmrc-internal-manuals/anti-money-laundering-guidance-for-supervised-businesses/amlg2200 ; https://www.gov.uk/guidance/money-laundering-regulations-register-with-hmrc
7. **Quick-sale / "we buy" firms are a known enforcement target.** The OFT's 2013 study found discounts of up to 53% and took undertakings from four firms; the ASA ruled against "We Buy Any House" because the firm generally did not buy directly (and the ruling suggested it may need redress membership); the ASA found "Cash in Bank in 7 Days 'Guaranteed'" misleading (Rapid Sale) and required material information in speed-led ads (Property Rescue). National Trading Standards has warned about "quick sale agents". Sources: https://www.gov.uk/cma-cases/providers-in-the-quick-house-sales-sector-investigation ; https://assets.publishing.service.gov.uk/media/555de48540f0b669c400014b/oft1499.pdf ; https://www.asa.org.uk/rulings/eclectic-financial-solutions-ltd-a14-276823.html ; https://www.asa.org.uk/rulings/rapid-sale-a15-304018.html ; https://asa.org.uk/rulings/property-rescue-ltd-a16-333913.html ; https://www.nationaltradingstandards.uk/news/bbc-radio-4-report-on-quick-sale-agents
8. **DMCC Act 2024 unfair commercial practices** replaced the CPRs from 6 April 2025: fake reviews and concealed incentivised reviews are banned outright (Schedule 20), plus misleading actions, misleading omissions (including drip pricing of mandatory fees) and aggressive practices; the CMA can enforce directly. Sources: https://www.gov.uk/government/publications/unfair-commercial-practices-cma207/unfair-commercial-practices ; https://www.gov.uk/government/publications/fake-reviews-cma208 ; https://cms.law/en/gbr/legal-updates/the-dmcc-act-consumer-elements-come-into-force-from-6-april-2025 (secondary)
9. **Rentals (England):** from 1 May 2026 landlords and letting agents must not ask for, encourage or accept offers above the advertised rent, and must not ask for more than one month's rent in advance. Source: https://www.gov.uk/guidance/renting-out-your-property-guidance-for-landlords-and-letting-agents/rental-bidding-a-guide-for-landlords

**Consequence for launch:** pages that offer estate agency, sourcing/wholesaling or lettings services to the public should not go live until Axel confirms which activities AFV performs and which registrations are in place (redress, HMRC AML, CMP if holding client money). Pages for AFV buying direct as principal carry a lower regulatory load but the highest advertising risk (item 7). See MUST items 1-3.

---

## B. Seat requirements (testable lines)

### Seat 1: CEO
- [CEO-1] The footer shows the trading name "AFV Property Services" and a `[registered company name and number]` placeholder until the rename from AFV Investment Ltd is confirmed; at launch it shows registered name, company number, registered office address and place of registration. | test: footer on every page contains all four once confirmed; none of them before.
  Source: GOV.UK requires the registered number and registered office address on websites: https://www.gov.uk/running-a-limited-company/signs-stationery-and-promotional-material ; regulations: https://www.legislation.gov.uk/uksi/2015/17/part/6
- [CEO-2] Every service page states plainly whether AFV is buying the property itself, or introducing it to another buyer/investor, or acting as agent. | test: each of Sell Your Home, Sell a Home, Property Wholesaling, Facing Repossession, Rentals has one sentence naming AFV's role. Source: ASA ruling on a "we buy" firm that did not buy directly: https://www.asa.org.uk/rulings/eclectic-financial-solutions-ltd-a14-276823.html
- [CEO-3] Redress scheme name and membership number appear on the site wherever AFV does estate agency, sourcing or lettings work, with a link to the complaints procedure. | test: footer/Contact page shows scheme + number, or the page offering that service is not live. Sources: A.3, A.4 above.
- [CEO-4] No page claims an award, accreditation, statistic, review, years of experience or number of homes bought unless Axel supplies evidence. | test: grep for numerals and words "award", "trusted by", "rated", "years" returns only sourced items.

### Seat 2: Head of Sales
- [SAL-1] Two-step form: step 1 saves name, email, category and optional message to D1 before step 2 asks for a callback phone number (spec §3). | test: submit step 1, abandon step 2; the row exists in D1 and an enquiry alert is sent.
- [SAL-2] A callback request sends an email alert to debanjan@prodcraft.fyi and a Telegram message within 60 seconds. | test: 3 test submissions, alert timestamps minus submission timestamps all ≤ 60 s.
- [SAL-3] After submission the page says what happens next in plain words (who calls, roughly when) without a time promise AFV has not agreed. | test: thank-you text reviewed against Axel's answer to Q7.
- [SAL-4] No false urgency: no countdown timers, "only X slots left", or "offer expires" text unless the deadline is real and enforced. Source: DMCC Act banned practices and aggressive practices, CMA207: https://www.gov.uk/government/publications/unfair-commercial-practices-cma207/unfair-commercial-practices | test: grep for "today only", "limited", "expires", "slots".
- [SAL-5] Speed claims ("sell in 7 days", "offer in 24 hours") appear only if AFV can meet them in every case, and conditions are on the same screen. Source: https://www.asa.org.uk/rulings/rapid-sale-a15-304018.html ; https://asa.org.uk/rulings/property-rescue-ltd-a16-333913.html | test: every speed claim has a written evidence note from Axel in `research/claims_evidence.md`.

### Seat 3: Head of Marketing & Advertising
- [MKT-1] Testimonials and case-study blocks ship empty (layout only, hidden) until real, consented, verifiable reviews exist; no AI-written or placeholder reviews ever render publicly. Source: fake reviews banned, CMA208: https://www.gov.uk/government/publications/fake-reviews-cma208 | test: production HTML contains no testimonial text; any future review has a source record (name/consent/date).
- [MKT-2] No "we buy any house", "best price", "highest price", "market value" or "cash buyer" claim unless true for every case; if used, "cash buyer" means AFV has the funds itself, evidence held. Source: https://www.asa.org.uk/rulings/eclectic-financial-solutions-ltd-a14-276823.html ; OFT findings on discounts https://www.gov.uk/cma-cases/providers-in-the-quick-house-sales-sector-investigation | test: grep list returns zero, or each hit has an evidence note.
- [MKT-3] Sell pages say that a direct sale is usually below open-market value and that the seller can take independent advice and compare with an estate agent valuation. Source: OFT study (discounts up to 53%): https://assets.publishing.service.gov.uk/media/555de48540f0b669c400014b/oft1499.pdf ; misleading omissions, CMA207 link above | test: sentence present on Sell Your Home, Sell a Home, Facing Repossession.
- [MKT-4] Any fee a seller, buyer, investor or tenant may pay (sourcing fee, admin fee, legal fees) is stated up front with the headline offer, not later. Source: drip pricing as a misleading omission, CMA207: https://www.gov.uk/government/publications/unfair-commercial-practices-cma207/unfair-commercial-practices | test: each lead page shows "Fees:" with the amount or "none".
- [MKT-5] AI-generated imagery is not presented as a specific property AFV owns, sold or lists; Homes for Sale uses only real photos of the listed property. | test: alt text and captions on generated images say "illustrative"; listing photos have a source record.
- [MKT-6] Homes for Sale listings carry NTSELAT Part A material information (price, council tax band, tenure; leasehold with ground rent and review period) and Part B/C items as applicable; with no live listings at launch, the page shows "No homes listed yet" rather than demo listings. Sources: https://www.nationaltradingstandards.uk/news/full-material-information-guidance-published/ ; https://www.nationaltradingstandards.uk/uploads/Material%20Information%20in%20Property%20Listings%20(Sales)%20v1.0.pdf | test: listing template has required fields; build fails if a listing lacks price, council tax band or tenure.
- [MKT-7] Facing Repossession page: (a) no debt advice or mortgage advice (no "stop repossession", no "we will deal with your lender", no recommendation on what to do about arrears); (b) a visible "Free, independent help" box above the form linking MoneyHelper, Shelter, Citizens Advice, StepChange (and National Debtline), noting free legal advice via the Housing Loss Prevention Advice Service and Breathing Space; (c) calm tone: no fear words ("before it's too late", "lose everything"). Sources: FCA debt counselling perimeter PERG 17 https://www.handbook.fca.org.uk/handbook/PERG/17/ ; sale-and-rent-back is a regulated activity PERG 14.4A https://handbook.fca.org.uk/handbook/PERG/14/4A.html ; MoneyHelper "never pay for debt advice" https://www.moneyhelper.org.uk/content/dam/maps/en/homes/problems-paying-your-mortgage-april-2026.pdf ; Shelter https://england.shelter.org.uk/housing_advice/repossession ; Citizens Advice https://www.citizensadvice.org.uk/debt-and-money/mortgage-problems/how-to-deal-with-mortgage-debts/ ; StepChange https://www.stepchange.org/debt-info/debt-collection/house-repossession.aspx | test: help box present and links return 200; grep for the banned phrases returns zero; no sale-and-rent-back offer on the page unless Axel confirms FCA authorisation (Q5).
- [MKT-8] Rentals page: rent shown is the rent; no "offers invited" or bidding wording; holding/advance payments stated in line with the one-month cap; Part A lettings information (rent, deposit, council tax band) on any rental listing. Sources: https://www.gov.uk/guidance/renting-out-your-property-guidance-for-landlords-and-letting-agents/rental-bidding-a-guide-for-landlords ; NTSELAT Part A: https://www.nationaltradingstandards.uk/news/national-trading-standards-publishes-guidance-on-part-a-material-information-for-property-listings/ | test: grep "offers over", "best offer" on Rentals returns zero.
- [MKT-9] What earns trust in 10 seconds (design requirement, judgement not law): above the fold on every lead page, a named human (Axel, first name and photo if supplied), the areas covered, a plain statement of AFV's role (CEO-2), a "no obligation, no fees" line only if true, the free-help box on Repossession, a visible way to complain/redress logo once registered, and no stock-photo grins. | test: 390 px screenshot shows these items without scrolling.

### Seat 4: Head of Sales & Advertising (paid)
- [ADS-1] No Meta pixel, Google Ads tag or remarketing tag loads before opt-in consent. Source: advertising is outside the PECR analytics exemption; ICO storage and access guidance: https://ico.org.uk/media2/mufgyf25/mind-your-banners-the-icos-approach-to-sats.pdf ; https://marketinglaw.osborneclarke.com/advertising-regulation/new-exceptions-explained-in-ico-final-guidance-on-storage-and-access-technologies-could-online-advertising-be-next/ (secondary) | test: fresh browser, no consent: network log shows zero requests to facebook.net / googleadservices.com / doubleclick.net.
- [ADS-2] UTM source/medium/campaign captured on the enquiry row (first-touch, stored server-side). | test: visit with `?utm_source=test`, submit; D1 row shows `test`.
- [ADS-3] Each ad's claim text matches the landing page claim text word for word; no ad goes live before its page passes the panel. | test: ad copy register vs page diff.
- [ADS-4] Phase 1 launches with no paid spend; any later spend has a monthly cap agreed with Axel and a ledger row. | test: ad accounts show £0 at launch.

### Seat 5: Head of Go-To-Market Engineering
- [GTM-1] Double-submit and retry create one enquiry row and one alert (idempotency key per form session). | test: submit twice in 1 s; one row, one alert.
- [GTM-2] If the email or Telegram alert fails, the failure is logged and retried, and a second channel is used. | test: break the email key in staging; Telegram still fires and an error row is written.
- [GTM-3] No marketing email or automated follow-up sequence in Phase 1. Later sequences require opt-in consent (unticked box, separate from the enquiry) or a documented soft opt-in, plus an unsubscribe in every email and a suppression list. Source: https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/guidance-on-direct-marketing-using-electronic-mail/how-do-we-comply-with-the-pecr-electronic-mail-marketing-rules/ | test: form has no pre-ticked box; no sequence configured at launch.
- [GTM-4] Two-step form converts best when step 1 is short; fields limited to name, email, category (preselected per page), optional message; step 2 phone + preferred time. | test: field count step 1 ≤ 4.

### Seat 6: CFO
- [FIN-1] No price, rate or quote figure from ProdCraft in this repository; the quote lives in Google Drive. | test: grep for "£" in `deliverables/afv_property_2026-11-24/` outside research returns no ProdCraft prices.
- [FIN-2] AFV's own pre-launch compliance costs are listed for Axel as "to confirm" items (ICO fee, redress scheme, HMRC AML registration and fee, CMP if holding client money), with the official fee page linked, not a number we guessed. ICO tier 1 fee is £52 (micro organisations: turnover ≤ £632,000 or ≤ 10 staff); £400 fixed penalty for not paying. Sources: https://ico.org.uk/fee-guide ; https://ico.org.uk/about-the-ico/our-information/fixed-penalties-for-failure-to-pay-the-data-protection-charge/ | test: Axel's checklist includes each item with its source.

### Seat 7: COO
- [OPS-1] Axel confirms in writing which of these AFV does: (a) buys property as principal, (b) introduces deals to investors for a fee (sourcing/wholesaling), (c) markets other people's homes for sale, (d) lets or manages property for landlords, (e) lets its own property. | test: answer recorded in `research/client_facts.md` with date. (Q1)
- [OPS-2] For each of (b), (c), (d): redress membership number, HMRC AML registration number and (for (d) if holding client money) CMP scheme are recorded before the matching page goes live. Sources: A.3-A.6. | test: launch checklist has numbers or the page is held back.
- [OPS-3] A named person answers callbacks; target response time agreed; out-of-hours message on the thank-you page. | test: owner name and SLA recorded.
- [OPS-4] Complaints procedure page exists (how to complain, response time, redress scheme escalation once registered). | test: /complaints returns 200, linked from footer.
- [OPS-5] Contractor enquiries are routed to a separate category and not mixed with consumer leads. | test: category value `contractor` in D1.

### Seat 8: CTO
- [CTO-1] Hosted on Cloudflare Pages at afv-property-services.pages.dev (planned) and later the business domain; never github.io. | test: DNS/URL check.
- [CTO-2] `_headers` sets Content-Security-Policy, Strict-Transport-Security, X-Content-Type-Options: nosniff, Referrer-Policy: strict-origin-when-cross-origin, Permissions-Policy, and frame-ancestors 'none'. Note: `_headers` does not apply to Pages Functions responses, so the form endpoint sets its own headers. Source: https://developers.cloudflare.com/pages/configuration/headers/ | test: `curl -I` on a page and on the form endpoint shows each header.
- [CTO-3] Cloudflare Turnstile on both form steps, token validated server-side via Siteverify (secret only in Pages env vars), reject on failure, plus a honeypot field and a per-IP rate limit. Source: https://developers.cloudflare.com/turnstile/get-started/server-side-validation/ | test: POST without token returns 4xx and writes no row.
- [CTO-4] Accessibility: WCAG 2.2 AA as the benchmark (the Equality Act 2010 reasonable-adjustments duty applies to all UK service providers; WCAG 2.2 AA is the practical way to meet it). Labels on every field, visible focus, contrast ≥ 4.5:1 (check gold #D49A3A on white fails for body text), target size ≥ 24 px, video with captions, reduced-motion fallback for the scroll-driven hero, accessible alternative to Turnstile challenge failure (phone/email shown). Sources: https://www.gov.uk/guidance/meet-the-requirements-of-equality-and-accessibility-regulations ; https://www.gov.uk/service-manual/helping-people-to-use-your-service/understanding-wcag | test: axe-core zero serious/critical; manual keyboard run of both forms; contrast tool on palette.
- [CTO-5] Mobile performance: LCP ≤ 2.5 s on a mid-range phone profile for lead pages; hero animation lazy and skippable. | test: Lighthouse mobile run per lead page.

### Seat 9: CIO
- [CIO-1] Privacy notice published and linked at each form, covering: who AFV is (controller identity and contact), purposes and lawful basis per purpose, legitimate interests (if relied on), recipients/processors (Cloudflare, email provider, Telegram, ProdCraft as processor), retention periods, rights (access, erasure, objection stated clearly and separately, withdrawal of consent), right to complain to the ICO, and whether providing data is required. Sources: https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/individual-rights/the-right-to-be-informed/what-privacy-information-should-we-provide ; checklist https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/individual-rights/the-right-to-be-informed/checklists | test: notice contains each heading; a short notice sits next to the submit button.
- [CIO-2] Lawful basis recorded: enquiry handling and callback = steps at the data subject's request before a contract (Art. 6(1)(b)), with legitimate interests (documented balancing test) for non-contract enquiries; marketing = consent only. Source: https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/lawful-basis/a-guide-to-lawful-basis/contract/ | test: record of processing names a basis per purpose.
- [CIO-3] Cookies/storage: strictly necessary items only by default; analytics either consent-gated, or (if relying on the Data (Use and Access) Act 2025 statistical-purposes exception) first-party, aggregated, not shared with a provider that uses the data for its own purposes, disclosed with a simple way to object. Default Google Analytics is not assumed to qualify. Sources: https://ico.org.uk/media2/mufgyf25/mind-your-banners-the-icos-approach-to-sats.pdf ; https://brodies.com/insights/ip-technology-and-data/storage-and-access-technologies-ico-publishes-updated-guidance-on-the-use-of-cookies-and-other-tracking-technologies/ (secondary) | test: fresh browser sets no non-essential cookie/localStorage before choice; banner has "Reject" as prominent as "Accept"; or analytics is Cloudflare Web Analytics (cookieless) documented under the exception.
- [CIO-4] Retention set and enforced: e.g. enquiries with no further contact deleted after a period AFV agrees (proposal: 12 months), alerts carry no more data than needed. There is no fixed statutory period; AFV must justify it. Source: https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/data-protection-principles/a-guide-to-the-data-protection-principles/storage-limitation/ | test: scheduled job deletes rows older than the period; dry run shows count.
- [CIO-5] ICO data protection fee paid (or exemption documented) by the controller (AFV) before launch. Source: https://ico.org.uk/for-organisations/data-protection-fee/data-protection-fee | test: ICO register entry number recorded.
- [CIO-6] Processor terms in place: ProdCraft processes for AFV under a short written agreement; alerts go to debanjan@prodcraft.fyi only until handover. | test: signed agreement filed (Drive).

### Seat 10: Head of Technology & Data
- [DAT-1] Launch KPIs defined and live (spec §5): visits; form starts; step-1 completions; callback requests; conversion = step-1 completions ÷ visits per page; callback rate = callback requests ÷ step-1 completions; enquiries by category and by source. | test: dashboard shows each with its definition.
- [DAT-2] D1 enquiry table holds only: id, created_at, page, category, name, email, message (optional), phone (step 2), preferred time, utm fields, consent flags, status. No IP stored beyond rate-limit window. | test: schema review.
- [DAT-3] Daily export of D1 to an encrypted backup outside the repo; restore tested once before launch; one-command CSV export for Axel. | test: restore into a scratch DB matches row count.
- [DAT-4] Uptime check on home and form endpoint every 5 minutes with alert to email + Telegram; synthetic form submission daily. | test: take staging down; alert arrives.
- [DAT-5] No personal data in analytics events, URLs or logs. | test: grep logs for "@".

---

## C. MUST-BEFORE-LAUNCH (prioritised, ≤ 20)

1. Axel confirms which activities AFV performs (buy as principal; sourcing/wholesaling; selling for others; lettings/management; own lets) [OPS-1].
2. For sourcing/wholesaling, agency or lettings: redress scheme membership + HMRC AML registration in place, or those pages held back [OPS-2, CEO-3].
3. Lettings with client money: CMP scheme in place, or Rentals page limited to AFV's own lets [A.5].
4. Every service page states AFV's role (buyer / introducer / agent) in one sentence [CEO-2].
5. No unevidenced claims: speed, "cash buyer", "any house", price, reviews, stats [SAL-5, MKT-2, CEO-4].
6. Testimonials and case studies hidden until real and consented [MKT-1].
7. Facing Repossession: free-help box, no debt/mortgage advice, no sale-and-rent-back offer, calm tone [MKT-7].
8. Sell pages: below-market-value and independent-advice sentence; fees up front [MKT-3, MKT-4].
9. Homes for Sale: material-information template; no demo listings [MKT-6].
10. Rentals: no bidding wording; one-month advance cap respected [MKT-8].
11. Privacy notice with all ICO-listed contents, linked at each form [CIO-1, CIO-2].
12. Consent banner: no non-essential cookies or ad pixels before opt-in [CIO-3, ADS-1].
13. ICO fee paid by AFV [CIO-5].
14. Footer company details: placeholder until rename confirmed, then name, number, registered office [CEO-1].
15. Two-step form saves step 1 before asking for phone; idempotent [SAL-1, GTM-1].
16. Callback alert ≤ 60 s to email + Telegram, with failover [SAL-2, GTM-2].
17. Turnstile with server-side validation, honeypot, rate limit [CTO-3].
18. Security headers on pages and form endpoint [CTO-2].
19. WCAG 2.2 AA checks pass, incl. reduced-motion hero and palette contrast [CTO-4].
20. Retention job, D1 backup with tested restore, uptime alert [CIO-4, DAT-3, DAT-4].

## D. CLIENT QUESTION LIST for Axel (all dated 2026-11-24)

- Q1 (2026-11-24): Which of these will AFV do from launch: buy homes with its own money; pass deals to investors for a fee (sourcing/wholesaling); market other owners' homes; let or manage homes for landlords; let homes AFV owns?
- Q2 (2026-11-24): Is AFV a member of The Property Ombudsman or Property Redress? If yes, the membership number.
- Q3 (2026-11-24): Is AFV registered with HMRC for anti-money laundering supervision? If yes, the registration number.
- Q4 (2026-11-24): For rentals, will AFV hold tenants' or landlords' money? If yes, which client money protection scheme?
- Q5 (2026-11-24): For people facing repossession, will AFV ever offer to buy and rent the home back to them? (This is FCA-regulated.)
- Q6 (2026-11-24): Has AFV paid the ICO data protection fee? If yes, the registration number.
- Q7 (2026-11-24): Who will call people back, and how fast can you promise (e.g. same working day)?
- Q8 (2026-11-24): Can you evidence any speed or money claims you want on the site (e.g. "offer within X days", "we have the cash to buy")?
- Q9 (2026-11-24): Do you charge sellers, buyers, investors or tenants any fee? What, and how much?
- Q10 (2026-11-24): Do you have real reviews or case studies we may publish, with the person's written permission?
- Q11 (2026-11-24): When the rename to AFV Property Services Ltd is done, please send the company number and registered office address.
- Q12 (2026-11-24): Which domain do you want for the site and business email, and which email provider (Google Workspace, Microsoft 365, other)? How many mailboxes?
- Q13 (2026-11-24): Facebook and Instagram handles to link.
- Q14 (2026-11-24): Do you have homes to list on Homes for Sale at launch? If yes, price, council tax band, tenure and real photos for each.
- Q15 (2026-11-24): Will you supply the short videos for the six lead pages, or should we produce them? May we show your first name and photo on the site?
- Q16 (2026-11-24): How long should we keep enquiries from people who do not go ahead (we suggest 12 months)?
- Q17 (2026-11-24): Do you plan paid ads (Meta, Google, portals) in the first months, and with what monthly budget?

## Honest gaps

- Several sources were secondary summaries (marked); the ICO storage-and-access guidance post-DUAA and CMA207 have been revised during 2025-2026; re-check before relying on wording.
- No source found setting a specific code for "property buying companies" in 2024-2026; the ASA rulings cited are 2013-2017.
- The analysis of when buying as principal falls outside s.1 is a reading of the statute, not regulator confirmation.
- Scotland/Northern Ireland differences not covered (all listed areas are in England).
