// Staff console: one form that posts to IE, UK or both; sector / region / type / workplace are dropdowns
// from the frozen taxonomy.json (rendered server-side, so no inline data or script); every field stays
// editable after posting; Close asks for confirmation; a closed job can be reopened; after Save the
// console links to the live page. Copy (B4) loads any job (live or closed) as a NEW post: same content, no id or
// version, status Live, closing date empty and required, the original's site(s) ticked. No inline script or style: the JS is a same-origin static file so the
// strict CSP (default-src 'self') holds. Auth (Access JWT + allow-list) and the version lock are upstream.

import { CONSOLE_TYPES, WORKPLACES, regionChoices } from '../facets.js';
import { TAXONOMY } from '../render/lib.js';
import { EDITOR_MARK } from '../render/sanitise.js';
import { CONSOLE_CSP, SECURITY_HEADERS } from '../util.js';
import { escapeHtml } from '../validate.js';
import { staffAddress } from '../accounts/core.js';

const CONSOLE_HEADERS = {
  ...SECURITY_HEADERS,
  'Content-Security-Policy': CONSOLE_CSP,
  'Cache-Control': 'no-store',
  'Cross-Origin-Opener-Policy': 'same-origin',
};

// Description editor (GRE-5, 9 Dec 2026; replaces the 3 Dec textarea toolbar that inserted raw tags). A
// contenteditable box shows formatted text, never markup; the browser edits it natively, so the caret and the native
// undo stack (Ctrl+Z / Ctrl+Y, plus the Undo / Redo buttons) survive every edit: the script NEVER rewrites the box
// while the user types. The stored value lives in the hidden textarea name="description": it is replaced by
// serialiseEditor(box) only on Save and only if the box was edited, so opening a job and saving it unedited keeps the
// stored description byte-identical. Markup produced: p, br, b, i, u, ul, ol, li, h3 and a (http/https/mailto href);
// the board still sanitises at render (render/sanitise.js). Editor v2 (9 Dec 2026): Heading (h3 <-> paragraph),
// Clear formatting, an emoji picker, a character count, and lists that are never nested inside a paragraph.
// [data-fmt, label, title (with its shortcut), toggles (carries aria-pressed)]
const DESC_TOOLS = [['b', '<b>B</b>', 'Bold (Ctrl+B)', 1], ['i', '<i>I</i>', 'Italic (Ctrl+I)', 1],
  ['h', 'Heading', 'Heading (Ctrl+Alt+2)', 1], ['ul', '&bull; List', 'Bulleted list (Ctrl+Shift+8)', 1],
  ['ol', '1. List', 'Numbered list (Ctrl+Shift+7)', 1], ['a', 'Link', 'Link (Ctrl+K)', 0],
  ['clear', 'Clear formatting', 'Clear formatting (Ctrl+\\)', 0],
  ['emoji', 'Emoji', 'Emoji (also Win+. or Ctrl+Cmd+Space)', 0],
  ['undo', 'Undo', 'Undo (Ctrl+Z)', 0], ['redo', 'Redo', 'Redo (Ctrl+Y)', 0]];
// The emoji picker: common emoji, inserted as the characters themselves (never entities)
const DESC_EMOJI = [['\u{1F44D}', 'Thumbs up'], ['\u{1F600}', 'Grinning face'], ['\u{1F642}', 'Slightly smiling face'],
  ['\u{1F389}', 'Party popper'], ['✅', 'Check mark'], ['⭐', 'Star'], ['\u{1F331}', 'Seedling'],
  ['\u{1F333}', 'Tree'], ['\u{1F30D}', 'Globe'], ['♻️', 'Recycling symbol'], ['☀️', 'Sun'],
  ['\u{1F4A1}', 'Light bulb'], ['\u{1F49A}', 'Green heart'], ['\u{1F4CD}', 'Pin'], ['\u{1F4C5}', 'Calendar'],
  ['\u{1F680}', 'Rocket']];

/**
 * Pure over any DOM-like tree (nodeType, nodeName, nodeValue, childNodes, getAttribute): the allow-listed markup of
 * an editor box (or of a parsed stored description / pasted HTML). Text is escaped (a no-break space becomes &nbsp;
 * so typed double spaces survive); inline runs and line breaks are kept; blocks become paragraphs; anything else is
 * unwrapped to its text or dropped (script, style, media, form controls). Runs in the browser and in the tests.
 */
