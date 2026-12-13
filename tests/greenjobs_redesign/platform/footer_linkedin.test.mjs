// GRE-10 (ticket 179), changed by Rashieda on 11 Dec 2026: the Worker-rendered footer links the GreenJobs LinkedIn
// company page on both editions, and no other LinkedIn URL (the group stays only as the boards' own tile); the static build
// has the same check in tests/greenjobs_redesign/test_brand_live.py (test_footer_links_linkedin_on_both_editions).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { shellCtx } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/pages.js';

const BRAND = JSON.parse(readFileSync(new URL('../../../deliverables/greenjobs_redesign_2026-09-22/src/data/brand_live.json', import.meta.url), 'utf8'));
const LINKEDIN_GROUP = 'https://www.linkedin.com/groups/2052280/';
const LINKEDIN = 'https://www.linkedin.com/company/365837';

test('the boards\' own LinkedIn tile is unchanged on both editions', () => {
  for (const ed of ['ie', 'uk']) {
    const tiles = Object.values(BRAND.sites[ed].banners).flat().filter((b) => b.href_rule === 'social_profile' && /linkedin\.com/.test(b.href));
    assert.deepEqual(tiles.map((b) => b.href), [LINKEDIN_GROUP], ed);
  }
});

test('Worker footer: LinkedIn company page on IE and UK, no other LinkedIn URL', () => {
  for (const site of ['ie', 'uk']) {
    const ctx = shellCtx(site, { page: 'jobs', title: 't', desc: 'd', today: '2026-12-10' });
    assert.ok(ctx.social_wrap.includes(`<a href="${LINKEDIN}" rel="noopener" aria-label="linkedin.com">`), `${site}: ${ctx.social_wrap}`);
    const links = [...ctx.social_wrap.matchAll(/href="([^"]+)"/g)].map((m) => m[1]);
    assert.deepEqual(links.filter((u) => /linkedin/.test(u)), [LINKEDIN], site);
    assert.ok(links.length <= 4 && links.some((u) => /facebook\.com\/GreenJobs/.test(u)), `${site}: the edition's own profiles stay`);
  }
});
