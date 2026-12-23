'use strict';
/* Sector explorer (treemap that filters the list) and the salary explorer
   (histogram, median by sector, disclosure, jobs by region) — all from the
   embedded dataset, all with tooltips, keyboard focus and a table fallback. */
(function () {
  var G = window.GJ, C = window.GJCharts, doc = document, $ = function (s, c) { return (c || doc).querySelector(s); };
  var dataEl = $('#gj-data');
  if (!dataEl || !C) return;
  var data0 = JSON.parse(dataEl.textContent), cur = data0.currency || 'EUR';
  var money = function (v) { return G.money(Math.round(v), cur); };
  var added = [];  /* every node draw() appended, so a live redraw replaces them instead of stacking */
  function put(parent, node) { parent.appendChild(node); added.push(node); return node; }
  function draw(data) {
  var jobs = data.jobs = G.liveJobs(data.jobs);
  added.splice(0).forEach(function (n) { if (n.parentNode) n.parentNode.removeChild(n); });

  /* ---- sectors */
  /* r3 #7: tiles under 150px wide carry the sector's short name; nothing is ever truncated */
  var SHORT = { 'Sustainable infrastructure & transport': 'Infrastructure', 'Ecology, nature recovery & biodiversity': 'Ecology', 'Environmental science & consulting': 'Env. science', 'Built environment & energy efficiency': 'Built environment', 'Health, safety & environment': 'HSE', 'Energy networks & utilities': 'Energy networks', 'Policy, planning & advisory': 'Policy', 'Waste & circular economy': 'Waste', 'Renewable energy & storage': 'Renewables', 'Sustainability & ESG': 'ESG', 'Climate & carbon': 'Climate', 'Environmental engineering': 'Env. engineering', 'Water & flood': 'Water', 'Wind energy': 'Wind', 'Solar energy': 'Solar' };
  var tm = $('[data-treemap]');
  if (tm) {
    var items = data.sectors.filter(function (s) { return s.n > 0; }).map(function (s) { return { key: s.name, label: s.name, short: SHORT[s.name] || s.name.split(/[,&]/)[0].trim(), v: s.n, color: s.color }; });
    var picked = '';
    /* Release D: the rows under the chart and the lede figure use the chart's counts (they were build-time only) */
    var sl = $('.seclist'), ns = $('[data-nsec]');
    if (sl) sl.innerHTML = items.slice().sort(function (x, y) { return y.v - x.v; }).map(function (it) { var k = G.esc(it.key); return '<a class="secrow" data-secrow="' + k + '" href="../jobs/index.html?sector=' + encodeURIComponent(it.key) + '"><span><i style="background:' + G.esc(it.color) + '"></i>' + k + '</span><b class="num">' + it.v + '</b></a>'; }).join('');
    if (ns) ns.textContent = items.length;
    var key = doc.createElement('ul'); key.className = 'tmkey'; key.setAttribute('aria-label', 'All sectors');
    var svg = C.treemap(items, { label: 'Live roles by sector', height: 460, onPick: function (it) {
      picked = picked === it.key ? '' : it.key;
      Array.prototype.forEach.call(tm.querySelectorAll('.cell'), function (c) { c.classList.toggle('is-on', c.getAttribute('data-key') === picked); });
      Array.prototype.forEach.call(key.querySelectorAll('button'), function (b) { b.classList.toggle('is-on', b.getAttribute('data-key') === picked); b.setAttribute('aria-pressed', b.getAttribute('data-key') === picked ? 'true' : 'false'); });
      Array.prototype.forEach.call(doc.querySelectorAll('[data-secrow]'), function (r) { r.classList.toggle('is-dim', !!picked && r.getAttribute('data-secrow') !== picked); });
      var n = $('[data-tm-note]'); if (n) n.textContent = picked ? 'Showing ' + picked + '. Press it again to clear.' : 'Choose a block to highlight that sector in the list below.';
    } });
    put(tm, svg);
    items.forEach(function (it) {
      var li = doc.createElement('li'), b = doc.createElement('button'); b.type = 'button'; b.setAttribute('data-key', it.key); b.setAttribute('aria-pressed', 'false');
      b.innerHTML = '<i style="background:' + G.esc(it.color) + '"></i><span>' + G.esc(it.label) + '</span><b>' + it.v + '</b>';
      b.addEventListener('click', function () { svg._pick(it); });
      li.appendChild(b); key.appendChild(li);
    });
    put(tm, key);
    put(tm.parentNode, C.table(['Sector', 'Live roles'], items.map(function (i) { return [i.label, String(i.v)]; })));
  }

  /* ---- insights */
  var ins = $('[data-insights]');
  if (ins) {
    var withSal = jobs.map(function (j) { var a = G.annual(j, cur); return a ? { j: j, a: a } : null; }).filter(Boolean);
    var mids = withSal.map(function (x) { return x.a.mid; });
    var med = G.median(mids);
    function stat(sel, v) { var e = $(sel, ins); if (e) e.textContent = v; }
    stat('[data-s-n]', String(jobs.length)); stat('[data-s-disc]', Math.round(100 * withSal.length / Math.max(1, jobs.length)) + '%');
    stat('[data-s-med]', med ? money(med) : 'n/a'); stat('[data-s-cnt]', String(withSal.length));
    var phone = window.innerWidth < 480;  /* r4: same seven bands as the guide and the build (SALARY_EDGES); a phone only shortens the labels to '20–30k' */
    var edges = [20000, 30000, 40000, 50000, 60000, 75000, 100000];
    var bins = G.histogram(mids, edges);
    if (phone) bins.forEach(function (b) { b.label = Math.round(b.lo / 1000) + (b.hi ? '\u2013' + Math.round(b.hi / 1000) + 'k' : 'k+'); });
    while (bins.length > 1 && !bins[bins.length - 1].n) bins.pop(); /* an empty open-ended top band ("100k+": 0) is noise */
    var f1 = $('[data-fig="hist"]', ins);
    put(f1, C.columns(bins, { label: 'Disclosed salaries by band' }));
    put(f1, C.table(['Band (' + cur + ')', 'Roles'], bins.map(function (b) { return [b.label, String(b.n)]; })));
    var bySec = {};
    withSal.forEach(function (x) { x.j.sectors.forEach(function (s) { (bySec[s] = bySec[s] || []).push(x.a.mid); }); });
    var rows = Object.keys(bySec).filter(function (s) { return bySec[s].length >= 3; }).map(function (s) { return { label: s, v: G.median(bySec[s]), sub: bySec[s].length + ' disclosed' }; }).sort(function (a, b) { return b.v - a.v; });
    var f2 = $('[data-fig="sector"]', ins);
    if (rows.length) { put(f2, C.bars(rows, { fmt: money, label: 'Median disclosed salary by sector', labelWidth: 200 })); put(f2, C.table(['Sector', 'Median', 'Disclosed'], rows.map(function (r) { return [r.label, money(r.v), r.sub.split(' ')[0]]; }))); }
    else { var nt = doc.createElement('p'); nt.className = 'note'; nt.textContent = 'Fewer than three disclosed salaries in any one sector this week, so no sector median is shown.'; put(f2, nt); }
    var disc = data.sectors.filter(function (s) { return s.n >= 3; }).map(function (s) {
      var inS = jobs.filter(function (j) { return j.sectors.indexOf(s.name) >= 0; }), d = inS.filter(function (j) { return G.annual(j, cur); }).length;
      return { label: s.name, v: Math.round(100 * d / inS.length), sub: d + ' of ' + inS.length };
    }).sort(function (a, b) { return b.v - a.v; });
    var f3 = $('[data-fig="disc"]', ins);
    put(f3, C.bars(disc, { fmt: function (v) { return v + '%'; }, max: 100, label: 'Salary disclosure rate by sector', labelWidth: 200 }));
    put(f3, C.table(['Sector', 'Disclosed', 'Of'], disc.map(function (r) { return [r.label, r.v + '%', r.sub]; })));
    var reg = data.regions.slice(0, 12).map(function (r) { return { label: r.name, v: r.n }; });
    var f4 = $('[data-fig="region"]', ins);
    put(f4, C.bars(reg, { label: 'Live roles by region', labelWidth: 200, fmt: function (v) { return String(v); } }));
    put(f4, C.table([data.regionUnit || 'Region', 'Roles'], reg.map(function (r) { return [r.label, String(r.v)]; })));
  }
  }
  draw(data0);
  /* Live job set (api.js): redraw every chart and figure from the Worker's live jobs; failure keeps the build's. */
  if (window.GJApi) window.GJApi.board(doc, false).then(function (d) { if (d) draw(d); });
})();
