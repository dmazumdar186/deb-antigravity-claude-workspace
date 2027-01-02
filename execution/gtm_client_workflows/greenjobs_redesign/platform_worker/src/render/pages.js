// Server-rendered board pages: the static redesign's _shell / job / jobs templates (frozen into
// site_assets.gen.js by tools/export_site_assets.py) filled from D1 rows. Paths mirror the static tree
// (/{site}/jobs/<slug>/), so the templates' relative links (../../index.html, ../index.html?sector=)
// land on the same pages as in the static build. Every value is escaped; descriptions are sanitised.

import { ANALYTICS, BRIEF, LANDING_LOC, LANDINGS, MAPS, SHELL, TEMPLATES } from '../site_assets.gen.js';
import { bannerSlots } from './brand.js';
import {
  CONTRACT_LABEL, LOC_LABEL, SAVE_ICON, TAXONOMY, UNVERIFIED_NOTE, UNVERIFIED_SOURCE, WORKPLACE_LABEL, ago, contractRow,
  FEATURED_TAG, currencyNote, dateLong, edition, esc, isClosed, jobJsonLdPayload, jsonEmbed, jsonLd, locBadge, logoImg, noBreakDash, qs,
  roleCard, salaryLabel, salaryStats, salaryStrip, similarJobs, isUnverified, sepPair, levelOf, isTestEmployer,
} from './lib.js';

export const NAV = [['jobs/index.html', 'Jobs'], ['sectors/index.html', 'Sectors'], ['insights/index.html', 'Salary explorer'],
  ['compass/index.html', 'Career compass'], ['employers/index.html', 'Employers']];
