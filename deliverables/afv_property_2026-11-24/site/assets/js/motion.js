/* AFV Property Services: motion layer. Loaded by main.js after GSAP 3.12.5 + ScrollTrigger + Lenis 1.1.13 (never on lead
   pages, never under prefers-reduced-motion). Rule: only elements that start below the fold get an initial hidden state,
   so nothing on screen at load ever blinks, and every page is complete without this file. */
(function () {
  'use strict';
  var w = window, d = document, G = w.gsap, ST = w.ScrollTrigger, root = d.documentElement;
  if (!G || !ST || (w.matchMedia && w.matchMedia('(prefers-reduced-motion: reduce)').matches)) return;
  G.registerPlugin(ST);
  root.classList.add('is-motion');
  var $ = function (s, c) { return (c || d).querySelector(s); };
  var $$ = function (s, c) { return Array.prototype.slice.call((c || d).querySelectorAll(s)); };
  var desktop = w.matchMedia('(min-width: 801px)').matches;
  var below = function (el) { return el.getBoundingClientRect().top > w.innerHeight * 0.9; };
  var esc = function (t) { return t.replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };

  /* smooth inertial scroll (wheel only; touch keeps native scrolling), driven by the GSAP ticker */
  if (w.Lenis) {
    var lenis = new w.Lenis({ duration: 1.05, easing: function (t) { return Math.min(1, 1.001 - Math.pow(2, -10 * t)); }, smoothWheel: true });
    lenis.on('scroll', ST.update);
    G.ticker.add(function (t) { lenis.raf(t * 1000); });
    G.ticker.lagSmoothing(0);
    d.addEventListener('click', function (e) {
      var a = e.target.closest && e.target.closest('a[href^="#"]');
      if (!a || a.classList.contains('skip') || e.defaultPrevented) return;
      var id = a.getAttribute('href'), t = id.length > 1 ? d.getElementById(id.slice(1)) : null;
      if (!t) return;
      e.preventDefault();
      var hdr = $('.hdr');
      lenis.scrollTo(t, { offset: -((hdr ? hdr.offsetHeight : 72) + 12), onComplete: function () { if (!t.hasAttribute('tabindex')) t.setAttribute('tabindex', '-1'); t.focus({ preventScroll: true }); } });
      if (history.pushState) history.pushState(null, '', id);
    });
    w.__afvLenis = lenis;
  }

  /* hero: the film drifts slower than the page and the copy lifts away as you scroll past */
  var hero = $('[data-hero]');
  if (hero) {
    G.to($('.hero__media', hero), { yPercent: 14, ease: 'none', scrollTrigger: { trigger: hero, start: 'top top', end: 'bottom top', scrub: true } });
    G.to($('.hero__copy', hero), { y: -60, opacity: 0.2, ease: 'none', scrollTrigger: { trigger: hero, start: 'top top', end: 'bottom top', scrub: true } });
  }

  var run = function () {
    /* 1. section headings: masked line-by-line reveal; plain text is restored afterwards so it reflows on resize */
    $$('main .sec h2, main .phero h1').forEach(function (h) {
      if (h.closest('[data-hero], .reveal, .formcard, .helpbox') || h.children.length || !below(h)) return;
      var text = h.textContent, words = text.trim().split(/\s+/);
      h.innerHTML = words.map(function (x) { return '<span class="w">' + esc(x) + '</span>'; }).join(' ');
      var lines = [], top = null;
      $$('.w', h).forEach(function (s) { if (s.offsetTop !== top) { lines.push([]); top = s.offsetTop; } lines[lines.length - 1].push(s.textContent); });
      h.innerHTML = lines.map(function (l) { return '<span class="ln"><span>' + esc(l.join(' ')) + '</span></span>'; }).join(' ');
      h.classList.add('split-h');
      G.from($$('.ln > span', h), { yPercent: 108, duration: 1.1, ease: 'expo.out', stagger: 0.09,
        scrollTrigger: { trigger: h, start: 'top 88%', once: true },
        onComplete: function () { h.textContent = text; h.classList.remove('split-h'); } });
    });

    /* body copy: a quiet fade-up, staggered per batch */
    var copy = $$('main .sec .head > p, main .sec .lede, main .phero .lede, main .final p, main .regions > li, main .prose > p').filter(function (el) { return !el.closest('.reveal, [data-hero]') && below(el); });
    if (copy.length) {
      G.set(copy, { autoAlpha: 0, y: 18 });
      ST.batch(copy, { start: 'top 92%', once: true, onEnter: function (b) { G.to(b, { autoAlpha: 1, y: 0, duration: 0.9, ease: 'power3.out', stagger: 0.08, overwrite: true }); } });
    }

    /* 2. photographs: slow parallax depth (<= 8% travel) and an inset wipe as they enter */
    $$('main .ph').forEach(function (ph) {
      var img = $('img', ph);
      if (!img || ph.closest('[data-hero]')) return;
      G.set(img, { scale: 1.1 });
      G.fromTo(img, { yPercent: -4 }, { yPercent: 4, ease: 'none', scrollTrigger: { trigger: ph, start: 'top bottom', end: 'bottom top', scrub: true } });
      if (below(ph)) G.fromTo(ph, { clipPath: 'inset(9% 9% 9% 9% round 14px)' }, { clipPath: 'inset(0% 0% 0% 0% round 0px)', duration: 1.3, ease: 'expo.out', clearProps: 'clipPath', scrollTrigger: { trigger: ph, start: 'top 90%', once: true } });
    });

    /* 4. how it works: a gold line draws between the steps; each number counts in as its step lights up.
       Desktop pins the section for 70% of a viewport; phones play it in place as it scrolls through. */
    var how = $('[data-how]');
    if (how && below(how)) {
      var wrap = $('.steps-wrap', how), lis = $$('[data-step]', how), nums = $$('.steps__n', how), lit = 0;
      var light = function (n) {
        lis.forEach(function (li, i) { li.classList.toggle('is-on', i < n); });
        for (var i = lit; i < n; i++) (function (i) {
          var o = { v: 0 };
          G.to(o, { v: i + 1, duration: 0.7, ease: 'power2.out', onUpdate: function () { nums[i].textContent = String(Math.round(o.v)).padStart(2, '0'); } });
        })(i);
        lit = Math.max(lit, n);
      };
      wrap.style.setProperty('--prog', 0);
      nums.forEach(function (n) { n.textContent = '00'; });
      light(0);
      ST.create({ trigger: wrap, start: 'top 80%', once: true, onEnter: function () { light(1); } });
      var onUpd = function (self) {
        var p = self.progress;
        wrap.style.setProperty('--prog', p.toFixed(4));
        light(Math.max(lit, p < 0.42 ? 1 : p < 0.84 ? 2 : 3));
      };
      if (desktop) ST.create({ trigger: how, start: 'center center', end: '+=' + Math.round(w.innerHeight * 0.7), pin: true, scrub: 0.6, onUpdate: onUpd });
      else ST.create({ trigger: wrap, start: 'top 70%', end: 'bottom 55%', scrub: 0.4, onUpdate: onUpd });
    }

    /* 5. England map: corridors draw in on scroll, the lenses open, the points land */
    var map = $('[data-map]');
    if (map && below(map)) {
      var routes = $$('[data-route]', map);
      G.set(routes, { strokeDasharray: '1 1', strokeDashoffset: 1 });
      var tl = G.timeline({ scrollTrigger: { trigger: map, start: 'top 80%', end: 'center 45%', scrub: 0.8 } });
      tl.to(routes, { strokeDashoffset: 0, ease: 'none', duration: 1, stagger: 0.35 }, 0)
        .from($$('.lens', map), { opacity: 0, duration: 0.5, stagger: 0.2 }, 0.3)
        .from($$('.pt__dot', map), { scale: 0, transformOrigin: '50% 50%', duration: 0.4, stagger: 0.05 }, 0.5);
    }

    /* 8. areas marquee: GSAP loop whose speed follows scroll velocity; it eases to a stop on hover, focus or the pause button */
    var mq = $('[data-marquee]'), row = mq && $('.marquee__row', mq);
    if (row) {
      mq.classList.add('is-js');
      var tw = G.to(row, { xPercent: -50, duration: 48, ease: 'none', repeat: -1 });
      var hover = false, focus = false, boost = 0, onScreen = false;
      mq.addEventListener('pointerenter', function () { hover = true; });
      mq.addEventListener('pointerleave', function () { hover = false; });
      mq.addEventListener('focusin', function () { focus = true; });
      mq.addEventListener('focusout', function () { focus = false; });
      ST.create({ trigger: mq, start: 'top bottom', end: 'bottom top', onToggle: function (s) { onScreen = s.isActive; tw.paused(!onScreen); }, onUpdate: function (s) { boost = Math.min(3, Math.abs(s.getVelocity()) / 700); } });
      tw.paused(true);
      G.ticker.add(function () {
        if (!onScreen) return;
        var stop = hover || focus || mq.classList.contains('is-paused');
        var target = stop ? 0 : 1 + boost;
        boost *= 0.93;
        tw.timeScale(tw.timeScale() + (target - tw.timeScale()) * 0.08);
      });
    }

    ST.refresh();
  };
  if (d.fonts && d.fonts.ready) d.fonts.ready.then(run); else run();
})();
