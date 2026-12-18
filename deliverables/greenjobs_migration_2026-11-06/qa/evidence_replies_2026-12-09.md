# Evidence for the 9 Dec replies to Diana (currency) and Rashieda (editor)

## Live checks, curl against production, 2026-12-09T14:06:58Z
1. https://www.greenjobs.co.uk/uk/jobs/gj-befa6515-1e03-4780-9c4c-70267266b981/ -> HTTP 200
2. https://www.greenjobs.co.uk/Hi%20uk/jobs/gj-befa6515-1e03-4780-9c4c-70267266b981/ -> HTTP 404 (the link in Rashieda's 12:47 email to Suzie)
3. https://www.greenjobs.co.uk/uk/jobs/?q=Gaia lists all 4 Gaia jobs: gj-1e456010, gj-61f7a8a0, gj-708dfb9a, gj-e6c34b9e (each id present on the list page).
4. Same list page: the filter label "Hide Ireland/abroad-only roles" is present once; its checkbox input carries no "checked" attribute (unchecked by default).
5. UK page gj-61f7a8a0-f176-4456-9cdb-1f10f2376c69: location "Cork (International)"; salary shown "55000€ - 90000€" (the Salary text box, shown as typed); the page also shows the insight line "This employer hasn't published a salary. Renewable energy & storage roles that do: £45k–£75k (3)".
6. UK page gj-708dfb9a-e88f-401b-a64a-530bec2fcb9c: location "Cavan (International)"; salary "Not disclosed"; insight line "This employer hasn't published a salary" present.
7. Earlier the same afternoon (~14:03Z) the same insight line was present on all 4 Gaia UK pages, and gj-e6c34b9e showed "Westmeath (International)".

## Production D1 read-only query, 2026-12-09 ~14:10Z (jobs table)
All 8 rows (4 jobs x ie and uk) have sal_min NULL and sal_max NULL. currency is EUR on every ie row and GBP on every uk row. sal_text is filled (15 characters) on gj-61f7a8a0 and gj-1e456010 on both sites, and empty on gj-708dfb9a and gj-e6c34b9e.

## Region of the 4 Gaia jobs on the UK site (production D1 read-only, 2026-12-09 ~14:12Z)
uk rows of gj-61f7a8a0 (Cork), gj-1e456010 (Cork), gj-708dfb9a (Cavan) and gj-e6c34b9e (Westmeath): region "Ireland & abroad" on all 4. Cork, Cavan and Westmeath are counties in the Republic of Ireland; on the UK site a Republic of Ireland job sits in the "Ireland & abroad" region and is tagged International.

## audit_log (production D1, read earlier on 9 Dec)
1. The 4 Gaia jobs were created 13:26-13:43Z with Salary from/to numbers; Salary fields were then edited 13:51-13:59Z (salaries moved into the Salary text box).
2. Job gj-befa6515 (CHM Recruit, "Ecology Trainee Opportunity - Tir Canol") was edited 4 times by a chmrecruit.co.uk login at 13:37, 13:57, 13:58 and 13:59Z; all 4 saves succeeded.

## Code facts (see code_excerpts_replies_2026-12-09.md)
1. The posting console has Salary text, Salary from/to and Salary per fields and no currency field.
2. src/validate.js:213-214: when no currency is sent, currency is set per site: GBP on uk, EUR on ie. src/routes/admin.js:266-281 validates the same job once per site. So one set of from/to numbers is shown as EUR on ie and GBP on uk, with no conversion.
3. src/routes/pages.js:177 shows the Salary text verbatim. src/render/lib.js:412 renders "This employer hasn't published a salary. <sector> roles that do: <range> (n)" when there are no from/to numbers, even when Salary text is filled.
4. src/facets.js locClassFor: region "Northern Ireland" -> class ni (label "Northern Ireland", taxonomy.json:402); a region in the site's own list -> the site; the uk "elsewhere" bucket "Ireland & abroad" (taxonomy.json:485) -> intl, label "International" (taxonomy.json:405).
5. These src files are identical between live sha 8ce1cb92 and the branch (git diff --stat 8ce1cb92 HEAD on them is empty).

## GRE-5 editor (MASTER_OPEN_ITEMS.md row F23)
1. New editor version ce64f478: caret kept after bold/list/any edit, Undo and Redo buttons (Ctrl+Z, Ctrl+Y), no raw tags shown while editing, spacing kept. Buttons: Bold, Italic, Bulleted list, Numbered list, Link, Undo, Redo. Hint: "Type as in a document: Enter starts a new paragraph, Shift+Enter a new line."
2. Tests 9 Dec: platform JS suite 572/572 pass, including 7 real-Chromium editor tests. Deployed to the staging (test) site at ~14:45 CET: full staging smoke 68 PASS / 0 SKIP / 0 FAIL. The staging smoke does not exercise the editor UI itself; the 7 browser tests cover it on the same code.
3. Production release of ce64f478 at ~13:50Z FAILED an automatic check (stats_parity: home page salary job count 105 vs 109 on ie, 110 vs 118 on uk), and production was rolled back automatically to the previous version. The same check still fails on production after the rollback, so the cause is a stale count snapshot, not the editor code. The editor is NOT live.
4. The employer posting page uses the same console code, so the new editor covers employers such as CHM Recruit as well as staff.

## Edit button (live 8ce1cb92 console.js)
The job form sits at the top of the page (line 114), above the jobs table (line 154); clicking Edit fills the form and does not scroll (0 scrollTo/scrollIntoView calls in live console.js and in ce64f478).
