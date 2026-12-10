// Pre-release proof (10 Dec 2026): what the live site shows for a console company whose production rows are exactly
//   employers: one row per site, source 'console', name 'Arbtech', name_norm 'arbtech', logo_key NULL
//   employer_entitlements: NO row at all
//   jobs: 2 with status 'live' per site, linked by employer_id
// Through the Worker's real request handler (createHandler().fetch, as production routes GET /{site}/employers/ and
// GET /{site}/employers/<slug>/), on the fake D1 the other platform tests use. Synthetic data; no site code changed.
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { REPO, makeWorld, workerModule } from './helpers.mjs';

const { createHandler } = await workerModule('index.js');
const { employerSlug } = await workerModule('render/pages.js');
const { BRAND } = await workerModule('site_assets.gen.js');

const HOSTS = { ie: 'https://greenjobs.ie', uk: 'https://www.greenjobs.co.uk' };
const NAME = 'Arbtech';
const SLUG = employerSlug(NAME);
const LOGO = 'Logo_arbtech.png';
const TS = '2026-11-01T09:00:00Z';
const ANCHOR = '<section class="wrap band--tight" aria-labelledby="h-orgs">';
const ORIGIN_HTML = (path) => `<!doctype html><html><head><title>Employers</title></head><body><main><h1>Employers</h1>${ANCHOR}<h2 id="h-orgs">Clients</h2>static:${path}</section></main></body></html>`;
const TITLES = ['Senior Ecologist', 'Arboricultural Consultant'];

/** The production state above, on both sites. status: the status of the 2 jobs per site. */
async function world(status = 'live') {
  const w = await makeWorld();
  const s = w.db.sqlite;
  for (const site of ['uk', 'ie']) {
    const emp = `${site}:gj:arbtech`;
    s.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, logo_key, created_at, updated_at)
      VALUES (?1, ?2, 'console', 'arbtech', ?3, 'arbtech', NULL, ?4, ?4)`).run(emp, site, NAME, TS);
    TITLES.forEach((title, i) => {
      s.prepare(`INSERT INTO jobs (id, site, source, source_id, employer_id, title, location, job_type, sal_text, sectors_json, summary, description,
        apply_mode, apply_email, apply_url, status, posted_at, closing_at, created_by, created_at, updated_at)
        VALUES (?1, ?2, 'console', ?3, ?4, ?5, 'Chester', 'Permanent', '', '["Ecology"]', 'Survey work.', 'Lead protected species surveys across the region. Plenty of detail here.',
        'email', NULL, NULL, ?6, ?7, '2026-12-31T23:59:59Z', 'console', ?7, ?7)`).run(`${site}:gj:arbtech-job-${i + 1}`, site, `arbtech-job-${i + 1}`, emp, title, status, TS);
    });
  }
  assert.equal(s.prepare('SELECT COUNT(*) AS n FROM employer_entitlements').get().n, 0, 'no entitlement row at all');
  assert.equal(s.prepare(`SELECT COUNT(*) AS n FROM employers WHERE name = 'Arbtech' AND source = 'console' AND logo_key IS NULL`).get().n, 2);
  // The static Pages origin as production serves it: text/html with the employers template's client-wall section.
  const html = createHandler({
    now: () => new Date(w.clock.now),
    originFetch: async (req) => new Response(ORIGIN_HTML(new URL(req.url).pathname), { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8' } }),
  });
  w.page = (site, path) => html.fetch(new Request(`${HOSTS[site]}${path}`), w.env, {});
  return w;
}

const indexRows = (html, site) => [...html.matchAll(new RegExp(`<a class="secrow" href="/${site}/employers/([a-z0-9-]+)/" data-emp="[^"]*"><span><b>([^<]*)</b></span><span>([^<]+)</span></a>`, 'g'))].map((m) => [m[1], m[2], m[3]]);

test('the slug the code yields for "Arbtech" is arbtech, and BRAND maps name_norm arbtech to Logo_arbtech.png on both sites', () => {
  assert.equal(SLUG, 'arbtech');
  for (const site of ['uk', 'ie']) assert.equal(BRAND[site].logo_by_name.arbtech, LOGO, site);
});

for (const site of ['uk', 'ie']) {
  test(`${site} 1: employers index is 200, live-rendered, lists Arbtech with "2 live roles" linking to its page`, async () => {
    const w = await world();
    const r = await w.page(site, `/${site}/employers/`);
    assert.equal(r.status, 200);
    assert.equal(r.headers.get('x-gj-render'), 'worker');
    const h = await r.text();
    assert.match(h, /data-live-employers="1"/);
    assert.ok(h.indexOf('data-live-employers') < h.indexOf(ANCHOR), 'injected before the static client wall');
    assert.deepEqual(indexRows(h, site), [[SLUG, NAME, '2 live roles']]);
    assert.ok(h.includes(`href="/${site}/employers/${SLUG}/"`));
  });

  test(`${site} 2: company page is 200, shows Arbtech, its 2 jobs and the Logo_arbtech.png <img>`, async () => {
    const w = await world();
    const r = await w.page(site, `/${site}/employers/${SLUG}/`);
    assert.equal(r.status, 200);
    assert.equal(r.headers.get('x-gj-render'), 'worker');
    const h = await r.text();
    assert.match(h, /<h1[^>]*>Arbtech<\/h1>/);
    assert.match(h, /<p class="lede">2 live roles on GreenJobs/);
    for (const t of TITLES) assert.ok(h.includes(t), t);
    assert.doesNotMatch(h, /content="noindex">/, 'the 0-job noindex variant does not apply');
    const img = /<img class="emp__logo" src="([^"]+)" alt="Arbtech" width="(\d+)" height="(\d+)"/.exec(h);
    assert.ok(img, 'the employer page carries the logo <img>');
    assert.equal(img[1], `/assets/logos/${LOGO}`);
    assert.deepEqual([Number(img[2]), Number(img[3])], BRAND[site].dims[LOGO]);
  });

  test(`${site} 3 (current behaviour): 2 jobs closed + no entitlement row -> Arbtech is not on the index and its page is 404`, async () => {
    const w = await world('closed');
    const r = await w.page(site, `/${site}/employers/`);
    assert.equal(r.status, 200);
    const h = await r.text();
    assert.deepEqual(indexRows(h, site), []);
    assert.doesNotMatch(h, /Arbtech/);
    assert.doesNotMatch(h, /data-live-employers/, 'no live section when no employer qualifies');
    assert.equal((await w.page(site, `/${site}/employers/${SLUG}/`)).status, 404);
  });

  test(`${site} 4: the home "Employers hiring now" strip (/api/home) carries Arbtech's logo tile`, async () => {
    const w = await world();
    const r = await w.page(site, `/api/home?site=${site}`);
    assert.equal(r.status, 200);
    const j = await r.json();
    assert.equal(j.employers.n, 1);
    assert.ok(j.employers.html.includes(`<a class="emp" href="/${site}/employers/${SLUG}/"><img src="/assets/logos/${LOGO}" alt="Arbtech"`), j.employers.html);
  });
}

test('the logo file the pages point at is in the site sources (the build copies assets/logos into the static output)', () => {
  assert.ok(existsSync(resolve(REPO, 'deliverables/greenjobs_redesign_2026-09-22/src/assets/logos', LOGO)));
});
