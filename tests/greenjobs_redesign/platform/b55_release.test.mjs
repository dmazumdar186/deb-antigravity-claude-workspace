// B5.5 (3 Dec 2026, Keith Molony's decisions A-H plus the staff asks), proven against the real Worker on SQLite-backed
// D1 and an in-memory R2 (no network):
//   1. employer picker + near-match warning   2. logo upload to R2 (employers.logo_key)   3. /go/ click tracking
//   4. per-client report (JSON + CSV)   5/C. banners stay on-site   6/A. company pages list LIVE jobs from D1
//   7/B. 5 sectors + keywords   8/E. job documents   9/F. job reference   10/G. staff create a company + login
//   11/H. multi-region   migration 0015 additive, idempotent and reversible
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { adminRequest, DOC_BYTES, docxBytes, FakeR2, makeWorld, MIGRATIONS_DIR, PDF_BYTES, REPO, SCHEMA_PATH, seedJob, signToken, validJobBody, workerModule } from './helpers.mjs';

const IE = 'greenjobs.ie';
const UA = { 'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) Chrome/131.0' };
const get = (path, headers = UA) => new Request(`https://${IE}${path}`, { headers });
const { slugOf } = await workerModule('routes/board.js');
const { employerSlug } = await workerModule('render/pages.js');
const { sniffImage, LOGO_MAX_BYTES, DOC_MAX_BYTES } = await workerModule('routes/media.js');
const { isNearMatch } = await workerModule('routes/admin.js');

const TS = '2026-11-01T09:00:00Z';
const media = () => new FakeR2();

/** A minimal PNG (signature + IHDR) of w x h: sniffImage reads the type and the dimensions from the header. */
function png(w = 200, h = 80, pad = 64) {
  const b = new Uint8Array(33 + pad);
  b.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52]);
  new DataView(b.buffer).setUint32(16, w);
  new DataView(b.buffer).setUint32(20, h);
  b.set([8, 6, 0, 0, 0], 24);
  return b;
}

async function upload(path, bytes, { email, host = IE, filename } = {}) {
  const headers = new Headers({
    'Cf-Access-Jwt-Assertion': await signToken(email ? { email } : {}),
    Origin: `https://${host}`,
    'Content-Type': 'application/octet-stream',
    'Idempotency-Key': crypto.randomUUID(),
    'CF-Connecting-IP': '198.51.100.7',
  });
  const q = filename ? `?filename=${encodeURIComponent(filename)}` : '';
  return new Request(`https://${host}${path}${q}`, { method: 'POST', headers, body: bytes });
}

function employer(w, id, name, email) {
  w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1,'ie','strategies',?2,?3,?4,?5,?5)`)
    .run(id, id.split(':').pop(), name, name.toLowerCase(), TS);
  if (email) w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?1,?2,'active',NULL,'import',?3,?3)`).run(email, id, TS);
}
const own = (w, jobId, empId) => w.db.sqlite.prepare('UPDATE jobs SET employer_id = ?1 WHERE id = ?2').run(empId, jobId);

test('B5.5 item 1: employer picker search, near-match 409 before a new employer, picking an existing one by id', async () => {
  const w = await makeWorld();
  employer(w, 'ie:strat:emp-sse', 'SSE Airtricity');
  assert.equal(isNearMatch('SSE Airtricity Energy', 'SSE Airtricity'), true);
  assert.equal(isNearMatch('SSE Airtricity Ltd', 'SSE Airtricity'), false, 'the same normalised name is an exact match (reused), not a near one');
  assert.equal(isNearMatch('Ørsted', 'Bord na Móna'), false);
  const s = await (await w.fetch(await adminRequest('GET', '/api/admin/employers?q=airtric&near=1'))).json();
  assert.deepEqual(s.employers.map((e) => e.id), ['ie:strat:emp-sse']);
  const near = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ employer: 'SSE Airtricity Energy' }) }));
  assert.equal(near.status, 409);
  const nj = await near.json();
  assert.equal(nj.error, 'employer_near_match');
  assert.equal(nj.matches[0].id, 'ie:strat:emp-sse');
  assert.equal(w.db.q("SELECT COUNT(*) n FROM employers WHERE name LIKE 'SSE%'")[0].n, 1, 'no duplicate employer written');
  const picked = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ employer: 'SSE Airtricity', employer_id: 'ie:strat:emp-sse' }) }));
  assert.equal(picked.status, 201, await picked.clone().text());
  assert.equal(w.db.q('SELECT employer_id FROM jobs WHERE id = ?1', (await picked.json()).id)[0].employer_id, 'ie:strat:emp-sse');
  const forced = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ employer: 'SSE Airtricity Energy', confirm_new_employer: true }) }));
  assert.equal(forced.status, 201, 'staff confirm: a genuinely new employer is created');
  const foreign = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ employer_id: 'uk:strat:nope' }) }));
  assert.equal(foreign.status, 400, 'an employer id of another site or unknown is refused');
  assert.equal((await w.fetch(await adminRequest('GET', '/api/admin/employers?q=x', { claims: { email: 'someone@example.com' } }))).status, 403);
});

