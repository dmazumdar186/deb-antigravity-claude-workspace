// Eye review r5 (2026-11-21, deliverables/greenjobs_migration_2026-11-06/qa/EYE_REVIEW_2026-11-21_r5.md), proven on the
// real Worker over SQLite-backed D1 loaded with the STAGING SEED (staging_seed.py), against the static board built from
// the same normalised set (build_site.normalise). No network.
//   R5-1  every job with a logo on the static board renders that logo on its Worker job page and list card (one
//         matcher, one data set: build_site.logo_maps -> BRAND -> render/brand.js logoFor)
//   R5-2  the featured flag reaches D1 (job_flags): the Worker list and its search results pin featured roles first
//         and tag them, as the static home does
//   R5-3  a banner links to its employer's search only while that employer has live roles, else to the advertiser's
//         own site; never to an empty result page (decided per request)
//   R5-4/R5-7/R5-8  ad label, employer-only tiles, no internal D1 key shown, no plain-http ad link
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';
import { REPO, freezeDate, makeWorld, seedJob, workerModule } from './helpers.mjs';

const GJ = resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign');
const SRC = resolve(REPO, 'deliverables/greenjobs_redesign_2026-09-22/src');
const HOST = { ie: 'greenjobs.ie', uk: 'greenjobs.co.uk' };
const get = (host, path) => new Request(`https://${host}${path}`);
const text = async (w, host, path) => {
  const r = await w.fetch(get(host, path));
  return { status: r.status, body: await r.text() };
};
const unesc = (s) => s.replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>');
/** A list card by D1 id (the Worker's data-id) or by public id (the static board's). */
const cardOf = (page, id, site = '') => {
  const key = site && !String(id).includes(':') ? (/^\d+$/.test(id) ? `${site}:strat:${id}` : `${site}:${id.replace('-', ':')}`) : id;
  const at = page.indexOf(`data-id="${key}"`);
  return at < 0 ? '' : page.slice(page.lastIndexOf('<article', at), page.indexOf('</article>', at));
};

let SEED = null;
/** The staging seed (seed.sql) + the static board's per-job logo and featured flag from the same normalised set. */
function stagingSeed() {
  if (SEED) return SEED;
  const out = resolve(REPO, '.tmp/test_staging_seed_r5');
  mkdirSync(out, { recursive: true });
  execFileSync('python3', [resolve(GJ, 'staging_seed.py'), '--env', 'staging', '--seed-date', '2026-11-20',
    '--gaia-feed', resolve(REPO, 'tests/greenjobs_redesign/fixtures/gaia_d1/feed_small.json'), '--out', out], { encoding: 'utf8' });
  const py = `
import json, sys
from datetime import date
from pathlib import Path
sys.path.insert(0, ${JSON.stringify(GJ)})
import build_site as bs
src = Path(${JSON.stringify(SRC)}); out = Path(${JSON.stringify(out)})
res = {}
for ed in ("ie", "uk"):
    raw = json.loads((out / "data" / f"{ed}.json").read_text(encoding="utf-8"))
    d = bs.normalise(raw, ed, src, src / "assets" / "logos", date(2026, 11, 20), out / "data")
    res[ed] = [{"id": j["id"], "employer": j["employer"], "logo": j["logo"], "featured": bool(j["featured"]), "posted": j["posted"], "title": j["title"]} for j in d["jobs"]]
print(json.dumps(res))
`;
  const stat = JSON.parse(execFileSync('python3', ['-c', py], { encoding: 'utf8', maxBuffer: 64 << 20 }));
  SEED = { sql: readFileSync(resolve(out, 'seed.sql'), 'utf8'), stat };
  return SEED;
}

async function seededWorld() {
  const { sql, stat } = stagingSeed();
  const w = await makeWorld();
  w.clock.now = new Date('2026-11-20T10:00:00Z');
  w.db.sqlite.exec(sql);
  w.db.sqlite.exec(sql); // idempotent re-run
  return { w, stat };
}

