// B3 (operator browser test on e26746cd): "TypeError: form.reset is not a function" on every console Save and on
// "New job". A control inside a <form> whose id or name equals a form method/property shadows it (named-property
// access: form.reset was the <button id="reset">), so after an edit the form kept its id/version and the next
// "post a job" could PUT over the job just edited. Fixed by renaming the controls (id "new-job", hidden "job_id")
// and calling HTMLFormElement.prototype.reset.call(form).
//   1. static: no control inside #job-form is named/id'd like a form member (staff and employer pages)
//   2. behaviour (minimal DOM shim with browser-style named access): Edit -> Save -> the form is empty again

import { test } from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { workerModule } from './helpers.mjs';

const { consoleHtml, consoleAsset } = await workerModule('routes/console.js');
const { consoleCountsJs } = await workerModule('routes/employer.js');
const FORM_MEMBERS = ['reset', 'submit', 'action', 'method', 'elements', 'length', 'id', 'name', 'target', 'requestSubmit', 'checkValidity', 'encoding', 'enctype'];

function formMarkup(html) {
  const a = html.indexOf('<form id="job-form"');
  const b = html.indexOf('</form>', a);
  assert.ok(a >= 0 && b > a);
  return html.slice(a + '<form id="job-form"'.length, b);
}

test('no control inside #job-form is named or id\'d like a form method/property', async () => {
  const inner = formMarkup(await consoleHtml('ie', 'staff@greenjobs.ie').text());
  for (const m of inner.matchAll(/\s(id|name)="([^"]+)"/g)) assert.ok(!FORM_MEMBERS.includes(m[2]), `${m[1]}="${m[2]}" shadows form.${m[2]}`);
  const js = await consoleAsset('console.js').text();
  assert.ok(!/\bform\.reset\(/.test(js), 'reset is called through HTMLFormElement.prototype');
  assert.match(js, /HTMLFormElement\.prototype\.reset\.call\(form\)/);
  assert.ok(consoleCountsJs(js).includes("getElementById('new-job')"), 'the employer rewrite keeps the button wiring');
});

// ---------- minimal DOM shim ----------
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

/** Parse the console HTML into the shim: the form's controls, labels and the page elements console.js uses. */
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
  // browser named access: form.elements[name] and form[name|id] (the shadowing that broke form.reset)
  for (const e of controls) for (const k of [e.name, e.id]) if (k) { form.elements[k] = e; form[k] = e; }
  byId['job-form'] = form;
  for (const id of ['jobs', 'search', 'status-filter', 'employers', 'form-title']) byId[id] = new El(id === 'jobs' ? 'tbody' : 'div', { id });
  return { form, byId };
}

test('Edit -> Save -> the form is cleared (id/version empty); New job never throws', async () => {
  const job = { id: 'ie:gj:11111111-1111-4111-8111-111111111111', title: 'Solar PV Lead', employer: 'Sunrise', location: 'Cork', region: '', status: 'live',
    closing: '2026-12-20', version: 3, sectors: [], apply_mode: 'email', apply_email: '', apply_url: '', featured: false, url: '/ie/jobs/gj-1/' };
  const { form, byId } = buildDom(await consoleHtml('ie', 'staff@greenjobs.ie').text());
  const calls = [];
  const ctx = {
    document: { getElementById: (id) => byId[id] || null, createElement: (t) => new El(t), body: { getAttribute: () => 'ie' } },
    window: { confirm: () => true }, crypto: { randomUUID: () => '00000000-0000-4000-8000-000000000000' }, HTMLFormElement: FakeForm,
    fetch: async (path, o) => { calls.push({ path, method: o.method, body: o.body && JSON.parse(o.body) }); return { status: 200, json: async () => (o.method === 'GET' ? { jobs: [job] } : { id: job.id, version: 4, url: job.url, urls: [job.url] }) }; },
  };
  vm.runInNewContext(await consoleAsset('console.js').text(), ctx);
  await new Promise((r) => setTimeout(r, 0));
  const edit = byId.jobs.querySelectorAll('button').find((b) => b.textContent === 'Edit');
  assert.ok(edit, 'the job row has an Edit button');
  edit.click();
  assert.equal(form.elements.job_id.value, job.id);
  assert.equal(form.elements.version.value, '3');
  await form.fire('submit');
  const put = calls.find((c) => c.method === 'PUT');
  assert.equal(put.path, `/api/admin/jobs/${encodeURIComponent(job.id)}`);
  assert.equal(put.body.version, 3);
  assert.equal(form.elements.job_id.value, '', 'after Save the form is a new job again');
  assert.equal(form.elements.version.value, '');
  assert.equal(form.elements.title.value, '');
  edit.click();
  byId['new-job'].click();
  assert.equal(form.elements.job_id.value, '');
  // the next Save posts a NEW job (POST), never a PUT over the edited one
  form.elements.title.value = 'Another role';
  const before = calls.length;
  await form.fire('submit');
  assert.deepEqual(calls.slice(before).filter((c) => c.method !== 'GET').map((c) => c.method), ['POST']);
});
