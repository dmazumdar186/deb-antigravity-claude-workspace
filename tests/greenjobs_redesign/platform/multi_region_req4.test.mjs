// Request 4 (Rashieda, Dec 2026), the parts H21 left open: the location class of a multi-region job does not depend
// on the order the regions were ticked; /api/jobs and the export carry every region (legacy `region` unchanged); the
// import route stores a repeated region once; the console explains the 10-region cap and the 3-sector cap.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, validJobBody, workerModule } from './helpers.mjs';

const { regionChoices, locClassFor, locClassForRegions } = await workerModule('facets.js');
const { jobRegions, toJobsJson } = await workerModule('routes/public.js');
const { consoleAsset } = await workerModule('routes/console.js');
const { TAXONOMY } = await workerModule('render/lib.js');
const IE = regionChoices('ie');
const UK = regionChoices('uk');
const IE_NONE = IE.at(-2);
const UK_NONE = UK.at(-2);
const UK_ABROAD = UK.at(-1);
const BUILD = { Authorization: 'Bearer build-token-for-tests-only' };
const get = (host, path, headers = {}) => new Request(`https://${host}${path}`, { headers: { 'CF-Connecting-IP': '198.51.100.9', ...headers } });
const create = async (w, over) => w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ sites: ['ie'], ...over }) }));
const facets = (w, id) => { const r = w.db.q('SELECT regions_json, loc_class FROM job_facets WHERE job_id = ?1', id)[0]; return { regions: JSON.parse(r.regions_json), loc_class: r.loc_class }; };

test('loc class: every order of the same regions gives the same class', () => {
  const cases = [
    ['uk', ['London', UK_ABROAD], 'cross'],
    ['uk', ['Northern Ireland', 'London'], 'uk'],
    ['uk', ['Northern Ireland', UK_ABROAD], 'cross'],
    ['uk', ['Northern Ireland'], 'ni'],
    ['uk', [UK_ABROAD], 'intl'],
    ['uk', ['London', 'South East'], 'uk'],
    ['ie', ['Dublin', 'Cork'], 'ie'],
    ['ie', ['Dublin', IE.at(-1)], 'cross'],
    ['ie', [IE_NONE, 'Cork'], 'ie'],
  ];
  for (const [site, regs, want] of cases) {
    assert.equal(locClassForRegions(site, regs, 'unspecified'), want, `${site} ${regs}`);
    assert.equal(locClassForRegions(site, [...regs].reverse(), 'unspecified'), want, `${site} reversed ${regs}`);
  }
  // single region: identical to the legacy rule for every choice and workplace
  for (const site of ['ie', 'uk']) {
    for (const r of regionChoices(site)) {
      for (const wp of ['remote', 'unspecified', 'onsite']) assert.equal(locClassForRegions(site, [r], wp), locClassFor(site, r, wp), `${site} ${r} ${wp}`);
    }
  }
  assert.equal(locClassForRegions('uk', [UK_NONE], 'remote'), 'remote');
  assert.equal(locClassForRegions('ie', [], 'unspecified'), 'ie');
});

test('admin create: a UK job in London and "Ireland & abroad" is cross in either order; single region unchanged', async () => {
  const w = await makeWorld();
  for (const regions of [['London', UK_ABROAD], [UK_ABROAD, 'London']]) {
    const res = await create(w, { sites: ['uk'], regions });
    assert.equal(res.status, 201, await res.clone().text());
    const id = (await res.json()).ids[0];
    assert.deepEqual(facets(w, id), { regions, loc_class: 'cross' });
  }
  const one = (await (await create(w, { sites: ['uk'], regions: ['London'] })).json()).ids[0];
  assert.deepEqual(facets(w, one), { regions: ['London'], loc_class: 'uk' });
});

