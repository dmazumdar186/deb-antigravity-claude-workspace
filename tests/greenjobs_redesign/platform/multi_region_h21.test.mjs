// H21 (Rashieda, request 4, Dec 2026): a job can carry more than one region per site. Built on the existing
// job_facets.regions_json list (no migration). jobs.region stays the FIRST region; old single-region clients keep working.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { adminRequest, makeWorld, validJobBody, workerModule } from './helpers.mjs';

const { consoleHtml, consoleAsset } = await workerModule('routes/console.js');
const { regionChoices, validatePicks, MAX_REGIONS } = await workerModule('facets.js');
const { jobMatches } = await workerModule('listmail/alerts.js');
const IE = regionChoices('ie');
const UK = regionChoices('uk');
const [A, B, C] = IE;
const get = (host, path) => new Request(`https://${host}${path}`, { headers: { 'CF-Connecting-IP': '198.51.100.9' } });
const facets = (w, id) => { const r = w.db.q('SELECT regions_json, loc_class FROM job_facets WHERE job_id = ?1', id)[0]; return { regions: JSON.parse(r.regions_json), loc_class: r.loc_class }; };
const regionOf = (w, id) => w.db.q('SELECT region FROM jobs WHERE id = ?1', id)[0].region;
const adminJob = async (w, id, host) => (await (await w.fetch(await adminRequest('GET', '/api/admin/jobs', { host }))).json()).jobs.find((j) => j.id === id);
const create = async (w, over, o = {}) => w.fetch(await adminRequest('POST', '/api/admin/jobs', { ...o, body: validJobBody({ sites: ['ie'], ...over }) }));
const put = async (w, id, body, o = {}) => w.fetch(await adminRequest('PUT', `/api/admin/jobs/${encodeURIComponent(id)}`, { ...o, body }));

function formMarkup(html) {
  const a = html.indexOf('<form id="job-form"');
  const b = html.indexOf('</form>', a);
  assert.ok(a >= 0 && b > a);
  return html.slice(a + '<form id="job-form"'.length, b);
}

// ---------- minimal DOM shim (as console_form_reset.test.mjs) ----------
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
  scrollIntoView() { this.scrolled = (this.scrolled || 0) + 1; } // F31: Edit/Copy scroll the form into view (a real DOM method)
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

