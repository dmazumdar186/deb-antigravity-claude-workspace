// P0 9 Dec 2026: employer pages, SEO landing pages and the home "Latest roles" block were served from the static
// build snapshot (wrangler.toml [env.production] had no /{ed}/employers/* or landing routes, so Pages answered and
// employerRoute was unreachable; landings had no Worker renderer). Live: uk/chm-recruit 404 with 1 live job,
// uk/gaia-talent 1 of 43, /uk/sustainability-jobs-uk/ 5 of 8. These tests pin every count to an independent D1
// count, the edge cases (HEAD, slashes, unknown slug, cross-site, 0 jobs), the D1-failure static fallback, and that
// no home "Latest roles" link survives live.js for a closed or expired job.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { REPO, makeWorld, seedJob, workerModule } from './helpers.mjs';

const require = createRequire(import.meta.url);
const LIVE_JS = require(resolve(REPO, 'deliverables/greenjobs_redesign_2026-09-22/src/js/live.js'));
const WRANGLER = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');
const { LANDINGS, LANDING_LOC } = await workerModule('site_assets.gen.js');

const HOST = { ie: 'https://www.greenjobs.ie', uk: 'https://www.greenjobs.co.uk' };
const AT = '2026-11-07T10:00:00Z'; // helpers NOW
const get = (w, url, init = {}) => w.fetch(new Request(url, init));
// Independent of the Worker's employerSlug: written from the rule (lower case, runs of other characters -> '-').
const slugify = (s) => s.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean).join('-');
const strip = (id) => id.split(':')[2];

/** Live jobs per employer name, counted in SQL (not through liveJobs). */
function sqlEmployerCounts(w, site) {
  return w.db.sqlite.prepare(`SELECT e.name AS name, COUNT(*) AS n FROM jobs j JOIN employers e ON e.id = j.employer_id
    WHERE j.site = ?1 AND j.status = 'live' AND (j.closing_at IS NULL OR j.closing_at > ?2) GROUP BY e.name`).all(site, AT);
}
const ledeCount = (html) => {
  const m = /<p class="lede">(\d+) live roles? on GreenJobs/.exec(html);
  return m ? Number(m[1]) : null;
};

function facet(w, id, { sectors = [], regions = [], loc = 'ie' } = {}) {
  w.db.sqlite.prepare(`INSERT INTO job_facets (job_id, sectors_json, regions_json, loc_class, taxonomy_version, set_by, updated_at)
    VALUES (?1, ?2, ?3, ?4, 1, 'import', 't')`).run(id, JSON.stringify(sectors), JSON.stringify(regions), loc);
}

/** A board with closed, expired and draft noise around the live jobs of several employers on both sites. */
async function board(env = {}) {
  const w = await makeWorld(env);
  const ids = { live: [], dead: [] };
  const add = (o, live = true) => (live ? ids.live : ids.dead).push(seedJob(w, o));
  for (let i = 0; i < 3; i++) add({ site: 'ie', employer: 'Gaia Talent' });
  add({ site: 'ie', employer: 'Gaia Talent', status: 'closed' }, false);
  add({ site: 'ie', employer: 'Gaia Talent', closing_at: '2026-11-06T23:59:59Z' }, false); // expired yesterday
  add({ site: 'ie', employer: 'Natural Resources Wales (NRW)' });
  add({ site: 'ie', employer: 'Natural Resources Wales (NRW)', status: 'draft' }, false);
  add({ site: 'ie', employer: 'RES', closing_at: null });
  for (let i = 0; i < 4; i++) add({ site: 'uk', employer: 'Gaia Talent' });
  add({ site: 'uk', employer: 'Gaia Talent', status: 'closed' }, false);
  add({ site: 'uk', employer: 'R.E.S. Group Ltd' });
  add({ site: 'uk', employer: 'Old Co', closing_at: '2026-10-01' }, false); // 0 live jobs, no profile
  return { w, ids };
}

