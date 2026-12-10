// The R2 key of a staff-uploaded employer logo (routes/logos.js), parsed with no other dependency so the renderers
// (render/brand.js) and the upload/serve routes share one strict pattern. Legacy import keys (strategies/..., seed/...)
// never match, so they are never rendered as an R2 logo.

export const LOGO_PREFIX = 'employer-logos/';
export const LOGO_MIN_SIDE = 16;
export const LOGO_MAX_SIDE = 4096;
export const EMP_ID = '(?:ie|uk):[a-z0-9]{1,16}:[A-Za-z0-9_.-]{1,64}';
export const EMP_ID_RE = new RegExp(`^(ie|uk):[a-z0-9]{1,16}:[A-Za-z0-9_.-]{1,64}$`);
const KEY_RE = new RegExp(`^employer-logos/(ie|uk)/(${EMP_ID})-([0-9a-f]{16})-(\\d{1,4})x(\\d{1,4})\\.(png|jpg|webp)$`);
export const SERVE_RE = new RegExp(`^/assets/logos/r2/(ie|uk)/(${EMP_ID})-([0-9a-f]{16})-(\\d{1,4})x(\\d{1,4})\\.(png|jpg|webp)$`);
export const LOGO_TYPES = { png: 'image/png', jpg: 'image/jpeg', webp: 'image/webp' };

/** A stored key -> {site, employerId, w, h, ext} when it is a staff upload key (legacy import keys -> null). */
export function parseLogoKey(key) {
  const m = KEY_RE.exec(String(key || ''));
  if (!m || m[2].includes('..') || !m[2].startsWith(`${m[1]}:`)) return null;
  const w = Number(m[4]);
  const h = Number(m[5]);
  if (w < LOGO_MIN_SIDE || h < LOGO_MIN_SIDE || w > LOGO_MAX_SIDE || h > LOGO_MAX_SIDE) return null;
  return { site: m[1], employerId: m[2], w, h, ext: m[6] };
}

/** {logo, lw, lh} for render (logo is relative to /assets/logos/) or null when the key is not a staff upload of `site`. */
export function r2Logo(site, key) {
  const p = parseLogoKey(key);
  if (!p || p.site !== site) return null;
  return { logo: `r2/${String(key).slice(LOGO_PREFIX.length)}`, lw: p.w, lh: p.h };
}
