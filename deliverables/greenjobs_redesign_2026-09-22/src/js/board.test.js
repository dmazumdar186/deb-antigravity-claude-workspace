'use strict';
// Visual fixes 20 Dec: the UK jobs address keeps a valid board= while that board is active, the page heading names the
// active sector, board logos blend into the header and the cookie banner wraps on a phone. main.js and jobs.js are
// DOM IIFEs, so the board helpers are lifted from the source and run here; the rest is asserted on the source text.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const MAIN = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8');
const JOBS = fs.readFileSync(path.join(__dirname, 'jobs.js'), 'utf8');
const CSS = fs.readFileSync(path.join(__dirname, '..', 'css', 'styles.css'), 'utf8');

const m = /var BOARDS = \{[\s\S]*?if \(BOARDS\[bk\]\) setBoard\(bk\);\n {2}\}/.exec(MAIN);
assert.ok(m, 'the board block is in main.js');
/** A fresh page: its own sessionStorage and no logo in the DOM (paintBoard returns early). */
function page(store = {}, search = '') {
  const G = {};
  const sessionStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
  new Function('G', 'ED', '$', 'sessionStorage', 'body', 'window', m[0])(G, 'uk', () => null, sessionStorage, null, { location: { search } });
  return G;
}

test('board= is kept for the board the sector belongs to', () => {
  const G = page({ 'gj-board': 'windjobs' });
  G.boardFromSector('Wind energy');
  assert.equal(G.boardKey('Wind energy'), 'windjobs');
  assert.equal(G.boardKey('  wind   ENERGY '), 'windjobs');
  assert.equal(G.boardKey(''), 'windjobs', 'no sector: the board the visitor arrived on stays');
});

test('board= goes when the sector is not that board\'s own, and follows a switch to another board', () => {
  const G = page();
  G.boardFromSector('Wind energy');
  assert.equal(G.boardKey('Policy & advocacy'), '');
  assert.equal(G.boardKey('Solar energy'), '', 'still WindJobs until the board itself switches');
  G.boardFromSector('Solar energy');
  assert.equal(G.boardKey('Solar energy'), 'solarjobs');
});

test('two boards share one sector: the active one is the one kept', () => {
  const sec = 'Ecology, nature recovery & biodiversity';
  const eco = page({ 'gj-board': 'ecologyjobs' });
  eco.boardFromSector(sec);
  assert.equal(eco.boardKey(sec), 'ecologyjobs');
  const cons = page({ 'gj-board': 'conservationjobs' });
  cons.boardFromSector(sec);
  assert.equal(cons.boardKey(sec), 'conservationjobs');
});

test('board= is never anything but a BOARDS key', () => {
  const keys = ['conservationjobs', 'ecologyjobs', 'environmentaljobs', 'renewableenergyjobs', 'solarjobs', 'wastejobs', 'waterjobs', 'windjobs'];
  const hostile = ['<img src=x onerror=alert(1)>', 'evilboard', '__proto__', 'constructor', 'toString', '"><script>', '../../x'];
  hostile.forEach((h) => {
    const G = page({ 'gj-board': h });
    G.boardFromSector(h);
    assert.equal(G.boardKey(h), '', h);
    assert.equal(G.boardKey(''), '', h);
  });
  ['constructor', 'tostring', 'evilboard', 'windjobsx'].forEach((k) => {
    assert.equal(page({}, '?board=' + k).boardKey(''), '', 'address ?board=' + k);
    assert.equal(page({}, '?board=' + k + '&sector=Wind%20energy').boardKey('Wind energy'), 'windjobs', 'the sector decides, not ' + k);
  });
  keys.forEach((k) => { assert.equal(page({}, '?board=' + k).boardKey(''), k, 'a real key from the address is kept'); });
  const G = page();
  keys.forEach((k) => { assert.equal(G.boardKey(k), ''); });
  assert.equal(page({ 'gj-board': 'windjobs' }).boardKey('Wind energy'), 'windjobs', 'the session board is the active one');
  assert.equal(page({ 'gj-board': 'windjobs' }).boardKey('Solar energy'), '');
});

test('jobs.js appends board= from main.js only, after the known query keys', () => {
  assert.match(JOBS, /G\.boardKey\(st\.sector\)/);
  assert.match(JOBS, /\(qs \? '&' : '\?'\) \+ 'board=' \+ bk/);
  assert.doesNotMatch(JOBS, /board=' \+ (?!bk\b)/);
});

test('the heading is written as text, from the page\'s own sector options', () => {
  const h = /function heading\(\) \{[\s\S]*?\n {2}\}/.exec(JOBS);
  assert.ok(h, 'heading() is in jobs.js');
  assert.match(h[0], /h1\.textContent = o \? H1 \+ ' in ' \+ o\.value : H1;/);
  assert.doesNotMatch(h[0], /innerHTML|insertAdjacentHTML|st\.sector\s*[;)]\s*$/m);
  assert.match(JOBS, /if \(h1 && h1\.textContent\.trim\(\) !== H1\) h1 = null;/, 'a Worker sector heading is left alone');
  // the same logic on a stand-in DOM
  const run = (sector, opts, text) => {
    const h1 = { textContent: text || 'Search live roles' };
    const G = { norm: (s) => String(s == null ? '' : s).toLowerCase() };
    const $$ = () => opts.map((v) => ({ value: v }));
    new Function('G', 'st', 'f', '$$', 'h1', 'H1', `${h[0]}; heading();`)(G, { sector }, { sector: {} }, $$, h1, 'Search live roles');
    return h1.textContent;
  };
  const opts = ['', 'Wind energy', 'Solar energy'];
  assert.equal(run('Wind energy', opts), 'Search live roles in Wind energy');
  assert.equal(run('wind energy', opts), 'Search live roles in Wind energy', 'the list\'s spelling, not the query\'s');
  assert.equal(run('', opts), 'Search live roles');
  assert.equal(run('<img src=x onerror=alert(1)>', opts), 'Search live roles');
  assert.equal(run('Solar energy', opts, 'Search live roles in Wind energy'), 'Search live roles in Solar energy');
});

test('board logos: multiply on the light header, a white plate in the dark theme, no fixed box', () => {
  assert.match(CSS, /\.hdr \.logo__board\{[^}]*mix-blend-mode:multiply[^}]*\}/);
  assert.match(CSS, /\[data-theme="dark"\] \.hdr \.logo__board\{[^}]*background:#fff[^}]*mix-blend-mode:normal[^}]*\}/);
  assert.doesNotMatch(CSS, /\.logo__board\{[^}]*aspect-ratio/);
});

test('cookie banner wraps: the text sits above the buttons when they do not fit on one row', () => {
  assert.match(CSS, /\.cookie\{[^}]*display:flex;flex-wrap:wrap;[^}]*\}/);
  assert.match(CSS, /html\[data-cookie-open\] body\{padding-bottom:var\(--cookie-h,56px\)\}/);
});
