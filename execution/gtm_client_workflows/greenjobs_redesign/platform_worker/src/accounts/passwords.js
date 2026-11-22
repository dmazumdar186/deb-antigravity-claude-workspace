// Password sign-in (migration 0008): members and recruiters keep their Strategies password (operator ruling: no one
// loses access; customers see no change except the UI). Email-link sign-in (core.js) stays as the fallback, and an
// account with no stored hash signs in by email link only.
//
// Pluggable legacy verifier. The scheme of each imported hash is set by accounts_import.py --legacy-hash-scheme
// (once Strategies states it) and the Worker accepts only the schemes listed in LEGACY_PASSWORD_SCHEMES:
//   md5 | sha1 | sha256                       hex(or base64) digest of the password
//   {md5,sha1,sha256}-salt-pre | -salt-post   digest(salt + password) | digest(password + salt)
//   bcrypt                                    $2a$ / $2b$ / $2y$ (pure JS below; Workers has no bcrypt)
//   pbkdf2-sha1 | pbkdf2-sha256 | pbkdf2-sha512   salt + iterations per row; key length = the stored hash's
// Text: LEGACY_PASSWORD_TEXT_ENCODING utf8 (default) | utf16le (classic ASP/.NET "Unicode") | latin1 (Windows-1252
// ASCII range). Salt: LEGACY_PASSWORD_SALT_ENCODING text (default) | hex | base64.
// On the first good legacy sign-in every legacy hash of the account is deleted and replaced by one
//   gj-pbkdf2-sha256: PBKDF2-HMAC-SHA256, 100,000 iterations (the Workers WebCrypto maximum), 16-byte random salt,
//   32-byte key.
// Compare: constant time over the decoded bytes. Timing: every attempt costs at least one PBKDF2-100k (a dummy for an
// unknown identifier, a missing hash or a legacy-only check) and, when bcrypt is allowed, one bcrypt. Nothing here
// logs a password, a hash, a salt or an identifier.

import { PI_HEX } from './bcrypt_tables.js';

export const MODERN = 'gj-pbkdf2-sha256';
export const PBKDF2_ITERATIONS = 100000;
export const PASSWORD_MAX = 1024;
export const LEGACY_SCHEMES = [
  'md5', 'sha1', 'sha256', 'md5-salt-pre', 'md5-salt-post', 'sha1-salt-pre', 'sha1-salt-post', 'sha256-salt-pre',
  'sha256-salt-post', 'bcrypt', 'pbkdf2-sha1', 'pbkdf2-sha256', 'pbkdf2-sha512',
];
const DIGEST_LEN = { md5: 16, sha1: 20, sha256: 32 };
const WEB_HASH = { sha1: 'SHA-1', sha256: 'SHA-256', sha512: 'SHA-512' };
const DUMMY_SALT = new Uint8Array(16);
const DUMMY_BCRYPT = '$2b$10$abcdefghijklmnopqrstuu1OLR7oke4gSzl1swua.5z1q2OYPcH0W';

export function passwordSignInEnabled(env) {
  return env.PASSWORD_SIGNIN_ENABLED === '1';
}

/** The legacy schemes this deployment accepts (LEGACY_PASSWORD_SCHEMES, comma list; empty = none). */
export function allowedLegacy(env) {
  return new Set(String(env.LEGACY_PASSWORD_SCHEMES || '').split(',').map((s) => s.trim().toLowerCase()).filter((s) => LEGACY_SCHEMES.includes(s)));
}

// ---------- bytes ----------

const enc = new TextEncoder();

export function textBytes(s, encoding = 'utf8') {
  const str = String(s);
  if (encoding === 'utf16le') {
    const out = new Uint8Array(str.length * 2);
    for (let i = 0; i < str.length; i++) {
      const c = str.charCodeAt(i);
      out[2 * i] = c & 0xff;
      out[2 * i + 1] = c >>> 8;
    }
    return out;
  }
  if (encoding === 'latin1') return Uint8Array.from(str, (ch) => ch.charCodeAt(0) & 0xff);
  return enc.encode(str);
}

function concat(a, b) {
  const out = new Uint8Array(a.length + b.length);
  out.set(a);
  out.set(b, a.length);
  return out;
}

export function b64(bytes) {
  let bin = '';
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin);
}

function unb64(s) {
  try {
    const bin = atob(String(s).trim().replace(/-/g, '+').replace(/_/g, '/'));
    return Uint8Array.from(bin, (c) => c.charCodeAt(0));
  } catch {
    return null;
  }
}