test('B5.5 item 2: logo upload sniffs the bytes (png/jpg/webp, no svg), caps size, scopes employers to their own, shows on the board', async () => {
  const w = await makeWorld({ MEDIA: media(), EMPLOYER_POSTING_ENABLED: '1' });
  employer(w, 'ie:strat:emp-a', 'Alpha Wind', 'hr@alpha.example');
  employer(w, 'ie:strat:emp-b', 'Beta Solar', 'hr@beta.example');
  own(w, seedJob(w, { title: 'Alpha Turbine Tech' }), 'ie:strat:emp-a');
  assert.deepEqual(sniffImage(png(300, 100)), { type: 'image/png', ext: 'png', w: 300, h: 100 });
  const svg = new TextEncoder().encode('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>');
  assert.equal((await w.fetch(await upload('/api/admin/employers/ie%3Astrat%3Aemp-a/logo', svg))).status, 415, 'svg refused');
  assert.equal((await w.fetch(await upload('/api/admin/employers/ie%3Astrat%3Aemp-a/logo', png(10, 10, LOGO_MAX_BYTES)))).status, 413, 'size cap');
  const ok = await w.fetch(await upload('/api/admin/employers/ie%3Astrat%3Aemp-a/logo', png(300, 100)));
  assert.equal(ok.status, 200, await ok.clone().text());
  const j = await ok.json();
  assert.match(j.logo_key, /^media\/logo\/ie\/[a-f0-9]{24}-300x100\.png$/);
  assert.equal(w.db.q("SELECT logo_key FROM employers WHERE id = 'ie:strat:emp-a'")[0].logo_key, j.logo_key);
  const served = await w.fetch(get(j.url));
  assert.equal(served.status, 200);
  assert.equal(served.headers.get('Content-Type'), 'image/png');
  const list = await (await w.fetch(get('/ie/jobs/'))).text();
  assert.ok(list.includes(j.url), 'the board shows the uploaded logo');
  // employer: own logo only (the employer id comes from the session, never the request)
  const mine = await w.fetch(await upload('/api/employer/logo', png(120, 60), { email: 'hr@beta.example' }));
  assert.equal(mine.status, 200, await mine.clone().text());
  assert.equal((await mine.json()).employer_id, 'ie:strat:emp-b');
  assert.equal((await w.fetch(await upload('/api/admin/employers/ie%3Astrat%3Aemp-a/logo', png(), { email: 'hr@beta.example' }))).status, 403, 'an employer cannot reach the staff route');
  assert.equal(w.db.q("SELECT logo_key FROM employers WHERE id = 'ie:strat:emp-a'")[0].logo_key, j.logo_key, 'Alpha untouched');
  const noR2 = await makeWorld();
  employer(noR2, 'ie:strat:emp-a', 'Alpha Wind');
  assert.equal((await noR2.fetch(await upload('/api/admin/employers/ie%3Astrat%3Aemp-a/logo', png()))).status, 503, 'no MEDIA binding: fails loud');
});

