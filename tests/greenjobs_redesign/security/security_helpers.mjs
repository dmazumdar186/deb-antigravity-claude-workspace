// Phase 7 security harness helpers.
// Synthetic data only, local wrangler dev with .tmp persistence only. Never prints secret or cookie values.
// Sign-in tokens are minted with the Worker's own HMAC scheme (listmail/core.js signLink) and inserted as
// account_login_tokens rows; the sign-in itself then goes through the Worker's real verify route.
import { webcrypto, createHash, randomBytes, randomUUID } from 'node:crypto';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const REPO = path.resolve(HERE, '../../..');
// GJ_QA_DIR and GJ_QA_BASE let a second local worker run on its own persistence and port (defaults unchanged).
export const QA = process.env.GJ_QA_DIR ? path.resolve(process.env.GJ_QA_DIR) : path.join(REPO, '.tmp', 'security_qa');
// localhost, not 127.0.0.1: the harness HOST_SITE_MAP matches on hostname without port, and the
// "localhost" key is the one that resolves the ie site for the local worker.
export const BASE = process.env.GJ_QA_BASE || 'http://localhost:8787';
export const SITE_ORIGIN = BASE;
const WRANGLER = process.env.WRANGLER_BIN || 'wrangler';
const CFG = ['--local', '--config', path.join(QA, 'wrangler.toml'), '--persist-to', path.join(QA, 'state')];
const CVS_BUCKET = 'greenjobs-cvs-security-qa-local';
const enc = new TextEncoder();
const SALT = randomBytes(1)[0];
let seq = 0;

const acct = (n) => 'acct:' + String(n).padStart(24, '0');
export const IDS = {
  CA: acct(1), CB: acct(2), RA: acct(3), RB: acct(4), DEL: acct(5),
  // CH: CV + source link, profile anonymous = '1' (hidden). CN: CV + source link, no anonymous row (not explicit).
  CH: acct(6), CN: acct(7),
  EMP_A: 'ie:gj:test-org-a', EMP_B: 'ie:gj:test-org-b',
  JOB_A: 'ie:gj:job-a-1', JOB_B: 'ie:gj:job-b-1',
  APP_A: 'ie:app:app-a-1', APP_B: 'ie:app:app-b-1',
  MISSING_CV: acct(99),
};
export const EMAILS = {
  CA: 'candidate-a@example.invalid', CB: 'candidate-b@example.invalid',
  CH: 'candidate-h@example.invalid', CN: 'candidate-n@example.invalid',
  RA: 'recruiter-a@example.invalid', RB: 'recruiter-b@example.invalid',
  DEL: 'deleted-a@example.invalid',
};
export const SESSIONS = {};
export const TOKENS = {};

// Unique client IP per call (keeps per-IP limiter buckets from colliding between tests and runs).
export function freshIp() {
  seq += 1;
  return `10.${SALT}.${(seq >> 8) & 255}.${seq & 255}`;
}

export function readDevVar(name) {
  const txt = readFileSync(path.join(QA, '.dev.vars'), 'utf8');
  const line = txt.split('\n').find((l) => l.startsWith(name + '='));
  if (!line) throw new Error(`${name} not set in local dev vars`);
  return line.slice(name.length + 1).trim().replace(/^"|"$/g, '');
}

export const isoNow = (d) => d.toISOString().replace(/\.\d{3}Z$/, 'Z');
export const sha256Hex = (t) => createHash('sha256').update(t).digest('hex');
export const emailHash = (e) => sha256Hex(`gj-list|${String(e).trim().toLowerCase()}`);

