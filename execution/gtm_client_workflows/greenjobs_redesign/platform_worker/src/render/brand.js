// Employer logos and banner slots from the live boards (USER_IMPACT_DIFF GAP 4/5; operator ruling 2026-11-21: the job
// posters' logos and the banners stay on, exactly as on the live sites).
//
// ONE data set and ONE matcher with the static build (eye r5 R5-1): export_site_assets.py freezes
// build_site.logo_maps() (live capture + the snapshot adverts' own logo files + logos.json) into site_assets.gen.js
// BRAND, and logoFor() runs build_site.logo_lookup()'s two lookups: the public job id (Strategies id, or
// "<source>-<ref>"), then the employer's normalised name. tests/greenjobs_redesign/platform/eye_review_r5.test.mjs
// asserts every logo the static build shows on the staging seed also renders on the Worker page.
//
// Banners (eye r5 R5-3): build_site.banner_slot_parts() is the markup with one href placeholder per ad; bannerSlots()
// fills each per request from the live jobs: the employer's search while it has live roles, else the advertiser's
// own site (never an empty result page). build_site.resolve_ad_hrefs() is the same loop for the static pages.

import { BRAND } from '../site_assets.gen.js';
import { esc } from './lib.js';
import { r2Logo } from './logo_key.js';

/** strategies_import.name_norm / build_site.name_norm in JS (NFKC, lower, punctuation -> space, ltd|limited|plc dropped). */
export function pyNameNorm(name) {
  return String(name || '')
    .normalize('NFKC')
    .toLowerCase()
    .replace(/^'+/, '')
    .replace(/[^\p{L}\p{N}\p{M}_\s]/gu, ' ')
    .replace(/\b(ltd|limited|plc)\b/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

/** { logo, lw, lh } for a job: '' / 0 when no logo is on file for it or its employer (build_site.logo_lookup). */
export function logoFor(site, slug, employerNorm, employerName) {
  const b = BRAND[site];
  if (!b) return { logo: '', lw: 0, lh: 0 };
  const file = b.logo_by_job[String(slug)]
    || (employerNorm && b.logo_by_name[employerNorm])
    || b.logo_by_name[pyNameNorm(employerName)] || '';
  const [lw, lh] = (file && b.dims[file]) || [0, 0];
  return file ? { logo: file, lw, lh } : { logo: '', lw: 0, lh: 0 };
}

/**
 * logoFor() plus the uploaded logo (employers.logo_key under employer-logos/, routes/logos.js). A valid upload
 * wins over the BRAND capture: staff or the employer uploading or replacing a logo is the latest, deliberate choice, and a replace has
 * to show. Any other logo_key (legacy import keys) is ignored, so BRAND still decides for those.
 */
export function employerLogo(site, slug, employerNorm, employerName, logoKey) {
  return r2Logo(site, logoKey) || logoFor(site, slug, employerNorm, employerName);
}

/** { banner_top, banner_fea } for a page, hrefs decided from the site's live jobs (build_site.resolve_ad_hrefs).
 * End dates (E23/E24, src/data/ad_schedule.json): BRAND[site].phases (build_site.banner_phases) holds the markup per
 * period between end dates; the first phase whose `until` is still ahead of `now` (ms) applies ("" = open-ended). */
export function bannerSlots(site, jobs, now = Date.now()) {
  const brand = BRAND[site];
  if (!brand) return { banner_top: '', banner_fea: '' };
  const b = (brand.phases || []).find((p) => !p.until || now < Date.parse(p.until)) || brand;
  const live = new Set((jobs || []).map((j) => pyNameNorm(j.employer)));
  let top = b.banner_top || '';
  let fea = b.banner_fea || '';
  for (const a of b.ads || []) {
    const href = esc(a.norm && live.has(a.norm) ? a.search : a.away);
    top = top.split(a.key).join(href);
    fea = fea.split(a.key).join(href);
  }
  return { banner_top: top, banner_fea: fea };
}
