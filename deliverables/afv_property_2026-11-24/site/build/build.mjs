#!/usr/bin/env node
// AFV Property Services static build. Reads content/*.json + content/**/*.md, writes public/.
// usage: node build/build.mjs   (env TURNSTILE_SITEKEY overrides content/site.json turnstile_sitekey, e.g. the test key locally;
//        LISTINGS_FILE to test listings). Fails (exit 1) if public/ HTML or PDFs contain a visible [Placeholder] or "to be confirmed".
import { readFileSync, writeFileSync, mkdirSync, existsSync, readdirSync, statSync, cpSync, rmSync } from 'node:fs';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const OUT = join(ROOT, 'public');
const C = (f) => JSON.parse(readFileSync(join(ROOT, 'content', f), 'utf8'));
const site = C('site.json'), home = C('home.json'), services = C('services.json'), leads = C('lead_pages.json');
const items = (x) => Array.isArray(x) ? x : (x.items || []);
const areasData = C('areas.json'), pages = C('pages.json'), testimonials = items(C('testimonials.json')), about = C('about.json'), COUNTIES = C('england_counties.json');
const listings = items(JSON.parse(readFileSync(process.env.LISTINGS_FILE || join(ROOT, 'content', 'listings.json'), 'utf8')));
const SITEKEY = process.env.TURNSTILE_SITEKEY ?? site.turnstile_sitekey ?? '';
// launch flag: false = pre-launch, whole site noindex/nofollow + robots Disallow: / (decision A)
const LAUNCH = site.launch === true;
const REG = site.registrations || {};
// regulated pages (wholesaling, rentals) stay out of the sitemap and noindex until the registration numbers exist (decision C)
const REGISTERED = !!(REG.redress_number && REG.hmrc_aml);
// held = built and reachable by direct URL (noindex), but out of the sitemap and linked from NO public page (memo MUST 2-3).
// Rentals also needs a client money protection scheme (registrations.cmp_scheme), unless AFV confirms it holds no client money.
const isHeld = (l) => !!l.regulated && !(REGISTERED && (l.category !== 'rentals' || REG.cmp_scheme));
const HELD = new Set(leads.filter(isHeld).map((l) => '/' + l.slug));
const linkable = (href) => !HELD.has(String(href).split(/[?#]/)[0]);
// SEO bounds, enforced by assertPublic(): <title> <= 60 characters, meta description <= 155
const TITLE_MAX = 60, DESC_MAX = 155;
// a "Base | AFV Property Services" title that is too long falls back to "Base | AFV", then to "Base" (the gate catches the rest)
function fitTitle(t) {
  const sfx = ` | ${site.name}`;
  if (t.length <= TITLE_MAX || !t.endsWith(sfx)) return t;
  const base = t.slice(0, -sfx.length);
  return `${base} | AFV`.length <= TITLE_MAX ? `${base} | AFV` : base;
}
const firstFit = (...c) => c.find((d) => d && d.length <= DESC_MAX) || c[c.length - 1];
const BUILD = new Date().toISOString().slice(0, 10); // sitemap lastmod + footer year only; asset URLs carry content hashes (hashAssets)

// ---------- helpers
const esc = (s = '') => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const write = (rel, html) => { const p = join(OUT, rel); mkdirSync(dirname(p), { recursive: true }); writeFileSync(p, html); };
const urlOf = (rel) => rel === 'index.html' ? '/' : '/' + rel.replace(/\.html$/, '').replace(/\/index$/, '');
const sitemap = [];

function webpSize(file) {
  try {
    const b = readFileSync(file);
    const fmt = b.toString('ascii', 12, 16);
    if (fmt === 'VP8X') return [1 + b.readUIntLE(24, 3), 1 + b.readUIntLE(27, 3)];
    if (fmt === 'VP8 ') return [b.readUInt16LE(26) & 0x3fff, b.readUInt16LE(28) & 0x3fff];
    if (fmt === 'VP8L') { const n = b.readUInt32LE(21); return [1 + (n & 0x3fff), 1 + ((n >> 14) & 0x3fff)]; }
  } catch {}
  return null;
}
const GEN = join(ROOT, 'assets', 'img', 'gen');
const FALLBACK = { sell: 'semi', buy: 'terrace-a', 'first-time-buyers': 'terrace-b', rentals: 'terrace-a', about: 'banner-a', suffolk: 'banner-b' };
const ALT = {
  'hero-poster': 'Illustrative image: a street of British homes at dusk', sell: 'Illustrative photo: a red-brick semi-detached house',
  buy: 'Illustrative photo: a row of red-brick terraced homes', 'first-time-buyers': 'Illustrative photo: the front door of a starter home',
  wholesaling: 'Illustrative photo: a house ready for renovation', repossession: 'Illustrative photo: a quiet residential street',
  rentals: 'Illustrative photo: a terraced street of rented homes', suffolk: 'Illustrative photo: the Suffolk coast',
  'london-west': 'Illustrative photo: new homes in west London', 'west-midlands': 'Illustrative photo: homes in the West Midlands',
  cumbria: 'Illustrative photo: the West Cumbrian coast', investing: 'Illustrative photo: a street of period homes',
  contractor: 'Illustrative photo: builders working on a brick house', about: 'Illustrative photo: British homes',
  'sell-home': 'Illustrative photo: a red-brick semi-detached house with bay windows', 'about-hero': 'Illustrative image: a village street of flint and brick cottages on the Suffolk coast'
};
let MANI = {}; try { for (const m of JSON.parse(readFileSync(join(GEN, 'manifest.json'), 'utf8'))) if (m.alt) MANI[m.name] = `Illustrative image: ${m.alt.charAt(0).toLowerCase()}${m.alt.slice(1)}`; } catch {}
function hasGen(name) { return existsSync(join(GEN, `${name}.webp`)); }
// picture: generated image if present, else a supplied spec photo, else a CSS gradient block
function pic(name, { sizes = '(max-width: 800px) 100vw, 50vw', cls = 'ph', eager = false, alt } = {}) {
  const a = esc(alt || (hasGen(name) && MANI[name]) || ALT[name] || 'Illustrative photo');
  const load = eager ? 'fetchpriority="high" decoding="async"' : 'loading="lazy" decoding="async"';
  if (hasGen(name)) {
    const big = `/assets/img/gen/${name}.webp`; const small = existsSync(join(GEN, `${name}-800.webp`)) ? `/assets/img/gen/${name}-800.webp` : big;
    const [w, h] = webpSize(join(GEN, `${name}.webp`)) || [1600, 1000];
    const [sw] = webpSize(join(GEN, `${name}-800.webp`)) || [800];
    return `<div class="${cls}"><img src="${small}" srcset="${small} ${sw}w, ${big} ${w}w" sizes="${sizes}" width="${w}" height="${h}" alt="${a}" ${load}></div>`;
  }
  const fb = FALLBACK[name];
  if (fb) { const f = join(ROOT, 'assets', 'img', 'spec', `${fb}.webp`); const [w, h] = webpSize(f) || [800, 600]; return `<div class="${cls}"><img src="/assets/img/spec/${fb}.webp" width="${w}" height="${h}" alt="${a}" ${load}></div>`; }
  return `<div class="${cls} ph--warm" role="presentation"></div>`;
}

// tiny markdown: frontmatter, ## headings, lists, paragraphs, **bold**, [links](url)
function md(src) {
  const m = /^---\n([\s\S]*?)\n---\n?/.exec(src); const meta = {};
  if (m) for (const line of m[1].split('\n')) { const i = line.indexOf(':'); if (i > 0) meta[line.slice(0, i).trim()] = line.slice(i + 1).trim(); }
  const body = m ? src.slice(m[0].length) : src;
  const inline = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_, txt, href) => {
    const ext = /^https?:/.test(href); return `<a href="${href}"${ext ? ' rel="external noopener"' : ''}>${txt}</a>`; });
  const out = []; let list = null;
  for (const block of body.split(/\n\s*\n/)) {
    const lines = block.trim().split('\n'); if (!lines[0]) continue;
    if (lines[0].startsWith('## ')) { out.push(`<h2>${inline(lines[0].slice(3))}</h2>`); continue; }
    if (lines.every((l) => l.startsWith('- '))) { out.push('<ul>' + lines.map((l) => `<li>${inline(l.slice(2))}</li>`).join('') + '</ul>'); continue; }
    out.push(`<p>${inline(lines.join(' '))}</p>`);
  }
  return { meta, html: out.join('\n') };
}
const posts = readdirSync(join(ROOT, 'content', 'blog')).filter((f) => f.endsWith('.md')).map((f) => ({ slug: f.replace(/\.md$/, ''), ...md(readFileSync(join(ROOT, 'content', 'blog', f), 'utf8')) })).sort((a, b) => (b.meta.date || '').localeCompare(a.meta.date || ''));
const legal = Object.fromEntries(['privacy', 'cookies', 'terms', 'complaints'].map((k) => [k, md(readFileSync(join(ROOT, 'content', 'legal', `${k}.md`), 'utf8'))]));
// redress-scheme escalation appears on /complaints only once AFV is a member (content/site.json registrations)
if (REG.redress_scheme && REG.redress_number) legal.complaints.html += `\n<h2>Independent redress</h2>\n<p>${esc(site.name)} is a member of ${esc(REG.redress_scheme)} (membership number ${esc(REG.redress_number)}). If we have not resolved your complaint within eight weeks, or you are unhappy with our final answer, you can ask the scheme to review it.</p>`;
const fmtDate = (iso) => new Date(iso + 'T12:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });

// listings: build fails if Part A essentials are missing
for (const l of listings) {
  const a = l.part_a || {};
  for (const k of ['price', 'council_tax_band', 'tenure']) if (!a[k]) { console.error(`listing ${l.slug || '?'} is missing part_a.${k} (material information)`); process.exit(1); }
  if (!l.photos || !l.photos.length || l.photos.some((p) => !p.source)) { console.error(`listing ${l.slug} needs real photos with a source record`); process.exit(1); }
}

// ---------- shared chrome
const ORG = { '@context': 'https://schema.org', '@type': 'Organization', name: site.name, url: site.url, logo: `${site.url}/assets/img/brand/icon-512.png`, slogan: `${site.tagline} ${site.tagline2}`, areaServed: areasData.areas.map((a) => ({ '@type': 'Place', name: a.name })) };

function head({ title, description, rel, og = '/assets/img/og.jpg', jsonld = [], noindex = false }) {
  title = fitTitle(title);
  const canon = site.url + urlOf(rel);
  return `<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>${esc(title)}</title>
<meta name="description" content="${esc(description)}">
<link rel="canonical" href="${canon}">
${!LAUNCH ? '<meta name="robots" content="noindex, nofollow">\n' : noindex ? '<meta name="robots" content="noindex">\n' : ''}<meta property="og:type" content="website">
<meta property="og:site_name" content="${esc(site.name)}">
<meta property="og:title" content="${esc(title)}">
<meta property="og:description" content="${esc(description)}">
<meta property="og:url" content="${canon}">
<meta property="og:image" content="${site.url}${og}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#13275A">
<link rel="icon" href="/favicon.ico" sizes="48x48">
<link rel="icon" type="image/png" sizes="32x32" href="/assets/img/brand/icon-32.png">
<link rel="apple-touch-icon" href="/assets/img/brand/icon-180.png">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="preload" href="/assets/fonts/manrope-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/assets/fonts/fraunces-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/assets/css/site.css">
${[ORG, ...jsonld].map((j) => `<script type="application/ld+json">${JSON.stringify(j)}</script>`).join('\n')}
</head>`;
}

// header logo: the AFV mark (top of the raster, the tiny "Ltd" line is cropped) plus a live-text wordmark that stays legible
const logoMark = (over) => `<a class="logo logo--hdr" href="/"><span class="logo__mark"><img src="/assets/img/brand/logo-h128.webp" width="190" height="128" alt="${esc(site.name)}">${over ? `<img class="logo__light" src="/assets/img/brand/logo-light-h128.webp" width="190" height="128" alt="" aria-hidden="true">` : ''}</span><span class="logo__word" aria-hidden="true"><span>Property</span><span>Services</span></span></a>`;
// header call-to-action label (kept on one line by CSS at every width)
const ctaLabel = () => esc(site.cta.label);
function header(current, over = false) {
  const links = site.nav.map((n) => `<li><a href="${n.href}"${current === n.href ? ' aria-current="page"' : ''}>${esc(n.label)}</a></li>`).join('');
  return `<a class="skip" href="#main">Skip to content</a>
<header class="hdr"${over ? ' data-over' : ''}>
 <div class="wrap">
  ${logoMark(over)}
  <button class="menu-btn" type="button" aria-expanded="false" aria-controls="site-nav" data-menu-btn>Menu</button>
  <nav class="nav" id="site-nav" aria-label="Main" data-nav><ul>${links}<li class="nav-cta"><a href="${site.cta.href}">${esc(site.cta.label)}</a></li></ul></nav>
  <a class="btn btn--cta" href="${site.cta.href}" data-magnetic>${ctaLabel()}</a>
 </div>
</header>`;
}
const lpHeader = (calm = false) => `<a class="skip" href="#main">Skip to content</a>
<header class="hdr lp-hdr">
 <div class="wrap">
  <div class="lp-brand">${logoMark(false)}<a class="lp-home" href="/"><span aria-hidden="true">&larr;</span> Home</a></div>
  <a class="btn btn--hdr" href="#enquire"${calm ? '' : ' data-magnetic'}>${ctaLabel()}</a>
 </div>
</header>`;

function footer() {
  // social links and legal lines render only when the facts exist (no visible placeholders, decision B)
  const social = [site.social.facebook && `<li><a href="${esc(site.social.facebook)}" rel="external noopener">Facebook</a></li>`, site.social.instagram && `<li><a href="${esc(site.social.instagram)}" rel="external noopener">Instagram</a></li>`].filter(Boolean).join('');
  const legalLine = site.legal_name ? `<p>${esc(site.name)} is the trading name of ${esc(site.legal_name)}.</p>` : `<p>&copy; ${BUILD.slice(0, 4)} ${esc(site.name)}</p>`;
  return `<footer class="ftr">
 <div class="wrap">
  <div class="ftr__grid">
   <div>
    <a class="logo" href="/" aria-label="${esc(site.name)} home"><img src="/assets/img/brand/logo-light-h128.webp" width="190" height="128" alt="${esc(site.name)}" decoding="async"></a>
    <p class="ftr__tag">${esc(site.tagline)}<br>${esc(site.tagline2)}</p>
   </div>
   <div><h2>How we help</h2><ul>${leads.filter((l) => linkable('/' + l.slug)).map((l) => `<li><a href="/${l.slug}">${esc(services.find((s) => s.href === '/' + l.slug)?.title || l.slug)}</a></li>`).join('')}</ul></div>
   <div><h2>Areas</h2><ul>${areasData.regions.map((r) => `<li><a href="/areas#${r.id}">${esc(r.name)}</a></li>`).join('')}</ul></div>
   <div><h2>Company</h2><ul><li><a href="/about">About</a></li><li><a href="/homes-for-sale">Homes for sale</a></li><li><a href="/blog">Guides</a></li><li><a href="/contact">Contact</a></li>${social}</ul></div>
  </div>
  <div class="ftr__legal">
   ${legalLine}
   <p><a href="/privacy">Privacy</a> &nbsp; <a href="/cookies">Cookies</a> &nbsp; <a href="/terms">Terms</a> &nbsp; <a href="/complaints">Complaints</a></p>
   <p class="ftr__credit"><a href="https://prodcraft.fyi" target="_blank" rel="noopener noreferrer">Designed by Debanjan Mazumdar · ProdCraft</a></p>
  </div>
 </div>
</footer>`;
}
const mbar = (href = '/contact', label = site.cta.label) => `<div class="mbar" data-mbar><a class="btn btn--gold" href="${href}">${esc(label)}</a></div>`;
const scripts = `<script src="/assets/js/main.js" defer></script>${site.cf_analytics_token ? `\n<script defer src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon='{"token": "${esc(site.cf_analytics_token)}"}'></script>` : ''}`;

function page({ rel, title, description, body, current, lp = false, calm = false, over = false, jsonld, og, bar = true, barHref, barLabel, noindex, inSitemap = true }) {
  const html = `${head({ title, description, rel, jsonld, og, noindex })}
<body${calm ? ' class="calm"' : ''}>
${lp ? lpHeader(calm) : header(current, over)}
<main id="main" class="${lp ? 'lp-main' : 'page-main'}">
${body}
</main>
${footer()}
${bar ? mbar(barHref, barLabel) : ''}
${scripts}
</body>
</html>
`;
  write(rel, html);
  if (!noindex && inSitemap && rel !== '404.html') sitemap.push(urlOf(rel));
}

// ---------- enquiry form (two steps)
// followup=false hides the optional marketing opt-in (repossession / help-box pages: no marketing ask to people in distress)
function form({ category = '', select = false, guide = null, title = 'Request a callback', intro = '', id = 'enquire', followup = true }) {
  const opts = site.categories.map((c) => `<option value="${c.value}">${esc(c.label)}</option>`).join('');
  const times = site.best_times.map((t) => `<option>${esc(t)}</option>`).join('');
  const uid = id;
  // method/action: without JavaScript the browser posts to the API (form-encoded) and gets an HTML answer; nothing goes into a URL
  return `<div class="formcard" id="${uid}" data-form${category ? ` data-category="${category}"` : ''}${SITEKEY ? ` data-sitekey="${esc(SITEKEY)}"` : ''}>
 <form data-step="1" method="post" action="/api/enquiry" novalidate>
  <h2>${esc(title)}</h2>
  ${intro ? `<p>${esc(intro)}</p>` : ''}
  ${select ? `<div class="field"><label for="${uid}-cat">What is your enquiry about?</label><select id="${uid}-cat" name="category" required><option value="" disabled selected>Choose one</option>${opts}</select></div>` : `<input type="hidden" name="category" value="${category}">`}
  <div class="field"><label for="${uid}-name">Your name</label><input id="${uid}-name" name="name" type="text" autocomplete="name" autocapitalize="words" enterkeyhint="next" required maxlength="120"></div>
  <div class="field"><label for="${uid}-email">Email address</label><input id="${uid}-email" name="email" type="email" inputmode="email" autocomplete="email" autocapitalize="off" enterkeyhint="next" required maxlength="200"></div>
  <div class="field"><label for="${uid}-msg">Message <span class="opt">(optional)</span></label><textarea id="${uid}-msg" name="message" maxlength="2000" enterkeyhint="send"></textarea></div>
  <div class="hp" aria-hidden="true"><label for="${uid}-web">Leave this empty</label><input id="${uid}-web" name="website" type="text" tabindex="-1" autocomplete="off"></div>
  <div data-turnstile></div>
  ${followup ? `<div class="check"><input id="${uid}-fu" name="followup_consent" type="checkbox" value="1"><label for="${uid}-fu">${esc(site.followup_consent)} <span class="opt">(optional)</span></label></div>` : ''}
  <p class="consent">${esc(site.consent)} <a href="/privacy">Privacy notice</a></p>
  <button class="btn btn--gold" type="submit" data-magnetic>Send my enquiry</button>
  <p class="formmsg" role="status" aria-live="polite"></p>
 </form>
 <form data-step="2" method="post" action="/api/callback" hidden novalidate>
  <p class="saved">Thank you. Your enquiry is saved.</p>
  <h2>Would you like a call back?</h2>
  <p>We will reply to the email address you gave. If you would also like a call, leave a number and the best time to reach you.</p>
  ${guide ? `<a class="dl" href="/assets/guides/${guide.file}" download data-guide>${esc(guide.label)}</a>` : ''}
  <div class="field"><label for="${uid}-phone">Phone number</label><input id="${uid}-phone" name="phone" type="tel" inputmode="tel" autocomplete="tel" enterkeyhint="next" required pattern="[0-9 \\+\\(\\)\\-]{10,20}"></div>
  <div class="field"><label for="${uid}-time">Best time to call</label><select id="${uid}-time" name="best_time">${times}</select></div>
  <p class="consent">We use your number only to call you about this enquiry. <a href="/privacy">Privacy notice</a></p>
  <button class="btn btn--gold" type="submit">Request my callback</button>
  <p class="formmsg" role="status" aria-live="polite"></p>
 </form>
 <div data-done hidden>
  <h2>Callback requested</h2>
  <p>Thank you. We have your enquiry, your number and the time that suits you.</p>
  <h3>What happens next</h3>
  <ol class="next"><li>A member of the AFV team reads your enquiry.</li><li>We call you, at the time you chose where we can.</li><li>We talk through your options. You decide what happens next.</li></ol>
  <p>We do not send automatic emails, so please look out for our call.</p>
  ${guide ? `<a class="dl" href="/assets/guides/${guide.file}" download>${esc(guide.label)}</a>` : ''}
  <p><a href="/blog">Read our guides</a> while you wait.</p>
 </div>
</div>`;
}

// ---------- pages
// cinematic hero: full-bleed muted loop (graded Kling clip, build/hero_media.sh) over its graded poster (the LCP).
// main.js picks the 16:9 or the 9:16 file from the data attributes, plays it once it can, and fades it in; reduced motion keeps
// the poster. Without the video files the build ships the poster with a slow CSS push-in (hero--still), wiring unchanged.
const HERO = { d: '/assets/img/hero/poster-d.webp', m: '/assets/img/hero/poster-m.webp' };
const HERO_VID = ['hero-d.webm', 'hero-d.mp4', 'hero-m.webm', 'hero-m.mp4'];
const heroHasVideo = () => HERO_VID.every((f) => existsSync(join(ROOT, 'assets', 'video', f)));
for (const f of Object.values(HERO)) if (!existsSync(join(ROOT, f.slice(1)))) { console.error(`BUILD FAILED: hero poster ${f} missing (run build/hero_media.sh)`); process.exit(1); }
function homePage() {
  const h = home.hero;
  const vid = heroHasVideo();
  const poster = `<picture><source media="(max-width: 800px)" srcset="${HERO.m}" width="720" height="1280"><img class="hero__poster" src="${HERO.d}" alt="" width="1600" height="900" fetchpriority="high" decoding="async" elementtiming="hero-poster"></picture>`;
  const video = vid ? `<video class="hero__video" muted loop playsinline preload="none" poster="${HERO.d}" disablepictureinpicture aria-hidden="true" tabindex="-1" data-hero-video data-d-webm="/assets/video/hero-d.webm" data-d-mp4="/assets/video/hero-d.mp4" data-m-webm="/assets/video/hero-m.webm" data-m-mp4="/assets/video/hero-m.mp4"></video>` : '';
  // headline split at the comma into two masked lines (the reveal runs in CSS on first paint)
  const lines = h.stages[0].title.split(/(?<=,)\s+/).map((t) => `<span class="ln"><span>${esc(t)}</span></span>`).join(' ');
  // who we help (editorial): the first three services as alternating feature rows (photo sizes vary), the rest as a
  // typographic index whose photo follows the cursor on desktop (main.js) and sits inline as a thumbnail on phones
  const svc = services.filter((s) => linkable(s.href));
  const num = (i) => String(i + 1).padStart(2, '0');
  const feats = svc.slice(0, 3).map((s, i) => `<a class="feat feat--${i + 1}" href="${s.href}">${pic(s.img, { cls: 'ph feat__ph', sizes: '(max-width: 800px) 100vw, 55vw' })}<div class="feat__txt"><div><span class="feat__n" aria-hidden="true">${num(i)}</span><h3>${esc(s.title)}</h3></div><div><p>${esc(s.text)}</p><span class="go">Start here</span></div></div></a>`).join('');
  const idxImg = (name) => hasGen(name) ? `/assets/img/gen/${existsSync(join(GEN, `${name}-800.webp`)) ? name + '-800' : name}.webp` : '';
  const index = svc.slice(3).map((s, i) => `<li><a class="index__row reveal" href="${s.href}" data-img="${idxImg(s.img)}"><span class="index__n" aria-hidden="true">${num(i + 3)}</span><span class="index__t">${esc(s.title)}</span><span class="index__d">${esc(s.text)}</span><span class="index__slot" aria-hidden="true"></span><span class="index__go" aria-hidden="true">&rarr;</span>${pic(s.img, { cls: 'ph index__ph', sizes: '(max-width: 800px) 100vw, 240px' })}</a></li>`).join('');
  const steps = home.steps.items.map((s, i) => `<li data-step><span class="steps__n" aria-hidden="true" data-n="${i + 1}"></span><h3>${esc(s.title)}</h3><p>${esc(s.text)}</p></li>`).join('');
  const why = home.why.items.map((s, i) => `<li class="reveal"><span class="why__n" aria-hidden="true">${num(i)}</span><h3>${esc(s.title)}</h3><p>${esc(s.text)}</p></li>`).join('');
  const st = home.statement;
  const customers = testimonials.filter((t) => t.type === 'customer'); // personal and partner words live on About; the home page shows completed customer cases only
  const cases = customers.length ? `<section class="sec" aria-labelledby="cases-h"><div class="wrap"><h2 id="cases-h">${esc(home.cases.title)}</h2><div class="cards cards--quote">${customers.map((t) => `<figure class="card"><div class="body"><blockquote><p>${esc(t.quote)}</p></blockquote><figcaption>${esc([t.name, t.area].filter(Boolean).join(', '))}</figcaption></div></figure>`).join('')}</div></div></section>` : '';
  const body = `<section class="hero${vid ? '' : ' hero--still'}" data-hero aria-label="Introduction">
 <div class="hero__media">${poster}${video}</div>
 <div class="hero__grain" aria-hidden="true"></div>
 <div class="hero__shade" aria-hidden="true"></div>
 <div class="hero__copy"><div class="wrap">
  <h1 class="hero__title">${lines}</h1>
  <p class="hero__sub">${esc(h.stages[0].text)}</p>
  <div class="hero__actions" data-mbar-after><a class="btn btn--gold btn--arrow" href="${h.primary.href}" data-magnetic>${esc(h.primary.label)}</a><a class="btn btn--ghost-light" href="${h.secondary.href}">${esc(h.secondary.label)}</a></div>
 </div></div>
</section>
<section class="band" aria-labelledby="band-h">
 ${pic(st.img, { cls: 'ph band__ph', sizes: '100vw' })}
 <div class="band__copy"><div class="wrap">
  <h2 class="band__title" id="band-h">${esc(st.title)}</h2>
  <p class="band__text">${esc(st.text)} <a href="#areas-h">${esc(st.link)}</a></p>
 </div></div>
</section>
<section class="sec sec--help" id="help" aria-labelledby="help-h">
 <div class="wrap">
  <div class="head head--xl"><div><hr class="rule"><h2 id="help-h" class="display">${esc(home.help.title)}</h2></div><p>${esc(home.help.intro)}</p></div>
  <div class="feats">${feats}</div>
  ${index ? `<ul class="index" data-index>${index}</ul>` : ''}
 </div>
</section>
<section class="sec sec--alt sec--how" aria-labelledby="how-h" data-how>
 <div class="wrap">
  <div class="head head--xl"><div><hr class="rule"><h2 id="how-h" class="display">${esc(home.steps.title)}</h2></div><p>Every enquiry follows the same three steps.</p></div>
  <div class="steps-wrap"><div class="steps__track" aria-hidden="true"><i data-steps-line></i></div><ol class="steps steps--seq">${steps}</ol></div>
 </div>
</section>
<section class="sec sec--areas" aria-labelledby="areas-h">
 <div class="wrap">
  <div class="areas-grid">
   ${mapSvg()}
   <div>
    <hr class="rule"><h2 id="areas-h" class="display">${esc(home.areas.title)}</h2>
    <p class="lede">${esc(home.areas.intro)}</p>
    ${regionList()}
   </div>
  </div>
 </div>
</section>
<section class="sec sec--alt sec--why" aria-labelledby="why-h">
 <div class="wrap why-grid">
  <div class="why-grid__head"><hr class="rule"><h2 id="why-h" class="display">${esc(home.why.title)}</h2><p>We are a new business, so we will not show you numbers we have not earned yet. This is how we work.</p></div>
  <ol class="why why--list">${why}</ol>
 </div>
</section>
${cases}
<section class="sec sec--guides" aria-labelledby="blog-h">
 <div class="wrap">
  <div class="head head--guides"><div><hr class="rule"><h2 id="blog-h" class="display">${esc(home.blog.title)}</h2></div><a class="more" href="/blog">Read all guides</a></div>
  <div class="strip" data-strip id="guides-strip">${posts.slice(0, 3).map((p, i) => `<a class="strip__item" href="/blog/${p.slug}">${pic(p.meta.img, { cls: 'ph strip__ph', sizes: '(max-width: 800px) 80vw, 33vw' })}<span class="strip__meta"><time datetime="${p.meta.date}">${fmtDate(p.meta.date)}</time></span><h3>${esc(p.meta.title)}</h3><p>${esc(p.meta.description)}</p></a>`).join('')}</div>
 </div>
</section>
${finalCta()}`;
  page({ rel: 'index.html', title: home.title, description: site.description, body, current: '/', over: true });
}
const finalCta = () => `<section class="sec final" aria-labelledby="final-h"><div class="wrap"><div><h2 id="final-h">${esc(home.final.title)}</h2><p>${esc(home.final.text)}</p></div><a class="btn btn--gold btn--arrow" href="/contact" data-magnetic>${esc(home.final.label)}</a></div></section>`;
const postCard = (p) => `<a class="card reveal" href="/blog/${p.slug}">${pic(p.meta.img, { sizes: '(max-width: 800px) 100vw, 33vw' })}<div class="body"><time datetime="${p.meta.date}">${fmtDate(p.meta.date)}</time><h3>${esc(p.meta.title)}</h3><p>${esc(p.meta.description)}</p></div></a>`;

function regionList(cls = '') {
  return `<ul class="regions${cls ? ' ' + cls : ''}">${areasData.regions.map((r) => `<li id="${r.id}"><h3>${esc(r.name)}</h3><p>${esc(r.intro)}</p><div class="links">${areasData.areas.filter((a) => a.region === r.id).map((a) => `<a href="/areas/${a.slug}">${esc(a.name)}</a>`).join('')}</div></li>`).join('')}</ul>`;
}
// England outline (build/england_map.mjs, OS boundary data) with the 11 areas at their real latitude/longitude, projected
// with the outline's own projection. Each region gets a soft gold halo (a grouping, not a route) and one label.
const MAP = C('england_map.json');
const mproj = ([lat, lon]) => { const p = MAP.projection; return [(lon - p.lon0) * p.k * p.s, (p.lat1 - lat) * p.s]; };
function mapSvg() {
  const r1 = (n) => Math.round(n * 10) / 10;
  const A = areasData.areas.map((a) => ({ ...a, p: mproj(a.ll) }));
  const reg = areasData.regions.map((r) => {
    const ps = A.filter((a) => a.region === r.id).map((a) => a.p);
    const c = [ps.reduce((s, p) => s + p[0], 0) / ps.length, ps.reduce((s, p) => s + p[1], 0) / ps.length];
    const rad = Math.max(...ps.map((p) => Math.hypot(p[0] - c[0], p[1] - c[1]))) + 6;
    return { ...r, c, rad };
  });
  // label placement per region (side of the halo that keeps clear of the coast and the other labels)
  // East Suffolk sits on the coast, so its label goes inland (west) on a short leader, clear of the coastline and dots
  const SIDE = { 'west-cumbria': 'e', 'west-midlands': 'w', 'west-london': 's', 'east-suffolk': 'wl' };
  const lab = (r) => { const [x, y] = r.c, d = r.rad + 4; return { e: [x + d, y + 2.4, 'start'], w: [x - d, y + 2.4, 'end'], wl: [x - d - 12, y + 2.4, 'end', `M${r1(x - r.rad + 1)} ${r1(y)}H${r1(x - d - 10)}`], s: [x, y + d + 6, 'middle'], n: [x - 4, y - d - 1, 'middle'] }[SIDE[r.id] || 'e']; };
  const halos = reg.map((r) => `<circle class="halo" cx="${r1(r.c[0])}" cy="${r1(r.c[1])}" r="${r1(r.rad)}" fill="url(#halo-g)" data-halo/>`).join('');
  const pts = A.map((a) => { const [x, y] = a.p.map(r1); return `<a class="pt" href="/areas/${a.slug}" aria-label="${esc(a.name)}" data-pt data-name="${esc(a.name)}" data-region="${a.region}"><circle class="pt__pulse" cx="${x}" cy="${y}" r="1.4"/><circle class="pt__dot" cx="${x}" cy="${y}" r="1.4"/><circle class="pt__hit" cx="${x}" cy="${y}" r="4"/></a>`; }).join('');
  const labels = reg.map((r) => { const [x, y, an, lead] = lab(r); return `${lead ? `<path class="rlead" d="${lead}"/>` : ''}<text class="rlabel" x="${r1(x)}" y="${r1(y)}" text-anchor="${an}" data-region="${r.id}">${esc(r.name)}</text>`; }).join('');
  const [, , W, H] = MAP.viewBox;
  return `<figure class="map reveal" data-map><svg viewBox="0 0 ${W} ${H}" role="group" aria-label="Map of England showing our 11 areas in four regions: West Cumbria, the West Midlands, East Suffolk and west London"><defs><radialGradient id="halo-g"><stop offset="0" class="halo__in"/><stop offset="1" class="halo__out"/></radialGradient></defs><path class="land land--rest" d="${MAP.rest}"/><path class="land" d="${MAP.england}" data-england/><path class="coast" d="${MAP.outline}"/>${halos}${pts}${labels}</svg><a class="map__tip" href="#" data-map-tip hidden></a><figcaption class="cap">Positions approximate. Hover or tap a point to see the area.</figcaption></figure>`;
}

function innerHero(crumbs, h1, lede, img = '') {
  const txt = `${crumbs ? `<p class="crumbs">${crumbs}</p>` : ''}<h1>${esc(h1)}</h1>${lede ? `<p class="lede">${esc(lede)}</p>` : ''}`;
  // with a photo: text left, a graded editorial crop right; the two columns share top and bottom edges
  if (img) return `<section class="phero phero--img"><div class="wrap phero__grid"><div class="phero__txt">${txt}</div>${pic(img, { cls: 'ph phero__ph', sizes: '(max-width: 800px) 100vw, 42vw', eager: true })}</div></section>`;
  return `<section class="phero"><div class="wrap">${txt}</div></section>`;
}

// ---------- About (content/about.json; wording, photos, audiences and markets are data, the ten-section order is the client's spec)
const aboutFail = (msg) => { console.error(`BUILD FAILED: content/about.json or testimonials.json: ${msg}`); process.exit(1); };
const paras = (list) => list.map((t) => `<p>${esc(t)}</p>`).join('');
const slugOf = (t) => t.toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
const kick = (t) => `<p class="kick">${esc(t)}</p>`;
const aboutPic = (img, o) => { if (!hasGen(img)) aboutFail(`photo "${img}" is not in assets/img/gen`); return pic(img, o); };

// a supplied photo of a real person (file under assets/img/, e.g. "founder/axel.webp"), shown whole, never cropped by the page
function personPhoto(f, cls, alt) {
  const file = join(ROOT, 'assets', 'img', f.photo);
  if (!existsSync(file)) aboutFail(`photo ${f.photo} not found in assets/img`);
  const [w, h] = (/\.webp$/i.test(file) && webpSize(file)) || [800, 1000];
  return `<figure class="${cls}"><img src="/assets/img/${esc(f.photo)}" width="${w}" height="${h}" alt="${esc(f.photo_alt || alt)}" loading="lazy" decoding="async"></figure>`;
}

const TESTIMONIAL_TYPES = { personal: 'Personal and professional recommendations', customer: 'Customer testimonials', partner: 'Business partner testimonials' };
// hidden until a genuine, approved entry exists; browsing works by touch and keyboard without JavaScript, main.js adds arrows and dots
function testimonialSection(t) {
  for (const x of testimonials) {
    for (const k of ['quote', 'name', 'relationship', 'consent_date', 'source']) if (!x[k]) aboutFail(`testimonial "${x.name || '?'}" has no ${k}`);
    if (!TESTIMONIAL_TYPES[x.type]) aboutFail(`testimonial "${x.name}": type must be one of ${Object.keys(TESTIMONIAL_TYPES).join(', ')}`);
  }
  if (!testimonials.length) return '';
  return `<section class="sec" id="testimonials" aria-labelledby="t-h"><div class="wrap">
 <div class="head"><div>${kick(t.label)}<h2 id="t-h">${esc(t.heading)}</h2></div><p>${esc(t.intro)}</p></div>
 <div class="tst" data-carousel><div class="tst__track" id="tst-track" tabindex="0" role="group" aria-label="${esc(t.label)}">${testimonials.map((x) => `<figure class="tst__item${x.photo ? '' : ' tst__item--text'}">${x.photo ? personPhoto(x, 'tst__ph', x.name) : ''}<div><p class="tst__type">${TESTIMONIAL_TYPES[x.type]}</p><blockquote><p>${esc(x.quote)}</p></blockquote><figcaption><strong>${esc(x.name)}</strong><span>${esc(x.relationship)}</span></figcaption></div></figure>`).join('')}</div></div>
</div></section>`;
}

// target markets as real county boundaries (build/england_counties.mjs). The list is the keyboard and screen-reader route; the map mirrors it.
function marketsSection(m) {
  const list = m.items.map((x) => { const c = COUNTIES.counties[x.county]; if (!c) aboutFail(`market "${x.county}" is not a county name in content/england_counties.json`); return { ...x, ...c, id: slugOf(x.county), live: x.href && linkable(x.href) }; });
  const [, , W, H] = MAP.viewBox;
  return `<section class="sec sec--alt" id="where-we-work" aria-labelledby="m-h"><div class="wrap mk" data-markets>
 <div class="mk__txt">${kick(m.label)}<h2 id="m-h">${esc(m.heading)}</h2>${paras(m.text)}
  <h3>${esc(m.list_heading)}</h3>
  <ul class="mk__list">${list.map((x) => `<li>${x.live ? `<a href="${esc(x.href)}" data-market="${x.id}">${esc(x.county)}</a>` : `<button type="button" data-market="${x.id}" aria-pressed="false">${esc(x.county)}</button>`}</li>`).join('')}</ul>
  <p>${esc(m.closing)}</p></div>
 <figure class="mk__map"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Map of England with ${esc(list.map((x) => x.county).join(', '))} highlighted"><path class="mk__land" d="${COUNTIES.england}"/>${list.map((x) => `<path class="mk__c" d="${x.d}" data-county="${x.id}" data-name="${esc(x.county)}" data-cx="${(x.c[0] / W * 100).toFixed(1)}"/>`).join('')}</svg><span class="mk__tip" data-market-tip hidden></span></figure>
</div></section>`;
}

function aboutPage() {
  const a = about, half = '(max-width: 800px) 100vw, 45vw';
  const card = (x) => {
    const live = x.href && linkable(x.href), tag = live ? 'a' : 'div';
    return `<li><${tag} class="who__card"${live ? ` href="${esc(x.href)}"` : ''}>${aboutPic(x.img, { cls: 'ph who__ph', sizes: '(max-width: 800px) 100vw, 33vw' })}<div class="who__txt"><h3>${esc(x.title)}</h3><p>${esc(x.text)}</p>${live ? `<span class="who__go">${esc(x.link)}</span>` : ''}</div></${tag}></li>`;
  };
  const f = a.founder;
  const body = `<section class="phero phero--img phero--about" id="about"><div class="wrap phero__grid"><div class="phero__txt">${kick(a.hero.label)}<h1>${esc(a.hero.heading)}</h1><div class="phero__body">${paras(a.hero.text)}</div></div>${aboutPic(a.hero.img, { cls: 'ph phero__ph', sizes: '(max-width: 800px) 100vw, 42vw', eager: true })}</div></section>
<section class="sec" id="our-story"><div class="wrap split split--flip">
 <div>${kick(a.story.label)}<h2>${esc(a.story.heading)}</h2>${paras(a.story.text)}</div>
 ${aboutPic(a.story.img, { sizes: half })}
</div></section>
<section class="sec sec--alt" id="our-mission"><div class="wrap">
 <div class="mission"><div>${kick(a.mission.label)}<h2>${esc(a.mission.heading)}</h2></div><div>${paras(a.mission.text)}</div></div>
 ${aboutPic(a.mission.img, { cls: 'ph mission__ph', sizes: '(max-width: 1200px) 100vw, 1200px' })}
</div></section>
<section class="sec" id="who-we-help"><div class="wrap">
 <div class="head"><div>${kick(a.audiences.label)}<h2>${esc(a.audiences.heading)}</h2></div><p>${esc(a.audiences.intro)}</p></div>
 <ul class="who">${a.audiences.items.map(card).join('')}</ul>
</div></section>
<section class="sec sec--alt" id="our-approach"><div class="wrap">
 <div class="head"><div>${kick(a.approach.label)}<h2>${esc(a.approach.heading)}</h2></div><p>${esc(a.approach.intro)}</p></div>
 <ol class="stages">${a.approach.stages.map((x) => `<li class="stage"><div class="stage__txt"><h3>${esc(x.title)}</h3><p>${esc(x.text)}</p></div>${aboutPic(x.img, { cls: 'ph stage__ph', sizes: half })}</li>`).join('')}</ol>
 <div class="stages__end"><h3>${esc(a.approach.closing_heading)}</h3><p>${esc(a.approach.closing_text)}</p></div>
</div></section>
<section class="sec" id="our-values"><div class="wrap">
 <div class="head"><div>${kick(a.values.label)}<h2>${esc(a.values.heading)}</h2></div><p>${esc(a.values.intro)}</p></div>
 <dl class="vals">${a.values.items.map((v) => `<div><dt>${esc(v.title)}</dt><dd>${esc(v.text)}</dd></div>`).join('')}</dl>
</div></section>
<section class="sec sec--alt" id="company-leadership"><div class="wrap lead${f.photo ? ' lead--photo' : ''}">
 ${f.photo ? personPhoto(f, 'founder-photo', `${f.name}, ${f.role} of ${site.name}`) : ''}
 <div class="lead__head">${kick(f.label)}<h2>${esc(f.heading)}</h2><p class="lead__name"><strong>${esc(f.name)}</strong><span>${esc(f.role)}</span></p></div>
 <div class="lead__txt">${paras(f.text)}</div>
</div></section>
${testimonialSection(a.testimonials)}
${marketsSection(a.markets).replace('sec sec--alt', testimonials.length ? 'sec sec--alt' : 'sec')}
<section class="sec final final--about" id="get-in-touch" aria-labelledby="final-h"><div class="wrap"><div>${kick(a.contact.label)}<h2 id="final-h">${esc(a.contact.heading)}</h2>${paras(a.contact.text)}</div><div class="final__act"><a class="btn btn--gold btn--arrow" href="${esc(a.contact.href)}" data-magnetic>${esc(a.contact.button)}</a><p>${esc(a.contact.note)}</p></div></div></section>`;
  page({ rel: 'about.html', title: a.title, description: a.description, body, current: '/about' });
}

function sellPage() {
  const s = pages.sell;
  const body = `${innerHero('', s.headline, s.intro)}
<section class="sec"><div class="wrap split">
 <div>
  <p class="note role">${esc(s.role)}</p>
  <p class="note note--plain">${esc(s.advice)}</p>
  <p class="fees">${esc(s.fees)}</p>
  <hr class="rule"><h2>What happens when you get in touch</h2>
  <p>Three steps, at your pace.</p>
  <ol class="steps steps--stack">${s.steps.map((x) => `<li class="reveal"><h3>${esc(x.title)}</h3><p>${esc(x.text)}</p></li>`).join('')}</ol>
  <h2>Situations we can talk through</h2>
  <ul class="ticks">${s.situations.map((x) => `<li>${x.includes('free-help') ? `${esc(x.split(' (')[0])}: <a href="/facing-repossession">see free help first</a>` : esc(x)}</li>`).join('')}</ul>
  <p><a href="/blog/questions-to-ask-quick-sale-buyer">Read: questions to ask any quick-sale buyer</a></p>
 </div>
 <div>${form({ category: 'selling', title: 'Tell us about your property', guide: leads.find((l) => l.slug === 'sell-a-home').guide })}</div>
</div></section>`;
  page({ rel: 'sell-your-home.html', title: s.title, description: s.description, body, current: '/sell-your-home', barHref: '#enquire' });
}

function contactPage() {
  const c = pages.contact;
  const body = `${innerHero('', c.headline, c.intro)}
<section class="sec"><div class="wrap split">
 <div>${form({ select: true, title: 'Send an enquiry' })}</div>
 <div>
  ${site.contact_email ? `<h2>Other ways to reach us</h2>
  <p>Email: <a href="mailto:${esc(site.contact_email)}">${esc(site.contact_email)}</a></p>` : '<h2>Prefer a call?</h2>'}
  <p>Leave your details and we’ll call you back.</p>
  <h2 class="gap-top">Facing repossession?</h2>
  <p>Please speak to a free, independent adviser first. <a href="/facing-repossession">See where to get free help</a>.</p>
 </div>
</div></section>`;
  page({ rel: 'contact.html', title: c.title, description: c.description, body, current: '/contact', bar: false });
}

const MI_ROWS = [['Price', (l) => l.part_a.price], ['Council tax band', (l) => l.part_a.council_tax_band], ['Tenure', (l) => l.part_a.tenure],
  ['Lease remaining', (l) => l.part_a.lease_years_remaining], ['Ground rent', (l) => l.part_a.ground_rent], ['Service charge', (l) => l.part_a.service_charge], ['Deposit', (l) => l.part_a.deposit],
  ['Property type', (l) => l.part_b?.property_type], ['Construction', (l) => l.part_b?.construction], ['Rooms', (l) => l.part_b?.rooms], ['Electricity', (l) => l.part_b?.electricity], ['Water', (l) => l.part_b?.water], ['Sewerage', (l) => l.part_b?.sewerage], ['Heating', (l) => l.part_b?.heating], ['Broadband', (l) => l.part_b?.broadband], ['Mobile coverage', (l) => l.part_b?.mobile_coverage], ['Parking', (l) => l.part_b?.parking],
  ['Building safety', (l) => l.part_c?.building_safety], ['Restrictions', (l) => l.part_c?.restrictions], ['Rights and easements', (l) => l.part_c?.rights_and_easements], ['Flood risk', (l) => l.part_c?.flood_risk], ['Coastal erosion', (l) => l.part_c?.coastal_erosion], ['Planning permission', (l) => l.part_c?.planning_permission], ['Accessibility', (l) => l.part_c?.accessibility], ['Coalfield or mining', (l) => l.part_c?.coalfield_or_mining], ['EPC rating', (l) => l.epc_rating]];
const miTable = (l, rows = MI_ROWS) => `<table class="mi"><tbody>${rows.map(([k, f]) => [k, f(l)]).filter(([, v]) => v).map(([k, v]) => `<tr><th scope="row">${k}</th><td>${esc(v)}</td></tr>`).join('')}</tbody></table>`;
function homesPage() {
  const h = pages.homes;
  const grid = listings.length ? `<div class="listings">${listings.map((l) => `<a class="card" href="/homes-for-sale/${l.slug}"><div class="ph"><img src="${esc(l.photos[0].src)}" alt="${esc(l.photos[0].alt)}" loading="lazy"></div><div class="body"><h3>${esc(l.title)}</h3><p>${esc(areasData.areas.find((a) => a.slug === l.area)?.name || '')}</p>${miTable(l, MI_ROWS.slice(0, 3))}</div></a>`).join('')}</div>` : '';
  const body = `${innerHero('', h.headline, '')}
<section class="sec"><div class="wrap">
 ${grid || `<div class="empty"><h2>${esc(h.empty_title)}</h2><p class="lede">${esc(h.empty_text)}</p><p><a class="btn btn--gold" href="#enquire">Register what you are looking for</a></p></div>`}
</div></section>
<section class="sec sec--alt"><div class="wrap split">
 <div><hr class="rule"><h2>What every listing will show</h2><p>Each home we list will carry its material information, following National Trading Standards guidance, so you can judge it before you view.</p>
 <ul class="ticks"><li>Price, council tax band and tenure</li><li>For leaseholds: lease length, ground rent and service charge</li><li>Property type, construction, rooms, utilities, broadband, mobile coverage and parking</li><li>Known building safety issues, restrictions, rights of way, flood risk and planning</li><li>Energy rating</li><li>Real photos of the home itself</li></ul></div>
 <div>${form({ category: 'buying', title: 'Tell us what you are looking for', intro: 'Area, type of home and budget are a good start.' })}</div>
</div></section>`;
  page({ rel: 'homes-for-sale.html', title: h.title, description: h.description, body, current: '/homes-for-sale', barHref: '#enquire' });
  for (const l of listings) {
    const lb = `${innerHero(`<a href="/homes-for-sale">Homes for sale</a>`, l.title, l.summary || '')}<section class="sec"><div class="wrap split"><div>${l.photos.map((p) => `<img src="${esc(p.src)}" alt="${esc(p.alt)}" loading="lazy">`).join('')}<h2>Material information</h2>${miTable(l)}</div><div>${form({ category: 'buying', title: 'Ask about this home' })}</div></div></section>`;
    page({ rel: `homes-for-sale/${l.slug}.html`, title: `${l.title} | ${site.name}`, description: l.summary || l.title, body: lb, current: '/homes-for-sale' });
  }
}

function areasPages() {
  const a = pages.areas;
  const body = `${innerHero('', a.headline, a.intro, 'west-midlands')}
<section class="sec"><div class="wrap">
 ${areasData.regions.map((r) => `<div class="region-block" id="${r.id}"><hr class="rule"><h2>${esc(r.name)}</h2><p class="lede">${esc(r.intro)}</p><div class="cards cards--text cards--n${Math.min(3, areasData.areas.filter((x) => x.region === r.id).length)}">${areasData.areas.filter((x) => x.region === r.id).map((x) => `<a class="card reveal" href="/areas/${x.slug}"><div class="body"><h3>${esc(x.name)}</h3><p>${esc(x.summary)}</p></div></a>`).join('')}</div></div>`).join('')}
</div></section>
${finalCta()}`;
  page({ rel: 'areas.html', title: a.title, description: a.description, body, current: '/areas' });
  for (const x of areasData.areas) {
    const r = areasData.regions.find((q) => q.id === x.region);
    const sib = areasData.areas.filter((q) => q.region === x.region && q.slug !== x.slug);
    const ld = { '@context': 'https://schema.org', '@type': 'Service', name: `Property services in ${x.name}`, provider: { '@type': 'Organization', name: site.name, url: site.url }, areaServed: { '@type': 'Place', name: x.name, containedInPlace: { '@type': 'Place', name: r.name } }, serviceType: 'Residential property: buying, selling, rentals, wholesaling and investing' };
    const body2 = `${innerHero(`<a href="/areas">Areas</a> / ${esc(r.name)}`, `Property help ${x.prep || 'in'} ${x.name}`, x.summary)}
<section class="sec"><div class="wrap split">
 <div>
  <hr class="rule"><h2>About the area</h2>
  <ul class="ticks">${x.notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul>
  <p>Useful official links: ${x.links.map((l) => `<a href="${l.href}" rel="external noopener">${esc(l.label)}</a>`).join(', ')}.</p>
  <h2>How we can help ${x.prep || 'in'} ${esc(x.name)}</h2>
  <ul class="ticks">${services.filter((s) => linkable(s.href)).map((s) => `<li><a href="${s.href}">${esc(s.title)}</a></li>`).join('')}</ul>
  ${sib.length ? `<p>Nearby: ${sib.map((q) => `<a href="/areas/${q.slug}">${esc(q.name)}</a>`).join(', ')}.</p>` : ''}
 </div>
 <div>${pic(x.img || r.img, { sizes: '(max-width: 800px) 100vw, 45vw', alt: `Illustrative photo: ${x.img ? x.name : r.name}` })}<br>${form({ select: true, title: `Enquire about ${x.name}`, intro: '' })}</div>
</div></section>`;
    page({ rel: `areas/${x.slug}.html`, title: `Property services in ${x.name} | ${site.name}`, description: firstFit(`${site.name} in ${x.name}: buying, selling, rentals and more. ${x.summary}`, `${x.summary} Buying, selling and more with AFV.`, x.summary), body: body2, current: '/areas', jsonld: [ld], barHref: '#enquire' });
  }
}

function blogPages() {
  const b = pages.blog;
  page({ rel: 'blog.html', title: b.title, description: b.description, current: '/blog', body: `${innerHero('', b.headline, b.intro)}<section class="sec"><div class="wrap"><div class="cards cards--post">${posts.map(postCard).join('')}</div></div></section>` });
  for (const p of posts) {
    const ld = { '@context': 'https://schema.org', '@type': 'Article', headline: p.meta.title, datePublished: p.meta.date, author: { '@type': 'Organization', name: site.name }, publisher: { '@type': 'Organization', name: site.name } };
    page({ rel: `blog/${p.slug}.html`, title: `${p.meta.seo_title || p.meta.title} | ${site.name}`, description: p.meta.description, current: '/blog', jsonld: [ld],
      body: `${innerHero(`<a href="/blog">Guides</a>`, p.meta.title, '')}<section class="sec"><div class="wrap"><p class="crumbs"><time datetime="${p.meta.date}">${fmtDate(p.meta.date)}</time></p><article class="prose">${p.html}</article></div></section>${finalCta()}` });
  }
}

function legalPages() {
  for (const [k, v] of Object.entries(legal)) page({ rel: `${k}.html`, title: `${v.meta.title} | ${site.name}`, description: v.meta.description, body: `${innerHero('', v.meta.title, '')}<section class="sec sec--legal"><div class="wrap"><article class="prose">${v.html}<p class="crumbs">Last updated ${fmtDate(BUILD)}</p></article></div></section>` });
}

const HELP = [
  ['MoneyHelper', 'https://www.moneyhelper.org.uk/', 'Free, government-backed money guidance'],
  ['Shelter', 'https://england.shelter.org.uk/housing_advice/repossession', 'Housing advice on repossession'],
  ['Citizens Advice', 'https://www.citizensadvice.org.uk/debt-and-money/mortgage-problems/how-to-deal-with-mortgage-debts/', 'Help with mortgage debts'],
  ['StepChange', 'https://www.stepchange.org/debt-info/debt-collection/house-repossession.aspx', 'Free debt advice charity'],
  ['National Debtline', 'https://nationaldebtline.org/', 'Free, independent debt advice'],
  ['Court-day legal help', 'https://www.gov.uk/guidance/legal-aid-for-possession-proceedings', 'Housing Loss Prevention Advice Service (GOV.UK)']
];
function leadPages() {
  for (const l of leads) {
    // frame: the page's photoreal still (16:9, cover). Hook: if content/lead_pages.json gives the page video_webm and/or
    // video_mp4 (+ optional video_poster), an autoplay-muted-loop-playsinline <video> (no controls) sits over the still;
    // under prefers-reduced-motion the video is hidden (CSS) and paused (main.js), so the still/poster shows instead.
    const stillName = l.video_poster && hasGen(l.video_poster) ? l.video_poster : l.img;
    const posterImg = pic(stillName, { cls: 'ph', sizes: '(max-width: 800px) 100vw, 55vw' });
    const help = l.helpbox ? `<aside class="helpbox" aria-labelledby="help-${l.slug}"><h2 id="help-${l.slug}">Free, independent help first</h2><p>These organisations give free, confidential advice. Never pay for debt advice.</p><ul>${HELP.map(([n, u, d]) => `<li><a href="${u}" rel="external noopener">${n}<span>${d}</span></a></li>`).join('')}</ul><p>You may also be able to get temporary protection from creditors through the <a href="https://www.gov.uk/government/publications/debt-respite-scheme-breathing-space-guidance" rel="external noopener">Breathing Space scheme</a>, through a debt adviser.</p>${l.guide ? `<p><a class="dl" href="/assets/guides/${l.guide.file}" download>${esc(l.guide.label)}</a></p>` : ''}<p><strong>AFV is not a debt adviser or a mortgage adviser.</strong></p></aside>` : '';
    const vsrc = [['video_webm', 'video/webm'], ['video_mp4', 'video/mp4']].filter(([k]) => l[k]);
    for (const [k] of vsrc) if (/^\/assets\//.test(l[k]) && !existsSync(join(ROOT, l[k].slice(1)))) { console.error(`BUILD FAILED: lead page ${l.slug} ${k} ${l[k]} not found`); process.exit(1); }
    const posterAttr = l.video_poster ? (hasGen(l.video_poster) ? `/assets/img/gen/${l.video_poster}.webp` : l.video_poster) : '';
    const video = vsrc.length
      ? `<figure class="vid"><div class="video">${posterImg}<video class="video__loop" autoplay muted loop playsinline preload="metadata" aria-hidden="true" tabindex="-1" data-loop${posterAttr ? ` poster="${esc(posterAttr)}"` : ''}>${vsrc.map(([k, t]) => `<source src="${esc(l[k])}" type="${t}">`).join('')}</video></div></figure>`
      : `<figure class="vid"><div class="video video--still">${posterImg}</div></figure>`;
    // help-box pages: the h1 comes first in DOM and visual order, then the free-help box, then the form
    const titleBlock = `<h1>${esc(l.headline)}</h1>\n   <p class="lede">${esc(l.intro)}</p>`;
    const body = `<section class="lp"><div class="wrap">
 ${help ? `<div class="lp-top">${titleBlock}</div>\n ${help}` : ''}
 <div class="split">
  <div>
   ${help ? '' : titleBlock}
   <p class="note role">${esc(l.role)}</p>
   ${l.advice ? `<p class="note note--plain">${esc(l.advice)}</p>` : ''}
   ${l.fees ? `<p class="fees">${esc(l.fees)}</p>` : ''}
   ${video}
   <h2>On the call, we can cover</h2>
   <ul class="ticks">${l.points.map((p) => `<li>${esc(p)}</li>`).join('')}</ul>
   <p>We work in East Suffolk, west London, the West Midlands and west Cumbria. <a href="/areas">See our areas</a>.</p>
  </div>
  <div class="lp-aside">${form({ category: l.category, followup: !l.helpbox, guide: l.helpbox ? null : (l.guide || null), title: site.cta.label, intro: l.guide && !l.helpbox ? 'Send your details and the free guide link appears straight away.' : '' })}${l.side_img && l.side_img !== l.img ? `\n   ${pic(l.side_img, { cls: 'ph lp-side', sizes: '(max-width: 800px) 0px, 40vw' })}` : ''}</div>
 </div>
</div></section>`;
    const held = HELD.has('/' + l.slug); // built and reachable for the client, but not indexed, not in the sitemap, not linked
    page({ rel: `${l.slug}.html`, title: l.title, description: l.description || l.intro, body, lp: true, calm: !!l.helpbox, barHref: '#enquire', barLabel: 'Request a callback', noindex: held, inSitemap: !held });
  }
}

function notFound() {
  page({ rel: '404.html', title: `Page not found | ${site.name}`, description: 'This page could not be found.', noindex: true, body: `<section class="sec nf"><div class="wrap"><h1>We could not find that page.</h1><p class="lede">It may have moved. Try the home page, or tell us what you were looking for.</p><p><a class="btn" href="/">Home page</a> &nbsp; <a class="btn btn--ghost" href="/contact">Contact us</a></p></div></section>` });
}

// ---------- content-hash cache busting
// Every /assets/<file> URL the build emits gets ?v=<first 10 hex of sha256(file contents)>, so a changed file gets a new URL
// and _headers can serve /assets/* as immutable. Order matters: fonts -> site.css,
// then every HTML page and the manifest. A file that is not in public/assets is left untouched.
const ASSET_URL = /\/assets\/([A-Za-z0-9_\-\/.]+?\.[A-Za-z0-9]+)(\?v=[A-Za-z0-9\-]*)?(?=["'()\s,&]|$)/g;
const hashOf = (rel) => createHash('sha256').update(readFileSync(join(OUT, 'assets', rel))).digest('hex').slice(0, 10);
const stampText = (text) => text.replace(ASSET_URL, (m, rel) => existsSync(join(OUT, 'assets', rel)) && statSync(join(OUT, 'assets', rel)).isFile() ? `/assets/${rel}?v=${hashOf(rel)}` : m);
const stampFile = (abs) => { const t = readFileSync(abs, 'utf8'); const n = stampText(t); if (n !== t) writeFileSync(abs, n); };
function hashAssets() {
  const mainJs = join(OUT, 'assets', 'js', 'main.js');
  stampFile(mainJs);
  stampFile(join(OUT, 'assets', 'css', 'site.css'));
  const walk = (d) => readdirSync(d).flatMap((f) => { const p = join(d, f); return statSync(p).isDirectory() ? walk(p) : [p]; });
  for (const f of walk(OUT)) if (/\.(html|webmanifest)$/.test(f) && !f.includes(`${join(OUT, 'admin')}`)) stampFile(f);
  // gate: no un-hashed or date-stamped asset URL left in any page
  const left = [];
  for (const f of walk(OUT)) if (f.endsWith('.html') && !f.startsWith(join(OUT, 'admin'))) for (const m of readFileSync(f, 'utf8').matchAll(ASSET_URL)) if (!/^\?v=[0-9a-f]{10}$/.test(m[2] || '')) left.push(`${f.slice(OUT.length)}: ${m[0]}`);
  if (left.length) { console.error(`BUILD FAILED: ${left.length} asset URL(s) without a content hash:\n  ${left.slice(0, 20).join('\n  ')}`); process.exit(1); }
}

// ---------- build gates
// files withdrawn from the site: the build fails if one is in public/ or has no 301 in build/static/_redirects
const WITHDRAWN = ['/assets/guides/property-wholesaling-guide.pdf', '/assets/guides/wholesaling-guide.pdf'];
// B: no visible placeholders in anything public. Fails the build on "[Capitalised words]" or "to be confirmed".
function assertPublic() {
  const PH = /\[[A-Z][^\]\n]{3,}\]/, TBC = /to be confirmed/i, bad = [];
  const walk = (d) => readdirSync(d).flatMap((f) => { const p = join(d, f); return statSync(p).isDirectory() ? walk(p) : [p]; });
  for (const f of walk(OUT)) {
    let text = null;
    if (f.endsWith('.html')) text = readFileSync(f, 'utf8').replace(/<script type="application\/ld\+json">[\s\S]*?<\/script>/g, '');
    else if (f.endsWith('.pdf')) {
      const r = spawnSync('pdftotext', ['-q', f, '-'], { encoding: 'utf8' });
      if (r.error || r.status !== 0) { bad.push(`${f}: pdftotext unavailable or failed (install poppler-utils); cannot verify PDF text`); continue; }
      text = r.stdout;
    }
    if (text === null) continue;
    const m = PH.exec(text) || TBC.exec(text);
    if (m) bad.push(`${f.slice(OUT.length)}: "${m[0]}"`);
  }
  // SEO bounds + held regulated pages: no public page may link to a held page (or to a _redirects alias of one)
  const redirects = readFileSync(join(OUT, '_redirects'), 'utf8').split('\n').map((l) => l.trim().split(/\s+/)).filter((r) => r.length >= 2 && !r[0].startsWith('#'));
  const heldTargets = [...HELD, ...redirects.filter(([from, to]) => HELD.has(to) && !from.startsWith('/assets/')).map(([from]) => from)];
  const reEsc = (x) => x.replace(/[.*+?^$()|[\]\\/{}]/g, '\\$&');
  const heldRe = heldTargets.length ? new RegExp(`<a\\b[^>]*\\bhref="(?:${reEsc(site.url)})?(${heldTargets.map(reEsc).join('|')})(?:[?#][^"]*)?"`) : null;
  const unesc = (s) => s.replace(/&quot;/g, '"').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
  for (const f of walk(OUT)) {
    if (!f.endsWith('.html') || f.startsWith(join(OUT, 'admin'))) continue;
    const h = readFileSync(f, 'utf8'), rel = f.slice(OUT.length);
    const t = unesc((h.match(/<title>([\s\S]*?)<\/title>/) || [])[1] || ''), d = unesc((h.match(/<meta name="description" content="([^"]*)">/) || [])[1] || '');
    if (!t || t.length > TITLE_MAX) bad.push(`${rel}: <title> is ${t.length} characters (1-${TITLE_MAX}): "${t}"`);
    if (!d || d.length > DESC_MAX) bad.push(`${rel}: meta description is ${d.length} characters (1-${DESC_MAX}): "${d.slice(0, 80)}..."`);
    const m = heldRe && heldRe.exec(h);
    if (m) bad.push(`${rel}: links to held regulated page ${m[1]} (no registration numbers in content/site.json): ${m[0]}`);
  }
  // every internal link must reach a page that exists (and an id that exists on it)
  const pageOf = (u) => [u === '/' ? '/index.html' : `${u}.html`, u, `${u}/index.html`].map((x) => join(OUT, x)).find((x) => existsSync(x) && statSync(x).isFile());
  for (const f of walk(OUT)) {
    if (!f.endsWith('.html') || f.startsWith(join(OUT, 'admin'))) continue;
    for (const [, u, , id] of readFileSync(f, 'utf8').matchAll(/<a\b[^>]*\bhref="(\/[^"?#]*)(\?[^"#]*)?(?:#([^"]*))?"/g)) {
      const to = pageOf(u);
      if (!to && !redirects.some(([from]) => from === u)) bad.push(`${f.slice(OUT.length)}: links to ${u}, which does not exist`);
      else if (to && id && !readFileSync(to, 'utf8').includes(`id="${id}"`)) bad.push(`${f.slice(OUT.length)}: links to ${u}#${id}, but that page has no such section`);
    }
  }
  // every category the site offers or links to must be accepted by the enquiry API
  const api = (readFileSync(join(ROOT, 'lib', 'common.js'), 'utf8').match(/CATEGORIES = \[([^\]]*)\]/) || [])[1] || '';
  for (const c of site.categories) if (!api.includes(`'${c.value}'`)) bad.push(`category ${c.value} is in content/site.json but lib/common.js rejects it`);
  for (const x of about.audiences.items) { const c = (/category=([a-z-]+)/.exec(x.href || '') || [])[1]; if (c && !site.categories.some((k) => k.value === c)) bad.push(`about.json card "${x.title}": unknown enquiry category ${c}`); }
  // the approved About wording names the company "… Ltd": the site may not go public under a company name that is not registered yet
  if (LAUNCH && !site.legal_name) bad.push('site.json launch is true but legal_name is empty: confirm the registered company name first');
  if (sitemap.some((u) => HELD.has(u))) bad.push('sitemap.xml lists a held regulated page');
  // withdrawn files must be gone from public/ and 301 away (the old edge-cached copy expires with the old cache; re-check after deploy)
  for (const w of WITHDRAWN) {
    if (existsSync(join(OUT, w.slice(1)))) bad.push(`${w}: withdrawn file is still in public/`);
    if (!redirects.some(([from, to, code]) => from === w && code === '301')) bad.push(`${w}: withdrawn file has no 301 in build/static/_redirects`);
  }
  // the consent version stored by the API must match the wording shown on the form
  const common = readFileSync(join(ROOT, 'lib', 'common.js'), 'utf8');
  if (!common.includes(`FOLLOWUP_CONSENT_VERSION = '${site.followup_consent_version}'`)) bad.push('lib/common.js FOLLOWUP_CONSENT_VERSION differs from content/site.json followup_consent_version');
  if (bad.length) { console.error(`BUILD FAILED: ${bad.length} placeholder or gate issue(s):\n  ${bad.join('\n  ')}`); process.exit(1); }
}

// ---------- run
if (existsSync(OUT)) rmSync(OUT, { recursive: true });
mkdirSync(OUT, { recursive: true });
cpSync(join(ROOT, 'assets'), join(OUT, 'assets'), { recursive: true, filter: (s) => !(/\/gen\//.test(s) && /\.(png|jpe?g|json|txt|md)$/i.test(s)) });
cpSync(join(ROOT, 'favicon.ico'), join(OUT, 'favicon.ico'));
cpSync(join(ROOT, 'build', 'static'), OUT, { recursive: true });
cpSync(join(ROOT, 'admin'), join(OUT, 'admin'), { recursive: true });
homePage(); aboutPage(); sellPage(); contactPage(); homesPage(); areasPages(); blogPages(); legalPages(); leadPages(); notFound();
write('sitemap.xml', `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${sitemap.map((u) => `<url><loc>${site.url}${u}</loc><lastmod>${BUILD}</lastmod></url>`).join('\n')}\n</urlset>\n`);
write('robots.txt', LAUNCH ? `User-agent: *\nAllow: /\nDisallow: /admin/\nDisallow: /api/\nSitemap: ${site.url}/sitemap.xml\n` : `# pre-launch: content/site.json launch=false\nUser-agent: *\nDisallow: /\n`);
// _headers: pre-launch adds X-Robots-Tag to every path
{
  const hp = join(OUT, '_headers'); const hdr = readFileSync(hp, 'utf8');
  if (!/^\/\*\n/.test(hdr)) { console.error('build/static/_headers must start with the /* block'); process.exit(1); }
  if (!LAUNCH) writeFileSync(hp, hdr.replace(/^\/\*\n/, '/*\n  X-Robots-Tag: noindex, nofollow\n'));
}
write('manifest.webmanifest', JSON.stringify({ name: site.name, short_name: 'AFV', start_url: '/', display: 'browser', background_color: '#FBF8F2', theme_color: '#13275A', icons: [{ src: '/assets/img/brand/icon-192.png', sizes: '192x192', type: 'image/png' }, { src: '/assets/img/brand/icon-512.png', sizes: '512x512', type: 'image/png' }] }, null, 1));
hashAssets();
assertPublic();
console.log(`built ${sitemap.length + 1} pages into ${OUT} (launch: ${LAUNCH}, held regulated pages: ${[...HELD].join(' ') || 'none'})`);
console.log(`details: ${OUT} (gen images: ${existsSync(GEN) ? readdirSync(GEN).filter((f) => f.endsWith('.webp')).length : 0}, listings: ${listings.length}, turnstile: ${SITEKEY ? 'on' : 'off'})`);