const BCORP_ALT = 'Certified B Corporation';
const BCORP_NOTE = 'B Corp Certification is a globally recognised benchmark for businesses that meet independently verified standards of social and environmental performance, accountability and transparency.';
const MULTI_COUNT_NOTE = 'A role advertised in several {units} or sectors is counted in each, so totals can exceed the number of live roles.';
export const ROOT = '/';
// D-49 / E49: the footer's About / Testimonials / Privacy / Terms / Cookies links (ops/cms_pages.py PAGES, same order;
// the pages themselves are static, rendered by build_site.py from the live boards' text).
export const LEGAL_LINKS = [['about', 'About us'], ['testimonials', 'Testimonials'], ['privacy', 'Privacy'], ['terms', 'Terms'], ['cookies', 'Cookies']];
export const legalLinks = (home) => LEGAL_LINKS.map(([slug, label]) => `<a href="${home}${slug}/index.html">${label}</a>`).join('');
/** build_site.slugify(): lower-case, every run of other characters one hyphen (the employer profile URL). */
export const employerSlug = (name) => String(name || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'x';

/** render(): {{key}} substitution; values are already HTML; an unknown key throws (as in build_site.py). */
export function render(template, ctx) {
  return template.replace(/\{\{([a-zA-Z0-9_:]+)\}\}/g, (m, key) => {
    if (!Object.prototype.hasOwnProperty.call(ctx, key)) throw new Error(`template key {{${key}}} has no value`);
    return ctx[key];
  });
}

export const plural = (unit) => (unit.endsWith('y') && !'aeiou'.includes(unit.slice(-2, -1)) ? unit.slice(0, -1) + 'ies' : unit + 's');
const host = (url) => url.replace(/^https?:\/\/(www\.)?/, '').split('/')[0];

/**
 * analytics_ctx(): GA4 + Consent Mode v2 banner, ONLY when the request host is one of the edition's production
 * hosts (src/analytics.json production_hosts). Any other host (workers.dev staging, tests) gets the no-tracking
 * banner and no tag, meta or script, exactly as build_site.py --analytics off.
 */
export function analyticsCtx(site, host, root = ROOT) {
  const a = ANALYTICS[site];
  const h = String(host || '').toLowerCase().replace(/:\d+$/, '');
  if (!a || !h || !a.hosts.includes(h)) {
    return { analytics_head: '', analytics_script: '', cookie_attr: '', cookie_reject: '', cookie_accept: 'Accept',
      cookie_text: 'This site uses only essential storage (your theme, saved roles, and this choice). No tracking.' };
  }
  let head = `<meta name="gj-ga4" content="${esc(a.ga4)}" data-hosts="${esc(a.hosts.join(','))}">`;
  if (a.gsc_token) head = `<meta name="google-site-verification" content="${esc(a.gsc_token)}">` + head;
  return { analytics_head: head, analytics_script: `<script src="${root}js/analytics.js" defer></script>`,
    cookie_attr: ' data-cookie-ga', cookie_accept: 'Accept analytics',
    cookie_reject: '<button class="btn" type="button" data-cookie-reject>Essential only</button>',
    cookie_text: 'We use essential storage, and with your OK Google Analytics to see which pages help. Nothing analytics-related loads until you accept.' };
}

/** shell_ctx() with absolute paths: root "/" and the edition home "/{site}/". */
export function shellCtx(site, { page, title, desc, samePath = '', switchPath = '', canonical = '', nJobs = 0, today, bodyAttrs = '', indexable = false, reqHost = '', edOrigins = null, root = ROOT, liveJobs = null }) {
  const ed = edition(site);
  const data = SHELL[site];
  const home = `${root}${site}/`;
  const other = ed.other;
  const otherPath = switchPath || samePath || 'index.html';
  const cur = ' aria-current="page"';
  const nav = NAV.map(([href, label]) => `<a href="${home}${href}"${page === href.split('/')[0] ? cur : ''}>${label}</a>`).join('');
  // UX audit 1 Dec M2 (build_site.py ed_root twin, eye r3 R3-6): the switch to the OTHER edition goes to that edition's
  // own board origin (edOrigins: CANONICAL_ORIGIN_<SITE>), never this host's copy of it; same-edition links stay relative.
  const edRoot = (e) => (e !== site && edOrigins && edOrigins[e] ? `${edOrigins[e]}/` : root);
  const edsw = `<a href="${edRoot('ie')}ie/${other === 'ie' ? otherPath : samePath || 'index.html'}" data-edswitch="ie" aria-current="${site === 'ie' ? 'true' : 'false'}" hreflang="en-IE">IE</a>`
    + `<a href="${edRoot('uk')}uk/${other === 'uk' ? otherPath : samePath || 'index.html'}" data-edswitch="uk" aria-current="${site === 'uk' ? 'true' : 'false'}" hreflang="en-GB">UK</a>`;
  const net = data.network_sites.filter((s) => String(s.url || '').startsWith('http')).map((s) => `<li><a href="${esc(s.url)}" rel="noopener">${esc(s.name)}</a></li>`).join('');
  const raw = (data.contact.phones || []).filter(([, num]) => num).map(([lbl, num]) => [String(lbl), String(num)]);
  const ukNums = raw.filter(([lbl, n]) => lbl.toLowerCase().includes('outside') || n.trim().startsWith('+44')).map(([, n]) => n);
  const ieNums = raw.filter(([, n]) => !ukNums.includes(n)).map(([, n]) => n);
  let ordered = [...ukNums.slice(0, 1).map((n) => ['Calling from the UK', n]), ...ieNums.slice(0, 1).map((n) => ['Calling from Ireland', n])];
  if (site === 'ie') ordered = ordered.reverse();
  const phones = ordered.map(([lbl, num]) => `<li>${esc(lbl)}: <a href="tel:${esc(num.replace(/[^+0-9]/g, ''))}">${esc(num)}</a></li>`).join('');
  const emails = [...new Set(data.contact.emails || [])].map((e) => `<li><a href="mailto:${esc(e)}">${esc(e)}</a></li>`).join('');
  let bcorp = '';
  let hdrBcorp = '';
  let bcorpFooter = '';
  if (BRIEF.b_corp && BRIEF.bcorp_size) {
    const [w, h] = BRIEF.bcorp_size;
    bcorp = `<img class="bcorp" src="${root}assets/logos/b-corp-logo.svg" alt="${BCORP_ALT}" title="${BCORP_NOTE}" width="${w}" height="${h}" loading="lazy">`;
    hdrBcorp = `<span class="hdr__bcorp" title="${BCORP_NOTE}"><img src="${root}assets/logos/b-corp-logo.svg" alt="${BCORP_ALT}" width="${w}" height="${h}"></span>`;
    bcorpFooter = `<p class="bcorp-line bcorp-line--footer">${bcorp}<span>B Corp Certification: ${BCORP_NOTE}</span></p>`;
  }
  const social = (data.social || []).slice(0, 4).map((u) => `<a href="${esc(u)}" rel="noopener" aria-label="${esc(host(u))}"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="1.8"/></svg></a>`).join('');
  return {
    head_extra: canonical ? `<link rel="canonical" href="${esc(canonical)}">` : '',
    ...analyticsCtx(site, reqHost, root),
    // GAP O3: the live sites' verification tags ship on the static (Pages) pages, home included, which is what
    // Search Console checks; Worker-rendered job pages need none.
    site_verification: '',
    lang: ed.lang, title: esc(title), desc: esc(desc), root, home, ed: site, ED: ed.short, domain: esc(data.site), nav, menu_links: nav, edsw,
    hdr_cls: '', body_attrs: bodyAttrs, live_api: '1', api_base: '', net_sites: net, phones, emails, bcorp, hdr_bcorp: hdrBcorp, social,
    year: today.slice(0, 4), n_jobs: String(nJobs), fetched: esc(today), fetched_long: esc(dateLong(today)),
    social_wrap: social ? `<div class="ftr__social">${social}</div>` : '', demo_note: '', // a client board: no demo wording (eye r2 m1) canonical: canonical ? esc(canonical) : '',
    nav_list: NAV.map(([href, label]) => `<li><a href="${home}${href}">${label}</a></li>`).join(''), legal_links: legalLinks(home),
    scripts: '', page, country: esc(ed.name), bcorp_footer: bcorpFooter, _indexable: indexable,
    // GAP 5: the live boards' banner slots (build_site.banner_slot_parts, root "/"); hrefs decided per request from
    // the live jobs (eye r5 R5-3): employer search only while it has live roles, else the advertiser's own site
    ...withMovedNotice(bannerSlots(site, liveJobs), home),
  };
}

/** The "we have moved" notice (build_site.moved_notice_html) ahead of the top banner, or the slots unchanged while
 *  it is off (BRIEF.moved_notice empty: the default). */
export function withMovedNotice(slots, home) {
  if (!BRIEF.moved_notice) return slots;
  const note = `<div class="movednote" role="note"><div class="wrap"><p>${esc(BRIEF.moved_notice)} <a href="${home}account/index.html">Sign in</a></p></div></div>`;
  return { ...slots, banner_top: note + (slots.banner_top || '') };
}

/** The shell around `content`; the demo shell's robots noindex is lifted when the board is indexable. */
export function shellPage(ctx, content, scripts) {
  let out = render(TEMPLATES._shell, { ...ctx, content, scripts: scripts.map((s) => `<script src="${ctx.root}js/${s}.js" defer></script>`).join('') });
  if (ctx._indexable) out = out.replace('<meta name="robots" content="noindex,nofollow">', '<meta name="robots" content="index,follow">');
  return out;
}

// build_site.APPLY_FORM (eye review r2 N1/N2). The Worker serves its own /api/apply, so the action is same-origin.
const APPLY_FORM = (id, action = '/api/apply') => `<form class="job__apply-form" id="apply-form" method="post" action="${action}" enctype="multipart/form-data" data-apply-form data-ev="apply_submit" data-ev-job="${id}">
<h2 class="job__apply-h">Apply for this role</h2>
<input type="hidden" name="job_id" value="${id}"><input type="hidden" name="ts" value="" data-apply-ts>
<div hidden aria-hidden="true"><label for="ap-website">Leave blank <input id="ap-website" name="website" tabindex="-1" autocomplete="off"></label></div>
<div class="field"><label for="ap-name">Name</label><input class="in" id="ap-name" name="name" required maxlength="120" autocomplete="name" aria-describedby="ap-name-err"><p class="field__err" id="ap-name-err" data-apply-err="name" hidden></p></div>
<div class="field"><label for="ap-email">Email</label><input class="in" id="ap-email" name="email" type="email" required maxlength="254" autocomplete="email" aria-describedby="ap-email-err"><p class="field__err" id="ap-email-err" data-apply-err="email" hidden></p></div>
<div class="field"><label for="ap-phone">Phone <span class="field__opt">(optional)</span></label><input class="in" id="ap-phone" name="phone" type="tel" maxlength="40" autocomplete="tel" aria-describedby="ap-phone-err"><p class="field__err" id="ap-phone-err" data-apply-err="phone" hidden></p></div>
<div class="field"><label for="ap-cover">Cover note <span class="field__opt">(optional)</span></label><textarea class="in" id="ap-cover" name="cover_note" maxlength="5000" rows="4" aria-describedby="ap-cover-err"></textarea><p class="field__err" id="ap-cover-err" data-apply-err="cover_note" hidden></p></div>
<div class="field"><label for="ap-cv">CV <span class="field__opt">(PDF or Word, up to 5 MB)</span></label><input class="in in--file" id="ap-cv" name="cv" type="file" accept=".pdf,.doc,.docx" required aria-describedby="ap-cv-err"><p class="field__err" id="ap-cv-err" data-apply-err="cv" hidden></p></div>
<label class="check check--apply" for="ap-consent"><input id="ap-consent" type="checkbox" name="consent" value="yes" required aria-describedby="ap-consent-err"><span>Send my application to the advertiser of this job</span></label><p class="field__err" id="ap-consent-err" data-apply-err="consent" hidden></p>
<button class="btn btn--lime" type="submit">Send application</button>
<p class="note note--live" role="status" data-apply-status hidden></p>
</form>`;

/** apply_ctx(): link mode = external button (noopener nofollow); email mode = the on-site form to /api/apply. */
export function applyCtx(j, domain) {
  if (j.apply_mode === 'link') {
    const h = (() => { try { return new URL(j.apply_url).hostname; } catch { return ''; } })();
    return { apply_url: esc(j.apply_url), apply_rel: 'noopener nofollow', apply_label: `Apply on ${esc(h)}`, apply_form: '', apply_ev: ' data-ev="apply_click"' };
  }
  return { apply_url: '#apply-form', apply_rel: 'noopener', apply_label: 'Apply now', apply_form: APPLY_FORM(esc(j.id)), apply_ev: '' };
}

/** build_site.source_line (eye review r2 N9): a link-apply role is published on its own site, not "on greenjobs.ie". */
export function sourceLine(j, domain) {
  let host = '';
  if (j.apply_mode === 'link') { try { host = new URL(j.apply_url).hostname; } catch { host = ''; } }
  return `Description as published ${host ? `on ${esc(host)}` : `by the employer on ${domain}`}; reference ${esc(j.slug || j.id)}.`;
}

/** The job page's employer name, linked to its company page (routes/board.js employerRoute: a 200 for every employer
 * with a live job); a slug that route refuses (> 120 chars) stays plain text. Mirrors build_site.py. */
export function employerLink(site, name) {
  const slug = employerSlug(name);
  return slug.length <= 120 && !isTestEmployer(name) ? `<a href="/${site}/employers/${esc(slug)}/">${esc(name)}</a>` : esc(name);
}

/** One job page: the per-job loop body of build_edition(). */
export function jobPage(j, jobs, { site, today, canonical, indexable, reqHost = '', edOrigins = null, file = null }) {
  const ed = edition(site);
  const domain = esc(SHELL[site].site);
  const similar = similarJobs(j, jobs, ed.currency, 4);
  const sal = salaryLabel(j, ed.currency);
  const note = currencyNote(j, ed.currency);
  const loc = j.location;
  const locDup = loc.trim().toLowerCase() === String(LOC_LABEL[j.loc_class] || '').toLowerCase();
  const badgeDup = j.loc_class === 'cross' && /\bUK\b|United Kingdom/.test(loc) && loc.includes('Ireland');
  const locChip = locDup ? '' : badgeDup ? `${LOC_LABEL[j.loc_class]} (nationwide)`
    : loc.replace(/,?\s*\b(United Kingdom \(UK\)|United Kingdom|UK|Ireland|Republic of Ireland)\s*(\(nationwide\))?$/, '').replace(/^[ ,]+|[ ,]+$/g, '') || loc;
  const meta = [locChip, j.type].filter(Boolean).map((x) => `<span class="tag">${esc(x)}</span>`).join('') + (badgeDup ? '' : locBadge(j))
    + (sal ? `<span class="tag tag--sal">${esc(sal)}</span>` : '')
    + (j.workplace !== 'unspecified' ? `<span class="tag tag--wp">${esc(WORKPLACE_LABEL[j.workplace])}</span>` : '');
  const where = LOC_LABEL[j.loc_class] || '';
  let countryOnly = /^(UK|United Kingdom( \(UK\))?|Ireland|Republic of Ireland|Northern Ireland|Remote)$/i.test(loc.trim());
  const namesCountry = /\b(UK|United Kingdom|Ireland)\b/i.test(loc);
  countryOnly = countryOnly || (j.loc_class === 'cross' && badgeDup);
  const locRow = loc.trim()
    ? ((locDup || countryOnly) && where ? (['ie', 'uk', 'ni', 'cross'].includes(j.loc_class) ? `${where} (nationwide)` : where)
      : loc + (where && !namesCountry && !loc.includes('(nationwide)') && j.loc_class !== 'unspecified' ? ` (${where})` : ''))
    : where;
  const salaryCell = (j.sal_text || sal || 'Not disclosed') + (note && sal.includes('about ') ? ` (${note.toLowerCase()}, about ${sal.split('about ').slice(1).join('about ').replace(/\)+$/, '')})` : '');
  const rows = [['Location', locRow], ['Regions', j.regions.length > 1 ? j.regions.join(', ') : ''], ['Workplace', j.workplace !== 'unspecified' ? WORKPLACE_LABEL[j.workplace] : ''], ['Contract', contractRow(j)], ['Level', j.level],
    ['Salary', salaryCell], ['Salary source', salarySourceLine(j)], ['Advertised by', j.agency ? 'Recruitment agency' : 'Direct employer'],
    ['Posted', j.posted ? dateLong(j.posted) : ''], ['Closes', j.closing ? dateLong(j.closing) : ''], ['Sector', j.sectors.join(', ')], ['Job reference', j.reference]];
  const dl = rows.filter(([, v]) => v).map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('');
  // F5: the employer's own file, a download only (routes/jobfile.js); without one the page is unchanged
  const fileLink = file ? `<p><a href="/api/jobs/${encodeURIComponent(j.id)}/file">Download the full job description (${esc(file.label)})</a></p>` : '';
  const bodyHtml = (j.description_html || `<p>${esc(j.summary)}</p>`) + fileLink;
  const salCaveat = sal && isUnverified(j) ? `<p class="job__sal-caveat muted" data-sal-caveat>${esc(UNVERIFIED_NOTE)}.</p>` : '';
  const closedChip = `<span class="tag tag--closed" data-closed-chip${isClosed(j, today) ? '' : ' hidden'}>Closed</span>`;
  const sector = j.sectors[0] || '';
  const jsonld = `<script type="application/ld+json">${jsonLd(jobJsonLdPayload(j, site))}</script>`;
  const body = {
    jsonld, vt_name: 'jt-' + String(j.id).replace(/[^A-Za-z0-9_-]/g, '-'), title: esc(noBreakDash(j.title)), employer: esc(j.employer), employer_link: employerLink(site, j.employer), logo: logoImg(j, '/', 'job__logo'), sal_caveat: salCaveat, closed_chip: closedChip,
    meta, dl, desc_html: bodyHtml, ...applyCtx(j, domain), domain, source_line: sourceLine(j, domain), id: esc(j.id), region: esc(j.regions[0] || ''), closing: esc(j.closing || ''),
    sal_sticky: `<span class="job__sticky-sal">${esc(sal || String(j.sal_text || '').trim() || 'Salary not disclosed')}</span>`, // G73: a text-only salary is published
    similar: similar.map((s) => roleCard(s, '/', '', today, ed.currency)).join(''),
    similar_hidden: similar.length ? '' : ' hidden', // eye M5: no empty block when nothing is similar
    sector_link: `../index.html?sector=${qs(sector)}`, sector: esc(sector),
    posted_line: j.posted ? esc(`Posted ${dateLong(j.posted)}` + (j.closing ? ` · closes ${dateLong(j.closing)}` : '')) : '',
    sits: sector ? salaryStrip(j, jobs, ed.sym, ed.unit, new Set(ed.regions), ed.currency) : '',
  };
  const ctx = shellCtx(site, {
    page: 'jobs', title: `${j.title} — ${j.employer} | GreenJobs ${ed.short}`, desc: (j.summary || j.title).slice(0, 155),
    samePath: `jobs/${j.slug}/index.html`, switchPath: 'jobs/index.html', canonical, nJobs: jobs.length, today, indexable, reqHost, edOrigins, liveJobs: jobs,
  });
  return shellPage(ctx, render(TEMPLATES.job, { ...ctx, ...body }), []);
}

function salarySourceLine(j) {
  if (j.currency_source === 'greenjobs.co.uk listing') return 'Salary figure taken from the same advert on greenjobs.co.uk, where it is advertised in sterling.';
  if (j.currency_source === UNVERIFIED_SOURCE) return UNVERIFIED_NOTE;
  return j.currency_source ? `Advertised in sterling on the ${j.currency_source}` : '';
}

// ---- the board list (jobs.html) ----------------------------------------------------------------
function selectPairs(id, label, pairs, anyLabel, selected = '') {
  const opts = pairs.map(([v, t]) => `<option value="${esc(v)}"${v === selected && selected ? ' selected' : ''}>${esc(t)}</option>`).join('');
  return `<div class="field"><label for="${id}">${label}</label><select class="in" id="${id}" name="${id.slice(2)}"><option value="">${anyLabel}</option>${opts}</select></div>`;
}

/** slim() + dataset_script(): the #gj-data block jobs.js filters client-side. */
export function slim(j, { publicId = false, text = true } = {}) {
  const out = {};
  for (const k of ['id', 'title', 'employer', 'location', 'regions', 'type', 'sal_min', 'sal_max', 'cur', 'period', 'sal_text', 'sectors', 'color', 'posted', 'closing', 'summary', 'logo', 'lw', 'lh', 'href',
    'loc_class', 'workplace', 'level', 'contract', 'agency']) out[k] = j[k];
  if (j.currency_source === UNVERIFIED_SOURCE) out.unverified_cur = true;
  if (j.featured) out.featured = true; // GAP 7: jobs.js tags the card and sorts it first
  if (publicId) out.id = j.slug; // the static build's id (Strategies id for imports): saved roles and hrefs line up
  if (text) out.text = j.text;
  return out;
}

/**
 * dataset_script()'s payload minus the jobs: the facet lists jobs.js / explore.js read from #gj-data.
 * Same rules as build_site.py (sectors with n > 0, on-map regions, types, contract_facet order).
 */
export function datasetFacets(site, all, tally) {
  const ed = edition(site);
  return {
    sectors: tally.sectors.filter((s) => s.n > 0), regions: tally.regions.filter((r) => r.on_map), types: tally.types,
    contracts: Object.entries(CONTRACT_LABEL).map(([k, name]) => ({ k, name, n: all.filter((j) => j.contract.includes(k)).length })).filter((c) => c.n),
    currency: ed.currency, regionUnit: ed.unit[0].toUpperCase() + ed.unit.slice(1), home: ed.home, edition: site,
  };
}

/** The jobs.js row() markup, server-rendered so the list works (and is crawlable) before or without JS. */
export function listRow(j, today, edCur) {
  const sal = salaryLabel(j, edCur);
  const lc = LOC_LABEL[j.loc_class] || '';
  const sec = j.sectors[0] ? `<span class="tag tag--sec"><i style="background:${esc(j.color || '')}"></i><span class="tag__t">${esc(j.sectors[0])}</span></span>` : '';
  return `<article class="row${j.featured ? ' row--feat' : ''}" data-id="${esc(j.id)}">${logoImg(j, '/')}`
    + `<div class="row__body"><h3><a href="${esc(j.href)}">${esc(j.title)}</a></h3>`
    + `<div class="row__meta">${sepPair(j.location, j.employer)}${j.featured ? FEATURED_TAG : ''}${sal ? `<span class="tag tag--sal"><span class="tag__t">${esc(sal)}</span></span>` : ''}`
    + `${lc ? `<span class="tag tag--loc" data-loc="${esc(j.loc_class)}">${esc(lc)}</span>` : ''}${sec}${j.level ? `<span class="tag tag--lvl" title="Career level">${esc(j.level)}</span>` : ''}</div>`
    + (j.currency_source === UNVERIFIED_SOURCE ? `<p class="role__note">${esc(UNVERIFIED_NOTE)}.</p>` : '') + '</div>'
    + `<div class="row__r"><time datetime="${esc(j.posted || '')}">${esc(ago(j.posted, today))}</time><span>${esc(j.type || '')}</span></div>`
    + `<button class="save" type="button" data-save="${esc(j.id)}" data-title="${esc(j.title)}" aria-pressed="false" aria-label="Save: ${esc(j.title)}">${SAVE_ICON}</button></article>`;
}

export function listPage({ site, today, all, shown, page, pages, filters, tally, canonical, indexable, heading = '', samePath = 'jobs/index.html', reqHost = '', edOrigins = null, baseSector = '' }) {
  const ed = edition(site);
  const topRegions = tally.regions.filter((r) => r.on_map);
  const facets = datasetFacets(site, all, tally);
  const payload = {
    today, jobs: all.map((j) => slim(j)), sectors: facets.sectors, regions: facets.regions, types: facets.types, contracts: facets.contracts,
    currency: facets.currency, regionUnit: facets.regionUnit, jobsHref: `/${site}/jobs/index.html`, home: facets.home, edition: site,
    live: true, // rendered from D1 on this request: api.js does not re-fetch it
    // F24: a sector page's own sector; jobs.js starts its filter there so it lists what the server rendered
    ...(baseSector ? { sector: baseSector } : {}),
  };
  const pagesPalette = jsonEmbed([...NAV.map(([href, lbl]) => ({ t: lbl, h: `/${site}/${href}` })), { t: 'Home', h: `/${site}/index.html` }]);
  const mapList = topRegions.map((r) => `<a href="/${site}/jobs/index.html?loc=${qs(r.name)}"${r.n ? '' : ' class="is-zero"'}><span>${esc(r.name)}</span><b class="num">${r.n}</b></a>`).join('');
  const fit = render(TEMPLATES._fit, {
    jobs_href: `/${site}/jobs/index.html`, sym: ed.sym, fit_id: 'fit-q', n_jobs: String(all.length), fit_map: MAPS[site],
    fit_examples: SHELL[site].fit_examples.map((x) => `<button type="button" data-fit-eg="${esc(x)}">${esc(x)}</button>`).join(''),
    fit_placeholder: esc(SHELL[site].fit_placeholder),
  });
  const items = all.slice(0, 50).map((j, i) => ({ '@type': 'ListItem', position: i + 1, url: j.url, name: j.title }));
  const has = (pred) => all.some(pred);
  const body = {
    dataset: `<script type="application/json" id="gj-data">${jsonEmbed(payload)}</script>`,
    jsonld: `<script type="application/ld+json">${jsonLd({ '@context': 'https://schema.org', '@type': 'ItemList', itemListElement: items })}</script>`,
    loc_options: [...topRegions.map((r) => r.name), ed.none, ed.remote].map((n) => `<option value="${esc(n)}">`).join(''),
    sector_select: selectPairs('f-sector', 'Sector', tally.sectors.filter((s) => s.n).map((s) => [s.name, s.name]), 'All sectors', filters.sector),
    type_select: `<input type="hidden" id="f-type" name="type" value="${esc(filters.type)}">`,
    wp_select: selectPairs('f-wp', 'Workplace', ['office', 'hybrid', 'remote', 'site', 'unspecified'].filter((k) => has((j) => j.workplace === k)).map((k) => [k, WORKPLACE_LABEL[k]]), 'Any workplace'),
    level_select: selectPairs('f-level', 'Career level', TAXONOMY.levels.filter((lv) => has((j) => j.level === lv)).map((lv) => [lv, lv]), 'Any level'),
    ct_select: selectPairs('f-ct', 'Contract', Object.keys(CONTRACT_LABEL).filter((k) => has((j) => j.contract.includes(k))).map((k) => [k, CONTRACT_LABEL[k]]), 'Any contract'),
    close_select: selectPairs('f-close', 'Closing date', [['7', 'Closing within 7 days'], ['14', 'Closing within 14 days'], ['30', 'Closing within 30 days']], 'Any closing date'),
    emp_select: selectPairs('f-emp', 'Advertised by', [['direct', 'Direct employer'], ['agency', 'Recruitment agency']], 'Employers and agencies'),
    only_label: esc(site === 'ie' ? 'Hide UK/abroad-only roles' : 'Hide Ireland/abroad-only roles'),
    only_hint: esc(site === 'ie' ? 'Keeps Ireland, Northern Ireland, remote and Ireland-and-UK roles; hides roles advertised only in the UK or abroad.' : 'Keeps UK, Northern Ireland, remote and Ireland-and-UK roles; hides roles advertised only in Ireland or abroad.'),
    cur: ed.currency, sym: ed.sym, units: plural(ed.unit), multi_note: esc(MULTI_COUNT_NOTE.replace('{units}', plural(ed.unit))),
    unit: ed.unit[0].toUpperCase() + ed.unit.slice(1), map: MAPS[site], map_counts: mapList, pages: esc(pagesPalette), n_jobs: String(all.length), fit_panel: fit,
  };
  let content = render(TEMPLATES.jobs, body);
  // Server rows + pager inside the list container; jobs.js re-renders it from #gj-data once it runs.
  const rows = shown.map((j) => listRow(j, today, ed.currency)).join('') || '<p class="muted">No live roles match these filters.</p>';
  const qsBase = new URLSearchParams(['q', 'sector', 'loc', 'type', 'only'].filter((k) => filters[k]).map((k) => [k, filters[k]]));
  const link = (p) => { const q = new URLSearchParams(qsBase); if (p > 1) q.set('page', String(p)); const s = q.toString(); return s ? `?${esc(s)}` : '?'; };
  const pager = pages > 1 ? `<nav class="pager" aria-label="Pages">${page > 1 ? `<a rel="prev" href="${link(page - 1)}">Previous</a>` : ''}<span>Page ${page} of ${pages}</span>${page < pages ? `<a rel="next" href="${link(page + 1)}">Next</a>` : ''}</nav>` : '';
  content = content.replace('<div class="list" data-list></div>', `<div class="list" data-list>${rows}</div>${pager}`);
  content = content.replace('<p class="count" data-count aria-live="polite" aria-atomic="true"><b>' + String(all.length) + '</b> roles</p>',
    `<p class="count" data-count aria-live="polite" aria-atomic="true"><b>${filters.total}</b> roles</p>`);
  if (filters.only) content = content.replace('id="f-only" name="only"', 'id="f-only" name="only" checked');
  if (heading) content = content.replace('<h1>Search live roles</h1>', `<h1>${esc(heading)}</h1>`);
  const ctx = shellCtx(site, {
    page: 'jobs', title: `${heading || `Green jobs across ${ed.name}`} — search ${all.length} live roles | GreenJobs ${ed.short}`,
    desc: `Filter ${all.length} live environmental and renewable energy roles by ${ed.unit}, sector, type and salary.`,
    samePath, canonical, nJobs: all.length, today, indexable, reqHost, edOrigins, liveJobs: all,
  });
  return shellPage(ctx, content, ['jobs', 'fit']);
}

/** 410 for a closed / expired role, 404 for an unknown one: the shell with a link back to the list. */
export function gonePage({ site, today, status, title, nJobs, reqHost = '', edOrigins = null, jobs = null }) {
  const ed = edition(site);
  const lede = status === 410 ? 'This role is no longer advertised: the employer has closed it or its closing date has passed.' : 'We could not find that role. It may have moved or never existed.';
  const content = `<div class="wrap pagehead"><h1>${status === 410 ? 'This role has closed' : 'Role not found'}</h1>`
    + `<p class="lede">${lede}${title ? ` (${esc(title)})` : ''}</p>`
    + `<p><a class="btn btn--lime" href="/${site}/jobs/index.html">See all ${nJobs} live roles<span class="arw" aria-hidden="true">→</span></a></p></div>`;
  const ctx = shellCtx(site, { page: 'jobs', title: `${status === 410 ? 'Role closed' : 'Not found'} | GreenJobs ${ed.short}`, desc: lede, samePath: 'jobs/index.html', nJobs, today, indexable: false, reqHost, edOrigins, liveJobs: jobs });
  return shellPage(ctx, content, []); // always noindex: a gone or missing role is never indexed
}

/** E15: an employer's public profile (live /browse-jobs/<employer>/): name, company profile text (plain text, escaped,
 * one paragraph per blank-line block), its live roles. Mirrors build_site.py employer_profile_page(). */
export function profileParagraphs(text) {
  return String(text || '').split(/\n\s*\n/).map((b) => b.trim()).filter(Boolean)
    .map((b) => `<p>${b.split('\n').map((ln) => esc(ln.trim())).join('<br>')}</p>`).join('');
}
// The company's logo in the employer page head (an upload or the BRAND capture); sized inline like the job page's
// .adb__hero .job__logo, so no stylesheet change is needed. Alt = the escaped employer name.
const EMP_LOGO_STYLE = 'width:auto;max-width:160px;height:56px;object-fit:contain;background:var(--white);border-radius:10px;padding:6px;border:1px solid var(--line);margin-bottom:12px';
export function empLogo(lg, name) { // also the account page's Company logo block
  return `<img class="emp__logo" src="/assets/logos/${esc(lg.logo)}" alt="${esc(name)}" width="${lg.lw || 200}" height="${lg.lh || 80}" style="${EMP_LOGO_STYLE}" decoding="async">`;
}
// F25 E (10 Dec): a staff-created (console, approved) company with no live job yet still has a page: its name, its logo
// when one is on file, "No open roles right now" and a link to the jobs page, never indexed (noindex on this variant only).
export const NO_OPEN_ROLES = 'No open roles right now';
export function employerPage({ site, today, name, logo = null, profile, jobs, all, canonical, indexable, reqHost = '', edOrigins = null, emptyConsole = false }) {
  const ed = edition(site);
  const n = jobs.length;
  const rows = jobs.map((j) => listRow(j, today, ed.currency)).join('');
  const lede = n ? `${n} live ${n === 1 ? 'role' : 'roles'} on GreenJobs ${esc(ed.short)}.`
    : emptyConsole ? `${NO_OPEN_ROLES}.` : `No live roles on GreenJobs ${esc(ed.short)} right now.`;
  const content = `<div class="wrap pagehead">${logo && logo.logo ? empLogo(logo, name) : ''}<h1>${esc(name)}</h1>`
    + `<p class="lede">${lede}</p></div>`
    + `<div class="wrap doc emp-profile" style="padding-bottom:var(--pad-y)">`
    + (profile ? `<section class="emp-profile__about" aria-label="About ${esc(name)}">${profileParagraphs(profile)}</section>` : '')
    + (rows ? `<div class="list">${rows}</div>` : '')
    + `<p><a class="btn btn--lime" href="/${site}/jobs/index.html">See all ${all.length} live roles<span class="arw" aria-hidden="true">→</span></a></p></div>`;
  const ctx = shellCtx(site, {
    page: 'employers', title: `${name} jobs | GreenJobs ${ed.short}`, desc: `${name}: company profile and live green jobs on GreenJobs ${ed.short}.`,
    samePath: 'employers/index.html', canonical, nJobs: all.length, today, indexable: emptyConsole ? false : indexable, reqHost, edOrigins, liveJobs: all,
  });
  const out = shellPage(ctx, content, []);
  return emptyConsole ? out.replace('<meta name="robots" content="noindex,nofollow">', '<meta name="robots" content="noindex">') : out;
}

// F25 A/F (10 Dec): the live employer list injected into the static /{site}/employers/ page by the Worker. `hiring`:
// employers with >= 1 live job ({ name, slug, n }), the count is the employer page's own (same live set, same
// employerSlug); `waiting`: approved console companies with no live job yet, listed after them.
export function employersIndexSection(site, hiring, waiting) {
  const ed = edition(site);
  const row = (e, label) => `<a class="secrow" href="/${site}/employers/${esc(e.slug)}/" data-emp="${esc(e.slug)}"><span><b>${esc(e.name)}</b></span><span>${label}</span></a>`;
  const rows = hiring.map((e) => row(e, `${e.n} live ${e.n === 1 ? 'role' : 'roles'}`)).join('')
    + waiting.map((e) => row(e, esc(NO_OPEN_ROLES))).join('');
  if (!rows) return '';
  return `<section class="wrap band--tight" aria-labelledby="h-live-emp" data-live-employers="${hiring.length + waiting.length}">`
    + `<div class="sec-head"><div><h2 id="h-live-emp">Employers on GreenJobs ${esc(ed.short)}</h2>`
    + `<p>${hiring.length} ${hiring.length === 1 ? 'organisation' : 'organisations'} with live roles today. Choose one for its profile and open roles.</p></div></div>`
    + `<div class="seclist">${rows}</div></section>`;
}

// F25 B (10 Dec): build_site.py home_row(), the home "Latest roles" row, rendered from a live job so a role posted
// after the last build shows on the home page (live.js inserts it). Links to the job page as the Worker serves it.
export function homeRow(j, site, today, edCur = '') {
  const sal = salaryLabel(j, edCur) || String(j.sal_text || '').trim().slice(0, 60);
  const sec = j.sectors && j.sectors[0] ? `<span class="tag tag--sec"><i style="background:${esc(j.color || '')}"></i><span class="tag__t">${esc(j.sectors[0])}</span></span>` : '';
  return `<article class="row${j.featured ? ' row--feat' : ''}" data-id="${esc(j.slug)}"${j.closing ? ` data-closing="${esc(String(j.closing).slice(0, 10))}"` : ''}>${logoImg(j, '/')}`
    + `<div class="row__body"><h3><a href="/${site}/jobs/${esc(j.slug)}/">${esc(j.title)}</a></h3>`
    + `<div class="row__meta"><span>${esc(j.employer)}</span><span aria-hidden="true">·</span><span>${esc(j.location)}</span>`
    + (j.featured ? FEATURED_TAG : '') + `<span class="tag tag--lvl" title="Career level">${esc(levelOf(j.title))}</span>`
    + (sal ? `<span class="tag tag--sal">${esc(sal)}</span>` : '') + locBadge(j) + `${sec}</div></div>`
    + `<div class="row__r"><time datetime="${esc(j.posted || '')}">${esc(ago(j.posted, today))}</time><span>${esc(j.type || '')}</span></div>`
    + `<button class="save" type="button" data-save="${esc(j.slug)}" data-title="${esc(j.title)}" aria-pressed="false" aria-label="Save: ${esc(j.title)}">${SAVE_ICON}</button></article>`;
}

// F25 G (10 Dec): the home strip of employers hiring now (build_site.py employers_strip() cell markup), live, shown
// next to the curated client wall. Each tile links to the employer's page.
export function homeEmployersStrip(site, hiring) {
  if (!hiring.length) return '';
  const cells = hiring.map((e) => {
    const inner = e.logo
      ? `<img src="/assets/logos/${esc(e.logo)}" alt="${esc(e.name)}" width="${Number(e.lw) || 200}" height="${Number(e.lh) || 80}" loading="lazy" decoding="async">`
      : `<span class="mono" aria-hidden="true">${esc(String(e.name).slice(0, 1).toUpperCase())}</span><span>${esc(e.name)}</span>`;
    return `<a class="emp" href="/${site}/employers/${esc(e.slug)}/">${inner}</a>`;
  }).join('');
  return `<div class="emp-live" data-live-employers="${hiring.length}"><h3 class="emp__sub" style="margin-top:24px">Employers hiring now</h3>`
    + `<div class="marq marq--static" data-strip="hiring"><div class="marq__track">${cells}</div></div></div>`;
}

// P0 9 Dec: the SEO landing pages (G2) rendered from live D1 rows with build_site.py's rules (LANDINGS, LANDING_LOC,
// landing_pages, landing_intro, landing_jsonld, landing_search_href), so their counts never lag a static build.
/** Counter.most_common(k): count desc, ties in first-seen order (Array sort is stable). */
const mostCommon = (items, k) => {
  const m = new Map();
  for (const x of items) m.set(x, (m.get(x) || 0) + 1);
  return [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, k).map(([x]) => x);
};
/** The landing spec of `site` named `slug`, or null. */
export const landingSpec = (site, slug) => (LANDINGS[site] || []).find((s) => s.slug === slug) || null;
/** Does the board's "Hide ...-only roles" toggle (?only=1) keep this role? */
export const boardOnly = (site, j) => (LANDING_LOC[site] || []).includes(j.loc_class);
/** Live roles per landing page: [{ slug, n }]. */
export const landingCounts = (site, all) => (LANDINGS[site] || []).map((s) => ({ slug: s.slug, n: landingJobs(site, s, all).length }));
/** build_site.landing_pages() for one spec: the roles the board's "only" toggle keeps (LANDING_LOC), then the sector
 *  (any of) or the region. */
export function landingJobs(site, spec, all) {
  const pool = all.filter((j) => boardOnly(site, j));
  if (spec.kind === 'sector') {
    const want = new Set(spec.sectors);
    return pool.filter((j) => j.sectors.some((s) => want.has(s)));
  }
  return pool.filter((j) => j.regions.includes(spec.region));
}
/** build_site.landing_intro(): plain language, every figure from the jobs; escaped. */
export function landingIntro(site, spec, jobs) {
  const ed = edition(site);
  const n = jobs.length;
  const nEmp = new Set(jobs.map((j) => j.employer)).size;
  const stats = salaryStats(jobs, ed);
  const top = mostCommon(jobs.map((j) => j.employer), 2);
  const onMap = new Set(ed.regions);
  const regions = mostCommon(jobs.flatMap((j) => j.regions.filter((r) => onMap.has(r))), Infinity);
  const sectors = mostCommon(jobs.flatMap((j) => j.sectors), 3);
  const empPhrase = site === 'uk' && nEmp >= 5 ? ` from ${nEmp} employers` : '';
  let p1 = `GreenJobs ${ed.short} lists ${n} live ${spec.topic} ${n === 1 ? 'role' : 'roles'} in ${spec.region || ed.name} this week${empPhrase}`
    + `${top.length ? (empPhrase ? ' including ' : ' from ') + top.join(' and ') : ''}. `;
  p1 += stats.n_disc ? `${stats.n_disc} of them publish a salary; the median is ${stats.median} a year. ` : 'None of them publishes a salary yet. ';
  if (spec.kind === 'sector' && regions.length) p1 += regions.length > 1 ? `Most are in ${regions.slice(0, 2).join(' and ')}. ` : `All are in ${regions[0]}. `;
  else if (spec.kind !== 'sector' && sectors.length) p1 += `Mainly ${sectors.map((s) => s.toLowerCase()).join(', ')}. `;
  p1 += `Every listing links to the original advert on ${SHELL[site].site}.`;
  return esc(p1);
}
export function landingSearchHref(spec, jobsHref = '../jobs/index.html') {
  return spec.kind === 'sector' ? `${jobsHref}?sector=${qs([...spec.sectors].sort().join('|'))}&only=1` : `${jobsHref}?loc=${qs(spec.region)}&only=1`;
}
/** A landing page, or null when no live role matches (build_site builds none; the caller answers 404). */
export function landingPage({ site, today, spec, all, canonical, indexable, reqHost = '', edOrigins = null }) {
  const ed = edition(site);
  const built = (LANDINGS[site] || []).map((s) => [s, landingJobs(site, s, all)]).filter(([, js]) => js.length);
  const inPage = (built.find(([s]) => s.slug === spec.slug) || [null, []])[1];
  const n = inPage.length;
  if (!n) return null;
  const items = inPage.slice(0, 50).map((j, i) => {
    const item = { ...jobJsonLdPayload(j, site) };
    delete item['@context'];
    return { '@type': 'ListItem', position: i + 1, url: j.url, item };
  });
  const related = built.filter(([s]) => s.slug !== spec.slug).map(([s]) => `<li><a href="../${s.slug}/index.html">${esc(s.h1)}</a></li>`).join('')
    + '<li><a href="../guides/salary-guide/index.html">Green salary guide</a></li>';
  const content = render(TEMPLATES.landing, {
    jsonld: `<script type="application/ld+json">${jsonLd({ '@context': 'https://schema.org', '@type': 'ItemList', itemListElement: items })}</script>`,
    h1: esc(spec.h1), intro: landingIntro(site, spec, inPage), search_href: landingSearchHref(spec), n: String(n),
    roles: inPage.map((j) => roleCard(j, '/', '', today, ed.currency)).join(''), related,
  });
  const ctx = shellCtx(site, {
    page: 'jobs', title: `${spec.h1} — ${n} live ${n === 1 ? 'role' : 'roles'} | GreenJobs ${ed.short}`,
    desc: `${n} live ${spec.topic} roles in ${spec.region || ed.name} on GreenJobs ${ed.short}, with disclosed salaries and employers.`,
    samePath: `${spec.slug}/index.html`, switchPath: 'jobs/index.html', canonical, nJobs: all.length, today, indexable, reqHost, edOrigins, liveJobs: all,
  });
  return shellPage(ctx, content, []);
}

export function sitemap(urls) {
  const body = urls.map((u) => `<url><loc>${esc(u.loc)}</loc>${u.lastmod ? `<lastmod>${esc(u.lastmod)}</lastmod>` : ''}</url>`).join('');
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">${body}</urlset>\n`;
}
