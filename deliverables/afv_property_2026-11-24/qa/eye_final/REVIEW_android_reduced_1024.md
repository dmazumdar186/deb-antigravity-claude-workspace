# Eye review: Android (Pixel 7), reduced motion, laptop 1024

Reviewer: human-eye worker. 35 images read (20 pixel7 top, 8 reduced, 7 laptop1024). Date: 2026-11-24.

## Summary

- PASS: 29 images
- Defect rows: P1 0, P2 2, P3 5
- Category selector open state (pixel7 and laptop1024): all 7 options shown (Buying, Selling, Rentals, Wholesaling, Investing, Repossession, Contractor enquiries). PASS.
- No overflow, horizontal scroll, clipped headings or developer/placeholder voice seen. Reduced-motion stills look finished.

## Defects

| Sev | File | Element | What a picky client would say | Fix |
|---|---|---|---|---|
| P2 | laptop1024__home__default-top.png (also laptop1024-reduced__home__default-top.png) | Hero subhead "AFV Property Services helps people buy, sell and rent homes..." | "The second line of the intro runs across the brick and roof of the house; it's hard to read." | Widen and darken the left navy gradient at 1024 (solid to ~55% width), or cap the text column at ~440px so it stays on the dark side. |
| P2 | laptop1024__blog__default-top.png, pixel7__blog__default-top.png | Card image for "Received a possession claim letter?" | "That picture is two photos stuck together with a line down the middle. It looks like a mistake." | Replace with a single-frame image (or crop to one half) and regenerate the card thumbnail. |
| P3 | pixel7__sell-your-home__default-top.png vs pixel7__sell-a-home / buy-a-home / first-time-buyers / property-wholesaling / rentals / facing-repossession | Header right button | "Why does one selling page show 'Menu' and the others 'Request a callback'?" | Confirm sell-your-home is meant to be a full-nav page; if it is a lead page, give it the lead header. |
| P3 | pixel7__contact__category-selector-open-top.png, laptop1024__sell-a-home__default-top.png, pixel7-reduced__facing-repossession__form-step-1-filled-top.png | Marketing consent row, "(optional)" | "'(optional)' floats on its own to the far right, away from the sentence." | Put "(optional)" inline at the end of the label text, or under it, left-aligned. |
| P3 | pixel7__privacy__default-top.png, pixel7__complaints__default-top.png | Gap between hero band and first H2 | "Big empty gap before the content starts." | Reduce top padding of first section on legal pages (about half). |
| P3 | laptop1024__areas__default-top.png | East Suffolk tiles | "Two cards and an empty third column; looks unfinished." | Use auto-fit grid so 2-item regions span the row, or 2-col for small regions. |
| P3 | laptop1024-reduced__home__hero-scroll-0.55-top.png | Hero still at mid scroll | "A large slab of dark pavement with nothing on it." | Under reduced motion, shorten the hero scroll track to one viewport so no empty frame shows. |

## Per-image log

| File | Result |
|---|---|
| pixel7__home__default-top.png | PASS (text sits on navy band, readable) |
| pixel7__facing-repossession__default-top.png | PASS |
| pixel7__sell-a-home__default-top.png | PASS |
| pixel7__sell-your-home__default-top.png | P3 header inconsistency |
| pixel7__buy-a-home__default-top.png | PASS |
| pixel7__first-time-buyers__default-top.png | PASS |
| pixel7__property-wholesaling__default-top.png | PASS |
| pixel7__rentals__default-top.png | PASS |
| pixel7__contact__default-top.png | PASS |
| pixel7__contact__category-selector-open-top.png | PASS (7/7 options); P3 "(optional)" |
| pixel7__contact__form-step-1-filled-top.png | PASS |
| pixel7__about__default-top.png | PASS |
| pixel7__areas__default-top.png | PASS |
| pixel7__areas-solihull__default-top.png | PASS |
| pixel7__homes-for-sale__default-top.png | PASS (honest empty state) |
| pixel7__blog__default-top.png | P2 split image (2nd card) |
| pixel7__blog-possession-claim-letter-free-help__default-top.png | PASS |
| pixel7__privacy__default-top.png | P3 gap |
| pixel7__complaints__default-top.png | P3 gap |
| pixel7__404-test__default-top.png | PASS |
| pixel7-reduced__home__default-top.png | PASS |
| pixel7-reduced__home__hero-scroll-0.55-top.png | PASS |
| pixel7-reduced__home__hero-scroll-0.95-top.png | PASS (tile scrims readable; sticky CTA fine) |
| pixel7-reduced__facing-repossession__default-top.png | PASS |
| pixel7-reduced__facing-repossession__form-step-1-filled-top.png | PASS; P3 "(optional)" |
| laptop1024-reduced__home__default-top.png | P2 subhead over image (milder) |
| laptop1024-reduced__home__hero-scroll-0.55-top.png | P3 empty slab |
| laptop1024-reduced__facing-repossession__default-top.png | PASS (6 tiles even, 2x3) |
| laptop1024__home__default-top.png | P2 subhead over image |
| laptop1024__about__default-top.png | PASS |
| laptop1024__sell-a-home__default-top.png | PASS; P3 "(optional)" |
| laptop1024__contact__default-top.png | PASS |
| laptop1024__contact__category-selector-open-top.png | PASS (7/7 options) |
| laptop1024__areas__default-top.png | P3 uneven tiles |
| laptop1024__blog__default-top.png | P2 split image |
