// GRE-1: "I can select more than one region and UK wide and remote are separate". The combined option ("UK-wide /
// remote", "Nationwide / remote") is two options; stored rows, search links, saved alerts and older browser tabs that
// still carry the combined label keep working without a migration.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { createServer } from 'node:http';
import { resolve } from 'node:path';
import { REPO, adminRequest, makeWorld, validJobBody, workerModule } from './helpers.mjs';

const require = createRequire(import.meta.url);
const { TAXONOMY, jobJsonLdPayload, splitRegions, tallies } = await workerModule('render/lib.js');
const { regionChoices, validatePicks, locClassFor, locClassForRegions } = await workerModule('facets.js');
const { applyFilters, liveJobs, toJob } = await workerModule('routes/board.js');
const { toJobsJson } = await workerModule('routes/public.js');
const { jobMatches } = await workerModule('listmail/alerts.js');
const { validateBatch, TAXONOMY_LABEL, SECTOR_NAMES } = await workerModule('routes/import.js');
const { listPage } = await workerModule('render/pages.js');
const { consoleHtml, consoleAsset } = await workerModule('routes/console.js');
const GJ = require(resolve(REPO, 'deliverables/greenjobs_redesign_2026-09-22/src/js/lib.js'));

const OLD = { ie: 'Nationwide / remote', uk: 'UK-wide / remote' };
const WIDE = { ie: 'Nationwide', uk: 'UK-wide' };
const TOWN = { ie: 'Dublin', uk: 'London' };
const picks = (site, over) => validatePicks({ sectors: ['Solar energy'], ...over }, site);