test('P0: every employer with >= 1 live job has a 200 page whose count equals the D1 count (both boards)', async () => {
  const { w } = await board();
  let checked = 0;
  for (const site of ['ie', 'uk']) {
    const rows = sqlEmployerCounts(w, site);
    assert.ok(rows.length >= 2, `${site}: fixture has live employers`);
    for (const { name, n } of rows) {
      const res = await get(w, `${HOST[site]}/${site}/employers/${slugify(name)}/`);
      assert.equal(res.status, 200, `${site}/${slugify(name)} with ${n} live job(s) must never 404`);
      assert.equal(res.headers.get('x-gj-render'), 'worker');
      assert.equal(ledeCount(await res.text()), n, `${site}/${slugify(name)}: page count = D1 count`);
      checked++;
    }
  }
  assert.equal(checked, 5);
  const gone = await get(w, `${HOST.uk}/uk/employers/old-co/`);
  assert.equal(gone.status, 404, '0 live jobs and no profile: 404 (unchanged behaviour)');
});

test('P0: a chm-recruit-like console employer behind 5,000 older Strategies employers still gets its page', async () => {
  const w = await makeWorld();
  const ins = w.db.sqlite.prepare(`INSERT INTO employers (id, site, source, source_id, name, name_norm, created_at, updated_at)
    VALUES (?1, 'uk', 'strategies', ?2, ?3, ?4, 't', 't')`);
  w.db.sqlite.exec('BEGIN');
  for (let i = 0; i < 5000; i++) ins.run(`uk:strat:fill${i}`, `fill${i}`, `Filler Employer ${i}`, `filler employer ${i}`);
  w.db.sqlite.exec('COMMIT');
  const id = seedJob(w, { site: 'uk', employer: 'CHM Recruit', title: 'Ecologist' });
  const emp = w.db.q('SELECT employer_id FROM jobs WHERE id = ?1', id)[0].employer_id;
  w.db.sqlite.prepare(`UPDATE employers SET source = 'console', source_id = 'c1' WHERE id = ?1`).run(emp);
  const res = await get(w, `${HOST.uk}/uk/employers/chm-recruit/`);
  assert.equal(res.status, 200);
  const html = await res.text();
  assert.equal(ledeCount(html), 1);
  assert.match(html, /CHM Recruit/);
  assert.match(html, new RegExp(`/uk/jobs/${strip(id)}/`), 'the live job is linked');
});

// A2 staging-gj 10 Dec: /ie/employers/department-of-housing-local-government-and-heritage-dhlgh/ was a 522. The route
// bound a 59-char LIKE pattern (one % per slug word) and D1 caps LIKE patterns at 50 bytes ("LIKE or GLOB pattern too
// complex"). node:sqlite has no such cap, so this test enforces D1's: any LIKE pattern over 50 chars throws, as D1 does.
test('P0: the DHLGH employer (8 words, 59-char old pattern) and a 9-word 61-char name get 200 pages and no LIKE pattern over 50 chars is built', async () => {
  const w = await makeWorld();
  const NAME = 'Department of Housing, Local Government and Heritage (DHLGH)';
  const slug = slugify(NAME);
  assert.equal(slug.split('-').length, 8, 'the real staging name has 8 slug words');
  assert.equal(`%${slug.split('-').join('%')}%`.length, 59, 'the old code built a 59-char pattern for it (> 50: D1 rejects)');
  const patterns = [];
  const prepare = w.db.prepare.bind(w.db);
  w.db.prepare = (sql) => {
    const st = prepare(sql);
    if (!/\bLIKE\b/i.test(sql)) return st;
    const bind = st.bind.bind(st);
    st.bind = (...params) => {
      for (const p of params) {
        if (typeof p !== 'string' || !p.includes('%')) continue;
        patterns.push(p);
        if (p.length > 50) throw new Error(`D1_ERROR: LIKE or GLOB pattern too complex: SQLITE_ERROR (${p.length} chars)`);
      }
      return bind(...params);
    };
    return st;
  };
  // A same-prefix decoy that the 3-word prefilter also matches: the exact-slug filter must still exclude it.
  seedJob(w, { site: 'ie', employer: 'Department of Housing Ireland', title: 'Decoy' });
  const id = seedJob(w, { site: 'ie', employer: NAME, title: 'Senior Ecologist' });
  const res = await get(w, `${HOST.ie}/ie/employers/${slug}/`);
  assert.equal(res.status, 200, 'DHLGH page must be 200, not a 522 static fallback');
  assert.equal(res.headers.get('x-gj-render'), 'worker');
  const html = await res.text();
  assert.equal(ledeCount(html), 1, 'decoy with the same first 3 words is not counted');
  assert.match(html, new RegExp(`/ie/jobs/${strip(id)}/`), 'the live job is linked');
  // 9-word, 61-character name (the brief's case): also 200, also <= 50.
  const NINE = 'Department of Agriculture, Food and the Marine Ireland (DAFM)';
  assert.equal(NINE.length, 61);
  assert.equal(slugify(NINE).split('-').length, 9);
  const id9 = seedJob(w, { site: 'ie', employer: NINE, title: 'Farm Advisor' });
  const res9 = await get(w, `${HOST.ie}/ie/employers/${slugify(NINE)}/`);
  assert.equal(res9.status, 200, '9-word employer page must be 200');
  const html9 = await res9.text();
  assert.equal(ledeCount(html9), 1);
  assert.match(html9, new RegExp(`/ie/jobs/${strip(id9)}/`));
  assert.ok(patterns.length >= 2, 'both employer lookups bound a LIKE pattern (guard actually ran)');
  for (const p of patterns) assert.ok(p.length <= 50, `LIKE pattern ${p.length} chars > 50: ${p}`);
  // Long first words: still capped at 50.
  const { employerLikePattern } = await workerModule('routes/board.js');
  const long = employerLikePattern(`${'a'.repeat(40)}-${'b'.repeat(40)}-${'c'.repeat(40)}-d`);
  assert.ok(long.length <= 50 && long.startsWith('%') && long.endsWith('%'), long);
  assert.equal(employerLikePattern(slug), '%department%of%housing%');
});

