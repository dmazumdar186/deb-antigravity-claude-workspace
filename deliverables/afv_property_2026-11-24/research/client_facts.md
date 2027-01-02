# AFV Property Services — client fact sheet (source of truth for every worker)

Sources: `research/spec.txt` (client spec AFVPS-SPEC-WEB-001-R01, 3 pages, received 2026-11-24) and its embedded images (`research/spec_images/`). Operator answers recorded 2026-11-24. Anything not here is UNKNOWN: write it as a `[bracketed placeholder]` and add it to the client question list. Never invent a phone number, address, company number, testimonial, listing, statistic, award or review.

## Client
- Company: **AFV Property Services Ltd** (logo text). Contact: Axel (first name only; surname, role title, email, phone, address, company number: UNKNOWN). New company, launching.
- **Legal name today: AFV Investment Ltd.** Axel is asking his accountant to rename it **AFV Property Services Ltd** (not yet done, as of 2026-11-24). Site/footer must not state a legal name, company number or registered office until confirmed: use the trading name "AFV Property Services" and a `[registered company name and number]` placeholder.
- Axel's covering message (2026-11-24, paraphrased): he sent the spec as the requirements; he **wants to create his business email address**; "you can use this submission to start with"; he may add things along the way. So: business domain + mailboxes are in scope (domain UNKNOWN; mailbox provider: Zoho (Axel decided 2026-11-26); count UNKNOWN).
- Tagline (verbatim): "Better homes, better value." / "We make property simpler."
- Logo (`spec_images/photo_013.png`, 403x403 PNG; note `logo.png` is actually a house photo): serif "AFV" monogram in navy, thin navy roof outline with small four-pane window above, gold swoosh through the A, gold rule with diamond below, "AFV Property Services Ltd" in small serif.
- Colours (approx., from the PDF): navy #13275A (headings #0F2B5B), gold #D49A3A (rules #D98F1E), white, text #333333; photos carry brick red ~#B5532F.
- Type in the PDF: serif headings (Noto Serif-like, bold), sans body (Open Sans-like).
- Photos in the PDF (AI-looking UK residential scenes): 1930s red-brick semi with bay windows; Victorian red-brick terraces; modern red-brick detached; white coastal cottage with flint wall by a beach (Suffolk-like). Files: photo_001, photo_002, photo_013, banners photo_014/015.

## Spec (verbatim essentials; full text in spec.txt)
1. Objective: professional website that explains services, shows where they operate, generates property enquiries. Phase 1 = core website + six lead-capture pages. Priorities: motivated sellers incl. homeowners facing repossession, property wholesaling, rentals.
2. Core website pages: Home, About Us, Sell Your Home, Homes for Sale, Areas We Cover, Blog, Contact. Mobile/tablet/desktop. Link to Facebook and Instagram (handles UNKNOWN). Client updates content themselves. Local property imagery; space for testimonials and case studies. Enquiry category selector: buying, selling, rentals, wholesaling, investing, repossession, contractor enquiries.
   Areas: Leiston, Saxmundham, Old Oak Common, North Acton, Balsall Common, Solihull, Birmingham Airport and the NEC, HS2 Interchange, Washwood Heath, Birmingham Curzon Street, Sellafield.
3. Six lead-capture pages, each its own link: First-Time Buyers, Buy a Home, Sell a Home, Property Wholesaling, Facing Repossession, Rentals. Each: short video + form (name, email, optional message). Save the enquiry BEFORE asking for a callback number. Immediate email alert when a callback is requested. Downloadable guide where relevant.
4. Design references: Core — Build Team (https://www.buildteam.com/), CT Homes (https://www.cthomesllc.com/). Lead page — We Buy Homes Fast UK (https://webuyhomesfastuk.com/). More examples to come.
5. Launch: basic SEO; track visits, completed forms, callback requests. Goal: Google page 1, work towards top-5 for selected local searches. Later stages: CRM integration, lead-source tracking, campaign spend, cost per lead, enquiry quality, ~6 months automated email follow-up. Target once established: up to 6 hours/month to manage and improve.
6. Quote must show: Phase 1 total; cost of each later stage; ongoing fees. Itemise: core website and handover; landing-page template and cost per page; content and media; SEO and local keyword research; analytics; CRM and email automation; hosting and maintenance. Include delivery times, VAT, third-party fees. Confirm what we need from them to start and what access they receive at handover.

## Operator decisions (2026-11-24)
- Supplier: ProdCraft, signed "Debanjan, Founder, ProdCraft, debanjan@prodcraft.fyi". ProdCraft is head of operations and head of technology for AFV long-term.
- Currency EUR (operator rule 2026-11-24: all prices always in euros, every client). **No VAT charged by ProdCraft for now** (registration in progress). Website: €1,599 (€750 now, €849 once live on AFV's own domain); domain registered by AFV; SEO priced separately.
- Quote price point: between conservative and UK market standard (operator may add ~£100 himself).
- All email alerts (enquiries, callbacks) go to **debanjan@prodcraft.fyi only** until handover; also Telegram (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID).
- Imagery: Gemini / OpenAI image models (via OpenRouter, OPENROUTER_API_KEY) first; Higgsfield (HIGGSFIELD_API_KEY) only as fallback, hard cap €10 total media spend.
- Hosting: Cloudflare Pages (CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID). Never github.io. Git: workspace repo, pushed to main.
- Hero concept (operator): scroll-driven build — a house rises wall by wall, becomes a skyscraper, then pulls out into a whole community with roads. Realistic, modern, not heavy.

## Spec R02: About page (AFVPS-SPEC-WEB-002-R01, received from the operator 2026-12-29)
- Scope: the About page. Ten sections, wording supplied and approved by AFV. Original kept locally in `research/spec/` (gitignored, public repo). Wording on the page: `site/content/about.json`.
- Founder: Axel Vilocy, civil engineer with over a decade of professional experience (client's statement).
- Company name in the approved copy: "AFV Property Services Ltd". Registration of that name is still unconfirmed (see Client above).