test('B5.5 item 3: /go/job counts an apply click and redirects; /go/ad counts and stays on this board; bots and open redirects refused', async () => {
  const w = await makeWorld();
  const link = seedJob(w, { title: 'Ecologist', apply_mode: 'link', apply_url: 'https://ats.example.com/9' });
  const mail = seedJob(w, { title: 'Email Apply Engineer' });
  const r = await w.fetch(get(`/go/job/${slugOf(link)}`));
  assert.equal(r.status, 302);
  assert.equal(r.headers.get('Location'), 'https://ats.example.com/9');
  assert.equal((await w.fetch(get(`/go/job/${slugOf(link)}`, { 'User-Agent': 'Googlebot/2.1' }))).status, 302);
  assert.equal(w.db.q("SELECT n FROM daily_counts WHERE kind = 'apply_click' AND ref = ?1", link)[0].n, 1, 'the bot was not counted');
  assert.equal((await w.fetch(get(`/go/job/${slugOf(mail)}`))).headers.get('Location'), `/ie/jobs/${slugOf(mail)}/`, 'an email-apply job goes to its page');
  assert.equal((await w.fetch(get('/go/job/999999'))).headers.get('Location'), '/ie/jobs/');
  const page = await (await w.fetch(get(`/ie/jobs/${slugOf(link)}/`))).text();
  assert.ok(page.includes(`href="/go/job/${slugOf(link)}"`), 'the job page apply button goes through /go/job');
  employer(w, 'ie:strat:emp-m', 'Mattinson Partnership');
  const ad = await w.fetch(get(`/go/ad/10565?to=${encodeURIComponent('/ie/employers/mattinson-partnership/')}`));
  assert.equal(ad.headers.get('Location'), '/ie/employers/mattinson-partnership/');
  assert.deepEqual(w.db.q("SELECT ref, tag, n FROM daily_counts WHERE kind = 'ad_click'"), [{ ref: '10565', tag: 'mattinson-partnership', n: 1 }]);
  for (const to of ['https://evil.example/', '//evil.example/', '/uk/jobs/', '/ie/admin/', '/ie/employers/', 'javascript:alert(1)']) {
    assert.equal((await w.fetch(get(`/go/ad/10565?to=${encodeURIComponent(to)}`))).headers.get('Location'), '/ie/jobs/', to);
  }
  assert.equal((await w.fetch(get(`/go/ad/1?to=${encodeURIComponent('/ie/employers/nobody-here/')}`))).headers.get('Location'), '/ie/jobs/');
  assert.equal((await w.fetch(new Request(`https://${IE}/go/ad/1`, { method: 'POST', headers: UA }))).status, 405);
});

test('B5.5 item 4: per-client report (views, apply clicks, applications, advert clicks) as JSON and CSV, staff only', async () => {
  const w = await makeWorld();
  employer(w, 'ie:strat:emp-m', 'Mattinson Partnership');
  const a = seedJob(w, { title: 'Ecologist', apply_mode: 'link', apply_url: 'https://ats.example.com/9' });
  own(w, a, 'ie:strat:emp-m');
  w.db.sqlite.prepare("INSERT INTO job_extras (job_id, site, reference, keywords, updated_at) VALUES (?1, 'ie', 'MP-77', NULL, ?2)").run(a, TS);
  await w.fetch(get(`/ie/jobs/${slugOf(a)}/`));
  await w.fetch(get(`/go/job/${slugOf(a)}`));
  await w.fetch(get(`/go/ad/10565?to=${encodeURIComponent('/ie/employers/mattinson-partnership/')}`));
  w.db.sqlite.prepare("INSERT INTO daily_counts (day, site, kind, ref, tag, n) VALUES ('2026-10-01', 'ie', 'view', ?1, '', 50)").run(a);
  const q = '/api/admin/report?employer=ie%3Astrat%3Aemp-m&from=2026-11-01&to=2026-11-30';
  const rep = await (await w.fetch(await adminRequest('GET', q))).json();
  assert.deepEqual(rep.totals, { views: 1, apply_clicks: 1, applications: 0, advert_clicks: 1 }, 'the October views are outside the range');
  assert.equal(rep.jobs[0].reference, 'MP-77');
  const csv = await w.fetch(await adminRequest('GET', q + '&format=csv'));
  assert.equal(csv.headers.get('Content-Type'), 'text/csv; charset=utf-8');
  assert.match(csv.headers.get('Content-Disposition'), /attachment; filename="greenjobs-ie-mattinson-partnership-2026-11-01-to-2026-11-30\.csv"/);
  const raw = new Uint8Array(await csv.arrayBuffer());
  assert.deepEqual([...raw.slice(0, 3)], [0xef, 0xbb, 0xbf], 'UTF-8 BOM (Excel)');
  const body = new TextDecoder().decode(raw);
  assert.ok(body.startsWith('Job,Reference,Status'));
  assert.ok(body.includes('Ecologist,MP-77,live'));
  for (const bad of ['employer=uk%3Astrat%3Aemp-m&from=2026-11-01&to=2026-11-30', 'employer=ie%3Astrat%3Aemp-m&from=2026-11-30&to=2026-11-01',
    'employer=ie%3Astrat%3Aemp-m&from=2025-01-01&to=2026-11-30', 'employer=ie%3Astrat%3Aemp-m&from=2026-11-01&to=2026-11-30&format=xml']) {
    assert.equal((await w.fetch(await adminRequest('GET', `/api/admin/report?${bad}`))).status, 400, bad);
  }
  assert.equal((await w.fetch(await adminRequest('GET', q, { claims: { email: 'someone@example.com' } }))).status, 403);
  assert.equal((await w.fetch(await adminRequest('GET', '/admin/report'))).status, 200);
  assert.match(await (await w.fetch(await adminRequest('GET', '/admin/report.js'))).text(), /format=csv/);
  assert.equal((await w.fetch(await adminRequest('GET', '/admin/report', { claims: { email: 'someone@example.com' } }))).status, 403);
});