test('P0: 0-job employer with a profile keeps its 200 page; unknown slug is 404', async () => {
  const w = await makeWorld();
  const id = seedJob(w, { site: 'ie', employer: 'Quiet Ecology Ltd', status: 'closed' });
  const emp = w.db.q('SELECT employer_id FROM jobs WHERE id = ?1', id)[0].employer_id;
  w.db.sqlite.prepare(`INSERT INTO employer_profiles (employer_id, profile_text, source, updated_at) VALUES (?1, 'We restore bogs.', 'import', 't')`).run(emp);
  const res = await get(w, `${HOST.ie}/ie/employers/quiet-ecology-ltd/`);
  assert.equal(res.status, 200);
  assert.match(await res.text(), /No live roles on GreenJobs/);
  assert.equal((await get(w, `${HOST.ie}/ie/employers/no-such-employer/`)).status, 404);
});

test('P0: employer HEAD, no-slash 301, index.html form, cross-site 301', async () => {
  const { w } = await board({ CANONICAL_ORIGIN_IE: HOST.ie, CANONICAL_ORIGIN_UK: HOST.uk });
  const head = await get(w, `${HOST.ie}/ie/employers/gaia-talent/`, { method: 'HEAD' });
  assert.equal(head.status, 200, 'HEAD answers like GET (the runtime drops the body, as for job pages)');
  assert.match(head.headers.get('content-type'), /text\/html/);
  const bare = await get(w, `${HOST.ie}/ie/employers/gaia-talent`, { redirect: 'manual' });
  assert.equal(bare.status, 301);
  assert.equal(new URL(bare.headers.get('location'), HOST.ie).pathname, '/ie/employers/gaia-talent/');
  const ix = await get(w, `${HOST.ie}/ie/employers/gaia-talent/index.html`);
  assert.equal(ix.status, 200);
  assert.equal(ledeCount(await ix.text()), 3);
  const cross = await get(w, `${HOST.ie}/uk/employers/gaia-talent/`, { redirect: 'manual' });
  assert.equal(cross.status, 301);
  assert.equal(cross.headers.get('location'), `${HOST.uk}/uk/employers/gaia-talent/`);
});

/** Landing jobs counted in SQL from the facets: live, in the edition's location pool, matching sector or region. */
function sqlLandingCount(w, site, spec) {
  const pool = LANDING_LOC[site];
  const match = spec.kind === 'sector'
    ? `EXISTS (SELECT 1 FROM json_each(f.sectors_json) s WHERE s.value IN (${spec.sectors.map(() => '?').join(',')}))`
    : `EXISTS (SELECT 1 FROM json_each(f.regions_json) r WHERE r.value = ?)`;
  const args = spec.kind === 'sector' ? spec.sectors : [spec.region];
  return w.db.sqlite.prepare(`SELECT COUNT(*) AS n FROM jobs j JOIN job_facets f ON f.job_id = j.id
    WHERE j.site = ? AND j.status = 'live' AND (j.closing_at IS NULL OR j.closing_at > ?)
    AND f.loc_class IN (${pool.map(() => '?').join(',')}) AND ${match}`).get(site, AT, ...pool, ...args).n;
}

