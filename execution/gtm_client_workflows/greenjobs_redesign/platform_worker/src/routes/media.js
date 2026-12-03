// B5.5 media (Keith Molony, 3 Dec 2026): employer logos and job documents, stored in R2 (binding MEDIA) under media/.
//   Logos (item 2): PNG / JPEG / WebP only, sniffed by magic bytes (never the file name or the client's type), <= 512 KB,
//     <= 4000 px a side. SVG is refused outright (script and external references; no sanitiser is trusted with it).
//     Key media/logo/<site>/<24 hex>-<w>x<h>.<ext> (content hash: re-uploading the same file is a no-op); the pixel size
//     rides in the key, so a page renders the image at its own aspect without another lookup. employers.logo_key holds
//     it; every logo on the boards prefers it over the captured static map (render/brand.js stays the fallback).
//   Documents (item 8): PDF / DOC / DOCX (validate.sniffCv), <= 5 MB, at most 5 active per job, job_attachments rows
//     (migration 0015). Linked on the job page while the job is live; served as a download (Content-Disposition
//     attachment, sandbox CSP, nosniff), never rendered inline.
// Who may write: staff for any employer / job of the board (index.js admin()); an employer only for its own employer
// rows and jobs (routes/employer.js checks scope BEFORE calling here). Uploads are raw bytes
// (Content-Type: application/octet-stream) with the same same-origin Origin + Idempotency-Key as every console write:
// a cross-site form cannot send that content type without a CORS preflight, which the Worker never grants.
// GET /api/media/<logo|att>/<site>/<file>: public, no auth; a document only while its row is active and its job live.

import { err, json, nowIso, sha256Hex, SECURITY_HEADERS } from '../util.js';
import { cleanText, sniffCv } from '../validate.js';
import { isLive } from '../live.js';
import { SQL_AUDIT } from './admin.js';

