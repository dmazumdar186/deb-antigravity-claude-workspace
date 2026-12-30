// A signed-in employer's own company logo (30 Dec): POST /{site}/account/logo and /account/logo/remove, the Company logo
// block on the account page. Same checks and storage as the staff upload (employer_logo.test.mjs); the company comes from
// the session only. Synthetic companies and images.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, validJobBody } from './helpers.mjs';

const ENV = {
  ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: 'test-account-signing-key-0123456789abcdef', EMPLOYER_POSTING_ENABLED: '1',
  DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ACCESS_SERVICE_TOKEN_IDS: 'svc-smoke.access',
};
const host = (site) => (site === 'uk' ? 'greenjobs.co.uk' : 'greenjobs.ie');
const CIARA = 'ciara@tidal-power.example';
const OTHER = 'sam@other-wind.example';

// headers only matter: the Worker reads dimensions, it never decodes pixels (same fixture as employer_logo.test.mjs)
function png(w, h, pad = 64) {
  const b = new Uint8Array(57 + pad);
  b.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52]);
  const v = new DataView(b.buffer);
  v.setUint32(16, w);
  v.setUint32(20, h);
  b.set([8, 6, 0, 0, 0], 24);
  v.setUint32(33, pad);
  b.set([0x49, 0x44, 0x41, 0x54], 37);
  b.set([0x49, 0x45, 0x4e, 0x44], 49 + pad);
  return b;
}
const text = (s) => new TextEncoder().encode(s);

function req(method, path, { site = 'ie', body, form, cookie, origin, json = true, ip = '203.0.113.50', length } = {}) {
  const h = new Headers({ 'CF-Connecting-IP': ip });
  if (json) h.set('Accept', 'application/json');
  if (cookie) h.set('Cookie', cookie);
  if (method !== 'GET' && origin !== null) h.set('Origin', origin || `https://${host(site)}`);
  if (length) h.set('Content-Length', String(length));
  if (body) h.set('Content-Type', 'application/json');
  return new Request(`https://${host(site)}${path}`, { method, headers: h, body: form || (body ? JSON.stringify(body) : undefined) });
}

async function createCompany(w, o = {}, site = 'ie') {
  const r = await w.fetch(await adminRequest('POST', '/api/admin/accounts/create-company', { host: host(site), body: {
    company_name: 'Tidal Power Ltd', website: 'tidal-power.example', contact_name: 'Ciara Walsh', contact_email: CIARA,
    phone: site === 'uk' ? '+44 20 7946 0000' : '+353 (21) 123-4567', job_credits: 3, ticket: 'GJ-901', ...o,
  } }));
  assert.equal(r.status, 201, await r.clone().text());
  return (await r.json()).employer_id;
}
const createOther = (w) => createCompany(w, { company_name: 'Other Wind Ltd', website: 'other-wind.example', contact_name: 'Sam Reid', contact_email: OTHER, ticket: 'GJ-902' });

async function signIn(w, email, site = 'ie') {
  const n = w.mail.calls.length;
  assert.equal((await w.fetch(req('POST', `/${site}/account/sign-in`, { site, body: { email } }))).status, 200);
  assert.equal(w.mail.calls.length, n + 1, 'one sign-in mail');
  const t = decodeURIComponent(/verify\?t=([^\s]+)/.exec(w.mail.calls.at(-1).payload.text)[1]);
  const v = await w.fetch(req('POST', `/${site}/account/verify`, { site, body: { t } }));
  assert.equal(v.status, 200, await v.clone().text());
  const cookie = v.headers.get('Set-Cookie').split(';')[0];
  const me = await (await w.fetch(req('GET', `/${site}/account/`, { site, cookie }))).json();
  return { cookie, csrf: me.csrf, site };
}

