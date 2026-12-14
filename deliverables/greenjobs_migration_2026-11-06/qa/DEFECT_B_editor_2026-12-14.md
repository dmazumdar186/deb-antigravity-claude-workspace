# GreenJobs defect B: bolded headings lose bold and show in a different font (2026-12-14)

Report from Rashieda (staff), posted 14 Dec: "all headings I bolded are not bold" and "when a heading is bold it is a different font".
Scope: read-only investigation. Production code at 78e6043 (git archive into the scratchpad). One live job page and its /api/jobs JSON were fetched with GET only. This file holds no client text: tag structure and character lengths only.

## Verdict
1. **Bold is lost at render (publish)**, in `render/sanitise.js` `unwrapBoldLines` (L215-219). Any `<b>/<strong>` that wraps a whole line (inside `<p>`, after `<br>`, inside `<li>`, or at the start) is removed. The rule was written for imported adverts where every line arrived bold (build_site.py L578-583 docstring, "human-eye r1 #32"). It also runs on HTML saved from the editor, so a line the user bolded as a heading is always removed. Edit, save and D1 storage all keep the `<b>`.
2. **The font change also happens at render**, in `plainHeadings` (sanitise.js L174-175, `HEADING_LINE`). It runs after the unwrap. Any 1-5 word Title-Case line with no colon or digit, followed by a list or a paragraph of 20 or more characters, is promoted to `<h3>`. The public CSS sets h3 in **Fraunces serif, weight 550**, while body text is Nunito. So some "bold headings" come out in serif, and lines ending in ":" come out as plain Nunito 400. A plain line that was never bolded can also be promoted.
3. **Confidence about 97%.** Replaying the live stored description through the prod `descriptionHtml` gives exactly the live page structure, including character lengths (`replay==page: true`, below).
4. **No link to the unstyled-page/refresh defect, and no link to the 405.** The stylesheet loads and its bold rules are correct (`.prose b,.prose strong{font-weight:700}`, with Nunito 400-800 and Fraunces 300-900 @font-face loaded). The bold loss is deterministic string processing in the Worker, the same on every request. The 405 is sign-in/edition routing (c3b3ca8) and never touches description rendering.
5. **H22 (1c6f917) does not change this.** It only changes font sizes in styles.css (for example h4 1.1rem to 1rem, .row/.sect/.fit__pay h3). It does not touch `.prose h3`, `.prose b/strong`, any font-family or font-weight, or sanitise.js. sanitise.js is unchanged from 78e6043 to c3b3ca8 (main), so main still has the bug.

## Pipeline trace (file:line, prod 78e6043, under platform_worker/src/)
| Step | Code | What happens to a bolded line |
|---|---|---|
| Edit (staff console; employer post-a-job reuses it, routes/employer.js L333-350) | routes/console.js L30-35 (Bold = execCommand 'bold'; Heading = formatBlock h3), L48-121 serialiseEditor | `<p><b>X</b></p>` kept. B/STRONG and a span with weight 600 or more become `<b>`; H1-H6 becomes `<h3>` |
| Save | validate.js L22-37 cleanText (strips control characters, NFC, CRLF to LF, trim; no HTML change); routes/admin.js L27-44, employer.js L246 | stored as-is in jobs.description: **bold kept** |
| D1 | jobs.description (raw editor HTML) | **bold kept** (live: 6 `<b>` stored) |
| Publish / public page | routes/board.js L60-80 derived() calls render/sanitise.js L244-247 descriptionHtml, then L136-144 sanitiseHtml; render/pages.js L189 puts it in `<div class="prose" data-source="employer">` | **unwrapBoldLines strips the bold; plainHeadings promotes some lines to h3 (Fraunces)** |
| API / feeds | routes/public.js L92-115; render/lib.js L491 feedHtml (h1-h6 to `<p><strong>`) | same loss; the promoted h3 comes back as strong in feeds |
| Refresh into the editor | console.js L128-155 storedToEditor reparses the **raw** stored value | bold shown again in the editor, so the editor and the public page disagree |
| "Review" | routes/review.js is the sector queue and has no description preview; review = the public page | n/a |

