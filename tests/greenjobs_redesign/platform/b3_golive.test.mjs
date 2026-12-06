// B3 (go-live 3 Dec 2026): QA defects reproduced on B2 d6cde833, each fix proven here.
//   D1   the employer posting page (the staff console pointed at /api/employer) creates AND edits with the exact
//        body console.js sends (workplace, featured, sites, region_by_site); Edit keeps apply email / salary / region
//   D2   an employer cannot set featured through PUT (free Featured); the console's checkbox does not break the save
//   D3   a staff cross-post's two copies share one uuid; edit (shared fields, own region), close and reopen reach both;
//        a stale version on the edited row is still 409 and the twin is untouched
//   D4   "View live" links are absolute to each copy's own board (CANONICAL_ORIGIN_<SITE>)
//   F04  a signed-out browser GET /employer/ (expiry reminder link) redirects to sign-in; API callers keep JSON 401

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, validJobBody, workerModule } from './helpers.mjs';

const TS = '2026-11-01T09:00:00Z';
const CHM = 'ie:strat:emp-chm';
const EMP = 'jobs@chm.example';
const as = (e, o = {}) => ({ ...o, claims: { email: e } });
const { regionChoices } = await workerModule('facets.js');
const IE_REGION = regionChoices('ie')[0];
const UK_REGION = regionChoices('uk')[0];

async function employerWorld(env = {}) {
  const w = await makeWorld({ EMPLOYER_POSTING_ENABLED: '1', ...env });
  w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1,'ie','strategies','emp-chm','CHM Recruit','chm recruit',?2,?2)`).run(CHM, TS);
  w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?1,?2,'active',NULL,'import',?3,?3)`).run(EMP, CHM, TS);
  return w;
}

/** Exactly what console.js submits on create (no id): every field, blanks included. */
const consoleCreateBody = (o = {}) => ({
  ...validJobBody({ employer: 'CHM Recruit' }), workplace: 'hybrid', period: '', apply_mode: 'email', apply_email: 'hr@chm.example', apply_url: '',
  sal_min: 50000, sal_max: 60000, featured: false, sites: ['ie'], region_by_site: { ie: IE_REGION }, ...o,
});
/** Exactly what console.js submits on Edit after fill(j) from the list row. */
function consoleEditBody(j, over = {}) {
  const b = {};
  for (const k of ['title', 'employer', 'location', 'description', 'summary', 'closing', 'apply_mode', 'sal_text', 'status', 'job_type', 'workplace', 'period']) {
    const v = j[k] == null ? '' : String(j[k]);
    if (v !== '') b[k] = v;
  }
  b.sal_min = j.sal_min == null ? null : Number(j.sal_min);
  b.sal_max = j.sal_max == null ? null : Number(j.sal_max);
  b.sectors = j.sectors || [];
  b.apply_email = j.apply_email || '';
  b.apply_url = j.apply_url || '';
  b.featured = Boolean(j.featured);
  b.region = j.region;
  for (const k of ['summary', 'job_type', 'sal_text', 'period']) if (!(k in b)) b[k] = '';
  b.version = j.version;
  return { ...b, ...over };
}

test('D1: employer create with the exact console body succeeds and stores workplace + region as admin does', async () => {
  const w = await employerWorld();
  const r = await w.fetch(await adminRequest('POST', '/api/employer/jobs', as(EMP, { body: consoleCreateBody() })));
  assert.equal(r.status, 201, await r.clone().text());
  const { id } = await r.json();
  const f = w.db.q(`SELECT workplace, regions_json FROM job_facets WHERE job_id = '${id}'`)[0];
  assert.equal(f.workplace, 'hybrid');
  assert.deepEqual(JSON.parse(f.regions_json), [IE_REGION]);
  assert.equal(w.db.q(`SELECT region FROM jobs WHERE id = '${id}'`)[0].region, IE_REGION);
  assert.equal(w.db.q(`SELECT COUNT(*) AS n FROM job_flags WHERE job_id = '${id}'`)[0].n, 0, 'featured checkbox ignored');
});