// Same construction as src/listmail/core.js signLink: b64url(parts.join('|')) + '.' + b64url(HMAC-SHA256).
export async function mintToken(parts, key) {
  const payload = enc.encode(parts.map(String).join('|'));
  const hk = await webcrypto.subtle.importKey('raw', enc.encode(key), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const sig = new Uint8Array(await webcrypto.subtle.sign('HMAC', hk, payload));
  return `${Buffer.from(payload).toString('base64url')}.${Buffer.from(sig).toString('base64url')}`;
}

const sq = (s) => (s === null || s === undefined ? 'NULL' : `'${String(s).replace(/'/g, "''")}'`);

// Fixture bytes are synthetic text only.
const FIXTURES = {
  'seed/cv-a-1': 'SYNTHETIC CV A - test fixture, not a real document.',
  'seed/cv-b-1': 'SYNTHETIC CV B - test fixture, not a real document.',
  'seed/cv-h-1': 'SYNTHETIC CV H - test fixture, not a real document.',
  'seed/cv-n-1': 'SYNTHETIC CV N - test fixture, not a real document.',
  'seed/app-a-cv': 'SYNTHETIC APPLICATION CV A - test fixture.',
  'seed/app-b-cv': 'SYNTHETIC APPLICATION CV B - test fixture.',
};

function run(args, input) {
  return execFileSync(WRANGLER, [...args], { cwd: REPO, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], input, timeout: 120000 });
}

export function dbRows(sql) {
  const out = execFileSync(WRANGLER, ['d1', 'execute', 'DB', ...CFG, '--json', '--command', sql], {
    cwd: REPO, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], timeout: 120000,
  });
  const i = out.search(/^\[/m);
  return JSON.parse(out.slice(i))[0].results;
}

export async function buildTokens(key) {
  const now = new Date();
  const future = Math.floor((now.getTime() + 15 * 60 * 1000) / 1000);
  const past = Math.floor((now.getTime() - 120 * 1000) / 1000);
  const rowFuture = isoNow(new Date(future * 1000));
  const rowPast = isoNow(new Date(past * 1000));
  const created = isoNow(now);
  const rnd = () => randomBytes(18).toString('base64url');
  // name, kind (si|rc), account, purpose, expSec, row expiry, signing key, insert a row?
  const specs = [
    ['signin_CA', 'si', IDS.CA, 'sign_in', future, rowFuture, key, true],
    ['signin_CB', 'si', IDS.CB, 'sign_in', future, rowFuture, key, true],
    ['signin_RA', 'si', IDS.RA, 'sign_in', future, rowFuture, key, true],
    ['signin_RB', 'si', IDS.RB, 'sign_in', future, rowFuture, key, true],
    ['signout_CA', 'si', IDS.CA, 'sign_in', future, rowFuture, key, true],
    ['replay_CA', 'si', IDS.CA, 'sign_in', future, rowFuture, key, true],
    ['race_CA', 'si', IDS.CA, 'sign_in', future, rowFuture, key, true],
    ['expired_CA', 'si', IDS.CA, 'sign_in', past, rowPast, key, true],
    ['recover_CA', 'rc', IDS.CA, 'recover', future, rowFuture, key, true],
    ['deleted_DEL', 'si', IDS.DEL, 'sign_in', future, rowFuture, key, true],
    ['rowless_CA', 'si', IDS.CA, 'sign_in', future, rowFuture, key, false],
    ['wrongkey_CA', 'si', IDS.CA, 'sign_in', future, rowFuture, 'k'.repeat(64), true],
    ['tamper_base_CA', 'si', IDS.CA, 'sign_in', future, rowFuture, key, true],
    ['get_CA', 'si', IDS.CA, 'sign_in', future, rowFuture, key, true],
  ];
  const rows = [];
  for (const [name, kind, accountId, purpose, expSec, rowExp, k, insert] of specs) {
    const token = await mintToken([kind, rnd(), expSec], k);
    TOKENS[name] = { token, accountId, purpose, expSec };
    if (insert) {
      rows.push(`INSERT OR REPLACE INTO account_login_tokens (token_hash, email_hash, account_id, purpose, recovery_id, site, expires_at, used_at, created_at) VALUES (${sq(sha256Hex(token))}, ${sq(emailHash(EMAILS.CA))}, ${sq(accountId)}, ${sq(purpose)}, NULL, 'ie', ${sq(rowExp)}, NULL, ${sq(created)});`);
    }
  }
  // tampered: a real row exists for the base token, but the presented string has a flipped signature character
  const base = TOKENS.tamper_base_CA.token;
  const flipped = base.slice(0, -1) + (base.endsWith('A') ? 'B' : 'A');
  TOKENS.tampered_CA = { token: flipped };
  // race and replay tokens are used as-is by the tests
  return rows;
}

