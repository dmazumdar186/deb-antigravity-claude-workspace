# Human-eye review: laptop 1440

Reviewer: eye worker (laptop). Date: 2026-11-24. Viewport: laptop1440 (default motion).

Method: read the pixels of 45 images. That is 34 `-top` shots and 11 `__full` shots. Each full shot was re-tiled side by side into a single image (no crop, no content change) so text stays legible.

Not read, to keep near the image budget: hero-scroll-0, buy-a-home form duplicate, first-time-buyers form, property-wholesaling form, sell-a-home form, terms, and areas balsall-common, birmingham-airport-nec, birmingham-curzon-street, leiston, north-acton, old-oak-common and washwood-heath. All the `-reduced` variants were also skipped. Each skipped shot is a duplicate of a template that was reviewed.

**Verdict: no P1. 8 P2. 22 P3.**

The site reads premium and serious within 10 seconds. The navy and gold palette, the serif display type and the restraint all work. The 3D hero is distinctive.

The weak points are a handful of details that look unfinished, and some inconsistency between pages that makes the site feel as if two people wrote it.

## P2: noticeable

| # | File | Element | What a picky client would say | Fix |
|---|------|---------|-------------------------------|-----|
| 1 | laptop1440__home__hero-scroll-0.3-top.png | Hero "We look for the value." | "There's a hard horizontal line across the sky, right through my headline. It looks like a render glitch." | Feather the haze/sky edge (soft gradient), or extend the sky plane so no seam sits at y≈280. |
| 2 | laptop1440__home__default-top.png, laptop1440__home__hero-scroll-0.15-top.png | Hero subtitle "AFV Property Services helps people buy, sell and rent homes…" | "The second half of the sentence sits on red brick and roofs, so it's hard to read." | Widen and darken the left navy scrim so it covers the whole text block (≥55% of the width), or cap the subtitle width at about 440px. |
| 3 | laptop1440__facing-repossession__default-top.png (also the full shot) | PDF link "Facing repossession: where to get free help (PDF, 2 pages)" | "The icon looks like an empty tick-box. Do I have to tick it?" | Replace it with a document/download icon in gold, and keep a clear affordance that it's a download. |
| 4 | laptop1440__areas-hs2-interchange__default-top.png vs laptop1440__areas-solihull__default-top.png | Area hero photo | "Two different area pages use the identical street photo. It looks templated." | Give HS2 Interchange its own image, or a neutral graphic or map crop. |
| 5 | laptop1440__404-test__default-top.png | 404 body copy | "The heading and buttons are centred, but the sentence underneath is pushed to the left." | Centre the body copy: `text-align:center; margin-inline:auto` on the paragraph. |
| 6 | laptop1440__contact__default-top.png (also the full shot and the category-open shot) | "Other ways to reach us: We do not publish a phone number yet." | "'Yet' makes us sound like we're not open for business. It's the only 'other way' and it says there isn't one." | Either add a number or email, or reword the copy so it's positive ("Leave your number and we'll call you at a time that suits you"). Drop "yet". |
| 7 | laptop1440__about__default__full.png | Founder and Where we work section | "The Founder column has two lines and then a big empty space next to a tall stack of area cards. It looks unfinished." | Give the founder block substance (photo, two or three lines of bio) or move "Where we work" to a full-width row below. |
| 8 | Landing pages (sell-a-home, first-time-buyers, buy-a-home, rentals, property-wholesaling) vs the main site | CTA labels | "The header says 'Get a callback' on some pages and 'Request a callback' on others. The form titles are different again. It feels like two people built it." | Choose one label (for example "Get a callback") for the header and the primary buttons across the site. |

## P3: polish

