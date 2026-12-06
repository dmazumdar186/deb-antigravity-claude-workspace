// B5.4.1 hotfix (3 Dec 2026, production verification of B5.4), proven against the real Worker on SQLite-backed D1:
//   S1 (client staff): the admin Jobs list has a Company filter (typeahead over employer names; server-side ?employer=,
//      bound, combined with ?q= and ?status=), so Diana (admin staff, no company account) can open Gaia Talent's jobs.
//      Labels "Search job titles", "Status" (All, Live, Draft, Closed) and "Close selected" are unchanged.
//   S2: the console loads ONE server page (50) per request with Previous / Next and opens on Status = Live; it no
//      longer walks up to 50 pages of 200 (which spent RATE_ADMIN_PER_MIN and made her next search rate_limited);
//      Close selected acts only on ticked rows of the page shown.
//   S3: at 390px the jobs table becomes cards (every cell labelled), so Views / Applications stay visible.
// The build-side S1 (live.js comment stripper) is in tests/greenjobs_redesign/test_build.py (test_b541_*).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { adminRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const { consoleHtml, consoleAsset } = await workerModule('routes/console.js');
const jsonOf = async (r) => JSON.parse(await r.text());

async function gaiaWorld(env = {}) {
  const w = await makeWorld(env);
  const gaia = [];
  for (let i = 0; i < 12; i++) {
    gaia.push(seedJob(w, { employer: 'Gaia Talent', title: i % 2 ? `Environmental Consultant ${i}` : `Ecologist ${i}`, status: i % 4 === 0 ? 'closed' : 'live' }));
  }
  seedJob(w, { employer: 'Gaia Talent', title: 'Environmental Consultant draft', status: 'draft' });
  for (let i = 0; i < 120; i++) seedJob(w, { employer: i % 2 ? 'Acme Renewables Ltd' : 'Gale Power', title: `Environmental Consultant other ${i}` });
  return { w, gaia };
}
const adminGet = async (w, path, o = {}) => w.fetch(await adminRequest('GET', path, o));

test('B5.4.1 S1: admin ?employer= filters by company name (case-insensitive substring), combined with q and status', async () => {
  const { w } = await gaiaWorld();
  const r = await adminGet(w, '/api/admin/jobs?employer=gaia%20TALENT&status=live&q=consultant');
  assert.equal(r.status, 200);
  const j = await r.json();
  assert.equal(j.total, 6, 'Gaia live consultant roles only');
  assert.equal(j.jobs.length, 6);
  assert.ok(j.jobs.every((x) => x.employer === 'Gaia Talent' && x.status === 'live' && /consultant/i.test(x.title)));
  const allGaia = await (await adminGet(w, '/api/admin/jobs?employer=Gaia&status=')).json();
  assert.equal(allGaia.total, 13, 'every status when Status = All');
  const none = await (await adminGet(w, "/api/admin/jobs?employer=%25'%20OR%201%3D1--")).json();
  assert.equal(none.total, 0, 'wildcards and quotes are literal (bound)');
  assert.equal((await adminGet(w, `/api/admin/jobs?employer=${'g'.repeat(101)}`)).status, 400);
  assert.equal((await adminGet(w, '/api/admin/jobs?employer=%07x')).status, 400, 'control characters refused');
});

test('B5.4.1 S1: the Company typeahead suggests employer names with jobs on this site', async () => {
  const { w } = await gaiaWorld();
  const j = await jsonOf(await adminGet(w, '/api/admin/employers?q=gaia'));
  assert.deepEqual(j.employers.map((e) => e.name), ['Gaia Talent']);
  assert.equal(j.employers[0].jobs, 13);
  assert.deepEqual((await jsonOf(await adminGet(w, '/api/admin/employers?q='))).employers, []);
  assert.equal((await adminGet(w, `/api/admin/employers?q=${'x'.repeat(101)}`)).status, 400);
  assert.equal((await adminGet(w, '/api/admin/employers?q=gaia', { token: null })).status, 401, 'staff only (Access JWT)');
});