function logoForm(csrf, bytes, name = 'logo.png', type = 'image/png', extra = {}) {
  const fd = new FormData();
  if (csrf) fd.append('csrf', csrf);
  for (const [k, v] of Object.entries(extra)) fd.append(k, v);
  if (bytes) fd.append('logo', new File([bytes], name, { type }));
  return fd;
}
const send = (w, s, bytes, o = {}) => w.fetch(req('POST', `/${s.site}/account/logo`, { site: s.site, cookie: s.cookie, form: logoForm(o.csrf === undefined ? s.csrf : o.csrf, bytes, o.name, o.type, o.extra), ...o.req }));
const remove = (w, s, o = {}) => w.fetch(req('POST', `/${s.site}/account/logo/remove`, { site: s.site, cookie: s.cookie, body: { csrf: s.csrf, ...o.body }, ...o.req }));
const page = async (w, s) => (await w.fetch(req('GET', `/${s.site}/account/`, { site: s.site, cookie: s.cookie, json: false }))).text();
const logoKey = (w, id) => w.db.q('SELECT logo_key FROM employers WHERE id = ?1', id)[0].logo_key;
const stored = (w) => [...w.r2.objects.keys()].filter((k) => k.startsWith('employer-logos/'));
const audits = (w) => w.db.q("SELECT actor, action, entity_id, detail_json FROM audit_log WHERE action LIKE 'employer.logo_%' ORDER BY id").map((r) => ({ ...r, detail: JSON.parse(r.detail_json) }));
const refused = async (r, status, code) => {
  assert.equal(r.status, status, await r.clone().text());
  assert.equal((await r.json()).error, code);
};

for (const site of ['ie', 'uk']) {
  test(`${site}: an employer uploads, replaces and removes their own logo; the job card, job page and company page follow`, async () => {
    const w = await makeWorld(ENV);
    const id = await createCompany(w, {}, site);
    const job = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { host: host(site), body: validJobBody({ employer: 'Tidal Power Ltd', location: site === 'uk' ? 'London' : 'Dublin' }) }));
    assert.equal(job.status, 201, await job.clone().text());
    const jid = w.db.q('SELECT id FROM jobs WHERE employer_id = ?1', id)[0].id;
    let v = 0;
    const board = async (path) => { v += 1; const r = await w.fetch(new Request(`https://www.${host(site)}${path}?v=${v}`)); assert.equal(r.status, 200, path); return r.text(); };
    const pages = async () => [await board(`/${site}/jobs/`), await board(`/${site}/jobs/${jid.split(':').slice(1).join('-')}/`), await board(`/${site}/employers/tidal-power-ltd/`)];
    const s = await signIn(w, CIARA, site);
    for (const h of await pages()) assert.ok(!h.includes('/assets/logos/r2/'));
    let h = await page(w, s);
    assert.match(h, /<h2 id="logo">Company logo<\/h2>/);
    assert.match(h, /<label for="ac-logo">Upload the logo of Tidal Power Ltd \(PNG, JPG or WebP, up to 1 MB\)<\/label>/);
    assert.ok(!h.includes('/account/logo/remove'));

    let r = await send(w, s, png(240, 96));
    assert.equal(r.status, 200, await r.clone().text());
    const first = (await r.json()).logo_url;
    assert.match(logoKey(w, id), new RegExp(`^employer-logos/${site}/${id}-[0-9a-f]{16}-240x96\\.png$`));
    assert.equal(first, `/assets/logos/r2/${logoKey(w, id).slice('employer-logos/'.length)}`);
    assert.equal((await w.fetch(new Request(`https://www.${host(site)}${first}`))).headers.get('Content-Type'), 'image/png');
    for (const x of await pages()) assert.ok(x.includes(`src="${first}"`));
    h = await page(w, s);
    assert.ok(h.includes(`src="${first}" alt="Tidal Power Ltd"`));
    assert.match(h, /Replace the logo of Tidal Power Ltd/);
    assert.ok(h.includes(`action="/${site}/account/logo/remove"`));

    r = await send(w, s, png(240, 96)); // the same file again converges
    assert.equal((await r.json()).logo_url, first);
    assert.equal(stored(w).length, 1);

    r = await send(w, s, png(300, 100));
    const second = (await r.json()).logo_url;
    assert.notEqual(second, first);
    for (const x of await pages()) assert.ok(x.includes(`src="${second}"`) && !x.includes(first));

    r = await remove(w, s);
    assert.deepEqual(await r.json(), { ok: true, message: 'logo_removed', removed: true });
    assert.equal(logoKey(w, id), null);
    for (const x of await pages()) assert.ok(!x.includes('/assets/logos/r2/'));
    assert.equal((await w.fetch(new Request(`https://www.${host(site)}${second}`))).status, 404);
    assert.equal((await (await remove(w, s)).json()).removed, false, 'removing twice changes nothing');

    const a = audits(w);
    assert.deepEqual(a.map((x) => x.action), ['employer.logo_set', 'employer.logo_set', 'employer.logo_set', 'employer.logo_removed']);
    assert.ok(a.every((x) => x.actor === CIARA && x.entity_id === id && x.detail.by === 'employer'));
  });
}

