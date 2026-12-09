# B9b: employer job-description editor parity (Indeed, Welcome to the Jungle, Monster, LinkedIn Jobs, plus Google for Jobs)

Researched 9 Dec 2026 from a cloud container. Method: web search (standard mode, one extended query), then WebFetch of vendor pages where reachable. No logins, no accounts, no user-agent spoofing, no captcha solving, no proxies.

## 0. Reachability and evidence grade (read first)

| Source host | Fetch result | Evidence used |
|---|---|---|
| docs.indeed.com, docs-plus.indeed.com, indeed.com | **403** on every page tried (formatting guide, XML feed guide, AI tool page) | Search-engine snippets of the vendor page (grade **S** = snippet). Quotes below are as the search tool returned them; they may be lightly trimmed. |
| hiring.monster.com / hiring.monster.ca / partner.monster.com | **403** (.com) and **503** (.ca) | Search snippets only (grade S). The Monster Job Ad FAQ is indexed as ~1,650 days old, so it may describe an older UI. |
| help.welcometothejungle.com | 200 | Full page fetched (grade **F** = fetched verbatim). |
| learn.microsoft.com (LinkedIn XML feed guide), linkedin.com/help a522384 | 200 | Grade F. |
| developers.google.com (JobPosting) | 200 | Grade F. |
| help.workable.com | 200 | Grade F (ATS cross-check). |
| support.personio.de (LinkedIn limit), help.lever.co | 403 / CSS-error page | Personio: snippet only (grade S, third party). Lever: nothing usable. |

Important scope caveat: for **Indeed** and **LinkedIn** the only documents found that list formatting are the **feed/API** specifications (what HTML survives import). No public help page describing the **in-app posting editor toolbar** was found for either; those editor-only rows are NOT FOUND. For **Monster** the evidence is about the in-app editor (toolbar, Paste from Word, Preview), not the feed tag list. For **WTTJ** the evidence is the in-app editor (Markdown syntax).

## 1. Sources (ID, URL, grade, quote)

