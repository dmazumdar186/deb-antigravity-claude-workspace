// Staff-uploaded employer logos (10 Dec release): staff give a company a logo at creation or replace it later, and it
// shows on the public board (job cards, job page, employer page) with no rebuild or redeploy. Since 30 Dec a signed-in
// employer does the same for their own company on the account page (setOwnLogo / removeOwnLogo below; the session, the
// csrf token and the rate limit are checked in accounts/routes.js logoPost): one storeLogo() for both.
//
// Upload: POST /api/admin/employers/<id>/logo (staff only; the admin write gate already checked Origin, JSON and the
// Idempotency-Key). Body {image_b64}. PNG, JPEG or WebP only, decided by magic bytes (never the client's type), at most
// 1 MB, dimensions read from the image header (16..4096 px a side). SVG, GIF, HTML and anything else: 400, nothing stored.
// The R2 key is built here, never taken from the request:
//   employer-logos/<site>/<employer_id>-<sha256 first 16>-<W>x<H>.<ext>
// and written to employers.logo_key. The dimensions ride in the key, so a render needs no extra read.
//
// Serve: GET /assets/logos/r2/<site>/<employer_id>-<hash>-<W>x<H>.<ext> (the key minus its prefix). Only a key that
// matches the strict pattern AND is the employer's current logo_key in D1 is read from R2; an older key of the same
// employer (a page cached before a replace) is a short-lived 302 to the current one; anything else 404.

import { SQL_AUDIT } from './admin.js';
import { err, json, lowerSql, nowIso } from '../util.js';
import { employerLogo } from '../render/brand.js';
import { EMP_ID_RE, LOGO_MAX_SIDE, LOGO_MIN_SIDE, LOGO_PREFIX, LOGO_TYPES as TYPES, parseLogoKey, r2Logo, SERVE_RE } from '../render/logo_key.js';

export { LOGO_PREFIX, parseLogoKey, r2Logo };

export const LOGO_MAX_BYTES = 1024 * 1024;
// base64 of 1 MB is ~1.40 MB; JSON wrapping and a data: prefix add a little.
const MAX_BODY_CHARS = 1_450_000;
export const LOGO_UPLOAD_PATH = /^\/api\/admin\/employers\/([^/]{1,200})\/logo$/;

const u16be = (b, i) => (b[i] << 8) | b[i + 1];
const u32be = (b, i) => ((b[i] << 24) >>> 0) + (b[i + 1] << 16) + (b[i + 2] << 8) + b[i + 3];
const u16le = (b, i) => b[i] | (b[i + 1] << 8);
const u24le = (b, i) => b[i] | (b[i + 1] << 8) | (b[i + 2] << 16);
const ascii = (b, i, n) => String.fromCharCode(...b.subarray(i, i + n));

/** {ext, type, w, h} from the image's own bytes, or null (not PNG / JPEG / WebP, or no readable dimensions). */
export function sniffImage(b) {
  if (!(b instanceof Uint8Array) || b.length < 32) return null;
  // PNG: signature, then the IHDR chunk first.
  if (b[0] === 0x89 && ascii(b, 1, 3) === 'PNG' && b[4] === 0x0d && b[5] === 0x0a && b[6] === 0x1a && b[7] === 0x0a) {
    if (ascii(b, 12, 4) !== 'IHDR') return null;
    // H5: a cut-off file has no IEND chunk: walk the chunks (length, type, data, CRC) until it fits
    for (let i = 8; i + 12 <= b.length; i += 12 + u32be(b, i)) {
      if (ascii(b, i + 4, 4) === 'IEND') return { ext: 'png', w: u32be(b, 16), h: u32be(b, 20) };
    }
    return null;
  }
  // JPEG: SOI, then walk the marker segments to the first SOFn frame header.
  if (b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) {
    let i = 2;
    while (i + 9 < b.length) {
      if (b[i] !== 0xff) return null;
      let m = b[i + 1];
      while (m === 0xff && i + 2 < b.length) { i += 1; m = b[i + 1]; }
      if (m === 0xd8 || m === 0x01 || (m >= 0xd0 && m <= 0xd7)) { i += 2; continue; }
      if (m === 0xd9 || m === 0xda) return null; // end of image / scan data before any frame header
      const len = u16be(b, i + 2);
      if (len < 2) return null;
      if (m >= 0xc0 && m <= 0xcf && m !== 0xc4 && m !== 0xc8 && m !== 0xcc) {
        return { ext: 'jpg', w: u16be(b, i + 7), h: u16be(b, i + 5) };
      }
      i += 2 + len;
    }
    return null;
  }
  // WebP: RIFF container, WEBP form, then a VP8 / VP8L / VP8X chunk.
  if (ascii(b, 0, 4) === 'RIFF' && ascii(b, 8, 4) === 'WEBP') {
    const chunk = ascii(b, 12, 4);
    if (chunk === 'VP8 ' && b[23] === 0x9d && b[24] === 0x01 && b[25] === 0x2a) {
      return { ext: 'webp', w: u16le(b, 26) & 0x3fff, h: u16le(b, 28) & 0x3fff };
    }
    if (chunk === 'VP8L' && b[20] === 0x2f) {
      const bits = (b[21] | (b[22] << 8) | (b[23] << 16) | (b[24] << 24)) >>> 0;
      return { ext: 'webp', w: (bits & 0x3fff) + 1, h: ((bits >>> 14) & 0x3fff) + 1 };
    }
    if (chunk === 'VP8X') return { ext: 'webp', w: u24le(b, 24) + 1, h: u24le(b, 27) + 1 };
    return null;
  }
  return null;
}