test('D1: an employer may not cross-post to the other site; a bad workplace is a 400 like admin', async () => {
  const w = await employerWorld();
  let r = await w.fetch(await adminRequest('POST', '/api/employer/jobs', as(EMP, { body: consoleCreateBody({ sites: ['ie', 'uk'], region_by_site: { ie: IE_REGION, uk: UK_REGION } }) })));
  assert.equal(r.status, 400);
  assert.deepEqual((await r.json()).fields, ['sites']);
  r = await w.fetch(await adminRequest('POST', '/api/employer/jobs', as(EMP, { body: consoleCreateBody({ workplace: 'onsite' }) })));
  assert.equal(r.status, 400);
  assert.deepEqual((await r.json()).fields, ['workplace']);
});

test('D1: employer Edit with the exact console body (from the list row) keeps apply email, salary and region', async () => {
  const w = await employerWorld();
  let r = await w.fetch(await adminRequest('POST', '/api/employer/jobs', as(EMP, { body: consoleCreateBody() })));
  const { id } = await r.json();
  r = await w.fetch(await adminRequest('GET', '/api/employer/jobs', as(EMP)));
  const j = (await r.json()).jobs.find((x) => x.id === id);
  assert.equal(j.apply_email, 'hr@chm.example');
  assert.equal(j.region, IE_REGION);
  assert.equal(j.workplace, 'hybrid');
  r = await w.fetch(await adminRequest('PUT', `/api/employer/jobs/${encodeURIComponent(id)}`, as(EMP, { body: consoleEditBody(j, { title: 'Senior Solar PV Project Manager' }) })));
  assert.equal(r.status, 200, await r.clone().text());
  const row = w.db.q(`SELECT title, apply_email, sal_min, sal_max, region, employer_id FROM jobs WHERE id = '${id}'`)[0];
  assert.deepEqual({ ...row }, { title: 'Senior Solar PV Project Manager', apply_email: 'hr@chm.example', sal_min: 50000, sal_max: 60000, region: IE_REGION, employer_id: CHM });
});

test('D2: employer PUT featured:true does not feature the job; console body with featured works; no ledger row', async () => {
  const w = await employerWorld();
  let r = await w.fetch(await adminRequest('POST', '/api/employer/jobs', as(EMP, { body: validJobBody({ employer: 'CHM Recruit', region: 'Dublin' }) })));
  const { id } = await r.json();
  r = await w.fetch(await adminRequest('PUT', `/api/employer/jobs/${encodeURIComponent(id)}`, as(EMP, { body: { version: 1, featured: true } })));
  assert.equal(r.status, 200);
  assert.equal(w.db.q(`SELECT COUNT(*) AS n FROM job_flags WHERE job_id = '${id}' AND featured = 1`)[0].n, 0, 'no free Featured');
  assert.equal(w.db.q("SELECT COUNT(*) AS n FROM employer_entitlement_ledger WHERE kind = 'featured'")[0].n, 0);
  // an employer edit cannot move the job to another employer row either
  r = await w.fetch(await adminRequest('PUT', `/api/employer/jobs/${encodeURIComponent(id)}`, as(EMP, { body: { version: 2, employer: 'Someone Else Ltd' } })));
  assert.equal(r.status, 200);
  assert.equal(w.db.q(`SELECT employer_id FROM jobs WHERE id = '${id}'`)[0].employer_id, CHM);
  // the employer page shows the featured checkbox disabled and only its own site
  r = await w.fetch(await adminRequest('GET', '/employer/', as(EMP)));
  const html = await r.text();
  assert.match(html, /name="featured" value="1" disabled/);
  assert.match(html, /disabled name="site_uk"/);
});

test('D2: staff still set featured through the admin console', async () => {
  const w = await employerWorld();
  let r = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ region: IE_REGION }) }));
  const { id } = await r.json();
  r = await w.fetch(await adminRequest('PUT', `/api/admin/jobs/${encodeURIComponent(id)}`, { body: { version: 1, featured: true } }));
  assert.equal(r.status, 200);
  assert.equal(w.db.q(`SELECT featured FROM job_flags WHERE job_id = '${id}'`)[0].featured, 1);
});

async function crossPost(w, over = {}, host = undefined) {
  const r = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { host, body: { ...validJobBody(), workplace: 'office', sites: ['ie', 'uk'], region_by_site: { ie: IE_REGION, uk: UK_REGION }, ...over } }));
  assert.equal(r.status, 201, await r.clone().text());
  return (await r.json()).ids;
}