export function seedSql(rows) {
  const ts = isoNow(new Date('2026-12-01T09:00:00Z'));
  const ids = (xs) => xs.map(sq).join(', ');
  const emp = [IDS.EMP_A, IDS.EMP_B];
  const jobs = [IDS.JOB_A, IDS.JOB_B];
  const apps = [IDS.APP_A, IDS.APP_B];
  const accts = [IDS.CA, IDS.CB, IDS.CH, IDS.CN, IDS.RA, IDS.RB, IDS.DEL];
  const cands = [IDS.CA, IDS.CB, IDS.CH, IDS.CN];
  const lines = [
    `DELETE FROM application_files WHERE application_id IN (${ids(apps)});`,
    `DELETE FROM applications WHERE id IN (${ids(apps)});`,
    `DELETE FROM jobs WHERE id IN (${ids(jobs)});`,
    `DELETE FROM employer_accounts WHERE employer_id IN (${ids(emp)});`,
    `DELETE FROM employer_entitlements WHERE employer_id IN (${ids(emp)});`,
    `DELETE FROM employers WHERE id IN (${ids(emp)});`,
    `DELETE FROM account_sessions WHERE account_id IN (${ids(accts)});`,
    `DELETE FROM account_login_tokens WHERE account_id IN (${ids(accts)});`,
    `DELETE FROM account_sources WHERE account_id IN (${ids(accts)});`,
    `DELETE FROM account_profile_fields WHERE account_id IN (${ids(accts)});`,
    `DELETE FROM account_cv_sites WHERE account_id IN (${ids(cands)});`,
    `DELETE FROM account_cv_blobs WHERE store_key IN (${ids(['seed/cv-a-1', 'seed/cv-b-1', 'seed/cv-h-1', 'seed/cv-n-1'])});`,
    `DELETE FROM account_cvs WHERE account_id IN (${ids(cands)});`,
    `DELETE FROM accounts WHERE id IN (${ids(accts)});`,
    // employers
    `INSERT INTO employers (id, site, source, source_id, name, name_norm, contact_name, contact_email, phone, website, logo_key, last_active_at, created_at, updated_at) VALUES
      (${sq(IDS.EMP_A)}, 'ie', 'console', 'test-org-a', 'Test Org A', 'test org a', 'Synthetic Contact A', ${sq(EMAILS.RA)}, NULL, NULL, NULL, NULL, ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.EMP_B)}, 'ie', 'console', 'test-org-b', 'Test Org B', 'test org b', 'Synthetic Contact B', ${sq(EMAILS.RB)}, NULL, NULL, NULL, NULL, ${sq(ts)}, ${sq(ts)});`,
    `INSERT INTO employer_accounts (email_norm, employer_id, status, expires_at, created_by, created_at, updated_at) VALUES
      (${sq(EMAILS.RA)}, ${sq(IDS.EMP_A)}, 'active', NULL, 'test-seed', ${sq(ts)}, ${sq(ts)}),
      (${sq(EMAILS.RB)}, ${sq(IDS.EMP_B)}, 'active', NULL, 'test-seed', ${sq(ts)}, ${sq(ts)});`,
    // Org A has CV access; Org B does not (used for the no-entitlement negative)
    `INSERT INTO employer_entitlements (employer_id, site, featured_allowance, premium_allowance, job_credits, cv_access, cv_expiry, cv_credits, ad_access, ad_expiry, feature_score, pending, source, version, created_at, updated_at) VALUES
      (${sq(IDS.EMP_A)}, 'ie', 0, 0, 5, 1, '2099-12-31T23:59:59Z', 10, 0, NULL, 0, 0, 'console', 1, ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.EMP_B)}, 'ie', 0, 0, 5, 0, NULL, 0, 0, NULL, 0, 0, 'console', 1, ${sq(ts)}, ${sq(ts)});`,
    // accounts: candidates A and B, recruiters A and B, and a deleted account
    `INSERT INTO accounts (id, email_norm, status, first_name, last_name, phone, location, headline, sectors_json, created_at, updated_at) VALUES
      (${sq(IDS.CA)}, ${sq(EMAILS.CA)}, 'active', 'Synthetic', 'CandidateA', NULL, 'Dublin', 'Synthetic headline A', '[]', ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.CB)}, ${sq(EMAILS.CB)}, 'active', 'Synthetic', 'CandidateB', NULL, 'Cork', 'Synthetic headline B', '[]', ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.CH)}, ${sq(EMAILS.CH)}, 'active', 'Synthetic', 'CandidateH', NULL, 'Galway', 'Synthetic headline H', '[]', ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.CN)}, ${sq(EMAILS.CN)}, 'active', 'Synthetic', 'CandidateN', NULL, 'Limerick', 'Synthetic headline N', '[]', ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.RA)}, ${sq(EMAILS.RA)}, 'active', 'Synthetic', 'RecruiterA', NULL, 'Dublin', NULL, '[]', ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.RB)}, ${sq(EMAILS.RB)}, 'active', 'Synthetic', 'RecruiterB', NULL, 'Cork', NULL, '[]', ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.DEL)}, ${sq(EMAILS.DEL)}, 'deleted', 'Synthetic', 'Deleted', NULL, NULL, NULL, '[]', ${sq(ts)}, ${sq(ts)});`,
    // candidate CVs (bytes in local R2, see putFixtures)
    `INSERT INTO account_cvs (account_id, version, store_key, sha256, bytes, ext, content_type, origin, status, uploaded_at, updated_at) VALUES
      (${sq(IDS.CA)}, 1, 'seed/cv-a-1', ${sq('a'.repeat(64))}, ${FIXTURES['seed/cv-a-1'].length}, 'pdf', 'application/pdf', 'upload', 'current', ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.CB)}, 1, 'seed/cv-b-1', ${sq('b'.repeat(64))}, ${FIXTURES['seed/cv-b-1'].length}, 'pdf', 'application/pdf', 'upload', 'current', ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.CH)}, 1, 'seed/cv-h-1', ${sq('e'.repeat(64))}, ${FIXTURES['seed/cv-h-1'].length}, 'pdf', 'application/pdf', 'upload', 'current', ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.CN)}, 1, 'seed/cv-n-1', ${sq('f'.repeat(64))}, ${FIXTURES['seed/cv-n-1'].length}, 'pdf', 'application/pdf', 'upload', 'current', ${sq(ts)}, ${sq(ts)});`,
    `INSERT INTO account_cv_sites (account_id, version, site) VALUES (${sq(IDS.CA)}, 1, 'ie'), (${sq(IDS.CB)}, 1, 'ie'), (${sq(IDS.CH)}, 1, 'ie'), (${sq(IDS.CN)}, 1, 'ie');`,
    // candidate source links: the employer CV view and CV search only list accounts with a 'candidate' source on this site
    `INSERT INTO account_sources (site, kind, source_id, account_id, imported_at) VALUES ('ie', 'candidate', 'seed-cand-a', ${sq(IDS.CA)}, ${sq(ts)}), ('ie', 'candidate', 'seed-cand-b', ${sq(IDS.CB)}, ${sq(ts)}), ('ie', 'candidate', 'seed-cand-h', ${sq(IDS.CH)}, ${sq(ts)}), ('ie', 'candidate', 'seed-cand-n', ${sq(IDS.CN)}, ${sq(ts)});`,
    // profile field 'anonymous' (profile_fields.json: "Hide my profile and CV from employer CV search"; stored '1' yes, '0' no, absent = never answered).
    // CA and CB explicitly answered 'no' (visible). CH explicitly 'yes' (hidden). CN never answered (no row).
    `INSERT INTO account_profile_fields (account_id, site, field, value, origin, updated_at) VALUES (${sq(IDS.CA)}, 'ie', 'anonymous', '0', 'import', ${sq(ts)}), (${sq(IDS.CB)}, 'ie', 'anonymous', '0', 'import', ${sq(ts)}), (${sq(IDS.CH)}, 'ie', 'anonymous', '1', 'import', ${sq(ts)});`,
    // jobs: one live job per org
    `INSERT INTO jobs (id, site, source, source_id, employer_id, title, location, description, apply_mode, apply_email, status, posted_at, created_by, created_at, updated_at) VALUES
      (${sq(IDS.JOB_A)}, 'ie', 'console', 'job-a-1', ${sq(IDS.EMP_A)}, 'Synthetic Job A', 'Dublin', 'Synthetic description A. Not a real vacancy.', 'email', 'apply-a@example.invalid', 'live', ${sq(ts)}, 'test-seed', ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.JOB_B)}, 'ie', 'console', 'job-b-1', ${sq(IDS.EMP_B)}, 'Synthetic Job B', 'Cork', 'Synthetic description B. Not a real vacancy.', 'email', 'apply-b@example.invalid', 'live', ${sq(ts)}, 'test-seed', ${sq(ts)}, ${sq(ts)});`,
    // applications: one per candidate, each on its own org's job
    `INSERT INTO applications (id, site, source, source_id, job_id, candidate_id, applicant_name, applicant_email, phone, cover_note, cv_key, routed_to, delivery_status, dedupe_key, submitted_at, created_at, updated_at) VALUES
      (${sq(IDS.APP_A)}, 'ie', 'apply', 'app-a-1', ${sq(IDS.JOB_A)}, NULL, 'Synthetic CandidateA', ${sq(EMAILS.CA)}, NULL, 'Synthetic cover note A', NULL, NULL, 'dry_run', 'seed-app-a', ${sq(ts)}, ${sq(ts)}, ${sq(ts)}),
      (${sq(IDS.APP_B)}, 'ie', 'apply', 'app-b-1', ${sq(IDS.JOB_B)}, NULL, 'Synthetic CandidateB', ${sq(EMAILS.CB)}, NULL, 'Synthetic cover note B', NULL, NULL, 'dry_run', 'seed-app-b', ${sq(ts)}, ${sq(ts)}, ${sq(ts)});`,
    `INSERT INTO application_files (application_id, kind, source_path, file_name, store_key, bytes, sha256, content_type, imported_at) VALUES
      (${sq(IDS.APP_A)}, 'cv', 'seed', 'cv.pdf', 'seed/app-a-cv', ${FIXTURES['seed/app-a-cv'].length}, ${sq('c'.repeat(64))}, 'application/pdf', ${sq(ts)}),
      (${sq(IDS.APP_B)}, 'cv', 'seed', 'cv.pdf', 'seed/app-b-cv', ${FIXTURES['seed/app-b-cv'].length}, ${sq('d'.repeat(64))}, 'application/pdf', ${sq(ts)});`,
  ];
  for (const r of rows) lines.push(r);
  return lines.join('\n');
}

