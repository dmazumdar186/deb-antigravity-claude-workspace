// Staff-uploaded employer logos (10 Dec release): POST /api/admin/employers/<id>/logo stores a PNG / JPEG / WebP in R2
// (CVS) under employer-logos/<site>/<id>-<hash16>-<W>x<H>.<ext> and links it in employers.logo_key; GET
// /assets/logos/r2/... serves only an employer's current key; the job card, job page and employer page show it with no
// rebuild. Synthetic companies and images only. Fixtures mirror create_company.test.mjs and cv_storage_r2.test.mjs.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { adminRequest, makeWorld, REPO, validJobBody } from './helpers.mjs';

const KEY = 'test-account-signing-key-0123456789abcdef';
const SVC = 'svc-smoke.access';
const WWW = 'https://www.greenjobs.ie';
const WRANGLER = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');

async function world(extra = {}) {
  return makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, EMPLOYER_POSTING_ENABLED: '1',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ACCESS_SERVICE_TOKEN_IDS: SVC, ...extra,
  });
}

// ---- synthetic images (headers only matter: the Worker reads dimensions, it never decodes pixels)
function png(w, h, pad = 64) {
  const b = new Uint8Array(33 + 12 + pad + 12); // IHDR, one IDAT chunk holding the filler, IEND (a file without IEND is refused)
  b.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52]);
  new DataView(b.buffer).setUint32(16, w);
  new DataView(b.buffer).setUint32(20, h);
  b.set([8, 6, 0, 0, 0], 24);
  const v = new DataView(b.buffer);
  v.setUint32(33, pad);
  b.set([0x49, 0x44, 0x41, 0x54], 37);
  for (let i = 0; i < pad; i++) b[41 + i] = i & 0xff;
  b.set([0x49, 0x45, 0x4e, 0x44], 41 + pad + 4 + 4);
  return b;
}
function jpeg(w, h) {
  const app0 = [0xff, 0xe0, 0, 16, 0x4a, 0x46, 0x49, 0x46, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0];
  const sof = [0xff, 0xc0, 0, 17, 8, h >> 8, h & 0xff, w >> 8, w & 0xff, 3, 1, 0x22, 0, 2, 0x11, 1, 3, 0x11, 1];
  return new Uint8Array([0xff, 0xd8, ...app0, ...sof, 0xff, 0xda, 0, 8, 1, 2, 3, 4, 5, 6, 0xff, 0xd9]);
}
function webpVp8x(w, h) {
  const b = new Uint8Array(40);
  b.set([...'RIFF'].map((c) => c.charCodeAt(0)), 0);
  new DataView(b.buffer).setUint32(4, 32, true);
  b.set([...'WEBPVP8X'].map((c) => c.charCodeAt(0)), 8);
  new DataView(b.buffer).setUint32(16, 10, true);
  const W = w - 1; const H = h - 1;
  b.set([W & 0xff, (W >> 8) & 0xff, (W >> 16) & 0xff, H & 0xff, (H >> 8) & 0xff, (H >> 16) & 0xff], 24);
  return b;
}
const b64 = (bytes) => Buffer.from(bytes).toString('base64');
const SVG = new TextEncoder().encode('<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><rect width="10" height="10"/></svg>');
const GIF = new TextEncoder().encode('GIF89a\x10\x00\x10\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00');
// HTML that a client would label "logo.png": the bytes decide, not the name
const HTML_AS_PNG = new TextEncoder().encode('<!DOCTYPE html><html><body><script>alert(document.cookie)</script></body></html>'.padEnd(200, ' '));

const company = (o = {}) => ({ company_name: 'Tidal Power Ltd', website: 'tidal-power.example', contact_name: 'Ciara Walsh', contact_email: 'ciara@tidal-power.example', phone: '+353 (21) 123-4567', job_credits: 3, ticket: 'GJ-901', ...o });
async function createCompany(w, o = {}) {
  const r = await w.fetch(await adminRequest('POST', '/api/admin/accounts/create-company', { body: company(o) }));
  assert.equal(r.status, 201, await r.clone().text());
  return (await r.json()).employer_id;
}
const logoPath = (id) => `/api/admin/employers/${encodeURIComponent(id)}/logo`;
const upload = async (w, id, bytes, o = {}) => w.fetch(await adminRequest('POST', logoPath(id), { body: { image_b64: typeof bytes === 'string' ? bytes : b64(bytes) }, ...o }));
const logoKey = (w, id) => w.db.sqlite.prepare('SELECT logo_key FROM employers WHERE id = ?1').get(id).logo_key;
const logoObjects = (w) => [...w.r2.objects.keys()].filter((k) => k.startsWith('employer-logos/'));
const get = (w, path, init = {}) => w.fetch(new Request(`${WWW}${path}`, init));

