// H10 (Rashieda, "Logos", 11 Dec 2026): a visitor who arrives from a specialist board's own domain sees that board's
// supplied logo in the header. Production forwards (Cloudflare bulk redirects, ops/generated/bulk_redirects.json,
// checked live 15 Dec) carry only ?sector=, and conservationjobsuk.com and ecologyjobsuk.com forward to the SAME URL.
// This file pins: the 8 boards match the 8 forwarded domains, every logo file is the supplied one (name carries its
// content hash), and, by running main.js's own header code, the logo, board and destination for every specialist
// domain on both editions with today's forwards, plus the same with ?board= forwards (forward compatible).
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
const BULK = JSON.parse(read('execution/gtm_client_workflows/greenjobs_redesign/ops/generated/bulk_redirects.json'));
const DIR = new URL('deliverables/greenjobs_redesign_2026-09-22/src/assets/boards/', ROOT);

// the BOARDS table and the rule, lifted out of main.js and run with a stand-in for the tab's stored board
const src = MAIN.slice(MAIN.indexOf('var BOARDS = {'), MAIN.indexOf('function paintBoard('));
assert.ok(src.includes('function boardOfSector('), 'main.js: BOARDS and boardOfSector found');
const box = { stored: null };
vm.runInNewContext(src.replace(/function sget\([^]*?\n/, 'function sget() { return box.stored; }\n') + '\nbox.BOARDS = BOARDS; box.pick = boardOfSector;', { box });
const { BOARDS, pick } = box;

// the whole header block (table, rule, paint, page-load pick), run against a stub page
const BLOCK = MAIN.slice(MAIN.indexOf('var BOARDS = {'), MAIN.indexOf('window.GJsay'));
function land(edition, url, stored = null) {
  const store = new Map(stored ? [['gj-board', stored]] : []);
  const attrs = (o) => ({ ...o, a: {}, getAttribute(k) { return k in this.a ? this.a[k] : null; }, setAttribute(k, v) { this.a[k] = String(v); }, removeAttribute(k) { delete this.a[k]; } });
  const img = attrs({ src: '/uk/assets/greenjobs-logo.svg', alt: 'GreenJobs', className: '' });
  const anchor = attrs({});
  anchor.a['aria-label'] = 'GreenJobs UK, home';
  const ctx = {
    ED: edition, G: {}, window: { location: { search: new URL(url).search } },
    body: { getAttribute: (k) => (k === 'data-root' ? '/uk/' : null) },
    sessionStorage: { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, v) },
    $: (sel, el) => (sel === '.hdr .logo' ? anchor : sel === 'img' && el === anchor ? img : null),
  };
  vm.runInNewContext(BLOCK, ctx);
  return { board: img.getAttribute('data-board'), src: img.src, alt: img.alt, label: anchor.getAttribute('aria-label'), stored: store.get('gj-board') || null };
}

