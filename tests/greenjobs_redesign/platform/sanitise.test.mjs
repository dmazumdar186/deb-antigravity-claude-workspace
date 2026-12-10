// The Worker's description sanitiser (port of build_site.sanitise_html): hostile employer HTML never
// survives into a job page. Benign-sample parity with Python is in parity.test.mjs.
import assert from 'node:assert/strict';
import test from 'node:test';
import { workerModule } from './helpers.mjs';

const { sanitiseHtml, stripTags, descriptionHtml } = await workerModule('render/sanitise.js');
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
