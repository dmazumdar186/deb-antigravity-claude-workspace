// The Worker's description sanitiser (port of build_site.sanitise_html): hostile employer HTML never
// survives into a job page. Benign-sample parity with Python is in parity.test.mjs.
import assert from 'node:assert/strict';
import test from 'node:test';
import { workerModule } from './helpers.mjs';

const { sanitiseHtml, stripTags, descriptionHtml, isEditorHtml } = await workerModule('render/sanitise.js');
const { renderDescription } = await workerModule('validate.js');
const BASE = 'https://greenjobs.ie/';
const UNSAFE = /<script|<iframe|<img|<svg|<object|<embed|<form|<input|<style|\son[a-z]+\s*=|javascript:|vbscript:|data:text|style=/i;

const HOSTILE = [
  '<script>alert(1)</script>',
  '<SCRIPT SRC=//evil.example/x.js></SCRIPT>',
  '<script src=//evil.example/x.js>',
  '<img src=x onerror=alert(1)>',
  '<img src=x onerror=alert(1)',
  '<p onclick="alert(1)" style="x">t</p>',
  '<a href="javascript:alert(1)">x</a>',
  '<a href="  JaVaScRiPt:alert(1)">x</a>',
  '<a href="&#106;avascript:alert(1)">x</a>',
  '<a href="java\tscript:alert(1)">x</a>',
  '<a href="data:text/html;base64,PHNjcmlwdD4=">x</a>',
  '<a href="vbscript:msgbox(1)">x</a>',
  '<svg onload=alert(1)><circle/></svg>',
  '<iframe src="https://evil.example"></iframe>',
  '<a<x> onmouseover=alert(1)>hover</a>',
  '<scr<script>ipt>alert(1)</scr</script>ipt>',
  '<p>ok</p><img src=x onerror=alert(1) ',
  '<form action=//evil><input name=q></form>',
  '<div style="background:url(javascript:alert(1))">x</div>',
  '<!-- <script>alert(1)</script> --><p>after</p>',
  '<math><mi xlink:href="javascript:alert(1)">x</mi></math>',
];

test('sanitiser: script, event handlers, styles and javascript:/data:/vbscript: URLs never survive', () => {
  for (const h of HOSTILE) {
    const out = sanitiseHtml(h, BASE);
    for (const tag of out.match(/<[^>]*>/g) || []) assert.doesNotMatch(tag, UNSAFE, `${h} -> ${out}`);
    assert.doesNotMatch(out, /<(script|iframe|img|svg)/i, `${h} -> ${out}`);
    // Nothing left can open a tag inside the page template that follows the description.
    assert.doesNotMatch(out, /<[a-z][^>]*$/i, `${h} leaves an open tag: ${out}`);
  }
});

test('sanitiser: safe links are absolutised with rel="noopener nofollow"; structure is kept', () => {
  assert.equal(sanitiseHtml('<p>See <a href="/about">us</a></p>', BASE), '<p>See <a href="https://greenjobs.ie/about" rel="noopener nofollow">us</a></p>');
  assert.equal(sanitiseHtml('<a href="mailto:jobs@example.com">mail</a>', BASE), '<a href="mailto:jobs@example.com" rel="noopener nofollow">mail</a>');
  assert.equal(sanitiseHtml('<h1>Role</h1><ul><li>A</li></ul>', BASE), '<h3>Role</h3><ul><li>A</li></ul>');
  assert.equal(sanitiseHtml('<a href="https://x.example/?a=1&b=&quot;2">q</a>', BASE), '<a href="https://x.example/?a=1&amp;b=%222" rel="noopener nofollow">q</a>');
});

test('plain-text descriptions (console) render as escaped paragraphs; HTML ones are sanitised', () => {
  assert.equal(descriptionHtml('Salary < 50k & bonus\n\nSecond para', BASE, renderDescription), '<p>Salary &lt; 50k &amp; bonus</p><p>Second para</p>');
  assert.equal(descriptionHtml('<p>Hi</p><script>x</script>', BASE, renderDescription), '<p>Hi</p>');
  assert.equal(stripTags('<p>A&amp;B</p><script>bad()</script>'), 'A&B');
});

