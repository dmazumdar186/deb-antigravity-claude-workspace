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

  /* cookieless counters: page views and form starts, with the source (utm_source, else the external referrer host) */
  var source = (function () {
    try {
      var u = new URLSearchParams(location.search).get('utm_source');
      if (u) return u.slice(0, 80);
      if (d.referrer) { var h = new URL(d.referrer).hostname; if (h && h !== location.hostname) return h.slice(0, 80); }
    } catch (e) { /* advisory only */ }
    return '';
  })();
  function track(name) {
    try {
      var body = JSON.stringify({ name: name, page: path, source: source });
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

  /* hero: scroll progress drives the beats and scrubs a photoreal frame sequence on a canvas.
     Poster (frame 0) paints first; after load the frames stream in (keyframes first, then coarse-to-fine),
     are kept as encoded blobs and decoded with createImageBitmap near the playhead (small LRU of bitmaps). */
  var hero = $('[data-hero]');
  if (hero) {
    var beats = $$('[data-beat]', hero), rails = $$('[data-rail] li', hero), canvas = $('canvas', hero);
    var film = null, ticking = false, lastP = -1;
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
      hero.style.setProperty('--exit', Math.max(0, Math.min(1, (p - 0.93) / 0.06)).toFixed(3));
      if (film) film.seek(p);
    };
    var onScroll = function () { if (!ticking) { ticking = true; w.requestAnimationFrame(frame); } };
    w.addEventListener('scroll', onScroll, { passive: true });
    w.addEventListener('resize', function () { if (film) film.resize(); lastP = -1; onScroll(); });
    frame();
    // set: f = frame URLs, k = the 4 keyframe indices, x[seg] = true when that transition is a crossfade
    // (drawn here from its two keyframes: a slow 1.00 -> 1.06 push, dissolving late in the beat so mid-beat frames stay clean) rather than filmed frames
    var makeFilm = function (set, mobile) {
      var ctx = canvas.getContext('2d'), n = set.f.length, k = set.k, x = set.x || [];
      var blobs = new Array(n), bmps = {}, held = 0, busy = {}, pinned = {};
      var cap = mobile ? 8 : 12, want = 0, shot = { i: 0 }, drawnKey = '', drawn = -1, loaded = 0, force = false;
      k.forEach(function (i) { pinned[i] = true; });
      var ease = function (t) { return t * t * (3 - 2 * t); };
      var near = function (i) { for (var dd = 0; dd < n; dd++) { if (bmps[i - dd]) return i - dd; if (bmps[i + dd]) return i + dd; } return -1; };
      var blit = function (b, s, alpha) {
        var cw = canvas.width, ch = canvas.height, f = Math.max(cw / b.width, ch / b.height) * s, dw = b.width * f, dh = b.height * f;
        ctx.globalAlpha = alpha; ctx.drawImage(b, (cw - dw) / 2, (ch - dh) / 2, dw, dh); ctx.globalAlpha = 1;
      };
      var paint = function () {
        var key;
        if (shot.a !== undefined && bmps[shot.a] && bmps[shot.b]) {
          var al = ease(Math.min(1, Math.max(0, (shot.t - 0.62) / 0.28)));
          key = 'x' + shot.a + ':' + shot.t.toFixed(4);
          if (key === drawnKey && !force) return;
          blit(bmps[shot.a], 1 + 0.06 * shot.t, 1);
          if (al > 0) blit(bmps[shot.b], 1.06 - 0.06 * shot.t, al);
          drawn = al < 0.5 ? shot.a : shot.b;
        } else {
          var i = near(shot.a !== undefined ? (shot.t < 0.5 ? shot.a : shot.b) : shot.i);
          if (i < 0) return;
          key = 'f' + i;
          if (key === drawnKey && !force) return;
          blit(bmps[i], 1, 1); drawn = i;
        }
        force = false; drawnKey = key;
        if (!hero.classList.contains('is-live')) hero.classList.add('is-live');
      };
      var evict = function () {
        while (held > cap) {
          var far = -1, fd = -1;
          for (var key in bmps) { var dist = Math.abs(key - want); if (dist > fd && +key !== drawn && !pinned[key]) { fd = dist; far = +key; } }
          if (far < 0) return;
          if (bmps[far].close) bmps[far].close();
          delete bmps[far]; held--;
        }
      };
      var decode = function (i) {
        if (i < 0 || i >= n || bmps[i] || busy[i] || !blobs[i]) return;
        busy[i] = true;
        createImageBitmap(blobs[i]).then(function (b) {
          delete busy[i];
          if (!pinned[i] && Math.abs(i - want) > cap) { if (b.close) b.close(); return; }
          bmps[i] = b;
          if (!pinned[i]) { held++; evict(); }
          paint();
        }).catch(function () { delete busy[i]; });
      };
      var around = function () { for (var dd = 0; dd <= 3; dd++) { decode(want + dd); decode(want - dd); } };
      // fetch order: keyframes, then halving strides (a coarse scrub works early, detail fills in)
      var order = [], seen = {};
      var add = function (i) { if (i >= 0 && i < n && !seen[i]) { seen[i] = 1; order.push(i); } };
      k.forEach(add);
      for (var step = 16; step >= 1; step = step / 2) for (var j = 0; j < n; j += step) add(j);
      var next = 0;
      var pump = function () {
        if (next >= order.length) return;
        var i = order[next++];
        fetch(set.f[i]).then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.blob(); })
          .then(function (bl) { blobs[i] = bl; loaded++; if (pinned[i] || Math.abs(i - want) <= 3) decode(i); })
          .catch(function () { /* a missing frame falls back to its nearest neighbour */ })
          .then(pump);
      };
      // playhead: each beat holds on its keyframe, then plays (or crossfades) into the next one
      var locate = function (p) {
        var seg = Math.min(2, Math.floor(p * 3)), t = ease(Math.min(1, Math.max(0, (p * 3 - seg - 0.14) / 0.72)));
        if (x[seg] && t > 0 && t < 1) return { a: k[seg], b: k[seg + 1], t: t };
        return { i: Math.round(k[seg] + (k[seg + 1] - k[seg]) * t) };
      };
      var api = {
        resize: function () {
          var dpr = Math.min(w.devicePixelRatio || 1, mobile ? 2 : 1.5);
          canvas.width = Math.round(canvas.clientWidth * dpr); canvas.height = Math.round(canvas.clientHeight * dpr);
          force = true; paint();
        },
        seek: function (p) {
          shot = locate(p);
          want = shot.a !== undefined ? (shot.t < 0.5 ? shot.a : shot.b) : shot.i;
          around(); paint();
        },
        info: function () { return { frames: n, loaded: loaded, bitmaps: held, want: want, drawn: drawn }; }
      };
      api.resize();
      api.seek(progress());
      for (var c = 0; c < (mobile ? 3 : 4); c++) pump();
      return api;
    };
    var start = function () {
      var data = $('#hero-film');
      if (reduced || !canvas || !data || !w.createImageBitmap || !w.fetch) return;
      var cfg;
      try { cfg = JSON.parse(data.textContent); } catch (e) { return; }
      var mobile = w.matchMedia('(max-width: 800px)').matches;
      film = makeFilm(mobile ? cfg.m : cfg.d, mobile);
      w.__afvHero = film; lastP = -1; frame();
    };
    if (d.readyState === 'complete') start(); else w.addEventListener('load', start);
  }

  /* enquiry forms: step 1 saves, step 2 asks for the callback */
  var params = new URLSearchParams(location.search);
  $$('[data-form]').forEach(function (wrap) {
    var f1 = $('form[data-step="1"]', wrap), f2 = $('form[data-step="2"]', wrap), done = $('[data-done]', wrap);
    if (!f1) return;
    var cat = $('select[name="category"]', f1);
    if (cat && params.get('category')) { var want = params.get('category'); if ($$('option', cat).some(function (o) { return o.value === want; })) cat.value = want; }
    // one session key per form per page load: a retry of the same message dedupes server-side, a new message is a new enquiry
    var sessionKey = (w.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now()) + Math.random();
    var state = { id: null, token: null };
    var started = false;
    f1.addEventListener('focusin', function () { if (!started) { started = true; track('form_start'); } });
    var sitekey = wrap.getAttribute('data-sitekey');
    var tsWidget = null;
    if (sitekey) {
      var holder = $('[data-turnstile]', f1);
      var boot = function () { try { tsWidget = w.turnstile.render(holder, { sitekey: sitekey, action: 'enquiry' }); } catch (e) {} };
      if (w.turnstile) boot();
      else {
        (w.__afvTs = w.__afvTs || []).push(boot);
        if (!d.querySelector('script[data-ts]')) {
          var s = d.createElement('script');
          s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
          s.async = true; s.setAttribute('data-ts', '');
          s.onload = function () { (w.__afvTs || []).forEach(function (f) { f(); }); w.__afvTs = []; };
          d.head.appendChild(s);
        }
      }
    }
    var tsReset = function () { try { if (w.turnstile && tsWidget !== null) w.turnstile.reset(tsWidget); } catch (e) {} };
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
      var fd = new FormData(f1);
      if (sitekey && !fd.get('cf-turnstile-response')) { msg(f1, 'Please complete the security check, then send again.', false); return; }
      var btn = $('button[type="submit"]', f1); btn.disabled = true; msg(f1, 'Sending...', true);
      var data = {
        name: fd.get('name'), email: fd.get('email'), message: fd.get('message') || '',
        category: fd.get('category') || wrap.getAttribute('data-category') || '',
        page: path, website: fd.get('website') || '', session_key: sessionKey,
        followup_consent: fd.get('followup_consent') === '1',
        utm_source: params.get('utm_source') || '', utm_medium: params.get('utm_medium') || '', utm_campaign: params.get('utm_campaign') || '',
        referrer: d.referrer ? d.referrer.slice(0, 300) : '',
        turnstile: fd.get('cf-turnstile-response') || ''
      };
      post('/api/enquiry', data).then(function (j) {
        btn.disabled = false;
        if (!j.ok) { tsReset(); msg(f1, j.error || 'Sorry, something went wrong. Please try again.', false); return; }
        state.id = j.id; state.token = j.token;
        f1.hidden = true;
        if (f2) { f2.hidden = false; var h = $('h2,h3', f2); if (h) { h.setAttribute('tabindex', '-1'); h.focus(); } }
      }).catch(function () { btn.disabled = false; tsReset(); msg(f1, 'We could not reach our server. Please check your connection and try again.', false); });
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

  /* marquee: visible pause control (WCAG 2.2.2); also pauses on hover and keyboard focus via CSS */
  $$('[data-marquee-btn]').forEach(function (b) {
    var m = $('[data-marquee]');
    if (!m) return;
    b.addEventListener('click', function () {
      var paused = !m.classList.contains('is-paused');
      m.classList.toggle('is-paused', paused);
      b.setAttribute('aria-pressed', String(paused));
      b.textContent = paused ? 'Play scrolling' : 'Pause scrolling';
    });
  });

  /* lead-page film: poster + play button; the <video> (with controls) is created only when the visitor presses play */
  $$('[data-video]').forEach(function (box) {
    var btn = $('.video__play', box);
    if (!btn) return;
    btn.addEventListener('click', function () {
      var v = d.createElement('video');
      v.controls = true; v.muted = true; v.playsInline = true; v.autoplay = true; v.preload = 'auto';
      v.setAttribute('aria-label', box.getAttribute('data-label') || 'Film');
      [['data-webm', 'video/webm'], ['data-mp4', 'video/mp4']].forEach(function (p) {
        var src = box.getAttribute(p[0]); if (!src) return;
        var so = d.createElement('source'); so.src = src; so.type = p[1]; v.appendChild(so);
      });
      while (box.firstChild) box.removeChild(box.firstChild);
      box.appendChild(v); box.classList.add('is-playing');
      var pr = v.play(); if (pr && pr.catch) pr.catch(function () { /* controls stay available */ });
      v.focus();
    });
  });
})();