test('D3: a cross-post creates twins sharing one uuid; a one-site post keeps its B2 id', async () => {
  const w = await employerWorld();
  const [ie, uk] = await crossPost(w);
  assert.equal(ie.split(':')[2], uk.split(':')[2]);
  assert.ok(ie.startsWith('ie:gj:') && uk.startsWith('uk:gj:'));
  const { uuidFromSeed } = await workerModule('util.js');
  const key = crypto.randomUUID();
  const r = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { idem: key, body: validJobBody({ region: IE_REGION }) }));
  assert.equal((await r.json()).id, `ie:gj:${await uuidFromSeed(`job.create|ie|${key}`)}`);
});

test('D3: edit applies shared fields to both copies, region and location stay per site, both View-live links returned', async () => {
  const w = await employerWorld({ CANONICAL_ORIGIN_IE: 'https://www.greenjobs.ie', CANONICAL_ORIGIN_UK: 'https://www.greenjobs.co.uk' });
  const [ie, uk] = await crossPost(w, {}, 'www.greenjobs.ie');
  const r = await w.fetch(await adminRequest('PUT', `/api/admin/jobs/${encodeURIComponent(ie)}`, {
    host: 'www.greenjobs.ie', body: { version: 1, title: 'Lead Solar Engineer', sal_text: 'Competitive', job_type: 'Contract', workplace: 'remote', closing: '2026-12-20', region: regionChoices('ie')[1] },
  }));
  assert.equal(r.status, 200, await r.clone().text());
  const body = await r.json();
  assert.deepEqual(body.urls, [`https://www.greenjobs.ie/ie/jobs/gj-${ie.split(':')[2]}/`, `https://www.greenjobs.co.uk/uk/jobs/gj-${uk.split(':')[2]}/`]);
  const rows = Object.fromEntries(w.db.q(`SELECT id, title, sal_text, job_type, region, location, closing_at, version, currency FROM jobs WHERE id IN ('${ie}','${uk}')`).map((x) => [x.id, x]));
  for (const id of [ie, uk]) {
    assert.equal(rows[id].title, 'Lead Solar Engineer');
    assert.equal(rows[id].sal_text, 'Competitive');
    assert.equal(rows[id].job_type, 'Contract');
    assert.equal(rows[id].closing_at, '2026-12-20T23:59:59Z');
    assert.equal(rows[id].version, 2);
  }
  assert.equal(rows[ie].region, regionChoices('ie')[1]);
  assert.equal(rows[uk].region, UK_REGION, 'twin keeps its own region');
  assert.equal(rows[uk].currency, 'GBP', 'twin keeps its own currency');
  const fx = w.db.q(`SELECT workplace, regions_json FROM job_facets WHERE job_id = '${uk}'`)[0];
  assert.equal(fx.workplace, 'remote');
  assert.deepEqual(JSON.parse(fx.regions_json), [UK_REGION]);
  assert.equal(w.db.q(`SELECT COUNT(*) AS n FROM audit_log WHERE action = 'job.update' AND entity_id IN ('${ie}','${uk}')`)[0].n, 2);
});

test('D3: a stale version on the edited row is 409 and the twin is untouched', async () => {
  const w = await employerWorld();
  const [ie, uk] = await crossPost(w);
  let r = await w.fetch(await adminRequest('PUT', `/api/admin/jobs/${encodeURIComponent(uk)}`, { host: 'greenjobs.co.uk', body: { version: 1, title: 'First edit wins' } }));
  assert.equal(r.status, 200);
  r = await w.fetch(await adminRequest('PUT', `/api/admin/jobs/${encodeURIComponent(uk)}`, { host: 'greenjobs.co.uk', body: { version: 1, title: 'Stale edit' } }));
  assert.equal(r.status, 409);
  const t = w.db.q(`SELECT id, title, version FROM jobs WHERE id IN ('${ie}','${uk}') ORDER BY id`);
  assert.deepEqual(t.map((x) => [x.title, x.version]), [['First edit wins', 2], ['First edit wins', 2]]);
});

