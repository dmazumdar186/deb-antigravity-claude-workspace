# Eye review: hero r4 (blind, 16 PNGs)

Scope: `qa/screens/hero_r4/` only. Desktop 1440x900, iPhone 13 390x664.

## Desktop

| Frame | Grade | Defects (location) |
|---|---|---|
| load | acceptable | Light grey band across the bottom ~65px (y 835-900); progress labels sit on it washed out. Reads as an unstyled strip under the canvas. Bottom-left ~35% of the frame is empty dark road. |
| p0 | acceptable | Opens on a scaffold around a 1-course brick stub: the first impression is a building site, not a home. Empty dark road/pavement fills the lower-left (x 0-650, y 480-900). The subtitle runs over the window frames of the house behind it (x 450-565, y 320-375); legible but busy. |
| p0.15 | acceptable | Good build beat (2-storey scaffold, brick pallets). House is cut by the right edge (x 1400+). Same muddy lower-left. |
| p0.3 | premium | Finished detached house with a clean roof, sills and door canopy. Warm light. Best frame. Minor: the neighbour at the right edge is cut. |
| p0.55 | acceptable (borderline toy) | Tower plus estate is readable and UK (cul-de-sacs, terraces, tower block). Lollipop trees and the long brown slab fences (x 320-900, y 640-860) look game-like. The gold parapet line on the tower reads fine. |
| p0.75 | acceptable | The white masterplan with navy roads and a gold tower is the most "developer model" frame. Defects: the left navy scrim over the white model shows ghosted grey houses and shadows (x 0-600, y 450-900): muddy. Leftover brown-roof house at (150, 530) and a gold fragment at (905, 240) break the monochrome model. Roads are about twice house width and read like rivers (wrong scale). |
| p0.95 | acceptable | Same ghosting on the left third. Leftover coloured houses at (370, 480), (490, 670), (845, 225), (1280, 305) and (1265, 740) look like render bugs, not accents. Headline "simpler." overlaps the navy road at x 480-650 but stays legible. |
| reduced | acceptable | Static finished house, strong. The same grey bottom band as on load (y 835-900). |

## iPhone 13

| Frame | Grade | Defects |
|---|---|---|
| load / p0 | acceptable | Scaffold reads small and site-like. Text block is clean on the scrim. The progress bar sits 11px under the buttons (y 600 to 611): cramped. |
| p0.15 | acceptable | A lollipop tree pokes above the scaffold roofline (150, 100) and looks like it floats. |
| p0.3 | acceptable | Good house. An unexplained green blob is cut off at the right edge (370, 300); it looks like a near-camera tree clipping. |
| p0.55 | acceptable | Tower is clear. Fine. |
| p0.75 | premium | Clean masterplan with a gold tower. Best mobile frame. |
| p0.95 | acceptable | The gold block at the top (170, 75) is cut by the header. The left side is fine. |
| reduced | acceptable | Clean. |

No doubled or unreadable headlines; buttons stay at least 16px from the edges.

## Verdict: FIX

1. Remove the grey bottom band on load and reduced (desktop y 835-900): extend the canvas/scrim to the full viewport, or give the progress bar its navy background from first paint.
2. Masterplan stage: force every building to the white model material (no leftover brown, orange or gold houses except the hero tower) and cut the road width by about 40% so roads read as streets, not rivers.
3. Replace the left scrim over the masterplan with a solid navy-to-transparent gradient that ends before the model starts, or shift the model's camera target right. That removes the ghosted houses at desktop x 0-600.
4. Opening frame: start with walls at about half height (or crop tighter on the house) so p0 reads "home being built" rather than an empty site. Raise the camera or shift the target to fill the empty dark road in the lower-left.
5. Kill the game cues: replace the lollipop trees with low-poly clustered canopies (or white model trees from p0.55 on), make the brown slab fences into thin hedges, and cull trees near the camera (mobile p0.3 right edge, p0.15 tree above the roof). Add 8px more gap between the CTAs and the mobile progress bar.
