// Pure helpers (no Workers-only imports, so node can unit-test them: qa/fix_r1_api.mjs).
// ENQUIRY_RATE_MAX override for /api/enquiry: clamped to 1..20, default 6 when unset or not a number,
// so a leftover QA value (e.g. 1000) cannot switch the per-connection limit off.
export const RATE_DEFAULT = 6, RATE_MIN = 1, RATE_MAX = 20;
export function rateMax(env) {
  const raw = env && env.ENQUIRY_RATE_MAX;
  const v = Math.floor(Number(raw));
  if (raw === undefined || raw === null || raw === '' || !Number.isFinite(v)) return RATE_DEFAULT;
  return Math.min(RATE_MAX, Math.max(RATE_MIN, v));
}
