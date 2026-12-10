// B5.1 (production E2E 3 Dec 2026): an employer is told the TRUE state.
// 1. The posting console maps each refusal code to its own message (no_job_credits is not "Someone else edited").
// 2. A pending / rejected / no-company person opening /employer/ in a browser gets an escaped HTML page, not raw JSON
//    (API callers keep the JSON). 3. An approved company with 0 job credits sees a notice on its console page.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, workerModule } from './helpers.mjs';

const { consoleAsset, consoleHtml, saveErrorText } = await workerModule('routes/console.js');
const KEY = 'test-account-signing-key-0123456789abcdef';
const STAFF_IE = 'rashieda.ely@greenjobs.ie';

const world = () => makeWorld({
  ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, ACCOUNT_CV_STORE: 'r2', EMPLOYER_POSTING_ENABLED: '1',
  DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', OPS_ALERT_EMAIL: 'ops@greenjobs.ie',
});
let ipN = 0;
const ip = () => `198.51.100.${(ipN++ % 200) + 1}`;
function post(w, path, body, cookie) {
  const h = { Accept: 'application/json', 'Content-Type': 'application/json', Origin: 'https://greenjobs.ie', 'CF-Connecting-IP': ip() };
  if (cookie) h.Cookie = cookie;
  return w.fetch(new Request(`https://greenjobs.ie${path}`, { method: 'POST', headers: h, body: JSON.stringify(body) }));
}
const browse = (w, path, cookie, accept = 'text/html,application/xhtml+xml,*/*;q=0.8') =>
  w.fetch(new Request(`https://greenjobs.ie${path}`, { headers: { Accept: accept, Cookie: cookie, 'CF-Connecting-IP': ip() } }));

/** Register + verify one company on the ie board; returns {cookie, id}. */
async function registerCompany(w, o = {}) {
  const n = w.mail.calls.length;
  const a = await post(w, '/ie/account/register-company', { company_name: 'Bright Wind Ltd', contact_name: 'Pat Byrne', email: 'pat@brightwind.example',
    phone: '+353 1 234 5678', website: 'brightwind.example', sites: 'ie', privacy: 'yes', ...o });
  assert.equal((await a.json()).message, 'company_sent');
  const t = decodeURIComponent(/\/account\/register\/verify\?t=([^\s]+)/.exec(w.mail.calls[n].payload.text)[1]);
  const v = await post(w, '/ie/account/register/verify', { t });
  assert.equal(v.status, 200);
  const j = await v.json();
  return { cookie: (v.headers.get('Set-Cookie') || '').split(';')[0], id: j.employers[0] };
}
const postJob = (w, cookie) => w.fetch(new Request('https://greenjobs.ie/api/employer/jobs', {
  method: 'POST',
  body: JSON.stringify({ title: 'Wind Analyst', location: 'Cork', description: 'Analyse wind resource data for onshore projects in Munster.', sectors: ['Wind energy'], status: 'live', closing: '2026-12-20' }),
  headers: { Cookie: cookie, Origin: 'https://greenjobs.ie', 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID(), 'CF-Connecting-IP': ip() },
}));

test('saveErrorText: each refusal code has a true message; only stale_version says someone else edited', () => {
  const clash = 'Someone else edited this job. Reload and try again.';
  assert.equal(saveErrorText(409, { error: 'stale_version', version: 3 }, STAFF_IE), clash);
  const credits = saveErrorText(409, { error: 'no_job_credits' }, STAFF_IE);
  assert.equal(credits, `Not saved: no job credits left. GreenJobs staff add credits: email ${STAFF_IE}.`);
  assert.match(saveErrorText(409, { error: 'no_credits' }, STAFF_IE), /no job credits left/);
  assert.equal(saveErrorText(403, { error: 'pending_approval' }, STAFF_IE),
    'Not saved: your company is waiting for approval by GreenJobs staff. You will get an email when it is approved.');
  const forb = saveErrorText(403, { error: 'forbidden' }, STAFF_IE);
  assert.match(forb, /did not approve the company registration/);
  assert.ok(forb.includes(STAFF_IE));
  assert.match(saveErrorText(401, { error: 'unauthenticated' }, STAFF_IE), /signed out/);
  assert.match(saveErrorText(429, {}, STAFF_IE), /too many requests/);
  assert.equal(saveErrorText(400, { error: 'invalid_input', fields: ['title', 'closing'] }, STAFF_IE), 'Not saved. Please check: enter a job title of 3 to 160 characters; choose a closing date that is today or later and within the allowed period.');
  // operator QA 10 Dec 2026: no machine wording ("invalid_input", "sal_max", "internal") reaches the person posting
  assert.equal(saveErrorText(400, { error: 'invalid_input', fields: ['sal_max'] }, STAFF_IE), 'Not saved. Please check: the maximum salary must be a whole number that is not lower than the minimum salary.');
  assert.equal(saveErrorText(400, { error: 'invalid_input', fields: ['employer_' + 'id'] }, STAFF_IE), 'Not saved. Please check: choose a company.');
  assert.equal(saveErrorText(400, { error: 'invalid_input', fields: ['new_thing'] }, STAFF_IE), 'Not saved. Please check: new thing.');
  for (const [st, body] of [[500, { error: 'internal' }], [500, null], [400, { error: 'invalid_input', fields: ['sal_max', 'apply_url'] }], [409, { error: 'name_taken' }]]) assert.doesNotMatch(saveErrorText(st, body, STAFF_IE), /_|internal|\b500\b/, 'plain words only');
  assert.equal(saveErrorText(409, { error: 'name_taken' }, STAFF_IE), 'Not saved: name taken.', 'an unknown 409 is never the clash text');
  assert.equal(saveErrorText(500, null, ''), 'Not saved: the site could not complete this just now. Nothing was changed. Wait a minute and Save again.');
  assert.match(saveErrorText(409, { error: 'no_job_credits' }, ''), /email GreenJobs staff\./, 'no address: still true');
  for (const c of ['no_job_credits', 'pending_approval', 'forbidden', 'unauthenticated']) assert.notEqual(saveErrorText(409, { error: c }, STAFF_IE), clash, c);
});