for (const s of ['ie', 'uk']) {
  test(`${s}: two separate options, never the combined one; alone, together or with other regions`, () => {
    const c = regionChoices(s);
    assert.ok(c.includes(WIDE[s]) && c.includes('Remote') && !c.includes(OLD[s]));
    for (const list of [[WIDE[s]], ['Remote'], [WIDE[s], 'Remote'], [TOWN[s], 'Remote'], ['Remote', TOWN[s], WIDE[s]]]) {
      const r = picks(s, { regions: list });
      assert.ok(r.ok, JSON.stringify(list));
      assert.deepEqual(r.value.regions, list);
    }
  });

  test(`${s}: the old label is accepted on write and normalised by workplace; the other board's is not`, () => {
    const got = (over) => { const r = picks(s, over); assert.ok(r.ok, JSON.stringify(over)); return r.value.regions; };
    assert.deepEqual(got({ region: OLD[s] }), [WIDE[s]]);
    assert.deepEqual(got({ region: OLD[s], workplace: 'remote' }), ['Remote']);
    assert.deepEqual(got({ region: OLD[s], job_type: 'Home Based' }), ['Remote']);
    assert.deepEqual(got({ regions: [TOWN[s], OLD[s]], workplace: 'hybrid' }), [TOWN[s], WIDE[s]]);
    assert.deepEqual(got({ regions: [OLD[s], 'Remote'], workplace: 'remote' }), ['Remote']);
    assert.deepEqual(got({}), [WIDE[s]]);
    assert.deepEqual(got({ workplace: 'remote' }), ['Remote']);
    assert.equal(picks(s, { region: OLD[s === 'ie' ? 'uk' : 'ie'] }).ok, false);
    assert.equal(picks(s, { regions: [OLD[s], OLD[s]] }).ok, false, 'a repeat is still refused');
  });

  test(`${s}: loc_class of the two buckets does not depend on the tick order`, () => {
    assert.equal(locClassFor(s, 'Remote', 'unspecified'), 'remote');
    assert.equal(locClassFor(s, WIDE[s], 'unspecified'), s);
    assert.equal(locClassFor(s, WIDE[s], 'remote'), 'remote');
    assert.equal(locClassForRegions(s, ['Remote'], 'office'), 'remote');
    for (const l of [[WIDE[s], 'Remote'], ['Remote', WIDE[s]], [TOWN[s], 'Remote'], ['Remote', TOWN[s]]]) assert.equal(locClassForRegions(s, l, 'unspecified'), s);
  });

  test(`${s}: stored old rows read as the right new region on every surface`, () => {
    const row = (wp, loc) => ({ id: `${s}:strategies:1`, site: s, title: 'T', employer: 'E', location: OLD[s], region: OLD[s], f_regions: JSON.stringify([TOWN[s], OLD[s]]), regions_json: JSON.stringify([TOWN[s], OLD[s]]), f_workplace: wp, f_loc: loc, status: 'live', description: 'd' });
    for (const [wp, loc, want] of [['unspecified', s, WIDE[s]], ['remote', s, 'Remote'], ['unspecified', 'remote', 'Remote']]) {
      const j = toJob(row(wp, loc), s, 'https://x');
      assert.deepEqual([j.regions, j.location], [[TOWN[s], want], want]);
      const a = toJobsJson(row(wp, loc));
      assert.deepEqual([a.region, a.regions, a.location], [want, [TOWN[s], want], want]);
    }
    assert.deepEqual(splitRegions(undefined, [OLD[s]]), [OLD[s]], 'no site: left alone');
  });

  test(`${s}: the old search link and saved alert match both new regions; the new names match only their own`, () => {
    const mk = (id, regions) => ({ id, title: 'x', employer: '', location: 'Somewhere', summary: '', sectors: [], type: '', text: '', contract: [], regions });
    const jobs = [mk('w', [WIDE[s]]), mk('r', ['Remote']), mk('b', [TOWN[s], 'Remote']), mk('t', [TOWN[s]])];
    for (const [loc, want] of [[OLD[s], ['w', 'r', 'b']], [OLD[s].toUpperCase(), ['w', 'r', 'b']], [WIDE[s], ['w']], ['Remote', ['r', 'b']]]) {
      assert.deepEqual(applyFilters(jobs, { loc }).map((j) => j.id), want, 'server ' + loc);
      assert.deepEqual(GJ.filterJobs(jobs, GJ.parseState('?loc=' + encodeURIComponent(loc)), {}).map((j) => j.id).sort(), [...want].sort(), 'browser ' + loc);
      const stored = (j) => ({ site: s, title: 'x', location: 'Somewhere', f_regions: JSON.stringify(j.regions) });
      assert.deepEqual(jobs.filter((j) => jobMatches(stored(j), { region: loc })).map((j) => j.id), want, 'alert ' + loc);
    }
    const old = { site: s, title: 'x', location: 'Somewhere', region: OLD[s], f_regions: JSON.stringify([OLD[s]]), f_workplace: 'remote' };
    assert.ok(jobMatches(old, { region: 'Remote' }) && jobMatches(old, { region: OLD[s] }) && !jobMatches(old, { region: WIDE[s] }));
  });
}

test('browser alias rule is the taxonomy (lib.js cannot read taxonomy.json)', () => {
  for (const s of ['ie', 'uk']) {
    const t = TAXONOMY.sites[s];
    assert.deepEqual([t.none, t.remote, t.legacy_none], [WIDE[s], 'Remote', OLD[s]]);
    const jobs = [t.none, t.remote, t.regions[0]].map((r) => ({ id: r, title: 'Engineer', location: 'Various', regions: [r], sectors: [], loc_class: s }));
    const hit = (loc) => GJ.filterJobs(jobs, { loc }).map((j) => j.id).sort();
    assert.deepEqual(hit(t.legacy_none), [t.none, t.remote].sort());
    for (const r of [t.none, t.remote]) assert.deepEqual(hit(r), [r]);
  }
  assert.equal(TAXONOMY.version, 1, 'no version bump: imports carrying version 1 stay valid and no row is re-written');
});

test('JSON-LD: Remote is a remote job; UK-wide is not', () => {
  const p = (loc_class) => jobJsonLdPayload({ title: 't', summary: 's', employer: 'e', location: 'x', url: 'u', apply_mode: 'email', loc_class, workplace: 'unspecified', type: '' }, 'uk');
  assert.equal(p(locClassForRegions('uk', ['Remote'], 'unspecified')).jobLocationType, 'TELECOMMUTE');
  assert.equal(p(locClassForRegions('uk', ['UK-wide'], 'unspecified')).jobLocationType, undefined);
});