test('logo upload: staff PNG is stored under the fixed prefix with the content hash and dims, linked in D1, audited, served', async () => {
  const w = await world();
  const id = await createCompany(w);
  const img = png(400, 120);
  const r = await upload(w, id, img);
  assert.equal(r.status, 200, await r.clone().text());
  const j = await r.json();
  const hash = (await import('node:crypto')).createHash('sha256').update(img).digest('hex').slice(0, 16);
  const key = `employer-logos/ie/${id}-${hash}-400x120.png`;
  assert.deepEqual([j.status, j.employer_id, j.logo_key, j.width, j.height], ['stored', id, key, 400, 120]);
  assert.equal(j.logo_url, `/assets/logos/r2/ie/${id}-${hash}-400x120.png`);
  assert.equal(logoKey(w, id), key);
  const obj = w.r2.objects.get(key);
  assert.deepEqual([...obj.bytes], [...img]);
  assert.equal(obj.httpMetadata.contentType, 'image/png');
  assert.equal(w.db.sqlite.prepare("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'employer.logo_set' AND entity_id = ?1").get(id).n, 1);

  const s = await get(w, j.logo_url);
  assert.equal(s.status, 200);
  assert.equal(s.headers.get('Content-Type'), 'image/png');
  assert.equal(s.headers.get('X-Content-Type-Options'), 'nosniff');
  assert.match(s.headers.get('Cache-Control'), /max-age=31536000/);
  assert.deepEqual([...new Uint8Array(await s.arrayBuffer())], [...img]);
});

test('logo upload: JPEG and WebP accepted with dims from the header; same bytes twice converge on one key', async () => {
  const w = await world();
  const id = await createCompany(w);
  let j = await (await upload(w, id, jpeg(300, 90))).json();
  assert.match(j.logo_key, /-300x90\.jpg$/);
  assert.equal(w.r2.objects.get(j.logo_key).httpMetadata.contentType, 'image/jpeg');
  j = await (await upload(w, id, webpVp8x(500, 200))).json();
  assert.match(j.logo_key, /-500x200\.webp$/);
  const again = await (await upload(w, id, webpVp8x(500, 200))).json();
  assert.equal(again.logo_key, j.logo_key);
  assert.equal(logoKey(w, id), j.logo_key);
});

test('logo upload: non-staff is refused (no token 401, employer login / service token 403, cross-origin 403), nothing stored', async () => {
  const w = await world();
  const id = await createCompany(w);
  assert.equal((await upload(w, id, png(100, 50), { token: null })).status, 401);
  assert.equal((await upload(w, id, png(100, 50), { claims: { email: 'ciara@tidal-power.example' } })).status, 403);
  assert.equal((await upload(w, id, png(100, 50), { claims: { email: undefined, sub: '', common_name: SVC } })).status, 403);
  assert.equal((await upload(w, id, png(100, 50), { origin: 'https://evil.example' })).status, 403);
  assert.deepEqual(logoObjects(w), []);
  assert.equal(logoKey(w, id), null);
});

test('logo upload: SVG, GIF, HTML disguised as PNG, a data:image/png HTML body, > 1 MB, absurd dims and bad base64 are 400 with nothing stored', async () => {
  const w = await world();
  const id = await createCompany(w);
  const cases = [
    ['svg', b64(SVG), 'unsupported_image'],
    ['gif', b64(GIF), 'unsupported_image'],
    ['html as png', b64(HTML_AS_PNG), 'unsupported_image'],
    ['data url html', `data:image/png;base64,${b64(HTML_AS_PNG)}`, 'unsupported_image'],
    ['over 1 MB', b64(png(800, 400, 1024 * 1024)), 'logo_too_large'],
    ['huge dims', b64(png(100000, 50)), 'invalid_dimensions'],
    ['tiny dims', b64(png(4, 4)), 'invalid_dimensions'],
    ['not base64', '!!!not-base64!!!', 'invalid_input'],
  ];
  for (const [name, data, code] of cases) {
    const r = await upload(w, id, data);
    assert.equal(r.status, 400, name);
    assert.equal((await r.json()).error, code, name);
  }
  // a body far over the cap is refused before it is read whole
  const big = await w.fetch(await adminRequest('POST', logoPath(id), { body: { image_b64: 'A'.repeat(3 * 1024 * 1024) } }));
  assert.equal(big.status, 400);
  assert.deepEqual(logoObjects(w), []);
  assert.equal(logoKey(w, id), null);
});