test('B5.4.1 S2: the admin list is one server page (default 50) with next_offset and the match total', async () => {
  const { w } = await gaiaWorld();
  const p1 = await jsonOf(await adminGet(w, '/api/admin/jobs?status=live'));
  assert.equal(p1.jobs.length, 50);
  assert.equal(p1.next_offset, 50);
  assert.equal(p1.total, 129, '120 others + 9 Gaia live');
  const p3 = await jsonOf(await adminGet(w, '/api/admin/jobs?status=live&offset=100'));
  assert.equal(p3.jobs.length, 29);
  assert.equal(p3.next_offset, null);
  const ids = new Set([...p1.jobs, ...p3.jobs].map((x) => x.id));
  assert.equal(ids.size, 79, 'pages do not overlap');
});

test('B5.4.1 S2: 3 page assets + 20 searches + 20 typeahead lookups stay inside RATE_ADMIN_PER_MIN=60', async () => {
  const { w } = await gaiaWorld();
  const codes = [];
  for (const p of ['/admin/', '/admin/console.js', '/admin/console.css']) codes.push((await adminGet(w, p)).status);
  for (let i = 0; i < 20; i++) {
    codes.push((await adminGet(w, `/api/admin/jobs?limit=50&offset=0&q=consultant${i % 3 ? '' : ' ' + i}&status=live&employer=gaia`)).status);
    codes.push((await adminGet(w, `/api/admin/employers?q=gai${'a'.repeat(i % 3)}`)).status);
  }
  assert.ok(codes.every((c) => c === 200), `no rate_limited: ${codes.filter((c) => c !== 200)}`);
});

test('B5.4.1 S1/S2: console page keeps the labels, adds Company, opens on Live; employer page keeps All and has no Company box', async () => {
  const html = await consoleHtml('ie', 'accounts@gaiatalent.com').text();
  assert.match(html, /<label id="company-box">Company <input id="company-filter" type="search" maxlength="100" list="company-names"/);
  assert.match(html, /<label>Search job titles <input id="search"/);
  assert.match(html, /<label>Status <select id="status-filter"><option value="">All<\/option><option value="live" selected>Live<\/option><option value="draft">Draft<\/option><option value="closed">Closed<\/option><\/select><\/label>/);
  assert.match(html, /<button type="button" id="bulk-close">Close selected<\/button>/);
  assert.match(html, /id="prev-page">Previous<\/button>.*id="next-page">Next<\/button>/);
  const w = await makeWorld({ EMPLOYER_POSTING_ENABLED: '1' });
  const TS = '2026-11-01T09:00:00Z';
  w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES ('ie:strat:emp-g','ie','strategies','emp-g','Gaia Talent','gaia talent',?1,?1)`).run(TS);
  w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES ('hr@gaia.example','ie:strat:emp-g','active',NULL,'import',?1,?1)`).run(TS);
  const emp = await (await adminGet(w, '/employer/', { claims: { email: 'hr@gaia.example' } })).text();
  assert.ok(!emp.includes('company-filter') && !emp.includes('company-box'), 'employer page: own jobs only, no Company box');
  assert.match(emp, /<option value="">All<\/option><option value="live">Live<\/option>/, 'employer default stays All');
  assert.match(emp, /<th>Views<\/th><th>Applications<\/th>/);
  const ejs = await (await adminGet(w, '/employer/console.js', { claims: { email: 'hr@gaia.example' } })).text();
  assert.ok(!ejs.includes('/api/admin/'), 'employer script never calls an admin path');
  const own = await jsonOf(await adminGet(w, '/api/employer/jobs?limit=50', { claims: { email: 'hr@gaia.example' } }));
  assert.equal(own.limit, 50, 'employer list honours the page size');
});

