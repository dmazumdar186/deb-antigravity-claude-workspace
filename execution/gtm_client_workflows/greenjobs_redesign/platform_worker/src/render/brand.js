// Employer logos from the live boards (USER_IMPACT_DIFF GAP 4; operator ruling 2026-11-21: the job posters' logos
// stay on, exactly as on the live sites). capture_live_brand.py downloaded every logo the live boards showed into the
// Pages assets (assets/logos/, sha256 + source URL in src/data/brand_live.json); export_site_assets.py freezes the
// maps into site_assets.gen.js BRAND. Lookup order = build_site.brand_logo(): the Strategies job id (the D1
// source_id and public slug of an imported job), then the employer's normalised name (D1 employers.name_norm).

import { BRAND } from '../site_assets.gen.js';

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

/** { logo, lw, lh } for a job: '' / 0 when the live boards showed no logo for it or its employer. */
export function logoFor(site, slug, employerNorm, employerName) {
  const b = BRAND[site];
  if (!b) return { logo: '', lw: 0, lh: 0 };
  const file = (/^\d+$/.test(String(slug)) && b.logo_by_job[slug])
    || (employerNorm && b.logo_by_name[employerNorm])
    || b.logo_by_name[pyNameNorm(employerName)] || '';
  const [lw, lh] = (file && b.dims[file]) || [0, 0];
  return { logo: file, lw, lh };
}