| ID | URL | Grade | Quote |
|---|---|---|---|
| I1 | https://docs.indeed.com/job-sync-api/reference/job-description-formatting (also /job-sync-api/formatting-guidelines) | S | "by default, Indeed parses job descriptions as plain text"; supported tags listed: `<b>`, `<h1>` to `<h6>`, `<br>`, `<p>`, `<ul>`, `<li>`, `<strong>`, `<em>`, and a simple table (`<table>`, `<thead>`, `<tbody>`, `<tr>`, `<th>`, `<td>`); "header tags appear in consistent sizes"; "Indeed automatically inserts an empty line between paragraph tags"; "HTML entities can cause Indeed to reject or incorrectly format the content"; HTML "that violates formatting guidelines might be rejected or incorrectly formatted". Japan section: Indeed "shows each cell on its own line". `<ol>`, `<i>`, `<u>`, `<a>`, `<img>` do **not** appear in any snippet of the list (full page 403, so the list could not be read end to end). |
| I2 | https://docs.indeed.com/job-sync-xml/xml-feed | S | "In job descriptions, wrap HTML in CDATA tags. Use the same HTML as your website." |
| I3 | https://docs.indeed.com/legal-terms/xml-api | S | Indeed "may reformat some text fields, such as the job title or description ... The most common examples of these changes are: Removing HTML or what appears to be HTML." |
| I4 | docs.indeed.com (GraphQL DescriptionFormatting / release notes 2026-07-16; exact page not pinned by the search tool) | S | field "defaults to plain text"; set `RICH_FORMATTING` for HTML; "restrictions on attributes and element order"; description "maximum 65,000 bytes". |
| I5 | https://www.indeed.com/lead/attract-great-candidates-with-indeeds-new-ai-powered-job-description-tool | S | AI Job Description Generator in "Post a job": you answer prompts, a draft is generated, "post it as written, or edit it in any way you want before posting". |
| W1 | https://help.welcometothejungle.com/en/how-to-create-and-set-up-a-job-offer-in-welcome-to-the-jungle-solutions-ats-%EF%B8%8F | F | "Bold text: wrap the text with two asterisks `**text**`"; "Bulleted list: start each item with an asterisk followed by a space `*` for top-level items"; "a hyphen followed by a space `-` for sub-items"; "Headings: start the heading with one or more hash signs followed by a space `#` , `##` , or `###`"; "Hyperlinks: format as `[text](http://my-url.com)`". Publishes "On job boards or partner sites" and "On LinkedIn or APEC (if your subscription includes it)". |
| W2 | https://help.welcometothejungle.com/en/edit-and-update-a-job-post | F | "If you have used Markdown syntax to put items in [bold, title, italics] ... check that there are no spaces before the asterisks"; "click on "Save & Preview" to obtain the new URL address". |
| W3 | https://help.welcometothejungle.com/en/how-to-create-job-post-in-welcome-ats | F | "you can preview it at any time by clicking the "eye" icon"; "The job post is automatically built in the form on the right."; public sections: "Role summary.", "Key missions and responsibilities.", "Ideal profile.", "Benefits.", "Hiring process." |
| W4 | https://help.welcometothejungle.com/en/how-to-use-welcome-ai-in-the-new-ats | F | Welcome AI can "automatically generate" "the details of a job post"; given an earlier post, "Welcome AI will use it as inspiration to generate the new one." |
| M1 | https://hiring.monster.ca/help-center/traditional-products/job-ads/job-ad-faqs/ | S | pasting from Word "the system may display extra spaces, obscure characters or other formatting issues"; "click the 'Paste from Word' icon to strip the formatting data"; HTML "recommended for advanced users only – Monster does not offer support for this option"; "Always Preview your job Ad"; "The best way to avoid formatting issues is to Upload a document" (.doc, .docx, .txt, .rtf). |
| M2 | https://hiring.monster.com/help-center/traditional-products/job-ads/creating-and-posting-jobs | S | "a sample job description that matches your job title" can pre-populate the text box. |
| M3 | https://hiring.monster.com/products/post-a-job/ | S | "hundreds of job description templates that you can customize". |
| M4 | https://hiring.monster.com/hr/hr-best-practices/recruiting-hiring-advice/attracting-job-candidates/job-posting-tips.aspx | S | suggests "basic HTML or the formatting toolbar" (confirms a toolbar exists; buttons not listed). |
| M5 | https://partner.monster.com/real-time-posting-devguide | S | `JobBody` sent inside CDATA in the job XML; allowed-tag list not found. |
| L1 | https://learn.microsoft.com/en-us/linkedin/talent/job-postings/xml-feeds-development-guide | F | "The following HTML tags are supported for description field. Other HTML tags will be stripped out, and their contents will be displayed as plain text." Table: `<b>, <strong>` Bold; `<u>` Underline; `<i>` italic; `<br>`; `<p>`; `<ul>`; `<li>`; `<em>`. "Requires a minimum of 100 characters". "We do not support escaped HTML entities." |
| L2 | https://www.linkedin.com/help/linkedin/answer/a522384 | F | "Click Draft with AI to have LinkedIn Hiring Pro draft your job description or enter your own." |
| L3 | https://support.personio.de/hc/en-us/articles/6990895507997-Post-a-job-on-LinkedIn | S (third party) | LinkedIn job description "limit of 25,000 characters, including any HTML formatting". |
| G1 | https://developers.google.com/search/docs/appearance/structured-data/job-posting | F | "The full description of the job in HTML format."; "You must format the description in HTML."; "At minimum, add paragraph breaks using `<br>`, `<p>`, or `\n`."; "The feature recognizes the following HTML tags: `<p>`, `<ul>`, and `<li>`."; "The feature doesn't recognize header and character-level tags, such as `<h1>`, `<strong>`, and `<em>`."; "While the tags won't affect the formatting in the feature, you can safely include them on the page."; "The `description` can't be the same as the `title`." |
| A1 | https://help.workable.com/hc/en-us/articles/115013258387-How-can-I-format-my-job-description- | F | "You can add headings, bullet lists, bold or italic formatting, links, and images."; "Copying and pasting a formatted job description into Workable may cause formatting issues on job boards." (ATS cross-check, not one of the 4.) |

## 2. Parity table

Legend: **Y** supported, **N** not supported (evidence: a published allowlist omits it, or the doc says so), **NF** NOT FOUND (no source either way). "feed" means the evidence is the import/feed spec, not the posting-UI toolbar.

