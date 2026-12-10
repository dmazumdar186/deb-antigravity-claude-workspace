// FX equivalent rounding in salaryLabel (render/lib.js, twin of build_site.salary_label and the static js/lib.js).
// Defect (9 Dec 2026): the other-currency equivalent was always rounded to the nearest 100, so a €20–25/hr job on
// the UK board read "about £0/hr" and €1,000/month read "about £900/mo" (true £855). fxRound now rounds by
// magnitude: < 100 to the whole unit, < 1,000 to the nearest 10, else the nearest 100 (annual output unchanged).
import assert from 'node:assert/strict';
import test from 'node:test';
import { workerModule } from './helpers.mjs';

const { salaryLabel, fxRound } = await workerModule('render/lib.js');

test('fx label: EUR hourly on the GBP edition keeps a whole-pound equivalent, never £0', () => {
  assert.equal(salaryLabel({ sal_min: 20, sal_max: 25, cur: 'EUR', period: 'hour' }, 'GBP'), '€20–25/hr (advertised in euros, about £17–21/hr)');
});

test('fx label: GBP hourly on the EUR edition keeps a whole-euro equivalent, never €0', () => {
  assert.equal(salaryLabel({ sal_min: 20, sal_max: 25, cur: 'GBP', period: 'hour' }, 'EUR'), '£20–25/hr (advertised in sterling, about €23–29/hr)');
});

test('fx label: €1,000/month rounds to the nearest 10 (£855 -> £850, not £900)', () => {
  assert.equal(salaryLabel({ sal_min: 1000, sal_max: 1000, cur: 'EUR', period: 'month' }, 'GBP'), '€1k/mo (advertised in euros, about £850/mo)');
});

test('fx label: annual €45k–55k on the GBP edition is unchanged', () => {
  assert.equal(salaryLabel({ sal_min: 45000, sal_max: 55000, cur: 'EUR', period: 'year' }, 'GBP'), '€45k–55k (advertised in euros, about £38.5k–47k)');
  assert.equal(salaryLabel({ sal_min: 40000, sal_max: 50000, cur: 'GBP', period: 'year' }, 'EUR'), '£40k–50k (advertised in sterling, about €46.8k–58.5k)');
});

test('fx label: null max converts the single figure only', () => {
  assert.equal(salaryLabel({ sal_min: 30, sal_max: null, cur: 'EUR', period: 'hour', sal_text: '' }, 'GBP'), '€30/hr (advertised in euros, about £26/hr)');
  assert.equal(salaryLabel({ sal_min: 450, sal_max: null, cur: 'EUR', period: 'day', sal_text: '' }, 'GBP'), '€450/day (advertised in euros, about £380/day)');
});

test('fxRound: band edges', () => {
  assert.deepEqual([fxRound(0.4), fxRound(17.09), fxRound(99.4), fxRound(99.6), fxRound(384.6), fxRound(995), fxRound(1049), fxRound(38461.5)], [0, 17, 99, 100, 380, 1000, 1000, 38500]);
});
