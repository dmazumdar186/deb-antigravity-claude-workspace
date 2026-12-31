// Saved alerts imported from the old site hold comma lists, old topic names and boolean keywords in fields the matcher
// read as one exact value, so most of them matched nothing. Invented queries and jobs only (no real alert is quoted).

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { workerModule } from './helpers.mjs';

const { jobMatches, describeQuery } = await workerModule('listmail/alerts.js');
const { TAXONOMY } = await workerModule('render/lib.js');

const ECOLOGY = 'Ecology, nature recovery & biodiversity';
const WASTE = 'Waste & circular economy';
const uk = (o = {}) => ({ site: 'uk', title: 'Site Engineer', summary: '', description: '', employer: 'Acme', location: 'Leeds', region: 'Yorkshire and the Humber', f_regions: '["Yorkshire and the Humber"]', f_loc: 'uk', f_workplace: 'office', job_type: 'Permanent', sectors_json: '[]', ...o });
const ie = (o = {}) => uk({ site: 'ie', location: 'Sligo', region: 'Sligo', f_regions: '["Sligo"]', f_loc: 'ie', ...o });
const old = (o) => ({ label: 'My search', sal_min: 0, sal_max: 0, ...o });

test('job_type: a comma list passes on any overlap, whatever the hyphen or case', () => {
  const q = old({ job_type: 'Permanent, Part Time, Full Time' });
  for (const t of ['Permanent', 'Full-time', 'Part-time']) assert.equal(jobMatches(uk({ job_type: t }), q), true, t);
  assert.equal(jobMatches(uk({ job_type: 'Contract' }), q), false);
  assert.equal(jobMatches(uk({ job_type: 'Full-time' }), old({ job_type: 'full time' })), true);
  for (const t of ['Contract', 'Fixed-term']) assert.equal(jobMatches(uk({ job_type: t }), old({ job_type: 'Seasonal, Temporary' })), true, t);
  assert.equal(jobMatches(uk({ job_type: 'Contract' }), old({ job_type: 'Volunteer, Seasonal, Part Time, Temporar' })), true, 'last value cut by the old export');
  assert.equal(jobMatches(uk({ job_type: 'Contract' }), old({ job_type: 'Permanent, Part Time, T' })), false, 'a one-letter tail matches nothing');
});

test('job_type: an unknown type is kept only when a wanted type can exist here; Home Based reads the workplace', () => {
  assert.equal(jobMatches(uk({ job_type: null }), old({ job_type: 'Permanent' })), true);
  assert.equal(jobMatches(uk({ job_type: null }), old({ job_type: 'Seasonal, Full Time' })), true);
  for (const t of ['Graduate', 'Intern, Seasonal', 'Home Based']) {
    assert.equal(jobMatches(uk({ job_type: null }), old({ job_type: t })), false, t);
    assert.equal(jobMatches(uk(), old({ job_type: t })), false, t);
  }
  assert.equal(jobMatches(uk({ f_workplace: 'remote' }), old({ job_type: 'Home Based' })), true);
});

test('region: a comma list passes on any overlap, old region names included', () => {
  const q = old({ region: 'North West, Yorkshire and Humber, East Midlands' });
  assert.equal(jobMatches(uk(), q), true);
  assert.equal(jobMatches(uk({ location: 'Chester', region: 'North West', f_regions: '["Wales","North West"]' }), q), true);
  assert.equal(jobMatches(uk({ location: 'London', region: 'London', f_regions: '["London"]' }), q), false);
});

test('region: "Ireland" on the .ie board is the Republic, not Northern Ireland, the UK or abroad', () => {
  const q = old({ region: 'Ireland' });
  const elsewhere = { region: 'United Kingdom', f_regions: '["Elsewhere (UK & abroad)"]' };
  assert.equal(jobMatches(ie(), q), true);
  assert.equal(jobMatches(ie({ location: 'Ireland', region: 'Nationwide / remote', f_regions: '["Nationwide / remote"]' }), q), true);
  assert.equal(jobMatches(ie({ f_regions: null, f_loc: null }), q), true, 'county only, no facets');
  assert.equal(jobMatches(ie({ ...elsewhere, location: 'Leeds', f_loc: 'uk' }), q), false);
  assert.equal(jobMatches(ie({ ...elsewhere, location: 'Belfast, Northern Ireland', f_loc: 'ni' }), q), false);
  assert.equal(jobMatches(ie({ ...elsewhere, location: 'Hamburg', f_loc: 'intl' }), q), false);
});