test('plain form (no JavaScript): success redirects to the page with a message, a refusal is a readable page with an alert', async () => {
  const w = await makeWorld(ENV);
  await createCompany(w);
  const s = await signIn(w, CIARA);
  const ok = await send(w, s, png(200, 80), { req: { json: false } });
  assert.equal(ok.status, 303);
  assert.equal(ok.headers.get('Location'), '/ie/account/?m=logo');
  assert.match(await (await w.fetch(req('GET', '/ie/account/?m=logo', { cookie: s.cookie, json: false }))).text(), /Your logo is saved\. It can take about 10 minutes/);
  const bad = await send(w, s, text('GIF89a not a png'), { req: { json: false } });
  assert.equal(bad.status, 400);
  assert.match(await bad.text(), /role="alert">That file cannot be used as a logo\. Please choose a PNG, JPG or WebP picture\./);
  const rm = await remove(w, s, { req: { json: false } });
  assert.equal(rm.headers.get('Location'), '/ie/account/?m=logo_removed');
});

test('oversize, wrong type, fake extension, bad dimensions and no file are 400 and leave the current logo alone', async () => {
  const w = await makeWorld(ENV);
  const id = await createCompany(w);
  const s = await signIn(w, CIARA);
  await send(w, s, png(240, 96));
  const key = logoKey(w, id);
  await refused(await send(w, s, png(800, 400, 1024 * 1024)), 400, 'logo_too_large');
  await refused(await send(w, s, png(10, 10), { req: { length: 5 * 1024 * 1024 } }), 400, 'logo_too_large'); // refused on the header
  await refused(await send(w, s, text('<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>'), { name: 'logo.svg', type: 'image/svg+xml' }), 400, 'unsupported_image');
  await refused(await send(w, s, text('GIF89a\x10\x00\x10\x00'), { name: 'logo.gif', type: 'image/gif' }), 400, 'unsupported_image');
  await refused(await send(w, s, text('<!DOCTYPE html><script>alert(1)</script>'.padEnd(200)), { name: 'logo.png' }), 400, 'unsupported_image');
  await refused(await send(w, s, png(4, 4)), 400, 'invalid_dimensions');
  await refused(await send(w, s, png(5000, 50)), 400, 'invalid_dimensions');
  await refused(await send(w, s, null), 400, 'logo_missing');
  await refused(await w.fetch(req('POST', '/ie/account/logo', { cookie: s.cookie, body: { csrf: s.csrf, logo: 'x' } })), 400, 'logo_missing');
  assert.equal(logoKey(w, id), key);
  assert.deepEqual(stored(w), [key]);
});

test('no session, no or wrong csrf token, another origin: refused for upload and remove, nothing written', async () => {
  const w = await makeWorld(ENV);
  const id = await createCompany(w);
  const s = await signIn(w, CIARA);
  await send(w, s, png(240, 96));
  const key = logoKey(w, id);
  const img = png(100, 50);
  await refused(await send(w, { ...s, cookie: undefined }, img), 401, 'unauthenticated');
  await refused(await remove(w, { ...s, cookie: undefined }), 401, 'unauthenticated');
  await refused(await send(w, s, img, { csrf: '' }), 403, 'csrf');
  await refused(await send(w, s, img, { csrf: 'x'.repeat(40) }), 403, 'csrf');
  await refused(await remove(w, { ...s, csrf: undefined }), 403, 'csrf');
  for (const origin of ['https://evil.example', null]) {
    assert.equal((await send(w, s, img, { req: { origin } })).status, 403);
    assert.equal((await remove(w, s, { req: { origin } })).status, 403);
  }
  assert.equal(logoKey(w, id), key);
  assert.equal(audits(w).length, 1);
});