## CSS in the three places
1. **Editor** (console.js L264-277 CONSOLE_CSS): body `font:15px/1.45 system-ui,sans-serif`, `.editor h3{font-size:1.05em}`, no b/strong rule (browser default bold). Bold shows in system-ui; Heading shows as system-ui bold.
2. **Preview/review**: there is no separate preview; it is the public page.
3. **Public page** (live /css/styles.css): `body{font-family:"Nunito",…}`; `h1,h2,h3,h4,.display{font-family:"Fraunces",Georgia,…;font-weight:550}`; `h3{font-size:var(--h3)}` (`--h3:clamp(1.3rem,1.05rem + 1vw,1.75rem)`); `.prose h2,.prose h3,.prose h4{margin-top:1.6em;font-size:1.2rem}`; `.prose b,.prose strong{font-weight:700}`; `h4{font-family:"Nunito";font-weight:700}`.
So a heading made with the Heading button is system-ui bold in the editor but Fraunces 550 serif on the site. That is a second, smaller cause of "a different font".

## Live job (GET only), ie:gj:a4ee0c50-…
1. Page: 200, 41,486 bytes. The description div holds h1 0, h2 0, **h3 2**, h4-h6 0, **strong 0, b 0**, p 9, ul 3, li 21, a 1, span with style 0.
   Skeleton: `h3(31) p(207) p(33,":") ul(8) p(23,":") ul(7) p(14,":") ul(6) p(36,":") h3(15) p(21) p(17) p>a(29) p(65)`
2. Stored (/api/jobs): 2,036 chars, **b 6**, p 11, ul 3, li 21, a 1, no h3. The user bolded six lines with the Bold button: 31, 33, 23, 14, 36 and 65 chars. The 15-char line was not bolded; it became h3 only because of plainHeadings.
3. Result: of the six bold lines, 1 became a Fraunces h3, 5 became plain Nunito 400 text, and 1 unbolded line became a Fraunces h3.

