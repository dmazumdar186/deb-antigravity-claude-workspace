# AFV Phase 1 — human-eye release verdict (2026-11-24)

Production: https://afv-property-services.pages.dev/ (deployment 5b99dec6, noindex until launch).

| Tier | Result |
|---|---|
| 1 Automated | API 44/44, functional 170/170 (fresh local D1), ops 38/38, build gates (placeholders, titles/meta, regulated links, asset hashing) PASS, Hallmark lint PASS |
| 2 Layout | bounding-box alignment assertions (about, 6 lead pages, home map) in functional suite: PASS; hero pixel-band check 0 fails |
| 3 Screenshots | 404 live PNGs (laptop 1440/1024, iPhone 13, Pixel 7, reduced motion) + 61 before/after PNGs of the visual fix round |
| 4 Eye review | Round A (3 blind reviewers, 120 images): 0 P1, 16 P2, all fixed. Round B (blind, 18 after-fix images): 17 PASS; 1 P2 = Turnstile test-key banner in local captures only (production verified on the real sitekey, test key absent) |
| 5 Functional | Preview E2E: repossession enquiry → D1 row, callback saved, PRIORITY Telegram + email, 0 failed alerts; production rejects missing/bogus Turnstile tokens (403, no row) |
| 6 Panel | Board r2 8/11 CLEAR (remaining: ops workflow must be on main — done at merge; KPI SQL + directive refresh — done in round-2 fixes). Leadership panel r2 8/10 PASS (remaining items fixed in round 2) |

Honest gaps: round B was a reduced sample (18 images) at the operator's request to conserve usage, not a full second every-image pass; the ops GitHub workflow runs only after merge to main and its first live run is unobserved; legal pages need a solicitor's review; client facts listed in HANDOFF pre-launch list are hidden until AFV supplies them.
