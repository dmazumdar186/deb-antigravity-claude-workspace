// F5 (operator, 29 Dec 2026): an employer can add, replace and remove a job description file (PDF or Word, up to 5 MB)
// on their own jobs; visitors download it from the live job page. Real Worker on node:sqlite + the R2 fake (helpers.mjs);
// the last test drives the employer form in Chromium against that Worker (skips when Chromium is not installed).
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { adminRequest, DOC_BYTES, docxBytes, makeWorld, PDF_BYTES, seedJob, signToken, validJobBody, workerModule } from './helpers.mjs';

const TS = '2026-11-01T09:00:00Z';
const HOST = { ie: 'greenjobs.ie', uk: 'greenjobs.co.uk' };
const OWN = 'jobs@own.example';
const OTHER = 'jobs@other.example';
const STAFF = 'keith@greenjobs.ie';
const MB5 = 5 * 1024 * 1024;
const { regionChoices } = await workerModule('facets.js');
const { jobFileKey, jobFileName } = await workerModule('job_file.js');

async function world() {
  const w = await makeWorld({ EMPLOYER_POSTING_ENABLED: '1' });
  for (const s of ['ie', 'uk']) {
    for (const [k, mail] of [['own', OWN], ['other', OTHER]]) {
      w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES (?1, ?2, 'strategies', ?3, ?4, ?3, ?5, ?5)`)
        .run(`${s}:strat:${k}`, s, k, `${k} company`, TS);
      w.db.sqlite.prepare(`INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES (?1, ?2, 'active', NULL, 'import', ?3, ?3)`)
        .run(mail, `${s}:strat:${k}`, TS);
    }
    seedJob(w, { site: s, id: `${s}:strat:9001`, title: 'Wind & Solar "Lead" <b>Engineer</b>' });
    w.db.sqlite.exec(`UPDATE jobs SET employer_id='${s}:strat:own' WHERE id='${s}:strat:9001'`);
  }
  return w;
}

/** A write or read on the file address. `bytes` = the raw upload. */
async function call(w, method, id, tail, who, o = {}) {
  const site = o.site || id.slice(0, 2);
  const api = o.api || 'employer';
  const headers = new Headers({ 'CF-Connecting-IP': '198.51.100.7' });
  if (who) headers.set('Cf-Access-Jwt-Assertion', await signToken({ email: who, ...(o.claims || {}) }));
  if (method !== 'GET') {
    if (o.origin !== null) headers.set('Origin', o.origin || `https://${HOST[site]}`);
    headers.set('Content-Type', o.type || (tail ? 'application/json' : 'application/octet-stream'));
    if (o.idem !== null) headers.set('Idempotency-Key', o.idem || crypto.randomUUID());
    if (o.length) headers.set('Content-Length', String(o.length));
  }
  return w.fetch(new Request(`https://${HOST[site]}/api/${api}/jobs/${o.rawId || encodeURIComponent(id)}/file${tail}`,
    { method, headers, body: method === 'GET' ? undefined : tail ? '{}' : o.bytes, duplex: 'half' }));
}
const upload = (w, id, who, bytes, o = {}) => call(w, 'POST', id, '', who, { ...o, bytes });
const visit = (w, id, init, site = id.slice(0, 2)) => w.fetch(new Request(`https://${HOST[site]}/api/jobs/${encodeURIComponent(id)}/file`, init));
const jobPage = async (w, id) => (await w.fetch(new Request(`https://${HOST[id.slice(0, 2)]}/${id.slice(0, 2)}/jobs/${id.split(':')[2]}/`))).text();
const same = async (res, bytes) => assert.deepEqual(new Uint8Array(await res.arrayBuffer()), bytes);
const files = (w) => [...w.r2.objects.keys()];

for (const s of ['ie', 'uk']) {
  test(`${s}: add, replace and remove by the employer; the public page and download follow`, async () => {
    const w = await world();
    const id = `${s}:strat:9001`;
    const plain = await jobPage(w, id);
    assert.ok(!plain.includes('Download the full job description') && !plain.includes('/file'));
    assert.equal((await visit(w, id)).status, 404);

    const v0 = w.db.q('SELECT version, title, description FROM jobs WHERE id = ?1', id)[0];
    const r = await upload(w, id, OWN, PDF_BYTES);
    assert.equal(r.status, 200);
    assert.deepEqual(await r.json(), { id, version: v0.version + 1, file: { label: 'PDF', size: PDF_BYTES.length } });
    assert.deepEqual(files(w), [`job-files/${s}/strat/9001`]);
    const link = `<p><a href="/api/jobs/${s}%3Astrat%3A9001/file">Download the full job description (PDF)</a></p>`;
    const withFile = await jobPage(w, id);
    assert.ok(withFile.includes(link));
    assert.equal(withFile.replace(link, ''), plain, 'the link is the only change to the page');

    const d = await visit(w, id);
    assert.equal(d.status, 200);
    assert.equal(d.headers.get('Content-Type'), 'application/pdf');
    assert.equal(d.headers.get('Content-Disposition'), 'attachment; filename="wind-solar-lead-b-engineer-b-job-description.pdf"');
    assert.equal(d.headers.get('X-Content-Type-Options'), 'nosniff');
    assert.equal(d.headers.get('Cache-Control'), 'no-store');
    await same(d, PDF_BYTES);
    const h = await visit(w, id, { method: 'HEAD' });
    assert.deepEqual([h.status, h.headers.get('Content-Type'), await h.text()], [200, 'application/pdf', '']);

    const docx = docxBytes();
    assert.equal((await upload(w, id, OWN, docx)).status, 200);
    assert.equal(files(w).length, 1, 'a replacement leaves no old file behind');
    assert.ok((await jobPage(w, id)).includes('Download the full job description (Word)'));
    const d2 = await visit(w, id);
    assert.match(d2.headers.get('Content-Disposition'), /^attachment; filename="[a-z-]+\.docx"$/);
    await same(d2, docx);
    assert.deepEqual((await (await call(w, 'GET', id, '/info', OWN)).json()).file, { label: 'Word', size: docx.length });

    const gone = await call(w, 'POST', id, '/remove', OWN);
    assert.deepEqual(await gone.json(), { id, version: v0.version + 3, file: null });
    assert.deepEqual(files(w), []);
    assert.equal((await visit(w, id)).status, 404);
    assert.equal(await jobPage(w, id), plain);
    assert.deepEqual(w.db.q(`SELECT action, actor, entity FROM audit_log WHERE entity_id = ?1 AND action LIKE 'job.file%' ORDER BY id`, id).map((a) => [a.action, a.actor, a.entity]),
      [['job.file_set_attempt', OWN, 'job'], ['job.file_set', OWN, 'job'],
        ['job.file_set_attempt', OWN, 'job'], ['job.file_set', OWN, 'job'],
        ['job.file_remove_attempt', OWN, 'job'], ['job.file_remove', OWN, 'job']]);
    const after0 = w.db.q('SELECT title, description FROM jobs WHERE id = ?1', id)[0];
    assert.deepEqual([after0.title, after0.description], [v0.title, v0.description]);
  });
}

test('refused: another company, signed out, the other board, unknown job, wrong origin, type or key; nothing is stored', async () => {
  const w = await world();
  const id = 'ie:strat:9001';
  const st = async (p) => (await p).status;
  assert.equal(await st(upload(w, id, OTHER, PDF_BYTES)), 403);
  assert.equal(await st(upload(w, id, null, PDF_BYTES)), 401);
  assert.equal(await st(upload(w, id, 'nobody@nowhere.example', PDF_BYTES)), 403);
  assert.equal(await st(upload(w, 'uk:strat:9001', OWN, PDF_BYTES, { site: 'ie' })), 404);
  assert.equal(await st(upload(w, 'ie:strat:777', OWN, PDF_BYTES)), 404);
  assert.equal(await st(upload(w, id, OWN, PDF_BYTES, { origin: 'https://evil.example' })), 403);
  assert.equal(await st(upload(w, id, OWN, PDF_BYTES, { origin: null })), 403);
  assert.equal(await st(upload(w, id, OWN, PDF_BYTES, { type: 'text/plain' })), 415);
  assert.equal(await st(upload(w, id, OWN, PDF_BYTES, { type: 'application/json' })), 415);
  assert.equal(await st(call(w, 'POST', id, '/remove', OWN, { type: 'application/octet-stream' })), 415);
  assert.equal(await st(upload(w, id, OWN, PDF_BYTES, { idem: null })), 400);
  assert.equal(await st(upload(w, id, OWN, PDF_BYTES, { api: 'admin' })), 403, 'an employer is not staff');
  assert.equal(await st(call(w, 'PUT', id, '', OWN, { type: 'application/json', bytes: '{}' })), 405);
  assert.deepEqual(files(w), []);
  await upload(w, id, OWN, PDF_BYTES);
  for (const tail of ['', '/info']) {
    assert.equal(await st(call(w, 'GET', id, tail, OTHER)), 403);
    assert.equal(await st(call(w, 'GET', id, tail, null)), 401);
  }
  assert.equal(await st(call(w, 'POST', id, '/remove', OTHER)), 403);
  assert.equal(await st(call(w, 'POST', id, '/remove', null)), 401);
  assert.equal(files(w).length, 1);
});

test('refused files: empty, wrong type, disguised, too large (declared or streamed); exactly 5 MB passes', async () => {
  const w = await world();
  const id = 'ie:strat:9001';
  const enc = (t) => new TextEncoder().encode(t);
  const bad = async (bytes, status, error, o) => {
    const r = await upload(w, id, OWN, bytes, o);
    assert.deepEqual([r.status, (await r.json()).error], [status, error]);
  };
  await bad(new Uint8Array(0), 400, 'file_empty');
  await bad(enc('<html><script>alert(1)</script></html>'), 400, 'unsupported_file');
  await bad(enc(' <script>1</script>%PDF-1.7'), 400, 'unsupported_file');
  await bad(new Uint8Array([0x4d, 0x5a, 0x90, 0, 3, 0, 0, 0, 4]), 400, 'unsupported_file'); // a program
  await bad(new Uint8Array([0x89, 0x50, 0x4e, 0x47, 13, 10, 26, 10, 0]), 400, 'unsupported_file'); // a picture
  await bad(new Uint8Array([0x50, 0x4b, 3, 4, ...new Uint8Array(60)]), 400, 'unsupported_file'); // a plain zip
  const big = new Uint8Array(MB5 + 1);
  big.set(PDF_BYTES);
  await bad(big, 413, 'file_too_large');
  let pulled = 0;
  const endless = new ReadableStream({ pull(c) { pulled += 1; c.enqueue(new Uint8Array(1024 * 1024).fill(37)); } });
  await bad(endless, 413, 'file_too_large');
  assert.ok(pulled < 12, `an endless body is cut off early (${pulled} MB read)`);
  await bad(PDF_BYTES, 413, 'file_too_large', { length: MB5 + 1 });
  assert.deepEqual(files(w), []);
  assert.equal(w.db.q('SELECT version FROM jobs WHERE id = ?1', id)[0].version, 1);
  assert.equal((await upload(w, id, OWN, big.slice(0, MB5))).status, 200);
  assert.equal((await upload(w, id, OWN, DOC_BYTES)).status, 200);
  assert.equal((await visit(w, id)).headers.get('Content-Type'), 'application/msword');
});

test('a closed, draft or expired job: not public, still there for the company and staff; back when reopened', async () => {
  const w = await world();
  const id = 'ie:strat:9001';
  await upload(w, id, OWN, PDF_BYTES);
  const set = (sql) => w.db.sqlite.exec(`UPDATE jobs SET ${sql} WHERE id='${id}'`);
  for (const [off, on] of [["status='closed'", "status='live'"], ["status='draft'", "status='live'"], ["closing_at='2026-11-06T23:59:59Z'", "closing_at='2026-12-31T23:59:59Z'"]]) {
    set(off);
    for (const method of ['GET', 'HEAD']) {
      const r = await visit(w, id, { method });
      assert.deepEqual([r.status, r.headers.get('Content-Type'), r.headers.get('Cache-Control')], [404, 'text/plain; charset=utf-8', 'no-store'], off);
    }
    for (const [who, api] of [[OWN, 'employer'], [STAFF, 'employer'], [STAFF, 'admin']]) {
      const r = await call(w, 'GET', id, '', who, { api });
      assert.equal(r.status, 200);
      assert.match(r.headers.get('Content-Disposition'), /^attachment;/);
      await same(r, PDF_BYTES);
    }
    set(on);
    assert.equal((await visit(w, id)).status, 200);
  }
  // the close button and an ordinary edit keep the file; the 410 page does not offer it
  const ver = () => w.db.q('SELECT version FROM jobs WHERE id = ?1', id)[0].version;
  assert.equal((await w.fetch(await adminRequest('PUT', `/api/employer/jobs/${encodeURIComponent(id)}`, { claims: { email: OWN }, body: { version: ver(), summary: 'New summary.' } }))).status, 200);
  assert.equal((await visit(w, id)).status, 200);
  assert.equal((await w.fetch(await adminRequest('POST', `/api/employer/jobs/${encodeURIComponent(id)}/close`, { claims: { email: OWN } }))).status, 200);
  assert.ok(!(await jobPage(w, id)).includes('/file'));
  assert.equal((await visit(w, id)).status, 404);
});

test('the download can never reach a CV, a logo or any key outside its own prefix', async () => {
  const w = await world();
  const secret = new TextEncoder().encode('%PDF-secret');
  for (const k of ['cv/ie/2026/11/x.pdf', 'employer-logos/ie/a.png', 'ie/strat/9001', 'job-files/ie/strat/../../../cv/ie/2026/11/x.pdf', 'job-files/uk/strat/9001']) {
    await w.r2.put(k, secret, { httpMetadata: { contentType: 'application/pdf' } });
  }
  const asked = [];
  for (const m of ['get', 'head']) { const f = w.r2[m].bind(w.r2); w.r2[m] = (k) => { asked.push(k); return f(k); }; }
  for (const raw of ['cv%2Fie%2F2026%2F11%2Fx.pdf', 'ie%3Astrat%3A..%2F..%2F..%2Fcv%2Fie%2F2026%2F11%2Fx.pdf', '..%252F..%252Fcv%252Fie', 'ie:strat:9001%00', 'ie:strat:9001%2F..%2F..', 'employer-logos', 'uk:strat:9001', 'ie:cv:x', '%E0%A4%A']) {
    for (const path of [`/api/jobs/${raw}/file`, `/api/employer/jobs/${raw}/file`]) {
      const r = await w.fetch(new Request(`https://greenjobs.ie${path}`, { headers: { 'Cf-Access-Jwt-Assertion': await signToken({ email: OWN }) } }));
      assert.ok([400, 404].includes(r.status), `${path}: ${r.status}`);
      assert.ok(!(await r.text()).includes('secret'));
    }
    assert.notEqual((await upload(w, 'ie:strat:9001', OWN, PDF_BYTES, { rawId: raw })).status, 200, raw);
  }
  assert.deepEqual(asked.filter((k) => !/^job-files\/ie\/strat\/9001$/.test(k)), []);
  for (const bad of ['cv/ie/x', 'ie:strat:../x', 'ie:strat:a/b', 'fr:gj:1', 'ie:gj:', '', null, undefined, {}]) assert.equal(jobFileKey(bad), null);
  // an object of another type under the job's own key is not served either
  await w.r2.put('job-files/ie/strat/9001', secret, { httpMetadata: { contentType: 'text/html' } });
  assert.equal((await visit(w, 'ie:strat:9001')).status, 404);
  assert.ok(!(await jobPage(w, 'ie:strat:9001')).includes('/file'));
});

test('a repeated request changes nothing; an old upload repeated after a removal does not bring the file back', async () => {
  const w = await world();
  const id = 'ie:strat:9001';
  const idem = crypto.randomUUID();
  const a = await (await upload(w, id, OWN, PDF_BYTES, { idem })).json();
  const b = await (await upload(w, id, OWN, PDF_BYTES, { idem })).json();
  assert.deepEqual([b.replayed, b.version, b.file.label], [true, a.version, 'PDF']);
  assert.equal(w.db.q(`SELECT COUNT(*) AS n FROM audit_log WHERE entity_id = ?1 AND action = 'job.file_set'`, id)[0].n, 1);
  await call(w, 'POST', id, '/remove', OWN);
  assert.equal((await (await upload(w, id, OWN, PDF_BYTES, { idem })).json()).file, null);
  assert.deepEqual(files(w), []);
});

test('staff: a file on a cross-posted job goes to both boards; an employer changes only their own copy; service tokens refused', async () => {
  const w = await world();
  const body = validJobBody({ sites: ['ie', 'uk'], region_by_site: { ie: regionChoices('ie')[0], uk: regionChoices('uk')[0] }, workplace: 'office' });
  delete body.region;
  const made = await (await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body }))).json();
  const [ie, uk] = ['ie', 'uk'].map((s) => made.ids.find((x) => x.startsWith(s)));
  assert.equal((await upload(w, ie, STAFF, PDF_BYTES, { api: 'admin' })).status, 200);
  assert.equal((await visit(w, ie)).status, 200);
  assert.equal((await visit(w, uk)).status, 200);
  assert.equal((await call(w, 'POST', uk, '/remove', STAFF, { api: 'admin', site: 'ie' })).status, 200, 'staff may name either board\'s job');
  assert.deepEqual(files(w), []);
  await upload(w, uk, STAFF, PDF_BYTES, { api: 'admin' });
  w.db.sqlite.exec(`UPDATE jobs SET employer_id='ie:strat:own' WHERE id='${ie}'`);
  assert.equal((await call(w, 'POST', ie, '/remove', OWN)).status, 200);
  assert.deepEqual(files(w), [jobFileKey(uk)]);
  const svc = 'smoke-token.access';
  w.env.ACCESS_SERVICE_TOKEN_IDS = svc;
  const token = { api: 'admin', claims: { email: undefined, sub: '', common_name: svc } };
  for (const r of [await upload(w, ie, 'x', PDF_BYTES, token), await call(w, 'POST', uk, '/remove', 'x', { ...token, site: 'ie' }), await call(w, 'GET', uk, '', 'x', { ...token, site: 'ie' })]) {
    assert.deepEqual([r.status, await r.text()], [403, '{"error":"forbidden"}']);
  }
  assert.deepEqual(files(w), [jobFileKey(uk)]);
});

