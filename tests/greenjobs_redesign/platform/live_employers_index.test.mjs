// F25 (GRE-INT-154, 10 Dec 2026): a company staff create in the console was missing from /{site}/employers/ (a static
// build snapshot) and from the home page (Latest roles and the employer strip) until the next rebuild, and its own
// page was a 404 until it posted a job. The Worker now injects a live employers list into the static index, serves an
// approved console company with no live job as a noindex page, and answers GET /api/home for live.js. Synthetic data.
import test from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const { createHandler } = await workerModule('index.js');
const KEY = 'test-account-signing-key-0123456789abcdef';
const IE = 'https://greenjobs.ie';
const ANCHOR = '<section class="wrap band--tight" aria-labelledby="h-orgs">';
const ORIGIN_HTML = (path) => `<!doctype html><html><head><title>Employers</title></head><body><main><h1>Employers</h1>${ANCHOR}<h2 id="h-orgs">Clients</h2>static:${path}</section></main></body></html>`;
const ip = { 'CF-Connecting-IP': '203.0.113.81' };
const json = { 'Content-Type': 'application/json', Accept: 'application/json', Origin: IE, ...ip };

async function world() {
  const w = await makeWorld({
    ACCOUNTS_ENABLED: '1', ACCOUNT_SIGNING_KEY: KEY, EMPLOYER_POSTING_ENABLED: '1',
    DRY_RUN: '0', LIVE_CONFIRM: 'send-applications', ACCESS_SERVICE_TOKEN_IDS: 'svc-smoke.access',
  });
  // The static Pages origin as production serves it: text/html with the employers template's client-wall section.
  const html = createHandler({
    now: () => new Date(w.clock.now),
    originFetch: async (req) => new Response(ORIGIN_HTML(new URL(req.url).pathname), { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8' } }),
  });
  w.page = (path, init = {}) => html.fetch(new Request(`${IE}${path}`, init), w.env, {});
  return w;
}

const createCompany = async (w, name, email) => {
  const r = await w.fetch(await adminRequest('POST', '/api/admin/accounts/create-company', {
    body: { company_name: name, website: `${email.split('@')[1]}`, contact_name: 'Ciara Walsh', contact_email: email, phone: '+353 21 123 4567', job_credits: 2, ticket: 'GJ-954' },
  }));
  assert.equal(r.status, 201, await r.clone().text());
  return r.json();
};

async function postAsContact(w, email, title) {
  assert.equal((await w.fetch(new Request(`${IE}/ie/account/sign-in`, { method: 'POST', body: JSON.stringify({ email }), headers: json }))).status, 200);
  const mail = [...w.mail.calls].reverse().find((c) => /verify\?t=/.test(c.payload.text || ''));
  const t = decodeURIComponent(/verify\?t=([^\s]+)/.exec(mail.payload.text)[1]);
  const v = await w.fetch(new Request(`${IE}/ie/account/verify`, { method: 'POST', body: JSON.stringify({ t }), headers: json }));
  const cookie = (v.headers.get('Set-Cookie') || '').split(';')[0];
  const p = await w.fetch(new Request(`${IE}/api/employer/jobs`, {
    method: 'POST',
    body: JSON.stringify({ title, location: 'Cork', description: 'Analyse tidal resource data for projects in Munster.', sectors: ['Wind energy'], status: 'live', closing: '2026-12-20' }),
    headers: { Cookie: cookie, Origin: IE, 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID(), ...ip },
  }));
  assert.equal(p.status, 201, await p.clone().text());
}

/** The live section's rows: slug -> label, in page order. */
const indexRows = (html) => [...html.matchAll(/<a class="secrow" href="\/ie\/employers\/([a-z0-9-]+)\/" data-emp="[^"]*"><span><b>[^<]*<\/b><\/span><span>([^<]+)<\/span><\/a>/g)].map((m) => [m[1], m[2]]);
const ledeCount = (html) => Number(/<p class="lede">(\d+) live roles? on GreenJobs/.exec(html)?.[1] ?? NaN);

test('F25 A/E/F: a staff-created company with 0 jobs gets a noindex page and is listed after the hiring employers; once it posts, both counts match', async () => {
  const w = await world();
  seedJob(w, { site: 'ie', employer: 'Zeta Wind Ltd' });
  seedJob(w, { site: 'ie', employer: 'Zeta Wind Ltd' });
  await createCompany(w, 'Tidal Power Ltd', 'ciara@tidal-power.example');

  const page = await w.page('/ie/employers/tidal-power-ltd/');
  assert.equal(page.status, 200, 'an approved console company with no live job is a page, not a 404');
  assert.equal(page.headers.get('x-gj-render'), 'worker');
  const ph = await page.text();
  assert.match(ph, /<h1[^>]*>Tidal Power Ltd<\/h1>/);
  assert.match(ph, /No open roles right now/);
  assert.match(ph, /<meta name="robots" content="noindex">/);
  assert.match(ph, /href="\/ie\/jobs\/(index\.html)?"/, 'links to the jobs page');

  const ix = await w.page('/ie/employers/');
  assert.equal(ix.status, 200);
  assert.equal(ix.headers.get('x-gj-render'), 'worker');
  const ih = await ix.text();
  assert.ok(ih.indexOf('data-live-employers') < ih.indexOf(ANCHOR), 'injected before the client wall');
  assert.match(ih, /static:\/ie\/employers\//, 'the static page (and its client wall) is kept');
  assert.deepEqual(indexRows(ih), [['zeta-wind-ltd', '2 live roles'], ['tidal-power-ltd', 'No open roles right now']]);
  assert.equal(ledeCount(await (await w.page('/ie/employers/zeta-wind-ltd/')).text()), 2);
  assert.deepEqual(indexRows(await (await w.page('/ie/employers/index.html')).text()).map((r) => r[0]), ['zeta-wind-ltd', 'tidal-power-ltd']);

  await postAsContact(w, 'ciara@tidal-power.example', 'Tidal Analyst');
  const after = await (await w.page('/ie/employers/tidal-power-ltd/')).text();
  assert.equal(ledeCount(after), 1);
  assert.doesNotMatch(after, /content="noindex">/, 'the noindex variant is only for the 0-job page');
  const rows = new Map(indexRows(await (await w.page('/ie/employers/')).text()));
  assert.equal(rows.get('tidal-power-ltd'), '1 live role', 'index count = employer page count');
});

test('F25 E/F: a non-console employer with 0 live jobs and a pending self-registration stay 404 and unlisted; the list is site-scoped', async () => {
  const w = await world();
  seedJob(w, { site: 'ie', employer: 'Old Co', status: 'closed' });
  seedJob(w, { site: 'uk', employer: 'Brit Solar Ltd' });
  const s = w.db.sqlite;
  const T = '2026-11-01T09:00:00Z';
  s.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at) VALUES ('ie:gj:pending-1', 'ie', 'console', 'pending-1', 'Pending Co', 'pending co', ?1, ?1)`).run(T);
  s.prepare(`INSERT INTO employer_entitlements (employer_id, site, pending, source, created_at, updated_at) VALUES ('ie:gj:pending-1', 'ie', 1, 'console', ?1, ?1)`).run(T);
  await createCompany(w, 'Tidal Power Ltd', 'ciara@tidal-power.example');
  for (const slug of ['old-co', 'pending-co']) assert.equal((await w.page(`/ie/employers/${slug}/`)).status, 404, slug);
  assert.deepEqual(indexRows(await (await w.page('/ie/employers/')).text()).map((r) => r[0]), ['tidal-power-ltd']);
  const uk = await w.fetch(new Request('https://www.greenjobs.co.uk/uk/employers/'));
  assert.equal(await uk.text(), 'origin:/uk/employers/', 'a non-HTML origin answer passes through untouched');
});

test('F25: an employer name with markup is escaped on the index, the home strip and Latest roles', async () => {
  const w = await world();
  seedJob(w, { site: 'ie', employer: '<script>alert(1)</script> Ltd', title: '<img src=x onerror=alert(2)>' });
  const ih = await (await w.page('/ie/employers/')).text();
  assert.ok(!ih.includes('<script>alert(1)'), 'no raw script on the index');
  assert.match(ih, /&lt;script&gt;alert\(1\)&lt;\/script&gt; Ltd/);
  const h = await (await w.fetch(new Request(`${IE}/api/home?site=ie`))).json();
  for (const part of [h.latest.html, h.employers.html]) {
    assert.ok(!/<script>|<img src=x/.test(part), part);
  }
  assert.match(h.latest.html, /&lt;img src=x onerror=alert\(2\)&gt;/);
});

test('F25 A: D1 down -> the employers index serves the static copy (no-store); a loop guard answers 503', async () => {
  const w = await world();
  w.env.DB = { prepare() { throw new Error('D1_ERROR: down'); } };
  const orig = console.error;
  const errs = [];
  console.error = (...a) => errs.push(a.join(' '));
  try {
    const r = await w.page('/ie/employers/');
    assert.equal(r.status, 200);
    assert.equal(r.headers.get('x-gj-render'), 'static-fallback');
    assert.equal(r.headers.get('cache-control'), 'no-store');
    const body = await r.text();
    assert.match(body, /static:\/ie\/employers\//);
    assert.doesNotMatch(body, /data-live-employers/);
    assert.ok(errs.length > 0, 'logged, not silent');
  } finally {
    console.error = orig;
  }
  assert.equal((await w.page('/ie/employers/', { headers: { 'x-gj-fallback': '1' } })).status, 503);
});

test('F25 B/G: a console company job posted after the build shows in /api/home Latest roles and the hiring strip, newest first', async () => {
  const w = await world();
  seedJob(w, { site: 'ie', employer: 'Zeta Wind Ltd', posted_at: '2026-10-01T09:00:00Z' });
  const before = await (await w.fetch(new Request(`${IE}/api/home?site=ie`))).json();
  assert.ok(!before.employers.html.includes('tidal-power-ltd'));
  await createCompany(w, 'Tidal Power Ltd', 'ciara@tidal-power.example');
  await postAsContact(w, 'ciara@tidal-power.example', 'Tidal Analyst');
  const r = await w.fetch(new Request(`${IE}/api/home?site=ie`));
  assert.equal(r.status, 200);
  const h = await r.json();
  assert.equal(h.site, 'ie');
  assert.equal(h.latest.ids.length, 2);
  const slug = h.latest.ids[0];
  assert.match(h.latest.html, new RegExp(`<a href="/ie/jobs/${slug}/">Tidal Analyst</a>`), 'newest first, linking to its job page');
  assert.match(h.employers.html, /<a class="emp[^"]*" href="\/ie\/employers\/tidal-power-ltd\/"/);
  assert.equal(h.employers.n, 2);
});