test("another company's employer only ever changes their own logo, whatever the request names", async () => {
  const w = await makeWorld(ENV);
  const mine = await createCompany(w);
  const theirs = await createOther(w);
  await send(w, await signIn(w, CIARA), png(240, 96));
  const key = logoKey(w, mine);
  const s = await signIn(w, OTHER);
  const aim = { employer_id: mine, id: mine, company_id: mine, site: 'ie' };
  assert.equal((await send(w, s, png(100, 50), { extra: aim })).status, 200);
  assert.match(logoKey(w, theirs), new RegExp(`^employer-logos/ie/${theirs}-`));
  assert.equal((await remove(w, s, { body: aim })).status, 200);
  assert.equal(logoKey(w, theirs), null);
  assert.equal((await w.fetch(req('POST', `/ie/account/logo?employer_id=${encodeURIComponent(mine)}`, { cookie: s.cookie, form: logoForm(s.csrf, png(90, 40)) }))).status, 200);
  assert.equal(logoKey(w, mine), key, 'the other company keeps its logo');
  // an Ireland employer has no company on the UK board
  assert.notEqual((await send(w, { ...s, site: 'uk' }, png(100, 50))).status, 200);
  assert.equal(logoKey(w, mine), key);
});

test('disabled company, pending company, disabled login, candidate: 403, no block on the page, nothing written', async () => {
  const run = async (sql, code) => {
    const w = await makeWorld(ENV);
    const id = await createCompany(w);
    const s = await signIn(w, CIARA);
    if (typeof sql === 'function') await sql(w, id);
    else assert.equal(w.db.sqlite.prepare(sql).run(id).changes, 1);
    await refused(await send(w, s, png(240, 96)), 403, code);
    await refused(await remove(w, s), 403, code);
    assert.ok(!(await page(w, s)).includes('/account/logo'));
    assert.equal(logoKey(w, id), null);
    assert.deepEqual(stored(w), []);
  };
  await run(async (w, id) => {
    const r = await w.fetch(await adminRequest('POST', `/api/admin/companies/${id}/disable`, { body: {}, signOpts: { nowMs: w.clock.now.getTime() } }));
    assert.equal(r.status, 200, await r.clone().text());
  }, 'forbidden');
  await run('UPDATE employer_entitlements SET pending = 1 WHERE employer_id = ?1', 'pending_approval');
  await run("UPDATE employer_accounts SET status = 'disabled' WHERE employer_id = ?1", 'forbidden');
  await run('DELETE FROM employer_accounts WHERE employer_id = ?1', 'forbidden'); // a member with no company = a candidate
});

test('a sign-in with two companies is sent to staff (the company is never picked from the request)', async () => {
  const w = await makeWorld(ENV);
  const a = await createCompany(w);
  const b = await createOther(w);
  assert.equal(w.db.sqlite.prepare('UPDATE employer_accounts SET email_norm = ?1 WHERE employer_id = ?2').run(CIARA, b).changes, 1);
  const s = await signIn(w, CIARA);
  await refused(await send(w, s, png(240, 96), { extra: { employer_id: a } }), 409, 'several_companies');
  assert.deepEqual([logoKey(w, a), logoKey(w, b)], [null, null]);
  const h = await page(w, s);
  assert.match(h, /covers more than one company\. To change a logo, email it/);
  assert.ok(!h.includes('action="/ie/account/logo"'));
});

test('employer rate limit applies; employer posting off = no route and no block; no store = 503', async () => {
  let w = await makeWorld({ ...ENV, RATE_ADMIN_PER_MIN: '2' });
  await createCompany(w);
  let s = await signIn(w, CIARA);
  assert.equal((await send(w, s, png(240, 96))).status, 200);
  assert.equal((await remove(w, s)).status, 200);
  const r = await send(w, s, png(240, 96));
  assert.equal(r.headers.get('Retry-After'), '60');
  await refused(r, 429, 'rate_limited');

  w = await makeWorld({ ...ENV, EMPLOYER_POSTING_ENABLED: '0' });
  const id = await createCompany(w);
  s = await signIn(w, CIARA);
  assert.equal((await send(w, s, png(240, 96))).status, 404);
  assert.equal(logoKey(w, id), null);
  assert.ok(!(await page(w, s)).includes('/account/logo'));

  w = await makeWorld({ ...ENV, CVS: undefined });
  await createCompany(w);
  s = await signIn(w, CIARA);
  await refused(await send(w, s, png(240, 96)), 503, 'logo_store_unavailable');
});