export function putFixtures() {
  mkdirSync(path.join(QA, 'fixtures'), { recursive: true });
  for (const [key, text] of Object.entries(FIXTURES)) {
    const file = path.join(QA, 'fixtures', key.replace(/\//g, '_') + '.txt');
    writeFileSync(file, text);
    run(['r2', 'object', 'put', `${CVS_BUCKET}/${key}`, '--file', file, '--local', '--config', path.join(QA, 'wrangler.toml'), '--persist-to', path.join(QA, 'state')]);
  }
}

const TOKEN_FILE = path.join(QA, 'run_tokens.json');

export function loadTokens() {
  if (Object.keys(TOKENS).length) return;
  // Local-only file under .tmp (gitignored, mode 600). Holds synthetic single-use tokens; never printed.
  Object.assign(TOKENS, JSON.parse(readFileSync(TOKEN_FILE, 'utf8')));
}

export async function prepareRun() {
  const key = readDevVar('ACCOUNT_SIGNING_KEY');
  const rows = await buildTokens(key);
  const sqlPath = path.join(QA, 'seed.sql');
  writeFileSync(sqlPath, seedSql(rows));
  run(['d1', 'execute', 'DB', ...CFG, '--file', sqlPath]);
  putFixtures();
  writeFileSync(TOKEN_FILE, JSON.stringify(TOKENS), { mode: 0o600 });
}

export function parseJson(text) {
  try { return JSON.parse(text); } catch { return null; }
}

// One HTTP call. Headers and body are only sent as given; the Host header comes from the URL (127.0.0.1:8787 maps to site ie).
export async function call(method, p, opts = {}) {
  const { cookie, origin = SITE_ORIGIN, body, form, headers = {}, ip, noIdem = false, raw } = opts;
  const h = { Accept: 'application/json', 'CF-Connecting-IP': ip || freshIp(), ...headers };
  if (origin !== null) h.Origin = origin;
  if (cookie) h.Cookie = `__Host-gj_acct=${cookie}`;
  if (!noIdem && method !== 'GET' && method !== 'HEAD' && !h['Idempotency-Key']) h['Idempotency-Key'] = randomUUID();
  let payload;
  if (form) {
    h['Content-Type'] = 'application/x-www-form-urlencoded';
    payload = new URLSearchParams(form).toString();
  } else if (raw !== undefined) {
    payload = raw;
  } else if (body !== undefined && method !== 'GET' && method !== 'HEAD') {
    h['Content-Type'] = 'application/json';
    payload = typeof body === 'string' ? body : JSON.stringify(body);
  }
  const res = await fetch(BASE + p, { method, headers: h, body: payload, redirect: 'manual' });
  const text = await res.text();
  return { status: res.status, headers: res.headers, text, json: parseJson(text) };
}

export function shape(res) {
  const ct = (res.headers.get('content-type') || '').split(';')[0] || 'none';
  if (res.json && typeof res.json === 'object') {
    if (Array.isArray(res.json)) return `${ct} array(${res.json.length})`;
    return `${ct} keys[${Object.keys(res.json).slice(0, 8).join(',')}]`;
  }
  return `${ct} bytes(${res.text.length})`;
}

// The CSRF token a signed-in page renders (account forms carry it as a hidden field; POSTs must send it back).
export async function csrfFor(cookie) {
  const res = await call('GET', '/ie/account/', { cookie, headers: { Accept: 'text/html' } });
  const m = /name="csrf" value="([^"]+)"/.exec(res.text);
  return m ? m[1] : null;
}

// Sign in through the Worker's verify route. Returns the session cookie value (never printed).
export async function signIn(name, ip) {
  loadTokens();
  const tok = TOKENS[name];
  if (!tok) throw new Error(`no minted token named ${name}`);
  const res = await call('POST', '/ie/account/verify', { form: { t: tok.token }, ip });
  const sc = typeof res.headers.getSetCookie === 'function' ? res.headers.getSetCookie() : [];
  const c = sc.find((x) => x.startsWith('__Host-gj_acct='));
  return { res, cookie: c ? c.split(';')[0].slice('__Host-gj_acct='.length) : null, setCookie: c || null };
}
