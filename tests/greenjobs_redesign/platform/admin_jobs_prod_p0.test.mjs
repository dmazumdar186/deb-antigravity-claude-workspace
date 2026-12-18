// P0 6 Dec 2026 (promote of a8f794d4, Worker 84ee9375, rolled back): a signed-in staff member's console answered
// GET /api/admin/jobs = 500 on IE and UK. Root cause: the list query scanned every job of the site (19.5k on ie) with
// 4 LEFT JOIN lookups per row and a temp-B-tree sort, plus a COUNT joined to employers (~150k D1 rows per load); two
// consoles loading together overloaded D1 and the query threw -> handled 500 'internal'. Staging smoke never signs in
// through Access and the production smoke is read-only, so nothing offline exercised this path with production vars.
// This test runs the real Worker with [env.production.vars] as committed and a valid-shaped Access staff identity,
// sends the console's own request, and EXPLAINs every SQL the list ran: no full sort, no per-row employers join.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';
import { AUD, REPO, TEAM, adminRequest, makeWorld, seedJob } from './helpers.mjs';

const TOML = readFileSync(resolve(REPO, 'execution/gtm_client_workflows/greenjobs_redesign/platform_worker/wrangler.toml'), 'utf8');

function productionVars(toml) {
  const sec = toml.split(/^\[env\.production\.vars\]\s*$/m)[1].split(/^\[/m)[0];
  const out = {};
  for (const m of sec.matchAll(/^([A-Z0-9_]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/gm)) out[m[1]] = m[2] ?? m[3];
  return out;
}

async function prodWorld(nJobs = 300) {
  const vars = productionVars(TOML);
  assert.ok(vars.STAFF_EMAILS && vars.HOST_SITE_MAP, 'production vars parsed');
  // Only the Access team/aud are swapped for the test key pair; every other production var is as committed.
  const w = await makeWorld({ ...vars, ACCESS_TEAM_DOMAIN: TEAM, ACCESS_AUD: AUD });
  for (let i = 0; i < nJobs; i++) seedJob(w, { site: i % 3 === 0 ? 'uk' : 'ie', title: i % 10 === 0 ? 'Solar Lead' : 'Wind Engineer', status: i % 7 === 0 ? 'closed' : 'live' });
  w.db.sqlite.exec("UPDATE jobs SET updated_at = printf('2026-11-%02dT10:00:00Z', 1 + (rowid % 28))");
  const staff = vars.STAFF_EMAILS.split(',')[0].trim();
  return { w, staff };
}

const CONSOLE_QS = '?limit=50&offset=0&q=&status=&employer=';

for (const host of ['www.greenjobs.ie', 'www.greenjobs.co.uk']) {
  test(`P0: production vars + Access staff identity -> GET /api/admin/jobs = 200 on ${host}`, async () => {
    const { w, staff } = await prodWorld();
    const page = await w.fetch(await adminRequest('GET', '/admin/', { host, claims: { email: staff } }));
    assert.equal(page.status, 200);
    const r = await w.fetch(await adminRequest('GET', `/api/admin/jobs${CONSOLE_QS}`, { host, claims: { email: staff } }));
    assert.equal(r.status, 200);
    const b = await r.json();
    const site = host.endsWith('.ie') ? 'ie' : 'uk';
    assert.equal(b.total, w.db.q('SELECT COUNT(*) AS n FROM jobs WHERE site = ?1', site)[0].n);
    assert.equal(b.jobs.length, 50);
    assert.equal(b.next_offset, 50);
    const sorted = [...b.jobs].sort((a, c) => (c.updated_at.localeCompare(a.updated_at)) || a.id.localeCompare(c.id));
    assert.deepEqual(b.jobs.map((j) => j.id), sorted.map((j) => j.id), 'newest first, id tie-break');
  });
}

test('P0: filters still combine (status, q, employer) with the same totals as a direct count', async () => {
  const { w, staff } = await prodWorld();
  const get = async (qs) => (await w.fetch(await adminRequest('GET', `/api/admin/jobs${qs}`, { host: 'www.greenjobs.ie', claims: { email: staff } }))).json();
  const n = (sql) => w.db.q(sql)[0].n;
  assert.equal((await get('?status=closed')).total, n("SELECT COUNT(*) AS n FROM jobs WHERE site='ie' AND status='closed'"));
  assert.equal((await get('?q=SOLAR')).total, n("SELECT COUNT(*) AS n FROM jobs WHERE site='ie' AND instr(lower(title),'solar')>0"));
  assert.equal((await get('?q=solar&status=live&employer=acme')).total,
    n("SELECT COUNT(*) AS n FROM jobs WHERE site='ie' AND status='live' AND instr(lower(title),'solar')>0"));
  assert.equal((await get('?employer=nobody-here')).total, 0);
  const all = [];
  for (let off = 0; off !== null;) { const b = await get(`?limit=40&offset=${off}`); all.push(...b.jobs.map((j) => j.id)); off = b.next_offset; }
  assert.equal(new Set(all).size, n("SELECT COUNT(*) AS n FROM jobs WHERE site='ie'"), 'paging walks every job once');
});

test('P0: the console list never sorts the whole site nor joins employers into the unfiltered count (query plan)', async () => {
  const { w, staff } = await prodWorld(50);
  for (const qs of [CONSOLE_QS, '?status=live', '?q=wind&employer=acme']) {
    w.db.log.length = 0;
    const r = await w.fetch(await adminRequest('GET', `/api/admin/jobs${qs}`, { host: 'www.greenjobs.ie', claims: { email: staff } }));
    assert.equal(r.status, 200, qs);
    const sqls = w.db.log.filter((s) => /FROM jobs j/.test(s));
    assert.equal(sqls.length, 2, `list + count for ${qs}`);
    for (const sql of sqls) {
      const params = (sql.match(/\?\d+/g) || []).reduce((m, p) => Math.max(m, Number(p.slice(1))), 0);
      const plan = w.db.sqlite.prepare(`EXPLAIN QUERY PLAN ${sql}`).all(...Array(params).fill(null)).map((x) => x.detail).join(' | ');
      assert.doesNotMatch(plan, /TEMP B-TREE/, `no full sort: ${plan}`);
      assert.doesNotMatch(plan, /\bSCAN j\b/, `no full table scan: ${plan}`);
      if (/COUNT\(\*\)/.test(sql) && !/employer=/.test(qs)) assert.doesNotMatch(sql, /employers/, 'unfiltered count has no employers join');
      if (!/COUNT\(\*\)/.test(sql)) assert.match(plan, /jobs_site_updated/, `list walks the (site, updated_at) index: ${plan}`);
    }
  }
});

test('P0: migration 0016 is additive and has its down file', () => {
  const up = readFileSync(resolve(REPO, 'deliverables/greenjobs_migration_2026-11-06/build/d1/migrations/0016_admin_jobs_index.sql'), 'utf8');
  const sql = up.replace(/--[^\n]*/g, '').trim();
  assert.match(sql, /^CREATE INDEX IF NOT EXISTS jobs_site_updated ON jobs \(site, updated_at DESC, id\);$/);
  assert.ok(readFileSync(resolve(REPO, 'deliverables/greenjobs_migration_2026-11-06/build/d1/migrations_down/0016_admin_jobs_index.down.sql'), 'utf8').includes('DROP INDEX IF EXISTS jobs_site_updated'));
});