// 2026-12-10 corpus defects (editor_corpus_roundtrip): plain text holding entity codes, and empty paragraphs gluing text.
test('plain text shows entity codes as characters, never as literal codes', () => {
  const out = descriptionHtml('Full&nbsp;time &amp; part&#x2019;time&#160;role &lt;3 years', BASE, renderDescription);
  assert.ok(!/&amp;nbsp|&amp;lt|&amp;#|&amp;amp/.test(out), out);
  assert.match(out, /Full time &amp; part’time role &lt;3 years/);
});

test('decoded < and > in plain text stay text (XSS): never markup', () => {
  for (const evil of ['&lt;script&gt;alert(1)&lt;/script&gt;', '&lt;img src=x onerror=alert(1)&gt;', '&#60;script&#62;x&#60;/script&#62;', '&amp;lt;script&amp;gt;']) {
    const out = descriptionHtml(evil, BASE, renderDescription);
    assert.ok(!/<(?!\/?p>)/.test(out), out); // the only markup is our own <p>; every decoded < is &lt;
  }
  // decoded once only; a semicolon-less code in a URL is not an entity
  assert.match(descriptionHtml('a?x=1&reg=2 &amp;lt;', BASE, renderDescription), /a\?x=1&amp;reg=2 &amp;lt;/);
});

test('double-encoded formatting tokens in plain text become line breaks, not visible code', () => {
  const out = descriptionHtml('Duties&lt;br&gt;&lt;b&gt;Skills&lt;/b&gt;&lt;br /&gt;Lift', BASE, renderDescription);
  assert.equal(out, '<p>Duties<br>Skills<br>Lift</p>');
});

test('an empty paragraph between bare text runs keeps them apart (uk:strat:11351936)', () => {
  const out = sanitiseHtml('<h3>Title</h3>First line<p></p>Second line<p></p>Third line<ul><li>x</li></ul>', BASE);
  assert.ok(!/First lineSecond|Second lineThird/.test(out.replace(/<[^>]+>/g, ' ')), out);
  assert.match(out, /First line<br><br>Second line<br><br>Third line/);
  // still dropped when it separates nothing
  assert.equal(sanitiseHtml('<p>a</p><p></p><p>b</p>', BASE), '<p>a</p><p>b</p>');
});

test('empty paragraphs only between tags add no blank line; mixed contexts keep each text run apart (uk:strat:11512796)', () => {
  // 11512796 shape: every empty <p> (also &nbsp; / <br> filled, also from an empty <div>) sits between block tags
  const tagOnly = sanitiseHtml('<p>Role</p><p></p><p>&nbsp;</p><div></div><ul><li>a</li></ul><p><br></p><h3>About</h3><p></p><p>Us</p>', BASE);
  assert.ok(!/<br>/.test(tagOnly), tagOnly);
  assert.ok(!/<p>(?:\s|&nbsp;|<br>)*<\/p>/.test(tagOnly), tagOnly);
  // text|text with &nbsp;/<br> filler and spaces around it still keeps a blank line; text|tag and tag|text add none
  const mixed = sanitiseHtml('<p>Intro</p>Alpha <p>&nbsp;<br></p> Beta<p></p><p>Gamma</p><p></p>Delta', BASE);
  assert.match(mixed, /Alpha<br><br>Beta/);
  assert.ok(!/Beta\s*<br>|<br>\s*Delta/.test(mixed), mixed);
  assert.ok(!/AlphaBeta|BetaGamma|GammaDelta/.test(mixed.replace(/<[^>]+>/g, ' ')), mixed);
});

test('a malformed "</b</p>" end tag never shows as visible code (uk:gj:cc609dbd)', () => {
  const out = sanitiseHtml('<p><b>Apply now</b</p>> then more', BASE);
  assert.ok(!/&lt;\/b|<\/b</.test(out), out);
  assert.ok(!/&lt;\//.test(sanitiseHtml('<p>x</b</p>y', BASE)));
});

test('inline <font> runs split mid-word stay one word (uk:strat:1793926)', () => {
  const out = sanitiseHtml('<div><font><font>W</font><font>elcome to the team</font></font></div>', BASE);
  assert.match(out, /Welcome to the team/);
  // block-ish unknown tags still separate words
  assert.ok(!/ab/.test(sanitiseHtml('<p>a<marquee>b</marquee></p>', BASE).replace(/<[^>]+>/g, '')));
});

// GRE-5 defect B (14 Dec 2026): a description written in the console editor lost its bold lines (unwrapBoldLines)
// and short paragraphs turned into headings (plainHeadings) at render. Editor-authored markup (isEditorHtml) now
// skips both import clean-ups; imported HTML (strong, div, span, attributes) keeps them byte-for-byte.
const LONG = 'Lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor.';
const EDITOR_SAMPLES = [
  `<p><b>Senior Tree Surgeon Wanted</b></p>\n<p>${LONG}</p>`,
  '<p><b>Key Duties:</b></p>\n<ul><li>alpha task</li><li>beta task</li></ul>',
  `<h3>Key Duties</h3>\n<p>${LONG}</p>`,
  `<p>About Us</p>\n<p>${LONG}</p>`,
  '<p>Must hold a <b>full licence</b> and PPE.</p>',
  `<p><b><i>Salary</i></b></p>\n<ol><li>Pension &amp; <u>health</u></li></ol>\n<p>Apply <a href="https://acme.ie/jobs?a=1&amp;b=2">here</a><br>today</p>`,
];
const { serialiseEditor } = await workerModule('routes/console.js');

test('GRE-5 B: a bold line written in the editor stays bold', () => {
  const x = EDITOR_SAMPLES[0];
  assert.equal(sanitiseHtml(x, BASE), x);
  assert.equal(descriptionHtml(x, BASE, () => 'plain'), x);
  assert.equal(sanitiseHtml(EDITOR_SAMPLES[1], BASE), EDITOR_SAMPLES[1]);
  assert.match(sanitiseHtml(EDITOR_SAMPLES[5], BASE), /<p><b><i>Salary<\/i><\/b><\/p>/);
});

test('GRE-5 B: an editor heading keeps its h3 and a short editor paragraph is not promoted to one', () => {
  assert.equal(sanitiseHtml(EDITOR_SAMPLES[2], BASE), EDITOR_SAMPLES[2]);
  assert.equal(sanitiseHtml(EDITOR_SAMPLES[3], BASE), EDITOR_SAMPLES[3]);
  assert.ok(!/<h3>About Us<\/h3>/.test(sanitiseHtml(EDITOR_SAMPLES[3], BASE)));
});

test('GRE-5 B: bold inside a paragraph is untouched, editor or imported', () => {
  assert.equal(sanitiseHtml(EDITOR_SAMPLES[4], BASE), EDITOR_SAMPLES[4]);
  assert.equal(sanitiseHtml('<div><p>Must hold a <strong>full licence</strong> and PPE.</p></div>', BASE),
    '<p>Must hold a <strong>full licence</strong> and PPE.</p>');
});

test('GRE-5 B: imported (legacy) HTML still gets the old clean-up exactly', () => {
  // strong line: unwrapped, then promoted to a heading (as before the fix)
  assert.equal(sanitiseHtml(`<p><strong>Senior Tree Surgeon Wanted</strong></p><p>${LONG}</p>`, BASE),
    `<h3>Senior Tree Surgeon Wanted</h3><p>${LONG}</p>`);
  // an attribute or a div is enough to mark it imported, even with only <b>
  assert.equal(sanitiseHtml(`<p class="x"><b>Permanent</b></p><p>${LONG}</p>`, BASE), `<h3>Permanent</h3><p>${LONG}</p>`);
  assert.equal(sanitiseHtml(`<div><p><b>About Us</b></p><p>${LONG}</p></div>`, BASE), `<h3>About Us</h3><p>${LONG}</p>`);
  assert.equal(sanitiseHtml(`<P><B>About Us</B></P><P>${LONG}</P>`, BASE), `<h3>About Us</h3><p>${LONG}</p>`);
  assert.equal(sanitiseHtml(`<p><b>About Us</b><br /></p><p>${LONG}</p>`, BASE), `<h3>About Us</h3><p>${LONG}</p>`);
  // the fingerprint: editor grammar only, block-wrapped, no stray tag
  for (const x of EDITOR_SAMPLES) assert.equal(isEditorHtml(x), true, x);
  for (const x of ['<p><strong>a</strong></p>', '<div>a</div>', '<p style="x">a</p>', 'a <b>b</b>', '<p>a</p> tail',
    '<p>a<br/>b</p>', '<p><a href="x" target="_blank">a</a></p>', '<p>a <script>x</script></p>', '<h2>a</h2>', '', null])
    assert.equal(isEditorHtml(x), false, String(x));
});

test('GRE-5 B: rendering is idempotent (twice gives identical HTML)', () => {
  for (const x of EDITOR_SAMPLES) {
    const once = sanitiseHtml(x, BASE);
    assert.equal(sanitiseHtml(x, BASE), once);
    assert.equal(descriptionHtml(x, BASE, () => ''), once);
    // re-rendering the output is stable too (a kept link gains rel="...", which marks the output imported, so skip those)
    if (!/<a /.test(once)) assert.equal(sanitiseHtml(once, BASE), once, x);
  }
});

test('GRE-5 B: editor box -> serialiseEditor -> render keeps bold lines and headings', () => {
  const el = (nodeName, ...childNodes) => ({ nodeType: 1, nodeName, childNodes, style: {}, getAttribute: () => null });
  const tx = (nodeValue) => ({ nodeType: 3, nodeName: '#text', nodeValue, childNodes: [] });
  const box = el('DIV', el('P', el('STRONG', tx('Senior Tree Surgeon Wanted'))), el('H2', tx('Key Duties')),
    el('UL', el('LI', tx('alpha task'))), el('P', tx('About Us')), el('P', tx(LONG)));
  const stored = serialiseEditor(box);
  assert.equal(stored, `<p><b>Senior Tree Surgeon Wanted</b></p>\n<h3>Key Duties</h3>\n<ul><li>alpha task</li></ul>\n<p>About Us</p>\n<p>${LONG}</p>`);
  assert.equal(sanitiseHtml(stored, BASE), stored);
});