test('sectors: an old topic resolves to today\'s sector, else its phrase must be in the title or summary', () => {
  const has = (sector) => ({ sectors_json: JSON.stringify([sector]) });
  assert.equal(jobMatches(uk(has(ECOLOGY)), old({ sectors: ['Tidal Jobs', 'Nature Jobs'] })), true);
  assert.equal(jobMatches(uk(has(WASTE)), old({ sectors: ['Waste Jobs'] })), true);
  assert.equal(jobMatches(uk(has(WASTE)), old({ sectors: ['Nature Jobs'] })), false);
  const forestry = old({ sectors: ['Forestry Jobs'] });
  assert.equal(jobMatches(uk({ title: 'Head of Forestry' }), forestry), true);
  assert.equal(jobMatches(uk({ summary: 'Upland forestry, three sites' }), forestry), true);
  assert.equal(jobMatches(uk({ description: 'We also work in forestry.' }), forestry), false, 'not from the description');
  assert.equal(jobMatches(uk({ title: 'Driver, Riverside depot' }), old({ sectors: ['River Jobs'] })), false, 'whole words only');
});

test('sectors: a topic that names the whole board counts only in the title', () => {
  const env = { sectors_json: '["Environmental engineering"]', summary: 'Green, eco and environmental work' };
  const q = old({ sectors: ['Eco Jobs', 'Environment Jobs', 'Environmental Jobs', 'Green Jobs'] });
  assert.equal(jobMatches(uk({ ...env, title: 'Drainage Engineer' }), q), false);
  assert.equal(jobMatches(uk({ ...env, title: 'Environmental Adviser' }), q), true);
  assert.equal(jobMatches(uk({ sectors_json: JSON.stringify([ECOLOGY]) }), old({ sectors: ['Eco Jobs'] })), false);
});

test('category: role names match the title as whole words, plural or not; sectors OR category', () => {
  const q = old({ category: 'Botanist, Hydrologist, Planner/Surveyor' });
  for (const title of ['Senior Hydrologist', 'Botanists (x2)', 'Quantity Surveyor']) assert.equal(jobMatches(uk({ title }), q), true, title);
  assert.equal(jobMatches(uk({ title: 'Ecohydrologist' }), q), false);
  assert.equal(jobMatches(uk({ description: 'Work with our hydrologist' }), q), false);
  assert.equal(jobMatches(uk({ sectors_json: JSON.stringify([WASTE]) }), { ...q, sectors: ['Waste Jobs'] }), true, 'sector alone is enough');
  const hse = old({ category: 'Botanist, Health, Safety & Environmental (HSE)' });
  for (const title of ['HSE Lead', 'Health and Safety Adviser']) assert.equal(jobMatches(uk({ title }), hse), true, title);
  for (const title of ['Health Economist', 'Safety Boat Crew', 'Environmental Planner']) assert.equal(jobMatches(uk({ title }), hse), false, title);
  assert.equal(jobMatches(uk({ title: 'Other Duties Clerk' }), old({ category: 'Other' })), false);
});

test('category: an old role that names the field of work also matches the person who does it', () => {
  const hit = (title, category) => jobMatches(uk({ title }), old({ category }));
  assert.equal(hit('Senior Acoustic Consultant', 'Consultancy'), true);
  assert.equal(hit('Head of Consultancy', 'Botanist, Consultancy'), true, 'the field itself still counts');
  for (const role of ['Project Management', 'Botanist, Project Manage']) assert.equal(hit('Project Manager - Bridges', role), true, role);
  assert.equal(hit('Operations Manager', 'Operations Management'), true);
  assert.equal(hit('Site Manager', 'Project Management'), false);
  assert.equal(hit('Operations Manager', 'Management'), false, 'a bare "Management" does not become every manager');
  assert.equal(hit('Project Engineer', 'Project Management'), false);
});