test('P1: landing page counts equal the D1 facet count; off-pool, closed and expired jobs are not counted', async () => {
  const w = await makeWorld();
  const spec = (site, slug) => LANDINGS[site].find((l) => l.slug === slug);
  const sus = spec('uk', 'sustainability-jobs-uk');
  const eco = spec('uk', 'ecology-jobs-uk');
  const ren = spec('ie', 'renewable-energy-jobs-ireland');
  const dub = spec('ie', 'environmental-jobs-dublin');
  const put = (o, f) => facet(w, seedJob(w, o), f);
  for (let i = 0; i < 8; i++) put({ site: 'uk', employer: `Sus ${i % 3}` }, { sectors: [sus.sectors[i % sus.sectors.length]], loc: 'uk' });
  put({ site: 'uk', status: 'closed' }, { sectors: [sus.sectors[0]], loc: 'uk' });
  put({ site: 'uk', closing_at: '2026-11-01' }, { sectors: [sus.sectors[0]], loc: 'uk' });
  put({ site: 'uk' }, { sectors: [sus.sectors[0]], loc: 'ie' }); // off the UK pool
  for (let i = 0; i < 19; i++) put({ site: 'uk', employer: 'Eco Co' }, { sectors: [eco.sectors[0]], loc: i % 2 ? 'ni' : 'remote' });
  for (let i = 0; i < 7; i++) put({ site: 'ie', employer: 'Wind Co' }, { sectors: [ren.sectors[i % ren.sectors.length]], regions: i < 2 ? ['Dublin'] : ['Cork'], loc: 'ie' });
  put({ site: 'ie', status: 'closed' }, { sectors: [ren.sectors[0]], regions: ['Dublin'], loc: 'ie' });
  const expect = { 'uk/sustainability-jobs-uk': 8, 'uk/ecology-jobs-uk': 19, 'ie/renewable-energy-jobs-ireland': 7, 'ie/environmental-jobs-dublin': 2 };
  for (const [path, want] of Object.entries(expect)) {
    const [site, slug] = path.split('/');
    const n = sqlLandingCount(w, site, spec(site, slug));
    assert.equal(n, want, `${path}: fixture SQL count`);
    const res = await get(w, `${HOST[site]}/${path}/`);
    assert.equal(res.status, 200, path);
    assert.equal(res.headers.get('x-gj-render'), 'worker');
    assert.match(res.headers.get('cache-control'), /s-maxage=300/);
    const html = await res.text();
    assert.equal(Number(/id="h-landing-roles">(\d+) live roles?</.exec(html)?.[1]), n, `${path}: heading count = D1`);
    assert.match(html, new RegExp(`Open these ${n} roles? in the full search`));
    const links = new Set([...html.matchAll(new RegExp(`/${site}/jobs/([^/"]+)/`, 'g'))].map((m) => m[1]));
    assert.equal(links.size, n, `${path}: one link per live role`);
  }
  assert.ok(dub, 'region landing exists');
  // index.html form and HEAD
  assert.equal((await get(w, `${HOST.uk}/uk/sustainability-jobs-uk/index.html`)).status, 200);
  assert.equal((await get(w, `${HOST.uk}/uk/sustainability-jobs-uk/`, { method: 'HEAD' })).status, 200);
  // 0 matching jobs: 404, never an empty page (build_site builds none either)
  assert.equal((await get(w, `${HOST.ie}/ie/sustainability-jobs-ireland/`)).status, 404);
  // no slash: 301 to the slash form; an unknown slug is not claimed
  const bare = await get(w, `${HOST.uk}/uk/ecology-jobs-uk`, { redirect: 'manual' });
  assert.equal(bare.status, 301);
  assert.equal(new URL(bare.headers.get('location'), HOST.uk).pathname, '/uk/ecology-jobs-uk/');
  assert.notEqual((await get(w, `${HOST.uk}/uk/not-a-landing/`)).headers.get('x-gj-render'), 'worker');
});

test('P1: landing cross-site request 301s to the other edition', async () => {
  const w = await makeWorld({ CANONICAL_ORIGIN_IE: HOST.ie, CANONICAL_ORIGIN_UK: HOST.uk });
  const res = await get(w, `${HOST.ie}/uk/ecology-jobs-uk/?x=1`, { redirect: 'manual' });
  assert.equal(res.status, 301);
  assert.equal(res.headers.get('location'), `${HOST.uk}/uk/ecology-jobs-uk/?x=1`);
});

