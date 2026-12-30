// A job filed under "Ireland & abroad" (.co.uk) or "Elsewhere (UK & abroad)" (.ie) takes its country from the location
// text: a Dublin advert is not "International" and its JSON-LD does not say GB. Locations are real live values.
import test from 'node:test';
import assert from 'node:assert/strict';
import { adminRequest, makeWorld, validJobBody, workerModule } from './helpers.mjs';

const { jobJsonLdPayload, locBadge, placeLocClass } = await workerModule('render/lib.js');
const { consoleFacets } = await workerModule('facets.js');
const { applyFilters, toJob } = await workerModule('routes/board.js');
const { jobMatches } = await workerModule('listmail/alerts.js');

const ABROAD = { ie: 'Elsewhere (UK & abroad)', uk: 'Ireland & abroad' };
const WANT = {
  ie: ['Cavan', 'Cavan, Cork, Louth & Monaghan', 'Cork, Carlow or Dublin', 'Dublin / Naas', 'Dublin preferred (Cork also considered)',
    'Dublin, Galway, Limerick, Sligo or Castlebar', 'Edenderry, Co. Offaly', 'Ireland', 'Ireland (nationwide)', 'Kildare', 'Naas, County Kildare', 'Newbridge',
    'Sligo', 'Westmeath', 'WEXFORD', 'Republic of Ireland', 'Dún Laoghaire', 'Dublin||Louth', 'Cork Street, Dublin', 'Newport, Co. Mayo', 'South East Ireland', 'Remote (Ireland)'],
  cross: ['Belfast, Dublin, Cork or Naas', 'Dublin, Naas or Belfast', 'Dublin, Naas, Limerick or Belfast', 'London or elsewhere in the UK or Ireland', 'UK & Ireland',
    'Northern Ireland and Republic of Ireland', 'Derry / Donegal', 'Newcastle or Dublin'],
  intl: ['Belfast / County Tyrone', 'Belfast', 'Northern Ireland', 'northern  ireland', 'North of Ireland', 'N. Ireland', 'Cork Street, London', 'Dublin Road, Enniskillen', 'London',
    'Schleswig-Holstein, near Hamburg, Germany', 'Berlin or Dublin', 'Dublin, Ohio', 'Remote', 'Ireland & abroad', 'Elsewhere (UK & abroad)', 'Corkscrew', 'Irelandia', 'Various', '', ' ', null, undefined],
};
const row = (site, location, f_loc = 'intl') => ({ id: `${site}:console:1`, site, title: 'Ecologist', employer: 'E', location, region: ABROAD[site], f_regions: JSON.stringify([ABROAD[site]]),
  f_workplace: 'office', f_loc, status: 'live', description: 'd', summary: 's' });
const places = (j, site) => [jobJsonLdPayload(j, site).jobLocation].flat().map((p) => p.address);

test('placeLocClass: real locations; only intl is ever changed', () => {
  for (const [want, list] of Object.entries(WANT)) for (const l of list) assert.equal(placeLocClass('intl', l), want, String(l));
  for (const lc of ['ie', 'uk', 'ni', 'remote', 'cross', 'unspecified', '']) for (const l of ['Dublin', 'Belfast, Dublin', 'Hamburg', null]) assert.equal(placeLocClass(lc, l), lc);
});

for (const site of ['ie', 'uk']) {
  test(`${site}: the same class when saved and when an old stored row is read`, () => {
    for (const [want, list] of Object.entries(WANT)) {
      for (const l of list) {
        const picks = { sectors: ['Solar energy'], region: ABROAD[site], regions: [ABROAD[site]], job_type: 'Permanent', workplace: 'office' };
        assert.equal(consoleFacets(site, { title: 'Ecologist', employer: 'E', location: l, description: 'd' }, picks).loc_class, want, `save ${l}`);
        assert.equal(toJob(row(site, l), site, 'https://x').loc_class, want, `read ${l}`);
      }
    }
  });

  test(`${site}: tag and JSON-LD country; a job abroad claims none`, () => {
    const dublin = toJob(row(site, 'Dublin'), site, 'https://x');
    assert.match(locBadge(dublin), /data-loc="ie"/);
    assert.deepEqual(places(dublin, site), [{ '@type': 'PostalAddress', addressLocality: 'Dublin', addressCountry: 'IE' }]);
    const abroad = toJob(row(site, 'Hamburg'), site, 'https://x');
    assert.match(locBadge(abroad), /data-loc="intl"/);
    assert.deepEqual(places(abroad, site), [{ '@type': 'PostalAddress', addressLocality: 'Hamburg' }]);
    assert.ok(places(toJob(row(site, 'Schleswig-Holstein, near Hamburg, Germany'), site, 'https://x'), site).every((a) => !('addressCountry' in a)));
  });

  test(`${site}: no search loses a job`, () => {
    const all = Object.values(WANT).flat().map((l, i) => ({ ...row(site, l), id: `${site}:console:${i}` }));
    const now = all.map((r) => toJob(r, site, 'https://x'));
    const before = now.map((j) => ({ ...j, loc_class: 'intl' }));
    for (const f of [{}, { only: true }, { loc: 'Dublin' }, { loc: ABROAD[site] }, { loc: 'Dublin', only: true }]) {
      const ids = new Set(applyFilters(now, f, site).map((j) => j.id));
      assert.ok(applyFilters(before, f, site).every((j) => ids.has(j.id)), JSON.stringify(f));
    }
  });
}

test('worker: a staff post under "Ireland & abroad" is stored and shown as Ireland', async () => {
  const w = await makeWorld();
  const post = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ location: 'Sligo', workplace: 'office', sites: ['uk'], region_by_site: { uk: ABROAD.uk }, regions_by_site: { uk: [ABROAD.uk] }, sal_text: 'EUR 40,000' }) }));
  assert.equal(post.status, 201, await post.clone().text());
  assert.deepEqual(w.db.q('SELECT loc_class, regions_json FROM job_facets').map((r) => ({ ...r })), [{ loc_class: 'ie', regions_json: JSON.stringify([ABROAD.uk]) }]);
});

test('job alerts: an "Ireland" alert on .ie finds a Dublin job stored earlier as "intl", as the board shows it', () => {
  const job = (location) => ({ site: 'ie', title: 'Ecologist', location, region: ABROAD.ie, regions_json: JSON.stringify([ABROAD.ie]), f_regions: JSON.stringify([ABROAD.ie]), f_loc: 'intl' });
  assert.equal(jobMatches(job('Dublin 2'), { region: 'Ireland' }), true);
  for (const l of ['Berlin', 'Belfast, Northern Ireland', 'Leeds', '']) assert.equal(jobMatches(job(l), { region: 'Ireland' }), false, l);
});

test('placeLocClass: "Northern-Ireland" is not the Republic, and a very long text stays fast', () => {
  assert.equal(placeLocClass('intl', 'Northern-Ireland'), 'intl');
  const t0 = performance.now();
  for (const l of [`${'new'.repeat(100000)}port`, `${'Dublin '.repeat(20000)}${'x'.repeat(200000)}`]) placeLocClass('intl', l);
  assert.ok(performance.now() - t0 < 1000);
});