test('storage down: the page still shows, without the link; the upload and download say so and a retry works', async () => {
  const w = await world();
  const id = 'ie:strat:9001';
  await upload(w, id, OWN, PDF_BYTES);
  const { head, get, put } = w.r2;
  const fail = async () => { throw new Error('down'); };
  Object.assign(w.r2, { head: fail, get: fail, put: fail });
  const page = await jobPage(w, id);
  assert.ok(page.includes('Lead the design of onshore wind farms') && !page.includes('/file'));
  assert.equal((await visit(w, id)).status, 503);
  const idem = crypto.randomUUID();
  assert.equal((await upload(w, id, OWN, docxBytes(), { idem })).status, 503);
  Object.assign(w.r2, { head: () => new Promise(() => {}) });
  assert.ok(!(await jobPage(w, id)).includes('/file'), 'a store that never answers does not hold the page');
  Object.assign(w.r2, { head, get, put });
  assert.equal((await upload(w, id, OWN, docxBytes(), { idem })).status, 200);
  assert.ok((await jobPage(w, id)).includes('(Word)'));
});

test('the database fails: before the file is stored nothing changes; after it the attempt is on record and a retry completes', async () => {
  const w = await world();
  const id = 'ie:strat:9001';
  const rows = () => w.db.q(`SELECT action FROM audit_log WHERE entity_id = ?1 AND action LIKE 'job.file%' ORDER BY id`, id).map((r) => r.action);
  const { batch } = w.env.DB;
  const failOn = (nth) => { let n = 0; w.env.DB.batch = function b(...a) { n += 1; if (n === nth) throw new Error('down'); return batch.apply(this, a); }; };
  const idem = crypto.randomUUID();
  failOn(1);
  assert.equal((await upload(w, id, OWN, PDF_BYTES, { idem })).status, 503);
  assert.deepEqual([files(w), rows()], [[], []]);
  failOn(2);
  assert.equal((await upload(w, id, OWN, PDF_BYTES, { idem })).status, 503);
  assert.deepEqual([files(w), rows()], [[jobFileKey(id)], ['job.file_set_attempt']]);
  w.env.DB.batch = batch;
  const done = await upload(w, id, OWN, PDF_BYTES, { idem });
  assert.equal(done.status, 200);
  assert.deepEqual(rows(), ['job.file_set_attempt', 'job.file_set']);
  const rm = crypto.randomUUID();
  failOn(2);
  assert.equal((await call(w, 'POST', id, '/remove', OWN, { idem: rm })).status, 503);
  assert.deepEqual([files(w), rows().at(-1)], [[], 'job.file_remove_attempt']);
  w.env.DB.batch = batch;
  assert.equal((await call(w, 'POST', id, '/remove', OWN, { idem: rm })).status, 200);
  assert.equal(rows().at(-1), 'job.file_remove');
});

