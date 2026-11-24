# Eye review: hero r3 (blind, 16 PNGs)

Verdict: **FIX**. Opening and house-build frames are close to premium. The pull-back to the whole community turns toy-like or game-like, and one compositing defect shows on every early desktop frame.

## Per frame

| Frame | Grade | Defects (location) |
|---|---|---|
| desktop_load | acceptable | Body copy and the "See how we help" button sit on top of busy brick and windows (centre-left, x 430-600). The bottom-left third is empty dark road with a heavy navy scrim, so it reads flat. |
| desktop_p0 | acceptable | A white road centre-line dash runs diagonally through the "Find" progress bar and label (bottom-left, x 110-250, y 770-860). It looks like a rendering glitch. The headline is 70px higher than on load (layout jump between load and scroll 0). |
| desktop_p0.15 | acceptable | The road dash again crosses the "Value" label (x 240-360, y 825-900). The scaffold and brick shell are convincing. |
| desktop_p0.3 | premium | The finished house is the best frame. Problems: a road dash under "Simplify" (x 415-520, y 800-855), and the house on the right edge is cut in half. |
| desktop_p0.55 | acceptable | The tower is a flat beige box with identical windows on an oversized pale plinth. It reads as a game asset next to the detailed houses. The top-right third is empty haze (x 700-1440, y 80-320). The trees are low-poly "lollipop" shapes. |
| desktop_p0.75 | toy-like | Streetlights render as glowing white orbs that seem to float above the road (centre and right). Lots of identical lollipop trees, and the houses are tiny and uniform. It looks like SimCity. "simpler." sits on top of the busy town (x 400-660, y 220-300). |
| desktop_p0.95 | toy-like | Dozens of bulb-shaped cul-de-sac heads and a straight boulevard lined with towers read as a US suburban subdivision, not a UK estate. The left 40% is muddy under the scrim. The towers repeat with no variety. |
| desktop_reduced | premium | Clean, legible and realistic. Only the right-edge house is cut off. |
| iphone13_load | acceptable | The scaffold is readable. The CTAs sit tight to the bottom edge (y 616-664). |
| iphone13_p0 | acceptable | Fine. The scene band is short, so the house occupies less than 40% of the screen. |
| iphone13_p0.15 | acceptable | The shell is readable. The scaffold is busy at this size. |
| iphone13_p0.3 | acceptable | Good house. A green tree blob is clipped at the right edge (x 330-390, y 290-370). |
| iphone13_p0.55 | acceptable | The tower is well centred. Its plinth is plain grey and toy-like. |
| iphone13_p0.75 | toy-like | The tower is cropped at the left edge (x 0-40). The orb streetlights and the cul-de-sac maze dominate the screen. |
| iphone13_p0.95 | toy-like | A board-game look: towers like dice, and the circle turning heads read as US. |
| iphone13_reduced | premium | Clean. |

No doubled headlines and no ghosting were seen. All headlines are readable.

## Five most valuable changes

1. **Hide the road markings under the progress UI.** Either mask the bottom-left 300px of the canvas behind the step bar, or move the camera so the centre-line dashes do not cross "Find / Value / Simplify" (desktop p0 to p0.3).
2. **Make the community read as UK.** Cut cul-de-sac bulbs by about 70%. Use short terraces and semis along gently curving streets, add a few T-junctions and a mini-roundabout, and drop the straight tower boulevard. Keep at most 1 or 2 mid-rise blocks.
3. **Kill the streetlight orbs.** Replace the white emissive spheres with a small lamp head plus a faint ground pool, or remove the bloom entirely at the pull-back stage.
4. **Bring the tower up to house quality.** Use the house's brick texture, deeper window reveals and recesses, a varied roofline or plant room, and a 1-storey brick ground floor instead of the pale plinth. Add slight variation between repeated towers.
5. **Fix the empty and muddy areas.** Lighten the left scrim on the aerial frames (p0.75, p0.95). Fill the top-right haze at p0.55 with distant tree line or rooftops, or lower the horizon. Keep the 0 to 0.3 desktop headline at its load position to avoid the 70px jump.