export const LOGO_MAX_BYTES = 512 * 1024;
export const DOC_MAX_BYTES = 5 * 1024 * 1024;
export const DOCS_PER_JOB = 5;
const LOGO_MAX_PX = 4000;
export const MEDIA_GET = /^\/api\/media\/(logo|att)\/(ie|uk)\/([a-f0-9]{24}(?:-\d{1,4}x\d{1,4})?\.(?:png|jpg|webp|pdf|doc|docx))$/;
const IMG_TYPES = { png: 'image/png', jpg: 'image/jpeg', webp: 'image/webp' };
const DOC_TYPES = { pdf: 'application/pdf', doc: 'application/msword', docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' };

const u16be = (b, i) => (b[i] << 8) | b[i + 1];
const u16le = (b, i) => b[i] | (b[i + 1] << 8);
const u32be = (b, i) => ((b[i] << 24) >>> 0) + (b[i + 1] << 16) + (b[i + 2] << 8) + b[i + 3];

/** {ext, type, w, h} for a PNG / JPEG / WebP image (magic bytes + header size), else null (SVG, GIF, anything else). */
export function sniffImage(bytes) {
  const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  if (b.length >= 24 && b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4e && b[3] === 0x47 && b[12] === 0x49 && b[13] === 0x48 && b[14] === 0x44 && b[15] === 0x52) {
    return { ext: 'png', type: IMG_TYPES.png, w: u32be(b, 16), h: u32be(b, 20) };
  }
  if (b.length >= 4 && b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) {
    let i = 2;
    while (i + 9 < b.length) {
      if (b[i] !== 0xff) return null;
      const m = b[i + 1];
      if (m === 0xd8 || (m >= 0xd0 && m <= 0xd7) || m === 0x01) { i += 2; continue; }
      const len = u16be(b, i + 2);
      if ((m >= 0xc0 && m <= 0xc3) || (m >= 0xc5 && m <= 0xc7) || (m >= 0xc9 && m <= 0xcb) || (m >= 0xcd && m <= 0xcf)) {
        return { ext: 'jpg', type: IMG_TYPES.jpg, w: u16be(b, i + 7), h: u16be(b, i + 5) };
      }
      if (len < 2) return null;
      i += 2 + len;
    }
    return null;
  }
  if (b.length >= 30 && String.fromCharCode(...b.slice(0, 4)) === 'RIFF' && String.fromCharCode(...b.slice(8, 12)) === 'WEBP') {
    const chunk = String.fromCharCode(...b.slice(12, 16));
    if (chunk === 'VP8X') return { ext: 'webp', type: IMG_TYPES.webp, w: 1 + (b[24] | (b[25] << 8) | (b[26] << 16)), h: 1 + (b[27] | (b[28] << 8) | (b[29] << 16)) };
    if (chunk === 'VP8 ' && b[23] === 0x9d && b[24] === 0x01 && b[25] === 0x2a) return { ext: 'webp', type: IMG_TYPES.webp, w: u16le(b, 26) & 0x3fff, h: u16le(b, 28) & 0x3fff };
    if (chunk === 'VP8L' && b[20] === 0x2f) {
      const bits = b[21] | (b[22] << 8) | (b[23] << 16) | (b[24] << 24);
      return { ext: 'webp', type: IMG_TYPES.webp, w: (bits & 0x3fff) + 1, h: ((bits >>> 14) & 0x3fff) + 1 };
    }
    return null;
  }
  return null;
}

/** The pixel size carried in a logo key ('' / 0 when absent). */
export function logoDims(key) {
  const m = /-(\d{1,4})x(\d{1,4})\.[a-z]+$/.exec(String(key || ''));
  return m ? [Number(m[1]), Number(m[2])] : [0, 0];
}
/** Public URL path of a stored media key (media/logo/ie/x.png -> /api/media/logo/ie/x.png); '' for anything else. */
export function mediaUrl(key) {
  const k = String(key || '');
  return /^media\/(logo|att)\/(ie|uk)\/[a-f0-9]{24}(-\d{1,4}x\d{1,4})?\.(png|jpg|webp|pdf|doc|docx)$/.test(k) ? `/api/${k}` : '';
}

const hex = (buf) => [...new Uint8Array(buf)].map((x) => x.toString(16).padStart(2, '0')).join('');

/** Read a raw upload: {ok, bytes} or {ok:false, res}. Bounded by Content-Length AND the bytes actually read. */
export async function readUpload(request, max) {
  const ct = (request.headers.get('Content-Type') || '').toLowerCase();
  if (!ct.startsWith('application/octet-stream')) return { ok: false, res: err('unsupported_media_type', 415) };
  const len = Number(request.headers.get('Content-Length') || 0);
  if (len > max) return { ok: false, res: err('file_too_large', 413) };
  const bytes = new Uint8Array(await request.arrayBuffer());
  if (bytes.length > max) return { ok: false, res: err('file_too_large', 413) };
  if (!bytes.length) return { ok: false, res: err('empty_file', 400) };
  return { ok: true, bytes };
}

function store(env) {
  return env.MEDIA && typeof env.MEDIA.put === 'function' ? env.MEDIA : null;
}

const audit = (db, { ts, actor, action, entity, id, idemKey, detail }) => db.prepare(SQL_AUDIT).bind(ts, actor, action, entity, id, idemKey, JSON.stringify(detail));

/** POST .../logo: set an employer's logo. ctx {env, site, now, actor, idemKey, request}; employerId already in scope. */
export async function uploadLogo(ctx, employerId) {
  const { env, site, now, actor, idemKey } = ctx;
  const r2 = store(env);
  if (!r2) return err('media_unavailable', 503);
  const emp = await env.DB.prepare('SELECT id, logo_key FROM employers WHERE id = ?1 AND site = ?2').bind(employerId, site).first();
  if (!emp) return err('not_found', 404);
  const up = await readUpload(ctx.request, LOGO_MAX_BYTES);
  if (!up.ok) return up.res;
  const img = sniffImage(up.bytes);
  if (!img) return json({ error: 'invalid_file_type', allowed: ['png', 'jpg', 'webp'] }, 415);
  if (!img.w || !img.h || img.w > LOGO_MAX_PX || img.h > LOGO_MAX_PX) return json({ error: 'invalid_image_size', max_px: LOGO_MAX_PX }, 400);
  const sha = hex(await crypto.subtle.digest('SHA-256', up.bytes));
  const key = `media/logo/${site}/${sha.slice(0, 24)}-${img.w}x${img.h}.${img.ext}`;
  if (emp.logo_key !== key) {
    await r2.put(key, up.bytes, { httpMetadata: { contentType: img.type }, customMetadata: { sha256: sha } });
    const ts = nowIso(now);
    await env.DB.batch([
      env.DB.prepare('UPDATE employers SET logo_key = ?1, updated_at = ?2 WHERE id = ?3 AND site = ?4').bind(key, ts, employerId, site),
      audit(env.DB, { ts, actor, action: 'employer.logo', entity: 'employer', id: employerId, idemKey, detail: { fields: ['logo_key'], bytes: up.bytes.length } }),
    ]);
  }
  return json({ employer_id: employerId, logo_key: key, url: mediaUrl(key), w: img.w, h: img.h }, 200);
}

/** Remove an employer's uploaded logo (the static captured logo, if any, shows again). Idempotent. */
export async function removeLogo(ctx, employerId) {
  const { env, site, now, actor, idemKey } = ctx;
  const ts = nowIso(now);
  const res = await env.DB.batch([
    env.DB.prepare('UPDATE employers SET logo_key = NULL, updated_at = ?1 WHERE id = ?2 AND site = ?3 AND logo_key IS NOT NULL').bind(ts, employerId, site),
  ]);
  if ((res[0].meta?.changes ?? 0) > 0) await audit(env.DB, { ts, actor, action: 'employer.logo_remove', entity: 'employer', id: employerId, idemKey, detail: { fields: ['logo_key'] } }).run();
  return json({ employer_id: employerId, logo_key: null }, 200);
}

/** A display-safe file name ending in the sniffed extension. */
export function safeFilename(raw, ext) {
  const c = cleanText(raw, { max: 120, required: false });
  let base = c.ok && c.value ? c.value.replace(/[^A-Za-z0-9 ._()-]/g, '_').replace(/^[._ ]+/, '').slice(0, 100) : '';
  base = base.replace(/\.(pdf|docx?|png|jpe?g|webp)$/i, '');
  return `${base || 'document'}.${ext}`;
}

/** Active documents of a job, oldest first: [{id, filename, bytes, url, content_type}]. */
export async function listAttachments(env, jobId) {
  const { results } = await env.DB.prepare(
    "SELECT id, filename, bytes, r2_key, content_type FROM job_attachments WHERE job_id = ?1 AND status = 'active' ORDER BY created_at, id LIMIT 20",
  ).bind(jobId).all();
  return (results || []).map((r) => ({ id: r.id, filename: r.filename, bytes: r.bytes, content_type: r.content_type, url: mediaUrl(r.r2_key) }));
}

/** POST .../attachments?filename=: add a document to a job (job already in scope). Same file twice = the same row. */
export async function uploadAttachment(ctx, jobId) {
  const { env, site, now, actor, idemKey } = ctx;
  const r2 = store(env);
  if (!r2) return err('media_unavailable', 503);
  const job = await env.DB.prepare('SELECT id FROM jobs WHERE id = ?1 AND site = ?2').bind(jobId, site).first();
  if (!job) return err('not_found', 404);
  const up = await readUpload(ctx.request, DOC_MAX_BYTES);
  if (!up.ok) return up.res;
  const kind = sniffCv(up.bytes);
  if (!kind) return json({ error: 'invalid_file_type', allowed: ['pdf', 'doc', 'docx'] }, 415);
  const sha = hex(await crypto.subtle.digest('SHA-256', up.bytes));
  const ref = (await sha256Hex(`${jobId}|${sha}`)).slice(0, 24);
  const id = `${site}:att:${ref}`;
  const key = `media/att/${site}/${ref}.${kind.ext}`;
  const prior = await env.DB.prepare("SELECT status FROM job_attachments WHERE id = ?1").bind(id).first();
  if (!(prior && prior.status === 'active')) {
    const n = await env.DB.prepare("SELECT COUNT(*) AS n FROM job_attachments WHERE job_id = ?1 AND status = 'active'").bind(jobId).first('n');
    if (Number(n) >= DOCS_PER_JOB) return json({ error: 'too_many_documents', max: DOCS_PER_JOB }, 409);
  }
  const filename = safeFilename(new URL(ctx.request.url).searchParams.get('filename'), kind.ext);
  await r2.put(key, up.bytes, { httpMetadata: { contentType: DOC_TYPES[kind.ext] }, customMetadata: { sha256: sha } });
  const ts = nowIso(now);
  await env.DB.batch([
    env.DB.prepare(`INSERT INTO job_attachments (id, job_id, site, r2_key, filename, content_type, bytes, sha256, status, created_by, created_at, updated_at)
      VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, 'active', ?9, ?10, ?10)
      ON CONFLICT (id) DO UPDATE SET status = 'active', filename = excluded.filename, updated_at = excluded.updated_at`)
      .bind(id, jobId, site, key, filename, DOC_TYPES[kind.ext], up.bytes.length, sha, actor, ts),
    audit(env.DB, { ts, actor, action: 'job.attachment_add', entity: 'job', id: jobId, idemKey, detail: { attachment: id, bytes: up.bytes.length } }),
  ]);
  return json({ id, job_id: jobId, filename, bytes: up.bytes.length, url: mediaUrl(key) }, prior && prior.status === 'active' ? 200 : 201);
}

/** Remove (hide) one document of a job. Idempotent; the R2 object stays (restorable), the link goes. */
export async function removeAttachment(ctx, jobId, attId) {
  const { env, site, now, actor, idemKey } = ctx;
  if (!/^(ie|uk):att:[a-f0-9]{24}$/.test(String(attId))) return err('invalid_id', 400);
  const ts = nowIso(now);
  const res = await env.DB.prepare("UPDATE job_attachments SET status = 'removed', updated_at = ?1 WHERE id = ?2 AND job_id = ?3 AND site = ?4 AND status = 'active'")
    .bind(ts, attId, jobId, site).run();
  const row = await env.DB.prepare('SELECT id FROM job_attachments WHERE id = ?1 AND job_id = ?2 AND site = ?3').bind(attId, jobId, site).first();
  if (!row) return err('not_found', 404);
  if ((res.meta?.changes ?? 0) > 0) await audit(env.DB, { ts, actor, action: 'job.attachment_remove', entity: 'job', id: jobId, idemKey, detail: { attachment: attId } }).run();
  return json({ id: attId, status: 'removed' }, 200);
}

/** GET /api/media/...: the public read. Logos: any stored key. Documents: active row of a live job only. */
export async function mediaGet(request, env, now) {
  if (request.method !== 'GET' && request.method !== 'HEAD') return err('method_not_allowed', 405);
  const m = MEDIA_GET.exec(new URL(request.url).pathname);
  if (!m) return err('not_found', 404);
  const [, kind, site, file] = m;
  const key = `media/${kind}/${site}/${file}`;
  const ext = file.split('.').pop();
  let type;
  let disposition = null;
  if (kind === 'logo') {
    type = IMG_TYPES[ext];
    if (!type) return err('not_found', 404);
  } else {
    type = DOC_TYPES[ext];
    const row = await env.DB.prepare(`SELECT a.filename, a.content_type, j.status, j.closing_at FROM job_attachments a JOIN jobs j ON j.id = a.job_id
      WHERE a.r2_key = ?1 AND a.site = ?2 AND a.status = 'active' LIMIT 1`).bind(key, site).first();
    if (!type || !row || !isLive(row, nowIso(now))) return err('not_found', 404);
    type = row.content_type;
    disposition = `attachment; filename="${String(row.filename).replace(/["\\\r\n]/g, '_')}"`;
  }
  const r2 = store(env);
  const obj = r2 ? await r2.get(key) : null;
  if (!obj) return err('not_found', 404);
  const headers = {
    ...SECURITY_HEADERS, 'Content-Type': type, 'Content-Security-Policy': "default-src 'none'; sandbox", 'Cross-Origin-Resource-Policy': 'same-site',
    'Cache-Control': kind === 'logo' ? 'public, max-age=86400, immutable' : 'public, max-age=60, s-maxage=300',
  };
  if (disposition) headers['Content-Disposition'] = disposition;
  return new Response(request.method === 'HEAD' ? null : await obj.arrayBuffer(), { status: 200, headers });
}