test('through the edge cache: a file added or removed in another data centre shows within 30 seconds', async (t) => {
  const real = globalThis.caches;
  const noCache = () => { if (real === undefined) delete globalThis.caches; else globalThis.caches = real; };
  t.after(noCache);
  const w = await world();
  const id = 'ie:strat:9001';
  const kept = new Map(); // keeps an entry for its s-maxage on the test clock, as FakeCache in edge_cache_b12
  const hits = [];
  const cache = {
    async match(k) { const e = kept.get(k.url); if (!e || w.clock.now.getTime() >= e.until) return undefined; hits.push(k.url); return new Response(e.body, e); },
    async put(k, res) {
      const age = Number((/(?:s-maxage|max-age)=(\d+)/.exec(res.headers.get('Cache-Control') || '') || [0, 0])[1]);
      kept.set(k.url, { body: await res.arrayBuffer(), status: res.status, headers: [...res.headers], until: w.clock.now.getTime() + age * 1000 });
    },
    async delete(k) { return kept.delete(k.url); },
  };
  const has = async () => {
    globalThis.caches = { default: cache };
    const jobs = [];
    const res = await w.handler.fetch(new Request('https://greenjobs.ie/ie/jobs/9001/'), w.env, { waitUntil: (p) => jobs.push(p) });
    await Promise.all(jobs);
    noCache(); // the writes below run without this cache, so nothing is purged from it
    assert.equal(res.status, 200);
    return (await res.text()).includes('Download the full job description (PDF)');
  };
  assert.deepEqual([await has(), await has()], [false, false]);
  assert.ok(hits.length > 0, 'the second view came from the cache');
  await upload(w, id, OWN, PDF_BYTES);
  assert.equal(await has(), false, 'still the cached page: the cache is really in use');
  w.advance(30000);
  assert.equal(await has(), true);
  await call(w, 'POST', id, '/remove', OWN);
  w.advance(30000);
  assert.equal(await has(), false);
});