| # | Capability | Indeed | WTTJ (recruiter) | Monster (hiring) | LinkedIn Jobs | Google for Jobs (JSON-LD `description`) |
|---|---|---|---|---|---|---|
| 1 | Bold | Y feed `<b>`/`<strong>` [I1] | Y `**text**` [W1] | NF (toolbar exists, buttons not listed [M4]) | Y feed `<b>`/`<strong>` [L1] | N: not rendered, safe to include [G1] |
| 2 | Italic | Y feed `<em>` [I1] | Y (italics named) [W2] | NF | Y feed `<i>`/`<em>` [L1] | N: `<em>` not recognised [G1] |
| 3 | Underline | N (`<u>` absent from list) [I1] | NF | NF | Y feed `<u>` [L1] | N (only p/ul/li recognised) [G1] |
| 4 | Strikethrough | N (absent from list) [I1] | NF | NF | N (not in allowlist, stripped) [L1] | N [G1] |
| 5 | Highlight / colour | N (absent; "restrictions on attributes") [I1][I4] | NF | NF | N (stripped) [L1] | N [G1] |
| 6a | Headings | Y feed `<h1>`-`<h6>` [I1] | Y `#`/`##`/`###` [W1] | NF | N (no `<h*>` in allowlist; text kept as plain) [L1] | N: "doesn't recognize header" [G1] |
| 6b | Font size | N: "header tags appear in consistent sizes" [I1] | NF | NF | N [L1] | N [G1] |
| 7 | Bulleted list | Y feed `<ul><li>` [I1] | Y `* ` [W1] | NF | Y feed `<ul><li>` [L1] | Y: recognises `<ul>`, `<li>` [G1] |
| 8 | Numbered list | NF (`<ol>` absent from every snippet; page 403) [I1] | NF | NF | N (`<ol>` not in allowlist) [L1] | N (`<ol>` not recognised) [G1] |
| 9 | Nested lists / indent | NF | Y sub-items with `- ` [W1] | NF | NF | NF |
| 10 | Links | N (`<a>` absent; Indeed may remove "what appears to be HTML") [I1][I3] | Y `[text](url)` [W1] | NF | N (`<a>` not in allowlist, stripped) [L1] | N (not recognised) [G1] |
| 11 | Emoji | NF | NF | NF | NF | NF |
| 12 | Images / video in description | N (`<img>` absent) [I1] | NF | NF | N (stripped) [L1] | N [G1] |
| 13 | Tables | Y simple table; each cell shown on its own line (JP) [I1] | NF | NF | N (stripped) [L1] | N [G1] |
| 14 | Alignment | NF | NF | NF | NF | NF |
| 15 | Clear formatting button | NF | NF | NF (only "Paste from Word" strip, row 16) | NF | n/a |
| 16 | Paste from Word / Google Docs handling | NF | NF | Y "Paste from Word" icon strips formatting; upload .doc/.docx/.txt/.rtf [M1] | NF | n/a |
| 17 | Character limit | 65,000 bytes (API) [I4] | NF | NF | min 100 chars [L1]; max 25,000 incl. HTML (third party) [L3] | NF (only: must differ from title) [G1] |
| 18 | Preview | NF | Y "eye" icon; "Save & Preview" [W3][W2] | Y "Always Preview your job Ad" [M1] | NF | n/a |
| 19 | Undo / redo | NF | NF | NF | NF | n/a |
| 20 | Spell check | NF | NF | NF | NF | n/a |
| 21 | AI writing assist | Y AI Job Description Generator [I5] | Y Welcome AI [W3][W4] | NF | Y "Draft with AI" (Hiring Pro) [L2] | n/a |
| 22 | Templates | NF | NF (fixed public sections, not templates [W3]) | Y sample description by title; template library [M2][M3] | NF | n/a |
| 23 | HTML accepted on import/feed | Plain text by default; HTML in CDATA; allowlist above; entities may cause rejection [I1][I2][I4] | NF (editor is Markdown; no HTML import spec found) | HTML possible but "Monster does not offer support"; `JobBody` in CDATA; tag list NF [M1][M5] | CDATA; allowlist b/strong/u/i/em/br/p/ul/li; no escaped entities [L1] | Must be HTML; p/ul/li recognised; br/p/`\n` for breaks [G1] |
| 24 | What is stripped | Unsupported HTML "rejected or incorrectly formatted"; Indeed may remove "what appears to be HTML" [I1][I3] | NF | NF | "Other HTML tags will be stripped out, and their contents will be displayed as plain text" [L1] | Other tags not rendered, "safe to include" [G1] |