export function serialiseEditor(root) {
  const esc = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/ /g, '&nbsp;');
  const BLOCK = /^(P|DIV|H[1-6]|BLOCKQUOTE|TABLE|THEAD|TBODY|TFOOT|TR|TD|TH|SECTION|ARTICLE|HEADER|FOOTER|MAIN|NAV|ASIDE|PRE|UL|OL|LI|HR|DL|DT|DD|FIGURE|ADDRESS)$/;
  const DROP = /^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT|IFRAME|OBJECT|EMBED|SVG|MATH|IMG|PICTURE|VIDEO|AUDIO|CANVAS|INPUT|TEXTAREA|SELECT|BUTTON|FORM|HEAD|TITLE|META|LINK|BASE)$/;
  const HREF = /^(https?:\/\/[^\s"'<>]+\.[^\s"'<>]+|mailto:[^\s"'<>@]+@[^\s"'<>@]+\.[^\s"'<>]+)$/i;
  const kids = (n) => Array.from(n.childNodes || []);
  const tag = (n) => String(n.nodeName || '').toUpperCase();
  const hasList = (n) => kids(n).some((k) => k.nodeType === 1 && (/^(UL|OL)$/.test(tag(k)) || hasList(k)));
  const visible = (h) => h.replace(/<[^>]*>|&nbsp;|\s/g, '') !== '';
  const trimBr = (h) => h.replace(/^(?:\s|<br>)+|(?:\s|<br>)+$/g, '');
  function inline(n) {
    let s = '';
    for (const c of kids(n)) s += one(c);
    return s;
  }
  function one(c) {
    if (c.nodeType === 3) return esc(c.nodeValue || '');
    if (c.nodeType !== 1) return '';
    const t = tag(c);
    if (DROP.test(t)) return '';
    if (t === 'BR') return '<br>';
    if (t === 'UL' || t === 'OL') return list(c);
    const inner = inline(c);
    if (BLOCK.test(t)) return visible(inner) ? '<br>' + trimBr(inner) + '<br>' : ''; // a block inside a line: its own line
    if (t === 'B' || t === 'STRONG') return visible(inner) ? '<b>' + inner + '</b>' : inner;
    if (t === 'I' || t === 'EM') return visible(inner) ? '<i>' + inner + '</i>' : inner;
    if (t === 'U') return visible(inner) ? '<u>' + inner + '</u>' : inner;
    if (t === 'A') {
      const h = String((c.getAttribute && c.getAttribute('href')) || '').trim();
      return HREF.test(h) && visible(inner) ? '<a href="' + h.replace(/&/g, '&amp;') + '">' + inner + '</a>' : inner;
    }
    // Safari can write bold/italic/underline as styled spans; keep them as <b>/<i>/<u> instead of losing the formatting
    const st = c.style || {};
    if (!visible(inner)) return inner;
    let out = inner; // span, font, sup ...: keep the text
    if (/underline/.test(String(st.textDecoration || '') + ' ' + String(st.textDecorationLine || ''))) out = '<u>' + out + '</u>';
    if (st.fontStyle === 'italic') out = '<i>' + out + '</i>';
    if (st.fontWeight === 'bold' || Number(st.fontWeight) >= 600) out = '<b>' + out + '</b>';
    return out;
  }
  function list(n) {
    const t = tag(n) === 'OL' ? 'ol' : 'ul';
    const items = [];
    for (const c of kids(n)) {
      if (c.nodeType === 3 && !String(c.nodeValue || '').trim()) continue;
      const li = trimBr(c.nodeType === 1 && tag(c) === 'LI' ? inline(c) : one(c)).replace(/<br>(<[uo]l>)/g, '$1').replace(/(<\/[uo]l>)<br>/g, '$1');
      if (visible(li)) items.push('<li>' + li + '</li>');
    }
    return items.length ? '<' + t + '>' + items.join('') + '</' + t + '>' : '';
  }
  function blocks(n) {
    const out = [];
    let buf = '';
    const flush = () => {
      const b = trimBr(buf.replace(/(?:<br>){3,}/g, '<br><br>'));
      if (visible(b)) out.push('<p>' + b + '</p>');
      buf = '';
    };
    for (const c of kids(n)) {
      const t = c.nodeType === 1 ? tag(c) : '';
      // a list never stays inside a paragraph or a heading: an inline wrapper (or heading) around one is flattened
      if (!t || !BLOCK.test(t)) {
        if (t && !DROP.test(t) && hasList(c)) { flush(); out.push(...blocks(c)); } else buf += one(c);
        continue;
      }
      flush();
      if (t === 'UL' || t === 'OL') { const l = list(c); if (l) out.push(l); }
      else if (/^H[1-6]$/.test(t) && hasList(c)) out.push(...blocks(c));
      else if (/^H[1-6]$/.test(t)) { const h = trimBr(inline(c)).replace(/<br>/g, ' '); if (visible(h)) out.push('<h3>' + h + '</h3>'); }
      else if (t === 'LI') { const l = trimBr(inline(c)); if (visible(l)) out.push('<ul><li>' + l + '</li></ul>'); }
      else if (t !== 'HR') out.push(...blocks(c));
    }
    flush();
    return out;
  }
  return blocks(root).join('\n');
}

/**
 * Pure: the editor box markup for a stored description. Plain text (no tags) shows as the board renders it (blank
 * line = paragraph, newline = line break, & < > escaped); stored HTML is parsed (parse: string -> DOM-like root; in
 * the browser an inert DOMParser document) and rebuilt by serialiseEditor, so no stored tag reaches the page as code.
 */
export function storedToEditor(stored, parse) {
  let s = String(stored == null ? '' : stored);
  if (/<\/?(p|br|ul|ol|li|div|b|strong|em|i|u|h[1-6]|a|span|table|tr|td|blockquote)\b[^>]*>/i.test(s)) {
    s = s.replace(/\r\n?/g, '\n');
    // Stored markup cut off inside a tag (imports capped at 20,000 chars, e.g. `...</p><ul style="...` with no `>`):
    // a browser parser swallows that dangling fragment, so an edited Save would drop text the public page shows.
    // Keep it as visible text instead.
    const cut = s.lastIndexOf('<');
    if (cut >= 0 && s.indexOf('>', cut) < 0) s = s.slice(0, cut) + '&lt;' + s.slice(cut + 1);
    return serialiseEditor(parse(s));
  }
  // plain text holding entity codes shows the characters exactly as the board does (sanitise.js decodePlainEntities +
  // validate.renderDescription): same NAMED map (&nbsp; = U+00A0, &colon; &Tab; &NewLine;), decoded once, then CR
  // normalised (so a decoded &#13; breaks a line too), then escaped: a decoded < or > stays text. Self-contained on
  // purpose: this function is embedded verbatim in the browser script and cannot import.
  const NM = { amp: '&', lt: '<', gt: '>', colon: ':', Tab: '\t', NewLine: '\n', quot: '"', apos: "'", nbsp: '\u00a0', bull: '\u2022', ndash: '\u2013', mdash: '\u2014', pound: '\u00a3', euro: '\u20ac', hellip: '\u2026', rsquo: '\u2019', lsquo: '\u2018', rdquo: '\u201d', ldquo: '\u201c', middot: '\u00b7', copy: '\u00a9', reg: '\u00ae' };
  const before = s;
  s = s.replace(/&(#[0-9]+|#[xX][0-9a-fA-F]+|[a-zA-Z]+);/g, (m, e) => {
    if (e[0] !== '#') return Object.prototype.hasOwnProperty.call(NM, e) ? NM[e] : m;
    const n = e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
    return !Number.isFinite(n) || n === 0 || n > 0x10ffff || (n >= 0xd800 && n <= 0xdfff) ? '\ufffd' : String.fromCodePoint(n);
  });
  if (s !== before) s = s.replace(/<\/?(?:br|p|div|li|ul|ol|h[1-6]|tr|table)\s*\/?>/gi, '\n').replace(/<\/?(?:b|strong|i|em|u|span|font|html|body|a)\s*\/?>/gi, '');
  s = s.replace(/\r\n?/g, '\n');
  const esc = (t) => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  return s.split(/\n{2,}/).map((p) => p.trim()).filter(Boolean).map((p) => '<p>' + esc(p).replace(/\n/g, '<br>') + '</p>').join('\n');
}

/** Pure (F5): why the job description file was not added or removed, in plain words. Embedded in console.js. */
export function fileErrorText(status, data) {
  const code = data && typeof data.error === 'string' ? data.error : '';
  if (code === 'file_too_large') return 'the file is larger than 5 MB.';
  if (code === 'file_empty') return 'the file is empty.';
  if (code === 'unsupported_file') return 'it is not a PDF or Word file.';
  if (code === 'unauthenticated' || status === 401) return 'you are signed out. Sign in again and try once more.';
  if (code === 'forbidden' || code === 'not_found') return 'this account cannot change the file of this job.';
  if (code === 'rate_limited' || status === 429) return 'too many requests. Wait a minute and try again.';
  return 'the site could not complete this just now. Wait a minute and try again.';
}

/**
 * Pure (B5.1, prod E2E 3 Dec): the console line for a refused save, from the API's status and error code. Each code
 * gets a true message; only the real version clash (stale_version) says someone else edited the job. `staff` is the
 * board's staff address (body data-staff). Runs in the browser (embedded in console.js) and in the tests.
 */
export function saveErrorText(status, data, staff) {
  const code = data && typeof data.error === 'string' ? data.error : '';
  const to = staff || 'GreenJobs staff';
  if (code === 'stale_version') return 'Someone else edited this job. Reload and try again.';
  if (code === 'no_job_credits' || code === 'no_credits') return 'Not saved: no job credits left. GreenJobs staff add credits: email ' + to + '.';
  if (code === 'pending_approval') return 'Not saved: your company is waiting for approval by GreenJobs staff. You will get an email when it is approved.';
  if (code === 'forbidden') return 'Not saved: this account cannot post jobs here (GreenJobs did not approve the company registration, or its posting access has ended). If you think this is a mistake, email ' + to + '.';
  if (code === 'unauthenticated' || status === 401) return 'Not saved: you are signed out. Sign in again in another tab, then Save.';
  if (code === 'rate_limited' || status === 429) return 'Not saved: too many requests. Wait a minute and Save again.';
  const fields = data && Array.isArray(data.fields) ? data.fields : [];
  if (code === 'invalid_input' && fields.length) {
    const FIELD = { title: 'enter a job title of 3 to 160 characters', employer: 'choose a company', location: 'enter a location',
      region: 'choose a region', region_by_site: 'choose a region for each site', regions: 'choose 1 to 10 regions (for a job in more regions, choose the nationwide option)', regions_by_site: 'choose 1 to 10 regions for each site (for a job in more regions, choose the nationwide option)', job_type: 'choose a job type', description: 'write a description of at least 20 characters',
      summary: 'keep the summary to 300 characters', sal_text: 'keep the salary text to 120 characters', sal_min: 'enter the minimum salary as a whole number, with no commas or symbols',
      sal_max: 'the maximum salary must be a whole number that is not lower than the minimum salary', currency: 'choose a salary currency', period: 'choose a salary period',
      sectors: 'choose 1 to 5 sectors', reference: 'keep the job reference to 60 characters', apply_mode: 'choose how candidates apply', apply_email: 'enter a valid email address for applications',
      apply_url: 'enter the full web address for applications, starting with https://', closing: 'choose a closing date that is today or later and within the allowed period',
      status: 'choose a status', sites: 'choose at least one site', featured: 'featured can only be set by GreenJobs staff', version: 'reload the page and try again' };
    return 'Not saved. Please check: ' + fields.map((k) => FIELD[k] || FIELD[String(k).replace(/_id$/, '')] || String(k).replace(/_/g, ' ')).join('; ') + '.';
  }
  if (status >= 500 || code === 'internal') return 'Not saved: the site could not complete this just now. Nothing was changed. Wait a minute and Save again.';
  return 'Not saved: ' + String(code || status).replace(/_/g, ' ') + (fields.length ? ' (' + fields.join(', ').replace(/_/g, ' ') + ')' : '') + '.';
}

const opt =(v, label = v) => `<option value="${escapeHtml(v)}">${escapeHtml(label)}</option>`;

// F29 (Gaia, 9 Dec): the salary currency is chosen once and stored on every site row of a cross-post (no conversion).
// The poster's own site currency is listed first and selected, so a form reset and a browser agree on the default.
const SITE_CURRENCY = { ie: 'EUR', uk: 'GBP' };
const CURRENCY_LABEL = { EUR: 'EUR (&euro;)', GBP: 'GBP (&pound;)' };
function currencyOpts(site) {
  const own = SITE_CURRENCY[site] || 'EUR';
  return [own, ...Object.keys(CURRENCY_LABEL).filter((c) => c !== own)]
    .map((c) => `<option value="${c}"${c === own ? ' selected' : ''}>${CURRENCY_LABEL[c]}</option>`).join('');
}

export function consoleHtml(site, email) {
  const sectorOpts = TAXONOMY.sectors.map((s) => opt(s.name)).join('');
  const regionSelect = (s) => `<label data-region-for="${s}">Region (${s.toUpperCase()}) <select name="region_${s}">${regionChoices(s).map((r) => opt(r)).join('')}</select></label>`;
  // H21: further regions of the same job. Unnamed checkboxes (read by data attribute), so the form's field loops skip them.
  const moreRegions = (s) => `<fieldset class="more-regions" data-more-regions-for="${s}"><legend>More regions (${s.toUpperCase()}), optional, up to 10 in total</legend>${regionChoices(s).map((r) => `<label class="inline"><input type="checkbox" data-more-region="${s}" value="${escapeHtml(r)}"> ${escapeHtml(r)}</label>`).join('')}</fieldset>`;
  const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GreenJobs posting console (${escapeHtml(site)})</title>
<link rel="stylesheet" href="/admin/console.css"></head>
<body data-site="${escapeHtml(site)}" data-staff="${escapeHtml(staffAddress(site))}" data-taxonomy-version="${TAXONOMY.version}">
<header><h1>GreenJobs posting console</h1><p>Site <strong>${escapeHtml(site)}</strong> &middot; signed in as ${escapeHtml(email)}</p></header>
<main>
<section><h2 id="form-title">Post a job</h2>
<form id="job-form" autocomplete="off">
<input type="hidden" name="job_id"><input type="hidden" name="version">
<fieldset id="sites"><legend>Post to</legend>
<label class="inline"><input type="checkbox" name="site_ie" value="ie"${site === 'ie' ? ' checked' : ''}> greenjobs.ie</label>
<label class="inline"><input type="checkbox" name="site_uk" value="uk"${site === 'uk' ? ' checked' : ''}> greenjobs.co.uk</label>
</fieldset>
<label>Title <input name="title" required minlength="3" maxlength="160"></label>
<label>Employer <input name="employer" required maxlength="200" list="employers"></label><datalist id="employers"></datalist>
<label>Location (as shown) <input name="location" required maxlength="120" placeholder="e.g. Cork"></label>
${regionSelect('ie')}
${moreRegions('ie')}
${regionSelect('uk')}
${moreRegions('uk')}
<label>Sector <select name="sector1" required><option value="">Choose a sector</option>${sectorOpts}</select></label>
<label>Second sector (optional) <select name="sector2"><option value="">None</option>${sectorOpts}</select></label>
<label>Third sector (optional) <select name="sector3"><option value="">None</option>${sectorOpts}</select></label>
<label>Fourth sector (optional) <select name="sector4"><option value="">None</option>${sectorOpts}</select></label>
<label>Fifth sector (optional) <select name="sector5"><option value="">None</option>${sectorOpts}</select></label>
<label>Job reference (optional) <input name="reference" maxlength="60" placeholder="Your own code for this job"></label>
<label>Job type <select name="job_type"><option value="">Not stated</option>${CONSOLE_TYPES.map((t) => opt(t)).join('')}</select></label>
<label>Workplace <select name="workplace">${WORKPLACES.map((k) => opt(k, TAXONOMY.workplace[k])).join('')}</select></label>
<label>Salary text <input name="sal_text" maxlength="120" placeholder="e.g. EUR 55,000 - 65,000"></label>
<label>Salary from <input name="sal_min" type="number" min="0" step="1"></label>
<label>Salary to <input name="sal_max" type="number" min="0" step="1"></label>
<label>Salary currency <select name="currency">${currencyOpts(site)}</select></label>
<label>Salary per <select name="period"><option value="">year</option><option value="month">month</option><option value="day">day</option><option value="hour">hour</option></select></label>
<label>Summary <input name="summary" maxlength="300"></label>
<div class="desc"><span id="desc-label" class="lbl">Description</span>
<div id="desc-tools" class="tools" role="toolbar" aria-label="Format the description" aria-controls="desc-editor">${DESC_TOOLS.map(([k, label, title, toggles]) => `<button type="button" data-fmt="${k}" title="${title}" aria-label="${title}"${toggles ? ' aria-pressed="false"' : ''}${k === 'emoji' ? ' aria-expanded="false" aria-controls="desc-emoji"' : ''}>${label}</button>`).join('')}</div>
<div id="desc-emoji" class="emoji" role="group" aria-label="Insert an emoji" hidden>${DESC_EMOJI.map(([e, name]) => `<button type="button" data-emoji="${e}" title="${name}" aria-label="${name}">${e}</button>`).join('')}</div>
<div id="desc-editor" class="editor" contenteditable="true" role="textbox" aria-multiline="true" aria-labelledby="desc-label" aria-describedby="desc-hint desc-count" spellcheck="true"></div>
<textarea id="desc" name="description" maxlength="20000" rows="10" hidden tabindex="-1" aria-hidden="true"></textarea>
<p id="desc-count" class="hint count">0 characters</p>
<p id="desc-hint" class="hint">Type as in a document: Enter starts a new paragraph, Shift+Enter a new line. Select text, then use a button (Ctrl+B bold, Ctrl+I italic, Ctrl+U underline, Ctrl+Z undo). Heading turns the line into a heading and back. Links: https://, http:// or mailto: only.</p></div>
<div class="desc"><label for="jd-file">Job description file (PDF or Word, up to 5 MB)</label>
<input id="jd-file" type="file" accept=".pdf,.doc,.docx" aria-describedby="jd-hint">
<p id="jd-hint" class="hint">Optional. Visitors can download it from the job page. The description above is still needed: search uses it.</p>
<p id="jd-now" class="hint" hidden><span id="jd-text"></span> <a id="jd-open">Download</a> <button type="button" id="jd-remove">Remove file</button></p></div>
<label>Closing date <input name="closing" type="date"></label>
<label>Apply via <select name="apply_mode"><option value="email">Email (on-site form)</option><option value="link">External link (ATS)</option></select></label>
<label data-apply-for="email">Apply email (blank = site default inbox) <input name="apply_email" type="email" maxlength="254"></label>
<label data-apply-for="link" hidden>Apply URL (https only) <input name="apply_url" type="url" maxlength="2000" pattern="https://.+"></label>
<label>Status <select name="status"><option value="live">Live</option><option value="draft">Draft</option></select></label>
<label class="inline"><input type="checkbox" name="featured" value="1"> Featured advert (listed first, with a Featured tag)</label>
<button type="submit">Save</button> <button type="button" id="new-job">New job</button>
<p id="msg" role="status"></p>
<p id="view" hidden></p>
</form></section>
<section><h2>Jobs</h2>
<label id="company-box">Company <input id="company-filter" type="search" maxlength="100" list="company-names" autocomplete="off" placeholder="Part of a company name, e.g. Gaia Talent"><datalist id="company-names"></datalist></label>
<label>Search job titles <input id="search" type="search" maxlength="100" placeholder="Part of a job title, e.g. engineer"></label>
<label>Status <select id="status-filter"><option value="">All</option><option value="live" selected>Live</option><option value="draft">Draft</option><option value="closed">Closed</option></select></label>
<p><label class="inline"><input type="checkbox" id="select-all"> Select every open job shown</label> <button type="button" id="bulk-close">Close selected</button> <span id="count" role="status"></span></p>
<table class="jobs"><thead><tr><th>Title</th><th>Employer</th><th>Status</th><th>Closing</th><th></th></tr></thead><tbody id="jobs"></tbody></table>
<p id="pager"><button type="button" id="prev-page">Previous</button> <span id="page-info"></span> <button type="button" id="next-page">Next</button></p></section>
</main>
<script src="/admin/console.js" defer></script>
</body></html>`;
  return new Response(html, { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8', ...CONSOLE_HEADERS } });
}

const CONSOLE_CSS = `body{font:15px/1.45 system-ui,sans-serif;margin:0 auto;max-width:1100px;padding:1rem;color:#14301f}
[hidden]{display:none!important}
dialog{border:1px solid #c9d6cf;border-radius:10px;padding:1.25rem 1.5rem;max-width:30rem;width:calc(100% - 2rem);box-shadow:0 12px 40px rgba(0,0,0,.25)}
dialog::backdrop{background:rgba(16,40,30,.45)}
dialog h2{margin-top:0}
dialog p:last-child{margin-bottom:0;display:flex;gap:.5rem;justify-content:flex-end}label{display:block;margin:.4rem 0}input,select,textarea{display:block;width:100%;max-width:42rem;padding:.35rem;font:inherit}
label.inline{display:inline-block;margin-right:1.2rem}label.inline input{display:inline;width:auto}.more-regions label.inline{padding:.3rem 0;min-height:24px}
fieldset{border:1px solid #d5e3d9;max-width:42rem}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #d5e3d9;padding:.35rem;text-align:left}
button{padding:.4rem .9rem;font:inherit;cursor:pointer}#msg{min-height:1.5em}
.desc{margin:.4rem 0}.desc label{margin:0 0 .2rem}.tools{display:flex;flex-wrap:wrap;gap:.3rem;margin:.2rem 0}
.tools button{padding:.2rem .6rem}.tools button:focus-visible,textarea:focus-visible,.editor:focus-visible{outline:2px solid #14301f;outline-offset:2px}
.lbl{display:block;margin:0 0 .2rem}.editor{box-sizing:border-box;max-width:100%;width:42rem;min-height:12rem;max-height:32rem;overflow:auto;padding:.5rem .6rem;border:1px solid #767676;border-radius:2px;background:#fff;overflow-wrap:anywhere}
.editor p,.editor ul,.editor ol,.editor h3,.editor div{margin:0 0 .75em}.editor div div{margin:0}.editor h3{font-size:1.05em}.editor a{color:#0b5d2a}
.tools button[aria-pressed="true"]{background:#14301f;color:#fff}.count{text-align:right;max-width:42rem}
.emoji{display:flex;flex-wrap:wrap;gap:.2rem;max-width:20rem;margin:.2rem 0;padding:.3rem;border:1px solid #767676;border-radius:4px;background:#fff}
.emoji[hidden]{display:none}.emoji button{padding:.15rem .35rem;font-size:1.2em;line-height:1}.emoji button:focus-visible{outline:2px solid #14301f;outline-offset:1px}
.hint{margin:.2rem 0;font-size:.85em;color:#3c5a47}
header,td{overflow-wrap:anywhere}input,select,textarea,fieldset{box-sizing:border-box;max-width:100%}#pager button:disabled{opacity:.5;cursor:default}
@media (max-width:640px){body{padding:.6rem}table.jobs,table.jobs tbody,table.jobs tr,table.jobs td{display:block;width:auto}
table.jobs thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
table.jobs tr{border:1px solid #d5e3d9;border-radius:6px;margin:.5rem 0;padding:.3rem .5rem}
table.jobs td{border:0;padding:.15rem 0}table.jobs td[data-label]:not([data-label=""])::before{content:attr(data-label) ": ";font-weight:600}
table.jobs td button{margin:.15rem 0}}`;

const CONSOLE_JS = `'use strict';
(function () {
  const form = document.getElementById('job-form');
  const msg = document.getElementById('msg');
  const view = document.getElementById('view');
  const tbody = document.getElementById('jobs');
  const search = document.getElementById('search');
  const statusFilter = document.getElementById('status-filter');
  const company = document.getElementById('company-filter'); // staff page only (the employer page has no Company box)
  const SITE = document.body.getAttribute('data-site');
  const STAFF = document.body.getAttribute('data-staff') || '';
  let all = [];
  let copying = null; // B4: the job a Copy was taken from (the closing date must be set again before Save)
  // the stored description exactly as the API sent it: a textarea's value turns CRLF into LF (HTML spec), so an
  // unedited Save sends this, never the textarea (53,729 prod rows hold CR; 9 Dec corpus run)
  let storedDesc = null;
  const say = (t) => { msg.textContent = t; };
  async function api(method, path, body, key) {
    const headers = { 'Content-Type': 'application/json' };
    if (method !== 'GET') headers['Idempotency-Key'] = key || crypto.randomUUID();
    const res = await fetch(path, { method, headers, credentials: 'same-origin', body: body ? JSON.stringify(body) : undefined });
    let data = {};
    try { data = await res.json(); } catch (e) { data = {}; }
    return { status: res.status, data };
  }
  // F5: the job description file. It is sent after the job itself is saved, as raw bytes, to that job's own address.
  const FILE_MAX = 5 * 1024 * 1024;
  const fileErrorText = ${fileErrorText.toString()};
  const fileInput = document.getElementById('jd-file');
  const fileNow = document.getElementById('jd-now');
  const fileUrl = (id) => '/api/admin/jobs/' + encodeURIComponent(id) + '/file';
  async function sendFile(id, file) {
    try {
      const res = await fetch(fileUrl(id), { method: 'POST', credentials: 'same-origin', body: file,
        headers: { 'Content-Type': 'application/octet-stream', 'Idempotency-Key': crypto.randomUUID() } });
      let data = {};
      try { data = await res.json(); } catch (e) { data = {}; }
      return res.status < 400 ? '' : fileErrorText(res.status, data);
    } catch (e) { return 'the request did not reach the site. Check your connection and try again.'; }
  }
  // The file the opened job already has (nothing for a new or copied job: a copy starts without the file).
  async function showFile(id) {
    if (!fileNow) return;
    fileNow.hidden = true;
    if (!id) return;
    let r = null;
    try { r = await api('GET', fileUrl(id) + '/info'); } catch (e) { return; }
    const f = r.status === 200 ? r.data.file : null;
    if (!f || form.elements.job_id.value !== id) return; // another job was opened meanwhile
    document.getElementById('jd-text').textContent = 'Current file: ' + f.label + ', ' + (f.size < 1048576 ? Math.max(1, Math.round(f.size / 1024)) + ' KB' : (f.size / 1048576).toFixed(1) + ' MB') + '. Choose another file to replace it.';
    document.getElementById('jd-open').href = fileUrl(id);
    fileNow.hidden = false;
  }
  if (fileNow) document.getElementById('jd-remove').addEventListener('click', async () => {
    const id = form.elements.job_id.value;
    if (!id || saving || !window.confirm('Remove the file from this job? Visitors can no longer download it.')) return;
    let r = null;
    saving = true;
    try { r = await api('POST', fileUrl(id) + '/remove', {}); } catch (e) { r = null; } finally { saving = false; }
    if (!r || r.status >= 400) { say('File not removed: ' + (r ? fileErrorText(r.status, r.data) : 'the request did not reach the site. Check your connection and try again.')); return; }
    if (form.elements.job_id.value === id) {
      fileNow.hidden = true;
      // the removal was one version step; a larger step means someone else edited the job, and Save must still say so
      if (r.data.version === Number(form.elements.version.value) + 1) form.elements.version.value = String(r.data.version);
    }
    say('File removed.');
    load();
  });
  function cell(text) { const td = document.createElement('td'); td.textContent = text == null ? '' : String(text); return td; }
  function button(label, fn) { const b = document.createElement('button'); b.type = 'button'; b.textContent = label; b.addEventListener('click', fn); return b; }
  function showView(urls) {
    view.replaceChildren();
    for (const u of urls || []) {
      const a = document.createElement('a'); a.href = u; a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'View live: ' + u;
      view.append(a, ' ');
    }
    view.hidden = !(urls && urls.length);
  }
  // B5.3 (Diana, 3 Dec): the title search and status filter run server-side (?q=, ?status=) over every page,
  // so an employer with hundreds of jobs finds similar titles; ticked open jobs close together (Close selected).
  const countEl = document.getElementById('count');
  const selectAll = document.getElementById('select-all');
  const picked = new Set();
  const labels = document.querySelectorAll ? Array.from(document.querySelectorAll('table.jobs thead th')).map((th) => th.textContent) : [];
  function render() {
    tbody.replaceChildren();
    for (const id of Array.from(picked)) if (!all.some((j) => j.id === id && j.status !== 'closed')) picked.delete(id);
    for (const j of all) {
      const tr = document.createElement('tr');
      tr.append(cell(j.title), cell(j.employer), cell(j.status), cell(j.closing));
      const td = document.createElement('td');
      if (j.status !== 'closed') { // B5.4: tick to close several at once (Close selected)
        const cb = document.createElement('input'); cb.type = 'checkbox'; cb.className = 'pick'; cb.checked = picked.has(j.id); cb.setAttribute('data-id', j.id);
        cb.setAttribute('aria-label', 'Select ' + j.title);
        cb.addEventListener('change', () => { if (cb.checked) picked.add(j.id); else picked.delete(j.id); });
        td.append(cb, ' ');
      }
      td.append(button('Edit', () => fill(j)), ' ', button('Copy', () => copyJob(j)));
      if (j.status === 'live') {
        const a = document.createElement('a'); a.href = j.url; a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'View';
        td.append(' ', a);
      }
      if (j.status !== 'closed') {
        td.append(' ', button('Close', async () => {
          if (!window.confirm('Close "' + j.title + '"? It leaves the public board (the page answers "closed"). You can reopen it later.')) return;
          const c = await api('POST', '/api/admin/jobs/' + encodeURIComponent(j.id) + '/close');
          say(c.status === 200 ? 'Closed.' : 'Close failed: ' + (c.data.error || c.status));
          load();
        }));
      } else {
        td.append(' ', button('Reopen', async () => {
          const r = await api('PUT', '/api/admin/jobs/' + encodeURIComponent(j.id), { version: j.version, status: 'live' });
          if (r.status === 400 && (r.data.fields || []).indexOf('closing') >= 0) { fill(j); form.elements.status.value = 'live'; say('The closing date has passed: set a new one and Save to reopen.'); return; }
          say(r.status === 200 ? 'Reopened.' : 'Reopen failed: ' + (r.data.error || r.status));
          if (r.status === 200) showView(r.data.urls || [r.data.url]);
          load();
        }));
      }
      tr.append(td);
      Array.from(tr.children).forEach((c, i) => c.setAttribute('data-label', labels[i] || '')); // 390px card layout
      tbody.append(tr);
    }
    const dl = document.getElementById('employers');
    dl.replaceChildren();
    for (const name of Array.from(new Set(all.map((j) => j.employer).filter(Boolean))).sort()) {
      const o = document.createElement('option'); o.value = name; dl.append(o);
    }
  }
  // B5.4.1 S2: ONE server page per request (PAGE rows; Previous / Next), never every page: walking 19,498 jobs at 200 a
  // page used most of RATE_ADMIN_PER_MIN and the next search answered rate_limited. Search, Status and Company all
  // filter server-side (?q= ?status= ?employer=), combined.
  const PAGE = 50;
  const prevBtn = document.getElementById('prev-page');
  const nextBtn = document.getElementById('next-page');
  const pageInfo = document.getElementById('page-info');
  let offset = 0;
  let nextOffset = null;
  let loadSeq = 0;
  async function load() {
    const seq = ++loadSeq;
    const qs = '&q=' + encodeURIComponent(search.value.trim().slice(0, 100)) + '&status=' + encodeURIComponent(statusFilter.value)
      + (company ? '&employer=' + encodeURIComponent(company.value.trim().slice(0, 100)) : '');
    const r = await api('GET', '/api/admin/jobs?limit=' + PAGE + '&offset=' + offset + qs);
    if (seq !== loadSeq) return; // a newer search started
    if (r.status !== 200) { say(r.status === 429 ? 'Too many requests: wait a minute, then search again.' : 'Could not load jobs: ' + (r.data.error || r.status)); return; }
    all = r.data.jobs || [];
    nextOffset = r.data.next_offset ?? null;
    const total = typeof r.data.total === 'number' ? r.data.total : null;
    const filtered = Boolean(search.value.trim() || statusFilter.value || (company && company.value.trim()));
    const range = all.length ? (offset + 1) + '-' + (offset + all.length) : '0';
    if (countEl) countEl.textContent = total === null ? all.length + (all.length === 1 ? ' job' : ' jobs') + ' on this page' : total + (total === 1 ? ' job' : ' jobs') + (filtered ? ' match' : '');
    if (pageInfo) pageInfo.textContent = 'Showing ' + range + (total === null ? '' : ' of ' + total);
    if (prevBtn) prevBtn.disabled = offset === 0;
    if (nextBtn) nextBtn.disabled = nextOffset === null;
    if (selectAll) selectAll.checked = false;
    render();
  }
  function reload() { offset = 0; picked.clear(); load(); } // a new filter starts at page 1 with nothing ticked
  if (prevBtn) prevBtn.addEventListener('click', () => { offset = Math.max(0, offset - PAGE); picked.clear(); load(); });
  if (nextBtn) nextBtn.addEventListener('click', () => { if (nextOffset !== null) { offset = nextOffset; picked.clear(); load(); } });
  let typing = null;
  search.addEventListener('input', () => { clearTimeout(typing); typing = setTimeout(reload, 350); });
  statusFilter.addEventListener('change', reload);
  if (company) {
    const names = document.getElementById('company-names');
    let suggesting = null;
    let lastSuggest = '';
    company.addEventListener('input', () => {
      clearTimeout(suggesting);
      suggesting = setTimeout(async () => {
        reload();
        const v = company.value.trim().slice(0, 100);
        if (v.length < 2 || v === lastSuggest) return;
        lastSuggest = v;
        const r = await api('GET', '/api/admin/jobs'.replace(/jobs$/, 'employers') + '?q=' + encodeURIComponent(v)); // staff page only
        if (r.status !== 200 || !names) return;
        names.replaceChildren();
        for (const e of r.data.employers || []) { const o = document.createElement('option'); o.value = e.name; names.append(o); }
      }, 350);
    });
  }
  if (selectAll) selectAll.addEventListener('change', () => {
    for (const j of all) if (j.status !== 'closed') { if (selectAll.checked) picked.add(j.id); else picked.delete(j.id); }
    render();
  });
  const bulk = document.getElementById('bulk-close');
  if (bulk) bulk.addEventListener('click', async () => {
    // B5.4.1: only the ticked rows on the page shown (the checkboxes in the table), never a job off-screen
    const shown = new Set();
    for (const tr of Array.from(tbody.children)) for (const td of Array.from(tr.children)) for (const x of Array.from(td.children || [])) {
      if (x.className === 'pick' && x.checked) shown.add(x.getAttribute('data-id'));
    }
    const ids = all.filter((j) => picked.has(j.id) && shown.has(j.id) && j.status !== 'closed');
    if (!ids.length) { say('Tick the jobs to close first.'); return; }
    if (!window.confirm('Close ' + ids.length + (ids.length === 1 ? ' job' : ' jobs') + '? They leave the public board. You can reopen each one later.')) return;
    let ok = 0; const failed = [];
    for (const j of ids) {
      const c = await api('POST', '/api/admin/jobs/' + encodeURIComponent(j.id) + '/close');
      if (c.status === 200) { ok++; picked.delete(j.id); } else failed.push(j.title);
    }
    say('Closed ' + ok + (failed.length ? '. Not closed: ' + failed.join('; ') : '.'));
    if (selectAll) selectAll.checked = false;
    load();
  });
  // Exactly one apply target per mode: show the matching field, clear the other so the API never sees both.
  function syncMode() {
    const mode = form.elements.apply_mode.value;
    for (const label of form.querySelectorAll('[data-apply-for]')) {
      const on = label.getAttribute('data-apply-for') === mode;
      label.hidden = !on;
      const input = label.querySelector('input');
      input.required = on && mode === 'link';
      if (!on) input.value = '';
    }
  }
  // A region select per chosen site; editing shows only the job's own site.
  function syncSites() {
    const editing = Boolean(form.elements.job_id.value);
    for (const s of ['ie', 'uk']) {
      const on = editing ? form.elements.job_id.value.indexOf(s + ':') === 0 : form.elements['site_' + s].checked;
      form.querySelector('[data-region-for="' + s + '"]').hidden = !on;
      form.querySelector('[data-more-regions-for="' + s + '"]').hidden = !on;
    }
    document.getElementById('sites').hidden = editing;
  }
  // H21: the job's regions = the Region select first, then every ticked "More regions" box (no repeats).
  function moreBoxes(s) { return Array.from(form.querySelectorAll('[data-more-region="' + s + '"]')); }
  function regionList(s) {
    const first = form.elements['region_' + s].value;
    return [first].concat(moreBoxes(s).filter((b) => b.checked && b.value !== first).map((b) => b.value));
  }
  function setMore(s, regions) {
    const extra = (regions || []).slice(1);
    for (const b of moreBoxes(s)) b.checked = extra.indexOf(b.value) >= 0;
  }
  form.elements.apply_mode.addEventListener('change', syncMode);
  form.elements.site_ie.addEventListener('change', syncSites);
  form.elements.site_uk.addEventListener('change', syncSites);
  function fill(j) {
    copying = null; form.elements.closing.required = false;
    for (const el of form.elements) {
      if (!el.name || el.type === 'checkbox' || /^(sector[1-5]|region_..)$/.test(el.name)) continue;
      const v = j[el.name];
      el.value = v == null ? '' : String(v);
    }
    form.elements.job_id.value = j.id;
    if (fileInput) fileInput.value = '';
    showFile(j.id);
    const secs = j.sectors || [];
    for (let i = 0; i < 5; i++) form.elements['sector' + (i + 1)].value = secs[i] || '';
    const site = j.id.split(':')[0];
    // F29: a job saved before the currency choice existed has none stored; the server reads that as the row's site currency
    if (!form.elements.currency.value) form.elements.currency.value = site === 'uk' ? 'GBP' : 'EUR';
    if (j.region) form.elements['region_' + site].value = j.region;
    setMore('ie', []); setMore('uk', []); setMore(site, j.regions);
    form.elements.status.value = j.status === 'closed' ? 'live' : j.status;
    form.elements.featured.checked = Boolean(j.featured);
    storedDesc = j.description == null ? null : String(j.description);
    syncMode(); syncSites(); showView(j.status === 'live' ? [j.url] : []); loadEditor();
    document.getElementById('form-title').textContent = j.status === 'closed' ? 'Edit closed job (Save reopens it)' : 'Edit job';
    form.scrollIntoView({ block: 'start' }); // F31: the form sits above the jobs table; Edit brings it into view
  }
  // B4: Copy = a NEW job with the original's content. The original is never touched: job_id/version stay empty, so
  // Save POSTs a create; the closing date is left empty and required (staff set a new one).
  function copyJob(j) {
    document.getElementById('new-job').click();
    for (const el of form.elements) {
      if (!el.name || el.type === 'checkbox' || /^(sector[1-5]|region_..|job_id|version|closing|status)$/.test(el.name)) continue;
      const v = j[el.name];
      el.value = v == null ? '' : String(v);
    }
    const secs = j.sectors || [];
    for (let i = 0; i < 5; i++) form.elements['sector' + (i + 1)].value = secs[i] || '';
    const own = String(j.id).split(':')[0];
    if (!form.elements.currency.value) form.elements.currency.value = own === 'uk' ? 'GBP' : own === 'ie' ? 'EUR' : (SITE === 'uk' ? 'GBP' : 'EUR'); // F29
    const sites = j.sites && j.sites.length ? j.sites : [own];
    for (const s of ['ie', 'uk']) form.elements['site_' + s].checked = sites.indexOf(s) >= 0;
    if (j.region && form.elements['region_' + own]) form.elements['region_' + own].value = j.region;
    if (form.elements['region_' + own]) setMore(own, j.regions);
    form.elements.status.value = 'live';
    form.elements.closing.value = ''; form.elements.closing.required = true;
    form.elements.featured.checked = !form.elements.featured.disabled && Boolean(j.featured); // employer page: bought, never copied
    copying = j.id;
    storedDesc = j.description == null ? null : String(j.description);
    syncMode(); syncSites(); showView([]); loadEditor();
    document.getElementById('form-title').textContent = 'New job (copied from "' + j.title + '")';
    form.scrollIntoView({ block: 'start' }); // F31
    say('Copied. Set a new closing date, check the details, then Save to post it as a new job.');
  }
  // B3: reset via the prototype; no control inside the form may take a form member as id/name (it would shadow it)
  document.getElementById('new-job').addEventListener('click', () => {
    copying = null; storedDesc = null; form.elements.closing.required = false;
    HTMLFormElement.prototype.reset.call(form); form.elements.job_id.value = ''; form.elements.version.value = '';
    form.elements['site_' + SITE].checked = true;
    showFile('');
    syncMode(); syncSites(); showView([]); loadEditor();
    document.getElementById('form-title').textContent = 'Post a job';
  });
  // H5: one save at a time, and one key per identical save: the server answers a repeat of it with the job it already made.
  let saving = false; let saveKey = null; let saveOf = '';
  async function save(method, path, body) {
    const of = method + path + JSON.stringify(body);
    if (!saveKey || of !== saveOf) { saveKey = crypto.randomUUID(); saveOf = of; }
    const go = form.querySelector ? form.querySelector('button[type=submit]') : null;
    saving = true; if (go) go.disabled = true;
    try {
      const r = await api(method, path, body, saveKey);
      if (r.status < 400) saveKey = null;
      return r;
    } catch (e) { return null; } finally { saving = false; if (go) go.disabled = false; }
  }
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (saving) return;
    const f = form.elements;
    if (copying && !f.job_id.value && !f.closing.value) { say('Not saved: a copied job needs a new closing date.'); return; }
    // GRE-5: the box is turned into markup only now, and only if it was edited (an unedited job keeps its stored text).
    // EDITOR_MARK records that the editor wrote it, so the board keeps its bold lines and headings (render/sanitise.js).
    if (editor && dirty) { const html = serialiseEditor(editor); f.description.value = html ? EDITOR_MARK + html : ''; }
    if (editor && dirty) storedDesc = null;
    const descOut = storedDesc != null ? storedDesc : f.description.value; // unedited: byte-identical, CR included
    if (editor && !descOut.trim()) { say('Not saved: write a description.'); editor.focus(); return; }
    if (descOut.length > 20000) { say('Not saved: the description is ' + (descOut.length - 20000) + ' characters over the 20,000 limit (formatting counts). Shorten it and save again.'); if (editor) editor.focus(); return; }
    const file = fileInput && fileInput.files && fileInput.files[0] ? fileInput.files[0] : null;
    if (file && (file.size > FILE_MAX || !file.size || !/\\.(pdf|docx?)$/i.test(file.name))) {
      say('Not saved: ' + fileErrorText(400, { error: file.size > FILE_MAX ? 'file_too_large' : file.size ? 'unsupported_file' : 'file_empty' }) + ' Choose another job description file or clear the choice.');
      fileInput.focus(); return;
    }
    const body = {};
    for (const k of ['title', 'employer', 'location', 'description', 'summary', 'closing', 'apply_mode', 'sal_text', 'currency', 'status', 'job_type', 'workplace', 'period', 'reference']) {
      if (f[k].value !== '') body[k] = f[k].value;
    }
    if (descOut !== '') body.description = descOut;
    for (const k of ['sal_min', 'sal_max']) body[k] = f[k].value === '' ? null : Number(f[k].value);
    body.sectors = [1, 2, 3, 4, 5].map((i) => f['sector' + i].value).filter(Boolean);
    // Always sent, blank included, so switching mode on an edit clears the old target.
    body.apply_email = f.apply_email.value;
    body.apply_url = f.apply_url.value;
    body.featured = f.featured.checked;
    let r;
    for (const s of ['ie', 'uk']) if (regionList(s).length > 10) { say('Not saved: choose at most 10 regions (' + s.toUpperCase() + ').'); return; }
    if (f.job_id.value) {
      const site = f.job_id.value.split(':')[0];
      body.region = f['region_' + site].value;
      body.regions = regionList(site); // always sent on an edit, so unticking a box removes that region
      for (const k of ['summary', 'job_type', 'sal_text', 'period', 'reference']) if (!(k in body)) body[k] = '';
      body.version = Number(f.version.value);
      r = await save('PUT', '/api/admin/jobs/' + encodeURIComponent(f.job_id.value), body);
    } else {
      body.sites = ['ie', 'uk'].filter((s) => f['site_' + s].checked);
      if (!body.sites.length) { say('Choose at least one site to post to.'); return; }
      body.region_by_site = {};
      for (const s of body.sites) body.region_by_site[s] = f['region_' + s].value;
      // H21: sent only when a further region is ticked; otherwise the request is the same as before
      const more = body.sites.filter((s) => regionList(s).length > 1);
      if (more.length) { body.regions_by_site = {}; for (const s of more) body.regions_by_site[s] = regionList(s); }
      r = await save('POST', '/api/admin/jobs', body);
    }
    if (!r) { say('Not done: the request did not reach the site; check your connection and try again'); return; }
    if (r.status >= 400) say(saveErrorText(r.status, r.data, STAFF));
    else {
      const urls = r.data.urls || (r.data.url ? [r.data.url] : []);
      document.getElementById('new-job').click();
      if (body.status !== 'draft') showView(urls);
      let fileError = '';
      if (file) { // the form is already empty again, so opening another job while the file is on its way loses nothing
        const ids = [r.data.id].concat(r.data.ids || []).filter(Boolean);
        say('Saved. Sending the file, please keep this page open...');
        saving = true;
        fileError = await sendFile(ids.find((x) => x.indexOf(SITE + ':') === 0) || ids[0], file);
        saving = false;
      }
      say(fileError ? 'The job is saved, but the file was not added: ' + fileError + ' Open the job with Edit to add the file.' : 'Saved. It is on the public board within 5 minutes.');
    }
    load();
  });
  // Description editor (GRE-5; serialiseEditor / storedToEditor above, embedded verbatim). The browser edits the box
  // natively: no handler here ever rewrites it while the user types, so the caret and the native undo stack survive.
  // the bundler wraps named functions in __name(...) (esbuild keepNames); define it so the embedded copy runs in the browser
  var __name = (f) => f;
  const serialiseEditor = ${serialiseEditor.toString()};
  const storedToEditor = ${storedToEditor.toString()};
  const saveErrorText = ${saveErrorText.toString()};
  const EDITOR_MARK = ${JSON.stringify(EDITOR_MARK)};
  const desc = document.getElementById('desc');
  const editor = document.getElementById('desc-editor');
  const tools = document.getElementById('desc-tools');
  let dirty = false; // the box was edited since the stored description was loaded
  let saved = null; // the last selection inside the box (a toolbar click may move focus)
  const parse = (h) => new DOMParser().parseFromString(String(h), 'text/html').body; // inert: nothing in it runs
  const exec = (cmd, arg) => document.execCommand(cmd, false, arg);
  // One button = one undo step. A list or heading made in two native commands (formatBlock, then the list) leaves two
  // history entries, so one Ctrl+Z only undid half of it (20 of 21 corpus edit simulations, 9 Dec). The number of
  // entries the last compound action left is kept here and Undo / Redo walk that many; any other edit clears it.
  let undoSteps = 0;
  let redoSteps = 0;
  let edits = 0; // input events from the box; a native command that changed it fires one synchronously
  function steps(fns) { // run the commands; count those that changed the box (an unchanged one adds no history entry)
    let n = 0;
    for (const fn of fns) { const before = edits; fn(); if (edits !== before) n++; }
    undoSteps = n > 1 ? n : 0; redoSteps = 0;
  }
  function history(action) {
    const n = action === 'undo' ? undoSteps : redoSteps;
    for (let k = 0; k < Math.max(1, n); k++) exec(action);
    if (action === 'undo') { redoSteps = n; undoSteps = 0; } else { undoSteps = n; redoSteps = 0; }
  }
  const emojiBox = document.getElementById('desc-emoji');
  const emojiBtn = tools && tools.querySelector ? tools.querySelector('button[data-fmt="emoji"]') : null;
  const descCount = document.getElementById('desc-count');
  const LIST = { ul: 'insertUnorderedList', ol: 'insertOrderedList' };
  const STATE = { b: 'bold', i: 'italic', ul: 'insertUnorderedList', ol: 'insertOrderedList' };
  // v2: the visible text length (user-perceived characters, so an emoji counts once); the 20,000 limit is unchanged
  function showCount() {
    if (!editor || !descCount) return;
    const t = String(editor.innerText == null ? editor.textContent : editor.innerText).replace(/\\n/g, '');
    let n = 0;
    if (typeof Intl !== 'undefined' && Intl.Segmenter) { for (const _ of new Intl.Segmenter().segment(t)) n++; } else n = Array.from(t).length;
    descCount.textContent = n.toLocaleString('en-IE') + (n === 1 ? ' character' : ' characters');
  }
  function loadEditor() {
    if (!editor || typeof DOMParser === 'undefined') return;
    // the allow-listed rebuild, parsed inert and moved in as nodes (never the stored markup itself, no HTML sink)
    editor.replaceChildren(...Array.from(parse(storedToEditor(desc ? desc.value : '', parse)).childNodes));
    dirty = false; saved = null; undoSteps = 0; redoSteps = 0;
    showCount(); syncPressed(); showEmoji(false);
  }
  function restoreSelection() {
    // a shortcut typed in the box: the live caret is right, and the saved one can lag a keystroke (selectionchange is async)
    if (document.activeElement === editor && inBox()) return;
    editor.focus();
    const sel = window.getSelection();
    if (saved && sel && editor.contains(saved.startContainer)) { sel.removeAllRanges(); sel.addRange(saved); }
  }
  function inBox() {
    const sel = window.getSelection();
    return !!(editor && sel && sel.rangeCount && editor.contains(sel.getRangeAt(0).startContainer));
  }
  function within(re) { // the nearest element around the caret whose tag matches, inside the box
    const sel = window.getSelection();
    let n = sel && sel.rangeCount ? sel.getRangeAt(0).startContainer : null;
    for (; n && n !== editor; n = n.parentNode) if (n.nodeType === 1 && re.test(n.nodeName)) return n;
    return null;
  }
  // Chrome puts the caret at the start of a line it turns into a list item; these keep it where it was (counted in
  // non-space characters from the top of the box, which the list command does not change). Selection only: no edit.
  function caretAt() {
    const sel = window.getSelection();
    if (!sel || !sel.isCollapsed || !sel.anchorNode || sel.anchorNode.nodeType !== 3 || !sel.anchorOffset || !editor.contains(sel.anchorNode)) return 0;
    const r = document.createRange(); r.setStart(editor, 0); r.setEnd(sel.anchorNode, sel.anchorOffset);
    return r.toString().replace(/\\s/g, '').length;
  }
  function caretTo(at) {
    if (at < 1) return;
    const w = document.createTreeWalker(editor, 4);
    for (let n = w.nextNode(); n; n = w.nextNode()) {
      const v = n.nodeValue || '';
      for (let k = 0; k < v.length; k++) if (!/\\s/.test(v[k]) && --at === 0) { window.getSelection().collapse(n, k + 1); return; }
    }
  }
  function isHeading() { try { return String(document.queryCommandValue('formatBlock')).toLowerCase() === 'h3'; } catch (e) { return false; } }
  function syncPressed() { // aria-pressed on the toggle buttons follows the formatting at the caret
    if (!tools || !tools.querySelectorAll) return;
    const here = inBox();
    for (const b of tools.querySelectorAll('button[aria-pressed]')) {
      const k = b.getAttribute('data-fmt');
      let on = false;
      if (here) { try { on = k === 'h' ? isHeading() : document.queryCommandState(STATE[k]); } catch (e) { on = false; } }
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    }
  }
  function showEmoji(open, focusFirst) {
    if (!emojiBox || !emojiBtn) return;
    emojiBox.hidden = !open;
    emojiBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open && focusFirst) { const first = emojiBox.querySelector('button'); if (first) first.focus(); }
  }
  function applyFmt(action) {
    if (!editor) return;
    if (action === 'emoji') { showEmoji(!!(emojiBox && emojiBox.hidden), true); return; }
    if (action === 'undo' || action === 'redo') { restoreSelection(); history(action); syncPressed(); return; }
    if (action === 'clear') { restoreSelection(); exec('removeFormat'); syncPressed(); return; }
    if (LIST[action]) {
      restoreSelection();
      const at = caretAt();
      // v2 (GRE-5 list bug): Chrome builds a list made from a <p> or a heading INSIDE it (<p><ul>...</ul></p>, which
      // also swallows the paragraphs after it); made from a div it stands on its own, so a paragraph becomes a div first
      const inLi = within(/^LI$/);
      steps([() => { if (!inLi) exec('formatBlock', 'div'); }, () => exec(LIST[action])]);
      caretTo(at);
      syncPressed();
      return;
    }
    if (action === 'h') {
      restoreSelection();
      if (isHeading()) steps([() => exec('formatBlock', 'p')]);
      else {
        const li = within(/^LI$/);
        // out of the list first: a heading never wraps a list
        steps([() => { if (li) exec(li.parentNode && li.parentNode.nodeName === 'OL' ? LIST.ol : LIST.ul); }, () => exec('formatBlock', 'h3')]);
      }
      syncPressed();
      return;
    }
    if (action === 'a') {
      const keep = saved;
      const url = String(window.prompt('Link address (https://... or mailto:...)', 'https://') || '').trim();
      saved = keep;
      if (!url || url === 'https://') { restoreSelection(); return; }
      if (!/^(https?:\\/\\/[^\\s"'<>]+\\.[^\\s"'<>]+|mailto:[^\\s"'<>@]+@[^\\s"'<>@]+\\.[^\\s"'<>]+)$/i.test(url)) { say('A link must start with https://, http:// or mailto: and be a full address.'); restoreSelection(); return; }
      restoreSelection();
      const sel = window.getSelection();
      if (sel && !sel.isCollapsed) exec('createLink', url);
      else { const a = document.createElement('a'); a.href = url; a.textContent = url.replace(/^mailto:/i, ''); exec('insertHTML', a.outerHTML); }
      return;
    }
    restoreSelection();
    if (STATE[action]) exec(STATE[action]);
    syncPressed();
  }
  if (editor && editor.addEventListener && document.addEventListener) {
    try { exec('defaultParagraphSeparator', 'p'); exec('styleWithCSS', false); } catch (e) { /* older engines: divs, serialised as paragraphs */ }
    editor.addEventListener('input', () => { dirty = true; });
    // the count, the pressed states and the undo grouping only read the box (document-level, so the box keeps its one input handler)
    document.addEventListener('input', (ev) => {
      if (ev.target !== editor) return;
      edits++;
      if (ev.inputType !== 'historyUndo' && ev.inputType !== 'historyRedo') { undoSteps = 0; redoSteps = 0; } // steps() sets them after its commands
      showCount();
    });
    document.addEventListener('keyup', (ev) => { if (ev.target === editor) syncPressed(); });
    document.addEventListener('selectionchange', () => {
      const sel = window.getSelection();
      if (sel && sel.rangeCount && editor.contains(sel.getRangeAt(0).startContainer)) { saved = sel.getRangeAt(0).cloneRange(); syncPressed(); }
    });
    // shortcuts for the buttons the browser has no key for (Ctrl+B / I / U / Z / Y stay native); Cmd on a Mac
    document.addEventListener('keydown', (ev) => {
      if (ev.target !== editor || !(ev.ctrlKey || ev.metaKey)) return;
      const alt = ev.altKey && !(ev.getModifierState && ev.getModifierState('AltGraph')); // AltGr types characters
      let a = '';
      if (ev.shiftKey && !ev.altKey && ev.code === 'Digit8') a = 'ul';
      else if (ev.shiftKey && !ev.altKey && ev.code === 'Digit7') a = 'ol';
      else if (alt && !ev.shiftKey && ev.code === 'Digit2') a = 'h';
      else if (!ev.shiftKey && !ev.altKey && (ev.key === '\\\\' || ev.code === 'Backslash')) a = 'clear';
      else if (!ev.shiftKey && !ev.altKey && String(ev.key).toLowerCase() === 'k') a = 'a';
      // Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z stay native unless the last button left several history entries
      else if (!ev.altKey && String(ev.key).toLowerCase() === 'z' && (ev.shiftKey ? redoSteps : undoSteps)) a = ev.shiftKey ? 'redo' : 'undo';
      else if (!ev.altKey && !ev.shiftKey && String(ev.key).toLowerCase() === 'y' && redoSteps) a = 'redo';
      if (!a) return;
      ev.preventDefault();
      applyFmt(a);
    });
    // paste: only the allow-listed markup (or plain text) goes in, through execCommand so Ctrl+Z undoes it
    editor.addEventListener('paste', (ev) => {
      const cd = ev.clipboardData;
      if (!cd) return;
      ev.preventDefault();
      const html = cd.getData('text/html');
      if (html) exec('insertHTML', serialiseEditor(parse(html)) || ' ');
      else exec('insertText', cd.getData('text/plain'));
    });
    editor.addEventListener('drop', (ev) => ev.preventDefault()); // dragged-in markup would skip the paste filter
    const label = document.getElementById('desc-label');
    if (label) label.addEventListener('click', () => editor.focus());
  }
  if (tools && tools.querySelectorAll) {
    for (const b of tools.querySelectorAll('button[data-fmt]')) {
      b.addEventListener('mousedown', (ev) => ev.preventDefault()); // keep the selection in the box
      b.addEventListener('click', () => applyFmt(b.getAttribute('data-fmt')));
    }
  }
  if (emojiBox && emojiBox.querySelectorAll) {
    for (const b of emojiBox.querySelectorAll('button[data-emoji]')) {
      b.addEventListener('mousedown', (ev) => ev.preventDefault());
      b.addEventListener('click', () => { showEmoji(false); restoreSelection(); exec('insertText', b.getAttribute('data-emoji')); });
    }
    emojiBox.addEventListener('keydown', (ev) => {
      const all = Array.from(emojiBox.querySelectorAll('button'));
      const i = all.indexOf(document.activeElement);
      if (ev.key === 'Escape') { ev.preventDefault(); showEmoji(false); if (emojiBtn) emojiBtn.focus(); }
      else if ((ev.key === 'ArrowRight' || ev.key === 'ArrowLeft') && i >= 0) {
        ev.preventDefault();
        all[(i + (ev.key === 'ArrowRight' ? 1 : all.length - 1)) % all.length].focus();
      }
    });
    emojiBox.addEventListener('focusout', (ev) => {
      const to = ev.relatedTarget;
      if (to && !emojiBox.contains(to) && to !== emojiBtn) showEmoji(false);
    });
  }
  loadEditor();
  syncSites();
  load();
})();
`;

export function consoleAsset(name) {
  if (name === 'console.js') return new Response(CONSOLE_JS, { headers: { 'Content-Type': 'text/javascript; charset=utf-8', ...CONSOLE_HEADERS } });
  if (name === 'console.css') return new Response(CONSOLE_CSS, { headers: { 'Content-Type': 'text/css; charset=utf-8', ...CONSOLE_HEADERS } });
  return null;
}