test("a company page never shows the upload of another company with the same name, nor one of a disabled company", async () => {
  const w = await makeWorld(ENV);
  const post = async (o) => { const r = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ employer: 'Tidal Power Ltd', location: 'Dublin', ...o }) })); assert.equal(r.status, 201, await r.clone().text()); };
  let v = 0;
  const company = async () => { v += 1; const r = await w.fetch(new Request(`https://www.greenjobs.ie/ie/employers/tidal-power-ltd/?v=${v}`)); assert.equal(r.status, 200); return (await r.text()).includes('/assets/logos/r2/'); };
  const mine = await createCompany(w);
  await post({});
  const twin = await createOther(w);
  await send(w, await signIn(w, OTHER), png(240, 96));
  assert.equal(await company(), false);
  // the twin now has the same name (its id sorts first or last: neither may matter while only the other one advertises)
  w.db.sqlite.prepare('UPDATE employers SET name = (SELECT name FROM employers WHERE id = ?1), name_norm = (SELECT name_norm FROM employers WHERE id = ?1) WHERE id = ?2').run(mine, twin);
  const headIsTwin = twin < mine;
  if (!headIsTwin) assert.equal(await company(), false, 'the other company\'s logo is not borrowed');
  // the only advertiser is the uploader: its logo is the page's logo
  w.db.sqlite.prepare('UPDATE jobs SET employer_id = ?1, version = version + 1 WHERE employer_id = ?2').run(twin, mine);
  assert.equal(await company(), true);
  // nobody advertises and the uploader is disabled: no uploaded logo
  w.db.sqlite.prepare("UPDATE jobs SET status = 'closed', version = version + 1").run();
  w.db.sqlite.prepare("INSERT INTO employer_status (employer_id, site, disabled, disabled_at, updated_by, updated_at) VALUES (?1, 'ie', 1, '2026-12-30T00:00:00Z', 't', '2026-12-30T00:00:00Z')").run(twin);
  assert.equal(await company(), false);
});

test('a company gets a number of uploads per day from any address; removing stays possible', async () => {
  const w = await makeWorld({ ...ENV, LOGO_UPLOADS_PER_DAY: '2' });
  const id = await createCompany(w);
  await createOther(w);
  const s = await signIn(w, CIARA);
  for (let i = 0; i < 3; i += 1) await refused(await send(w, s, png(4, 4)), 400, 'invalid_dimensions'); // a refused file does not count
  assert.equal((await send(w, s, png(100, 50))).status, 200);
  assert.equal((await send(w, s, png(110, 50), { req: { ip: '203.0.113.51' } })).status, 200);
  const key = logoKey(w, id);
  await refused(await send(w, s, png(120, 50), { req: { ip: '203.0.113.52' } }), 429, 'logo_daily_limit');
  assert.equal(logoKey(w, id), key);
  assert.equal(stored(w).length, 2);
  assert.equal((await send(w, await signIn(w, OTHER), png(100, 50))).status, 200, 'another company has its own number');
  assert.equal((await remove(w, s)).status, 200);
});

test('a failed database write is a readable 503 for upload and remove, and the logo stays as it was', async () => {
  const w = await makeWorld(ENV);
  const id = await createCompany(w);
  const s = await signIn(w, CIARA);
  assert.equal((await send(w, s, png(100, 50))).status, 200);
  const key = logoKey(w, id);
  w.db.sqlite.exec("CREATE TRIGGER t_fail BEFORE UPDATE OF logo_key ON employers BEGIN SELECT RAISE(ABORT, 'down'); END");
  await refused(await send(w, s, png(120, 50)), 503, 'logo_store_unavailable');
  await refused(await remove(w, s), 503, 'logo_store_unavailable');
  assert.equal(logoKey(w, id), key);
  w.db.sqlite.exec('DROP TRIGGER t_fail');
  assert.equal((await send(w, s, png(120, 50))).status, 200, 'the same file again converges');
});

test('an upload without a stated length is read only up to the limit', async () => {
  const w = await makeWorld(ENV);
  const id = await createCompany(w);
  const s = await signIn(w, CIARA);
  let pulled = 0;
  const body = new ReadableStream({ pull(ctl) { pulled += 1; if (pulled > 400) ctl.close(); else ctl.enqueue(new Uint8Array(100_000)); } });
  const h = { Accept: 'application/json', Cookie: s.cookie, Origin: 'https://greenjobs.ie', 'CF-Connecting-IP': '203.0.113.50', 'Content-Type': 'multipart/form-data; boundary=x' };
  const r = await w.fetch(new Request('https://greenjobs.ie/ie/account/logo', { method: 'POST', headers: h, body, duplex: 'half' }));
  assert.equal(r.status, 413);
  assert.ok(pulled < 20, `read ${pulled} parts of 400`);
  assert.equal(logoKey(w, id), null);
});