/** Boot console.js in the shim; `fetchImpl(path, opts)` answers the API (every call recorded). */
async function boot(fetchImpl, site = 'ie') {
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



test('validatePicks: list rules (1..10, distinct, known names); legacy single region unchanged', () => {
  const base = { sectors: ['Solar energy'], job_type: 'Permanent' };
  const ok = validatePicks({ ...base, regions: [B, A] }, 'ie');
  assert.deepEqual([ok.value.region, ok.value.regions], [B, [B, A]]);
  const legacy = validatePicks({ ...base, region: A }, 'ie');
  assert.deepEqual([legacy.value.region, legacy.value.regions], [A, [A]]);
  assert.equal(MAX_REGIONS, 10);
  for (const bad of [[], [A, A], [A, 'Atlantis'], [A, 7], 'x', { 0: A }, IE.slice(0, 11), [UK[0]]]) {
    const r = validatePicks({ ...base, regions: bad }, 'ie');
    assert.ok(r.errors && r.errors.includes('regions'), JSON.stringify(bad));
  }
  assert.equal(validatePicks({ ...base, regions: IE.slice(0, 10) }, 'ie').ok, true);
  assert.deepEqual(validatePicks({ ...base, regions: null, region: A }, 'ie').value.regions, [A], 'a null list counts as not sent');
});

test('admin create: multi-region stored as a list, first region in jobs.region; single-region create unchanged', async () => {
  const w = await makeWorld();
  let r = await create(w, { regions: [B, A, C] });
  assert.equal(r.status, 201, await r.clone().text());
  const id = (await r.json()).ids[0];
  assert.deepEqual(facets(w, id).regions, [B, A, C]);
  assert.equal(regionOf(w, id), B);
  assert.deepEqual((await adminJob(w, id)).regions, [B, A, C]);
  assert.equal((await adminJob(w, id)).region, B);
  r = await create(w, { title: 'Legacy single', region_by_site: { ie: A } });
  assert.equal(r.status, 201);
  const id2 = (await r.json()).ids[0];
  assert.deepEqual(facets(w, id2).regions, [A]);
  assert.deepEqual((await adminJob(w, id2)).regions, [A]);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM jobs')[0].n, 2);
});

test('admin create: bad lists are refused with 400 and nothing is stored', async () => {
  const w = await makeWorld();
  for (const regions of [[], [A, A], [A, 'Atlantis'], 'Dublin', IE.slice(0, 11), [A, "x'); DROP TABLE jobs;--"]]) {
    const r = await create(w, { regions });
    assert.equal(r.status, 400, JSON.stringify(regions));
    assert.deepEqual((await r.json()).fields, ['regions']);
  }
  for (const regions_by_site of [{ uk: [UK[0]] }, [A], 'x', { ie: [A, 'Atlantis'] }, { ie: [] }]) {
    const r = await create(w, { regions_by_site });
    assert.equal(r.status, 400, JSON.stringify(regions_by_site));
    assert.deepEqual((await r.json()).fields, ['regions_by_site']);
  }
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM jobs')[0].n, 0);
  const noAuth = await create(w, { regions: [A, B] }, { token: null });
  assert.ok([401, 403].includes(noAuth.status));
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM jobs')[0].n, 0);
});

test('admin edit: remove one region keeps the rest; old clients keep or replace the list', async () => {
  const w = await makeWorld();
  const id = (await (await create(w, { regions: [A, B, C] })).json()).ids[0];
  const ver = async () => (await adminJob(w, id)).version;
  let r = await put(w, id, { regions: [A, C], version: await ver() });
  assert.equal(r.status, 200, await r.clone().text());
  assert.deepEqual(facets(w, id).regions, [A, C]);
  // old client: sends no region at all
  r = await put(w, id, { title: 'Solar PV Project Manager (edited)', version: await ver() });
  assert.equal(r.status, 200, await r.clone().text());
  assert.deepEqual(facets(w, id).regions, [A, C], 'an edit without region fields keeps the list');
  // old client: echoes the unchanged scalar region
  r = await put(w, id, { region: A, version: await ver() });
  assert.equal(r.status, 200, await r.clone().text());
  assert.deepEqual(facets(w, id).regions, [A, C], 'an unchanged scalar region keeps the list');
  // old client: changes the scalar region -> the list is replaced
  r = await put(w, id, { region: B, version: await ver() });
  assert.equal(r.status, 200, await r.clone().text());
  assert.deepEqual(facets(w, id).regions, [B]);
  assert.equal(regionOf(w, id), B);
  r = await put(w, id, { regions: [], version: await ver() });
  assert.equal(r.status, 400);
  assert.deepEqual(facets(w, id).regions, [B]);
});

test('two sites: each site keeps its own list; editing one never changes the twin', async () => {
  const w = await makeWorld();
  const r = await create(w, { sites: ['ie', 'uk'], regions_by_site: { ie: [A, B], uk: [UK[0], UK[1]] } });
  assert.equal(r.status, 201, await r.clone().text());
  const [ieId, ukId] = (await r.json()).ids;
  assert.deepEqual(facets(w, ieId).regions, [A, B]);
  assert.deepEqual(facets(w, ukId).regions, [UK[0], UK[1]]);
  const e = await put(w, ieId, { regions: [B], title: 'Shared title edit', version: (await adminJob(w, ieId)).version });
  assert.equal(e.status, 200, await e.clone().text());
  assert.deepEqual(facets(w, ieId).regions, [B]);
  assert.deepEqual(facets(w, ukId).regions, [UK[0], UK[1]], 'the twin keeps its own regions');
  assert.equal(regionOf(w, ukId), UK[0]);
});

test('public: the job is found once under each region; the page lists the regions; single-region page has no Regions row', async () => {
  const w = await makeWorld();
  const id = (await (await create(w, { title: 'Multi Region Ecologist', regions: [A, B] })).json()).ids[0];
  const id1 = (await (await create(w, { title: 'One Region Planner', regions: [C] })).json()).ids[0];
  // the page also embeds every live job as data for the client filter; count the server-rendered rows only
  const count = (html, t) => html.replace(/<script[\s\S]*?<\/script>/g, '').split(t).length - 1;
  for (const reg of [A, B]) {
    const html = await (await w.fetch(get('greenjobs.ie', `/ie/jobs/?region=${encodeURIComponent(reg)}`))).text();
    const all = await (await w.fetch(get('greenjobs.ie', '/ie/jobs/'))).text();
    assert.ok(count(html, 'Multi Region Ecologist') > 0, `found under ${reg}`);
    assert.equal(count(html, 'Multi Region Ecologist'), count(all, 'Multi Region Ecologist'), 'no duplicate rows');
    assert.equal(count(html, 'One Region Planner'), 0);
  }
  const other = await (await w.fetch(get('greenjobs.ie', `/ie/jobs/?region=${encodeURIComponent(C)}`))).text();
  assert.equal(count(other, 'Multi Region Ecologist'), 0);
  const page = await (await w.fetch(get('greenjobs.ie', `/ie/jobs/gj-${id.split(':')[2]}/`))).text();
  assert.ok(page.includes(`${A}, ${B}`), 'job page shows both regions');
  const single = await (await w.fetch(get('greenjobs.ie', `/ie/jobs/gj-${id1.split(':')[2]}/`))).text();
  assert.ok(!/>Regions</.test(single));
  assert.ok(/>Regions</.test(page));
});

test('alerts: a subscriber to the second region is matched; a malformed list falls back to the raw region', () => {
  const job = { title: 't', summary: '', description: '', employer: '', location: 'Head office', region: A, f_regions: JSON.stringify([A, B]) };
  assert.equal(jobMatches(job, { region: B.toLowerCase() }), true);
  assert.equal(jobMatches(job, { region: A }), true);
  assert.equal(jobMatches(job, { region: C }), false);
  assert.equal(jobMatches({ ...job, f_regions: '{oops' }, { region: A }), true);
  assert.equal(jobMatches({ ...job, f_regions: '{oops' }, { region: B }), false);
  assert.equal(jobMatches({ ...job, f_regions: undefined }, { region: A }), true);
});

test('employer API: multi-region create and edit; another company cannot change it', async () => {
  const w = await makeWorld({ EMPLOYER_POSTING_ENABLED: '1' });
  const TS = '2026-11-01T09:00:00Z';
  for (const [eid, name, mail] of [['ie:strat:emp-a', 'Alpha Recruit', 'a@alpha.example'], ['ie:strat:emp-b', 'Beta Recruit', 'b@beta.example']]) {
    w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?2,'ie','strategies',?2,?3,lower(?3),?1,?1)`).run(TS, eid, name);
    w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?2,?3,'active',NULL,'import',?1,?1)`).run(TS, mail, eid);
  }
  const as = (mail, o = {}) => ({ ...o, claims: { email: mail } });
  let r = await w.fetch(await adminRequest('POST', '/api/employer/jobs', as('a@alpha.example', { body: validJobBody({ employer: 'Alpha Recruit', sites: ['ie'], regions_by_site: { ie: [A, B] } }) })));
  assert.equal(r.status, 201, await r.clone().text());
  const id = (await r.json()).id;
  assert.deepEqual(facets(w, id).regions, [A, B]);
  const listed = async (mail) => (await (await w.fetch(await adminRequest('GET', '/api/employer/jobs', as(mail)))).json()).jobs.find((j) => j.id === id);
  assert.deepEqual((await listed('a@alpha.example')).regions, [A, B]);
  assert.equal(await listed('b@beta.example'), undefined, 'another company never sees the job');
  r = await w.fetch(await adminRequest('PUT', `/api/employer/jobs/${encodeURIComponent(id)}`, as('b@beta.example', { body: { regions: [C], version: 1 } })));
  assert.ok([403, 404].includes(r.status), `other company edit refused (${r.status})`);
  assert.deepEqual(facets(w, id).regions, [A, B]);
  r = await w.fetch(await adminRequest('POST', '/api/employer/jobs', as('a@alpha.example', { body: validJobBody({ employer: 'Alpha Recruit', sites: ['ie'], regions_by_site: { uk: [UK[0]] } }) })));
  assert.equal(r.status, 400);
  r = await w.fetch(await adminRequest('PUT', `/api/employer/jobs/${encodeURIComponent(id)}`, as('a@alpha.example', { body: { title: 'Solar PV Project Manager (edited)', version: (await listed('a@alpha.example')).version } })));
  assert.equal(r.status, 200, await r.clone().text());
  assert.deepEqual(facets(w, id).regions, [A, B], 'an old-client employer edit keeps the list');
});