## Local tests (scratchpad, prod code, synthetic text)
Files (session scratch, not committed): tests/roundtrip.mjs (outputs in roundtrip.out.txt) and live_replay.mjs (live_replay.out.txt). Run with `node tests/roundtrip.mjs -v`.
Steps: edit (serialiseEditor), then save (cleanText), then publish (descriptionHtml), then refresh (storedToEditor), then review (an untouched re-save plus re-render). The last two columns name the sanitiseHtml pass that dropped `<b>` or added `<h3>` (the pass replay is asserted equal to sanitiseHtml).
```
┌─────────┬─────────────────────────────────┬──────────────────────────┬─────────────────────────────┬─────────────────────────┬──────────────────────────┬─────────────────────────┬───────────────────┬─────────────────┐
│ (index) │ name                            │ edit                     │ save                        │ publish                 │ refresh                  │ review                  │ bold_lost_in      │ h3_added_in     │
├─────────┼─────────────────────────────────┼──────────────────────────┼─────────────────────────────┼─────────────────────────┼──────────────────────────┼─────────────────────────┼───────────────────┼─────────────────┤
│ 0       │ 'F1_bold_colon_before_list'     │ 'b=1 h3=0 p=1'  │ 'ok b=1 h3=0 p=1'  │ 'b=0 h3=0 p=1' │ 'b=1 h3=0 p=1'  │ 'b=0 h3=0 p=1' │ 'unwrapBoldLines' │ '-'             │
│ 1       │ 'F2_bold_nocolon_before_list'   │ 'b=1 h3=0 p=1'  │ 'ok b=1 h3=0 p=1'  │ 'b=0 h3=1 p=0' │ 'b=1 h3=0 p=1'  │ 'b=0 h3=1 p=0' │ 'unwrapBoldLines' │ 'plainHeadings' │
│ 2       │ 'F3_bold_titlecase_before_para' │ 'b=1 h3=0 p=2'  │ 'ok b=1 h3=0 p=2'  │ 'b=0 h3=1 p=1' │ 'b=1 h3=0 p=2'  │ 'b=0 h3=1 p=1' │ 'unwrapBoldLines' │ 'plainHeadings' │
│ 3       │ 'F4_plain_short_before_para'    │ 'b=0 h3=0 p=2'  │ 'ok b=0 h3=0 p=2'  │ 'b=0 h3=1 p=1' │ 'b=0 h3=0 p=2'  │ 'b=0 h3=1 p=1' │ '-'               │ 'plainHeadings' │
│ 4       │ 'F5_editor_heading_h3'          │ 'b=0 h3=1 p=1'  │ 'ok b=0 h3=1 p=1'  │ 'b=0 h3=1 p=1' │ 'b=0 h3=1 p=1'  │ 'b=0 h3=1 p=1' │ '-'               │ '-'             │
│ 5       │ 'F6_editor_heading_with_b'      │ 'b=1 h3=1 p=1'  │ 'ok b=1 h3=1 p=1'  │ 'b=1 h3=1 p=1' │ 'b=1 h3=1 p=1'  │ 'b=1 h3=1 p=1' │ '-'               │ '-'             │
│ 6       │ 'F7_inline_bold_midline'        │ 'b=1 h3=0 p=1'  │ 'ok b=1 h3=0 p=1'  │ 'b=1 h3=0 p=1' │ 'b=1 h3=0 p=1'  │ 'b=1 h3=0 p=1' │ '-'               │ '-'             │
│ 7       │ 'F8_strong_line'                │ 'b=1 h3=0 p=1'  │ 'ok b=1 h3=0 p=1'  │ 'b=0 h3=0 p=1' │ 'b=1 h3=0 p=1'  │ 'b=0 h3=0 p=1' │ 'unwrapBoldLines' │ '-'             │
│ 8       │ 'F9_safari_span_bold'           │ 'b=1 h3=0 p=1'  │ 'ok b=1 h3=0 p=1'  │ 'b=0 h3=0 p=1' │ 'b=1 h3=0 p=1'  │ 'b=0 h3=0 p=1' │ 'unwrapBoldLines' │ '-'             │
│ 9       │ 'LIVE_SKELETON'                 │ 'b=6 h3=0 p=11' │ 'ok b=6 h3=0 p=11' │ 'b=0 h3=2 p=9' │ 'b=6 h3=0 p=11' │ 'b=0 h3=2 p=9' │ 'unwrapBoldLines' │ 'plainHeadings' │
└─────────┴─────────────────────────────────┴──────────────────────────┴─────────────────────────────┴─────────────────────────┴──────────────────────────┴─────────────────────────┴───────────────────┴─────────────────┘
```
Live replay (real stored description, prod descriptionHtml, structure only): `replay==page (structure+lengths): true`.
Python twin build_site.py (sanitise_html L475, unwrap_bold_lines L578, _HEADING_LINE L526): by reading the code it has the same logic. It was not executed, because it imports validate_site, which is not in the archive. The static build is not the path for jobs posted in the console.

## Minimal fix (proposal only, not applied)
1. **render/sanitise.js** (and the build_site.py twin for parity): run `unwrapBoldLines` and `plainHeadings` only on imported or legacy HTML, never on editor-authored HTML. The simplest marker: the editor output never has attributes other than href and is limited to the p/br/b/i/u/ul/ol/li/h3/a set. A cleaner option is to pass a flag from descriptionHtml for rows saved through the console or employer API (for example a row source of 'gj', or a `desc_format='editor'` column). That is about 10 lines plus the flag.
2. **Optional consistency**: style `.prose h3` and the editor's `.editor h3` alike (either Nunito 700 on the site, or Fraunces in the editor), so the Heading button looks the same in both places. Changing the site CSS is a design decision for the operator, so this is only a proposal.
3. The users' existing jobs fix themselves on the next render, because storage already holds the `<b>`. No data migration is needed; the board.js memo is keyed on id|updated_at, so a deploy plus a cache-busting key change or the natural re-render is enough.

## Regression test to add
`tests/greenjobs_redesign/platform/sanitise.test.mjs` (or console_desc_toolbar.test.mjs, which already has `parse`):
1. `render(ser('<p><b>Key Duties:</b></p><ul><li>a</li></ul>'))` still contains `<b>Key Duties:</b>`.
2. `render(ser('<p><b>Senior Tree Surgeon</b></p><p>' + long + '</p>'))` keeps `<b>` and adds no `<h3>`.
3. `render(ser('<p>About Us</p><p>' + long + '</p>'))` adds no `<h3>`.
4. Round-trip parity: for every fixture, the count of `<b>` in `storedToEditor(stored)` equals the count in `render(stored)`.
5. Keep the existing import-path test: legacy all-bold imported HTML is still unwrapped.
