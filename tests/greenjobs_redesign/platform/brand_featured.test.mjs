// GAP 4 / 5 / 7 (USER_IMPACT_DIFF 2026-11-21; operator ruling: the job posters' logos and banners stay on, exactly as
// on the live boards). Real SQLite D1 (schema.sql + every migration), the real Worker handler, no network:
//   - a job whose employer has a captured live logo never renders a monogram (card and job page), alt = employer name;
//   - every banner slot captured from the live boards renders with its image, its click-through and rel="sponsored noopener";
//   - featured adverts (job_flags, migration 0005) are listed first with a Featured tag; the console sets the flag.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';
import { REPO, adminRequest, freezeDate, makeWorld, seedJob, validJobBody, workerModule } from './helpers.mjs';

const SRC = resolve(REPO, 'deliverables/greenjobs_redesign_2026-09-22/src');
const BRAND = JSON.parse(readFileSync(resolve(SRC, 'data/brand_live.json'), 'utf8'));
const get = (host, path) => new Request(`https://${host}${path}`);
const html = async (w, host, path) => {
  const r = await w.fetch(get(host, path));
  assert.equal(r.status, 200, path);
  return r.text();
};
const flag = (w, id, featured, source = 'import') => w.db.sqlite
  .prepare('INSERT INTO job_flags (job_id, featured, source, updated_at) VALUES (?1, ?2, ?3, ?4)').run(id, featured, source, '2026-11-01T09:00:00Z');

// A live job id per site that the capture recorded with a logo, and an employer seen with one.
const liveJob = (site) => Object.entries(BRAND.sites[site].jobs).find(([, j]) => j.logo);
const liveEmployer = (site) => Object.values(BRAND.sites[site].employers)[0];

