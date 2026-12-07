// The one suppression gate for every mail the Worker sends (migration 0008 mail_suppression + 0004 list_suppression).
//   list mail (alerts, re-confirm, confirm, newsletter): listmail/core.js sendListMail calls blockedFor(channel) on the
//     built payload's recipients before anything is sent or dry-run recorded; a blocked mail is ledger 'skipped'.
//   every other mail (sign-in links, applications, ops alerts): mail.js deliver calls blockedFor('transactional'),
//     which honours scope 'all' only (a hard bounce): an unsubscribe stops list mail, never a sign-in link the holder
//     asked for (operator ruling: nobody loses access).
// Hash: sha256('gj-list|' + lower(trim(email))), the same as listmail/core.js emailHash and accounts_import.py.
// Fails CLOSED for list mail (a failed lookup = blocked) and OPEN for transactional mail (a lookup error must not stop
// an application or a sign-in; CLAUDE.md "fail loud on delivery").

import { sha256Hex } from '../util.js';

export const listHash = (email) => sha256Hex(`gj-list|${String(email).trim().toLowerCase()}`);

// list_suppression (0004) reasons that block each channel.
const LIST_REASONS = {
  alerts: ['alerts_unsubscribed'],
  reconfirm: ['alerts_unsubscribed', 'reconfirm_expired'],
  newsletter: ['newsletter_unsubscribed'],
  transactional: [],
};
// mail_suppression (0008) scopes that block each channel.
const SCOPES = {
  alerts: ['all', 'list', 'alerts'],
  reconfirm: ['all', 'list', 'alerts'],
  newsletter: ['all', 'list', 'newsletter'],
  transactional: ['all'],
};

/** Address in clear from a "Name <a@b>" or bare recipient. */
export function bareAddress(to) {
  const s = String(to || '');
  const m = s.match(/<([^<>\s]+)>\s*$/);
  return (m ? m[1] : s).trim().toLowerCase();
}

/**
 * true when any recipient is suppressed for this channel on this board. channel: alerts | reconfirm | newsletter |
 * transactional. site: 'ie' | 'uk' | null (null = any board, used by mail.js which has no board context).
 */
export async function blockedFor(db, site, recipients, channel) {
  const scopes = SCOPES[channel] || SCOPES.alerts;
  const reasons = LIST_REASONS[channel] || LIST_REASONS.alerts;
  const list = (Array.isArray(recipients) ? recipients : [recipients]).map(bareAddress).filter(Boolean);
  if (!list.length) return channel !== 'transactional';
  try {
    for (const addr of list) {
      const h = await listHash(addr);
      const sc = scopes.map((_, i) => `?${i + 3}`).join(',');
      const siteSql = site ? "site IN (?1, 'all')" : '?1 IS NULL';
      const hit = await db.prepare(`SELECT 1 AS x FROM mail_suppression WHERE ${siteSql} AND email_hash = ?2 AND scope IN (${sc}) LIMIT 1`)
        .bind(site || null, h, ...scopes).first();
      if (hit) return true;
      if (reasons.length && site) {
        const rs = reasons.map((_, i) => `?${i + 3}`).join(',');
        const own = await db.prepare(`SELECT 1 AS x FROM list_suppression WHERE site = ?1 AND email_hash = ?2 AND reason IN (${rs}) LIMIT 1`)
          .bind(site, h, ...reasons).first();
        if (own) return true;
      }
    }
    return false;
  } catch {
    console.error('suppression: lookup_failed', channel);
    return channel !== 'transactional';
  }
}

/**
 * Bulk form of blockedFor for exports: the Set of addresses (lower-cased) in `emails` that are suppressed for this
 * channel on this board. Throws on a lookup error (an export fails closed and loud, never ships a suppressed row).
 */
export async function suppressedSet(db, site, emails, channel) {
  const scopes = SCOPES[channel] || SCOPES.alerts;
  const reasons = LIST_REASONS[channel] || LIST_REASONS.alerts;
  const byHash = new Map();
  for (const e of emails) {
    const addr = bareAddress(e);
    if (addr) byHash.set(await listHash(addr), addr);
  }
  const hashes = [...byHash.keys()];
  const out = new Set();
  const CHUNK = 80; // D1 caps bound parameters at 100 per statement
  for (let i = 0; i < hashes.length; i += CHUNK) {
    const part = hashes.slice(i, i + CHUNK);
    const hp = (off) => part.map((_, j) => `?${j + off}`).join(',');
    const sc = scopes.map((_, j) => `?${j + 2}`).join(',');
    const a = await db.prepare(`SELECT email_hash FROM mail_suppression WHERE site IN (?1, 'all') AND scope IN (${sc}) AND email_hash IN (${hp(2 + scopes.length)})`)
      .bind(site, ...scopes, ...part).all();
    for (const r of a.results || []) out.add(byHash.get(r.email_hash));
    if (reasons.length) {
      const rs = reasons.map((_, j) => `?${j + 2}`).join(',');
      const b = await db.prepare(`SELECT email_hash FROM list_suppression WHERE site = ?1 AND reason IN (${rs}) AND email_hash IN (${hp(2 + reasons.length)})`)
        .bind(site, ...reasons, ...part).all();
      for (const r of b.results || []) out.add(byHash.get(r.email_hash));
    }
  }
  return out;
}