const JOB = {
  id: 'ie:gj:22222222-2222-4222-8222-222222222222', title: 'Wind Turbine Technician', employer: 'Gale Power', location: 'Galway', region: A, regions: [A, B, C],
  status: 'live', closing: '2026-12-20', version: 4, sectors: ['Wind energy'], job_type: 'Permanent', workplace: 'office',
  description: 'Maintain onshore wind turbines across the west of Ireland.', summary: 'Onshore wind O&M.', sal_text: 'EUR 48,000',
  sal_min: 45000, sal_max: 52000, period: '', apply_mode: 'link', apply_email: '', apply_url: 'https://ats.example/apply/9', featured: false, url: '/ie/jobs/gj-2/', sites: ['ie'],
};
const api = (jobs) => async (path, o) => ({ status: o.method === 'GET' ? 200 : o.method === 'PUT' ? 200 : 201, json: async () => (o.method === 'GET' ? { jobs } : { id: 'ie:gj:new', ids: ['ie:gj:new'], urls: ['/ie/jobs/new/'], version: 5 }) });
const boxes = (form, s) => form.querySelectorAll(`[data-more-region="${s}"]`);
const ticked = (form, s) => boxes(form, s).filter((b) => b.checked).map((b) => b.value);

test('console: Edit ticks the extra regions; unticking one and saving sends the shorter list', async () => {
  const { form, calls, rowButton } = await boot(api([JOB]));
  assert.equal(boxes(form, 'ie').length, IE.length);
  assert.ok(boxes(form, 'ie').every((b) => !b.name), 'extra-region boxes are not form fields');
  rowButton(JOB.title, 'Edit').click();
  assert.equal(form.elements.region_ie.value, A);
  assert.deepEqual(ticked(form, 'ie'), [B, C]);
  boxes(form, 'ie').find((b) => b.value === B).checked = false;
  const n = calls.length;
  await form.fire('submit');
  await settle();
  const w = calls.slice(n).filter((c) => c.method !== 'GET');
  assert.equal(w.length, 1);
  assert.equal(w[0].method, 'PUT');
  assert.deepEqual(w[0].body.regions, [A, C]);
});

