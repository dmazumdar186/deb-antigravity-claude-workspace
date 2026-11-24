# Eye review: hero r6 (blind visual)

Source: `qa/screens/hero_r6/*.png` only (16 files; `desktop_load` and `desktop_p0` are byte-identical).
Viewports: desktop 1440x900, iPhone 13 390x664.

## Verdict: FIX

The ivory masterplan stage (0.55 to 0.95) looks premium and on-brand: navy roads, gold accents and a calm palette. The opening red-brick stage drifts toward game-like. It has saturated lawns, flat orange brick and chunky scaffold. Desktop also has one band defect that a typical visitor would notice.

## Per frame

| Frame | Rating | Defects (location) |
|---|---|---|
| desktop load / p0 | acceptable (toy-leaning) | Scaffold and building run off the right edge, so the subject is cut off (x 1300-1440, y 280-890). The grass is a saturated game green. The brick pallets (x 655-830, y 600-740) look like toy blocks. The lower-left quadrant (x 0-600, y 480-830) is empty muddy navy. |
| desktop p0.15 | acceptable | The scaffold top rail runs into the neighbour's roof and facade (x 1040-1440, y 230-300). The scaffold is still cropped at the right edge. The end of the subhead ("every step.") sits over a lit roof (x 430-565, y 355-375), so contrast drops but it is still readable. |
| desktop p0.3 | acceptable | The neighbour house on the right (x 1160-1440) is a flatter, more orange brick than the hero house and is cut off at the frame edge. Lawns are over-saturated. The lower-left is empty. |
| desktop p0.55 | acceptable, with a defect | **A flat light-grey band sits under the nav** (x 480-1440, y 72-124). The scene backdrop does not reach the top of the canvas. The navy scrim ends in a visible vertical seam (x 480-700), with ghosted houses showing under the copy. The tower and gold band read well. |
| desktop p0.75 | premium | The final "." of "simpler." touches the scrim seam (x 640-655, y 245-280). Minor. |
| desktop p0.95 | premium | Same seam as 0.75. Bottom-left (x 0-480, y 480-830) is empty navy. |
| desktop reduced | acceptable | This is the static p0.3 frame without the progress bar, and it has the same saturation and crop notes. It is fine as a fallback. |
| iPhone load / p0 | acceptable | Scaffold is cropped at the top and right. Brick pallets look toy-like. Copy and buttons are clean, with about 16-22px gutters. |
| iPhone p0.15 | acceptable | The neighbour house is cropped on the right. No other issues. |
| iPhone p0.3 | acceptable | Lawns are a saturated green. |
| iPhone p0.55 | premium | None. |
| iPhone p0.75 | premium | None. |
| iPhone p0.95 | premium | None. |
| iPhone reduced | acceptable | About 60px of empty navy below the buttons (y 600-664). Minor. |

No ghosting, doubled headlines, or buttons too close to edges were found. All headlines are readable.

## FIX (5)

1. **Kill the band at desktop p0.55.** Extend the ivory backdrop to the top of the canvas. That can be the sky/fog colour, a bigger ground plane, or tilting the camera target down, so no grey strip shows between y 72 and 124.
2. **De-game the brick stage.** Desaturate the grass by about 30-40% toward olive. Bring the right-hand orange neighbour into the same muted red-brick range as the hero house. Add light atmospheric fog to the background terraces.
3. **Frame the build.** At load through p0.15, pull the camera back about 8-10% or shift the target left so the whole scaffolded house stays inside the viewport. Shorten or offset the scaffold so it stops passing through the neighbour's roof. Scale the brick pallets down.
4. **Soften the desktop scrim seam.** Widen the navy-to-scene gradient (about x 420-820, eased), or cap the headline width so "simpler." ends before x 600.
5. **Fill the empty lower-left on desktop.** Centre the copy block vertically, or let more of the scene show through the scrim below the buttons (y 480-830), so the quadrant stops reading as a dead navy slab.
