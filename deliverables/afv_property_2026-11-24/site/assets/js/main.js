/* AFV Property Services: site behaviour. One IIFE, no globals except the hero hook. */
(function () {
  'use strict';
  var d = document, w = window, root = d.documentElement;
  root.classList.add('has-js');
  w.addEventListener('error', function () { root.classList.remove('has-js'); });
  var $ = function (s, c) { return (c || d).querySelector(s); };
  var $$ = function (s, c) { return Array.prototype.slice.call((c || d).querySelectorAll(s)); };
  var reduced = w.matchMedia && w.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var path = location.pathname.replace(/\/$/, '') || '/';

  /* cookieless page-view count */
  function track(name) {
    try {
      var body = JSON.stringify({ name: name, page: path });
      if (navigator.sendBeacon) navigator.sendBeacon('/api/event', new Blob([body], { type: 'application/json' }));
      else fetch('/api/event', { method: 'POST', body: body, headers: { 'content-type': 'application/json' }, keepalive: true });
    } catch (e) { /* advisory only */ }
  }
  if (!/^localhost$|^127\./.test(location.hostname) || /[?&]track=1/.test(location.search)) track('page_view');

  /* mobile menu */
  var menuBtn = $('[data-menu-btn]'), nav = $('[data-nav]');
  if (menuBtn && nav) {
    var mq = w.matchMedia('(max-width: 1080px)');
    var setMenu = function (open) {
      nav.classList.toggle('is-open', open);
      menuBtn.setAttribute('aria-expanded', String(open));
      menuBtn.textContent = open ? 'Close' : 'Menu';
      if (mq.matches) { if (open) nav.removeAttribute('inert'); else nav.setAttribute('inert', ''); } else nav.removeAttribute('inert');
    };
    setMenu(false);
    menuBtn.addEventListener('click', function () { setMenu(!nav.classList.contains('is-open')); });
    d.addEventListener('keydown', function (e) { if (e.key === 'Escape' && nav.classList.contains('is-open')) { setMenu(false); menuBtn.focus(); } });
    if (mq.addEventListener) mq.addEventListener('change', function () { setMenu(false); });
  }

  /* reveal: desktop only, phones always painted */
  var reveals = $$('.reveal');
  if (reveals.length) {
    if (!('IntersectionObserver' in w) || reduced || w.innerWidth < 800) reveals.forEach(function (el) { el.classList.add('is-in'); });
    else {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (en) { if (en.isIntersecting) { en.target.classList.add('is-in'); io.unobserve(en.target); } });
      }, { threshold: 0.01, rootMargin: '0px 0px 8% 0px' });
      reveals.forEach(function (el) { io.observe(el); });
      setTimeout(function () { reveals.forEach(function (el) { el.classList.add('is-in'); }); }, 2500);
    }
  }

  /* mobile callback bar: hidden until the first call to action has scrolled away */
  var bar = $('[data-mbar]');
  if (bar) {
    var anchor = $('[data-mbar-after]');
    var form = $('[data-form]');
    var syncBar = function () {
      var show = anchor ? anchor.getBoundingClientRect().bottom < 0 : w.scrollY > w.innerHeight * 0.4;
      if (form) { var r = form.getBoundingClientRect(); if (r.top < w.innerHeight && r.bottom > 0) show = false; }
      bar.classList.toggle('is-on', show);
    };
    w.addEventListener('scroll', syncBar, { passive: true }); syncBar();
  }

  /* magnetic buttons (desktop pointer only) */
  if (!reduced && w.matchMedia('(hover: hover) and (pointer: fine)').matches) {
    $$('[data-magnetic]').forEach(function (b) {
      b.addEventListener('pointermove', function (e) {
        var r = b.getBoundingClientRect();
        var x = (e.clientX - r.left - r.width / 2) * 0.18, y = (e.clientY - r.top - r.height / 2) * 0.28;
        b.style.transform = 'translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px)';
      });
      b.addEventListener('pointerleave', function () { b.style.transform = ''; });
    });
  }

  /* hero: scroll progress drives the beats; the 3D scene loads after first paint */
  var hero = $('[data-hero]');
  if (hero) {
    var beats = $$('[data-beat]', hero), rails = $$('[data-rail] li', hero), canvas = $('canvas', hero);
    var scene = null, ticking = false, lastP = -1;
    var progress = function () {
      var r = hero.getBoundingClientRect(), span = hero.offsetHeight - w.innerHeight;
      return span > 0 ? Math.min(1, Math.max(0, -r.top / span)) : 0;
    };
    var frame = function () {
      ticking = false;
      var p = progress();
      if (Math.abs(p - lastP) < 0.0005) return;
      lastP = p;
      var n = beats.length, idx = Math.min(n - 1, Math.floor(p * n * 0.999));
      beats.forEach(function (b, i) { b.classList.toggle('is-on', i === idx); b.setAttribute('aria-hidden', i === idx ? 'false' : 'true'); });
      rails.forEach(function (li, i) {
        var local = Math.min(1, Math.max(0, p * n - i));
        li.classList.toggle('is-on', i === idx);
        li.style.setProperty('--p', i < idx ? 1 : i === idx ? local.toFixed(3) : 0);
      });
      if (scene) scene.setProgress(p);
    };
    var onScroll = function () { if (!ticking) { ticking = true; w.requestAnimationFrame(frame); } };
    w.addEventListener('scroll', onScroll, { passive: true });
    w.addEventListener('resize', onScroll);
    frame();
    var still = /[?&]still=([0-9.]+)/.exec(location.search);
    var loadScene = function () {
      if (reduced || !canvas || /[?&]noscene=1/.test(location.search)) return;
      var gl; try { gl = canvas.getContext('webgl2') || canvas.getContext('webgl'); } catch (e) { gl = null; }
      if (!gl) return;
      import('/assets/js/hero.js').then(function (m) {
        scene = m.init(canvas, { mobile: w.innerWidth < 800, still: still ? parseFloat(still[1]) : null });
        scene.setProgress(still ? parseFloat(still[1]) : progress());
        scene.ready.then(function () { hero.classList.add('is-live'); });
        w.__afvHero = scene;
      }).catch(function () { /* poster stays */ });
    };
    var idle = w.requestIdleCallback || function (f) { return setTimeout(f, 200); };
    if (d.readyState === 'complete') idle(loadScene); else w.addEventListener('load', function () { idle(loadScene); });
  }

  /* enquiry forms: step 1 saves, step 2 asks for the callback */
  var params = new URLSearchParams(location.search);
  $$('[data-form]').forEach(function (wrap) {
    var f1 = $('form[data-step="1"]', wrap), f2 = $('form[data-step="2"]', wrap), done = $('[data-done]', wrap);
    if (!f1) return;
    var cat = $('select[name="category"]', f1);
    if (cat && params.get('category')) { var want = params.get('category'); if ($$('option', cat).some(function (o) { return o.value === want; })) cat.value = want; }
    var idem = (w.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now()) + Math.random();
    var state = { id: null, token: null };
    var sitekey = wrap.getAttribute('data-sitekey');
    if (sitekey) {
      var holder = $('[data-turnstile]', f1);
      var s = d.createElement('script');
      s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
      s.async = true;
      s.onload = function () { try { w.turnstile.render(holder, { sitekey: sitekey }); } catch (e) {} };
      d.head.appendChild(s);
    }
    var msg = function (form, text, ok) { var m = $('.formmsg', form); if (m) { m.textContent = text; m.className = 'formmsg ' + (ok ? 'is-ok' : 'is-err'); } };
    var post = function (url, data) {
      return fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(data) })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { j._status = r.status; return j; }); });
    };
    var invalid = function (form) {
      var bad = null;
      $$('input,select,textarea', form).forEach(function (el) {
        if (el.name === 'website' || el.type === 'hidden') return;
        var okField = el.checkValidity();
        el.setAttribute('aria-invalid', okField ? 'false' : 'true');
        if (!okField && !bad) bad = el;
      });
      return bad;
    };
    f1.addEventListener('submit', function (e) {
      e.preventDefault();
      var bad = invalid(f1);
      if (bad) { msg(f1, 'Please check the highlighted field.', false); bad.focus(); return; }
      var btn = $('button[type="submit"]', f1); btn.disabled = true; msg(f1, 'Sending...', true);
      var fd = new FormData(f1);
      var data = {
        name: fd.get('name'), email: fd.get('email'), message: fd.get('message') || '',
        category: fd.get('category') || wrap.getAttribute('data-category') || '',
        page: path, website: fd.get('website') || '', idem: idem,
        utm_source: params.get('utm_source') || '', utm_medium: params.get('utm_medium') || '', utm_campaign: params.get('utm_campaign') || '',
        referrer: d.referrer ? d.referrer.slice(0, 300) : '',
        turnstile: fd.get('cf-turnstile-response') || ''
      };
      post('/api/enquiry', data).then(function (j) {
        btn.disabled = false;
        if (!j.ok) { msg(f1, j.error || 'Sorry, something went wrong. Please try again.', false); return; }
        state.id = j.id; state.token = j.token;
        f1.hidden = true;
        if (f2) { f2.hidden = false; var h = $('h2,h3', f2); if (h) { h.setAttribute('tabindex', '-1'); h.focus(); } }
      }).catch(function () { btn.disabled = false; msg(f1, 'We could not reach our server. Please check your connection and try again.', false); });
    });
    if (f2) f2.addEventListener('submit', function (e) {
      e.preventDefault();
      var bad = invalid(f2);
      if (bad) { msg(f2, 'Please enter a UK phone number we can call.', false); bad.focus(); return; }
      var btn = $('button[type="submit"]', f2); btn.disabled = true; msg(f2, 'Sending...', true);
      var fd = new FormData(f2);
      post('/api/callback', { id: state.id, token: state.token, phone: fd.get('phone'), best_time: fd.get('best_time') || '' }).then(function (j) {
        btn.disabled = false;
        if (!j.ok) { msg(f2, j.error || 'Sorry, something went wrong. Please try again.', false); return; }
        f2.hidden = true;
        if (done) { done.hidden = false; var h = $('h2,h3', done); if (h) { h.setAttribute('tabindex', '-1'); h.focus(); } }
      }).catch(function () { btn.disabled = false; msg(f2, 'We could not reach our server. Please try again.', false); });
    });
  });
})();
