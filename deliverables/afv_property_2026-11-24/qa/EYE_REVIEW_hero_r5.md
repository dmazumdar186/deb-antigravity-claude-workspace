# Eye review: hero r5 (blind, 16 PNGs)

Reviewer read only `qa/screens/hero_r5/*.png`. `desktop_load` and `desktop_p0` are byte-identical (same md5).

## Per frame

| Frame | Grade | Defects (location) |
|---|---|---|
| desktop_load / p0 | acceptable | Sub-copy "AFV Property Services helps…" sits directly on the brick gable, windows and roof (x120-565, y320-375). It is legible but busy, with no scrim under the copy column. The scaffold-wrapped shell and pallet read well. The right-hand house is cropped at the frame edge (x1300-1440), which is intentional but heavy. |
| desktop_p0.15 | acceptable | Same copy-over-brick contrast issue (y320-375). The scaffold now covers a 3-storey shell, so it reads as a block of flats rather than a house, which is a scale shift from the load frame. |
| desktop_p0.3 | premium | Clean detached red-brick house in golden-hour light, typical UK estate street. Minor: the left terrace is darker under the copy, which is fine. |
| desktop_p0.55 | toy-like | (1) A 10-storey brick tower drops into a low-rise cul-de-sac estate, so it reads SimCity rather than as a developer render. Uniform lollipop trees in a grid (top band y200-260) make it worse. (2) A hard horizontal dark band sits under the nav (y72-125, x0-700) where the sky gradient stops: a visible strip. (3) Sub-copy and CTA sit on dense houses and trees (x120-580, y320-480), which hurts legibility. (4) Saturated green and orange read as game palette next to the ivory finale. |
| desktop_p0.75 | premium | Ivory masterplan with navy roads and a gold tower: on-brand and intentional. Minor: a column of white boxes stacked directly behind and above the tower (x920-975, y190-300) reads as a ghost or duplicate of the tower. A small gold outline floats at x895-975, y240. The model shows through the navy panel at about 30% (left half), which is acceptable as a fade. |
| desktop_p0.95 | premium | Best frame. Crescents and closes read as a UK estate. Minor: gold plot outlines at x1290-1385, y700-770 and x530-590, y640-700 sit half under the navy fade. |
| desktop_reduced | premium | Static p0.3 composition. Fine. |
| iphone13_load / p0 | acceptable | The headline is over the navy gradient and readable. The scaffold top is cropped by the nav (y65-100). The two CTAs fill the width with about 16-22px gutters, which is tight but OK. |
| iphone13_p0.15 | acceptable | Same as load. |
| iphone13_p0.3 | acceptable | A dark green blob (tree or hedge clipping the camera) is cut off at the right edge (x330-390, y300-370). |
| iphone13_p0.55 | toy-like | Same tower-in-cul-de-sac and lollipop-tree issue as desktop. The navy scrim keeps the copy legible. |
| iphone13_p0.75 | acceptable | A gold outline rectangle is cut by the nav bar (x220-290, y65-78). Otherwise clean. |
| iphone13_p0.95 | premium | Clean ivory model. A small orange fleck sits at x165, y272 (likely a plot marker). |
| iphone13_reduced | acceptable | The same green blob is cut at the right edge (x370-390, y320-360). The progress bar is hidden, which is correct for reduced motion. |

## Verdict: FIX

The finale (0.75-0.95) and 0.3 are at masterplan or arch-vis level. The 0.55 transition looks like a game, and a typical visitor will notice the dark sky band.

1. 0.55: replace the 10-storey tower with a 4-5 storey UK mansion block or a terraced pair with a parapet, or keep the tower but render it in the ivory/gold palette already at 0.55. Vary the tree scale and spacing, and cut the background tree grid by about half.
2. Remove the hard sky band under the nav at 0.55 (y72-125). Extend the sky/fog gradient so it starts under the nav, or lower the camera horizon.
3. Add a soft left scrim (navy, about 40-55% to transparent, 0-45% width) on desktop for frames 0-0.55 so sub-copy and CTAs never sit on brick or roof detail.
4. Fix the ghost stack behind the tower at 0.75 (x920-975, y190-300). Hide or fade the old tower and any duplicate meshes when the ivory model swaps in. Also drop the floating gold outline at x895-975, y240.
5. Mobile: pull the near-camera tree or hedge out of the frustum at 0.3 and reduced (right edge, y300-370). Keep gold plot outlines out of the nav zone at 0.75.
