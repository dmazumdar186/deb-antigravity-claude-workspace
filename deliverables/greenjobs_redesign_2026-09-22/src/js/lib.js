'use strict';
/* Pure functions shared by every page. No DOM. Loaded in the browser as
   window.GJ and in `node --test` via module.exports (see lib.test.js). */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.GJ = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  var STOP = 'a an and are as at be by for from in is it of on or the to with we you your our will this that'.split(' ');
  var STOPSET = {};
  STOP.forEach(function (w) { STOPSET[w] = 1; });

  function norm(s) {
    return String(s == null ? '' : s).toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
  }
  function tokens(s) {
    return norm(s).split(/[^a-z0-9+]+/).filter(function (w) { return w.length > 1 && !STOPSET[w]; });
  }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  var SYM = { EUR: '€', GBP: '£', USD: '$' };
  /* Fixed rate for approximate equivalents and like-for-like comparison
     (1 GBP = 1.17 EUR, set 2026-09-28; mirrors build_site.FX_GBP_EUR).
     A salary is always displayed in the currency it was advertised in. */
  var FX_GBP_EUR = 1.17;
  var CUR_NAME = { EUR: 'euros', GBP: 'sterling', USD: 'US dollars' };
  function fxConvert(n, from, to) {
    if (from === to) return n;
    if (from === 'GBP' && to === 'EUR') return n * FX_GBP_EUR;
    if (from === 'EUR' && to === 'GBP') return n / FX_GBP_EUR;
    return n;
  }
  /* Round a converted equivalent by its magnitude (mirrors build_site.fx_round): < 100 to the whole
     unit, < 1,000 to the nearest 10, else the nearest 100, so hourly figures never read 'about £0/hr'. */
  function fxRound(v) {
    var a = Math.abs(v);
    var f = a >= 1000 ? 100 : a >= 100 ? 10 : 1;
    return Math.round(v / f) * f;
  }
  function money(n, cur) {
    if (n == null || isNaN(n)) return '';
    var s = SYM[cur] || '';
    if (n >= 1000) return s + (n % 1000 === 0 ? (n / 1000) + 'k' : (Math.round(n / 100) / 10) + 'k');
    return s + n;
  }
  /* Short salary label for a chip, or '' when nothing is disclosed. Always in
     the advertised currency; with edCur given and different, adds
     "(advertised in euros, about £…)" at the fixed rate. */
  function salaryLabel(j, edCur) {
    if (j.sal_min == null && j.sal_max == null) return '';
    var per = { year: '', month: '/mo', hour: '/hr', day: '/day', week: '/wk' }[j.period || 'year'] || '';
    var upTo = j.sal_max == null && j.sal_min != null && j.sal_text && /up to/i.test(j.sal_text) ? 'up to ' : '';
    function fmt(lo, hi, cur) {
      if (lo != null && hi != null && hi !== lo) return money(lo, cur) + '–' + money(hi, cur).replace(/^[^\d]+/, '') + per;
      return upTo + money(lo != null ? lo : hi, cur) + per;
    }
    var label = fmt(j.sal_min, j.sal_max, j.cur);
    if (edCur && j.cur && j.cur !== edCur && fxConvert(1, j.cur, edCur) !== 1) {
      var lo = j.sal_min != null ? fxRound(fxConvert(j.sal_min, j.cur, edCur)) : null;
      var hi = j.sal_max != null ? fxRound(fxConvert(j.sal_max, j.cur, edCur)) : null;
      label += ' (advertised in ' + (CUR_NAME[j.cur] || j.cur) + ', about ' + fmt(lo, hi, edCur) + ')';
    }
    return label;
  }
  function currencyNote(j, edCur) {
    if (!j.cur || j.cur === edCur || (j.sal_min == null && j.sal_max == null)) return '';
    return 'Advertised in ' + (CUR_NAME[j.cur] || j.cur);
  }
  /* Annualised {lo, hi, mid} or null. Hourly/daily rates are annualised on
     standard full-time hours; that assumption is stated on the insights page.
     With edCur, figures are converted into the edition currency at the fixed
     rate so filters and medians compare like with like. */
  var MULT = { year: 1, month: 12, week: 52, day: 230, hour: 1950 };
  function annual(j, edCur) {
    var m = MULT[j.period || 'year'];
    if (!m || (j.sal_min == null && j.sal_max == null)) return null;
    if (j.unverified_cur) return null; /* UK-located role with an unconfirmed euro figure: shown on the card, never counted (build_site.annual_mid mirrors this) */
    if (j.cur !== 'EUR' && j.cur !== 'GBP') return null; /* no fixed rate: shown on the card, never compared */
    var lo = j.sal_min != null ? j.sal_min * m : j.sal_max * m;
    var hi = j.sal_max != null ? j.sal_max * m : lo;
    if (edCur && j.cur && j.cur !== edCur) { lo = fxConvert(lo, j.cur, edCur); hi = fxConvert(hi, j.cur, edCur); }
    if (lo < 8000 || hi > 400000) return null; /* junk guard: a "€35" typo etc. */
    return { lo: lo, hi: hi, mid: (lo + hi) / 2 };
  }
  /* "· Carlow, Dublin": the separator travels with the first word of the item (r2 #1), the rest wraps */
  /* 'Dacorum Borough [Council · Hertfordshire]': the separator is nowrap with the word before and after it, so it never starts a line (r3 #4). */
  function sepPair(text, who) { var w = esc(String(text || '')).split(' '), head = w.shift(), e = esc(String(who || '')).split(' '), last = e.pop(); return '<span class="row__emp">' + (e.length ? e.join(' ') + ' ' : '') + '<span class="row__pair">' + (last ? last + ' ' : '') + '<span class="row__sep" aria-hidden="true">· </span>' + head + '</span>' + (w.length ? ' ' + w.join(' ') : '') + '</span>'; }
  var LOC_LABEL = { ie: 'Ireland', uk: 'UK', ni: 'Northern Ireland', remote: 'Remote', cross: 'Ireland & UK', intl: 'International', unspecified: 'Location not stated' };
  function locLabel(lc) { return LOC_LABEL[lc] || ''; }
  function median(a) {
    if (!a.length) return null;
    var s = a.slice().sort(function (x, y) { return x - y; });
    var m = s.length >> 1;
    return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
  }
  function histogram(values, edges) {
    var out = edges.map(function (e, i) {
      var hi = edges[i + 1];
      return { lo: e, hi: hi, label: hi == null ? money(e, '') + '+' : money(e, '') + '–' + money(hi, ''), n: 0 };
    });
    values.forEach(function (v) {
      for (var i = out.length - 1; i >= 0; i--) if (v >= out[i].lo) { out[i].n++; break; }
    });
    return out;
  }
  /* ---- the one calendar-day rule (mirrors build_site.days_until):
     "today" is the build date embedded as data.today (the dataset's fetched
     date unless the build was given --today), never the browser clock, so a
     page reads the same on every device and in every test. setToday() pins
     it; otherwise it is read once from the #gj-data block; only a page with
     no dataset at all falls back to the clock. */
  var TODAY = null;
  function setToday(iso) { TODAY = iso ? String(iso).slice(0, 10) : null; return TODAY; }
  function today() {
    if (TODAY) return TODAY;
    if (typeof document !== 'undefined' && document.getElementById) {
      var el = document.getElementById('gj-data');
      var m = el && /"today":"(\d{4}-\d{2}-\d{2})"/.exec(el.textContent || '');
      if (m) return (TODAY = m[1]);
    }
    return null;
  }
  /* Calendar days from `now` to an ISO date: now may be an ISO date string
     (whole days, no time zone) or a millisecond clock value (UTC day). */
  function dayDiff(iso, now) {
    if (!iso) return null;
    var t = Date.parse(String(iso).slice(0, 10));
    if (isNaN(t)) return null;
    var ref = now == null ? today() : now;
    var r = ref == null ? Date.now() : typeof ref === 'string' ? Date.parse(ref.slice(0, 10)) : ref;
    if (isNaN(r)) return null;
    return Math.floor(t / 864e5) - Math.floor(r / 864e5);
  }
  function daysAgo(iso, now) {
    var d = dayDiff(iso, now);
    return d == null ? null : Math.max(0, -d);
  }
  /* Days until the closing date (negative when closed), or null. */
  function daysUntil(iso, now) { return dayDiff(iso, now); }
  /* Closing within n days: 0..n inclusive (today counts). */
  function closingWithin(iso, n, now) { var d = dayDiff(iso, now); return d != null && d >= 0 && d <= n; }
  /* Posted in the last 7 days: 0..6 days ago (today counts, day 7 does not). */
  function newThisWeek(iso, now) { var d = daysAgo(iso, now); return d != null && d <= 6 && dayDiff(iso, now) <= 0; }
  function ago(iso, now) {
    var d = daysAgo(iso, now);
    if (d == null) return '';
    return d === 0 ? 'Today' : d === 1 ? 'Yesterday' : d < 7 ? d + ' days ago' : d < 30 ? Math.round(d / 7) + ' wk ago' : Math.round(d / 30) + ' mo ago';
  }

  /* ---------------------------------------------------------- filtering */
  var KEYS = ['q', 'loc', 'sector', 'type', 'sal', 'wp', 'level', 'ct', 'smin', 'smax', 'only', 'close', 'emp', 'sort', 'view'];
  function parseState(qs) {
    var st = {};
    String(qs || '').replace(/^\?/, '').split('&').forEach(function (kv) {
      if (!kv) return;
      var i = kv.indexOf('='), k, v;
      try {
        k = decodeURIComponent(kv.slice(0, i < 0 ? kv.length : i).replace(/\+/g, ' '));
        v = i < 0 ? '' : decodeURIComponent(kv.slice(i + 1).replace(/\+/g, ' '));
      } catch (e) { return; } /* malformed escape (e.g. %E0): skip the pair */
      if (KEYS.indexOf(k) >= 0) st[k] = v;
    });
    return st;
  }
  /* Dataset hrefs are relative to the jobs directory; join them onto the
     page-relative jobs index href so links resolve from any page depth. */
  function jobUrl(jobsHref, href) {
    return String(jobsHref || '').replace(/index\.html$/, '') + String(href || '');
  }
  function toQuery(st) {
    var parts = [];
    KEYS.forEach(function (k) {
      var v = st[k];
      if (v && !(k === 'sort' && v === 'newest') && !(k === 'view' && v === 'list')) parts.push(encodeURIComponent(k) + '=' + encodeURIComponent(v));
    });
    return parts.length ? '?' + parts.join('&') : '';
  }
  /* The searchable text: the same fields as the Worker's applyFilters (board.js), the description (`text`) included,
     so the client never lists fewer roles than the server rendered for the same ?q= (live sweep 9 Dec, F24). */
  function haystack(j) {
    return j._h || (j._h = norm([j.title, j.employer, j.location, (j.sectors || []).join(' '), j.type, j.summary, j.text].join(' ')));
  }
  function matchesQ(j, q) {
    if (!q) return true;
    var h = haystack(j), words = tokens(q);
    /* No content token (stopwords / 1-char words only): every whitespace word must appear, as on the server, never
       the whole phrase (narrower than the server). */
    if (!words.length) words = norm(q).split(/\s+/).filter(Boolean);
    return words.every(function (w) { return h.indexOf(w) >= 0; });
  }
  /* opts: { cur: edition currency for the salary range, home: loc classes
     the "Hide X/abroad-only roles" toggle keeps, now: ms for the closing-date
     facet }. */
  /* The scraped "Job type" folded into Contract + Workplace (visual 31).
     ?type= stays a URL alias: Permanent/Contract/Fixed-term/Full time/Part
     time map onto the contract facet, Home based onto workplace=remote.
     Returns a new state object; `type` is dropped once translated. */
  var TYPE_ALIAS = { permanent: 'permanent', contract: 'contract', 'fixed term': 'fixed-term', 'fixed-term': 'fixed-term', 'full time': 'full-time', 'full-time': 'full-time', 'part time': 'part-time', 'part-time': 'part-time', volunteer: 'volunteer' };
  function normaliseState(st) {
    var out = {};
    Object.keys(st || {}).forEach(function (k) { if (st[k] != null && st[k] !== '') out[k] = st[k]; });
    var typ = norm(out.type);
    if (!typ) return out;
    if (typ === 'home based' || typ === 'home-based' || typ === 'remote') { if (!out.wp) out.wp = 'remote'; delete out.type; }
    else if (TYPE_ALIAS[typ]) { if (!out.ct) out.ct = TYPE_ALIAS[typ]; delete out.type; }
    return out;
  }
  /* A job's contract tags; datasets without the array fall back to the scraped type. */
  function contractTags(j) {
    if (j.contract) return j.contract;
    var k = TYPE_ALIAS[norm(j.type)];
    return k ? [k] : [];
  }
  function filterJobs(jobs, st, opts) {
    opts = opts || {};
    var raw = st || {}, typ0 = norm(raw.type);
    st = normaliseState(st);
    var loc = norm(st.loc), typ = norm(st.type);
    /* ?type= is also the Worker's server filter (board.js applyFilters: the scraped type, or the contract tag). A job
       that rule keeps stays listed even where the alias translated it to a ct / wp facet the job lacks (F24). */
    var tyWp = typ0 && !raw.wp && st.wp, tyCt = typ0 && !raw.ct && st.ct;
    function typHit(j) { return norm(j.type) === typ0 || (j.contract || []).indexOf(typ0.replace(/ /g, '-')) >= 0; }
    /* sector accepts several values joined with "|" (any-of), as the multi-sector landing pages link */
    var secs = norm(st.sector).split('|').map(function (x) { return x.trim(); }).filter(Boolean);
    var smin = st.smin ? parseFloat(st.smin) : null, smax = st.smax ? parseFloat(st.smax) : null;
    if (smin != null && isNaN(smin)) smin = null;
    if (smax != null && isNaN(smax)) smax = null;
    var home = opts.home || ['ie', 'cross', 'remote'];
    var out = jobs.filter(function (j) {
      if (!matchesQ(j, st.q)) return false;
      if (loc && !(norm(j.location).indexOf(loc) >= 0 || (j.regions || []).some(function (r) { return norm(r) === loc; }))) return false;
      if (secs.length && !(j.sectors || []).some(function (s) { return secs.indexOf(norm(s)) >= 0; })) return false;
      if (typ && !typHit(j)) return false;
      if (st.sal && j.sal_min == null && j.sal_max == null) return false;
      if (st.wp && (j.workplace || 'unspecified') !== st.wp && !(tyWp && typHit(j))) return false;
      if (st.level && j.level !== st.level) return false;
      if (st.ct && contractTags(j).indexOf(st.ct) < 0 && !(tyCt && typHit(j))) return false;
      if (smin != null || smax != null) {
        var a = annual(j, opts.cur);
        if (!a) return false;
        if (smin != null && a.hi < smin) return false;
        if (smax != null && a.lo > smax) return false;
      }
      if (st.only && home.indexOf(j.loc_class) < 0) return false;
      if (st.close) {
        var d = daysUntil(j.closing, opts.now);
        if (st.close === 'open') { if (d != null && d < 0) return false; }
        else if (!closingWithin(j.closing, parseInt(st.close, 10), opts.now)) return false;
      }
      if (st.emp === 'agency' && !j.agency) return false;
      if (st.emp === 'direct' && j.agency) return false;
      return true;
    });
    return sortJobs(out, st.sort, opts.cur);
  }
  function sortJobs(list, sort, edCur) {
    var a = list.slice();
    if (sort === 'salary') {
      a.sort(function (x, y) {
        var ax = annual(x, edCur), ay = annual(y, edCur);
        return (ay ? ay.hi : -1) - (ax ? ax.hi : -1);
      });
    } else if (sort === 'az') {
      a.sort(function (x, y) { return x.title.localeCompare(y.title); });
    } else {
      // newest first with featured adverts on top, as the live search results (GAP 7)
      a.sort(function (x, y) { return (y.featured ? 1 : 0) - (x.featured ? 1 : 0) || (y.posted || '').localeCompare(x.posted || '') || x.title.localeCompare(y.title); });
    }
    return a;
  }
  /* rule A: drop closed jobs by the browser's UTC date */
  function utcToday(n) { return new Date(n == null ? Date.now() : n).toISOString().slice(0, 10); }
  function liveJobs(jobs, n) {
    var t = utcToday(n);
    return (jobs || []).filter(function (j) { return j && (!j.status || j.status === 'live') && !(j.closing && String(j.closing).slice(0, 10) < t); });
  }
  function suggest(jobs, q, limit, n) {
    jobs = liveJobs(jobs, n);
    var w = norm(q), out = [], seen = {};
    if (!w) return out;
    function add(kind, text, sub) {
      var k = kind + ':' + norm(text);
      if (seen[k] || out.length >= (limit || 8)) return;
      seen[k] = 1;
      out.push({ kind: kind, text: text, sub: sub || '' });
    }
    jobs.forEach(function (j) { if (norm(j.title).indexOf(w) >= 0) add('role', j.title, j.employer); });
    var cnt = {};
    jobs.forEach(function (j) {
      (j.sectors || []).forEach(function (s) { if (norm(s).indexOf(w) >= 0) cnt['sector:' + s] = (cnt['sector:' + s] || 0) + 1; });
      (j.regions || []).forEach(function (r) { if (norm(r).indexOf(w) >= 0) cnt['place:' + r] = (cnt['place:' + r] || 0) + 1; });
      if (norm(j.employer).indexOf(w) >= 0) cnt['employer:' + j.employer] = (cnt['employer:' + j.employer] || 0) + 1;
    });
    Object.keys(cnt).sort(function (a, b) { return cnt[b] - cnt[a]; }).forEach(function (k) {
      var i = k.indexOf(':');
      add(k.slice(0, i), k.slice(i + 1), cnt[k] + ' roles');
    });
    return out;
  }

  /* ---------------------------------------------------------- smart match (TF-IDF) */
  function buildIndex(jobs) {
    var df = {}, docs = jobs.map(function (j) {
      var tf = {}, n = 0;
      tokens([j.title, j.title, (j.sectors || []).join(' '), j.summary, j.text].join(' ')).forEach(function (w) { tf[w] = (tf[w] || 0) + 1; n++; });
      Object.keys(tf).forEach(function (w) { df[w] = (df[w] || 0) + 1; });
      return { tf: tf, n: n || 1 };
    });
    var N = jobs.length, idf = {};
    Object.keys(df).forEach(function (w) { idf[w] = Math.log(1 + N / df[w]); });
    return { docs: docs, idf: idf };
  }
  function smartMatch(query, jobs, idx, limit) {
    var qt = {};
    tokens(query).forEach(function (w) { qt[w] = (qt[w] || 0) + 1; });
    var words = Object.keys(qt).filter(function (w) { return idx.idf[w]; });
    var res = jobs.map(function (j, i) {
      var d = idx.docs[i], score = 0, hits = [];
      words.forEach(function (w) {
        if (d.tf[w]) { var s = (d.tf[w] / d.n) * idx.idf[w] * Math.sqrt(qt[w]); score += s; hits.push({ w: w, s: s }); }
      });
      hits.sort(function (a, b) { return b.s - a.s; });
      return { job: j, score: score, terms: hits.slice(0, 5).map(function (h) { return h.w; }) };
    }).filter(function (r) { return r.score > 0; });
    res.sort(function (a, b) { return b.score - a.score; });
    return res.slice(0, limit || 5);
  }

  /* ---------------------------------------------------------- compass scoring */
  function scoreSectors(answers, questions, sectors) {
    var score = {};
    sectors.forEach(function (s) { score[s] = 0; });
    questions.forEach(function (q, qi) {
      var a = answers[qi];
      if (a == null || !q.opts[a] || !q.opts[a].w) return;
      var w = q.opts[a].w;
      Object.keys(w).forEach(function (s) { if (s in score) score[s] += w[s] * (q.weight || 1); });
    });
    /* pct is against the best score a sector could reach over the answered
       questions, so "100% match" means every answer pointed at it (visual 16),
       not merely that it topped the list. */
    var possible = {};
    sectors.forEach(function (s) { possible[s] = 0; });
    questions.forEach(function (q, qi) {
      if (answers[qi] == null || !q.opts[answers[qi]]) return;
      sectors.forEach(function (s) {
        var best = 0;
        q.opts.forEach(function (o) { var v = (o.w || {})[s] || 0; if (v > best) best = v; });
        possible[s] += best * (q.weight || 1);
      });
    });
    return sectors.map(function (s) { return { sector: s, score: score[s], pct: Math.min(100, Math.max(0, Math.round(100 * score[s] / (possible[s] || 1)))) }; })
      .sort(function (a, b) { return b.score - a.score || a.sector.localeCompare(b.sector); });
  }
  /* One entry per (title, employer): the same advert carried twice in a
     dataset (IE + UK copies, or two counties) is listed once (visual 16). */
  function dedupeJobs(list) {
    var seen = {}, out = [];
    (list || []).forEach(function (j) {
      var k = norm(j.title).trim() + '|' + norm(j.employer).trim();  // norm lower-cases; trim so ' Title ' and 'title' are one advert
      if (seen[k]) return;
      seen[k] = 1;
      out.push(j);
    });
    return out;
  }
  /* A job's sectors with the active filter's sector(s) first, so the card
     chip explains why the role matched (visual 23). activeSector may be
     "a|b" as the landing pages link. */
  function orderSectors(job, activeSector) {
    var secs = (job && job.sectors || []).slice();
    var active = norm(activeSector).split('|').map(function (x) { return x.trim(); }).filter(Boolean);
    if (!active.length) return secs;
    var first = secs.filter(function (s) { return active.indexOf(norm(s)) >= 0; });
    return first.concat(secs.filter(function (s) { return first.indexOf(s) < 0; }));
  }
  /* Empty-state suggestions (visual 22): sectors counted over the roles that
     match every other active facet (state minus `sector`), busiest first, so
     each suggestion yields at least one role. [] when nothing else matches. */
  function suggestSectors(jobs, st, opts) {
    opts = opts || {};
    var rest = normaliseState(st);
    delete rest.sector;
    var pool = filterJobs(jobs, rest, opts), cnt = {};
    pool.forEach(function (j) { (j.sectors || []).forEach(function (s) { cnt[s] = (cnt[s] || 0) + 1; }); });
    return Object.keys(cnt).map(function (s) { return { name: s, n: cnt[s] }; })
      .sort(function (a, b) { return b.n - a.n || a.name.localeCompare(b.name); })
      .slice(0, opts.limit || 4);
  }
  function encodeAnswers(a) { return a.map(function (v) { return v == null ? '' : v; }).join('.'); }
  function decodeAnswers(s, n) {
    var out = [];
    String(s || '').split('.').forEach(function (v, i) { if (i < n) out[i] = v === '' ? null : Math.max(0, parseInt(v, 10) || 0); });
    return out;
  }
  /* Simple deterministic "squarify" treemap: items [{v}] into {x,y,w,h}. */
  function treemap(items, w, h) {
    var total = items.reduce(function (s, i) { return s + i.v; }, 0) || 1;
    var rects = [], x = 0, y = 0, W = w, H = h, i = 0;
    var sorted = items.slice().sort(function (a, b) { return b.v - a.v; });
    while (i < sorted.length) {
      var horiz = W >= H, row = [], sum = 0, best = Infinity;
      while (i < sorted.length) {
        var v = sorted[i].v * (W * H) / total, cand = row.concat([sorted[i]]), s2 = sum + v;
        var side = horiz ? H : W, len = s2 / side, worst = 0;
        cand.forEach(function (c) { var a = c.v * (W * H) / total, r = Math.max(len / (a / len), (a / len) / len); if (r > worst) worst = r; });
        if (worst > best && row.length) break;
        row = cand; sum = s2; best = worst; i++;
      }
      var len2 = sum / (horiz ? H : W), off = 0;
      row.forEach(function (c) {
        var a = c.v * (W * H) / total, e = a / len2;
        rects.push(horiz ? { x: x, y: y + off, w: len2, h: e, item: c } : { x: x + off, y: y, w: e, h: len2, item: c });
        off += e;
      });
      if (horiz) { x += len2; W -= len2; } else { y += len2; H -= len2; }
      total -= row.reduce(function (s, c) { return s + c.v; }, 0);
      if (total <= 0) break;
    }
    return rects;
  }

  /* ---------------------------------------------------------- your fit (bigram, title-weighted TF-IDF, boosts) */
  /* Light stemmer so "ecologist", "ecology" and "ecological" meet: strip a
     few common English suffixes from words of five letters or more. */
  function stem(w) {
    if (w.length < 5) return w;
    w = w.replace(/s$/, '');
    return w.length > 4 ? w.replace(/(ist|ical|ing|er|e|y)$/, '') : w;
  }
  function stems(s) { return tokens(s).map(stem); }
  function bigrams(list) {
    var out = [];
    for (var i = 0; i + 1 < list.length; i++) out.push(list[i] + '_' + list[i + 1]);
    return out;
  }
  function fitIndex(jobs) {
    var df = {}, docs = jobs.map(function (j) {
      var tf = {}, n = 0;
      function add(words, w) { words.forEach(function (x) { tf[x] = (tf[x] || 0) + w; n += w; }); }
      var t = stems(j.title), sm = stems(j.summary);
      add(t, 3); add(bigrams(t), 3);
      add(stems((j.sectors || []).join(' ')), 2);
      add(stems([j.employer, j.location, (j.regions || []).join(' ')].join(' ')), 1.5);
      add(sm, 1); add(bigrams(sm), 1.2); add(stems(j.text), 0.6);
      Object.keys(tf).forEach(function (w) { df[w] = (df[w] || 0) + 1; });
      return { tf: tf, n: n || 1, sec: stems((j.sectors || []).join(' ')), place: stems([j.location, (j.regions || []).join(' ')].join(' ')) };
    });
    var N = jobs.length, idf = {};
    Object.keys(df).forEach(function (w) { idf[w] = Math.log(1 + N / df[w]); });
    return { docs: docs, idf: idf };
  }
  function fitMatch(query, jobs, idx, limit) {
    var words = tokens(query), qs = words.map(stem), orig = {}, qt = {};
    qs.forEach(function (s, i) { qt[s] = (qt[s] || 0) + 1; if (!orig[s]) orig[s] = words[i]; });
    bigrams(qs).forEach(function (b) { qt[b] = (qt[b] || 0) + 1; orig[b] = b.replace('_', ' '); });
    var keys = Object.keys(qt).filter(function (w) { return idx.idf[w]; });
    var res = jobs.map(function (j, i) {
      var d = idx.docs[i], score = 0, hits = [], boost = 1;
      keys.forEach(function (w) {
        if (d.tf[w]) { var s = (d.tf[w] / d.n) * idx.idf[w] * Math.sqrt(qt[w]); score += s; hits.push({ w: w, s: s }); }
      });
      if (!score) return null;
      if (qs.some(function (s) { return d.sec.indexOf(s) >= 0; })) boost *= 1.25;
      if (qs.some(function (s) { return d.place.indexOf(s) >= 0; })) boost *= 1.3;
      hits.sort(function (a, b) { return b.s - a.s; });
      var seen = {}, terms = [];
      hits.forEach(function (h) { var o = orig[h.w]; if (o && !seen[o] && terms.length < 5) { seen[o] = 1; terms.push(o); } });
      return { job: j, score: score * boost, terms: terms, stems: hits.map(function (h) { return h.w; }).filter(function (w) { return w.indexOf('_') < 0; }) };
    }).filter(Boolean);
    res.sort(function (a, b) { return b.score - a.score || a.job.title.localeCompare(b.job.title); });
    return res.slice(0, limit || 6);
  }
  /* Where the matches' disclosed pay sits against every disclosed salary on
     the board. Percentiles are the share of board midpoints below a value. */
  function salaryPosition(hits, jobs, edCur) {
    var all = jobs.map(function (j) { return annual(j, edCur); }).filter(Boolean).map(function (a) { return a.mid; }).sort(function (a, b) { return a - b; });
    var mine = hits.map(function (h) { return annual(h.job || h, edCur); }).filter(Boolean);
    function pct(v) { var k = 0; while (k < all.length && all[k] < v) k++; return all.length ? Math.round(100 * k / all.length) : 0; }
    var out = { n: hits.length, disclosed: mine.length, share: hits.length ? Math.round(100 * mine.length / hits.length) : 0,
      board: { n: all.length, min: all[0] || 0, max: all[all.length - 1] || 0, median: median(all) || 0 }, lo: null, hi: null, plo: null, phi: null };
    if (mine.length) {
      out.lo = Math.min.apply(null, mine.map(function (a) { return a.lo; }));
      out.hi = Math.max.apply(null, mine.map(function (a) { return a.hi; }));
      out.plo = pct(out.lo); out.phi = pct(out.hi);
    }
    return out;
  }
  /* Shareable result: the distinct query tokens, dot-joined (a CV shrinks to
     a dozen words), URL-safe. decodeFit reverses it to a query string. */
  function encodeFit(q) {
    var seen = {}, out = [];
    tokens(q).forEach(function (w) { if (!seen[w] && out.length < 14) { seen[w] = 1; out.push(w); } });
    return encodeURIComponent(out.join('.'));
  }
  function decodeFit(hash) {
    var m = /(?:^|[#&])fit=([^&]*)/.exec(String(hash || ''));
    if (!m) return '';
    try { return decodeURIComponent(m[1]).split('.').filter(Boolean).join(' '); } catch (e) { return ''; }
  }

  /* ---------------------------------------------------------- motion maths (film scrub, count-up) */
  function easeOutQuart(t) { t = t < 0 ? 0 : t > 1 ? 1 : t; return 1 - Math.pow(1 - t, 4); }
  /* Scroll progress p (0..1) over a film of `last`+1 states: which state is
     shown, the within-leg progress g (15% hold, 70% travel, 15% hold) and
     the rail fills. The last 8% of scroll is a hold on the final state. */
  function filmScrub(p, last) {
    p = p < 0 ? 0 : p > 1 ? 1 : p;
    var t = Math.min(last, (p / 0.92) * last), s = Math.floor(Math.min(t, last - 0.001)), f = t - s;
    var g = Math.min(1, Math.max(0, (f - 0.15) / 0.7));
    var fills = [];
    for (var i = 0; i <= last; i++) fills.push(Math.min(1, Math.max(0, t - i)));
    return { t: t, s: s, f: f, g: g, show: f < 0.5 ? s : Math.min(last, s + 1), fills: fills };
  }
  function countAt(from, to, u) { return Math.round(from + (to - from) * easeOutQuart(u)); }
  return {
    stem: stem, fitIndex: fitIndex, fitMatch: fitMatch, salaryPosition: salaryPosition, encodeFit: encodeFit, decodeFit: decodeFit,
    easeOutQuart: easeOutQuart, filmScrub: filmScrub, countAt: countAt,
    norm: norm, tokens: tokens, esc: esc, sepPair: sepPair, money: money, salaryLabel: salaryLabel, currencyNote: currencyNote, fxConvert: fxConvert, FX_GBP_EUR: FX_GBP_EUR, locLabel: locLabel, daysUntil: daysUntil, closingWithin: closingWithin, newThisWeek: newThisWeek, setToday: setToday, today: today, utcToday: utcToday, liveJobs: liveJobs, annual: annual, median: median,
    histogram: histogram, daysAgo: daysAgo, ago: ago, parseState: parseState, toQuery: toQuery, filterJobs: filterJobs,
    sortJobs: sortJobs, suggest: suggest, buildIndex: buildIndex, smartMatch: smartMatch, scoreSectors: scoreSectors,
    encodeAnswers: encodeAnswers, decodeAnswers: decodeAnswers, treemap: treemap, haystack: haystack, jobUrl: jobUrl,
    normaliseState: normaliseState, dedupeJobs: dedupeJobs, orderSectors: orderSectors, suggestSectors: suggestSectors
  };
});