function unhex(s) {
  const t = String(s).trim();
  if (!/^(?:[0-9a-fA-F]{2})+$/.test(t)) return null;
  const out = new Uint8Array(t.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = Number.parseInt(t.slice(2 * i, 2 * i + 2), 16);
  return out;
}

/** A stored digest: hex when it is hex of the expected length (or of any even length when len is null), else base64. */
export function decodeDigest(s, len = null) {
  const h = unhex(s);
  if (h && (len === null || h.length === len)) return h;
  const b = unb64(s);
  return b && (len === null || b.length === len) ? b : null;
}

/** Constant time for equal lengths (the length of a stored hash is not secret). */
export function equalBytes(a, b) {
  if (!a || !b || a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a[i] ^ b[i];
  return d === 0;
}

function saltBytes(env, salt) {
  const mode = env.LEGACY_PASSWORD_SALT_ENCODING || 'text';
  if (mode === 'hex') return unhex(salt);
  if (mode === 'base64') return unb64(salt);
  return textBytes(salt ?? '', env.LEGACY_PASSWORD_TEXT_ENCODING || 'utf8');
}

// ---------- MD5 (RFC 1321; WebCrypto has none) ----------

const MD5_S = [7, 12, 17, 22, 5, 9, 14, 20, 4, 11, 16, 23, 6, 10, 15, 21];
const MD5_K = Array.from({ length: 64 }, (_, i) => Math.floor(Math.abs(Math.sin(i + 1)) * 2 ** 32) >>> 0);

export function md5(bytes) {
  const n = bytes.length;
  const len = (((n + 8) >>> 6) + 1) << 6;
  const m = new Uint8Array(len);
  m.set(bytes);
  m[n] = 0x80;
  const bits = n * 8;
  for (let i = 0; i < 8; i++) m[len - 8 + i] = i < 4 ? (bits >>> (8 * i)) & 0xff : Math.floor(bits / 2 ** (8 * i)) & 0xff;
  let a0 = 0x67452301, b0 = 0xefcdab89, c0 = 0x98badcfe, d0 = 0x10325476;
  const w = new Uint32Array(16);
  for (let off = 0; off < len; off += 64) {
    for (let i = 0; i < 16; i++) w[i] = m[off + 4 * i] | (m[off + 4 * i + 1] << 8) | (m[off + 4 * i + 2] << 16) | (m[off + 4 * i + 3] << 24);
    let a = a0, b = b0, c = c0, d = d0;
    for (let i = 0; i < 64; i++) {
      let f, g;
      if (i < 16) { f = (b & c) | (~b & d); g = i; }
      else if (i < 32) { f = (d & b) | (~d & c); g = (5 * i + 1) % 16; }
      else if (i < 48) { f = b ^ c ^ d; g = (3 * i + 5) % 16; }
      else { f = c ^ (b | ~d); g = (7 * i) % 16; }
      const s = MD5_S[(i >>> 4) * 4 + (i % 4)];
      const t = (a + f + MD5_K[i] + w[g]) >>> 0;
      a = d; d = c; c = b;
      b = (b + ((t << s) | (t >>> (32 - s)))) >>> 0;
    }
    a0 = (a0 + a) >>> 0; b0 = (b0 + b) >>> 0; c0 = (c0 + c) >>> 0; d0 = (d0 + d) >>> 0;
  }
  const out = new Uint8Array(16);
  [a0, b0, c0, d0].forEach((v, i) => { for (let j = 0; j < 4; j++) out[4 * i + j] = (v >>> (8 * j)) & 0xff; });
  return out;
}

async function digest(alg, bytes) {
  if (alg === 'md5') return md5(bytes);
  return new Uint8Array(await crypto.subtle.digest(WEB_HASH[alg], bytes));
}

// ---------- PBKDF2 (WebCrypto) ----------

export async function pbkdf2(hash, password, salt, iterations, lenBytes) {
  const key = await crypto.subtle.importKey('raw', password, 'PBKDF2', false, ['deriveBits']);
  return new Uint8Array(await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: WEB_HASH[hash], salt, iterations }, key, lenBytes * 8));
}

/** A new gj-pbkdf2-sha256 credential: {scheme, hash, salt, iterations} (base64 strings). */
export async function hashModern(password) {
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const dk = await pbkdf2('sha256', enc.encode(password), salt, PBKDF2_ITERATIONS, 32);
  return { scheme: MODERN, hash: b64(dk), salt: b64(salt), iterations: PBKDF2_ITERATIONS };
}

