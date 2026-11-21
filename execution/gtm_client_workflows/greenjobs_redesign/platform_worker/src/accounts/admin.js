// Staff side of accounts (behind Cloudflare Access + the Worker's own JWT check, index.js admin()).
//   GET  /admin/accounts, /admin/accounts.js        recovery console (staff)
//   GET  /api/admin/accounts?q=                     look up by email or "site:kind:source_id" (staff)
//   POST /api/admin/accounts/recover                {account_id, ticket, kind: email|cv|other, new_email?} (staff):
//        opens a recovery ticket (audit-logged). kind "email": a sign-in link goes to new_email; the account moves to
//        that address only when its holder opens it (verified). Dead or absent emails end up here.
//   GET  /api/admin/accounts/cv-manifest?after=     {cvs:[{account_id, version, key, sha256, present, stored_sha256}]}
//        (staff or the allow-listed service token): the reconciliation gate's view of the CV store.
//   POST /api/admin/accounts/smoke-link             {email} (service token, STAGING ONLY: ACCOUNT_DEBUG_HOOK="1" and
//        the dry-run pins): returns a sign-in token for a synthetic @example.com account so the smoke can sign in.
// Writes carry index.js admin()'s CSRF (same-origin Origin), JSON body and Idempotency-Key.

import { readJson, SQL_AUDIT } from '../routes/admin.js';
import { err, json, nowIso, sha256Hex, SECURITY_HEADERS, CONSOLE_CSP, uuidFromSeed } from '../util.js';
import { isValidEmail, normEmail } from '../validate.js';
import { accountKey, accountOrigin, cvStore, issueToken, signInEmail } from './core.js';
import * as Q from '../sql_0003.js';