test('D3: close and reopen reach both copies from either host; old unlinked rows behave as before', async () => {
  const w = await employerWorld();
  const [ie, uk] = await crossPost(w);
  let r = await w.fetch(await adminRequest('POST', `/api/admin/jobs/${encodeURIComponent(ie)}/close`, {}));
  assert.equal(r.status, 200);
  assert.deepEqual(w.db.q(`SELECT status FROM jobs WHERE id IN ('${ie}','${uk}')`).map((x) => x.status), ['closed', 'closed']);
  const v = w.db.q(`SELECT version FROM jobs WHERE id = '${uk}'`)[0].version;
  r = await w.fetch(await adminRequest('PUT', `/api/admin/jobs/${encodeURIComponent(uk)}`, { host: 'greenjobs.co.uk', body: { version: v, status: 'live' } }));
  assert.equal(r.status, 200, await r.clone().text());
  assert.equal((await r.json()).urls.length, 2);
  assert.deepEqual(w.db.q(`SELECT status, closed_at FROM jobs WHERE id IN ('${ie}','${uk}')`).map((x) => [x.status, x.closed_at]), [['live', null], ['live', null]]);
  // a B2-style pair (different uuids) is not linked: closing one leaves the other
  const ts = TS;
  for (const [id, s] of [['ie:gj:11111111-1111-4111-8111-111111111111', 'ie'], ['uk:gj:22222222-2222-4222-8222-222222222222', 'uk']]) {
    w.db.sqlite.prepare(`INSERT INTO jobs (id, site, source, employer_id, title, location, description, apply_mode, status, posted_at, created_by, created_at, updated_at)
      VALUES (?1, ?2, 'console', NULL, 'Old pair', 'Cork', 'An old console job posted to both sites under B2.', 'email', 'live', ?3, 'staff', ?3, ?3)`).run(id, s, ts);
  }
  r = await w.fetch(await adminRequest('POST', '/api/admin/jobs/ie%3Agj%3A11111111-1111-4111-8111-111111111111/close', {}));
  assert.equal(r.status, 200);
  assert.equal(w.db.q("SELECT status FROM jobs WHERE id = 'uk:gj:22222222-2222-4222-8222-222222222222'")[0].status, 'live');
});

test('D4: console list links are absolute to each copy\'s own board; unset origin stays relative', async () => {
  const w = await employerWorld({ CANONICAL_ORIGIN_IE: 'https://www.greenjobs.ie', CANONICAL_ORIGIN_UK: 'https://www.greenjobs.co.uk' });
  const [, uk] = await crossPost(w, {}, 'www.greenjobs.ie');
  const r = await w.fetch(await adminRequest('GET', '/api/admin/jobs', { host: 'www.greenjobs.co.uk' }));
  const j = (await r.json()).jobs.find((x) => x.id === uk);
  assert.equal(j.url, `https://www.greenjobs.co.uk/uk/jobs/gj-${uk.split(':')[2]}/`);
  const w2 = await employerWorld();
  const [ie2] = await crossPost(w2);
  const r2 = await w2.fetch(await adminRequest('GET', '/api/admin/jobs'));
  assert.equal((await r2.json()).jobs.find((x) => x.id === ie2).url, `/ie/jobs/gj-${ie2.split(':')[2]}/`);
});

test('F04: signed-out browser GET /employer/ redirects to sign-in; API and fetch callers keep JSON 401', async () => {
  const w = await employerWorld({ ACCOUNTS_ENABLED: '1', CANONICAL_ORIGIN_IE: 'https://www.greenjobs.ie' });
  const browser = new Request('https://www.greenjobs.ie/employer/', { headers: { Accept: 'text/html,application/xhtml+xml,*/*;q=0.8' } });
  let r = await w.fetch(browser);
  assert.equal(r.status, 302);
  assert.equal(r.headers.get('Location'), 'https://www.greenjobs.ie/ie/account/');
  r = await w.fetch(new Request('https://www.greenjobs.ie/api/employer/jobs', { headers: { Accept: 'text/html' } }));
  assert.equal(r.status, 401);
  assert.equal((await r.json()).error, 'unauthenticated');
  r = await w.fetch(new Request('https://www.greenjobs.ie/employer/', { headers: { Accept: 'application/json' } }));
  assert.equal(r.status, 401);
});
