// Port of build_site.py's employer-HTML sanitiser (sanitise_html and the line tidiers it chains),
// so a description rendered by the Worker is the markup the static build would ship. Allow-list:
// structural tags only, no attributes except an absolute http(s)/mailto/tel href (rel="noopener nofollow").
// Scripts, styles, media, forms, event handlers, style attributes and javascript:/data:/vbscript:/file:
// URLs never survive. Tests: tests/greenjobs_redesign/platform/sanitise.test.mjs.

import { esc } from './lib.js';

const KEEP = new Set(['p', 'br', 'ul', 'ol', 'li', 'b', 'strong', 'i', 'em', 'u', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
  'a', 'div', 'span', 'table', 'thead', 'tbody', 'tr', 'td', 'th', 'blockquote', 'hr', 'sup', 'sub']);
const NAMED = { amp: '&', lt: '<', gt: '>', colon: ':', Tab: '\t', NewLine: '\n', quot: '"', apos: "'", nbsp: ' ', bull: '•', ndash: '–', mdash: '—', pound: '£', euro: '€', hellip: '…', rsquo: '’', lsquo: '‘', rdquo: '”', ldquo: '“', middot: '·', copy: '©', reg: '®' };

/** html.unescape for the entities employer adverts use (numeric + common named). */
export function unescapeHtml(s) {
  return String(s ?? '').replace(/&(#[0-9]+|#[xX][0-9a-fA-F]+|[a-zA-Z]+);?/g, (m, e) => {
    if (e[0] === '#') {
      const n = e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
      if (!Number.isFinite(n) || n === 0 || n > 0x10ffff || (n >= 0xd800 && n <= 0xdfff)) return '�';
      return String.fromCodePoint(n);
    }
    return Object.prototype.hasOwnProperty.call(NAMED, e) ? NAMED[e] : m;
  });
}

/** strip_tags(): visible text of a fragment, whitespace collapsed. */
export function stripTags(markup) {
  let t = String(markup || '').replace(/<(script|style)\b[\s\S]*?<\/\1>/gi, ' ');
  t = t.replace(/<[^>]+>/g, ' ');
  return unescapeHtml(t).replace(/\s+/g, ' ').trim();
}

const ATTR = /\s+([a-zA-Z:-]+)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?/g;

function urljoin(base, href) {
  try {
    return new URL(href, base).href;
  } catch {
    return '';
  }
}

// B3 R2-01 (stored XSS, QA round 2): the output is REBUILT from a tokenizer over the allow-list, never edited in
// place. Every "<" in the input either becomes one of our own normalised tags (an allow-listed name, no attribute but
// a parsed http(s)/mailto/tel href) or is emitted as "&lt;"; text is copied with no "<" in it. So no removal can
// splice a tag back together ("<script/x>", "<scr<b></b>ipt>", "</script<b></b>>"), and nothing after this step
// (the line tidiers below) ever turns text into markup. build_site.py sanitise_html runs the same algorithm.
const DROP_WITH_CONTENT = new Set(['script', 'style', 'iframe', 'object', 'embed', 'form', 'input', 'button', 'svg', 'video', 'audio',
  'math', 'textarea', 'select', 'noscript', 'template', 'title', 'xmp', 'noembed', 'noframes', 'plaintext', 'applet', 'frameset']);
const RAW_TEXT = new Set(['script', 'style', 'textarea', 'title', 'xmp', 'noembed', 'noframes', 'plaintext', 'noscript']); // unclosed: drop to the end
// Word's own tags (<o:p>, <w:..>, <v:..>, <st1:place>) carry a prefix; any other name with a colon stays text.
const TAG_OPEN = /<(\/?)((?:(?:[ovwxmOVWXM]|[sS][tT]1):)?[a-zA-Z][a-zA-Z0-9]*)(?=[\s/>]|<)/y;
const HREF_OK = new Set(['http:', 'https:', 'mailto:', 'tel:']);