test('B5.5 item 6/A: a company page lists the employer\'s LIVE jobs from D1; an employer with none gets a noindexed page', async () => {
  const w = await makeWorld();
  employer(w, 'ie:strat:emp-m', 'Mattinson Partnership');
  employer(w, 'ie:strat:emp-q', 'Quiet Co');
  own(w, seedJob(w, { title: 'Live Ecologist' }), 'ie:strat:emp-m');
  own(w, seedJob(w, { title: 'Closed Ecologist', status: 'closed' }), 'ie:strat:emp-m');
  own(w, seedJob(w, { title: 'Expired Ecologist', closing_at: '2026-11-01T00:00:00Z' }), 'ie:strat:emp-m');
  const r = await w.fetch(get(`/ie/employers/${employerSlug('Mattinson Partnership')}/`));
  assert.equal(r.status, 200);
  const html = await r.text();
  assert.ok(html.includes('Live Ecologist'));
  assert.ok(!html.includes('Closed Ecologist') && !html.includes('Expired Ecologist'));
  const quiet = await w.fetch(get('/ie/employers/quiet-co/'));
  assert.equal(quiet.status, 200);
  assert.match(await quiet.text(), /noindex/);
  assert.equal((await w.fetch(get('/ie/employers/no-such-company/'))).status, 404);
});

test('B5.5 items 7/B + 9/F: 5 sectors, keywords used by search, a job reference shown on the job and searchable in admin', async () => {
  const w = await makeWorld();
  const five = ['Solar energy', 'Wind energy', 'Water & flood', 'Climate & carbon', 'Policy, planning & advisory'];
  const c = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ sectors: five, keywords: 'heatpumps retrofit', reference: 'GJ-REF-42' }) }));
  assert.equal(c.status, 201, await c.clone().text());
  const id = (await c.json()).id;
  assert.equal(JSON.parse(w.db.q('SELECT sectors_json FROM job_facets WHERE job_id = ?1', id)[0].sectors_json).length, 3);
  assert.deepEqual(JSON.parse(w.db.q('SELECT more_sectors_json FROM job_extras WHERE job_id = ?1', id)[0].more_sectors_json), five.slice(3));
  const one = await (await w.fetch(await adminRequest('GET', `/api/admin/jobs/${encodeURIComponent(id)}`))).json();
  assert.deepEqual((one.job || one).sectors, five);
  const six = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ sectors: [...five, 'Solar energy'] }) }));
  assert.equal(six.status, 400);
  const page = await (await w.fetch(get(`/ie/jobs/${slugOf(id)}/`))).text();
  assert.ok(page.includes('GJ-REF-42'), 'reference on the job page');
  const hit = await (await w.fetch(get('/ie/jobs/?q=heatpumps'))).text();
  assert.equal((hit.match(/<article class="row"/g) || []).length, 1, 'keywords are searchable');
  const adm = await (await w.fetch(await adminRequest('GET', '/api/admin/jobs?q=GJ-REF-42'))).json();
  assert.deepEqual(adm.jobs.map((j) => j.id), [id], 'admin search finds the reference');
  assert.equal((await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ reference: 'x'.repeat(61) }) }))).status, 400);
});