test('the job list looks up no files, and the saved name is always plain', async () => {
  const w = await world();
  let heads = 0;
  w.r2.head = async () => { heads += 1; return null; };
  await w.fetch(new Request('https://greenjobs.ie/ie/jobs/'));
  await w.fetch(await adminRequest('GET', '/api/employer/jobs', { claims: { email: OWN } }));
  assert.equal(heads, 0);
  assert.equal(jobFileName('Ingénieur "éolien"\r\nSet-Cookie: x', 'pdf'), 'ingenieur-eolien-set-cookie-x-job-description.pdf');
  assert.equal(jobFileName('風力', 'doc'), 'job-description.doc');
  assert.ok(jobFileName('a'.repeat(500), 'pdf').length < 90);
});

const require = createRequire(import.meta.url);
let browser = null;
for (const mod of ['playwright', '/opt/node-tools/node_modules/playwright', '/opt/node22/lib/node_modules/playwright']) {
  try { browser = await require(mod).chromium.launch({ args: ['--no-sandbox', '--disable-gpu'] }); break; } catch { /* next */ }
}
after(async () => { if (browser) await browser.close(); });

test('employer form in Chromium: post with a file, see it on Edit, replace, remove, copy without it, true errors', { skip: browser ? false : 'Chromium not available' }, async () => {
  const w = await world();
  w.db.sqlite.exec(`INSERT INTO employer_entitlements (employer_id, site, pending, source, version, created_at, updated_at) VALUES ('ie:strat:own', 'ie', 0, 'import', 1, '${TS}', '${TS}')`);
  const page = await (await browser.newContext()).newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('dialog', (d) => d.accept());
  await page.route('**/*', async (route) => {
    const q = route.request();
    const headers = new Headers(await q.allHeaders());
    headers.set('Cf-Access-Jwt-Assertion', await signToken({ email: OWN }));
    const res = await w.rawFetch(new Request(q.url(), { method: q.method(), headers, body: q.postDataBuffer() || undefined }));
    await route.fulfill({ status: res.status, headers: Object.fromEntries(res.headers), body: Buffer.from(await res.arrayBuffer()) });
  });
  await page.goto('https://greenjobs.ie/employer/');
  const label = page.getByLabel('Job description file (PDF or Word, up to 5 MB)');
  assert.equal(await label.count(), 1);
  assert.equal(await page.locator('#jd-now').isVisible(), false);
  assert.equal(await page.locator('input[type=file]').count(), 1, 'no logo control for employers');
  const msg = async (re) => {
    try { await page.waitForFunction((s) => new RegExp(s).test(document.getElementById('msg').textContent), re.source, { timeout: 8000 }); } catch {
      const bad = await page.$$eval('#job-form :invalid', (e) => e.map((x) => x.name || x.id));
      assert.fail(`expected ${re}, the page says "${await page.textContent('#msg')}"; invalid fields: ${bad.join(', ') || 'none'}`);
    }
  };
  const save = async () => { // the last answer is cleared first, so msg() can only match this Save's own
    await page.evaluate(() => { document.getElementById('msg').textContent = ''; });
    await page.click('#job-form button[type=submit]');
  };
  const pick = (name, buffer) => label.setInputFiles({ name, mimeType: 'application/octet-stream', buffer: Buffer.from(buffer) });
  const row = (title) => page.locator('#jobs tr', { hasText: title }).first();
  const title = 'Grid Connection Manager';
  const form = page.locator('#job-form');
  await form.locator('[name=title]').fill(title);
  await form.locator('[name=employer]').fill('own company');
  await form.locator('[name=location]').fill('Cork');
  await form.locator('[name=region_ie]').selectOption({ index: 1 });
  await form.locator('[name=workplace]').selectOption({ index: 1 });
  await form.locator('[name=sector1]').selectOption({ index: 1 });
  await page.locator('#desc-editor').fill('Manage grid connections from application to energisation, with full detail in the file.');
  await form.locator('[name=closing]').fill('2026-12-15');
  await pick('notes.txt', PDF_BYTES);
  await save();
  await msg(/^Not saved: it is not a PDF or Word file/);
  assert.equal(w.db.q('SELECT COUNT(*) AS n FROM jobs WHERE title = ?1', title)[0].n, 0);
  await pick('spec.pdf', PDF_BYTES);
  await save();
  await msg(/^Saved\. It is on the public board/);
  const id = w.db.q('SELECT id FROM jobs WHERE title = ?1', title)[0].id;
  assert.deepEqual(files(w), [jobFileKey(id)]);
  assert.equal(await label.inputValue(), '', 'the choice is cleared after Save');

  await row(title).getByRole('button', { name: 'Edit' }).click();
  await page.waitForSelector('#jd-now:visible');
  assert.match(await page.textContent('#jd-text'), /^Current file: PDF, 1 KB\. Choose another file to replace it\.$/);
  assert.equal(await page.getAttribute('#jd-open', 'href'), `/api/employer/jobs/${encodeURIComponent(id)}/file`);
  if (process.env.F5_SHOT) await page.locator('#jd-now').locator('xpath=..').screenshot({ path: process.env.F5_SHOT });
  await pick('spec.docx', docxBytes());
  await save();
  await msg(/^Saved\. It is on the public board/);
  assert.match(w.r2.objects.get(jobFileKey(id)).httpMetadata.contentType, /wordprocessingml/);

  // a file that only claims to be a PDF: the job is saved, and the message says the file was not added
  await row(title).getByRole('button', { name: 'Edit' }).click();
  await page.waitForSelector('#jd-now:visible');
  await pick('fake.pdf', Buffer.from('<html>'));
  await save();
  await msg(/^The job is saved, but the file was not added: it is not a PDF or Word file/);
  assert.match(w.r2.objects.get(jobFileKey(id)).httpMetadata.contentType, /wordprocessingml/);

  // Copy starts without the file; remove, then Save in the same form still works
  await row(title).getByRole('button', { name: 'Copy' }).click();
  await page.waitForTimeout(100);
  assert.equal(await page.locator('#jd-now').isVisible(), false);
  await row(title).getByRole('button', { name: 'Edit' }).click();
  await page.waitForSelector('#jd-now:visible');
  await page.click('#jd-remove');
  await msg(/^File removed\.$/);
  assert.equal(await page.locator('#jd-now').isVisible(), false);
  assert.deepEqual(files(w), []);
  await save();
  await msg(/^Saved\. It is on the public board/);
  assert.deepEqual(errors, []);
});
