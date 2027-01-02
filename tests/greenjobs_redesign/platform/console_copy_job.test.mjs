// B4 (client staff, 3 Dec; the old Strategies admin had it): "copy a previous job and repost it". Each job row (live or
// closed) gets a Copy button that loads the job as a NEW post: no id/version (Save POSTs a create, never a PUT), Status
// Live, closing date EMPTY and required, "Post to" ticks the original's site(s) (a cross-posted twin -> both), heading
// 'New job (copied from "<title>")'. The original is never modified. Harness: console_form_reset.test.mjs's DOM shim.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { adminRequest, makeWorld, validJobBody, workerModule } from './helpers.mjs';

const { consoleHtml, consoleAsset } = await workerModule('routes/console.js');
const { regionChoices } = await workerModule('facets.js');
const IE_REGION = regionChoices('ie')[0];
const UK_REGION = regionChoices('uk')[1] || regionChoices('uk')[0];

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

const TWIN = {
  id: 'ie:gj:22222222-2222-4222-8222-222222222222', title: 'Wind Turbine Technician', employer: 'Gale Power', location: 'Galway', region: IE_REGION,
  status: 'live', closing: '2026-12-20', version: 4, sectors: ['Wind energy', 'Engineering'], job_type: 'Permanent', workplace: 'office',
  description: 'Maintain onshore wind turbines across the west of Ireland.', summary: 'Onshore wind O&M.', sal_text: 'EUR 48,000',
  sal_min: 45000, sal_max: 52000, period: '', apply_mode: 'link', apply_email: '', apply_url: 'https://ats.example/apply/9',
  featured: true, url: '/ie/jobs/gj-2/', sites: ['ie', 'uk'], reference: 'REF-22',
};
const CLOSED = {
  ...TWIN, id: 'ie:strat:777', title: 'Closed Solar Role', status: 'closed', closing: '2026-10-01', version: 9, sites: ['ie'],
  apply_mode: 'email', apply_email: 'jobs@sun.example', apply_url: '', featured: false, sectors: ['Solar energy'],
};

function fakeApi(jobs) {
  return async (path, o) => ({
    status: o.method === 'GET' ? 200 : 201,
    json: async () => (o.method === 'GET' ? { jobs } : { id: 'ie:gj:new', ids: ['ie:gj:new'], urls: ['/ie/jobs/new/'] }),
  });
}
const writes = (calls, from) => calls.slice(from).filter((c) => c.method !== 'GET');

test('Copy fills the job content as a NEW job: no id/version, Live, closing empty+required, both sites for a twin', async () => {
  const { form, byId, rowButton, msg } = await boot(fakeApi([TWIN, CLOSED]));
  rowButton(TWIN.title, 'Copy').click();
  const f = form.elements;
  assert.equal(f.job_id.value, '', 'no id: Save can never edit the original');
  assert.equal(f.version.value, '');
  for (const k of ['title', 'employer', 'location', 'description', 'summary', 'sal_text', 'job_type', 'workplace', 'apply_mode', 'apply_url', 'reference']) assert.equal(f[k].value, String(TWIN[k]), k);
  assert.equal(f.sal_min.value, '45000');
  assert.equal(f.sal_max.value, '52000');
  assert.deepEqual([f.sector1.value, f.sector2.value, f.sector3.value], ['Wind energy', 'Engineering', '']);
  assert.equal(f.region_ie.value, IE_REGION);
  assert.equal(f.status.value, 'live');
  assert.equal(f.closing.value, '', 'closing date is never copied');
  assert.equal(f.closing.required, true);
  assert.equal(f.featured.checked, true);
  assert.equal(f.site_ie.checked, true);
  assert.equal(f.site_uk.checked, true, 'a cross-posted twin re-ticks both boards');
  assert.equal(byId.sites.hidden, false, 'Post to stays visible (it is a new job)');
  assert.equal(byId['form-title'].textContent, 'New job (copied from "Wind Turbine Technician")');
  assert.match(msg(), /closing date/);
});

test('Save without a closing date: validation error, nothing created; with one: a POST create with the right sites', async () => {
  const { form, calls, rowButton, msg } = await boot(fakeApi([TWIN]));
  rowButton(TWIN.title, 'Copy').click();
  let from = calls.length;
  await form.fire('submit');
  assert.deepEqual(writes(calls, from), [], 'no write without a closing date');
  assert.match(msg(), /^Not saved: a copied job needs a new closing date\.$/);
  form.elements.region_uk.value = UK_REGION;
  form.elements.closing.value = '2026-12-31';
  from = calls.length;
  await form.fire('submit');
  const w = writes(calls, from);
  assert.equal(w.length, 1);
  const [post] = w;
  assert.equal(post.method, 'POST', 'a create, never a PUT');
  assert.equal(post.path, '/api/admin/jobs');
  assert.deepEqual(post.body.sites, ['ie', 'uk']);
  assert.deepEqual(post.body.region_by_site, { ie: IE_REGION, uk: UK_REGION });
  assert.equal(post.body.closing, '2026-12-31');
  assert.equal(post.body.status, 'live');
  assert.equal(post.body.title, TWIN.title);
  assert.deepEqual(post.body.sectors, ['Wind energy', 'Engineering']);
  assert.equal(post.body.featured, true);
  assert.ok(!('version' in post.body) && !('id' in post.body) && !('job_id' in post.body));
  assert.equal(form.elements.closing.required, false, 'after Save the form is a plain new job again');
});