test('R5-1: every employer logo on the static board also renders on the Worker job page and list card (staging seed)', async () => {
  const { w, stat } = await seededWorld();
  for (const site of ['ie', 'uk']) {
    const withLogo = stat[site].filter((j) => j.logo);
    assert.ok(withLogo.length >= 20, `${site}: static board shows logos (${withLogo.length})`);
    const list = (await text(w, HOST[site], `/${site}/jobs/?page=1`)).body;
    let pages = 0;
    for (const j of stat[site]) {
      const { status, body } = await text(w, HOST[site], `/${site}/jobs/${j.id}/`);
      assert.equal(status, 200, `${site} ${j.id}`);
      const hdr = /<(?:img|span) class="job__logo[^>]*>/.exec(body)?.[0] || '';
      if (j.logo) {
        assert.ok(hdr.startsWith(`<img class="job__logo" src="/assets/logos/${j.logo}"`), `${site} ${j.id} (${j.employer}): static logo ${j.logo}, Worker header ${hdr}`);
        pages += 1;
      } else {
        assert.doesNotMatch(hdr, /^<img/, `${site} ${j.id}: no logo on the static board, none invented on the Worker`);
      }
      // R5-7: the public reference is the public id, never the D1 key
      assert.doesNotMatch(body, new RegExp(`reference ${site}:`), `${site} ${j.id}: internal id shown`);
    }
    assert.equal(pages, withLogo.length);
    // list cards on page 1 carry the same logo
    let cards = 0;
    for (const j of withLogo) {
      const card = cardOf(list, j.id, site);
      cards += Boolean(card);
      if (card) assert.match(card, new RegExp(`src="/assets/logos/${j.logo.replace('.', '\\.')}"`), `${site} list card ${j.id}`);
    }
    assert.ok(cards >= 5, `${site}: list cards with a logo checked (${cards})`);
  }
  // the named r5 cases
  const uk = stat.uk;
  for (const name of ['Dacorum Borough Council', 'Commonland', 'Environmental Standards Scotland (ESS)', 'South Ken Culture Quarter']) {
    const j = uk.find((x) => x.employer === name);
    if (j) assert.ok(j.logo, `${name} has a logo on the static board`);
  }
});

test('R5-1: the Worker logo maps are build_site.logo_maps exactly (one data set)', async () => {
  const { BRAND } = await workerModule('site_assets.gen.js');
  const py = `
import json, sys
from pathlib import Path
sys.path.insert(0, ${JSON.stringify(GJ)})
import build_site as bs
print(json.dumps({ed: bs.logo_maps(Path(${JSON.stringify(SRC)}), ed) for ed in ("ie", "uk")}))
`;
  const want = JSON.parse(execFileSync('python3', ['-c', py], { encoding: 'utf8', maxBuffer: 64 << 20 }));
  for (const site of ['ie', 'uk']) {
    assert.deepEqual(BRAND[site].logo_by_job, want[site].by_job, `${site} by_job`);
    assert.deepEqual(BRAND[site].logo_by_name, want[site].by_name, `${site} by_name`);
    assert.deepEqual(BRAND[site].dims, want[site].dims, `${site} dims`);
  }
});

test('R5-2: featured roles from the seed are pinned first and tagged on the Worker list and its search results', async () => {
  const { w, stat } = await seededWorld();
  for (const site of ['ie', 'uk']) {
    const d1 = (id) => (/^\d+$/.test(id) ? `${site}:strat:${id}` : `${site}:${id.replace('-', ':')}`);
    const feat = new Set(stat[site].filter((j) => j.featured).map((j) => d1(j.id)));
    assert.ok(feat.size >= 1, `${site}: the static board has featured roles`);
    const rows = w.db.q(`SELECT f.job_id FROM job_flags f JOIN jobs j ON j.id = f.job_id WHERE j.site = ?1 AND f.featured = 1`, site);
    assert.equal(rows.length, feat.size, `${site}: job_flags carries every featured role`);
    const list = (await text(w, HOST[site], `/${site}/jobs/`)).body;
    const ids = [...list.matchAll(/<article class="row( row--feat)?" data-id="([^"]+)"/g)].map((m) => [m[2], Boolean(m[1])]);
    assert.ok(ids.length > 0);
    const k = Math.min(feat.size, ids.length);
    assert.ok(ids.slice(0, k).every(([id, f]) => f && feat.has(id)), `${site}: featured first`);
    for (const [id, f] of ids) {
      assert.equal(f, feat.has(id), `${site} ${id}: row--feat`);
      assert.equal(/tag--feat/.test(cardOf(list, id)), feat.has(id), `${site} ${id}: Featured badge`);
    }
    // search results keep featured first
    const anyFeat = stat[site].find((j) => j.featured);
    const word = anyFeat.employer.split(/\s+/)[0];
    const res = (await text(w, HOST[site], `/${site}/jobs/?q=${encodeURIComponent(word)}`)).body;
    const rids = [...res.matchAll(/<article class="row( row--feat)?" data-id="([^"]+)"/g)].map((m) => Boolean(m[1]));
    assert.ok(rids.length && rids[0], `${site}: search "${word}" lists a featured role first`);
    assert.deepEqual(rids, [...rids].sort((a, b) => Number(b) - Number(a)), `${site}: search featured block first`);
  }
});