test('console: a new job with extra regions posts regions_by_site; without extras the request has no new key', async () => {
  const { form, calls } = await boot(api([]));
  const f = form.elements;
  const fillNew = () => { f.title.value = 'New Role'; f.employer.value = 'Gale Power'; f.location.value = 'Cork'; f.description.value = 'A long enough description of the role.'; f.sector1.value = 'Wind energy'; f.closing.value = '2026-12-20'; f.region_ie.value = A; };
  fillNew();
  let n = calls.length;
  await form.fire('submit');
  await settle();
  let w = calls.slice(n).filter((c) => c.method !== 'GET');
  assert.equal(w.length, 1, 'plain create is sent');
  assert.ok(!('regions_by_site' in w[0].body) && !('regions' in w[0].body), 'single-region create request is unchanged');
  fillNew();
  for (const b of boxes(form, 'ie')) b.checked = b.value === B || b.value === A; // ticking the first region again is ignored
  n = calls.length;
  await form.fire('submit');
  await settle();
  w = calls.slice(n).filter((c) => c.method !== 'GET');
  assert.equal(w.length, 1);
  assert.deepEqual(w[0].body.regions_by_site, { ie: [A, B] });
  // more than 10 in total is stopped in the form
  fillNew();
  for (const b of boxes(form, 'ie').slice(0, 12)) b.checked = true;
  n = calls.length;
  await form.fire('submit');
  await settle();
  assert.equal(calls.slice(n).filter((c) => c.method !== 'GET').length, 0);
});
