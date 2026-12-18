// Client logo (Rashieda Ely, client email 4 Dec 2026): a job staff post in admin "Post a job" for the new client
// "Energy & Climate Intelligence Unit" (eciu.net) shows its logo. The console stores employers.name_norm with
// admin.js nameNorm; the Worker's logoFor resolves it from BRAND (brand_live.json employers, by normalised name).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { logoFor, pyNameNorm } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/brand.js';
import { nameNorm } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/admin.js';
import { REPO } from './helpers.mjs';

const SRC = resolve(REPO, 'deliverables/greenjobs_redesign_2026-09-22/src');
const FILE = 'Logo_eciu.jpg';
const VARIANTS = ['Energy & Climate Intelligence Unit', 'Energy and Climate Intelligence Unit', 'ECIU', 'Energy & Climate Intelligence Unit (ECIU)'];

test('a staff-posted ECIU job resolves to the client logo for every employer-name variant, on both sites', () => {
  assert.equal(nameNorm('Energy & Climate Intelligence Unit'), 'energy climate intelligence unit', '"&" normalises to a space');
  for (const site of ['ie', 'uk']) {
    for (const name of VARIANTS) {
      // a new console job: slug not in the job map, employer_norm as admin.js stores it
      const got = logoFor(site, 'gj-00000000-0000-4000-8000-000000000000', nameNorm(name), name);
      assert.equal(got.logo, FILE, `${site} ${name}`);
      assert.deepEqual([got.lw, got.lh], [600, 210]);
      assert.equal(pyNameNorm(name), nameNorm(name), `${name}: Worker and console keys agree`);
    }
    assert.equal(logoFor(site, 'gj-x', nameNorm('Energy Climate Consultants'), 'Energy Climate Consultants').logo, '', 'no false match');
  }
});

test('ECIU logo file matches its manifest row (client email source, sha256, size under 40 KB)', () => {
  const brand = JSON.parse(readFileSync(resolve(SRC, 'data/brand_live.json'), 'utf8'));
  const meta = brand.files[`assets/logos/${FILE}`];
  assert.equal(meta.source, 'client email, Rashieda Ely, 4 Dec 2026');
  const bytes = readFileSync(resolve(SRC, 'assets/logos', FILE));
  assert.equal(createHash('sha256').update(bytes).digest('hex'), meta.sha256);
  assert.equal(bytes.length, meta.bytes);
  assert.ok(bytes.length < 40 * 1024);
  assert.ok(meta.original.sha256.startsWith('c938f75768c123dc'));
});