Cell count (25 rows including 6a/6b, 5 columns; counted by script, and a cell marked NF that carries a context citation counts as NF): **57 cells have a cited source, 61 are NOT FOUND, 7 are n/a**. By column, sourced/NF: Indeed 15/10, WTTJ 8/17, Monster 4/21, LinkedIn 16/9, Google 14/4 (7 n/a). Across the 4 sites alone: 43 sourced, 57 NOT FOUND. By row: 20 of the 25 capability rows have at least one cited source. 5 rows are NOT FOUND on all 4 sites: emoji, alignment, clear formatting, undo/redo and spell check. Monster's evidence is thinnest because its help centre returned 403/503 to fetches, and neither Monster nor WTTJ documents its toolbar.

## 3. Recommendation: minimum v2 editor at parity (1 screen)

Rule applied: MUST = Y on at least 3 of the 4 sites; SKIP = Y on none of the 4.

**MUST (3 of 4 sites Y)**
1. **Bold**: Indeed, WTTJ, LinkedIn [I1][W1][L1]. Emit `<strong>`.
2. **Italic**: Indeed, WTTJ, LinkedIn [I1][W2][L1]. Emit `<em>`.
3. **Bulleted list**: Indeed, WTTJ, LinkedIn, plus Google [I1][W1][L1][G1]. Emit `<ul><li>`.
4. **AI writing assist**: Indeed, WTTJ, LinkedIn [I5][W3][L2]. Parity says MUST; see objection below.
5. **Paragraphs / line breaks** (implicit in every spec): `<p>`, `<br>` are on every allowlist [I1][L1][G1].

**SHOULD (2 of 4)**: headings (Indeed, WTTJ; LinkedIn strips the tag but keeps the text [L1]; Google ignores [G1]), preview (WTTJ, Monster), a hard character limit (Indeed 65,000 bytes, LinkedIn min 100; 25,000 max is third-party only).

**1 of 4, leave out of v2**: underline (LinkedIn only; Google ignores), links (WTTJ only; Indeed and LinkedIn strip `<a>`), nested lists (WTTJ only), tables (Indeed only; LinkedIn strips, Google ignores), Paste-from-Word (Monster only), templates (Monster only).

**SKIP (0 of 4 Y)**, reason quoted:
1. Numbered list: LinkedIn allowlist has no `<ol>`, "Other HTML tags will be stripped out" [L1]; Google "recognizes ... `<p>`, `<ul>`, and `<li>`" only [G1].
2. Strikethrough, highlight/colour: same LinkedIn strip rule [L1]; Indeed has "restrictions on attributes" [I4].
3. Font size: Indeed "header tags appear in consistent sizes" [I1].
4. Images/video in description: not on Indeed, LinkedIn or Google allowlists [I1][L1][G1].
5. Emoji picker, alignment, clear-formatting button, undo/redo, spell check: no source on any of the 4. Undo/redo and spell check come free from the browser in a `contenteditable` or `<textarea>`, so no build is needed.

**Output contract for JSON-LD and feeds**: store and emit only `p, br, strong, em, ul, li` (plus optional `h2/h3` if headings ship). That set is inside the Indeed and LinkedIn allowlists, and Google renders `p/ul/li` and tolerates the rest [G1]. Emit literal characters, not escaped entities: both Indeed [I1] and LinkedIn [L1] warn against them. Sanitise on paste to that allowlist, because Monster [M1] and Workable [A1] both report that pasted Word formatting breaks job-board output.

Claim: the parity rule makes AI assist a MUST. Objection: no site documents it as anything but optional, and each GreenJobs draft is a paid model call (cost per draft not measured here); Monster has no documented AI. Resolution: ship v2 with items 1, 2, 3 and 5. AI assist goes to the operator as a separate, budget-guarded item.

Claim: headings are a SHOULD. Objection: they would be lost on LinkedIn (1 of the 4 strips `<h*>`) and ignored by Google [G1]. Resolution: offer at most `h3`, and store it so that stripping leaves readable bold-looking text.

## 4. Open gaps (NOT FOUND, would need operator or a logged-in look)

1. The toolbar of the in-app posting editor on Indeed, Monster and LinkedIn: none is documented publicly, so we could not see which buttons exist. Indeed and LinkedIn rows rely on feed specs.
2. The full Indeed tag table: the page returned 403, so it could only be read from snippets. Whether `<ol>`, `<i>` and `<u>` are allowed is unconfirmed.
3. The tag list for Monster's `JobBody`: it lives in the partner XSD, which was not reachable.
4. No source documents emoji, alignment, undo/redo or spell check on any site.
