// Gaia Talent (9 Dec 2026), two client defects proven fixed here:
//   F30  a salary typed only in the Salary text box ('55000€ - 90000€') is published: the job page's "Where this role
//        sits" block never says "This employer hasn't published a salary" and never offers a sector range as a stand-in.
//        Numeric-salary jobs keep their chart unchanged; a job with no salary at all keeps the line.
//   F29  the posting form (staff console and the employer page, one shared form) has a Salary currency choice
//        (EUR / GBP), default = the poster's site currency; it is stored on EVERY site row of a cross-post (no
//        conversion), so a EUR job shows EUR on the UK board and a GBP job GBP on the IE board; Edit loads and keeps
//        it; the saved-search salary floor (alerts jobMatches) never compares a foreign-currency figure.
// Harness: the real Worker on SQLite D1 (helpers.mjs) and console_copy_job.test.mjs's DOM shim for console.js.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { adminRequest, makeWorld, validJobBody, workerModule } from './helpers.mjs';

const { salaryStrip } = await workerModule('render/lib.js');
const { consoleHtml, consoleAsset } = await workerModule('routes/console.js');
const { validateJob } = await workerModule('validate.js');
const { jobMatches } = await workerModule('listmail/alerts.js');
const { regionChoices } = await workerModule('facets.js');
const IE_REGION = regionChoices('ie')[0];
const UK_REGION = regionChoices('uk')[0];
const IE = 'greenjobs.ie';
const UK = 'greenjobs.co.uk';
const TEXT_SAL = '55000€ - 90000€';

const get = (host, path) => new Request(`https://${host}${path}`);
const ld = (html) => [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)].map((m) => JSON.parse(m[1]));
const pagePath = (id) => `/${id.split(':')[0]}/jobs/gj-${id.split(':')[2]}/`;
const hostOf = (id) => (id.startsWith('uk:') ? UK : IE);
const sits = (html) => {
  const a = html.indexOf('<section class="sits');
  return a < 0 ? '' : html.slice(a, html.indexOf('</section>', a) + '</section>'.length);
};
const curOf = (w, ids) => ids.map((id) => w.db.q('SELECT currency FROM jobs WHERE id = ?1', id)[0].currency);

// ---------------------------------------------------------------- F30: the render unit

const mk = (i, lo, hi, o = {}) => ({ id: `s${i}`, title: `Role ${i}`, employer: 'Acme', sectors: ['Solar energy'], regions: ['London'], sal_min: lo, sal_max: hi, cur: 'GBP', period: 'year', sal_text: '', ...o });
const OTHERS = [mk(1, 45000, 55000), mk(2, 50000, 60000), mk(3, 65000, 75000)];
const strip = (j, jobs = OTHERS) => salaryStrip(j, [...jobs, j], '£', 'region', new Set(['London']), 'GBP');

