// GRE-5 (9 Dec 2026, replaces the 3 Dec textarea toolbar tests): the console Description is a contenteditable box with
// Bold / Italic / Bullets / Numbered / Link / Undo / Redo; the hidden textarea name="description" carries the stored
// value and is rewritten from the box only on Save, only when the box was edited. Proven here (no browser): the page
// markup, the pure serialiseEditor / storedToEditor (embedded verbatim in console.js) over a small DOM shim, their
// output surviving the board sanitiser with paragraphs, line breaks, spaces, bold and lists intact, hostile markup
// stripped, and a job posted through the console API rendering it on the board. Real Chromium (caret, Ctrl+Z, no raw
// codes, unedited round trip): console_desc_editor_browser.test.mjs.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, validJobBody, workerModule } from './helpers.mjs';

const { consoleHtml, consoleAsset, serialiseEditor, storedToEditor } = await workerModule('routes/console.js');
const { sanitiseHtml, descriptionHtml, unescapeHtml } = await workerModule('render/sanitise.js');
const { renderDescription } = await workerModule('validate.js');
const { regionChoices } = await workerModule('facets.js');
const BASE = 'https://greenjobs.ie/';
const render = (v) => descriptionHtml(v, BASE, renderDescription);

// Minimal HTML -> DOM-like tree (nodeType / nodeName / nodeValue / childNodes / getAttribute), enough for the pure
// serialiser; void tags self-close, raw-text tags keep their body as one text node, unknown close tags pop to match.
const VOID = new Set(['br', 'img', 'hr', 'input', 'meta', 'link', 'base', 'source', 'wbr']);
const RAW = new Set(['script', 'style', 'textarea', 'title', 'noscript', 'template']);
function parse(html) {
  const root = { nodeType: 1, nodeName: 'BODY', childNodes: [], attrs: {}, getAttribute(k) { return this.attrs[k] ?? null; } };
  const stack = [root];
  const top = () => stack[stack.length - 1];
  const re = /<!--[\s\S]*?-->|<(\/?)([a-zA-Z][a-zA-Z0-9]*)((?:\s+[^\s=>\/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*\/?>|([^<]+|<)/g;
  let m;
  while ((m = re.exec(html))) {
    if (m[0].startsWith('<!--')) continue;
    if (m[4] !== undefined) { top().childNodes.push({ nodeType: 3, nodeName: '#text', nodeValue: unescapeHtml(m[4]) }); continue; }
    const name = m[2].toLowerCase();
    if (m[1]) {
      const i = stack.map((n) => n.nodeName).lastIndexOf(name.toUpperCase());
      if (i > 0) stack.length = i;
      continue;
    }
    const attrs = {};
    for (const a of m[3].matchAll(/([^\s=>\/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g)) attrs[a[1].toLowerCase()] = unescapeHtml(a[2] ?? a[3] ?? a[4] ?? '');
    const el = { nodeType: 1, nodeName: name.toUpperCase(), childNodes: [], attrs, getAttribute(k) { return this.attrs[k] ?? null; } };
    top().childNodes.push(el);
    if (RAW.has(name)) {
      const end = html.toLowerCase().indexOf('</' + name, re.lastIndex);
      const stop = end < 0 ? html.length : end;
      el.childNodes.push({ nodeType: 3, nodeName: '#text', nodeValue: html.slice(re.lastIndex, stop) });
      re.lastIndex = end < 0 ? html.length : html.indexOf('>', end) + 1 || html.length;
      continue;
    }
    if (!VOID.has(name) && !m[0].endsWith('/>')) stack.push(el);
  }
  return root;
}
const ser = (html) => serialiseEditor(parse(html));

test('console page: 10 native toolbar buttons, a contenteditable box and the hidden description field; no raw-code textarea', async () => {
  const html = await consoleHtml('ie', 'staff@greenjobs.ie').text();
  assert.match(html, /<div id="desc-tools" class="tools" role="toolbar" aria-label="Format the description" aria-controls="desc-editor">/);
  const tags = [...html.matchAll(/<button type="button" data-fmt="([a-z]+)" title="([^"]+)" aria-label="[^"]+"([^>]*)>/g)];
  assert.deepEqual(tags.map((m) => m[1]), ['b', 'i', 'h', 'ul', 'ol', 'a', 'clear', 'emoji', 'undo', 'redo']);
  for (const m of tags) {
    assert.match(m[2], /\((Ctrl|also )[^)]+\)$/, `${m[1]}: the title shows its shortcut`);
    assert.equal(/aria-pressed="false"/.test(m[3]), ['b', 'i', 'h', 'ul', 'ol'].includes(m[1]), `${m[1]}: aria-pressed only on toggles`);
  }
  assert.doesNotMatch(html, /data-fmt="(u|color|colour|highlight|size|img|image|table)"/, 'no underline button, colour, highlight, size, image or table');
  assert.equal((html.match(/<button type="button" data-emoji="/g) || []).length, 16, '16 emoji in the picker');
  assert.match(html, /<p id="desc-count" class="hint count"[^>]*>0 characters<\/p>/);
  assert.match(html, /<div id="desc-editor" class="editor" contenteditable="true" role="textbox" aria-multiline="true" aria-labelledby="desc-label"/);
  assert.match(html, /<textarea id="desc" name="description" maxlength="20000" rows="10" hidden tabindex="-1" aria-hidden="true"><\/textarea>/);
  const js = await consoleAsset('console.js').text();
  assert.match(js, /const serialiseEditor = function serialiseEditor\(/);
  assert.match(js, /const storedToEditor = function storedToEditor\(/);
  assert.match(js, /if \(editor && dirty\) \{ const html = serialiseEditor\(editor\); f\.description\.value = html \? EDITOR_MARK \+ html : .{2}; \}/, 'serialised on Save only, only when edited, with the editor mark');
  assert.doesNotMatch(js, /innerHTML|desc\.value = /, 'the script never rewrites the box or the field while typing');
  assert.match(js, /editor\.addEventListener\('input', \(\) => \{ dirty = true; \}\);/, 'typing only marks the box edited');
  assert.equal((js.match(/editor\.addEventListener\('(input|keyup|keydown|beforeinput)'/g) || []).length, 1, 'no other key/input handler on the box');
  assert.doesNotThrow(() => new Function(js), 'console.js parses');
  assert.ok(!/<script[^>]*>[^<]/.test(html), 'no inline script (CSP)');
});

test('serialiser: Chrome editor markup -> paragraphs, line breaks, bold, italic, lists, links; spaces and &nbsp; kept', () => {
  const box = 'Lead the <b>solar</b> team.<p>Line one<br>line two</p><div>A  div line that is a full sentence.</div><p><br></p>'
    + '<p>Two&nbsp; spaces &amp; <i>care</i> &lt;x&gt;</p><ul><li>Site <strong>surveys</strong></li><li>Grid<br></li></ul>'
    + '<ol><li>First</li><li><br></li></ol><p>See <a href="https://example.com/a?b=1&amp;c=2">our site</a> or <a href="mailto:hr@example.ie">write</a>.</p>';
  const out = ser(box);
  assert.equal(out, [
    '<p>Lead the <b>solar</b> team.</p>',
    '<p>Line one<br>line two</p>',
    '<p>A  div line that is a full sentence.</p>',
    '<p>Two&nbsp; spaces &amp; <i>care</i> &lt;x&gt;</p>',
    '<ul><li>Site <b>surveys</b></li><li>Grid</li></ul>',
    '<ol><li>First</li></ol>',
    '<p>See <a href="https://example.com/a?b=1&amp;c=2">our site</a> or <a href="mailto:hr@example.ie">write</a>.</p>',
  ].join('\n'));
  assert.equal(ser(out), out, 'serialising its own output is a fixed point (load -> save is stable)');
  const board = sanitiseHtml(out, BASE);
  assert.match(board, /<p>Lead the <b>solar<\/b> team\.<\/p>/);
  assert.match(board, /<p>Line one<br>line two<\/p>/, 'line break kept');
  assert.match(board, /<p>Two&nbsp; spaces &amp; <i>care<\/i> &lt;x&gt;<\/p>/, 'nbsp + space kept, entities stay text');
  assert.match(board, /<ul><li>Site <b>surveys<\/b><\/li><li>Grid<\/li><\/ul>/);
  assert.match(board, /<ol><li>First<\/li><\/ol>/);
  assert.match(board, /<a href="https:\/\/example\.com\/a\?b=1&amp;c=2" rel="noopener nofollow">our site<\/a>/);
  assert.equal((board.match(/<p>/g) || []).length, 5, 'every paragraph survives as its own paragraph');
});

test('stored plain text loads as the board shows it; stored HTML loads rebuilt; both are fixed points', () => {
  const plain = 'Hello world & co\nline two <x>\n\nSecond para\n\n\nThird';
  const e = storedToEditor(plain, parse);
  assert.equal(e, '<p>Hello world &amp; co<br>line two &lt;x&gt;</p>\n<p>Second para</p>\n<p>Third</p>');
  assert.equal(render(plain), sanitiseHtml(e, BASE).replace(/\n/g, ""), 'editor view of plain text = what the board renders for it');
  assert.equal(ser(e), e, 'saving an edited plain description keeps the same paragraphs and breaks');
  const legacy = '<p>Lead the <b>solar</b> team.</p>\n<ul>\n<li>Site surveys</li>\n<li>Grid studies</li>\n</ul>\n<h2>About us</h2><div>We build &nbsp;wind farms.</div>';
  const l = storedToEditor(legacy, parse);
  assert.equal(l, '<p>Lead the <b>solar</b> team.</p>\n<ul><li>Site surveys</li><li>Grid studies</li></ul>\n<h3>About us</h3>\n<p>We build &nbsp;wind farms.</p>');
  assert.equal(storedToEditor(l, parse), l);
  assert.ok(!/</.test(storedToEditor('Plain <not a tag> text', parse).replace(/<\/?p>/g, '')), 'a "<" in plain text is escaped, never markup');
});

test('stored plain text with entity codes loads exactly as descriptionHtml decodes it (A2 item 2)', () => {
  // every NAMED entity the board decodes (incl. &colon; &Tab; &NewLine;), &nbsp; as U+00A0 (not a plain space),
  // a decoded &#13; normalised like a stored CR, numerics, an invalid numeric, and an unknown name left as typed
  const visible = (h) => unescapeHtml(h.replace(/\n/g, '').replace(/<br>/g, '\n').replace(/<\/p>/g, '\n\n').replace(/<[^>]+>/g, ''));
  const cases = [
    'Salary&colon; 40k&Tab;DOE&NewLine;Hybrid role',
    'Full&nbsp;time &amp; part&rsquo;time &lt;3 years&gt;',
    'Line one&#13;Line two&#13;&#13;Para two&#13;&#10;Para two line',
    '&bull; Surveys &ndash; grid &mdash; &pound;5 &euro;6 &hellip; &copy; &reg; &middot; &quot;q&quot; &apos;a&apos; &lsquo;s&rsquo; &ldquo;d&rdquo;',
    'Code &#x41;&#66; bad &#0; &#xD800; kept &unknown; &amp;lt;br&amp;gt; double',
    'Lead &lt;br&gt;Second line &lt;b&gt;bold&lt;/b&gt; &lt;script&gt;x',
  ];
  for (const plain of cases) {
    const e = storedToEditor(plain, parse);
    assert.equal(visible(e), visible(render(plain)), `editor text = board text for ${JSON.stringify(plain)}`);
    assert.ok(!/<(?!\/?(?:p|br)>)/.test(e), 'decoded < > stay text in the editor');
  }
  assert.ok(storedToEditor('a&nbsp;b', parse).includes('a b'), '&nbsp; is U+00A0 as on the board');
});

const HOSTILE = [
  '<script>alert(1)</script><p>ok</p>',
  '<img src=x onerror=alert(1)><p>ok</p>',
  '<p onclick="alert(1)" style="color:red">ok</p>',
  '<a href="javascript:alert(1)">ok</a>',
  '<a href=" JaVaScRiPt:alert(1)">ok</a>',
  '<a href="data:text/html;base64,PHNjcmlwdD4=">ok</a>',
  '<svg onload=alert(1)><circle/></svg><p>ok</p>',
  '<iframe src="https://evil.example"></iframe><p>ok</p>',
  '<style>p{color:red}</style><p>ok</p>',
  '<form action=//evil><input name=q><button>go</button></form><p>ok</p>',
  '<p>&lt;script&gt;alert(1)&lt;/script&gt; ok</p>',
  '<a href="https://ok.example/" onmouseover="alert(1)">ok</a>',
];
test('XSS: hostile pasted or stored markup is stripped by the editor serialiser AND by the board sanitiser', () => {
  const UNSAFE = /<(?!\/?(p|br|b|i|u|ul|ol|li|h3|a)\b)[a-z]|\son[a-z]+\s*=|javascript:|data:text|style=/i;
  for (const h of HOSTILE) {
    const out = ser(h);
    assert.doesNotMatch(out, UNSAFE, `${h} -> ${out}`);
    assert.ok(/ok/.test(out), `text kept: ${h} -> ${out}`);
    for (const t of out.match(/<[^>]*>/g) || []) assert.match(t, /^<\/?(p|br|b|i|u|ul|ol|li|h3|a)>$|^<a href="(https?:|mailto:)[^"]*">$/, `${h} -> ${t}`);
    const board = sanitiseHtml(out, BASE);
    assert.doesNotMatch(board, /<script|<img|<svg|<iframe|\son[a-z]+\s*=|javascript:/i, `${h} -> ${board}`);
    assert.equal(storedToEditor(h, parse), out, 'stored hostile HTML loads rebuilt the same way');
  }
  assert.equal(ser('<p>&lt;script&gt;x</p>'), '<p>&lt;script&gt;x</p>', 'escaped text stays escaped text');
});

test('end to end: a description saved from the editor renders on the board with its paragraphs, break, bold, list and link', async () => {
  const w = await makeWorld();
  const d = ser('<p>We are hiring a <b>solar lead</b> for utility-scale builds.</p><p>You will:<br>travel</p>'
    + '<ul><li>Run site surveys</li><li>Lead grid studies</li></ul><p>Questions? <a href="https://example.com/contact">Write to us</a>.</p>');
  const r = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ description: d, region: regionChoices('ie')[0], workplace: 'office' }) }));
  assert.equal(r.status, 201, await r.clone().text());
  const body = await r.json();
  const u = new URL(body.urls[0], 'https://greenjobs.ie');
  const res = await w.fetch(new Request(`https://greenjobs.ie${u.pathname}`));
  assert.equal(res.status, 200, u.pathname);
  const page = await res.text();
  assert.match(page, /<b>solar lead<\/b>/);
  assert.match(page, /<p>You will:<br>travel<\/p>/);
  assert.match(page, /<ul>\s*<li>Run site surveys<\/li>\s*<li>Lead grid studies<\/li>\s*<\/ul>/);
  assert.match(page, /<a href="https:\/\/example\.com\/contact" rel="noopener nofollow">Write to us<\/a>/);
});
