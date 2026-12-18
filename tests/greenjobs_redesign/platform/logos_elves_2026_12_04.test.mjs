// Client logo (Rashieda Ely, client email 4 Dec 2026): ELVES (elves.ie), Irish board. A staff-posted job with employer
// "ELVES" or "Elves" resolves to Logo_elves.jpg by normalised name (admin.js nameNorm = brand.js pyNameNorm).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { logoFor, pyNameNorm } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/brand.js';
import { nameNorm } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/admin.js';
import { REPO } from './helpers.mjs';

const SRC = resolve(REPO, 'deliverables/greenjobs_redesign_2026-09-22/src');

test('a staff-posted ELVES job on the Irish board resolves to the client logo (ELVES, Elves)', () => {
  for (const name of ['ELVES', 'Elves']) {
    const got = logoFor('ie', 'gj-00000000-0000-4000-8000-000000000001', nameNorm(name), name);
    assert.equal(got.logo, 'Logo_elves.jpg', name);
    assert.deepEqual([got.lw, got.lh], [600, 330]);
    assert.equal(pyNameNorm(name), 'elves');
  }
  assert.equal(logoFor('ie', 'gj-x', nameNorm('Elveston Ltd'), 'Elveston Ltd').logo, '', 'no false match');
});

test('ELVES logo file matches its manifest row (client email source, sha256)', () => {
  const brand = JSON.parse(readFileSync(resolve(SRC, 'data/brand_live.json'), 'utf8'));
  const meta = brand.files['assets/logos/Logo_elves.jpg'];
  assert.equal(meta.source, 'client email, Rashieda Ely, 4 Dec 2026');
  const bytes = readFileSync(resolve(SRC, 'assets/logos/Logo_elves.jpg'));
  assert.equal(createHash('sha256').update(bytes).digest('hex'), meta.sha256);
  assert.ok(meta.sha256.startsWith('adc99aac1950bf00') && bytes.length === 21336);
});
