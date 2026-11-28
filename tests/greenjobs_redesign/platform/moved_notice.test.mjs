// The "we have moved" notice on Worker-rendered pages (render/pages.js withMovedNotice): off by default, and when
// export_site_assets.py bakes the config.json switch in, it sits ahead of the top banner with a Sign in link.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { BRIEF } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/site_assets.gen.js';
import { withMovedNotice } from '../../../execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/pages.js';

test('shipped default is off: slots unchanged', () => {
  assert.equal(BRIEF.moved_notice, '');
  const slots = { banner_top: '<ad>', banner_fea: '' };
  assert.deepEqual(withMovedNotice(slots, '/ie/'), slots);
});

test('switched on: notice first, escaped, links to the edition sign-in page', () => {
  const saved = BRIEF.moved_notice;
  try {
    BRIEF.moved_notice = 'New site <b>';
    const out = withMovedNotice({ banner_top: '<ad>', banner_fea: 'f' }, '/uk/');
    assert.ok(out.banner_top.startsWith('<div class="movednote" role="note">'));
    assert.ok(out.banner_top.includes('New site &lt;b&gt;'));
    assert.ok(out.banner_top.includes('href="/uk/account/index.html">Sign in</a>'));
    assert.ok(out.banner_top.endsWith('<ad>') && out.banner_fea === 'f');
  } finally {
    BRIEF.moved_notice = saved;
  }
});