test('logo upload: unknown employer 404, malformed or other-site id 400, CVS missing 503 while company creation still works', async () => {
  const w = await world();
  assert.equal((await upload(w, 'ie:gj:00000000-0000-4000-8000-000000000000', png(100, 50))).status, 404);
  assert.equal((await upload(w, '../../etc/passwd', png(100, 50))).status, 400);
  assert.equal((await upload(w, 'uk:strat:1', png(100, 50))).status, 400);

  const dry = await world({ CVS: undefined });
  const id = await createCompany(dry); // creation never needs the store
  const r = await upload(dry, id, png(100, 50));
  assert.equal(r.status, 503);
  assert.equal((await r.json()).error, 'logo_store_unavailable');
  assert.equal(logoKey(dry, id), null);
});

test('logo serve: unknown, unlinked, other-site and traversal paths are 404; nothing outside the prefix is reachable', async () => {
  const w = await world();
  const id = await createCompany(w);
  const { logo_url: url } = await (await upload(w, id, png(200, 80))).json();
  await w.r2.put('cvs/ie/secret.pdf', new TextEncoder().encode('%PDF-1.4 secret'), { httpMetadata: { contentType: 'application/pdf' } });
  // a stored object that is NOT the employer's logo_key (written straight to R2) is never served
  await w.r2.put(`employer-logos/ie/${id}-0123456789abcdef-200x80.png`, png(200, 80), { httpMetadata: { contentType: 'image/png' } });
  const paths = [
    '/assets/logos/r2/ie/ie:gj:00000000-0000-4000-8000-000000000000-0123456789abcdef-200x80.png',
    '/assets/logos/r2/ie/../../cvs/ie/secret.pdf',
    '/assets/logos/r2/ie/%2e%2e/%2e%2e/cvs/ie/secret.pdf',
    '/assets/logos/r2/ie/..%2f..%2fcvs%2fie%2fsecret.pdf',
    '/assets/logos/r2/cvs/ie/secret.pdf',
    '/assets/logos/r2/uk/' + url.split('/').pop(),
    url.replace(/\.png$/, '.svg'),
    url.replace(/-200x80\./, '-201x80.'),
  ];
  for (const p of paths) {
    const r = await get(w, p);
    assert.ok([404, 302].includes(r.status) === true, p);
    if (r.status === 302) assert.equal(r.headers.get('Location'), url, p); // only ever to this employer's current logo
    assert.notEqual(r.headers.get('Content-Type'), 'application/pdf', p);
  }
  assert.equal((await get(w, '/assets/logos/r2/ie/ie:gj:00000000-0000-4000-8000-000000000000-0123456789abcdef-200x80.png')).status, 404);
  assert.equal((await get(w, '/assets/logos/r2/ie/../../cvs/ie/secret.pdf')).status, 404);
  assert.equal((await get(w, '/assets/logos/r2/ie/%2e%2e/%2e%2e/cvs/ie/secret.pdf')).status, 404);
  assert.equal((await get(w, url, { method: 'POST' })).status, 405);
  // a company without an upload, and a legacy import key, never serve
  w.db.sqlite.prepare("UPDATE employers SET logo_key = 'strategies/ie/logos/acme.png' WHERE id = ?1").run(id);
  assert.equal((await get(w, url)).status, 404);
});

test('logo render: a new company with an uploaded logo shows the img on its job card, job page and employer page', async () => {
  const w = await world();
  const id = await createCompany(w, { company_name: 'Tidal Power Ltd' });
  const { logo_url: url } = await (await upload(w, id, png(240, 96))).json();
  const job = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ employer: 'Tidal Power Ltd' }) }));
  assert.equal(job.status, 201, await job.clone().text());
  const jid = (await job.json()).id || (await w.db.sqlite.prepare('SELECT id FROM jobs WHERE employer_id = ?1').get(id)).id;
  assert.equal(w.db.sqlite.prepare('SELECT employer_id FROM jobs WHERE id = ?1').get(jid).employer_id, id);
  const img = `<img class="role__logo" src="${url}" alt="Tidal Power Ltd" width="240" height="96"`;

  const list = await (await get(w, '/ie/jobs/')).text();
  assert.ok(list.includes(img), 'job card shows the uploaded logo');
  const slug = jid.split(':')[2];
  const page = await (await get(w, `/ie/jobs/gj-${slug}/`)).text();
  assert.ok(page.includes(`src="${url}" alt="Tidal Power Ltd" width="240" height="96"`), 'job page shows the uploaded logo');
  const emp = await (await get(w, '/ie/employers/tidal-power-ltd/')).text();
  assert.ok(emp.includes(`<img class="emp__logo" src="${url}" alt="Tidal Power Ltd" width="240" height="96"`), 'employer page shows the uploaded logo');
  // the board API (client-side lists, jobs.js renders assets/logos/<logo>) carries the same logo
  const api = await (await w.fetch(new Request('https://greenjobs.ie/api/jobs?view=board&site=ie&limit=50'))).json();
  const row = api.jobs.find((x) => x.employer === 'Tidal Power Ltd');
  assert.deepEqual([`/assets/logos/${row.logo}`, row.lw, row.lh], [url, 240, 96]);
});