const adLinks = (page) => [...page.matchAll(/<a class="ad (ad--ban|ad--fea)" href="([^"]+)"[^>]*><img src="[^"]+" alt="([^"]*)"/g)]
  .map((m) => ({ cls: m[1], href: unesc(m[2]), alt: unesc(m[3]) }));

test('R5-3: every banner and tile lands on roles or on the advertiser\'s own site, never an empty result (staging seed)', async (t) => {
  freezeDate(t);
  const { w } = await seededWorld();
  for (const site of ['ie', 'uk']) {
    for (const path of [`/${site}/jobs/`, `/${site}/jobs/${w.db.q('SELECT id FROM jobs WHERE site = ?1 AND status = \'live\' LIMIT 1', site)[0].id.split(':')[2]}/`]) {
      const page = (await text(w, HOST[site], path)).body;
      const ads = adLinks(page);
      assert.ok(ads.length >= 3, `${site} ${path}: ads`);
      for (const a of ads) {
        assert.doesNotMatch(a.href, /__GJ_AD_HREF_/, 'placeholder resolved');
        assert.ok(!a.href.startsWith('http://'), `${a.alt}: plain-http ad link (R5-8)`);
        if (a.href.startsWith('/')) {
          const r = await text(w, HOST[site], a.href);
          assert.equal(r.status, 200, a.href);
          const n = Number(/<b>(\d+)<\/b> roles/.exec(r.body)?.[1] || 0);
          // a leaderboard search link only while it has roles; a Featured Employers tile always stays on the board
          // (operator 3 Dec 2026), so its search may show 0 roles
          assert.ok(n > 0 || !a.href.includes('?q=') || a.cls === 'ad--fea', `${site} ${a.alt}: ${a.href} lands on 0 roles`);
        } else {
          assert.notEqual(a.cls, 'ad--fea', `${a.alt}: a Featured Employers tile links off-site (${a.href})`);
          assert.match(a.href, /^https:\/\//, `${a.alt}: external`);
          assert.doesNotMatch(a.href, /greenjobs\.(ie|co\.uk)\/(browse-jobs|jobboard)|\.asp\b/i, `${a.alt}: never the retired board`);
        }
      }
      // R5-4: a visible label on the leaderboards; tiles are employers only
      assert.match(page, /<aside class="ads ads--top"[^>]*><div class="wrap"><p class="ads__lbl">Advertisement<\/p>/);
      for (const a of ads.filter((x) => x.cls === 'ad--fea')) assert.doesNotMatch(a.alt, /^(Facebook|X|LinkedIn|CV Writers)$/, `${a.alt} is not an employer`);
    }
  }
});

test('R5-3: the target follows live data per request (no roles -> its page on the board; a live role -> its search)', async (t) => {
  freezeDate(t);
  const w = await makeWorld();
  seedJob(w, { site: 'uk', title: 'Unrelated Ecologist', employer: 'Someone Else' });
  const all = (page) => adLinks(page).filter((a) => a.alt === 'Thomson Environmental Consultants');
  const thomson = (page) => all(page).map((a) => a.href);
  const SEARCH = '/uk/jobs/index.html?q=Thomson%20Environmental%20Consultants';
  let links = all((await text(w, HOST.uk, '/uk/jobs/')).body);
  assert.ok(links.some((a) => a.cls === 'ad--ban') && links.some((a) => a.cls === 'ad--fea'), 'Thomson leaderboard + tile');
  // no live roles: the leaderboard opens its own page on the board (client 3 Dec 2026); the tile its search
  assert.ok(links.filter((a) => a.cls === 'ad--ban').every((a) => a.href === '/uk/promoted/thomson-environmental-consultants/index.html'), links.map((a) => a.href).join(' '));
  assert.ok(links.filter((a) => a.cls === 'ad--fea').every((a) => a.href === SEARCH), links.map((a) => a.href).join(' '));
  let hrefs;
  seedJob(w, { site: 'uk', title: 'Senior Ecologist', employer: 'Thomson Environmental Consultants Ltd' });
  hrefs = thomson((await text(w, HOST.uk, '/uk/jobs/')).body);
  assert.ok(hrefs.every((h) => h === SEARCH), hrefs.join(' '));
  const r = await text(w, HOST.uk, hrefs[0]);
  assert.match(r.body, /<b>1<\/b> roles/);
  // the gone page uses the same live set
  const gone = (await text(w, HOST.uk, '/uk/jobs/99999999/')).body;
  assert.ok(thomson(gone).every((h) => h.startsWith('/uk/jobs/index.html?q=')));
});