const TICKET_RE = /^[A-Za-z0-9._#-]{3,64}$/;
const ACCT_RE = /^acct:[0-9a-f]{24}$/;
const SRC_RE = /^(ie|uk):(candidate|employer):([A-Za-z0-9_.-]{1,40})$/;
const PAGE = 50;

export const SMOKE_LINK_PATH = '/api/admin/accounts/smoke-link';
export const CV_MANIFEST_PATH = '/api/admin/accounts/cv-manifest';

/** The staging-only hook is on only with the flag AND the dry-run mail pins (never on a live-mail environment). */
export function debugHookOn(env) {
  return env.ACCOUNT_DEBUG_HOOK === '1' && env.DRY_RUN === '1' && (env.MAIL_PROVIDER || 'none') === 'none' && !env.LIVE_CONFIRM;
}

const mask = (e) => (e ? `${e[0]}***@${e.split('@')[1] || ''}` : null);

async function view(db, id) {
  const a = await db.prepare('SELECT id, email_norm, status, recovery_reason, first_name, last_name, last_sign_in_at, created_at FROM accounts WHERE id = ?1').bind(id).first();
  if (!a) return null;
  const sources = (await db.prepare('SELECT site, kind, source_id, employer_id, cv_filename IS NOT NULL AS has_cv_ref FROM account_sources WHERE account_id = ?1 ORDER BY site, kind').bind(id).all()).results;
  const recoveries = (await db.prepare('SELECT id, kind, ticket, status, new_email_norm, created_at, verified_at FROM account_recoveries WHERE account_id = ?1 ORDER BY created_at DESC LIMIT 20').bind(id).all()).results;
  return {
    id: a.id, email: a.email_norm, status: a.status, recovery_reason: a.recovery_reason,
    name: [a.first_name, a.last_name].filter(Boolean).join(' ') || null, last_sign_in_at: a.last_sign_in_at, sources,
    recoveries: recoveries.map((r) => ({ ...r, new_email_norm: mask(r.new_email_norm) })),
  };
}

export async function lookup(ctx) {
  const db = ctx.env.DB;
  const q = String(new URL(ctx.request.url).searchParams.get('q') || '').trim();
  let ids = [];
  if (ACCT_RE.test(q)) ids = [q];
  else if (SRC_RE.test(q)) {
    const [, site, kind, sid] = SRC_RE.exec(q);
    const r = await db.prepare('SELECT account_id FROM account_sources WHERE site = ?1 AND kind = ?2 AND source_id = ?3').bind(site, kind, sid).first();
    if (r) ids = [r.account_id];
  } else if (isValidEmail(q)) {
    const r = await db.prepare('SELECT id FROM accounts WHERE email_norm = ?1').bind(normEmail(q)).first();
    if (r) ids = [r.id];
  } else if (q === 'needs_recovery') {
    ids = (await db.prepare("SELECT id FROM accounts WHERE status = 'needs_recovery' ORDER BY id LIMIT 100").all()).results.map((r) => r.id);
  } else return err('invalid_query', 400);
  const out = [];
  for (const id of ids) {
    const v = await view(db, id);
    if (v) out.push(v);
  }
  return json({ accounts: out });
}

export async function recover(ctx, mailer) {
  const { env, now, actor, idemKey } = ctx;
  const db = env.DB;
  const rb = await readJson(ctx.request);
  if (!rb.ok) return rb.res;
  const b = rb.body;
  const bad = [];
  if (typeof b.account_id !== 'string' || !ACCT_RE.test(b.account_id)) bad.push('account_id');
  if (typeof b.ticket !== 'string' || !TICKET_RE.test(b.ticket)) bad.push('ticket');
  const kind = b.kind || (b.new_email ? 'email' : 'other');
  if (!['email', 'cv', 'other'].includes(kind)) bad.push('kind');
  if (kind === 'email' && (typeof b.new_email !== 'string' || !isValidEmail(b.new_email))) bad.push('new_email');
  if (bad.length) return json({ error: 'invalid_input', fields: bad }, 400);
  const acct = await db.prepare('SELECT id, status FROM accounts WHERE id = ?1').bind(b.account_id).first();
  if (!acct || acct.status === 'deleted') return err('not_found', 404);
  const newEmail = kind === 'email' ? normEmail(b.new_email) : null;
  if (newEmail) {
    const taken = await db.prepare("SELECT id FROM accounts WHERE email_norm = ?1 AND id <> ?2 AND status <> 'deleted'").bind(newEmail, acct.id).first();
    if (taken) return err('email_in_use', 409);
  }
  const id = `rcv:${await uuidFromSeed(`account.recover|${actor}|${idemKey}`)}`;
  const t = nowIso(now);
  const res = await db.batch([
    db.prepare(`INSERT INTO account_recoveries (id, account_id, kind, ticket, new_email_norm, status, requested_by, created_at, updated_at)
      VALUES (?1, ?2, ?3, ?4, ?5, 'pending', ?6, ?7, ?7) ON CONFLICT (id) DO NOTHING`).bind(id, acct.id, kind, b.ticket, newEmail, actor, t),
    db.prepare(SQL_AUDIT).bind(t, actor, 'account.recovery_open', 'account', acct.id, idemKey, JSON.stringify({ recovery_id: id, kind, ticket: b.ticket })),
  ]);
  const created = (res[0].meta?.changes ?? 0) > 0;
  let mail = null;
  if (newEmail && created) {
    if (!accountKey(env)) return err('auth_unavailable', 503);
    const tk = await issueToken(env, { email: newEmail, accountId: acct.id, site: ctx.site, now, purpose: 'recover', recoveryId: id });
    const link = `${accountOrigin(env, ctx.site, new URL(ctx.request.url))}/${ctx.site}/account/verify?t=${encodeURIComponent(tk.token)}`;
    mail = (await mailer.deliver(env, db, signInEmail(env, { to: newEmail, link, recover: true }), { idempotencyKey: `acct-recover:${id}`, now })).status;
  }
  return json({ recovery_id: id, status: 'pending', kind, mail, replayed: !created }, created ? 201 : 200);
}

/** Called when the holder opens a recovery link: the account moves to the verified address (and its employer users). */
export async function recoverVerified(env, recoveryId, accountId, now) {
  const db = env.DB;
  const r = await db.prepare("SELECT id, account_id, new_email_norm, ticket FROM account_recoveries WHERE id = ?1 AND account_id = ?2 AND kind = 'email' AND status = 'pending'")
    .bind(recoveryId, accountId).first();
  if (!r || !r.new_email_norm) return { ok: false, code: 'link_invalid' };
  const taken = await db.prepare("SELECT id FROM accounts WHERE email_norm = ?1 AND id <> ?2 AND status <> 'deleted'").bind(r.new_email_norm, accountId).first();
  if (taken) return { ok: false, code: 'email_in_use' };
  const t = nowIso(now);
  const emps = (await db.prepare("SELECT employer_id FROM account_sources WHERE account_id = ?1 AND kind = 'employer' AND employer_id IS NOT NULL").bind(accountId).all()).results;
  const old = await db.prepare('SELECT email_norm FROM accounts WHERE id = ?1').bind(accountId).first();
  const stmts = [
    db.prepare("UPDATE accounts SET email_norm = ?2, status = 'active', recovery_reason = NULL, updated_at = ?3 WHERE id = ?1").bind(accountId, r.new_email_norm, t),
    db.prepare("UPDATE account_recoveries SET status = 'verified', verified_at = ?2, updated_at = ?2 WHERE id = ?1").bind(r.id, t),
    db.prepare("UPDATE account_recoveries SET status = 'cancelled', updated_at = ?3 WHERE account_id = ?1 AND kind = 'email' AND status = 'pending' AND id <> ?2").bind(accountId, r.id, t),
    db.prepare(SQL_AUDIT).bind(t, 'account', 'account.recovery_verified', 'account', accountId, `recover:${r.id}`, JSON.stringify({ recovery_id: r.id, ticket: r.ticket })),
  ];
  if (old && old.email_norm) stmts.push(db.prepare("UPDATE employer_accounts SET status = 'disabled', updated_at = ?2 WHERE email_norm = ?1").bind(old.email_norm, t));
  for (const e of emps) stmts.push(db.prepare(Q.EMPLOYER_ACCOUNT_UPSERT).bind(r.new_email_norm, e.employer_id, 'active', null, 'recovery', t));
  await db.batch(stmts);
  return { ok: true };
}

export async function cvManifest(ctx) {
  const { env } = ctx;
  const after = String(new URL(ctx.request.url).searchParams.get('after') || '');
  const { results } = await env.DB.prepare(`SELECT account_id, version, store_key, sha256, origin FROM account_cvs WHERE status = 'current' AND store_key > ?1
    ORDER BY store_key LIMIT ${PAGE}`).bind(after).all();
  const store = cvStore(env);
  const cvs = [];
  for (const r of results) {
    let present = false;
    let stored = null;
    if (store) {
      const bytes = await store.get(r.store_key);
      if (bytes) {
        present = true;
        stored = [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map((x) => x.toString(16).padStart(2, '0')).join('');
      }
    }
    cvs.push({ account_id: r.account_id, version: r.version, key: r.store_key, sha256: r.sha256, origin: r.origin, present, stored_sha256: stored });
  }
  return json({ cvs, store: store ? store.kind : null, next: results.length === PAGE ? results[results.length - 1].store_key : null });
}

export async function smokeLink(ctx) {
  const { env, now, site } = ctx;
  if (!debugHookOn(env)) return err('not_found', 404);
  if (!accountKey(env)) return err('auth_unavailable', 503);
  const rb = await readJson(ctx.request);
  if (!rb.ok) return rb.res;
  const email = typeof rb.body.email === 'string' ? normEmail(rb.body.email) : '';
  if (!isValidEmail(email) || !email.endsWith('@example.com')) return json({ error: 'invalid_input', fields: ['email'] }, 400); // synthetic only
  const a = await env.DB.prepare("SELECT id FROM accounts WHERE email_norm = ?1 AND status = 'active'").bind(email).first();
  if (!a) return err('not_found', 404);
  const tk = await issueToken(env, { email, accountId: a.id, site, now });
  if (tk.throttled) return err('rate_limited', 429);
  await env.DB.batch([env.DB.prepare(SQL_AUDIT).bind(nowIso(now), ctx.actor, 'account.smoke_link', 'account', a.id, ctx.idemKey, JSON.stringify({ hash: (await sha256Hex(tk.token)).slice(0, 12) }))]);
  return json({ token: tk.token, account_id: a.id }, 201);
}

// ---------- recovery console ----------

const HEADERS = { ...SECURITY_HEADERS, 'Content-Security-Policy': CONSOLE_CSP, 'Cache-Control': 'no-store' };

export function accountsConsoleHtml(site, email) {
  const e = (s) => String(s).replace(/[&<>"']/g, (ch) => `&#${ch.charCodeAt(0)};`);
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GreenJobs account recovery (${e(site)})</title><link rel="stylesheet" href="/admin/console.css"></head>
<body data-site="${e(site)}"><header><h1>Account recovery</h1><p>Site <strong>${e(site)}</strong> &middot; signed in as ${e(email)} &middot; <a href="/admin/">Posting console</a></p></header>
<main><section><h2>Find an account</h2><form id="find"><label>Email, account id, <code>ie:candidate:12345</code> or <code>needs_recovery</code> <input name="q" required maxlength="300"></label><button type="submit">Find</button></form>
<pre id="found" aria-live="polite"></pre></section>
<section><h2>Re-attach to a new verified email / open a ticket</h2><form id="recover">
<label>Account id <input name="account_id" required pattern="acct:[0-9a-f]{24}"></label>
<label>Ticket reference <input name="ticket" required maxlength="64" pattern="[A-Za-z0-9._#-]{3,64}"></label>
<label>Kind <select name="kind"><option value="email">New email address (verified by a link)</option><option value="cv">CV file missing</option><option value="other">Other</option></select></label>
<label>New email (kind email only) <input name="new_email" type="email" maxlength="254"></label>
<button type="submit">Open recovery</button></form><p id="result" role="status"></p>
<p>The account moves to the new address only when its holder opens the link sent there. Every step is in the audit log.</p></section></main>
<script src="/admin/accounts.js" defer></script></body></html>`, { status: 200, headers: { 'Content-Type': 'text/html; charset=utf-8', ...HEADERS } });
}

const JS = `(() => {
  const $ = (s) => document.querySelector(s);
  const uuid = () => crypto.randomUUID();
  $('#find').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const q = new FormData(ev.target).get('q');
    const r = await fetch('/api/admin/accounts?q=' + encodeURIComponent(q), { credentials: 'same-origin' });
    $('#found').textContent = JSON.stringify(await r.json(), null, 2);
  });
  $('#recover').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target);
    const body = { account_id: f.get('account_id'), ticket: f.get('ticket'), kind: f.get('kind') };
    if (body.kind === 'email') body.new_email = f.get('new_email');
    const r = await fetch('/api/admin/accounts/recover', { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': uuid() }, body: JSON.stringify(body) });
    const j = await r.json();
    $('#result').textContent = r.ok ? 'Recovery ' + j.recovery_id + ' opened (' + j.kind + ')' + (j.mail ? ', link: ' + j.mail : '') : 'Not done: ' + (j.error || r.status);
  });
})();`;

export function accountsConsoleJs() {
  return new Response(JS, { status: 200, headers: { 'Content-Type': 'text/javascript; charset=utf-8', ...HEADERS } });
}
