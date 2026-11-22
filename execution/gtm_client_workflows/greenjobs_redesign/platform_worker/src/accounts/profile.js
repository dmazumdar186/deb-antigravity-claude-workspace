// Account-holder profile fields (migration 0007, account_profile_fields): every field a candidate holder has in the
// Strategies export (home address, salary, education, certifications, career history, preferences, settings), shown
// and edited on /{site}/account/ (operator rulings 21 Nov: zero data loss; customers see no change except the UI).
// The field list is profile_fields.json, shared with accounts_import.py and reconcile_accounts.py.
// Per site: the live IE and UK boards hold separate member profiles, so /{site}/account/ shows that site's fields.
// A holder's edit is stored with origin 'account' (an import never overwrites it; the reconciliation gate counts it
// as the holder's choice). Clearing a field stores '' (origin 'account'), so a later import cannot bring it back.

import PROFILE from './profile_fields.json' with { type: 'json' };
import { esc } from '../render/lib.js';
import { nowIso } from '../util.js';

export const PROFILE_FIELDS = PROFILE.fields;
const BY_KEY = new Map(PROFILE.fields.map((f) => [f.key, f]));
const CTRL = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/;
const TRUE = new Set(['1', '-1', 'true', 'yes', 'y', 't', 'on']);

export const truthy = (v) => TRUE.has(String(v ?? '').trim().toLowerCase());

/** {key: {value, origin}} of one holder on one site. */
export async function loadProfile(db, accountId, site) {
  const { results } = await db.prepare('SELECT field, value, origin FROM account_profile_fields WHERE account_id = ?1 AND site = ?2')
    .bind(accountId, site).all();
  const out = {};
  for (const r of results) out[r.field] = { value: r.value, origin: r.origin };
  return out;
}

/** The JSON view: every registry field with a value or open to edit, plus any extra key the import kept. */
export function profileView(stored) {
  const fields = [];
  for (const f of PROFILE.fields) {
    const v = stored[f.key];
    if (f.editable || (v && v.value)) fields.push({ key: f.key, label: f.label, group: f.group, kind: f.kind, editable: f.editable, max: f.max, value: v ? v.value : '' });
    const reg = stored[`${f.key}__reg`];
    if (reg && reg.value) fields.push({ key: `${f.key}__reg`, label: `${f.label} (registration form)`, group: f.group, kind: f.kind, editable: false, max: f.max, value: reg.value });
  }
  for (const [k, v] of Object.entries(stored)) {
    if (!BY_KEY.has(k) && !k.endsWith('__reg') && v.value) fields.push({ key: k, label: k.replace(/^x_/, ''), group: PROFILE.groups.at(-1), kind: 'text', editable: false, max: 20000, value: v.value });
  }
  return fields;
}

/** Server-rendered fieldsets for the profile form (inputs named pf_<key>); read-only fields as a definition list. */
export function profileFormHtml(fields) {
  const out = [];
  for (const g of PROFILE.groups) {
    const fs = fields.filter((f) => f.group === g);
    if (!fs.length) continue;
    const edit = fs.filter((f) => f.editable);
    const ro = fs.filter((f) => !f.editable && f.value);
    const inputs = edit.map((f) => {
      const id = `pf-${esc(f.key)}`;
      if (f.kind === 'textarea') return `<div class="field"><label for="${id}">${esc(f.label)}</label><textarea class="in" id="${id}" name="pf_${esc(f.key)}" maxlength="${f.max}" rows="5">${esc(f.value)}</textarea></div>`;
      if (f.kind === 'bool') {
        const on = truthy(f.value);
        const unset = f.value === '';
        return `<div class="field"><label for="${id}">${esc(f.label)}</label><select class="in" id="${id}" name="pf_${esc(f.key)}"><option value=""${unset ? ' selected' : ''}>Not set</option><option value="1"${!unset && on ? ' selected' : ''}>Yes</option><option value="0"${!unset && !on ? ' selected' : ''}>No</option></select></div>`;
      }
      return `<div class="field"><label for="${id}">${esc(f.label)}</label><input class="in" id="${id}" name="pf_${esc(f.key)}" type="text" maxlength="${f.max}" value="${esc(f.value)}"></div>`;
    }).join('');
    const dl = ro.length ? `<dl class="account__details">${ro.map((f) => `<dt>${esc(f.label)}</dt><dd>${f.kind === 'bool' ? (truthy(f.value) ? 'Yes' : 'No') : esc(f.value)}</dd>`).join('')}</dl>` : '';
    out.push(`<fieldset class="account__group"><legend>${esc(g)}</legend>${inputs}${dl}</fieldset>`);
  }
  return out.join('\n');
}

/**
 * Validate the pf_* fields present in a form/JSON body (absent = unchanged). Returns {ok, changes: {key: value}} or
 * {ok:false, bad: [keys]}. Only editable registry fields are accepted.
 */
export function readProfileEdits(body, stored) {
  const changes = {};
  const bad = [];
  for (const f of PROFILE.fields) {
    if (!f.editable || !body.has(`pf_${f.key}`)) continue;
    const raw = body.get(`pf_${f.key}`);
    if (typeof raw !== 'string') {
      bad.push(f.key);
      continue;
    }
    let v = raw.replace(/\r\n?/g, '\n').trim();
    if (f.kind !== 'textarea') v = v.replace(/\s+/g, ' ');
    if (v.length > f.max || CTRL.test(v)) {
      bad.push(f.key);
      continue;
    }
    if (f.kind === 'bool' && !['', '0', '1'].includes(v)) {
      bad.push(f.key);
      continue;
    }
    const cur = stored[f.key] ? stored[f.key].value : '';
    if (v !== cur) changes[f.key] = v;
  }
  return bad.length ? { ok: false, bad } : { ok: true, changes };
}

/** D1 statements writing the holder's edits (origin 'account'). */
export function profileWrites(db, accountId, site, changes, now) {
  const t = nowIso(now);
  return Object.entries(changes).map(([k, v]) => db.prepare(`INSERT INTO account_profile_fields (account_id, site, field, value, origin, updated_at)
    VALUES (?1, ?2, ?3, ?4, 'account', ?5) ON CONFLICT (account_id, site, field) DO UPDATE SET value = excluded.value, origin = 'account', updated_at = excluded.updated_at`)
    .bind(accountId, site, k, v, t));
}