/** The request body as text, read up to `max` characters (a larger body is never buffered whole). */
async function readCapped(request, max) {
  const len = Number(request.headers.get('Content-Length') || 0);
  if (len > max) return null;
  if (!request.body) return '';
  const reader = request.body.getReader();
  const dec = new TextDecoder();
  let text = '';
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    text += dec.decode(value, { stream: true });
    if (text.length > max) {
      try { await reader.cancel(); } catch { /* already closed */ }
      return null;
    }
  }
  return text + dec.decode();
}

function decodeB64(s) {
  const clean = String(s).replace(/^data:image\/[a-z0-9.+-]{1,20};base64,/i, '').replace(/\s+/g, '');
  if (!clean || clean.length % 4 === 1 || !/^[A-Za-z0-9+/]+={0,2}$/.test(clean)) return null;
  try {
    const bin = atob(clean);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  } catch {
    return null;
  }
}

async function sha256HexBytes(bytes) {
  const d = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  return [...d].map((x) => x.toString(16).padStart(2, '0')).join('');
}

const SQL_EMP_LOGO = 'SELECT id, name, name_norm, logo_key FROM employers WHERE id = ?1 AND site = ?2';
const SQL_SET_LOGO = 'UPDATE employers SET logo_key = ?1, updated_at = ?2 WHERE id = ?3 AND site = ?4';
const storeReady = (env) => Boolean(env.CVS && typeof env.CVS.put === 'function');

async function writeLogo(env, statements) {
  try {
    await env.DB.batch(statements);
    return true;
  } catch (e) {
    console.error('logo: database write failed', e && e.name ? e.name : 'Error');
    return false;
  }
}

/**
 * Check the bytes, store them in R2 and make them the logo of `emp` (a row of SQL_EMP_LOGO): the one path for staff
 * and employers. `by` ('employer') is added to the audit detail. {ok, key, w, h, previous} or {ok: false, code, status, more}.
 */