test('/api/jobs, /api/jobs/<id> and the export carry every region; legacy region is the first; single region is a one-item list', async () => {
  const w = await makeWorld();
  const multi = (await (await create(w, { title: 'Multi Region Ecologist', regions: ['Dublin', 'Cork'] })).json()).ids[0];
  const single = (await (await create(w, { title: 'One Region Planner', regions: ['Galway'] })).json()).ids[0];
  const list = (await (await w.fetch(get('greenjobs.ie', '/api/jobs'))).json()).jobs;
  const m = list.find((j) => j.id === multi);
  const s = list.find((j) => j.id === single);
  assert.deepEqual([m.region, m.regions], ['Dublin', ['Dublin', 'Cork']]);
  assert.deepEqual([s.region, s.regions], ['Galway', ['Galway']]);
  const one = await (await w.fetch(get('greenjobs.ie', `/api/jobs/${encodeURIComponent(multi)}`))).json();
  assert.deepEqual((one.job || one).regions, ['Dublin', 'Cork']);
  const exp = await (await w.fetch(get('greenjobs.ie', '/api/export/jobs?site=ie', BUILD))).json();
  const e = exp.jobs.find((j) => j.id === multi);
  assert.deepEqual([e.region, e.regions], ['Dublin', ['Dublin', 'Cork']]);
  assert.ok(!JSON.stringify(list).includes('regions_json'), 'the raw column never leaves');
});

test('jobRegions: no facets row or an unreadable list falls back to the legacy region; repeats and blanks dropped', () => {
  assert.deepEqual(jobRegions({ region: 'Cork', regions_json: null }), ['Cork']);
  assert.deepEqual(jobRegions({ region: 'Cork', regions_json: '{oops' }), ['Cork']);
  assert.deepEqual(jobRegions({ region: 'Cork', regions_json: '"Cork"' }), ['Cork']);
  assert.deepEqual(jobRegions({ region: '', regions_json: null }), []);
  assert.deepEqual(jobRegions({ region: 'Cork', regions_json: JSON.stringify(['Cork', 'Cork', '', 7, 'Kerry']) }), ['Cork', 'Kerry']);
  assert.deepEqual(toJobsJson({ id: 'x', title: 't', region: null, regions_json: null }).region, '');
});

test('import: a region listed twice is stored once; a single-region feed job is unchanged', async () => {
  const w = await makeWorld({ FEED_IMPORT_ENABLED: '1' });
  const sectors = TAXONOMY.sectors.map((x) => x.name);
  const job = (n, regions) => ({
    source_id: `gaia:${n}`, title: 'Wind Technician', location: 'Cork', description: 'Maintain onshore wind turbines across Munster sites.',
    sectors: [sectors[0]], apply_mode: 'email', apply_email: null, status: 'live', closing_at: '2026-12-31T23:59:59Z', posted_at: '2026-11-01T09:00:00Z',
    facets: {
      sectors: [sectors[0]], regions, contract: [], source_sectors: [], workplace: 'unspecified', loc_class: 'ie', level: null,
      job_type: 'Permanent', is_agency: 0, unverified_cur: 0, salary_display: null, search_text: 'wind technician cork',
      sector_confidence: 1, sector_method: 'rule', taxonomy_version: TAXONOMY.version,
    },
  });
  const res = await w.fetch(new Request('https://greenjobs.ie/api/admin/import', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...BUILD, 'CF-Connecting-IP': '198.51.100.9' },
    body: JSON.stringify({ source: 'gaia', site: 'ie', dry_run: false, taxonomy: { version: `frozen-${TAXONOMY.version}`, sectors }, jobs: [job(1, ['Cork', 'Kerry', 'Cork']), job(2, ['Cork'])], links: [] }),
  }));
  assert.equal(res.status, 200, await res.clone().text());
  const regs = (n) => JSON.parse(w.db.q("SELECT f.regions_json AS r FROM jobs j JOIN job_facets f ON f.job_id = j.id WHERE j.source_id = ?1", `gaia:${n}`)[0].r);
  assert.deepEqual(regs(1), ['Cork', 'Kerry']);
  assert.deepEqual(regs(2), ['Cork']);
});

test('console: the region and sector messages state the real caps', async () => {
  const js = await consoleAsset('console.js').text();
  assert.ok(js.includes('choose 1 to 3 sectors'), 'sectors: the cap the server enforces is 3');
  assert.ok(!js.includes('choose 1 to 10 sectors'));
  assert.ok(js.includes('choose 1 to 10 regions (for a job in more regions, choose the nationwide option)'));
});
