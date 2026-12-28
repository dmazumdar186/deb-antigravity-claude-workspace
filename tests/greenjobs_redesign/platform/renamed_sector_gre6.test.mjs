// GRE-6 (28 Dec 2026): a link that names the sector's old name listed 0 of 169 roles live. It now 301s to the current
// name, keeps every other filter, keeps the ConservationJobs logo on UK, and never loops.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeWorld } from './helpers.mjs';
import { TAXONOMY } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/lib.js';
import { sectorQuery } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/board.js';

const OLD = 'conservation, nature recovery & biodiversity';
const NEW = 'Ecology, nature recovery & biodiversity';
const HOSTS = { ie: 'www.greenjobs.ie', uk: 'www.greenjobs.co.uk' };
const get = (w, site, qs) => w.fetch(new Request(`https://${HOSTS[site]}/${site}/jobs/${qs}`, { redirect: 'manual' }));

test('the target is a live taxonomy sector and the old name is not', () => {
  const names = TAXONOMY.sectors.map((s) => s.name);
  assert.ok(names.includes(NEW));
  assert.ok(!names.some((n) => n.toLowerCase() === OLD));
});

test('old name 301s to the current one on both boards, then renders 200 (no loop)', async () => {
  const w = await makeWorld();
  for (const site of ['ie', 'uk']) {
    for (const s of [OLD, 'Conservation, Nature Recovery & Biodiversity', '  conservation,  nature recovery & biodiversity ']) {
      const r = await get(w, site, `?sector=${encodeURIComponent(s)}`);
      assert.equal(r.status, 301, `${site} ${s}`);
      const to = new URL(r.headers.get('Location'), `https://${HOSTS[site]}`);
      assert.equal(to.host, HOSTS[site]);
      assert.equal(to.pathname, `/${site}/jobs/`);
      assert.equal(to.searchParams.get('sector'), NEW);
      assert.equal(to.searchParams.get('board'), site === 'uk' ? 'conservationjobs' : null);
      assert.equal((await get(w, site, to.search)).status, 200);
    }
  }
});

test('other filters survive; a list is mapped and de-duplicated; an explicit board is kept', () => {
  const q = (site, o) => new URLSearchParams(sectorQuery(site, new URLSearchParams(o)));
  const a = q('uk', { q: 'bat survey', sector: OLD, loc: 'Wales', page: '2', board: 'ecologyjobs' });
  assert.deepEqual([a.get('q'), a.get('loc'), a.get('page'), a.get('board'), a.get('sector')], ['bat survey', 'Wales', '2', 'ecologyjobs', NEW]);
  assert.equal(q('uk', { sector: `${OLD}|${NEW}|Wind energy` }).get('sector'), `${NEW}|Wind energy`);
});

// Contract changed 28 Dec (H30): 'conservation' used to be left alone here, and that link listed 0 roles.
test('exact names, an empty value and no value do not redirect', async () => {
  const w = await makeWorld();
  for (const s of [NEW, 'Wind energy|Solar energy', '', '|', ' ']) {
    assert.equal(sectorQuery('uk', new URLSearchParams({ sector: s })), '', s);
    assert.equal((await get(w, 'uk', `?sector=${encodeURIComponent(s)}`)).status, 200, s);
  }
  assert.equal((await get(w, 'uk', '')).status, 200);
});