async function storeLogo({ env, site, now, actor, requestId, by, allow }, emp, bytes) {
  const no = (code, status, more = {}) => ({ ok: false, code, status, more });
  if (bytes.length > LOGO_MAX_BYTES) return no('logo_too_large', 400);
  const img = sniffImage(bytes);
  if (!img) return no('unsupported_image', 400);
  if (!(img.w >= LOGO_MIN_SIDE && img.h >= LOGO_MIN_SIDE && img.w <= LOGO_MAX_SIDE && img.h <= LOGO_MAX_SIDE)) {
    return no('invalid_dimensions', 400, { width: img.w, height: img.h, min: LOGO_MIN_SIDE, max: LOGO_MAX_SIDE });
  }
  if (allow && !(await allow())) return no('logo_daily_limit', 429); // asked last: only a file that would be stored counts
  const { id } = emp;
  const hash = (await sha256HexBytes(bytes)).slice(0, 16);
  const key = `${LOGO_PREFIX}${site}/${id}-${hash}-${img.w}x${img.h}.${img.ext}`;
  const type = TYPES[img.ext];
  const t = nowIso(now);
  try {
    await env.CVS.put(key, bytes, { httpMetadata: { contentType: type }, customMetadata: { employer_id: id, width: String(img.w), height: String(img.h), sha256: hash } });
  } catch (e) {
    console.error('logo: R2 put failed', e && e.name ? e.name : 'Error');
    return no('logo_store_unavailable', 503);
  }
  const previous = emp.logo_key || null;
  // The stored file is left alone on a failure: the write may have gone through, and the same file again converges.
  if (!(await writeLogo(env, [
    env.DB.prepare(SQL_SET_LOGO).bind(key, t, id, site),
    env.DB.prepare(SQL_AUDIT).bind(t, actor, 'employer.logo_set', 'employer', id, requestId,
      JSON.stringify({ key, previous, bytes: bytes.length, width: img.w, height: img.h, type, ...(by ? { by } : {}) })),
  ]))) return no('logo_store_unavailable', 503);
  return { ok: true, key, w: img.w, h: img.h, previous };
}

/** POST /api/admin/employers/<id>/logo (staff checked by the caller). */
export async function uploadLogo(ctx, rawId) {
  const { env, site, now, request, actor, idemKey } = ctx;
  let id;
  try { id = decodeURIComponent(rawId); } catch { return err('invalid_employer_id', 400); }
  if (!EMP_ID_RE.test(id) || id.includes('..') || !id.startsWith(`${site}:`)) return err('invalid_employer_id', 400);
  if (!storeReady(env)) return err('logo_store_unavailable', 503);
  const emp = await env.DB.prepare(SQL_EMP_LOGO).bind(id, site).first();
  if (!emp) return err('not_found', 404);

  const text = await readCapped(request, MAX_BODY_CHARS);
  if (text === null) return err('logo_too_large', 400);
  let body;
  try { body = JSON.parse(text || '{}'); } catch { return err('invalid_json', 400); }
  if (!body || typeof body !== 'object' || Array.isArray(body) || typeof body.image_b64 !== 'string') return json({ error: 'invalid_input', fields: ['image_b64'] }, 400);
  const bytes = decodeB64(body.image_b64);
  if (!bytes) return json({ error: 'invalid_input', fields: ['image_b64'] }, 400);
  const r = await storeLogo({ env, site, now, actor, requestId: idemKey }, emp, bytes);
  if (!r.ok) return json({ error: r.code, ...r.more }, r.status);
  const lg = r2Logo(site, r.key);
  return json({ status: 'stored', employer_id: id, logo_key: r.key, logo_url: `/assets/logos/${lg.logo}`, width: r.w, height: r.h, replaced: Boolean(r.previous && r.previous !== r.key) });
}

// ---------- the employer's own logo. `employerId` comes from the signed-in session's companies (accounts/routes.js
// logoPost), never from the request. ctx = {env, site, now, actor, requestId}.

/** {name, logo, uploaded}: what the board shows for the company now, and whether that is an uploaded logo. */
export async function ownLogo(env, site, employerId) {
  const emp = await env.DB.prepare(SQL_EMP_LOGO).bind(employerId, site).first();
  if (!emp) return null;
  return { name: emp.name, logo: employerLogo(site, '', emp.name_norm, emp.name, emp.logo_key), uploaded: Boolean(r2Logo(site, emp.logo_key)) };
}

/** Store `file` (the form's File) as the company's logo. {ok, url} or {ok: false, code, status}. */
export async function setOwnLogo(ctx, employerId, file) {
  const { env, site } = ctx;
  if (!storeReady(env)) return { ok: false, code: 'logo_store_unavailable', status: 503 };
  if (!file || typeof file !== 'object' || typeof file.arrayBuffer !== 'function' || !file.size) return { ok: false, code: 'logo_missing', status: 400 };
  if (file.size > LOGO_MAX_BYTES) return { ok: false, code: 'logo_too_large', status: 400 };
  const emp = await env.DB.prepare(SQL_EMP_LOGO).bind(employerId, site).first();
  if (!emp) return { ok: false, code: 'not_found', status: 404 };
  const r = await storeLogo({ ...ctx, by: 'employer' }, emp, new Uint8Array(await file.arrayBuffer()));
  return r.ok ? { ok: true, url: `/assets/logos/${r2Logo(site, r.key).logo}` } : r;
}

