'use strict';
/* Live figures. The build prints every job-derived number (live roles, disclosed salaries, disclosure
   rate, median, sector tile counts) as of the build; once jobs come from the platform Worker those go
   stale, so this script asks GET /api/stats?site=<edition> (same rules as build_site.py, cached <= 5 min
   at the edge) and replaces each [data-live] / [data-live-sector] value in place. The build-time
   numbers stay as the no-JS and offline fallback: any failure leaves them untouched (advice, not
   delivery: it degrades silently). Pure helpers are exported for node --test (live.test.js). */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.GJLive = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  /* {key: text} for every [data-live] key the templates use. */
  function liveValues(s) {
    if (!s || !s.salary) return null;
    return { n_jobs: String(s.salary.n_jobs), n_disc: String(s.salary.n_disc), disc_pct: String(s.salary.disc_pct), median: String(s.salary.median) };
  }
  /* Sector tile caption, as build_site.sector_tiles() writes it. */
  function sectorCaption(sec) {
    return (sec.n === 1 ? 'role' : 'roles') + ' · ' + sec.stat;
  }
  function retitle(t, b, n) {
    return /^\d+$/.test(b) && /^\d+$/.test(n) ? String(t).replace(new RegExp('(^|[^\\d.,])' + b + '(?= live\\b)', 'g'), '$1' + n) : t;
  }
  function apply(doc, s) {
    var v = liveValues(s);
    if (!v) return 0;
    var n = 0;
    var f = doc.querySelector && doc.querySelector('[data-live="n_jobs"]');
    if (f) doc.title = retitle(doc.title, f.textContent.trim(), v.n_jobs);
    Array.prototype.forEach.call(doc.querySelectorAll('[data-live]'), function (el) {
      var key = el.getAttribute('data-live');
      if (!Object.prototype.hasOwnProperty.call(v, key)) return;
      el.textContent = v[key];
      if (el.hasAttribute('data-count')) el.setAttribute('data-count', v[key]);
      n++;
    });
    var byName = {};
    (s.sectors || []).forEach(function (x) { byName[x.name] = x; });
    Array.prototype.forEach.call(doc.querySelectorAll('[data-live-sector]'), function (el) {
      var sec = byName[el.getAttribute('data-live-sector')], p = el.querySelector('.n'), small = p && p.querySelector('small');
      if (!sec || !p || !small) return;
      if (p.firstChild && p.firstChild.nodeType === 3) p.firstChild.nodeValue = String(sec.n);
      small.textContent = sectorCaption(sec);
      n++;
    });
    return n;
  }
  /* Rule A (client 3 Dec): a closed job never shows. Home rows carry data-closing (YYYY-MM-DD); once that day has
     passed (local date) the row goes, even on a page built before it closed. -> rows removed */
  function dropClosed(doc, today) {
    var n = 0;
    Array.prototype.forEach.call(doc.querySelectorAll('[data-closing]'), function (el) {
      if (el.getAttribute('data-closing') < today && el.parentNode) { el.parentNode.removeChild(el); n++; }
    });
    return n;
  }
  /* P0 9 Dec: a home "Latest roles" row whose job staff closed after the build links to a 410. /api/stats lists every
     live job's slug (live_ids); a row whose link (/jobs/<slug>/, else data-id) is a public job slug not in that list
     goes. Bounded: no list (old Worker, bad payload) = nothing dropped; a row whose key is not a public job slug is
     left alone (it cannot be judged). -> rows removed */
  var SLUG = /^(?:\d{1,20}|(?:gj|gaia|broadbean|idibu|logicmelon)-[A-Za-z0-9-]{1,64})$/;
  function rowKey(el) {
    var a = el.querySelector && el.querySelector('a[href]');
    var m = a && /(?:^|\/)jobs\/([^/?#]+)\//.exec(a.getAttribute('href') || '');
    return m ? m[1] : el.getAttribute('data-id') || '';
  }
  function dropNotLive(doc, ids) {
    if (!Array.isArray(ids)) return 0;
    var live = {};
    ids.forEach(function (x) { live[String(x)] = true; });
    var n = 0;
    Array.prototype.forEach.call(doc.querySelectorAll('.list--home [data-id]'), function (el) {
      var key = rowKey(el);
      if (!SLUG.test(key) || Object.prototype.hasOwnProperty.call(live, key) || !el.parentNode) return;
      el.parentNode.removeChild(el);
      n++;
    });
    return n;
  }
  /* F25: home Latest roles and the hiring-employer strip, rendered (escaped) by the Worker from live D1. -> 1 if rows replaced */
  function applyHome(doc, h) {
    var l = doc.querySelector('.list--home'), c = doc.getElementById('h-clients'), e = h.employers, n = 0;
    if (l && h.latest && h.latest.ids && h.latest.ids.length) { l.innerHTML = h.latest.html; n = 1; }
    if (c && e && e.n && !doc.querySelector('[data-live-employers]')) c.parentNode.insertAdjacentHTML('beforeend', e.html);
    return n;
  }
  function init() {
    dropClosed(document, new Date().toISOString().slice(0, 10)); /* rule A (3 Dec): a closed job never shows */
    var ed = document.body && document.body.getAttribute('data-edition');
    // Only where the platform Worker answers the /api/ routes on this host (build_site --live-api): a static host
    // (the demo, staging Pages) would log a 404 on every page.
    if (document.body.getAttribute('data-live-api') !== '1') return;
    if ((ed !== 'ie' && ed !== 'uk') || typeof fetch !== 'function') return;
    var base = document.body.getAttribute('data-api-base') || '';
    // '' = same origin; staging names the Worker origin
    if (!/^https:\/\/[a-z0-9.-]+$/i.test(base)) base = '';
    var home = 0, json = function (r) { return r.ok ? r.json() : null; };
    fetch(base + '/api/stats?site=' + ed, { credentials: 'omit' })
      .then(json)
      .then(function (s) { if (s && s.site === ed) { apply(document, s); if (!home) dropNotLive(document, s.live_ids); } })
      .catch(function () { /* offline or no Worker on this host (the static demo): keep the build-time figures */ });
    if (document.querySelector('.list--home')) fetch(base + '/api/home?site=' + ed, { credentials: 'omit' })
      .then(json)
      .then(function (h) { if (h && h.site === ed) home = applyHome(document, h); })
      .catch(function () {});
  }
  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
  }
  return { liveValues: liveValues, sectorCaption: sectorCaption, apply: apply, retitle: retitle, dropClosed: dropClosed, dropNotLive: dropNotLive, applyHome: applyHome };
});