| # | File | Element | Note | Fix |
|---|------|---------|------|-----|
| 1 | about-top | H1 | Orphan "answers." | Balance the wrap (`text-wrap: balance`) or shorten the H1. |
| 2 | sell-your-home-top | H1 and lede | Orphans "options." and "you." | Use `text-wrap: balance` / `pretty` on h1 and the lede site-wide. |
| 3 | sell-a-home-top, first-time-buyers-top | Form intro | Orphan "away." | Same as P3-2. |
| 4 | contact-top | Lede | Orphan "back." | Same as P3-2. |
| 5 | areas-hs2-interchange-top | Lede and H2 | Orphan "M42." "Property help in HS2 Interchange" reads oddly for a station. | Use "Property help around HS2 Interchange" and balance the wrap. |
| 6 | All forms (shown best in sell-a-home-top) | Consent row | "(optional)" floats on the far right, detached from the checkbox text. | Put "(optional)" inline after the label text. |
| 7 | Full shots of sell-your-home, facing-repossession, contact, homes-for-sale and areas-solihull | Form | An empty ~80px gap between Message and the consent row while Turnstile loads. Good for layout stability, but it looks blank in screenshots. | Add a subtle placeholder ("Checking you're human…") in the reserved slot. |
| 8 | contact__category-selector-open-top | Select | Native blue OS highlight is off-brand. "Choose one" is a selectable option. | Make the placeholder option `disabled hidden`. A custom listbox is optional. |
| 9 | areas__default__full | Region grids | Two-card rows leave a third of the row empty. West Cumbria has one card alone. The page has no imagery. | Use a 2-up grid for 2-card regions, and add a small region map or thumbnail. |
| 10 | areas-solihull__default__full | Layout | The left column ends about 500px above the bottom of the form, leaving an empty block. | Make the form sticky, or move "Nearby" and a CTA into the left column. |
| 11 | blog-possession-claim…__full, blog-first-time-buyer-checklist-top, blog-questions…-top | Article | No hero image (although the index cards have one), and the right 40% of the page is empty. | Show the card image under the H1, or add a sticky "Talk it through" aside. |
| 12 | blog__default-top | Card titles | The middle card's title runs to 3 lines, so its excerpt sits lower than the excerpts in the other cards. | Clamp titles to 2 lines, or align the excerpts with grid rows. |
| 13 | areas-sellafield-top | Photo | Shows a Lake District mountain valley, but Sellafield is on the flat coast. A local would notice. | Use a coastal West Cumbria image. |
| 14 | home default and 0.15/0.3/0.55/0.75 | Header | The header bar is translucent grey over the hero but cream on every other page. | Make it solid cream, or a navy glass over the hero. |
| 15 | home__hero-scroll-0.95-top | Hero exit | A leftover strip with the Find/Value/Simplify progress bar sits above "Who we help". | Fade the progress UI out before the pinned section releases. |
| 16 | home__default__full | Full page | About 2,000px of empty navy below the hero (the scroll-pinned track). Fine in a live scroll, but check the no-JS fallback. | Confirm the no-JS fallback collapses the track. |
| 17 | rentals-top | H1 | "Let's" uses a straight apostrophe. Elsewhere the site uses curly ones ("AFV’s"). | Use a typographic apostrophe. |
| 18 | sell-a-home, first-time-buyers, property-wholesaling | Video caption | The identical "(16 seconds, no sound)" caption appears on every landing page, with the same film under different posters. | Drop the brackets ("16-second animated film, no sound") and keep it consistent. |
| 19 | sell-your-home__default__full | Situations list | "(please see our free-help page first)" is in brackets. | Use the link text without brackets: "see free help first". |
| 20 | facing-repossession__form-step-1-filled-top | Sticky header | Ghost text from the scrolled content shows through behind the logo. | Raise the header's background opacity or blur. |
| 21 | All pages | Logo lockup | "AFV Property Services Ltd" under the mark is about 6px and unreadable at 1440. | Enlarge the lockup or drop the sub-line in the header. |
| 22 | complaints-top, privacy-top | Copy | Complaints uses "start your message with 'Complaint'" because there is no Complaint category. The privacy notice names "ProdCraft" as the site runner, which is correct as a processor disclosure but needs the client's sign-off. | Add a "Complaint" enquiry type, and confirm the processor wording with the client. |

## PASS (no defects beyond those above)

- home__hero-scroll-0.55-top and 0.75-top: hero frames read premium.
- homes-for-sale: the empty state is honest and has a clear CTA.
- buy-a-home default and form-filled: pass.
- property-wholesaling-top and rentals-top: pass apart from the P3 notes above.
- contact form-filled: pass.
- cookies-top: pass.
- areas-saxmundham-top: pass.
- facing-repossession: the free-help-first panel is strong.
- sell-your-home form-filled: pass.
