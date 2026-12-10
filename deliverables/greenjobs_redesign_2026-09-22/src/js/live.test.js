'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const L = require('./live.js');
const D = require('./dashboard.js');

const STATS = {
  site: 'ie',
  salary: { n_jobs: 12, n_disc: 9, disc_pct: 75, median: '€48k', bands: [] },
  sectors: [{ name: 'Wind energy', n: 1, stat: 'no disclosed salaries yet' }, { name: 'Water & flood', n: 4, stat: 'median disclosed €52k' }],
};

test('liveValues maps /api/stats onto the [data-live] keys; a bad payload maps to null', () => {
  assert.deepEqual(L.liveValues(STATS), { n_jobs: '12', n_disc: '9', disc_pct: '75', median: '€48k' });
  assert.equal(L.liveValues(null), null);
  assert.equal(L.liveValues({}), null);
});

test('sectorCaption matches build_site.sector_tiles wording', () => {
  assert.equal(L.sectorCaption({ n: 1, stat: 'no disclosed salaries yet' }), 'role · no disclosed salaries yet');
  assert.equal(L.sectorCaption({ n: 4, stat: 'median disclosed €52k' }), 'roles · median disclosed €52k');
});

test('apply replaces values in place (text, data-count, sector tiles) and leaves unknown keys alone', () => {
  const mk = (attrs) => {
    const el = { attrs: { ...attrs }, textContent: 'old', getAttribute: (k) => el.attrs[k], hasAttribute: (k) => k in el.attrs, setAttribute: (k, v) => { el.attrs[k] = v; } };
    return el;
  };
  const a = mk({ 'data-live': 'n_jobs' });
  const b = mk({ 'data-live': 'n_disc', 'data-count': '1' });
  const c = mk({ 'data-live': 'unknown' });
  const textNode = { nodeType: 3, nodeValue: '7' };
  const small = { textContent: 'roles · x' };
  const p = { firstChild: textNode, querySelector: () => small };
  const tile = { getAttribute: () => 'Water & flood', querySelector: () => p };
  const doc = { querySelectorAll: (sel) => (sel === '[data-live]' ? [a, b, c] : [tile]) };
  assert.equal(L.apply(doc, STATS), 3);
  assert.equal(a.textContent, '12');
  assert.equal(b.textContent, '9');
  assert.equal(b.attrs['data-count'], '9');
  assert.equal(c.textContent, 'old');
  assert.equal(textNode.nodeValue, '4');
  assert.equal(small.textContent, 'roles · median disclosed €52k');
  assert.equal(L.apply(doc, null), 0);
});

test('dashboard tileTexts follows render_dashboard order and format; measures null show the dash', () => {
  const k = { live: 8, new7: 3, closing7: 1, sal_pct: 88, days_to_close: null, remote_pct: 25, top_share: 25, agency_pct: 0 };
  assert.deepEqual(D.tileTexts(k), ['8', '3', '1', '88%', 'n/a', '25%', '25%', '0%']);
  assert.equal(D.measureText(null), '—');
  assert.equal(D.measureText(14), '14');
});

test('dashboard fetchStats falls back to null without fetch, for a wrong site, or on timeout', async () => {
  assert.equal(await D.fetchStats('fr', 10), null);
  const saved = global.fetch;
  global.fetch = () => new Promise(() => {});
  try {
    assert.equal(await D.fetchStats('ie', 10), null);
    global.fetch = async () => ({ ok: true, json: async () => ({ site: 'uk', kpis: {} }) });
    assert.equal(await D.fetchStats('ie', 1000), null, 'a payload for the other edition is ignored');
    global.fetch = async () => ({ ok: true, json: async () => ({ site: 'ie', kpis: { live: 1 } }) });
    assert.deepEqual((await D.fetchStats('ie', 1000)).kpis, { live: 1 });
  } finally {
    global.fetch = saved;
  }
});

test('B5: the <title> follows the API count ("88 live" -> "164 live"), nothing else changes', () => {
  assert.equal(L.retitle('GreenJobs IE — 88 live green roles across Ireland', '88', '164'), 'GreenJobs IE — 164 live green roles across Ireland');
  assert.equal(L.retitle('search 188 live roles, 88 live, 88 employers', '88', '5'), 'search 188 live roles, 5 live, 88 employers');
  assert.equal(L.retitle('x 88 live', 'abc', '5'), 'x 88 live');
  const n = { textContent: '88', getAttribute: (k) => (k === 'data-live' ? 'n_jobs' : null), hasAttribute: () => false, setAttribute() {} };
  const meta = { c: 'Jobs: 88 live roles from 9 employers.', getAttribute() { return this.c; }, setAttribute(k, v) { this.c = v; } };
  const doc = {
    title: 'Advertise | 88 live roles',
    querySelector: (q) => (q === '[data-live="n_jobs"]' ? n : null),
    querySelectorAll: (q) => (q.startsWith('meta') ? [meta] : q === '[data-live]' ? [n] : []),
  };
  L.apply(doc, { ...STATS, salary: { ...STATS.salary, n_jobs: 164 } });
  assert.equal(doc.title, 'Advertise | 164 live roles');
  assert.equal(n.textContent, '164');
});