// ---------- bcrypt (OpenBSD eksblowfish; $2a$/$2b$/$2y$) ----------

const BC_ALPHA = './ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789';
const BC_IDX = Object.fromEntries([...BC_ALPHA].map((c, i) => [c, i]));
const INIT = (() => {
  const w = new Uint32Array(1042);
  for (let i = 0; i < 1042; i++) w[i] = Number.parseInt(PI_HEX.slice(8 * i, 8 * i + 8), 16);
  return w;
})();
const ORPHEAN = enc.encode('OrpheanBeholderScryDoubt');

function bcEncode(bytes, len) {
  let out = '';
  let i = 0;
  while (i < len) {
    let c1 = bytes[i++];
    out += BC_ALPHA[(c1 >> 2) & 0x3f];
    c1 = (c1 & 0x03) << 4;
    if (i >= len) { out += BC_ALPHA[c1 & 0x3f]; break; }
    let c2 = bytes[i++];
    c1 |= (c2 >> 4) & 0x0f;
    out += BC_ALPHA[c1 & 0x3f];
    c1 = (c2 & 0x0f) << 2;
    if (i >= len) { out += BC_ALPHA[c1 & 0x3f]; break; }
    c2 = bytes[i++];
    c1 |= (c2 >> 6) & 0x03;
    out += BC_ALPHA[c1 & 0x3f];
    out += BC_ALPHA[c2 & 0x3f];
  }
  return out;
}

function bcDecode(s, len) {
  const out = [];
  let i = 0;
  const v = (k) => (k < s.length && s[k] in BC_IDX ? BC_IDX[s[k]] : -1);
  while (i < s.length - 1 && out.length < len) {
    const c1 = v(i++), c2 = v(i++);
    if (c1 < 0 || c2 < 0) return null;
    out.push(((c1 << 2) | ((c2 & 0x30) >> 4)) & 0xff);
    if (out.length >= len || i >= s.length) break;
    const c3 = v(i++);
    if (c3 < 0) return null;
    out.push((((c2 & 0x0f) << 4) | ((c3 & 0x3c) >> 2)) & 0xff);
    if (out.length >= len || i >= s.length) break;
    const c4 = v(i++);
    if (c4 < 0) return null;
    out.push((((c3 & 0x03) << 6) | c4) & 0xff);
  }
  return out.length === len ? Uint8Array.from(out) : null;
}

function bcryptRaw(key, salt, cost) {
  const P = INIT.slice(0, 18);
  const S = INIT.slice(18);
  const F = (x) => ((((S[x >>> 24] + S[256 | ((x >>> 16) & 0xff)]) >>> 0) ^ S[512 | ((x >>> 8) & 0xff)]) + S[768 | (x & 0xff)]) >>> 0;
  const lr = new Uint32Array(2);
  const encipher = () => {
    let l = lr[0], r = lr[1];
    l ^= P[0];
    for (let i = 0; i <= 14;) {
      r ^= F(l) ^ P[++i];
      l ^= F(r) ^ P[++i];
    }
    lr[0] = r ^ P[17];
    lr[1] = l;
  };
  const word = (data, off) => {
    let w = 0;
    for (let i = 0; i < 4; i++) {
      w = ((w << 8) | data[off.p]) >>> 0;
      off.p = (off.p + 1) % data.length;
    }
    return w;
  };
  const expand = (data, keyBytes) => {
    const ko = { p: 0 };
    for (let i = 0; i < 18; i++) P[i] = (P[i] ^ word(keyBytes, ko)) >>> 0;
    const so = { p: 0 };
    lr[0] = 0; lr[1] = 0;
    for (let i = 0; i < 18; i += 2) {
      if (data) { lr[0] ^= word(data, so); lr[1] ^= word(data, so); }
      encipher();
      P[i] = lr[0]; P[i + 1] = lr[1];
    }
    for (let i = 0; i < 1024; i += 2) {
      if (data) { lr[0] ^= word(data, so); lr[1] ^= word(data, so); }
      encipher();
      S[i] = lr[0]; S[i + 1] = lr[1];
    }
  };
  expand(salt, key);
  const rounds = 2 ** cost;
  for (let i = 0; i < rounds; i++) {
    expand(null, key);
    expand(null, salt);
  }
  const c = new Uint32Array(6);
  for (let i = 0; i < 6; i++) c[i] = (ORPHEAN[4 * i] << 24 | ORPHEAN[4 * i + 1] << 16 | ORPHEAN[4 * i + 2] << 8 | ORPHEAN[4 * i + 3]) >>> 0;
  for (let i = 0; i < 64; i++) {
    for (let j = 0; j < 6; j += 2) {
      lr[0] = c[j]; lr[1] = c[j + 1];
      encipher();
      c[j] = lr[0]; c[j + 1] = lr[1];
    }
  }
  const out = new Uint8Array(24);
  for (let i = 0; i < 6; i++) for (let j = 0; j < 4; j++) out[4 * i + j] = (c[i] >>> (24 - 8 * j)) & 0xff;
  return out;
}

