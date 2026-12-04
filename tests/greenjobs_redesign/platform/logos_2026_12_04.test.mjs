// Logos (P1, 4 Dec): five live jobs showed the monogram because their employers were missing from the 21 Nov logo
// map (brand_live.json) and the old Strategies host is unreachable. Each logo now comes from the employer's own site
// (manifest: source URL + sha256 in brand_live.json files); the Worker resolves every one by job id AND by employer name.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { logoFor, pyNameNorm } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/brand.js';
import { REPO } from './helpers.mjs';

const SRC = resolve(REPO, 'deliverables/greenjobs_redesign_2026-09-22/src');
const FIVE = [
  ['uk', '11517430', 'Gold Tap Training', 'Logo_83526.png'],
  ['uk', '11517723', 'Raise: Cumbria Community Forest', 'Logo_83527.png'],
  ['uk', '11518256', 'Praeter', 'Logo_83441.png'],
  ['ie', '11519144', 'Department of Housing, Local Government and Heritage (DHLGH)', 'Logo_81237.png'],
  ['uk', '11518978', 'Aether', 'Logo_79953.png'],
];

test('the 5 employers missing from the 21 Nov logo map resolve to their own logo (by job id and by name)', () => {
  const brand = JSON.parse(readFileSync(resolve(SRC, 'data/brand_live.json'), 'utf8'));
  for (const [site, slug, name, file] of FIVE) {
    // by employer name (D1 employers.name_norm, as the Worker passes it): the 21 Nov job capture stays as captured
    const got = logoFor(site, slug, pyNameNorm(name), name);
    assert.equal(got.logo, file, `${name}: job ${slug} by employer name`);
    assert.ok(got.lw >= 200 || got.lh >= 60, `${name}: real size ${got.lw}x${got.lh}`);
    const meta = brand.files[`assets/logos/${file}`];
    assert.match(meta.source, /^https:\/\//, `${name}: manifest source`);
    assert.doesNotMatch(meta.source, /strategies|greenjobs\.(ie|co\.uk)\/jobboard/i, `${name}: from the employer, not the old host`);
    const bytes = readFileSync(resolve(SRC, 'assets/logos', file));
    assert.equal(createHash('sha256').update(bytes).digest('hex'), meta.sha256, `${name}: sha256 matches the manifest`);
    assert.equal(bytes.length, meta.bytes);
  }
});