test('B5.5 item 8/E: documents (PDF/DOC/DOCX, sniffed, capped, max 5) stored in R2, linked on the job page while live, employer-scoped', async () => {
  const w = await makeWorld({ MEDIA: media(), EMPLOYER_POSTING_ENABLED: '1' });
  employer(w, 'ie:strat:emp-a', 'Alpha Wind', 'hr@alpha.example');
  employer(w, 'ie:strat:emp-b', 'Beta Solar', 'hr@beta.example');
  const id = seedJob(w, { title: 'Alpha Turbine Tech' });
  own(w, id, 'ie:strat:emp-a');
  const path = `/api/admin/jobs/${encodeURIComponent(id)}/attachments`;
  const up = await w.fetch(await upload(path, PDF_BYTES, { filename: 'Job spec <1>.pdf' }));
  assert.equal(up.status, 201, await up.clone().text());
  const a = await up.json();
  assert.equal((await w.fetch(await upload(path, PDF_BYTES, { filename: 'again.pdf' }))).status, 200, 'same bytes: idempotent');
  assert.equal((await w.fetch(await upload(path, new TextEncoder().encode('<html>no</html>'), { filename: 'x.pdf' }))).status, 415);
  assert.equal((await w.fetch(await upload(path, new Uint8Array(DOC_MAX_BYTES + 1), { filename: 'big.pdf' }))).status, 413);
  assert.equal((await w.fetch(await upload(path, DOC_BYTES, { filename: 'old.doc' }))).status, 201);
  assert.equal((await w.fetch(await upload(path, docxBytes(), { filename: 'new.docx' }))).status, 201);
  const page = await (await w.fetch(get(`/ie/jobs/${slugOf(id)}/`))).text();
  assert.ok(page.includes(a.url), 'linked on the job page');
  const file = await w.fetch(get(a.url));
  assert.equal(file.status, 200);
  assert.match(file.headers.get('Content-Disposition'), /^attachment/);
  // employer scope: Beta cannot attach to Alpha's job
  const ePath = `/api/employer/jobs/${encodeURIComponent(id)}/attachments`;
  assert.equal((await w.fetch(await upload(ePath, PDF_BYTES, { email: 'hr@beta.example', filename: 'x.pdf' }))).status >= 403, true);
  assert.equal((await w.fetch(await upload(ePath, docxBytes(), { email: 'hr@alpha.example', filename: 'mine.docx' }))).status, 200, 'same bytes as before: the existing row');
  // closed job: documents stop being served
  w.db.sqlite.prepare("UPDATE jobs SET status = 'closed' WHERE id = ?1").run(id);
  assert.equal((await w.fetch(get(a.url))).status, 404);
  w.db.sqlite.prepare("UPDATE jobs SET status = 'live' WHERE id = ?1").run(id);
  const rm = await w.fetch(await adminRequest('POST', `${path}/${encodeURIComponent(a.id)}/remove`, { body: {} }));
  assert.equal(rm.status, 200);
  assert.equal((await w.fetch(get(a.url))).status, 404, 'a removed document is not served');
});

