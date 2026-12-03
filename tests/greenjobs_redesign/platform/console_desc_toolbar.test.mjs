// Operator 3 Dec 2026: a formatting toolbar on the console Description (Bold / Italic / Bullets / Numbered / Link).
// The buttons insert only tags the board's sanitiser keeps (render/sanitise.js KEEP; links http/https/mailto only),
// no library, native buttons (keyboard accessible). Proven here: the pure formatDesc step (embedded verbatim in
// console.js), the markup surviving sanitiseHtml, and a job posted through the console API rendering it on the board.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, validJobBody, workerModule } from './helpers.mjs';

const { consoleHtml, consoleAsset, formatDesc } = await workerModule('routes/console.js');
const { sanitiseHtml, descriptionHtml } = await workerModule('render/sanitise.js');
const { renderDescription } = await workerModule('validate.js');
const { regionChoices } = await workerModule('facets.js');
const BASE = 'https://greenjobs.ie/';
const render = (v) => descriptionHtml(v, BASE, renderDescription);
const sel = (v, word) => [v.indexOf(word), v.indexOf(word) + word.length];

test('console page: a toolbar of 5 native buttons controlling the description; console.js carries formatDesc', async () => {
  const html = await consoleHtml('ie', 'staff@greenjobs.ie').text();
  assert.match(html, /<div id="desc-tools" class="tools" role="toolbar" aria-label="Format the description" aria-controls="desc">/);
  const btns = [...html.matchAll(/<button type="button" data-fmt="([a-z]+)" title="([^"]+)" aria-label="[^"]+">/g)].map((m) => m[1]);
  assert.deepEqual(btns, ['b', 'i', 'ul', 'ol', 'a']);
  assert.match(html, /<label for="desc">Description<\/label>/);
  assert.match(html, /<textarea id="desc" name="description" required/);
  const js = await consoleAsset('console.js').text();
  assert.match(js, /const formatDesc = function formatDesc\(/);
  assert.match(js, /ev\.ctrlKey \|\| ev\.metaKey/);
  assert.doesNotThrow(() => new Function(js), 'console.js parses');
  assert.ok(!/<script[^>]*>[^<]/.test(html), 'no inline script (CSP)');
});

test('bold and italic on HTML text: selection wrapped and kept selected; survives the sanitiser', () => {
  const v = '<p>Lead the solar team.</p>';
  let r = formatDesc(v, ...sel(v, 'solar'), 'b');
  assert.equal(r.value, '<p>Lead the <b>solar</b> team.</p>');
  assert.equal(r.value.slice(r.start, r.end), 'solar');
  r = formatDesc(r.value, ...sel(r.value, 'team'), 'i');
  assert.equal(sanitiseHtml(r.value, BASE), '<p>Lead the <b>solar</b> <i>team</i>.</p>');
});

test('plain text: the first button keeps paragraphs and line breaks, escapes & < >, and maps the selection', () => {
  const v = 'Hello world & co\nline two <x>\n\nSecond para';
  const r = formatDesc(v, ...sel(v, 'world'), 'b');
  assert.equal(r.value, '<p>Hello <b>world</b> &amp; co<br>\nline two &lt;x&gt;</p>\n<p>Second para</p>');
  assert.equal(r.value.slice(r.start, r.end), 'world');
  const out = render(r.value);
  assert.match(out, /<p>Hello <b>world<\/b> &amp; co<br>\s*line two &lt;x&gt;<\/p>/);
  assert.match(out, /<p>Second para<\/p>/);
  assert.ok(!/<x>/.test(out));
});

test('bullets and numbered: selected lines become list items; the paragraph around them is closed and reopened', () => {
  const v = 'Duties:\nSite surveys\nGrid studies\n\nApply today';
  const a = v.indexOf('Site');
  const r = formatDesc(v, a, v.indexOf('studies') + 'studies'.length, 'ul');
  assert.match(r.value, /<\/p>\n<ul>\n<li>Site surveys<\/li>\n<li>Grid studies<\/li>\n<\/ul>\n<p>/);
  const out = render(r.value);
  assert.match(out, /<ul>\s*<li>Site surveys<\/li>\s*<li>Grid studies<\/li>\s*<\/ul>/);
  assert.match(out, /<p>Apply today<\/p>/);
  const o = formatDesc('<p>a</p>\n', 9, 9, 'ol');
  assert.match(sanitiseHtml(o.value + '<p>x</p>', BASE), /<ol>\s*<li><\/li>\s*<\/ol>|<ol>/);
  const n = formatDesc('<p>one<br>two</p>', 3, 13, 'ol');
  assert.match(sanitiseHtml(n.value, BASE), /<ol>\s*<li>one<\/li>\s*<li>two<\/li>\s*<\/ol>/);
});

test('links: https, http and mailto only; anything else is refused with a message; href survives with rel', () => {
  const v = '<p>See our site or write.</p>';
  let r = formatDesc(v, ...sel(v, 'our site'), 'a', 'https://example.com/jobs?a=1&b=2');
  assert.equal(sanitiseHtml(r.value, BASE), '<p>See <a href="https://example.com/jobs?a=1&amp;b=2" rel="noopener nofollow">our site</a> or write.</p>');
  r = formatDesc(r.value, ...sel(r.value, 'write'), 'a', 'mailto:hr@example.ie');
  assert.match(sanitiseHtml(r.value, BASE), /<a href="mailto:hr@example\.ie" rel="noopener nofollow">write<\/a>/);
  r = formatDesc('<p>x</p>', 3, 3, 'a', 'http://example.org');
  assert.match(r.value, /<a href="http:\/\/example\.org">http:\/\/example\.org<\/a>/);
  for (const bad of ['javascript:alert(1)', 'data:text/html,x', 'example.com', 'https://', 'ftp://x.y', 'https://a.b/"onmouseover=1', '']) {
    const e = formatDesc(v, 0, 3, 'a', bad);
    assert.ok(e.error && !('value' in e), bad);
  }
});

test('end to end: a job saved through the console API with toolbar markup renders it on the board', async () => {
  const w = await makeWorld();
  let d = 'We are hiring a solar lead for utility-scale builds.\nYou will:\nRun site surveys\nLead grid studies\n\nQuestions? Write to us.';
  d = formatDesc(d, ...sel(d, 'solar lead'), 'b').value;
  d = formatDesc(d, d.indexOf('Run'), d.indexOf('studies') + 7, 'ul').value;
  d = formatDesc(d, ...sel(d, 'Write to us'), 'a', 'https://example.com/contact').value;
  const r = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ description: d, region: regionChoices('ie')[0], workplace: 'office' }) }));
  assert.equal(r.status, 201, await r.clone().text());
  const body = await r.json();
  const u = new URL(body.urls[0], "https://greenjobs.ie");
  const res = await w.fetch(new Request(`https://greenjobs.ie${u.pathname}`));
  assert.equal(res.status, 200, u.pathname);
  const page = await res.text();
  assert.match(page, /<b>solar lead<\/b>/);
  assert.match(page, /<ul>\s*<li>Run site surveys<\/li>\s*<li>Lead grid studies<\/li>\s*<\/ul>/);
  assert.match(page, /<a href="https:\/\/example\.com\/contact" rel="noopener nofollow">Write to us<\/a>/);
});
