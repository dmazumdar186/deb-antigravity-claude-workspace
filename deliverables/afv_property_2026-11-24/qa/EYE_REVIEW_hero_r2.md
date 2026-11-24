# Eye review: AFV home hero, round 2 (blind)

Source: 16 PNGs in `qa/screens/hero_r2/` (desktop 1440x900 and iPhone 13; load, p0, p0.15, p0.3, p0.55, p0.75, p0.95, reduced-motion). Nothing else was read.

## Per frame

| Frame | Verdict | Defects (location) |
|---|---|---|
| desktop load / p0 (foundations + scaffold) | acceptable | Tree crowns are faceted low-poly blobs (top centre, top left); they look like a game. A large near-camera tree sits as a dark mass directly behind the headline and subhead (left 40%). The bottom-left ~35% is empty navy road with a stray white road-marking stub (x~110-220, y~750-830). The scaffold has standards and boards but no ledgers, braces, toe boards or base plates, so it reads as a wire frame. The deck boards float above 4-course walls. Brick, pavement slabs and UPVC windows are good and UK-correct. |
| desktop p0.15 (house rising in scaffold) | acceptable | The same scaffold sparseness. The scaffold rises above the eaves with no roof yet, which is fine. The background tree behind the house is a chunky polygon cluster (top centre). The left tree still darkens the copy area. |
| desktop p0.3 (finished detached house) | premium-ish (best frame) | Brick, roof tiles, sills, the chimney and the warm backlight all work. The door canopy is a flat white slab with no brackets (centre). The left 45% is a dark tree silhouette plus navy overlay, so half the frame is dead. The right-edge neighbour is cropped awkwardly (x>1330). |
| desktop p0.55 (tower) | toy-like | The tower is stacked on the house: the house's UPVC windows and door remain as the bottom 2 floors, so the morph seam is visible (x~980-1180, y~700-830). The footprint is the width of one house and 12 storeys tall (~1:7), which reads as a chimney or Jenga stack and is not a plausible building. The glazing alternates beige and dark panels at random, which looks like placeholder texture. The roof is a thin slab. Background trees are lollipop low-poly. |
| desktop p0.75 (community) | acceptable minus | Identical detached boxes on square plots, each ringed by pavement, on an orthogonal grid. That is SimCity / US suburb, not a UK estate (UK estates have terraces and semis, cul-de-sacs, curved roads and fenced back gardens). The tower is still a single slab. The headline overlaps houses but stays readable thanks to the overlay. The frame is dark overall. |
| desktop p0.95 (final pull-back) | toy-like | Monopoly-board repetition, and the lighting is too dark and flat (the scene is mostly navy). The tower cluster is crammed against and cropped by the right edge (x>1200). Emissive windows read as specks. There is no focal point. |
| desktop reduced-motion | acceptable | Shows the darkest final frame under the load headline. The finished-house frame (p0.3) would be a stronger static poster. |
| iPhone load / p0 | acceptable | The scaffold sits in the top half and the copy below is readable. The same scaffold and tree defects as desktop. |
| iPhone p0.15 | acceptable | Fine. The top tree is a low-poly blob. |
| iPhone p0.3 | acceptable | A white car is half-hidden behind the headline at the right edge (x~355-390, y~370-400). |
| iPhone p0.55 | toy-like | The tower top is cropped by the header (y<70), the house-base seam is visible, and the glazing is random. |
| iPhone p0.75 | acceptable minus | The grid layout reads as a toy city. |
| iPhone p0.95 | toy-like | Mostly dark empty grid. The towers are cropped into the top-right corner. |
| iPhone reduced | acceptable | Dark city frame. Readable copy. |

Checked and fine: no two headlines at once, no z-fighting or ghosting seen, headline legible in every frame, Find/Value/Simplify progress bar clear. Minor non-3D issue: on scroll the nav bar turns a flat grey (vs cream at load), which looks dull.

## Overall: FIX

The first half (build to finished house) is close to arch-viz grade for a web hero. The second half (tower and community) drops to game or toy level and is too dark. The last impression the user scrolls out on is the weakest.

## 5 most valuable changes

1. **Tower geometry and material.** Give it a real footprint (about 2.5-3x the house width) on a 1-2 storey podium. Cross-fade or scale the house out instead of keeping its facade as the base. Use consistent glazing: dark blue-grey reflective glass with brick or spandrel bands every floor, no random beige panels. Add a parapet and rooftop plant box. Read as a UK brick residential block, not a chimney.
2. **Community layout.** Replace the square-plot grid with a UK estate: curved spine road and cul-de-sacs; rows of semis and short terraces fronting the street; varied brick tones (red, buff, multi) and roof colours (slate grey, brown tile); close-boarded fences and back gardens. Remove the pavement ring around every plot and stop identical-house repetition (at least 3 variants, random rotation and mirroring).
3. **Trees.** Replace the faceted icosphere crowns with clustered, noise-displaced crowns using smooth normals, plus 3 species silhouettes and varied hue and scale. Move or thin the near-camera left tree so it no longer sits black behind the headline (desktop load to p0.3).
4. **Lighting for p0.55 to p0.95.** Raise exposure about 1 stop and keep the warm low sun from the early frames as a key, with sky hemisphere fill. Add warm street-lamp and window glow, slight aerial-perspective haze, and end the navy text overlay at about 45% width so the right half is not muddy.
5. **Camera framing.** End the pull-back at about 40-45 degrees with the tower cluster centred right and fully in frame (not cropped at the right edge or under the header on mobile). On mobile, offset the target down so the tower clears the 64px header. Use the p0.3 house frame for reduced motion. Secondary: add ledgers, diagonal braces, toe boards and base plates to the scaffold, and brackets on the door canopy.