test('B5.5 item 10/G: staff create a company and its login (dry run first, idempotent, near-match and email guards)', async () => {
  const w = await makeWorld();
  employer(w, 'ie:strat:emp-sse', 'SSE Airtricity');
  const post = (body) => adminRequest('POST', '/api/admin/companies', { body });
  const dry = await (await w.fetch(await post({ name: 'Newco Renewables', email: 'jobs@newco.example' }))).json();
  assert.equal(dry.status, 'would_create');
  assert.equal(w.db.q("SELECT COUNT(*) n FROM employers WHERE name = 'Newco Renewables'")[0].n, 0, 'dry run writes nothing');
  const made = await w.fetch(await post({ name: 'Newco Renewables', email: 'jobs@newco.example', website: 'https://newco.example', apply: true }));
  assert.equal(made.status, 201, await made.clone().text());
  const m = await made.json();
  assert.equal(w.db.q('SELECT status FROM employer_accounts WHERE employer_id = ?1', m.employer_id)[0].status, 'active');
  const again = await (await w.fetch(await post({ name: 'Newco Renewables', email: 'jobs@newco.example', apply: true }))).json();
  assert.equal(again.employer_id, m.employer_id, 'a re-run is a no-op');
  assert.equal(w.db.q("SELECT COUNT(*) n FROM employers WHERE name = 'Newco Renewables'")[0].n, 1);
  assert.equal((await w.fetch(await post({ name: 'SSE Airtricity Energy', apply: true }))).status, 409, 'near match');
  assert.equal((await w.fetch(await post({ name: 'Other Co', email: 'jobs@newco.example', apply: true }))).status, 409, 'email held by another company');
  assert.equal((await w.fetch(await post({ name: 'X Co', website: 'http://plain.example', apply: true }))).status, 400);
  assert.equal((await w.fetch(await adminRequest('POST', '/api/admin/companies', { body: { name: 'Y Co' }, claims: { email: 'jobs@newco.example' } }))).status, 403);
});

test('B5.5 item 11/H: a job with several regions is found under each in the Region filter', async () => {
  const w = await makeWorld();
  const c = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ title: 'Regional Ecologist', region: ['Cork', 'Kerry', 'Galway'] }) }));
  assert.equal(c.status, 201, await c.clone().text());
  const rows = (html) => (html.match(/<article class="row"/g) || []).length;
  for (const r of ['Cork', 'Kerry', 'Galway']) {
    const html = await (await w.fetch(get(`/ie/jobs/?loc=${r}`))).text();
    assert.equal(rows(html), 1, r);
    assert.ok(html.includes('Regional Ecologist'), r);
  }
  assert.equal(rows(await (await w.fetch(get('/ie/jobs/?loc=Donegal'))).text()), 0);
  for (const bad of [['Cork', 'Cork'], ['Cork', 'Atlantis'], ['Cork', 'Kerry', 'Galway', 'Clare', 'Mayo', 'Sligo']]) {
    assert.equal((await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ region: bad }) }))).status, 400, bad.join());
  }
});

test('B5.5 item 5/C: the Worker\'s banner links stay on GreenJobs and go through /go/ad', async () => {
  const w = await makeWorld();
  seedJob(w, { title: 'Any Engineer' });
  const html = await (await w.fetch(get('/ie/jobs/'))).text();
  const ads = [...html.matchAll(/<a class="ad [^"]+" href="([^"]+)"/g)].map((m) => m[1].replaceAll('&amp;', '&'));
  assert.ok(ads.length > 0);
  for (const h of ads) {
    assert.match(h, /^\/go\/ad\/[A-Za-z0-9_.-]+\?to=%2Fie%2F(jobs|employers)%2F/, h);
  }
});

test('B5.5 migration 0015: additive, applies twice cleanly, and the rollback drops exactly its three tables', async () => {
  const db = new DatabaseSync(':memory:');
  db.exec(readFileSync(SCHEMA_PATH, 'utf8'));
  const tables = () => db.prepare("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name").all().map((r) => r.name);
  const before = tables();
  const m = readFileSync(resolve(MIGRATIONS_DIR, '0015_clicks_job_extras_attachments.sql'), 'utf8');
  db.exec(m);
  db.exec(m);
  assert.deepEqual(tables(), before, 'schema.sql already carries 0015; re-running is a no-op');
  db.exec(readFileSync(resolve(REPO, 'deliverables/greenjobs_migration_2026-11-06/build/d1/rollback/0015_down.sql'), 'utf8'));
  assert.deepEqual(before.filter((t) => !tables().includes(t)).sort(), ['daily_counts', 'job_attachments', 'job_extras']);
  db.exec(m);
  assert.deepEqual(tables(), before, 'and it re-applies after the rollback');
  assert.ok(!/\b(DROP|DELETE|ALTER)\b/i.test(m.replace(/--[^\n]*/g, '')), 'additive only');
});