const BCRYPT_RE = /^\$2[aby]\$(\d{2})\$([./A-Za-z0-9]{22})([./A-Za-z0-9]{31})$/;

/** bcrypt(password, '$2b$10$<22 salt chars>...') -> the full 60-char hash, or null for a malformed setting. */
export function bcryptHash(passwordBytes, setting) {
  const m = String(setting).match(/^\$(2[aby])\$(\d{2})\$([./A-Za-z0-9]{22})/);
  if (!m) return null;
  const cost = Number(m[2]);
  if (cost < 4 || cost > 16) return null; // 16 = 65,536 rounds: the most a Worker should spend on one attempt
  const salt = bcDecode(m[3], 16);
  if (!salt) return null;
  const key = concat(passwordBytes, new Uint8Array([0])).slice(0, 72);
  const raw = bcryptRaw(key, salt, cost);
  return `$${m[1]}$${m[2]}$${bcEncode(salt, 16)}${bcEncode(raw, 23)}`;
}

function bcryptVerify(passwordBytes, stored) {
  const s = String(stored).trim();
  if (!BCRYPT_RE.test(s)) return false;
  const h = bcryptHash(passwordBytes, s);
  return !!h && equalBytes(enc.encode(h), enc.encode(s));
}

// ---------- verify ----------

/**
 * true when `password` matches the credential row {scheme, hash, salt, iterations}. A legacy scheme that is not in
 * LEGACY_PASSWORD_SCHEMES, a malformed row or a WebCrypto refusal (for example PBKDF2 above 100,000 iterations on
 * Workers) is false: that holder signs in by email link. Never throws.
 */
export async function verifyCredential(env, row, password) {
  try {
    if (typeof password !== 'string' || !password || password.length > PASSWORD_MAX || !row) return false;
    const scheme = row.scheme;
    if (scheme === MODERN) {
      const salt = unb64(row.salt);
      const want = unb64(row.hash);
      if (!salt || !want || !row.iterations) return false;
      return equalBytes(await pbkdf2('sha256', enc.encode(password), salt, row.iterations, want.length), want);
    }
    if (!allowedLegacy(env).has(scheme)) return false;
    const pw = textBytes(password, env.LEGACY_PASSWORD_TEXT_ENCODING || 'utf8');
    if (scheme === 'bcrypt') return bcryptVerify(pw, row.hash);
    if (scheme.startsWith('pbkdf2-')) {
      const hash = scheme.slice(7);
      const salt = saltBytes(env, row.salt);
      const want = decodeDigest(row.hash);
      if (!salt || !want || want.length < 8 || !row.iterations) return false;
      return equalBytes(await pbkdf2(hash, pw, salt, row.iterations, want.length), want);
    }
    const [alg, , side] = scheme.split('-');
    const want = decodeDigest(row.hash, DIGEST_LEN[alg]);
    if (!want) return false;
    let input = pw;
    if (side) {
      const salt = saltBytes(env, row.salt);
      if (!salt) return false;
      input = side === 'pre' ? concat(salt, pw) : concat(pw, salt);
    }
    return equalBytes(await digest(alg, input), want);
  } catch {
    return false;
  }
}

/** The work an attempt with no matching modern credential still does, so a miss costs what a hit costs. */
export async function dummyWork(env, { pbkdf2: needPbkdf2 = true, bcrypt: needBcrypt = false } = {}) {
  try {
    if (needPbkdf2) await pbkdf2('sha256', enc.encode('gj-dummy'), DUMMY_SALT, PBKDF2_ITERATIONS, 32);
    if (needBcrypt && allowedLegacy(env).has('bcrypt')) bcryptVerify(enc.encode('gj-dummy'), DUMMY_BCRYPT);
  } catch {
    // timing padding only
  }
}