test('console.js embeds saveErrorText, parses, and uses it for every refused save; the page carries the staff address', async () => {
  const js = await consoleAsset('console.js').text();
  assert.match(js, /const saveErrorText = function saveErrorText\(/);
  assert.match(js, /say\(saveErrorText\(r\.status, r\.data, STAFF\)\)/);
  assert.doesNotMatch(js, /r\.status === 409\) say\('Someone else edited/);
  assert.doesNotThrow(() => new Function(js), 'console.js parses');
  assert.match(await consoleHtml('ie', 'a@b.example').text(), /data-staff="rashieda\.ely@greenjobs\.ie"/);
  assert.match(await consoleHtml('uk', 'a@b.example').text(), /data-staff="info@greenjobs\.co\.uk"/);
});

test('approved company: 1 credit posts; the 2nd post is 409 no_job_credits; the console page says so (not the clash text)', async () => {
  const w = await world();
  const s = await registerCompany(w);
  assert.equal((await w.fetch(await adminRequest('POST', `/api/admin/registrations/${s.id}/approve`, { body: { job_credits: 1 } }))).status, 200);
  let page = await (await browse(w, '/employer/', s.cookie)).text();
  assert.doesNotMatch(page, /credits-note/, 'a credit left: no notice');
  assert.equal((await postJob(w, s.cookie)).status, 201);
  const r = await postJob(w, s.cookie);
  assert.equal(r.status, 409);
  const j = await r.json();
  assert.equal(j.error, 'no_job_credits');
  assert.match(saveErrorText(r.status, j, STAFF_IE), /no job credits left\. GreenJobs staff add credits: email rashieda\.ely@greenjobs\.ie/);
  const res = await browse(w, '/employer/', s.cookie);
  assert.equal(res.status, 200);
  page = await res.text();
  assert.match(page, /<p id="credits-note" role="status"><strong>Your company is approved, but has no job credits left<\/strong>/);
  assert.match(page, /mailto:rashieda\.ely@greenjobs\.ie/);
  assert.equal((page.match(/credits-note/g) || []).length, 1);
});

test('pending company opening /employer/ in a browser: escaped HTML page (waiting for approval); the API keeps JSON', async () => {
  const w = await world();
  const s = await registerCompany(w, { company_name: `Acme & "Sons" O'Neill` }); // markup in a name is refused at registration
  const r = await browse(w, '/employer/', s.cookie);
  assert.equal(r.status, 403);
  assert.match(r.headers.get('Content-Type'), /^text\/html/);
  const html = await r.text();
  assert.doesNotMatch(html, /^\s*\{/);
  assert.match(html, /<h1>Waiting for approval<\/h1>/);
  assert.match(html, /is waiting for approval by GreenJobs staff\. GreenJobs staff review every new company; you will get an email when it is approved\./);
  assert.ok(html.includes('<strong>Acme &#38; &#34;Sons&#34; O&#39;Neill</strong>'), 'company name escaped');
  assert.ok(!html.includes(`Acme & "Sons"`));
  assert.match(html, /mailto:rashieda\.ely@greenjobs\.ie/);
  assert.match(html, /class="wrap pagehead account"/, 'same shell as the account pages');
  const tools = await browse(w, '/employer/tools/', s.cookie);
  assert.equal(tools.status, 403);
  assert.match(await tools.text(), /Waiting for approval/);
  const api = await browse(w, '/employer/', s.cookie, 'application/json');
  assert.deepEqual(await api.json(), { error: 'pending_approval' });
  const list = await w.fetch(new Request('https://greenjobs.ie/api/employer/jobs', { headers: { Accept: 'text/html', Cookie: s.cookie, 'CF-Connecting-IP': ip() } }));
  assert.equal((await list.json()).error, 'pending_approval', '/api/ paths never get the page');
});

test('rejected company opening /employer/: truthful page with the staff address; no-company account: register link', async () => {
  const w = await world();
  const s = await registerCompany(w, { email: 'rej@brightwind.example', company_name: 'Reject Me Ltd' });
  assert.equal((await w.fetch(await adminRequest('POST', `/api/admin/registrations/${s.id}/reject`, { body: {} }))).status, 200);
  const r = await browse(w, '/employer/', s.cookie);
  assert.equal(r.status, 403);
  const html = await r.text();
  assert.match(html, /<h1>Registration not approved<\/h1>/);
  assert.match(html, /GreenJobs could not approve the registration of <strong>Reject Me Ltd<\/strong>, so this account cannot post jobs\. If you think this is a mistake, email <a href="mailto:rashieda\.ely@greenjobs\.ie">/);
  assert.doesNotMatch(html, /waiting for approval/);
  assert.deepEqual(await (await browse(w, '/employer/', s.cookie, 'application/json')).json(), { error: 'forbidden' });
  // a signed-in person with no company row at all (registration row removed): a page, with the register link
  w.db.sqlite.exec(`DELETE FROM employer_registrations WHERE employer_id = '${s.id}'`);
  const n = await (await browse(w, '/employer/', s.cookie)).text();
  assert.match(n, /<h1>No company to post for<\/h1>/);
  assert.match(n, /href="\/ie\/account\/register-company"/);
  assert.match(n, /rej@brightwind\.example/);
});