test('brand capture: every manifest file exists with its recorded sha256; both sites have logos, banners and featured flags', async () => {
  const { createHash } = await import('node:crypto');
  for (const [rel, meta] of Object.entries(BRAND.files)) {
    const bytes = readFileSync(resolve(SRC, rel));
    assert.equal(createHash('sha256').update(bytes).digest('hex'), meta.sha256, rel);
    // captured from the live boards, or (4 Dec, Strategies host unreachable) from the employer's own site, page recorded
    // or (4 Dec, client logo sent by email) the client email it came in, with the original file's sha256 kept
    if (/^client email, /.test(meta.source)) assert.match(meta.original.sha256, /^[0-9a-f]{64}$/, rel);
    else if (meta.page) assert.match(meta.source, /^https:\/\//, rel);
    else assert.match(meta.source, /^https:\/\/www\.greenjobs\.(ie|co\.uk)\/jobboard\/public\/510[45]\//, rel);
  }
  for (const site of ['ie', 'uk']) {
    const s = BRAND.sites[site];
    assert.ok(Object.values(s.jobs).filter((j) => j.logo).length >= 10, `${site}: job logos`);
    assert.ok(s.banners.top.length >= 1 && s.banners.featured.length >= 5, `${site}: banners`);
    assert.ok(Object.values(s.jobs).some((j) => j.featured), `${site}: featured flags`);
  }
});

test('GAP 4: a job with a live logo renders the logo (never a monogram) on the list and the job page, alt = employer', async () => {
  const w = await makeWorld();
  for (const site of ['ie', 'uk']) {
    const host = site === 'ie' ? 'greenjobs.ie' : 'greenjobs.co.uk';
    const [jid, live] = liveJob(site);
    seedJob(w, { site, id: `${site}:strat:${jid}`, source_id: jid, employer: live.employer, title: 'Captured Live Role' });
    const emp = liveEmployer(site);
    const byName = seedJob(w, { site, employer: emp.name, title: 'Console Role Same Employer' });
    const list = await html(w, host, `/${site}/jobs/`);
    for (const [title, file, who] of [['Captured Live Role', live.logo, live.employer], ['Console Role Same Employer', emp.logo, emp.name]]) {
      const row = list.slice(list.lastIndexOf('<article', list.indexOf(`>${title}<`)), list.indexOf('</article>', list.indexOf(`>${title}<`)));
      assert.match(row, new RegExp(`<img class="role__logo" src="/assets/logos/${file.replace('.', '\\.')}" alt="[^"]+" width="\\d+" height="\\d+"`), `${site} list: ${title}`);
      assert.ok(row.includes(`alt="${who.replace(/&/g, '&amp;')}"`), `${site} list alt: ${title}`);
      assert.doesNotMatch(row, /role__logo--t/, `${site} list: no monogram for ${title}`);
    }
    const page = await html(w, host, `/${site}/jobs/${jid}/`);
    assert.match(page, new RegExp(`<img class="job__logo" src="/assets/logos/${live.logo.replace('.', '\\.')}" alt="[^"]+" width="[1-9]\\d*" height="[1-9]\\d*"`));
    assert.doesNotMatch(page, /job__logo role__logo--t/, 'job page: no monogram');
    assert.ok(byName);
  }
  // No logo anywhere on the live boards -> the monogram stays (never a broken image).
  seedJob(w, { site: 'ie', employer: 'Unknown Startup Co', title: 'No Logo Role' });
  const list = await html(w, 'greenjobs.ie', '/ie/jobs/');
  const at = list.indexOf('>No Logo Role<');
  assert.match(list.slice(list.lastIndexOf('<article', at), at), /role__logo--t/);
});

test('GAP 5: every captured banner slot renders with its image, link and rel="sponsored noopener" on Worker pages', async (t) => {
  freezeDate(t);
  const w = await makeWorld();
  for (const site of ['ie', 'uk']) {
    const host = site === 'ie' ? 'greenjobs.ie' : 'greenjobs.co.uk';
    const id = seedJob(w, { site, title: 'Banner Check Role' });
    for (const path of [`/${site}/jobs/`, `/${site}/jobs/${id.split(':')[2]}/`]) {
      const page = await html(w, host, path);
      for (const slot of ['top', 'responsive', 'featured']) {
        for (const b of BRAND.sites[site].banners[slot]) {
          if (slot === 'featured' && b.href_rule !== 'employer_search') continue; // eye r5 R5-4: tiles are employers only
          const img = `src="/assets/banners/${b.file}" alt="${b.alt.replace(/&/g, '&amp;')}" width="${b.w}" height="${b.h}"`;
          assert.ok(page.includes(img), `${site} ${path} ${slot} ${b.id}: image`);
          const a = page.slice(page.lastIndexOf('<a ', page.indexOf(img)), page.indexOf(img));
          assert.match(a, /rel="sponsored noopener"/, `${b.id}: rel`);
          const href = /href="([^"]+)"/.exec(a)[1].replace(/&amp;/g, '&');
          // eye r5 R5-3: no advertiser has a live role in this world, so each ad goes to the advertiser's own site
          const own = (BRAND.advertisers?.[site] || {})[b.alt.toLowerCase()]?.website;
          // operator 3 Dec 2026: a Featured Employers tile stays on GreenJobs (the board's employer search)
          if (slot === 'featured') assert.equal(href, `/${site}/jobs/index.html?q=${encodeURIComponent(b.alt)}`, `${b.id}: tile stays on the board`);
          else if (b.href_rule === 'employer_search') assert.equal(href, own, `${b.id}: advertiser's own site`);
          else assert.equal(href, b.href.replace(/^http:\/\//, 'https://'), `${b.id}: same target as live (https)`);
          assert.doesNotMatch(href, /adredirect|\/browse-jobs\/|jobboard/i, 'never a link into the retired platform');
        }
      }
      // exactly one visible leaderboard per pool without JS (the rest wait for main.js rotation)
      const top = page.slice(page.indexOf('<aside class="ads ads--top"'), page.indexOf('</aside>', page.indexOf('<aside class="ads ads--top"')));
      assert.equal((top.match(/<a class="ad ad--ban"/g) || []).length - (top.match(/ hidden>/g) || []).length, 1);
    }
  }
});

test('GAP 7: featured adverts list first with a Featured tag; the console sets and clears the flag; import never overrides staff', async () => {
  const w = await makeWorld();
  const older = seedJob(w, { site: 'ie', title: 'Older Featured Ecologist', posted_at: '2026-10-01T09:00:00Z' });
  seedJob(w, { site: 'ie', title: 'Newest Plain Engineer', posted_at: '2026-11-05T09:00:00Z' });
  flag(w, older, 1);
  let list = await html(w, 'greenjobs.ie', '/ie/jobs/');
  assert.ok(list.indexOf('>Older Featured Ecologist<') < list.indexOf('>Newest Plain Engineer<'), 'featured first');
  const row = list.slice(list.lastIndexOf('<article', list.indexOf('>Older Featured Ecologist<')), list.indexOf('</article>', list.indexOf('>Older Featured Ecologist<')));
  assert.match(row, /class="row row--feat"/);
  assert.match(row, /<span class="tag tag--feat">Featured<\/span>/);
  const plain = list.slice(list.lastIndexOf('<article', list.indexOf('>Newest Plain Engineer<')), list.indexOf('</article>', list.indexOf('>Newest Plain Engineer<')));
  assert.doesNotMatch(plain, /tag--feat/);
  // #gj-data carries the flag for jobs.js (sort + tag)
  assert.match(list, /"featured":true/);

  // console: create featured, then clear it
  const res = await w.fetch(await adminRequest('POST', '/api/admin/jobs', { body: validJobBody({ title: 'Console Featured Role', featured: true, sectors: ['Solar energy'], job_type: 'Permanent', workplace: 'hybrid', region: 'Dublin' }) }));
  assert.equal(res.status, 201, await res.clone().text());
  const { id } = JSON.parse(await res.text());
  assert.deepEqual(w.db.q('SELECT featured, source FROM job_flags WHERE job_id = ?1', id), [{ featured: 1, source: 'console' }]);
  const view = JSON.parse(await (await w.fetch(await adminRequest('GET', `/api/admin/jobs/${encodeURIComponent(id)}`))).text());
  assert.equal(view.featured, true);
  const bad = await w.fetch(await adminRequest('PUT', `/api/admin/jobs/${encodeURIComponent(id)}`, { body: { version: view.version, featured: 'yes' } }));
  assert.equal(bad.status, 400);
  const off = await w.fetch(await adminRequest('PUT', `/api/admin/jobs/${encodeURIComponent(id)}`, { body: { version: view.version, featured: false } }));
  assert.equal(off.status, 200, await off.clone().text());
  assert.deepEqual(w.db.q('SELECT featured, source FROM job_flags WHERE job_id = ?1', id), [{ featured: 0, source: 'console' }]);

  // an import re-run (source 'import') never overwrites the staff choice; it does update an import-set flag
  const Q = await workerModule('sql_0003.js');
  w.db.sqlite.prepare(Q.JOB_FLAGS_UPSERT).run(id, 1, 'import', '2026-11-09T09:00:00Z');
  assert.deepEqual(w.db.q('SELECT featured, source FROM job_flags WHERE job_id = ?1', id), [{ featured: 0, source: 'console' }]);
  w.db.sqlite.prepare(Q.JOB_FLAGS_UPSERT).run(older, 0, 'import', '2026-11-09T09:00:00Z');
  w.db.sqlite.prepare(Q.JOB_FLAGS_UPSERT).run(older, 0, 'import', '2026-11-10T09:00:00Z'); // idempotent re-run: no change
  assert.deepEqual(w.db.q('SELECT featured, updated_at FROM job_flags WHERE job_id = ?1', older), [{ featured: 0, updated_at: '2026-11-09T09:00:00Z' }]);
  list = await html(w, 'greenjobs.ie', '/ie/jobs/');
  assert.ok(list.indexOf('>Newest Plain Engineer<') < list.indexOf('>Older Featured Ecologist<'), 'unflagged: back to newest first');
});

test('pyNameNorm matches strategies_import.name_norm on the captured employer keys', async () => {
  const { pyNameNorm } = await workerModule('render/brand.js');
  for (const site of ['ie', 'uk']) for (const [norm, e] of Object.entries(BRAND.sites[site].employers)) assert.equal(pyNameNorm(e.name), norm, e.name);
  assert.equal(pyNameNorm("'Acme Renewables Ltd."), 'acme renewables');
});
