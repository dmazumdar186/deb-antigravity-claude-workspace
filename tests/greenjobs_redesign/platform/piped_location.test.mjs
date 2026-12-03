// B5.1 (live 2026-12-03): old-platform jobs store multi-select locations joined by "||" ("Dublin|| Louth|| Cork").
// One normaliser (util.displayLocations) runs wherever a location is shown or emitted; D1 keeps the raw value and
// alert matching still reads it raw.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { resolve } from 'node:path';
import test from 'node:test';
import { REPO, makeWorld, seedJob, workerModule } from './helpers.mjs';

const PIPED = 'Dublin|| Louth|| Cork|| Limerick';
// The shell's inline theme script has JS `||`; drop executable scripts (keep JSON-LD) before looking for a raw list.
const noJs = (h) => h.replace(/<script(?![^>]*ld\+json)[^>]*>[\s\S]*?<\/script>/g, '');

test('displayLocations: pipes, spaces, empties, duplicates, plain string, null', async () => {
  const { displayLocations } = await workerModule('util.js');
  assert.equal(displayLocations(PIPED), 'Dublin, Louth, Cork, Limerick');
  assert.equal(displayLocations('Dublin||Louth'), 'Dublin, Louth');
  assert.equal(displayLocations('  Dublin  ||   Louth  '), 'Dublin, Louth');
  assert.equal(displayLocations('Dublin|| || Louth||'), 'Dublin, Louth');
  assert.equal(displayLocations('||'), '');
  assert.equal(displayLocations('Dublin|| dublin|| Cork|| Dublin'), 'Dublin, Cork');
  assert.equal(displayLocations('Cork'), 'Cork');
  assert.equal(displayLocations('London Central, West Yorkshire, England'), 'London Central, West Yorkshire, England');
  assert.equal(displayLocations(null), '');
  assert.equal(displayLocations(undefined), '');
  assert.equal(displayLocations(''), '');
  assert.equal(displayLocations(displayLocations(PIPED)), displayLocations(PIPED), 'idempotent');
});

test('displayLocation (render) runs the pipe normaliser first', async () => {
  const { displayLocation } = await workerModule('render/lib.js');
  assert.equal(displayLocation(PIPED), 'Dublin, Louth, Cork, Limerick');
  assert.equal(displayLocation('London Central|| West Yorkshire|| England'), 'Central London, West Yorkshire');
  assert.equal(displayLocation('Cork|| Cork'), 'Cork');
  // static build parity: build_site.display_location splits "||" the same way
  const ins = [PIPED, 'London Central|| West Yorkshire|| England', 'Cork|| Cork', 'Cork'];
  const code = `import json,sys;sys.path.insert(0,${JSON.stringify(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign'))});import build_site as b;print(json.dumps([b.display_location(x) for x in json.loads(sys.stdin.read())]))`;
  const out = spawnSync('python3', ['-c', code], { input: JSON.stringify(ins), encoding: 'utf8' });
  assert.equal(out.status, 0, out.stderr);
  assert.deepEqual(JSON.parse(out.stdout), ins.map(displayLocation));
});

test('JSON-LD: a multi-place location is one Place per place, no "||"', async () => {
  const { jobJsonLdPayload } = await workerModule('render/lib.js');
  const base = { title: 'T', summary: 's', employer: 'E', url: 'https://greenjobs.ie/ie/jobs/1/', loc_class: 'ie' };
  const p = jobJsonLdPayload({ ...base, location: 'Dublin, Louth' }, 'ie');
  assert.deepEqual(p.jobLocation.map((l) => l.address.addressLocality), ['Dublin', 'Louth']);
  assert.ok(p.jobLocation.every((l) => l['@type'] === 'Place' && l.address.addressCountry === 'IE'));
  const raw = jobJsonLdPayload({ ...base, location: PIPED }, 'ie');
  assert.equal(raw.jobLocation.length, 4);
  assert.doesNotMatch(JSON.stringify(raw), /\|\|/);
  const one = jobJsonLdPayload({ ...base, location: 'Cork' }, 'ie');
  assert.equal(one.jobLocation.address.addressLocality, 'Cork', 'one place keeps the single-object shape');
  const tick = jobJsonLdPayload({ ...base, location: 'Manchester, anywhere in Scotland' }, 'uk');
  assert.equal(tick.jobLocation.address.addressLocality, 'Manchester', 'a nation tick is reach, not a place');
});

test('job page, list row, JSON-LD and /api/jobs carry no "||" for a piped location; D1 keeps the raw value', async () => {
  const w = await makeWorld();
  seedJob(w, { id: 'ie:strat:8601', title: 'Piped Ecologist', location: PIPED });
  const page = await (await w.fetch(new Request('https://greenjobs.ie/ie/jobs/8601/'))).text();
  assert.match(page, /Piped Ecologist/);
  assert.match(page, /Dublin, Louth, Cork, Limerick/);
  assert.doesNotMatch(noJs(page), /\|\|/);
  const ld = [...page.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)].map((m) => JSON.parse(m[1]))
    .find((x) => x['@type'] === 'JobPosting');
  assert.ok(ld, 'JobPosting JSON-LD present');
  assert.deepEqual([].concat(ld.jobLocation).map((l) => l.address.addressLocality), ['Dublin', 'Louth', 'Cork', 'Limerick']);
  const list = await (await w.fetch(new Request('https://greenjobs.ie/ie/jobs/'))).text();
  assert.match(list, /Piped Ecologist/);
  assert.doesNotMatch(noJs(list), /\|\|/);
  for (const path of ['/api/jobs', '/api/jobs?view=board&site=ie', '/api/jobs/ie:strat:8601']) {
    const r = await w.fetch(new Request(`https://greenjobs.ie${path}`));
    assert.equal(r.status, 200, path);
    const t = await r.text();
    assert.match(t, /Dublin, Louth, Cork, Limerick/, path);
    assert.doesNotMatch(t, /\|\|/, path);
  }
  assert.equal(w.db.sqlite.prepare(`SELECT location FROM jobs WHERE id = 'ie:strat:8601'`).get().location, PIPED);
});

test('alert digest email shows the clean list; matching on the raw value still works', async () => {
  const core = await workerModule('listmail/core.js');
  const alerts = await workerModule('listmail/alerts.js');
  const job = { id: 'ie:strat:8602', title: 'Wind Analyst', employer: 'Acme', location: PIPED, region: 'Kerry', sectors_json: '[]' };
  const mail = await alerts.digestEmail('k'.repeat(40), core.board({}, 'ie'), { to: 'a@example.ie', subId: 'ie:alert:1', query: { keywords: 'wind' }, jobs: [job] });
  const blob = JSON.stringify(mail);
  assert.match(blob, /Dublin, Louth, Cork, Limerick/);
  assert.doesNotMatch(blob, /\|\|/);
  assert.equal(alerts.jobMatches(job, alerts.normalizeQuery({ region: 'Louth' })), true, 'raw "||" location still matches a region');
});