test('worker: post both, read back, list, search page and an old stored row edited by an older tab', async () => {
  const w = await makeWorld();
  const post = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ workplace: 'office', sites: ['uk'], region_by_site: { uk: 'UK-wide' }, regions_by_site: { uk: ['UK-wide', 'Remote', 'London'] }, sal_text: 'GBP 40,000' }) }));
  assert.equal(post.status, 201, await post.clone().text());
  const f = w.db.q('SELECT job_id, regions_json, taxonomy_version FROM job_facets')[0];
  assert.deepEqual(JSON.parse(f.regions_json), ['UK-wide', 'Remote', 'London']);
  assert.equal(f.taxonomy_version, 1);
  const id = f.job_id;
  // a row written before the split
  w.db.sqlite.prepare("UPDATE job_facets SET regions_json = ?1, workplace = 'unspecified', loc_class = 'uk' WHERE job_id = ?2").run(JSON.stringify(['UK-wide / remote', 'London']), id);
  w.db.sqlite.prepare('UPDATE jobs SET region = ?1 WHERE id = ?2').run('UK-wide / remote', id);
  const admin = await (await w.fetch(await adminRequest('GET', '/api/admin/jobs', { host: 'greenjobs.co.uk' }))).json();
  assert.deepEqual([admin.jobs[0].region, admin.jobs[0].regions], ['UK-wide', ['UK-wide', 'London']]);
  // an older tab sends only the old single region with an unrelated edit: the stored list is kept
  const put = await w.fetch(await adminRequest('PUT', `/api/admin/jobs/${encodeURIComponent(id)}`, { host: 'greenjobs.co.uk', body: { version: admin.jobs[0].version, region: 'UK-wide / remote', title: 'Edited in an older tab' } }));
  assert.equal(put.status, 200, await put.clone().text());
  const after = w.db.q('SELECT j.region, f.regions_json FROM jobs j JOIN job_facets f ON f.job_id = j.id')[0];
  assert.deepEqual([after.region, JSON.parse(after.regions_json)], ['UK-wide', ['UK-wide', 'London']]);
  // the public search: the old link, and both new names
  w.db.sqlite.prepare("UPDATE jobs SET location = 'Various'").run();
  w.db.sqlite.prepare('UPDATE job_facets SET regions_json = ?1').run(JSON.stringify(['UK-wide / remote']));
  const jobs = await liveJobs(w.env, 'uk', '2026-11-07T10:00:00Z', 'https://x');
  const n = (loc) => applyFilters(jobs, { loc }).length;
  assert.deepEqual([n('UK-wide / remote'), n('UK-wide'), n('Remote')], [1, 1, 0]);
});

test('import: a batch built before the split is accepted and stored under the new names', () => {
  const job = { source_id: 'gaia:1', title: 'Engineer', location: 'UK', region: 'UK-wide / remote', description: 'A long enough description.', sectors: [], apply_mode: 'email', status: 'live',
    facets: { sectors: [], regions: ['UK-wide / remote'], contract: [], source_sectors: [], loc_class: 'uk', workplace: 'remote', is_agency: 1, unverified_cur: 0, sector_confidence: 1, sector_method: 'dict', taxonomy_version: 1 } };
  const v = validateBatch({ source: 'gaia', site: 'uk', taxonomy: { version: TAXONOMY_LABEL, sectors: SECTOR_NAMES }, jobs: [job] });
  assert.ok(v.ok);
  assert.deepEqual([v.batch.jobs[0].region, v.batch.jobs[0].facets.regions], ['Remote', ['Remote']]);
});

