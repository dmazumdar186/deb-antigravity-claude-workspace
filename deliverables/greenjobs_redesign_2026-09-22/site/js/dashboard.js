'use strict';
(function (root, factory) {
if (typeof module === 'object' && module.exports) module.exports = factory();
else root.GJDash = factory();
})(typeof self !== 'undefined' ? self : this, function () {
function csvCell(v) {
var s = v == null ? '' : String(v);
if (/^[=+\-@]/.test(s)) s = "'" + s;
return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}
function toCsv(rows) {
return rows.map(function (r) { return r.map(csvCell).join(','); }).join('\r\n') + '\r\n';
}
function kpiRows(k, sym) {
var rows = [['metric', 'value', 'how we measure it'],
['Live roles', k.live, 'listings with a page in this edition today'],
['New this week', k.new7, 'posted within the last 7 days'],
['Closing within 7 days', k.closing7, 'closing date within the next 7 days'],
['Salary disclosure %', k.sal_pct, k.sal_n + ' roles publish a figure'],
['Median disclosed salary', k.sal_median == null ? '' : sym + k.sal_median, 'median of annualised midpoints'],
['Top employer share %', k.top_share, k.top_employer],
['Agency share %', k.agency_pct, 'roles flagged agency by the build (known agency names or recruit/talent/staffing words in the employer name)'],
['Advertised window, days', k.days_to_close == null ? '' : k.days_to_close, 'closing minus posted'],
['Remote or hybrid %', k.remote_pct, 'workplace field is remote or hybrid']];
(k.sectors || []).forEach(function (s) { rows.push(['Sector: ' + s.l, s.v, 'live roles']); });
(k.regions || []).forEach(function (r) { rows.push(['Region: ' + r.l, r.v, 'live roles']); });
(k.quality || []).forEach(function (n, i) { rows.push(['Quality score ' + i + '/4', n, 'roles']); });
return rows;
}
var TILE_KEYS = ['live', 'new7', 'closing7', 'sal_pct', 'days_to_close', 'remote_pct', 'top_share', 'agency_pct'];
function tileText(key, v) {
if (v == null) return 'n/a';
return /_pct$|^top_share$/.test(key) ? v + '%' : String(v);
}
function tileTexts(k) {
return TILE_KEYS.map(function (key) { return tileText(key, k[key]); });
}
function thousands(v) { return String(v).replace(/\B(?=(\d{3})+(?!\d))/g, ','); }
function tileNotes(k, sym) {
var med = k.sal_median == null ? 'n/a' : sym + thousands(k.sal_median);
return [
'Listings with a page in this edition today.',
'Roles posted within the last 7 days. Line: roles posted per week over the last 4 weeks.',
'Roles whose closing date falls within the next 7 days.',
'Roles publishing a figure (' + k.sal_n + ' of ' + k.live + '); median of the disclosed annualised midpoints ' + med + '.',
'Median of closing date minus posted date across roles that publish both: how long a listing is advertised, not how long it takes to fill.',
'Roles whose advert mentions remote or hybrid working.',
k.top_employer + ' holds this share of live roles across ' + k.employers + ' employers.' + (k.top_share > 50 ? ' Most roles come from one employer.' : ''),
'Roles posted by recruitment agencies rather than the employer directly.'];
}
function measureText(v) {
return v == null ? '—' : String(v);
}
function apiBase(body) {
var b = (body && body.getAttribute('data-api-base')) || '';
return /^https:\/\/[a-z0-9.-]+$/i.test(b) ? b : '';
}
function fetchStats(ed, timeoutMs, base) {
if (typeof fetch !== 'function' || (ed !== 'ie' && ed !== 'uk')) return Promise.resolve(null);
var timer = new Promise(function (res) { setTimeout(function () { res(null); }, timeoutMs); });
var req = fetch((base || '') + '/api/stats?site=' + ed, { credentials: 'omit' })
.then(function (r) { return r.ok ? r.json() : null; })
.then(function (s) { return s && s.site === ed && s.kpis ? s : null; })
.catch(function () { return null; });
return Promise.race([req, timer]);
}
function init() {
var host = document.querySelector('[data-dash]'), src = document.getElementById('gj-dash');
if (!host || !src || !window.GJCharts) return;
var ed = document.body.getAttribute('data-edition');
if (document.body.getAttribute('data-live-api') !== '1') { draw(host, src, null); return; }
fetchStats(ed, 4000, apiBase(document.body)).then(function (s) { draw(host, src, s); });
}
function draw(host, src, s) {
var C = window.GJCharts, k = s ? s.kpis : JSON.parse(src.textContent), sym = document.documentElement.lang === 'en-GB' ? '£' : '€';
if (s) {
Array.prototype.forEach.call(host.querySelectorAll('[data-stat^="kpis."]'), function (el) {
var key = el.getAttribute('data-stat').slice(5);
if (Object.prototype.hasOwnProperty.call(k, key)) el.textContent = tileText(key, k[key]);
});
var notes = tileNotes(k, sym);
Array.prototype.forEach.call(host.querySelectorAll('.kpis:not([data-wired]) .kpi__d'), function (el, i) {
if (i < notes.length) { el.textContent = notes[i]; el.setAttribute('title', notes[i]); }
});
var t = host.querySelector('.dash__bar time');
if (t) {
t.setAttribute('datetime', k.asof);
t.textContent = new Date(k.asof + 'T00:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
}
Array.prototype.forEach.call(host.querySelectorAll('[data-measure]'), function (el) {
var key = el.getAttribute('data-measure'), v = el.querySelector('.kpi__v');
if (v && s.measures && Object.prototype.hasOwnProperty.call(s.measures, key)) v.textContent = measureText(s.measures[key]);
});
}
function fig(key, rows, label, unit) {
var f = host.querySelector('[data-fig="' + key + '"]');
if (!f) return;
f.appendChild(C.bars(rows.map(function (r) { return { label: r.l, v: r.v }; }), { label: label, fmt: function (v) { return v + (v === 1 ? ' role' : ' roles'); } }));
f.appendChild(C.table([unit, 'Roles'], rows.map(function (r) { return [r.l, String(r.v)]; })));
}
fig('sectors', k.sectors, 'Live roles by sector', 'Sector');
fig('regions', k.regions, 'Live roles by area', 'Area');
var q = host.querySelector('[data-fig="quality"]');
if (q) {
var bins = k.quality.map(function (n, i) { return { label: i + ' of 4', n: n }; });
q.appendChild(C.columns(bins, { label: 'Listing quality score distribution' }));
q.appendChild(C.table(['Score', 'Roles'], bins.map(function (b) { return [b.label, String(b.n)]; })));
}
var btn = host.querySelector('[data-csv]');
if (btn) btn.addEventListener('click', function () {
var blob = new Blob([toCsv(kpiRows(k, sym))], { type: 'text/csv;charset=utf-8' }), a = document.createElement('a');
a.href = URL.createObjectURL(blob); a.download = 'greenjobs-kpis-' + k.asof + '.csv';
document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
});
}
if (typeof document !== 'undefined') {
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
}
return { csvCell: csvCell, toCsv: toCsv, kpiRows: kpiRows, tileTexts: tileTexts, tileNotes: tileNotes, tileText: tileText, measureText: measureText, fetchStats: fetchStats, TILE_KEYS: TILE_KEYS };
});