test('keywords: commas and OR mean any of the phrases, AND joins groups, a plain list still needs every word', () => {
  const job = uk({ title: 'Reservoir Technician', description: 'Pumps, dams and tunnel boring. For engineers.' });
  const m = (keywords) => jobMatches(job, old({ keywords }));
  assert.equal(m('glacier, reservoir technician'), true);
  assert.equal(m('(Glacier Guide OR "Reservoir Technicians" OR Pilot)'), true);
  assert.equal(m('glacier or tunnel'), true);
  assert.equal(m('glacier, technician reservoir'), false, 'a phrase, in order');
  assert.equal(m('technician reservoir, tunnel pumps'), true, 'every word present still counts, as before');
  assert.equal(m('glacier, voir'), false, 'from the start of a word');
  assert.equal(m('(reservoir OR glacier) AND (dam OR ice)'), true);
  assert.equal(m('(reservoir OR glacier) AND (ice OR snow)'), false);
  assert.equal(m('reservoir pumps'), true);
  assert.equal(m('reservoir glacier'), false);
  assert.equal(m('"reservoir" (pumps)'), true);
});

test('an alert saved on this site keeps its exact meaning', () => {
  for (const s of TAXONOMY.sectors.map((x) => x.name)) {
    for (const other of TAXONOMY.sectors.map((x) => x.name)) {
      assert.equal(jobMatches(uk({ title: s, sectors_json: JSON.stringify([other]) }), { sectors: [s] }), s === other, `${s} / ${other}`);
    }
  }
  for (const r of TAXONOMY.sites.uk.regions) assert.equal(jobMatches(uk(), { region: r }), r === 'Yorkshire and the Humber', r);
  for (const r of TAXONOMY.sites.ie.regions) assert.equal(jobMatches(ie(), { region: r }), r === 'Sligo', r);
  assert.equal(jobMatches(uk(), { job_type: 'Permanent' }), true);
  assert.equal(jobMatches(uk({ job_type: 'Contract' }), { job_type: 'Permanent' }), false);
  assert.equal(jobMatches(uk({ job_type: null }), { job_type: 'Permanent' }), false);
  assert.equal(jobMatches(uk(), {}), true);
  assert.equal(describeQuery({ keywords: 'wind', sectors: ['Wind energy', 'Solar energy'], job_type: 'Permanent', region: 'Wales' }), '"wind" / Wind energy, Solar energy / Permanent / Wales');
  assert.equal(describeQuery({}), 'All new jobs');
});

test('describeQuery: an imported list of 30 topics does not become the subject line', () => {
  const sectors = Array.from({ length: 30 }, (_, i) => `Topic ${i + 1} Jobs`);
  assert.equal(describeQuery({ label: 'Mine', sectors, category: 'A1, B1, C1, D1, E1, F1' }), 'Mine / Topic 1 Jobs, Topic 2 Jobs, Topic 3 Jobs and 27 more / A1, B1, C1 and 3 more');
});

test('odd input never throws, is never read as a pattern, and long text stays fast', () => {
  const odd = [null, undefined, 0, 7, '', ' ', ',', ', ,', '()', 'OR', 'AND OR AND', "'", '.*', '(a+)+$', '[', '\\', [], [null, 3, ['x']], {}, true];
  for (const f of ['keywords', 'sectors', 'category', 'region', 'job_type', 'sal_min', 'label']) {
    for (const v of odd) {
      for (const job of [uk(), ie({ title: null, job_type: null, region: null, location: null, f_regions: '{', sectors_json: 'x' }), {}]) {
        assert.equal(typeof jobMatches(job, { [f]: v }), 'boolean', `${f} ${JSON.stringify(v)}`);
      }
      assert.equal(typeof describeQuery({ [f]: v }), 'string');
    }
  }
  for (const q of [null, undefined, [], 'x', 4]) assert.equal(typeof jobMatches(uk(), q), 'boolean');
  assert.equal(jobMatches(uk(), { keywords: '.*, s.te' }), false);
  const t0 = Date.now();
  for (const unit of ['a', ' ', ',', '(', "'", 'or ', 'a,', 'AND ', 'jobs', 'the ', 'x, y OR z ']) {
    const long = unit.repeat(5000).slice(0, 5000);
    const job = uk({ title: long, summary: long, description: long, location: long });
    jobMatches(job, { keywords: long, sectors: [long, long], category: long, region: long, job_type: long, sal_min: long });
    for (const f of ['keywords', 'category', 'region', 'job_type']) jobMatches(job, { [f]: long });
    describeQuery({ category: long, region: long });
  }
  assert.ok(Date.now() - t0 < 3000, `${Date.now() - t0} ms`);
});
