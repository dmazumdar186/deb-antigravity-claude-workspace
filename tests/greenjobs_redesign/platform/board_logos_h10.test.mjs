// H10 (Rashieda, "Logos", 11 Dec 2026): a visitor who arrives from a specialist board's own domain sees that board's
// supplied logo in the header. The board is keyed on the DOMAIN, because conservationjobsuk.com and ecologyjobsuk.com
// forward to the same sector. This file pins: the 8 boards match the 8 forwarded domains, every logo file is the
// supplied one (name carries its content hash), the forwards carry ?board=, and the pick-a-board rule.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { createHash } from 'node:crypto';
import vm from 'node:vm';

const ROOT = new URL('../../../', import.meta.url);
const read = (p) => readFileSync(new URL(p, ROOT), 'utf8');
const MAIN = read('deliverables/greenjobs_redesign_2026-09-22/src/js/main.js');
const COMMON = read('execution/gtm_client_workflows/greenjobs_redesign/ops/common.py');
const FORWARD = JSON.parse(read('deliverables/greenjobs_migration_2026-11-06/build/dns/network_forward_map.json'));
const BULK = read('execution/gtm_client_workflows/greenjobs_redesign/ops/generated/bulk_redirects.json');
const DIR = new URL('deliverables/greenjobs_redesign_2026-09-22/src/assets/boards/', ROOT);

// the BOARDS table and the rule, lifted out of main.js and run with a stand-in for the tab's stored board
const src = MAIN.slice(MAIN.indexOf('var BOARDS = {'), MAIN.indexOf('function paintBoard('));
assert.ok(src.includes('function boardOfSector('), 'main.js: BOARDS and boardOfSector found');
const box = { stored: null };
vm.runInNewContext(src.replace(/function sget\([^]*?\n/, 'function sget() { return box.stored; }\n') + '\nbox.BOARDS = BOARDS; box.pick = boardOfSector;', { box });
const { BOARDS, pick } = box;

const DOMAINS = Object.fromEntries([...COMMON.slice(COMMON.indexOf('SECTOR_DOMAINS = {'), COMMON.indexOf('NOT_A_DOMAIN')).matchAll(/"([a-z]+uk\.com)":\s*"([^"]+)"/g)].map((m) => [m[1], m[2]]));

test('the 8 boards are the 8 forwarded specialist domains, each with its own sector', () => {
  assert.equal(Object.keys(DOMAINS).length, 8);
  assert.deepEqual(Object.keys(BOARDS).sort(), Object.keys(DOMAINS).map((d) => d.replace(/uk\.com$/, '')).sort());
  for (const [d, sector] of Object.entries(DOMAINS)) assert.equal(BOARDS[d.replace(/uk\.com$/, '')][2], sector.toLowerCase(), d);
});

test('every board has exactly one logo file, a JPEG whose name carries its own content hash', () => {
  const files = readdirSync(DIR).sort();
  assert.deepEqual(files, Object.keys(BOARDS).map((k) => `${k}-${BOARDS[k][1]}.jpg`).sort());
  for (const f of files) {
    const buf = readFileSync(new URL(f, DIR));
    assert.equal(createHash('sha256').update(buf).digest('hex').slice(0, 8), f.slice(-12, -4), f);
    assert.deepEqual([buf[0], buf[1], buf[2]], [0xff, 0xd8, 0xff], `${f} is a JPEG`);
    assert.ok(buf.length < 60000, `${f} stays small (${buf.length} bytes)`);
  }
});

test('every specialist domain forwards to the UK job search with its own board and sector', () => {
  assert.equal(FORWARD.domains.length, 8);
  for (const row of FORWARD.domains) {
    const u = new URL(row.target);
    assert.equal(u.origin + u.pathname, 'https://www.greenjobs.co.uk/uk/jobs/', row.domain);
    assert.equal(u.searchParams.get('board'), row.domain.replace(/uk\.com$/, ''), row.domain);
    assert.equal(u.searchParams.get('sector'), DOMAINS[row.domain], row.domain);
    assert.ok(BULK.includes(row.target), `${row.domain}: the bulk redirect list carries the same target`);
  }
  const targets = FORWARD.domains.map((r) => r.target);
  assert.equal(new Set(targets).size, 8, 'no two domains share a target, so no two share a logo');
});

test('picking a board from a sector: unique sectors pick their board; the shared sector never shows the wrong logo', () => {
  box.stored = null;
  for (const k of Object.keys(BOARDS)) if (!/^(conservation|ecology)jobs$/.test(k)) assert.equal(pick(BOARDS[k][2]), k);
  assert.equal(pick('Wind  Energy '), 'windjobs', 'case and spacing do not matter');
  assert.equal(pick('Ecology, nature recovery & biodiversity'), 'ecologyjobs', 'shared sector, nothing stored: Ecology');
  assert.equal(pick('conservation and ecology'), 'conservationjobs', 'the Conservation link in the client mail');
  box.stored = 'conservationjobs';
  assert.equal(pick('Ecology, nature recovery & biodiversity'), 'conservationjobs', 'a Conservation visitor keeps Conservation');
  box.stored = 'windjobs';
  assert.equal(pick('Ecology, nature recovery & biodiversity'), 'ecologyjobs');
  assert.equal(pick('Solar energy'), 'solarjobs', 'moving to another board\'s sector moves the logo');
  assert.equal(pick(''), '');
  assert.equal(pick('Planning & policy'), '', 'a sector with no board leaves the choice alone');
});

test('only a known board name can change the logo, and only on the UK edition', () => {
  assert.match(MAIN, /bq && BOARDS\[bq\[1\]\] \? bq\[1\]/, '?board= is checked against the table before use');
  assert.match(MAIN, /function setBoard\(k\) \{ if \(ED === 'uk' && BOARDS\[k\]\)/, 'UK only, known board only');
  assert.doesNotMatch(src, /https?:/, 'logo paths are built from the table, never from the URL');
});
