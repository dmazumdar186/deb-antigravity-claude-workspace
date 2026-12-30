// F5 (29 Dec 2026): upload, replace, remove and download of a job's description file (storage: ../job_file.js).
//   POST /api/{admin,employer}/jobs/<id>/file          the file itself as the body (application/octet-stream)
//   POST /api/{admin,employer}/jobs/<id>/file/remove   JSON {}
//   GET  /api/{admin,employer}/jobs/<id>/file          the owner's or staff's download, also when the job is not live
//   GET  /api/{admin,employer}/jobs/<id>/file/info     {file: {label, size} | null} for the job form
//   GET  /api/jobs/<id>/file                           public download, only while the job is live
// The callers (index.js admin, routes/employer.js) have checked sign-in, ownership, Origin, content type and
// Idempotency-Key. The type is decided by the file's first bytes (as for CVs), never by its name or the browser's claim.
// Files are not virus scanned; they are only ever sent as a download, never shown inside the site.
import { err, json, nowIso } from '../util.js';
import { safeParam, sniffCv } from '../validate.js';
import { isLive } from '../live.js';
import { describeJobFile, JOB_FILE_MAX_BYTES, jobFileInfo, jobFileKey, jobFileName } from '../job_file.js';
import { parseJobId, SQL_AUDIT, twinIdOf } from './admin.js';

export const JOB_FILE_PATH = /^\/api\/(?:admin|employer)\/jobs\/([^/]+)\/file(?:\/(info|remove))?$/;
export const PUBLIC_JOB_FILE_PATH = /^\/api\/jobs\/([^/]+)\/file$/;

/** The content type a write must carry: raw bytes for the upload, JSON for every other write. Neither can be sent
 * from another site without a CORS preflight, which these paths never answer. */
export const writeContentType = (method, path) => {
  const m = JOB_FILE_PATH.exec(path);
  return method === 'POST' && m && !m[2] ? 'application/octet-stream' : 'application/json';
};

// The version step is what makes the cached public page of the job go stale (edge_cache.js VERSION_SQL).
const SQL_TOUCH = 'UPDATE jobs SET version = version + 1, updated_at = ?2 WHERE id = ?1';

/** The request body as bytes, or null when it is larger than `max` (never buffered whole). */
export async function readBytes(request, max) {
  if (Number(request.headers.get('Content-Length') || 0) > max) return null;
  if (!request.body) return new Uint8Array(0);
  const reader = request.body.getReader();
  const parts = [];
  let n = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    n += value.length;
    if (n > max) {
      try { await reader.cancel(); } catch { /* already closed */ }
      return null;
    }
    parts.push(value);
  }
  const out = new Uint8Array(n);
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

const view = (f) => (f ? { label: f.label, size: f.size } : null);
const storeDown = (e) => {
  console.error('job file: store failed', e && e.name ? e.name : 'Error');
  return err('file_store_unavailable', 503);
};

/** Upload (remove = false) or remove. opts.employer: only this job; staff also write the cross-posted copy. */
async function writeFile(ctx, id, remove, opts) {
  const { env, now, request, actor, idemKey } = ctx;
  const db = env.DB;
  const action = remove ? 'job.file_remove' : 'job.file_set';
  const current = () => db.prepare('SELECT version FROM jobs WHERE id = ?1').bind(id).first();
  const row = await current();
  if (!row) return err('not_found', 404);
  const prior = await db.prepare('SELECT entity_id FROM audit_log WHERE request_id = ?1 AND action = ?2 AND entity_id = ?3').bind(idemKey, action, id).first();
  if (prior) {
    try { return json({ id, version: row.version, file: view(await jobFileInfo(env, id)), replayed: true }); } catch (e) { return storeDown(e); }
  }
  let bytes = null;
  let kind = null;
  if (!remove) {
    bytes = await readBytes(request, JOB_FILE_MAX_BYTES);
    if (bytes === null) return err('file_too_large', 413);
    if (!bytes.length) return err('file_empty', 400);
    kind = sniffCv(bytes);
    if (!kind) return err('unsupported_file', 400);
  }
  const ids = [id];
  const tid = opts.employer ? null : twinIdOf(id);
  if (tid && (await db.prepare('SELECT 1 AS x FROM jobs WHERE id = ?1').bind(tid).first())) ids.push(tid);
  const t = nowIso(now);
  const detail = JSON.stringify(remove ? { ids } : { ids, ext: kind.ext, size: bytes.length });
  // The attempt is on record before the file changes: a database failure afterwards can never leave a change without a trace.
  try {
    await db.batch(ids.map((x) => db.prepare(SQL_AUDIT).bind(t, actor, `${action}_attempt`, 'job', x, idemKey, detail)));
  } catch (e) {
    return storeDown(e);
  }
  try {
    for (const x of ids) {
      if (remove) await env.CVS.delete(jobFileKey(x));
      else await env.CVS.put(jobFileKey(x), bytes, { httpMetadata: { contentType: kind.type } });
    }
  } catch (e) {
    return storeDown(e); // a retry writes the same keys again
  }
  try {
    await db.batch(ids.flatMap((x) => [
      db.prepare(SQL_TOUCH).bind(x, t),
      db.prepare(SQL_AUDIT).bind(t, actor, action, 'job', x, idemKey, detail),
    ]));
  } catch (e) {
    return storeDown(e); // the same request sent again completes the record
  }
  const saved = remove ? null : describeJobFile({ httpMetadata: { contentType: kind.type }, size: bytes.length });
  return json({ id, version: (await current()).version, file: view(saved) });
}