test('board page: both names are offered in the location list, the combined one is not', () => {
  for (const s of ['ie', 'uk']) {
    const html = listPage({ site: s, today: '2026-12-28', all: [], shown: [], page: 1, pages: 1, filters: { q: '', sector: '', loc: '', type: '', total: 0 }, tally: tallies([], s), canonical: 'https://x/', indexable: false, heading: '', samePath: 'jobs/index.html', reqHost: 'x', edOrigins: {} });
    for (const v of [WIDE[s], 'Remote']) assert.ok(html.includes(`<option value="${v}">`), s + ' ' + v);
    assert.ok(!html.includes(OLD[s]));
  }
});

// ---- a real browser: the staff form ----------------------------------------------------------------------------
function loadPlaywright() {
  for (const p of ['playwright', '/opt/node-tools/node_modules/playwright', '/opt/node22/lib/node_modules/playwright']) { try { return require(p); } catch { /* next */ } }
  return null;
}
const pw = loadPlaywright();

test('Chromium: staff form shows the two options in the select and the More regions ticks, and saves both', { skip: pw ? false : 'playwright not installed' }, async () => {
  const html = await consoleHtml('uk', 'staff@example.ie').text();
  const js = await consoleAsset('console.js').text();
  const css = await consoleAsset('console.css').text();
  const posts = [];
  // launched first: a missing browser must fail here, not leave the server below open and hang the run
  const browser = await pw.chromium.launch({ args: ['--no-sandbox', '--disable-gpu'] });
  const server = createServer((req, res) => {
    let body = '';
    req.on('data', (c) => { body += c; });
    req.on('end', () => {
      const path = new URL(req.url, 'http://x').pathname;
      const send = (type, text) => { res.writeHead(200, { 'Content-Type': type }); res.end(text); };
      if (path === '/admin/') return send('text/html; charset=utf-8', html);
      if (path === '/admin/console.js') return send('text/javascript', js);
      if (path === '/admin/console.css') return send('text/css', css);
      if (req.method === 'POST' && path === '/api/admin/jobs') posts.push(JSON.parse(body));
      return send('application/json', path === '/api/admin/jobs' && req.method === 'GET' ? '{"jobs":[],"total":0,"next_offset":null}' : '{"ok":true}');
    });
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  try {
    const page = await browser.newPage();
    await page.goto(`http://127.0.0.1:${server.address().port}/admin/`);
    for (const s of ['ie', 'uk']) {
      const opts = await page.$$eval(`select[name="region_${s}"] option`, (o) => o.map((x) => x.textContent.trim()));
      const ticks = await page.$$eval(`[data-more-region="${s}"]`, (b) => b.map((x) => x.value));
      for (const list of [opts, ticks]) assert.ok(list.includes(WIDE[s]) && list.includes('Remote') && !list.includes(OLD[s]), s + ' ' + JSON.stringify(list));
    }
    if (process.env.GRE1_SHOT) await page.screenshot({ path: process.env.GRE1_SHOT, fullPage: true });
    // UK-wide in the select + Remote ticked, saved through the form itself
    await page.evaluate(() => { const f = document.querySelector('select[name="region_uk"]').form; f.site_ie.checked = false; f.site_uk.checked = true; for (const n of ['site_ie', 'site_uk']) f[n].dispatchEvent(new Event('change', { bubbles: true })); });
    await page.fill('[name="title"]', 'Solar PV Project Manager');
    await page.fill('[name="employer"]', 'Sunrise Energy Ltd');
    await page.fill('[name="location"]', 'Various');
    await page.click('#desc-editor');
    await page.keyboard.type('Manage utility-scale solar builds.');
    await page.selectOption('[name="region_uk"]', 'UK-wide');
    await page.check('[data-more-region="uk"][value="Remote"]');
    await page.evaluate(() => { const f = document.querySelector('select[name="region_uk"]').form; f.noValidate = true; f.requestSubmit(); });
    for (let i = 0; i < 50 && !posts.length; i += 1) await new Promise((r) => setTimeout(r, 100));
    assert.deepEqual([posts[0].region_by_site, posts[0].regions_by_site], [{ uk: 'UK-wide' }, { uk: ['UK-wide', 'Remote'] }]);
  } finally {
    await browser.close();
    server.close();
  }
});