test('F30 unit: a text-only salary never gets "hasn\'t published" nor a sector range; the block keeps heading + similar line', () => {
  const s = strip(mk(9, null, null, { sal_text: TEXT_SAL }));
  assert.doesNotMatch(s, /hasn't published/);
  assert.doesNotMatch(s, /roles that do/);
  assert.doesNotMatch(s, /£45k/);
  assert.doesNotMatch(s, /sits__line/);
  assert.match(s, /<h2 id="h-sits">Where this role sits<\/h2>/);
  assert.match(s, /class="sits__sim/, 'never an empty block');
  // "Competitive" or any other wording is the employer's published salary text too
  assert.doesNotMatch(strip(mk(8, null, null, { sal_text: 'Competitive' })), /hasn't published/);
  // figures the chart cannot place (another currency, or out of range) are still a published salary
  assert.doesNotMatch(strip(mk(7, 60000, 70000, { cur: 'USD' })), /hasn't published|sits__line/);
});

test('F30 unit: no salary at all keeps the line; numeric salaries keep the chart, unchanged by salary text', () => {
  assert.match(strip(mk(9, null, null)), /<p class="sits__line">This employer hasn't published a salary\. Solar energy roles that do: £45k–£75k \(3\)\.<\/p>/);
  assert.match(strip(mk(9, null, null, { sal_text: '   ' })), /hasn't published a salary\./, 'whitespace is no salary');
  assert.match(strip(mk(9, null, null), []), /hasn't published a salary, and no other live Solar energy role does either\./);
  const num = mk(6, 52000, 58000);
  assert.match(strip(num), /sits__svg/);
  assert.equal(strip({ ...num, sal_text: '£52-58k' }), strip(num), 'a numeric job renders identically with or without salary text');
});

// ---------------------------------------------------------------- F30: the live job page

test('F30 page: the UK job with salary "55000€ - 90000€" in the text box shows it and no "hasn\'t published" line', async () => {
  const w = await makeWorld();
  for (const [lo, hi] of [[45000, 55000], [50000, 60000], [65000, 75000]]) {
    const r = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { host: UK, body: validJobBody({ title: `Solar Role ${lo}`, sal_text: '', sal_min: lo, sal_max: hi, region: UK_REGION }) }));
    assert.equal(r.status, 201, await r.clone().text());
  }
  let r = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { host: UK, body: validJobBody({ title: 'Solar Text Salary Role', sal_text: TEXT_SAL, region: UK_REGION }) }));
  assert.equal(r.status, 201, await r.clone().text());
  const textId = (await r.json()).id;
  r = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { host: UK, body: validJobBody({ title: 'Solar No Salary Role', sal_text: '', region: UK_REGION }) }));
  const noneId = (await r.json()).id;
  const page = await w.fetch(get(UK, pagePath(textId)));
  assert.equal(page.status, 200);
  const html = await page.text();
  assert.ok(html.includes(TEXT_SAL), 'the Salary fact shows the text as typed');
  assert.doesNotMatch(html, /hasn't published/);
  assert.doesNotMatch(sits(html), /roles that do|£45k/);
  assert.match(sits(html), /Where this role sits/);
  const none = await (await w.fetch(get(UK, pagePath(noneId)))).text();
  assert.match(sits(none), /This employer hasn't published a salary\. Solar energy roles that do: £45k–£75k \(3\)\./, 'control: a job with no salary keeps the line');
  // G73: the sticky salary bar shows the text salary, never "Salary not disclosed"; a job with no salary keeps it
  const sticky = (h) => (h.match(/<span class="job__sticky-sal">([^<]*)<\/span>/) || [])[1];
  assert.ok(sticky(html) && !/not disclosed/i.test(sticky(html)), `sticky shows the salary, got ${sticky(html)}`);
  assert.equal(sticky(none), 'Salary not disclosed', 'control: no salary keeps the sticky wording');
});

// ---------------------------------------------------------------- F29: the form

test('F29 form: Salary currency select, the poster\'s site currency first and selected; the employer page has it too', async () => {
  const ie = await consoleHtml('ie', 'staff@greenjobs.ie').text();
  const uk = await consoleHtml('uk', 'staff@greenjobs.co.uk').text();
  assert.match(ie, /<label>Salary currency <select name="currency"><option value="EUR" selected>EUR \(&euro;\)<\/option><option value="GBP">GBP \(&pound;\)<\/option><\/select><\/label>/);
  assert.match(uk, /<label>Salary currency <select name="currency"><option value="GBP" selected>GBP \(&pound;\)<\/option><option value="EUR">EUR \(&euro;\)<\/option><\/select><\/label>/);
  assert.equal((ie.match(/name="currency"/g) || []).length, 1);
  const w = await makeWorld({ EMPLOYER_POSTING_ENABLED: '1' });
  const TS = '2026-11-01T09:00:00Z';
  w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES ('ie:strat:emp-chm','ie','strategies','emp-chm','CHM Recruit','chm recruit',?1,?1)`).run(TS);
  w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES ('jobs@chm.example','ie:strat:emp-chm','active',NULL,'import',?1,?1)`).run(TS);
  const as = (o = {}) => ({ ...o, claims: { email: 'jobs@chm.example' } });
  let r = await w.fetch(await adminRequest('GET', '/employer/', as()));
  assert.equal(r.status, 200);
  assert.match(await r.text(), /<select name="currency"><option value="EUR" selected>/, 'employer self-posting uses the same form');
  // the employer API stores, lists and keeps the chosen currency (a GBP salary on the IE board)
  r = await w.fetch(await adminRequest('POST', '/api/employer/jobs', as({ body: validJobBody({ employer: 'CHM Recruit', sal_text: '', sal_min: 40000, sal_max: 50000, currency: 'GBP', sites: ['ie'], region_by_site: { ie: IE_REGION } }) })));
  assert.equal(r.status, 201, await r.clone().text());
  const id = (await r.json()).id;
  assert.deepEqual(curOf(w, [id]), ['GBP']);
  const listed = async () => (await (await w.fetch(await adminRequest('GET', '/api/employer/jobs', as()))).json()).jobs.find((j) => j.id === id);
  assert.equal((await listed()).currency, 'GBP', 'Edit loads it');
  r = await w.fetch(await adminRequest('PUT', `/api/employer/jobs/${encodeURIComponent(id)}`, as({ body: { title: 'Solar PV Project Manager (edited)', version: (await listed()).version } })));
  assert.equal(r.status, 200, await r.clone().text());
  assert.deepEqual(curOf(w, [id]), ['GBP'], 'an employer edit keeps it');
});

test('F29 validate: EUR on uk and GBP on ie are kept (no conversion); an unknown currency is refused; none = site default', () => {
  const base = validJobBody({ region: UK_REGION });
  const v = (body, site) => validateJob(body, { site, today: '2026-11-07' });
  assert.equal(v({ ...base, currency: 'EUR' }, 'uk').value.currency, 'EUR');
  assert.equal(v({ ...validJobBody({ region: IE_REGION }), currency: 'GBP' }, 'ie').value.currency, 'GBP');
  assert.ok(v({ ...base, currency: 'USD' }, 'uk').errors.includes('currency'));
  assert.equal(v(base, 'uk').value.currency, 'GBP');
  assert.equal(v(validJobBody({ region: IE_REGION }), 'ie').value.currency, 'EUR');
});

// ---------------------------------------------------------------- F29: cross-post and edit round-trip (API)

async function crossPost(w, host, currency) {
  const r = await w.fetch(await adminRequest('POST', '/api/admin/jobs', {
    host, body: validJobBody({ sal_text: '', sal_min: 55000, sal_max: 90000, currency, sites: ['ie', 'uk'], region_by_site: { ie: IE_REGION, uk: UK_REGION } }),
  }));
  assert.equal(r.status, 201, await r.clone().text());
  return (await r.json()).ids;
}

test('F29 cross-post IE+UK in EUR: both rows EUR; the UK page shows €55k–90k and JobPosting currency EUR', async () => {
  const w = await makeWorld();
  const ids = await crossPost(w, IE, 'EUR');
  assert.deepEqual(curOf(w, ids), ['EUR', 'EUR']);
  const ukId = ids.find((x) => x.startsWith('uk:'));
  const html = await (await w.fetch(get(UK, pagePath(ukId)))).text();
  assert.match(html, /€55k–90k/);
  assert.doesNotMatch(html, /£55k–90k/, 'the euro figures are never relabelled as sterling');
  assert.equal(ld(html).find((x) => x['@type'] === 'JobPosting').baseSalary.currency, 'EUR');
});

test('F29 cross-post from the UK console in GBP: both rows GBP; the IE page shows £55k–90k and JobPosting currency GBP', async () => {
  const w = await makeWorld();
  const ids = await crossPost(w, UK, 'GBP');
  assert.deepEqual(curOf(w, ids), ['GBP', 'GBP']);
  const ieId = ids.find((x) => x.startsWith('ie:'));
  const html = await (await w.fetch(get(IE, pagePath(ieId)))).text();
  assert.match(html, /£55k–90k/);
  assert.doesNotMatch(html, /€55k–90k\b(?! *\()/);
  assert.equal(ld(html).find((x) => x['@type'] === 'JobPosting').baseSalary.currency, 'GBP');
});

test('F29 edit round-trip: the list returns the stored currency; Save with it, or without it, keeps it on both rows; a change reaches both', async () => {
  const w = await makeWorld();
  const ids = await crossPost(w, IE, 'EUR');
  const ukId = ids.find((x) => x.startsWith('uk:'));
  const row = async () => (await (await w.fetch(await adminRequest('GET', '/api/admin/jobs?limit=200', { host: UK }))).json()).jobs.find((j) => j.id === ukId);
  const put = async (body) => {
    const r = await w.fetch(await adminRequest('PUT', `/api/admin/jobs/${encodeURIComponent(ukId)}`, { host: UK, body: { ...body, version: (await row()).version } }));
    assert.equal(r.status, 200, await r.clone().text());
  };
  assert.equal((await row()).currency, 'EUR', 'Edit loads the stored currency');
  await put({ title: 'Solar PV Project Manager II', currency: 'EUR' });
  assert.deepEqual(curOf(w, ids), ['EUR', 'EUR']);
  await put({ title: 'Solar PV Project Manager III' });
  assert.deepEqual(curOf(w, ids), ['EUR', 'EUR'], 'an edit that does not send currency never resets it to the board default');
  await put({ currency: 'GBP' });
  assert.deepEqual(curOf(w, ids), ['GBP', 'GBP'], 'a currency change is a shared field: both boards');
});

// ---------------------------------------------------------------- F29: console.js in the DOM shim

function formMarkup(html) {
  const a = html.indexOf('<form id="job-form"');
  const b = html.indexOf('</form>', a);
  assert.ok(a >= 0 && b > a);
  return html.slice(a + '<form id="job-form"'.length, b);
}
class El {
  constructor(tag, attrs = {}) {
    this.tagName = tag.toUpperCase(); this.attrs = attrs; this.children = []; this.listeners = {}; this.hidden = 'hidden' in attrs;
    this.type = attrs.type || (tag === 'select' ? 'select-one' : tag === 'textarea' ? 'textarea' : tag === 'button' ? 'submit' : 'text');
    this.name = attrs.name || ''; this.id = attrs.id || ''; this.textContent = '';
    this.defaultValue = attrs.value || ''; this.value = this.defaultValue; this.defaultChecked = 'checked' in attrs; this.checked = this.defaultChecked;
    this.options = []; this.required = false; this.disabled = 'disabled' in attrs;
  }
  getAttribute(k) { return this.attrs[k] ?? null; }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener(t, fn) { (this.listeners[t] ||= []).push(fn); }
  async fire(t, ev = {}) { for (const fn of this.listeners[t] || []) await fn({ preventDefault() {}, ...ev }); }
  click() { for (const fn of this.listeners.click || []) fn({ preventDefault() {} }); }
  scrollIntoView() { this.scrolled = (this.scrolled || 0) + 1; } // F31: Edit/Copy scroll the form into view
  append(...xs) { for (const x of xs) if (typeof x !== 'string') this.children.push(x); }
  replaceChildren(...xs) { this.children = []; this.append(...xs); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  querySelectorAll(sel) {
    const out = [];
    const m = /^\[([a-z-]+)(?:="([^"]*)")?\]$/.exec(sel) || [null, null, null];
    const tag = /^[a-z]+$/.test(sel) ? sel.toUpperCase() : null;
    const walk = (e) => { for (const c of e.children) { if ((tag && c.tagName === tag) || (m[1] && c.attrs[m[1]] !== undefined && (m[2] === undefined || c.attrs[m[1]] === m[2]))) out.push(c); walk(c); } };
    walk(this);
    return out;
  }
}
class FakeForm extends El {}
FakeForm.prototype.reset = function reset() {
  for (const e of this.elements) {
    if (e.type === 'checkbox') e.checked = e.defaultChecked;
    else if (e.tagName === 'SELECT') e.value = e.options[0] ?? '';
    else e.value = e.defaultValue;
  }
};
function buildDom(html) {
  const byId = {};
  const form = new FakeForm('form', { id: 'job-form' });
  const controls = [];
  let label = null;
  let select = null;
  for (const t of formMarkup(html).matchAll(/<(\/?)([a-z]+)([^>]*)>/g)) {
    const [, close, tag, rawAttrs] = t;
    if (close) { if (tag === 'label') label = null; if (tag === 'select') select = null; continue; }
    const attrs = Object.fromEntries([...rawAttrs.matchAll(/([a-z-]+)(?:="([^"]*)")?/g)].map((a) => [a[1], a[2] ?? '']));
    if (tag === 'label') { label = new El('label', attrs); form.append(label); continue; }
    if (tag === 'option' && select) { select.options.push(attrs.value ?? ''); if (select.options.length === 1) select.value = select.options[0]; continue; }
    if (!['input', 'select', 'textarea', 'button', 'fieldset', 'p'].includes(tag)) continue;
    const e = new El(tag, attrs);
    if (tag === 'select') select = e;
    (label || form).append(e);
    if (['input', 'select', 'textarea', 'button', 'fieldset'].includes(tag)) controls.push(e);
    if (attrs.id) byId[attrs.id] = e;
  }
  form.elements = controls;
  for (const e of controls) for (const k of [e.name, e.id]) if (k) { form.elements[k] = e; form[k] = e; }
  byId['job-form'] = form;
  for (const id of ['jobs', 'search', 'status-filter', 'employers', 'form-title']) byId[id] = new El(id === 'jobs' ? 'tbody' : 'div', { id });
  return { form, byId };
}
const settle = () => new Promise((r) => setTimeout(r, 30));
async function boot(fetchImpl, site) {
  const { form, byId } = buildDom(await consoleHtml(site, 'staff@greenjobs.ie').text());
  const calls = [];
  const ctx = {
    document: { getElementById: (id) => byId[id] || null, createElement: (t) => new El(t), body: { getAttribute: () => site } },
    window: { confirm: () => true }, crypto: { randomUUID: () => globalThis.crypto.randomUUID() }, HTMLFormElement: FakeForm,
    fetch: async (path, o) => { calls.push({ path, method: o.method, body: o.body && JSON.parse(o.body) }); return fetchImpl(path, o); },
  };
  vm.runInNewContext(await consoleAsset('console.js').text(), ctx);
  await settle();
  const rowButton = (title, label) => {
    const tr = byId.jobs.children.find((r) => r.children[0].textContent === title);
    assert.ok(tr, `row ${title}`);
    const b = tr.children[4].children.find((x) => x.tagName === 'BUTTON' && x.textContent === label);
    assert.ok(b, `${title}: ${label} button`);
    return b;
  };
  return { form, byId, calls, rowButton, msg: () => byId.msg.textContent };
}
const writes = (calls, from) => calls.slice(from).filter((c) => c.method !== 'GET');

test('F29 console end to end (UK staff): new cross-post in EUR -> both rows EUR; Edit loads EUR and PUTs it; Copy keeps it; New job resets to GBP', async () => {
  const w = await makeWorld();
  const realApi = async (path, o) => {
    const res = await w.fetch(await adminRequest(o.method, path, { host: UK, body: o.body ? JSON.parse(o.body) : undefined, idem: o.headers && o.headers['Idempotency-Key'] }));
    return { status: res.status, json: () => res.json() };
  };
  const { form, byId, calls, rowButton, msg } = await boot(realApi, 'uk');
  const f = form.elements;
  assert.equal(f.currency.value, 'GBP', 'a UK poster starts in GBP');
  const title = 'Gaia Cross-posted Euro Role';
  for (const [k, v] of Object.entries({ title, employer: 'Gaia Test Employer', location: 'Dublin', description: 'A long enough description of the role here.', closing: '2026-12-20', sal_min: '55000', sal_max: '90000' })) f[k].value = v;
  f.sector1.value = 'Solar energy';
  f.site_ie.checked = true;
  f.region_ie.value = IE_REGION;
  f.region_uk.value = UK_REGION;
  f.currency.value = 'EUR';
  let from = calls.length;
  await form.fire('submit');
  await settle();
  assert.match(msg(), /^Saved/, msg());
  const [post] = writes(calls, from);
  assert.equal(post.method, 'POST');
  assert.equal(post.body.currency, 'EUR');
  assert.deepEqual(post.body.sites, ['ie', 'uk']);
  const ids = w.db.q('SELECT id FROM jobs WHERE title = ?1 ORDER BY id', title).map((x) => x.id);
  assert.equal(ids.length, 2);
  assert.deepEqual(curOf(w, ids), ['EUR', 'EUR'], 'stored on every site row, no conversion');
  assert.equal(f.currency.value, 'GBP', 'after Save the form is a new UK job again');
  await settle();
  rowButton(title, 'Edit').click();
  assert.equal(f.currency.value, 'EUR', 'Edit loads the stored currency');
  f.summary.value = 'Edited summary.';
  from = calls.length;
  await form.fire('submit');
  await settle();
  assert.match(msg(), /^Saved/, msg());
  const [put] = writes(calls, from);
  assert.equal(put.method, 'PUT');
  assert.equal(put.body.currency, 'EUR');
  assert.deepEqual(curOf(w, ids), ['EUR', 'EUR'], 'an edit keeps it');
  await settle();
  rowButton(title, 'Copy').click();
  assert.equal(f.currency.value, 'EUR', 'Copy keeps the original currency');
  byId['new-job'].click();
  assert.equal(f.currency.value, 'GBP', 'New job: the poster\'s site currency');
});

test('F29 console: a job stored before the choice existed (currency null) loads as its own board\'s currency', async () => {
  const job = (id, extra = {}) => ({
    id, title: `Job ${id}`, employer: 'Gale Power', location: 'Galway', region: id.startsWith('uk:') ? UK_REGION : IE_REGION, status: 'live', closing: '2026-12-20',
    version: 2, sectors: ['Wind energy'], job_type: 'Permanent', workplace: 'office', description: 'Maintain onshore wind turbines in the west.',
    summary: '', sal_text: '', sal_min: 45000, sal_max: 52000, period: '', apply_mode: 'email', apply_email: '', apply_url: '', featured: false,
    url: '/x/', sites: [id.split(':')[0]], currency: null, ...extra,
  });
  const jobs = [job('ie:gj:11111111-1111-4111-8111-111111111111'), job('uk:gj:33333333-3333-4333-8333-333333333333'), job('ie:gj:44444444-4444-4444-8444-444444444444', { currency: 'GBP' })];
  const fakeApi = async (path, o) => ({ status: o.method === 'GET' ? 200 : 201, json: async () => (o.method === 'GET' ? { jobs } : { id: 'ie:gj:new', ids: ['ie:gj:new'], urls: ['/ie/jobs/new/'] }) });
  const { form, calls, rowButton } = await boot(fakeApi, 'ie');
  const f = form.elements;
  assert.equal(f.currency.value, 'EUR');
  rowButton(jobs[0].title, 'Edit').click();
  assert.equal(f.currency.value, 'EUR');
  rowButton(jobs[1].title, 'Edit').click();
  assert.equal(f.currency.value, 'GBP', 'a UK row with no stored currency is GBP, as the server reads it');
  rowButton(jobs[2].title, 'Edit').click();
  assert.equal(f.currency.value, 'GBP', 'a stored GBP on an IE row is kept');
  const from = calls.length;
  await form.fire('submit');
  assert.equal(writes(calls, from)[0].body.currency, 'GBP');
  rowButton(jobs[1].title, 'Copy').click();
  assert.equal(f.currency.value, 'GBP', 'Copy of a null-currency UK row: GBP');
});

// ---------------------------------------------------------------- F29: the salary filter (job alerts)

test('F29 alerts: a saved-search salary floor never compares figures in another board\'s currency', () => {
  const q = { sal_min: 40000 };
  assert.equal(jobMatches({ site: 'uk', currency: 'EUR', sal_min: 25000, sal_max: 30000 }, q), true, 'EUR on the UK board: unknown, not excluded');
  assert.equal(jobMatches({ site: 'ie', currency: 'GBP', sal_min: 25000, sal_max: 30000 }, q), true, 'GBP on the IE board: unknown, not excluded');
  assert.equal(jobMatches({ site: 'uk', currency: 'GBP', sal_min: 25000, sal_max: 30000 }, q), false, 'board currency: compared as before');
  assert.equal(jobMatches({ site: 'ie', currency: 'EUR', sal_max: 30000 }, q), false);
  assert.equal(jobMatches({ site: 'uk', currency: null, sal_max: 30000 }, q), false, 'no stored currency = the board currency');
  assert.equal(jobMatches({ sal_max: 30000 }, q), false, 'the imported shape (no site/currency) behaves as before');
  assert.equal(jobMatches({ sal_max: 50000 }, q), true);
});