async function download(obj, title, head) {
  const f = describeJobFile(obj);
  if (!f) return null;
  return new Response(head ? null : obj.body || (await obj.arrayBuffer()), {
    status: 200,
    headers: {
      'Content-Type': f.type,
      'Content-Disposition': `attachment; filename="${jobFileName(title, f.ext)}"`,
      'X-Content-Type-Options': 'nosniff',
      'X-Robots-Tag': 'noindex',
      'Cache-Control': 'no-store',
    },
  });
}

/**
 * The signed-in routes. `scope(id)` answers {ok} or {ok: false, res} (employer: the job is their company's own).
 * Staff may name a job of either board, as in the staff create form; an employer only one of this board.
 */
export async function jobFileRoute(ctx, path, { employer, scope }) {
  const m = JOB_FILE_PATH.exec(path);
  if (!m) return null;
  const { env, site, request } = ctx;
  const read = request.method === 'GET';
  if (read ? m[2] === 'remove' : request.method !== 'POST' || m[2] === 'info') return err('method_not_allowed', 405);
  const raw = safeParam(m[1]);
  const p = parseJobId(m[1], !employer && raw.ok ? raw.value.slice(0, 2) : site);
  if (!p.ok) return p.res;
  const s = await scope(p.id);
  if (!s.ok) return s.res;
  if (!env.CVS) return err('file_store_unavailable', 503);
  if (!read) return writeFile(ctx, p.id, m[2] === 'remove', { employer });
  const job = await env.DB.prepare('SELECT title FROM jobs WHERE id = ?1').bind(p.id).first();
  if (!job) return err('not_found', 404);
  try {
    if (m[2] === 'info') return json({ file: view(await jobFileInfo(env, p.id)) });
    return (await download(await env.CVS.get(jobFileKey(p.id)), job.title, false)) || err('not_found', 404);
  } catch (e) {
    return storeDown(e);
  }
}

const gone = (status, text) => new Response(text, {
  status, headers: { 'Content-Type': 'text/plain; charset=utf-8', 'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex' },
});

/** GET|HEAD /api/jobs/<id>/file: only while the job is live on this board. Anything else is one plain 404, so a draft
 * or closed job does not reveal that it has a file. */
export async function publicJobFile({ env, site, now, request }, rawId) {
  const none = () => gone(404, 'This file is not available.');
  const id = safeParam(rawId);
  if (!id.ok || !id.value.startsWith(`${site}:`) || !env.CVS) return none();
  const job = await env.DB.prepare('SELECT title, status, closing_at FROM jobs WHERE id = ?1 AND site = ?2').bind(id.value, site).first();
  if (!job || !isLive(job, nowIso(now))) return none();
  const head = request.method === 'HEAD';
  try {
    const obj = await (head ? env.CVS.head(jobFileKey(id.value)) : env.CVS.get(jobFileKey(id.value)));
    return (await download(obj, job.title, head)) || none();
  } catch (e) {
    console.error('job file: store failed', e && e.name ? e.name : 'Error');
    return gone(503, 'This file cannot be downloaded just now. Please try again in a few minutes.');
  }
}