const DOMAINS = Object.fromEntries([...COMMON.slice(COMMON.indexOf('SECTOR_DOMAINS = {'), COMMON.indexOf('NOT_A_DOMAIN')).matchAll(/"([a-z]+uk\.com)":\s*"([^"]+)"/g)].map((m) => [m[1], m[2]]));
const keyOf = (d) => d.replace(/uk\.com$/, '');
const SHARED = new Set(['conservationjobs', 'ecologyjobs']);
const bulkTarget = (d) => BULK.items.find((i) => i.redirect.source_url === `${d}/`).redirect;

test('the 8 boards are the 8 forwarded specialist domains, each with its own sector', () => {
  assert.equal(Object.keys(DOMAINS).length, 8);
  assert.deepEqual(Object.keys(BOARDS).sort(), Object.keys(DOMAINS).map(keyOf).sort());
  for (const [d, sector] of Object.entries(DOMAINS)) assert.equal(BOARDS[keyOf(d)][2], sector.toLowerCase(), d);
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

test('production forwards: every specialist domain (both hosts, any path) lands on the UK job search filtered to its sector', () => {
  assert.equal(FORWARD.domains.length, 8);
  for (const row of FORWARD.domains) {
    assert.deepEqual(row.hosts.slice().sort(), [row.domain, `www.${row.domain}`].sort(), row.domain);
    const r = bulkTarget(row.domain);
    assert.equal(r.target_url, row.target, `${row.domain}: forward map and bulk list agree`);
    assert.equal(r.status_code, 301);
    assert.equal(r.include_subdomains, true, `${row.domain}: www. forwards too`);
    assert.equal(r.subpath_matching, true, `${row.domain}: deep links forward too`);
    const u = new URL(row.target);
    assert.equal(u.origin + u.pathname, 'https://www.greenjobs.co.uk/uk/jobs/', `${row.domain}: UK edition job search`);
    assert.equal(u.searchParams.get('sector'), DOMAINS[row.domain], row.domain);
  }
  // no specialist domain forwards to the IE edition
  assert.ok(!BULK.items.some((i) => /jobsuk\.com/.test(i.redirect.source_url) && /greenjobs\.ie/.test(i.redirect.target_url)));
});

for (const forwards of ['today (?sector= only)', 'with ?board= (if the bulk redirects are regenerated)']) {
  test(`UK edition, forwards ${forwards}: each domain shows its own logo, or the GreenJobs logo, never another board's`, () => {
    for (const row of FORWARD.domains) {
      const k = keyOf(row.domain), url = new URL(row.target);
      if (forwards.startsWith('with')) url.searchParams.set('board', k);
      const got = land('uk', url.href);
      if (SHARED.has(k) && forwards.startsWith('today')) {
        assert.equal(got.board, null, `${row.domain}: shares its forward URL, so the GreenJobs logo stays`);
        assert.equal(got.src, '/uk/assets/greenjobs-logo.svg', row.domain);
        assert.equal(got.label, 'GreenJobs UK, home', row.domain);
        continue;
      }
      assert.equal(got.board, k, row.domain);
      assert.equal(got.src, `/uk/assets/boards/${k}-${BOARDS[k][1]}.jpg`, row.domain);
      assert.equal(got.alt, `${BOARDS[k][0]}, part of GreenJobs`, row.domain);
      assert.equal(got.label, `${BOARDS[k][0]}, part of GreenJobs UK, home`, row.domain);
      assert.equal(got.stored, k, `${row.domain}: kept for the tab session`);
    }
  });
}

test('IE edition: no specialist domain forwards there, and no URL changes its header logo', () => {
  for (const row of FORWARD.domains) {
    const url = new URL(row.target.replace('https://www.greenjobs.co.uk/uk/', 'https://www.greenjobs.ie/ie/'));
    url.searchParams.set('board', keyOf(row.domain));
    const got = land('ie', url.href, keyOf(row.domain));
    assert.equal(got.board, null, row.domain);
    assert.equal(got.src, '/uk/assets/greenjobs-logo.svg', row.domain);
  }
});

test('a Conservation or Ecology visitor who already has the board stored keeps it on the shared sector', () => {
  const t = FORWARD.domains.find((r) => r.domain === 'conservationjobsuk.com').target;
  assert.equal(land('uk', t, 'conservationjobs').board, 'conservationjobs');
  assert.equal(land('uk', t, 'ecologyjobs').board, 'ecologyjobs');
  assert.equal(land('uk', t, 'windjobs').board, 'windjobs', 'a sector without one board leaves the stored choice alone');
  assert.equal(land('uk', 'https://www.greenjobs.co.uk/uk/jobs/?board=evil&sector=x').board, null, 'unknown ?board= ignored');
});

test('picking a board from a sector: unique sectors pick their board; the shared sector never guesses', () => {
  box.stored = null;
  for (const k of Object.keys(BOARDS)) if (!SHARED.has(k)) assert.equal(pick(BOARDS[k][2]), k);
  assert.equal(pick('Wind  Energy '), 'windjobs', 'case and spacing do not matter');
  assert.equal(pick('Ecology, nature recovery & biodiversity'), '', 'shared sector, nothing stored: no board');
  assert.equal(pick('conservation and ecology'), 'conservationjobs', 'the Conservation link in the client mail');
  box.stored = 'conservationjobs';
  assert.equal(pick('Ecology, nature recovery & biodiversity'), 'conservationjobs', 'a Conservation visitor keeps Conservation');
  box.stored = 'ecologyjobs';
  assert.equal(pick('Ecology, nature recovery & biodiversity'), 'ecologyjobs');
  box.stored = 'windjobs';
  assert.equal(pick('Ecology, nature recovery & biodiversity'), '');
  assert.equal(pick('Solar energy'), 'solarjobs', 'moving to another board\'s sector moves the logo');
  assert.equal(pick(''), '');
  assert.equal(pick('Planning & policy'), '', 'a sector with no board leaves the choice alone');
});

test('only a known board name can change the logo, and only on the UK edition', () => {
  assert.match(MAIN, /bq && BOARDS\[bq\[1\]\] \? bq\[1\]/, '?board= is checked against the table before use');
  assert.match(MAIN, /function setBoard\(k\) \{ if \(ED === 'uk' && BOARDS\[k\]\)/, 'UK only, known board only');
  assert.doesNotMatch(src, /https?:/, 'logo paths are built from the table, never from the URL');
});