/**
 * Take the uploaded logo off the company: the board shows what it showed before any upload. The file stays in the
 * private bucket (as after a replace; serveLogo only serves a current logo). No uploaded logo = nothing written.
 */
export async function removeOwnLogo(ctx, employerId) {
  const { env, site, now, actor, requestId } = ctx;
  const emp = await env.DB.prepare(SQL_EMP_LOGO).bind(employerId, site).first();
  if (!emp) return { ok: false, code: 'not_found', status: 404 };
  if (!r2Logo(site, emp.logo_key)) return { ok: true, removed: false };
  const t = nowIso(now);
  if (!(await writeLogo(env, [
    env.DB.prepare(SQL_SET_LOGO).bind(null, t, employerId, site),
    env.DB.prepare(SQL_AUDIT).bind(t, actor, 'employer.logo_removed', 'employer', employerId, requestId, JSON.stringify({ previous: emp.logo_key, by: 'employer' })),
  ]))) return { ok: false, code: 'logo_store_unavailable', status: 503 };
  return { ok: true, removed: true };
}

/** GET /api/admin/employer-logos?q= : companies on this site by name, with their current uploaded logo (the replace UI). */
export async function listEmployerLogos(ctx) {
  const { env, site, request } = ctx;
  const q = (new URL(request.url).searchParams.get('q') || '').trim().slice(0, 80);
  if (q.length < 2) return json({ employers: [] });
  const like = `%${q.toLowerCase().replace(/[%_\\]/g, (c) => `\\${c}`)}%`;
  const { results } = await env.DB.prepare(
    `SELECT id, name, logo_key FROM employers WHERE site = ?1 AND ${lowerSql('name', like)} LIKE ?2 ESCAPE '\\' ORDER BY name LIMIT 20`,
  ).bind(site, like).all();
  return json({
    employers: (results || []).map((r) => {
      const lg = r2Logo(site, r.logo_key);
      return { id: r.id, name: r.name, logo_url: lg ? `/assets/logos/${lg.logo}` : null };
    }),
  });
}

export const isLogoServePath = (path) => path.startsWith('/assets/logos/r2/');

const notFound = () => new Response('Not found', { status: 404, headers: { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' } });

/** GET|HEAD /assets/logos/r2/... on the edition `site`. */
export async function serveLogo(request, env, site, rawPath) {
  if (request.method !== 'GET' && request.method !== 'HEAD') return err('method_not_allowed', 405);
  let path;
  try { path = decodeURIComponent(rawPath); } catch { return notFound(); }
  if (path.includes('..') || path.includes('\\') || path.includes('//')) return notFound();
  const m = SERVE_RE.exec(path);
  if (!m || m[1] !== site) return notFound();
  const key = `${LOGO_PREFIX}${path.slice('/assets/logos/r2/'.length)}`;
  const p = parseLogoKey(key);
  if (!p || p.site !== site) return notFound();
  const emp = await env.DB.prepare('SELECT logo_key FROM employers WHERE id = ?1 AND site = ?2').bind(p.employerId, site).first();
  if (!emp || !emp.logo_key) return notFound();
  if (emp.logo_key !== key) {
    // a page cached before a replace asks for the old file: send it to the current one (short cache: it can change again)
    const cur = r2Logo(site, emp.logo_key);
    if (!cur) return notFound();
    return new Response(null, { status: 302, headers: { Location: `/assets/logos/${cur.logo}`, 'Cache-Control': 'public, max-age=60' } });
  }
  if (!env.CVS || typeof env.CVS.get !== 'function') return notFound();
  const obj = await env.CVS.get(key);
  if (!obj) return notFound();
  const stored = obj.httpMetadata && obj.httpMetadata.contentType;
  const type = Object.values(TYPES).includes(stored) ? stored : TYPES[p.ext];
  const headers = {
    'Content-Type': type,
    'X-Content-Type-Options': 'nosniff',
    'Cache-Control': 'public, max-age=31536000, immutable',
    'Content-Disposition': 'inline',
  };
  if (request.method === 'HEAD') return new Response(null, { status: 200, headers });
  const buf = obj.body ? obj.body : await obj.arrayBuffer();
  return new Response(buf, { status: 200, headers });
}