test('logo render: replacing updates the URL everywhere; the old URL 302s to the new one; alt is the escaped name', async () => {
  const w = await world();
  const id = await createCompany(w, { company_name: 'Wind & Wave Co' });
  const first = (await (await upload(w, id, png(240, 96))).json()).logo_url;
  await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ employer: 'Wind & Wave Co' }) }));
  let list = await (await get(w, '/ie/jobs/')).text();
  assert.ok(list.includes(`src="${first}" alt="Wind &amp; Wave Co"`));
  const r = await upload(w, id, jpeg(320, 100));
  const second = (await r.json()).logo_url;
  assert.notEqual(second, first);
  assert.match(second, /-320x100\.jpg$/);
  list = await (await get(w, '/ie/jobs/?v=2')).text();
  assert.ok(list.includes(`src="${second}" alt="Wind &amp; Wave Co" width="320" height="100"`));
  assert.ok(!list.includes(first));
  const emp = await (await get(w, '/ie/employers/wind-wave-co/?v=2')).text();
  assert.ok(emp.includes(`src="${second}"`));
  const old = await get(w, first);
  assert.equal(old.status, 302);
  assert.equal(old.headers.get('Location'), second);
  assert.equal((await get(w, second)).status, 200);
});

test('logo render: legacy import keys never render as an R2 logo; an import re-run never overwrites an uploaded key', async () => {
  const w = await world();
  const id = await createCompany(w);
  w.db.sqlite.prepare("UPDATE employers SET logo_key = 'seed/acme.png' WHERE id = ?1").run(id);
  await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ employer: 'Tidal Power Ltd' }) }));
  assert.ok(!(await (await get(w, '/ie/jobs/')).text()).includes('/assets/logos/r2/'));
  const { logo_key: key } = await (await upload(w, id, png(100, 50))).json();
  const sql = readFileSync(resolve(REPO, 'deliverables/greenjobs_migration_2026-11-06/build/d1/upserts.sql'), 'utf8');
  const upsert = sql.split(/;\s*\n/)[0].replace(/^(--[^\n]*\n|\s*\n)+/, '');
  w.db.sqlite.prepare(upsert).run(id, 'ie', 'console', 'x', 'Tidal Power Ltd (renamed)', 'tidal power', null, null, null, null, 'strategies/ie/logos/old.png', null, '2026-12-10T00:00:00Z');
  assert.equal(logoKey(w, id), key);
});

test('logo routes: production routes send /assets/logos/r2/* on both boards (www and apex) to the Worker; the console offers upload', async () => {
  for (const host of ['www.greenjobs.ie', 'www.greenjobs.co.uk', 'greenjobs.ie', 'greenjobs.co.uk']) {
    assert.ok(WRANGLER.includes(`{ pattern = "${host}/assets/logos/r2/*"`), host);
  }
  const w = await world();
  const html = await (await w.fetch(await adminRequest('GET', '/admin/accounts'))).text();
  assert.match(html, /<input name="logo" type="file" accept="image\/png,image\/jpeg,image\/webp">/);
  assert.match(html, /id="company-logo"/);
  const js = await (await w.fetch(await adminRequest('GET', '/admin/accounts.js'))).text();
  assert.match(js, /\/api\/admin\/employers\/' \+ encodeURIComponent\(employerId\) \+ '\/logo/);
  const found = await (await w.fetch(await adminRequest('GET', '/api/admin/employer-logos?q=tidal'))).json();
  assert.deepEqual(found, { employers: [] });
  const id = await createCompany(w);
  await upload(w, id, png(100, 50));
  const f2 = await (await w.fetch(await adminRequest('GET', '/api/admin/employer-logos?q=tidal'))).json();
  assert.equal(f2.employers[0].id, id);
  assert.match(f2.employers[0].logo_url, /^\/assets\/logos\/r2\/ie\//);
  assert.equal((await w.fetch(await adminRequest('GET', '/api/admin/employer-logos?q=tidal', { claims: { email: 'ciara@tidal-power.example' } }))).status, 403);
});
