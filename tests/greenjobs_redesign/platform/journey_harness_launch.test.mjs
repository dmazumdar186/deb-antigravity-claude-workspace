// The harness must name a browser that does not start, instead of dying silently at the 120 s file limit.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { launchBrowser } from '../journeys/_helpers/harness.mjs';

const HARNESS = join(dirname(fileURLToPath(import.meta.url)), '..', 'journeys', '_helpers', 'harness.mjs');

test('a launch that fails once is repeated once, with a time limit below the file limit', async () => {
  const seen = [];
  const b = await launchBrowser(async (o) => { seen.push(o.timeout); if (seen.length === 1) throw new Error('Timeout 30000ms exceeded'); return 'browser'; });
  assert.equal(b, 'browser');
  assert.deepEqual(seen, [30_000, 30_000]);
});

test('a launch that fails twice is reported, never a third try', async () => {
  let n = 0;
  await assert.rejects(launchBrowser(async () => { n += 1; throw new Error('no chromium'); }), /no chromium/);
  assert.equal(n, 2);
});

test('a journey that hangs prints its last step before the limit kills it', () => {
  const code = `const h = await import(${JSON.stringify('file://' + HARNESS)}); h.note('remove button pressed'); setInterval(() => {}, 1000);`;
  const r = spawnSync(process.execPath, ['--input-type=module', '-e', code], { encoding: 'utf8', timeout: 6_000, env: { ...process.env, GJ_HANG_NOTE_MS: '1000' } });
  assert.match(r.stderr, /still running after 1 s; last steps:\n.*remove button pressed/);
});