test('rule A (3 Dec): a home row whose closing date has passed is removed; today and later stay', () => {
  const rows = ['2026-12-03', '2026-12-04', '2027-01-10', 'bad'].map((c) => ({ c, getAttribute() { return this.c; }, parentNode: null }));
  const kept = [...rows];
  const parent = { removeChild(el) { kept.splice(kept.indexOf(el), 1); } };
  rows.forEach((r) => { r.parentNode = parent; });
  const doc = { querySelectorAll: (q) => (q === '[data-closing]' ? rows : []) };
  assert.equal(L.dropClosed(doc, '2026-12-04'), 1);
  assert.deepEqual(kept.map((r) => r.c), ['2026-12-04', '2027-01-10', 'bad']);
});

test('P0 9 Dec: a home row whose job is not in /api/stats live_ids is removed; no list or an unjudgeable key drops nothing', () => {
  const mk = (href, id) => ({ id, getAttribute(k) { return k === 'data-id' ? this.id : null; }, querySelector: (q) => (q === 'a[href]' && href !== null ? { getAttribute: () => href } : null), parentNode: null });
  const rows = [mk('jobs/11501460/index.html', '11501460'), mk('/ie/jobs/gj-abc/', 'gj-abc'), mk('jobs/999/', '999'), mk(null, '777'), mk('jobs/some-title/', 'some-title')];
  const kept = [...rows];
  const parent = { removeChild(el) { kept.splice(kept.indexOf(el), 1); } };
  rows.forEach((r) => { r.parentNode = parent; });
  const doc = { querySelectorAll: (q) => (q === '.list--home [data-id]' ? rows.filter((r) => kept.includes(r)) : []) };
  assert.equal(L.dropNotLive(doc, undefined), 0, 'no live_ids (older Worker): nothing dropped');
  assert.equal(L.dropNotLive(doc, 'x'), 0);
  assert.equal(L.dropNotLive(doc, ['11501460', 'gj-abc']), 2, 'closed 999 (by href) and 777 (by data-id) go');
  assert.deepEqual(kept.map((r) => r.id), ['11501460', 'gj-abc', 'some-title']);
  assert.equal(L.dropNotLive(doc, []), 2, 'no live job at all: every judgeable row goes');
  assert.deepEqual(kept.map((r) => r.id), ['some-title']);
});

test('F25: applyHome swaps Latest roles for the live rows and appends the hiring strip once; empty or bad payload keeps the build', () => {
  const mkDoc = () => {
    const list = { innerHTML: '<div data-id="old">x</div>' };
    const wrap = { html: '', insertAdjacentHTML: (pos, h) => { assert.equal(pos, 'beforeend'); wrap.html += h; } };
    const h2 = { parentNode: wrap };
    const doc = {
      list, wrap,
      querySelector: (sel) => (sel === '.list--home' ? list : sel === '[data-live-employers]' ? (wrap.html ? {} : null) : null),
      getElementById: (id) => (id === 'h-clients' ? h2 : null),
    };
    return doc;
  };
  const H = { site: 'ie', latest: { ids: ['gj-new-1'], html: '<div data-id="gj-new-1">new</div>' }, employers: { n: 1, html: '<div class="emp-live" data-live-employers="1">A</div>' } };
  const doc = mkDoc();
  assert.equal(L.applyHome(doc, H), 1);
  assert.equal(doc.list.innerHTML, H.latest.html);
  assert.equal(doc.wrap.html, H.employers.html);
  L.applyHome(doc, H);
  assert.equal(doc.wrap.html, H.employers.html, 'the strip is appended once');
  const keep = mkDoc();
  assert.equal(L.applyHome(keep, { site: 'ie', latest: { ids: [], html: '' }, employers: { n: 0, html: '' } }), 0);
  assert.equal(keep.list.innerHTML, '<div data-id="old">x</div>');
  assert.equal(keep.wrap.html, '');
  assert.equal(L.applyHome(keep, { site: 'ie' }), 0);
});