function safeHref(body, baseUrl) {
  let href = '';
  for (const am of (body || '').matchAll(ATTR)) {
    if (am[1].toLowerCase() === 'href') href = am[0].includes('=') ? am[0].split('=').slice(1).join('=').trim().replace(/^["']+|["']+$/g, '') : '';
  }
  if (!href || /^\s*(javascript|data|vbscript|file):/i.test(href)) return '';
  const abs = urljoin(baseUrl, unescapeHtml(href));
  let proto = '';
  try {
    proto = new URL(abs).protocol;
  } catch {
    return '';
  }
  return HREF_OK.has(proto) && /^(https?:\/\/|mailto:|tel:)/.test(abs) ? abs : '';
}

// Unknown INLINE tags are dropped without a space (a browser shows their text inline, in the same word); every other
// unknown tag is a block or a break and still becomes a space so words never glue across it.
const INLINE_UNKNOWN = new Set(['font', 'small', 'big', 's', 'strike', 'del', 'ins', 'mark', 'code', 'tt', 'abbr', 'acronym', 'cite', 'q', 'label', 'kbd', 'samp', 'var', 'time', 'nobr', 'bdi', 'bdo', 'wbr', 'dfn', 'data', 'ruby', 'rt', 'rp', 'o:p', 'st1:place']);
function emitTag(closing, rawTag, body, baseUrl) {
  let tag = rawTag.toLowerCase();
  if (INLINE_UNKNOWN.has(tag) || tag.startsWith('st1:')) return ''; // <font>W</font><font>elcome</font> is one word: a space here split it on the page
  if (!KEEP.has(tag)) return ' ';
  if (tag === 'h1' || tag === 'h2') tag = 'h3';
  if (closing) return '</' + tag + '>';
  const href = tag === 'a' ? safeHref(body, baseUrl) : '';
  return href ? '<a href="' + esc(href) + '" rel="noopener nofollow">' : '<' + tag + '>';
}

/** Allow-list rebuild of employer HTML: our tags + text with every "<" escaped (see above). */
export function rebuildAllowed(markup, baseUrl) {
  const s = String(markup || '').replace(/\0/g, '');
  const lower = s.toLowerCase();
  const n = s.length;
  let out = '';
  let i = 0;
  while (i < n) {
    const lt = s.indexOf('<', i);
    if (lt < 0) {
      out += s.slice(i);
      break;
    }
    out += s.slice(i, lt);
    i = lt;
    if (s.startsWith('<!--', i)) {
      const e = s.indexOf('-->', i + 4);
      out += e >= 0 ? ' ' : '&lt;';
      i = e >= 0 ? e + 3 : i + 1;
      continue;
    }
    TAG_OPEN.lastIndex = i;
    const m = TAG_OPEN.exec(s);
    // "<scr<b>" stays text (a hostile split); only a CLOSING "</b</p>" is the malformed end tag a browser swallows whole
    const gt = m && (m[1] === '/' || s[i + m[0].length] !== '<') ? s.indexOf('>', i + m[0].length) : -1;
    if (!m || gt < 0) { // a "<" that never forms a tag is text
      out += '&lt;';
      i += 1;
      continue;
    }
    if (s[i + m[0].length] === '<') { // "</b</p>": a browser reads this as ONE malformed tag up to the next ">" and shows nothing
      i = gt + 1;
      continue;
    }
    const closing = m[1] === '/';
    const tag = m[2].toLowerCase();
    const body = s.slice(i + m[0].length, gt);
    i = gt + 1;
    if (!closing && DROP_WITH_CONTENT.has(tag)) {
      const c = lower.indexOf('</' + tag, i);
      if (c >= 0) {
        const e = s.indexOf('>', c);
        i = e < 0 ? n : e + 1;
      } else if (RAW_TEXT.has(tag)) {
        i = n;
      }
      out += ' ';
      continue;
    }
    out += emitTag(closing, tag, body, baseUrl);
  }
  return out;
}

// GRE-5 B: an edited console Save (routes/console.js) prefixes the description with EDITOR_MARK, so provenance, not
// markup shape, says the editor wrote it (plain imported <p>/<b> markup looks the same). Its bold lines and headings
// are deliberate, so the import clean-ups (unwrapBoldLines, plainHeadings) skip it; everything else keeps them.
// rebuildAllowed drops the comment, so it never reaches a page; 'gje' is no word a job alert keyword would match.
// Mirrored in build_site.py EDITOR_MARK / has_editor_mark.
export const EDITOR_MARK = '<!--gje-->';
export function hasEditorMark(markup) {
  return String(markup || '').replace(/^[ \t\r\n]+/, '').startsWith(EDITOR_MARK);
}

export function sanitiseHtml(markup, baseUrl) {
  const editor = hasEditorMark(markup);
  let out = rebuildAllowed(markup, baseUrl);
  out = out.replace(/[ \t]+/g, ' ');
  out = divsToParagraphs(out);
  if (!editor) out = unwrapBoldLines(out);
  out = bulletsToLists(out);
  out = collapseBlankLines(out).trim();
  out = factsList(out);
  return editor ? out : plainHeadings(out);
}

// build_site.MID_SENTENCE_BREAK (eye review r2 m4): a sentence wrapped across two <div>s is one paragraph.
const MID_SENTENCE_BREAK = /([a-z,])[ \t]*<\/div>[ \t]*<div>[ \t]*(?=[a-z])/g;
export function divsToParagraphs(markup) {
  let out = String(markup || '').replace(MID_SENTENCE_BREAK, '$1 ').replace(/<\/?div>/g, (m) => (m.startsWith('</') ? '</p>' : '<p>'));
  for (const [pat, rep] of [[/<p>(?:\s|&nbsp;|&#160;)*<p>/, '<p>'], [/<\/p>(?:\s|&nbsp;|&#160;)*<\/p>/, '</p>']]) {
    const g = new RegExp(pat.source, 'g');
    while (pat.test(out)) out = out.replace(g, rep);
  }
  return out;
}

const SHORT_LINE = /<p>((?:(?!<\/p>|<br>|<ul|<h3)[\s\S]){1,90}?)<\/p>/y;
export function factsList(markup) {
  let pos = 0;
  const items = [];
  for (;;) {
    SHORT_LINE.lastIndex = pos;
    const m = SHORT_LINE.exec(markup);
    if (!m || m[1].replace(/<\/?(?:strong|b|em|i)>/g, '').includes('<')) break;
    // a sentence of body copy (no 'Label:', ends . ! ?) ends the block; it is never a fact (mirrors build_site.py)
    if (!m[1].includes(':') && /[.!?]\s*$/.test(m[1].replace(/<[^>]+>/g, ''))) break;
    items.push(m[1].trim());
    pos = SHORT_LINE.lastIndex;
  }
  if (items.length < 3 || !items.some((i) => i.includes(':'))) return markup;
  return '<ul class="facts">' + items.map((i) => `<li>${i}</li>`).join('') + '</ul>' + markup.slice(pos);
}

const HEADING_LINE = /<p>((?:[A-Z][A-Za-z'&/-]*)(?: (?:[A-Za-z'&/-]+)){0,4})<\/p>(?=\s*(?:<[uo]l>|<p>[^<]{20,}))/g;
export const plainHeadings = (markup) => markup.replace(HEADING_LINE, (m, h) => `<h3>${h}</h3>`);

const BULLET_LINE = /^\s*(?:[*•·▪–-]|&bull;|&#8226;)\s+([\s\S]*\S)\s*$/;
const LINE_SEPS = new Set(['<p>', '</p>', '<br>', '<div>', '</div>']);
export function bulletsToLists(markup) {
  const tokens = String(markup || '').split(/(<\/?p>|<br>|<\/?div>)/);
  const out = [];
  const items = [];
  let held = [];
  const flush = () => {
    if (!items.length) return;
    if (out.length && out[out.length - 1] === '<p>') {
      out.pop();
      if (held.length && held[0] === '</p>') held.shift();
    }
    out.push('<ul>' + items.map((i) => `<li>${i}</li>`).join('') + '</ul>');
    items.length = 0;
  };
  for (const t of tokens) {
    if (LINE_SEPS.has(t)) {
      (items.length ? held : out).push(t);
      continue;
    }
    const m = BULLET_LINE.exec(t);
    if (m) {
      items.push(m[1].trim());
      held = [];
      continue;
    }
    if (!t.trim() && items.length) continue;
    flush();
    out.push(...held);
    held = [];
    out.push(t);
  }
  flush();
  out.push(...held);
  return out.join('');
}

export function unwrapBoldLines(markup) {
  let out = String(markup || '').replace(/<(strong|b)>((?:\s|<br>|&nbsp;|&#160;)*)<\/\1>/g, '$2');
  out = out.replace(/(?:(?<=<p>)|(?<=<br>)|(?<=<li>)|^)\s*<(strong|b)>((?:(?!<\/?(?:strong|b)>)[\s\S])*?)<\/\1>\s*(?=<br>|<\/p>|<\/li>|$)/g, '$2');
  return out;
}

export function collapseBlankLines(markup) {
  // an empty <p></p> between two bare text runs (uk:strat:11351936) is the only thing separating them: keep it as a blank line
  let out = String(markup || '').replace(/([^>\s])[ \t]*<p>(?:\s|&nbsp;|&#160;|<br>)*<\/p>[ \t]*(?=[^<\s])/g, '$1<br><br>');
  out = out.replace(/<p>(?:\s|&nbsp;|&#160;|<br>)*<\/p>/g, '');
  out = out.replace(/(<p>)(?:\s*<br>)+\s*/g, '$1');
  out = out.replace(/\s*(?:<br>\s*)+(<\/p>)/g, '$1');
  out = out.replace(/(<\/p>|<\/ul>|<\/ol>|<\/h3>)(?:\s*<br>)+\s*/g, '$1');
  return out.replace(/(\s*<br>\s*){3,}/g, '<br><br>');
}

// A description is stored as employer HTML (imports) or plain text (console). Plain text renders as escaped
// paragraphs (validate.renderDescription); HTML goes through the allow-list above.
const LOOKS_HTML = /<\/?(p|br|ul|ol|li|div|b|strong|em|i|u|h[1-6]|a|span|table|tr|td|blockquote|o:p|st1:[a-z]+)\b[^>]*>/i;
// Plain text that holds entity codes (&nbsp; &lt; &#x2019; ...) from an HTML-to-text export shows the characters, not
// the codes: decoded once (semicolon required), then renderPlain escapes, so a decoded < or > is text, never markup.
// double-encoded markup (&lt;br&gt; &lt;/li&gt; ...) left over from an HTML-to-text export: the decoded formatting tokens
// are layout, not words. A closed list becomes a line break or nothing; every other decoded < > stays text (escaped later).
const FMT_BREAK = /<\/?(?:br|p|div|li|ul|ol|h[1-6]|tr|table)\s*\/?>/gi;
const FMT_DROP = /<\/?(?:b|strong|i|em|u|span|font|html|body|a)\s*\/?>/gi;
export function decodePlainEntities(s) {
  const t = String(s).replace(/&(#[0-9]+|#[xX][0-9a-fA-F]+|[a-zA-Z]+);/g, (m, e) => (e[0] === '#' ? unescapeHtml(m) : Object.prototype.hasOwnProperty.call(NAMED, e) ? NAMED[e] : m));
  return t === String(s) ? t : t.replace(FMT_BREAK, '\n').replace(FMT_DROP, '');
}
export function descriptionHtml(text, baseUrl, renderPlain) {
  const s = String(text || '');
  return LOOKS_HTML.test(s) ? sanitiseHtml(s, baseUrl) : renderPlain(decodePlainEntities(s));
}

// E06 / D-06: Strategies' HideContactDetails (job_promotions.hide_contact = 1). The employer asked for its contact
// details not to be shown, so the rendered advert loses every e-mail address, mailto:/tel: link and phone number;
// candidates apply through the board (the on-site form or the employer's own apply link). Mirrors build_site.py
// redact_contacts(). Phone: a run that starts with +, 0 or (0 and holds 9-15 digits (dates and salaries do not).
export const CONTACT_WITHHELD = '[contact details withheld: apply through GreenJobs]';
const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
const PHONE_RE = /(?<!\d)(?:\+|\(?0)[\d\s().-]{8,22}\d/g;
const CONTACT_LINK = /<a\b[^>]*\bhref\s*=\s*["']?\s*(?:mailto|tel):[^>]*>[\s\S]*?<\/a\s*>/gi;
function phoneHit(m) {
  const n = m.replace(/\D/g, '').length;
  return n >= 9 && n <= 15;
}
export function redactContacts(markup) {
  return String(markup ?? '')
    .replace(CONTACT_LINK, CONTACT_WITHHELD)
    .replace(EMAIL_RE, CONTACT_WITHHELD)
    .replace(PHONE_RE, (m) => (phoneHit(m) ? CONTACT_WITHHELD : m));
}
