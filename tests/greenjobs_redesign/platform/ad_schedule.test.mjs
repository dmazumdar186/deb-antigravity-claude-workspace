// E23 / E24 end dates (Diana 26 Nov 10:45, CLIENT_ASKS_MINIMISED D13: "until the end of December 2027"; data in
// src/data/ad_schedule.json, Europe/Dublin end of day). The Worker's bannerSlots picks the slot markup per request:
// a paid banner shows up to 2027-12-31 23:59:59 Dublin (= UTC in winter) and is gone from 2028-01-01 00:00.
import assert from 'node:assert/strict';
import test from 'node:test';
import { freezeDate, workerModule } from './helpers.mjs';

test('E23/E24: a paid slot shows before its end date and hides after; house ads stay', async (t) => {
  const { bannerSlots } = await workerModule('render/brand.js');
  const before = bannerSlots('ie', [], Date.parse('2027-12-31T23:59:59Z'));
  const after = bannerSlots('ie', [], Date.parse('2028-01-01T00:00:00Z'));
  const paid = 'BANNER_ban_10565.png'; // Mattinson Partnership, IE leaderboard
  const tile = 'BANNER_fea_23919.jpg'; // Power NI, IE Featured Employer tile
  assert.ok(before.banner_top.includes(paid) && before.banner_fea.includes(tile));
  assert.ok(!(after.banner_top + after.banner_fea).includes(paid));
  assert.ok(!after.banner_fea.includes(tile));
  assert.ok(after.banner_top.includes('BANNER_ban_10473.gif'), 'the GreenJobs social banner has no end date');
  assert.ok(!after.banner_top.includes('__GJ_AD_HREF_') && !before.banner_top.includes('__GJ_AD_HREF_'));
  const uk = bannerSlots('uk', [], Date.parse('2028-01-01T00:00:00Z'));
  for (const f of ['BANNER_ban_22676.gif', 'BANNER_ban_8601.png', 'BANNER_ban_6934.gif', 'BANNER_fea_14354.gif']) {
    assert.ok(!(uk.banner_top + uk.banner_fea).includes(f), f);
  }
  freezeDate(t); // the default `now` is the process clock
  assert.ok(bannerSlots('uk', []).banner_fea.includes('BANNER_fea_14354.gif'), 'today: UK tiles show');
});
