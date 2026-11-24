# iPhone 13 eye review: AFV Property Services (390 px)

I reviewed 40 source images: 34 `-top` shots and 6 `__full` shots (home, sell-a-home, facing-repossession, first-time-buyers, contact, about). To stay within the 40-image budget I covered the areas pages with the index, Birmingham Curzon Street and Sellafield, and the hero scroll with frames 0, 0.3 and 0.75. The other 8 area pages and hero frames 0.15, 0.55 and 0.95 were not opened. The full shots are 390 px wide by up to 11,210 px tall. I cut them into 2,800 px crops so they could be read at full width.

**Totals: 0 P1, 6 P2, 12 P3.** Across every image I found no horizontal overflow, no broken images, no clipped headings, and no placeholder text or developer-voice text.

## Per image

| Image | Verdict | Sev | Element | What a picky client would say | Fix |
|---|---|---|---|---|---|
| home__default-top / hero-scroll-0 | Defect | P2 | 3D hero (brick block under scaffolding) | "Looks like a video game, not a premium agent." | Use a softer, photographic render (warmer light, less saturated brick, depth of field), or a real photo with a slow push-in. |
| home__hero-scroll-0.3 | Defect | P2 | White clay-model town | "Looks unfinished, like the textures didn't load." | Texture the frame to match frame 0, or tint the clay navy/gold on purpose so it reads as a style. |
| home__hero-scroll-0.75 | PASS | - | Headline and CTA over a dark gradient | - | - |
| home__default__full | Defect | P2 | Pinned hero scroll track: about 1,600 px of empty navy in the capture before "Who we help" | "I have to scroll through two screens of nothing to reach the services." | Cut the pinned track to about 1 viewport on mobile, or drop the pin under 600 px wide and keep the frames static. |
| home__default__full, about__default__full | Defect | P2 | Cream strip (about 90 px) between the navy "Talk it through" band and the navy footer | "That white line looks like a bug." | Remove the section's bottom margin and padding, or match its background to the footer. |
| home__default__full | Defect | P3 | Service tiles: serif titles sit where the photo meets the gradient ("Selling" over the roof line) | "Some titles are hard to read." | Deepen the gradient behind the title (about 70 percent navy at title height) or add a text-shadow. |
| home__default__full | Defect | P3 | Marquee shows "shwood Heath ◆ Birmingham Cu" cut off at both edges | "Cut-off words look sloppy." | Fade the edges with a mask gradient. |
| home__default__full | Defect | P3 | Map card is narrower than the content column; caption reads "Schematic, not to scale" | "Feels unfinished and technical." | Make the card full width; caption "Where we work". |
| home__default__full | Defect | P3 | All three guides dated 24 November 2026 | "Looks auto-generated on one day." | Stagger the publish dates or hide dates on the home cards. |
| all pages (header) | Defect | P3 | Logo strapline "AFV Property Services Ltd" renders at about 6 px | "Unreadable." | Use a mobile logo variant without the strapline. |
| sell-a-home__default-top, first-time-buyers, buy-a-home, property-wholesaling, rentals (top) | Defect | P2 | Header shows only "Request a callback"; there is no Menu, so the only navigation is in the footer | "How do I get back or see other services?" | Add the Menu button next to the CTA, or put a small menu icon beside the pill. |
| sell-a-home__default__full, first-time-buyers__default__full | Defect | P3 | Sticky bottom "Request a callback" bar covers about 60 px of content mid-scroll, including the gold play disc peeking out on sell-a-home | "The button sits on top of the video." | Fine at rest. Hide the bar while the page form is in view, and keep bottom padding equal to the bar height. |
| sell-a-home, FTB, buy-a-home, wholesaling, rentals (top) | Defect | P3 | Every video caption reads "A short animated film about AFV Property Services (16 seconds, no sound)." under a photo poster | "Same bracketed line everywhere; reads like alt text." | Caption it once, page-specific, with no brackets (for example "16-second film, silent"). |
| sell-a-home__default-top / sell-your-home__default-top | Defect | P3 | Two near-identical selling pages | "Which one is the real selling page?" | Make one canonical and redirect the other. |
| facing-repossession__default__full | Defect | P2 | The PDF download card ("Facing repossession: where to get free help (PDF, 2 pages)") has an empty-square icon that looks like an unticked checkbox | "Is this a tickbox? Looks broken." | Swap in a proper download or document icon (arrow-down or file glyph) and make the whole card the tap target. |
| facing-repossession__default__full | Defect | P3 | "AFV is not a debt adviser…" appears twice within one screen | "Repetitive." | Keep it once, in the role panel. |
| facing-repossession / sell-a-home / FTB / contact __full (default) | Defect | P3 | About 100 px blank gap between Message and the consent box before Turnstile loads | "Gap looks broken." | Reserve the space with a light skeleton, or collapse it until the widget renders. |
| all form-step-1-filled-top (sell-a-home, facing-repossession, FTB, buy-a-home, wholesaling, sell-your-home, contact) | Defect | P3 | Consent row: "(optional)" floats right in brackets beside the four-line label | "Awkward layout." | Put "Optional" inline after the label, or drop it (an unticked box already implies optional). Labels, 48 px inputs, focus ring and legible privacy text all PASS. |
| contact__default-top, contact__category-selector-open-top, contact__default__full | PASS | - | Select, labels and inputs; native picker opens cleanly | - | Note: "We do not publish a phone number yet" is honest but costs trust (P3: add one when available). |
| about__default-top | PASS | - | Hero and How we work | - | - |
| about__default__full | Defect | P2 | Founder section: "Axel", first name only, one sentence, no photo | "Who is Axel? Feels anonymous for a company asking about my home." | Add a surname, a photo and a 2-3 line background, or remove the section until they exist. |
| homes-for-sale__default-top | PASS | - | Empty state is clear, with a CTA | - | - |
| areas__default-top, areas-birmingham-curzon-street-top | PASS | - | Breadcrumbs, cards, links | - | - |
| areas-sellafield__default-top | Defect | P3 | "Property help in Sellafield" (it is a nuclear site, not a town) | "Nobody lives 'in Sellafield'." | Use "Property help around Sellafield (Seascale, Egremont, Whitehaven)". |
| blog__default-top, blog-first-time-buyer-checklist, blog-possession-claim-letter, blog-questions-quick-sale (top) | PASS | - | Readable article layout | - | - |
| complaints / cookies / privacy / terms (top) | Defect | P3 | About 100 px dead space between the title band and the first heading | "Lots of empty space up top." | Halve the top padding of the legal-page body. |
| 404-test__default-top | PASS | - | Friendly copy, two clear buttons | - | - |

## Not reviewed
8 area pages and hero frames 0.15, 0.55 and 0.95 (image budget). I read no full shots beyond the six above.