test('P0 fallback: D1 down -> employer and landing pages serve the static copy (no-store); a loop guard answers 503', async () => {
  const { w } = await board();
  w.env.DB = { prepare() { throw new Error('D1_ERROR: down'); } };
  const errs = [];
  const orig = console.error;
  console.error = (...a) => errs.push(a.join(' '));
  try {
    for (const path of ['/ie/employers/gaia-talent/', '/uk/sustainability-jobs-uk/']) {
      const host = path.startsWith('/ie/') ? HOST.ie : HOST.uk;
      const res = await get(w, `${host}${path}`);
      assert.equal(res.status, 200, path);
      assert.equal(res.headers.get('x-gj-render'), 'static-fallback');
      assert.equal(res.headers.get('cache-control'), 'no-store', 'a fallback is never edge-cached');
      assert.equal(await res.text(), `origin:${path}`);
    }
    assert.ok(errs.some((e) => /static fallback/.test(e)), 'the failure is logged, not silent');
    const job = await get(w, `${HOST.ie}/ie/jobs/1001/`);
    assert.notEqual(job.headers.get('x-gj-render'), 'static-fallback', 'job pages keep their own error path');
  } finally {
    console.error = orig;
  }
  const loop = await get(w, `${HOST.ie}/ie/employers/gaia-talent/`, { headers: { 'x-gj-fallback': '1' } });
  assert.equal(loop.status, 503);
  assert.equal(loop.headers.get('cache-control'), 'no-store');
  const overview = await get(w, `${HOST.uk}/uk/employers/`);
  assert.equal(await overview.text(), 'origin:/uk/employers/', 'the employers overview stays static');
});

test('P0 routes: production wrangler routes send every employer and landing path to the Worker (www + apex)', () => {
  const start = WRANGLER.indexOf('[env.production]');
  const routes = WRANGLER.slice(WRANGLER.indexOf('routes = [', start), WRANGLER.indexOf('\n]', WRANGLER.indexOf('routes = [', start)));
  const zone = { ie: 'greenjobs.ie', uk: 'greenjobs.co.uk' };
  for (const site of ['ie', 'uk']) {
    const paths = ['employers', ...LANDINGS[site].map((l) => l.slug)];
    assert.equal(LANDINGS[site].length, 4);
    for (const host of [`www.${zone[site]}`, zone[site]]) {
      for (const p of paths) {
        assert.ok(routes.includes(`{ pattern = "${host}/${site}/${p}/*", zone_name = "${zone[site]}" }`), `${host}/${site}/${p}/* routed`);
      }
    }
  }
});

test('P0 home "Latest roles": after live.js, no home link points to a closed or expired job in the fixture D1', async () => {
  const { w, ids } = await board();
  for (const site of ['ie', 'uk']) {
    const stats = await (await get(w, `${HOST[site]}/api/stats?site=${site}`)).json();
    const sqlLive = new Set(w.db.sqlite.prepare(`SELECT id FROM jobs WHERE site = ?1 AND status = 'live' AND (closing_at IS NULL OR closing_at > ?2)`)
      .all(site, AT).map((r) => strip(r.id)));
    assert.deepEqual(new Set(stats.live_ids), sqlLive, `${site}: live_ids = D1 live set`);
    // The static home as the last build left it: every row was live at build time (build_site.home_row markup).
    const built = [...ids.live, ...ids.dead].filter((id) => id.startsWith(`${site}:`)).map(strip);
    const rows = built.map((slug) => ({
      slug,
      parentNode: null,
      getAttribute: (k) => (k === 'data-id' ? slug : null),
      querySelector: (q) => (q === 'a[href]' ? { getAttribute: () => `../${site}/jobs/${slug}/` } : null),
    }));
    const kept = [...rows];
    const parent = { removeChild: (el) => kept.splice(kept.indexOf(el), 1) };
    rows.forEach((r) => { r.parentNode = parent; });
    const doc = { querySelectorAll: (q) => (q === '.list--home [data-id]' ? kept.slice() : []) };
    const dead = built.filter((s) => !sqlLive.has(s));
    assert.ok(dead.length >= 1, `${site}: fixture has a closed or expired home row`);
    assert.equal(LIVE_JS.dropNotLive(doc, stats.live_ids), dead.length);
    assert.deepEqual(kept.map((r) => r.slug).sort(), built.filter((s) => sqlLive.has(s)).sort(), `${site}: only live jobs stay linked`);
  }
});