test('a closed job can be copied (Live, one site, email apply); Copy -> New job / Edit clears the copy state', async () => {
  const { form, byId, calls, rowButton } = await boot(fakeApi([TWIN, CLOSED]));
  assert.ok(rowButton(CLOSED.title, 'Reopen'), 'closed rows keep Reopen next to Copy');
  rowButton(CLOSED.title, 'Copy').click();
  const f = form.elements;
  assert.equal(f.status.value, 'live');
  assert.equal(f.job_id.value, '');
  assert.equal(f.closing.value, '');
  assert.equal(f.apply_email.value, 'jobs@sun.example');
  assert.deepEqual([f.site_ie.checked, f.site_uk.checked], [true, false]);
  assert.equal(f.featured.checked, false);
  assert.equal(byId['form-title'].textContent, 'New job (copied from "Closed Solar Role")');
  // Cancel = "New job": the form is empty again (the B3 reset fix still holds), closing no longer forced
  byId['new-job'].click();
  assert.equal(f.title.value, '');
  assert.equal(f.description.value, '');
  assert.equal(f.job_id.value, '');
  assert.equal(f.closing.required, false);
  assert.equal(byId['form-title'].textContent, 'Post a job');
  // Copy then Edit: a real edit of that job (PUT), no copy rule left behind
  rowButton(TWIN.title, 'Copy').click();
  rowButton(TWIN.title, 'Edit').click();
  assert.equal(f.job_id.value, TWIN.id);
  assert.equal(f.closing.required, false);
  let from = calls.length;
  await form.fire('submit');
  assert.deepEqual(writes(calls, from).map((c) => c.method), ['PUT']);
  // a plain new post (no copy) behaves as before B4
  byId['new-job'].click();
  for (const [k, v] of Object.entries({ title: 'Fresh role', employer: 'X', location: 'Cork', description: 'A long enough description here.' })) f[k].value = v;
  f.sector1.value = 'Solar energy';
  from = calls.length;
  await form.fire('submit');
  assert.deepEqual(writes(calls, from).map((c) => c.method), ['POST']);
});

test('end to end on the Worker: list carries sites; Copy of a closed twin posts new jobs; the originals are untouched', async () => {
  const w = await makeWorld();
  let r = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: { ...validJobBody(), workplace: 'office', sites: ['ie', 'uk'], region_by_site: { ie: IE_REGION, uk: UK_REGION } } }));
  assert.equal(r.status, 201, await r.clone().text());
  const [ieId, ukId] = (await r.json()).ids;
  r = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ title: 'One Site Role', region: IE_REGION, workplace: 'office' }) }));
  assert.equal(r.status, 201, await r.clone().text());
  const oneId = (await r.json()).id;
  r = await w.fetch(await adminRequest('POST', `/api/admin/jobs/${encodeURIComponent(ieId)}/close`));
  assert.equal(r.status, 200);
  const snapshot = () => w.db.q('SELECT id, title, status, version, closing_at, updated_at, description FROM jobs ORDER BY id');
  const facets = () => w.db.q('SELECT * FROM job_facets ORDER BY job_id');
  const before = snapshot();
  const beforeFacets = facets();
  // the API row tells the console which boards the post is on
  const list = await (await w.fetch(await adminRequest('GET', '/api/admin/jobs?limit=200'))).json();
  assert.deepEqual(list.jobs.find((j) => j.id === ieId).sites, ['ie', 'uk']);
  assert.deepEqual(list.jobs.find((j) => j.id === oneId).sites, ['ie']);
  const ukList = await (await w.fetch(await adminRequest('GET', '/api/admin/jobs?limit=200', { host: 'greenjobs.co.uk' }))).json();
  assert.deepEqual(ukList.jobs.find((j) => j.id === ukId).sites, ['ie', 'uk']);

  const realApi = async (path, o) => {
    const res = await w.fetch(await adminRequest(o.method, path, { body: o.body ? JSON.parse(o.body) : undefined, idem: o.headers['Idempotency-Key'] }));
    return { status: res.status, json: () => res.json() };
  };
  const { form, calls, rowButton, msg } = await boot(realApi);
  rowButton(validJobBody().title, 'Copy').click();
  assert.deepEqual([form.elements.site_ie.checked, form.elements.site_uk.checked], [true, true]);
  await form.fire('submit'); // no closing date
  await settle();
  assert.equal(calls.filter((c) => c.method === 'POST').length, 0);
  assert.deepEqual(snapshot(), before, 'nothing created');
  form.elements.closing.value = '2026-12-20';
  await form.fire('submit');
  await settle();
  assert.match(msg(), /^Saved/, msg());
  const after = snapshot();
  assert.deepEqual(after.filter((x) => before.some((b) => b.id === x.id)), before, 'the originals (and the twin) are never modified');
  assert.deepEqual(facets().filter((x) => beforeFacets.some((b) => b.job_id === x.job_id)), beforeFacets);
  const created = after.filter((x) => !before.some((b) => b.id === x.id));
  assert.equal(created.length, 2, 'the copy is cross-posted again');
  assert.deepEqual(created.map((c) => c.id.split(':').slice(0, 2).join(':')).sort(), ['ie:gj', 'uk:gj']);
  for (const c of created) {
    assert.equal(c.status, 'live');
    assert.equal(c.version, 1);
    assert.equal(c.title, validJobBody().title);
    assert.equal(c.closing_at, '2026-12-20T23:59:59Z');
  }
  assert.equal(after.find((x) => x.id === ieId).status, 'closed');
});