test('B5.4.1 S3: the console CSS turns the jobs table into labelled cards under 640px (390px: no sideways scroll)', async () => {
  const css = await consoleAsset('console.css').text();
  const m = /@media \(max-width:640px\)\{([\s\S]*)\}$/.exec(css);
  assert.ok(m, 'phone media query present');
  assert.match(m[1], /table\.jobs,table\.jobs tbody,table\.jobs tr,table\.jobs td\{display:block/);
  assert.match(m[1], /table\.jobs thead\{position:absolute/);
  assert.match(m[1], /content:attr\(data-label\)/);
  assert.match(css, /td\{overflow-wrap:anywhere\}|header,td\{overflow-wrap:anywhere\}/);
});

// ---------- console.js in a small DOM shim: request shape, paging, typeahead, visible-only Close selected ----------
class El {
  constructor(tag, attrs = {}) {
    this.tagName = tag.toUpperCase(); this.attrs = { ...attrs }; this.children = []; this.listeners = {}; this.hidden = 'hidden' in attrs;
    this.type = attrs.type || (tag === 'select' ? 'select-one' : tag === 'button' ? 'submit' : 'text');
    this.name = attrs.name || ''; this.id = attrs.id || ''; this.textContent = ''; this.className = attrs.class || '';
    this.value = attrs.value || ''; this.defaultValue = this.value; this.checked = 'checked' in attrs; this.defaultChecked = this.checked;
    this.options = []; this.required = false; this.disabled = 'disabled' in attrs;
  }
  getAttribute(k) { return this.attrs[k] ?? null; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  addEventListener(t, fn) { (this.listeners[t] ||= []).push(fn); }
  async fire(t, ev = {}) { for (const fn of this.listeners[t] || []) await fn({ preventDefault() {}, ...ev }); }
  click() { for (const fn of this.listeners.click || []) fn({ preventDefault() {} }); }
  append(...xs) { for (const x of xs) if (typeof x !== 'string') this.children.push(x); }
  replaceChildren(...xs) { this.children = []; this.append(...xs); }
  querySelector() { return null; }
  querySelectorAll() { return []; }
}

function buildDom(html) {
  const byId = {};
  const form = new El('form', { id: 'job-form' });
  const controls = [];
  const heads = [];
  let select = null;
  let inForm = false;
  let inHead = false;
  for (const t of html.matchAll(/<(\/?)([a-z]+)([^>]*)>([^<]*)/g)) {
    const [, close, tag, rawAttrs, text] = t;
    if (close) { if (tag === 'select') select = null; if (tag === 'form') inForm = false; if (tag === 'thead') inHead = false; continue; }
    const attrs = Object.fromEntries([...rawAttrs.matchAll(/([a-z-]+)(?:="([^"]*)")?/g)].map((a) => [a[1], a[2] ?? '']));
    if (tag === 'form') { inForm = true; continue; }
    if (tag === 'thead') { inHead = true; continue; }
    if (tag === 'th' && inHead) { heads.push({ textContent: text }); continue; }
    if (tag === 'option' && select) { select.options.push(attrs.value ?? ''); if (select.options.length === 1 || 'selected' in attrs) select.value = attrs.value ?? ''; continue; }
    const e = new El(tag, attrs);
    if (tag === 'select') select = e;
    if (inForm && ['input', 'select', 'textarea', 'button', 'fieldset'].includes(tag)) controls.push(e);
    if (attrs.id) byId[attrs.id] = e;
  }
  form.elements = controls;
  for (const e of controls) for (const k of [e.name, e.id]) if (k) { form.elements[k] = e; form[k] = e; }
  form.querySelectorAll = () => [];
  form.querySelector = () => ({ hidden: false });
  byId['job-form'] = form;
  return { form, byId, heads };
}

const settle = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const jobRow = (i, o = {}) => ({ id: `ie:strat:${9000 + i}`, title: `Role ${i}`, employer: 'Gaia Talent', status: 'live', closing: '2026-12-31', version: 1, url: `/ie/jobs/${i}/`, ...o });

async function boot(answer) {
  const { form, byId, heads } = buildDom(await consoleHtml('ie', 'accounts@gaiatalent.com').text());
  const calls = [];
  const ctx = {
    document: {
      getElementById: (id) => byId[id] || null, createElement: (t) => new El(t), body: { getAttribute: (k) => (k === 'data-site' ? 'ie' : '') },
      querySelectorAll: (sel) => (sel === 'table.jobs thead th' ? heads : []),
    },
    window: { confirm: () => true, prompt: () => null }, crypto: { randomUUID: () => globalThis.crypto.randomUUID() }, HTMLFormElement: { prototype: { reset() {} } },
    setTimeout, clearTimeout,
    fetch: async (path, o) => {
      calls.push({ path, method: o.method });
      const { status = 200, body } = answer(path, o);
      return { status, json: async () => body };
    },
  };
  vm.runInNewContext(await consoleAsset('console.js').text(), ctx);
  await settle();
  return { form, byId, calls };
}

function pagedApi(total) {
  return (path, o) => {
    if (o.method !== 'GET') return { body: { ok: true } };
    const u = new URL(path, 'https://x');
    if (u.pathname === '/api/admin/employers') return { body: { employers: [{ name: 'Gaia Talent', jobs: total }] } };
    const off = Number(u.searchParams.get('offset')); const lim = Number(u.searchParams.get('limit'));
    const jobs = []; for (let i = off; i < Math.min(total, off + lim); i++) jobs.push(jobRow(i));
    return { body: { jobs, next_offset: off + lim < total ? off + lim : null, total } };
  };
}

test('B5.4.1 S2: the console opens with ONE request (limit 50, Status Live) and pages with Next / Previous', async () => {
  const { byId, calls } = await boot(pagedApi(120));
  const gets = calls.filter((c) => c.path.startsWith('/api/admin/jobs'));
  assert.equal(gets.length, 1, `one request on open, not every page (${gets.length})`);
  assert.equal(gets[0].path, '/api/admin/jobs?limit=50&offset=0&q=&status=live&employer=');
  assert.equal(byId.jobs.children.length, 50);
  assert.equal(byId['page-info'].textContent, 'Showing 1-50 of 120');
  assert.equal(byId['prev-page'].disabled, true);
  byId['next-page'].click(); await settle();
  assert.match(calls.at(-1).path, /offset=50&/);
  assert.equal(byId['page-info'].textContent, 'Showing 51-100 of 120');
  byId['next-page'].click(); await settle();
  assert.equal(byId.jobs.children.length, 20);
  assert.equal(byId['next-page'].disabled, true);
  byId['prev-page'].click(); await settle();
  assert.match(calls.at(-1).path, /offset=50&/);
  assert.equal(calls.filter((c) => c.path.startsWith('/api/admin/jobs')).length, 4, 'one request per page view');
  // every cell is labelled from the header (the 390px card layout shows "Status: live" etc.)
  const tds = byId.jobs.children[0].children;
  assert.deepEqual(tds.map((td) => td.getAttribute('data-label')), ['Title', 'Employer', 'Status', 'Closing', '']);
});

test('B5.4.1 S1: typing a company filters server-side (back to page 1) and fills the typeahead from /api/admin/employers', async () => {
  const { byId, calls } = await boot(pagedApi(120));
  byId['next-page'].click(); await settle();
  byId['company-filter'].value = 'Gaia Tal';
  await byId['company-filter'].fire('input');
  await settle(450);
  const jobsCall = calls.filter((c) => c.path.startsWith('/api/admin/jobs')).at(-1);
  assert.equal(jobsCall.path, '/api/admin/jobs?limit=50&offset=0&q=&status=live&employer=Gaia%20Tal');
  assert.ok(calls.some((c) => c.path === '/api/admin/employers?q=Gaia%20Tal'));
  assert.deepEqual(byId['company-names'].children.map((o) => o.value), ['Gaia Talent']);
  byId.search.value = 'consultant';
  await byId.search.fire('input'); await settle(450);
  assert.equal(calls.filter((c) => c.path.startsWith('/api/admin/jobs')).at(-1).path, '/api/admin/jobs?limit=50&offset=0&q=consultant&status=live&employer=Gaia%20Tal');
});

test('B5.4.1 S2: Close selected closes only ticked rows on the page shown', async () => {
  const { byId, calls } = await boot(pagedApi(120));
  const pick = (row) => byId.jobs.children[row].children[4].children.find((x) => x.className === 'pick');
  const cb = pick(3); cb.checked = true; await cb.fire('change');
  byId['next-page'].click(); await settle();
  const before = calls.length;
  byId['bulk-close'].click(); await settle();
  assert.equal(calls.slice(before).filter((c) => c.method === 'POST').length, 0, 'a tick on another page never closes anything');
  const cb2 = pick(1); cb2.checked = true; await cb2.fire('change');
  const from = calls.length;
  byId['bulk-close'].click(); await settle();
  const posts = calls.slice(from).filter((c) => c.method === 'POST').map((c) => c.path);
  assert.deepEqual(posts, ['/api/admin/jobs/ie%3Astrat%3A9051/close']);
});
