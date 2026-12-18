// Live figures stamped into a static page as it is served (operator 11 Dec: "Number of live jobs need to be counted
// and shown. Anything gets added or removed, the counter moves."). The static pages (home, insights, guides, footer
// of every page) carry the job count of the moment they were built; the browser script (js/live.js) corrects it
// after load, but the page source, the <title> and the description kept the build-time number. stampLive writes the
// current figures into the same [data-live] slots and the "<n> live" head texts, exactly as live.js does, so the
// page leaves the edge already right. Pure string work: a page with no slot comes back unchanged.
const KEYS = ['n_jobs', 'n_disc', 'disc_pct', 'median'];
const SAFE = /^[0-9A-Za-z .,%€£/+\-]{1,24}$/; // a figure as the pages print it; anything else is never written

/** {key: text} for the [data-live] keys, from a /api/stats body (same as live.js liveValues); null when unusable. */
export function liveValues(stats) {
  const s = stats && stats.salary;
  if (!s || !Number.isInteger(s.n_jobs) || s.n_jobs < 0) return null;
  const out = {};
  for (const k of KEYS) {
    const t = String(s[k]);
    if (SAFE.test(t)) out[k] = t;
  }
  return out.n_jobs ? out : null;
}

const SLOT = /(<[a-z0-9]+\b[^>]*\bdata-live="([a-z_]+)"[^>]*>)([^<]*)(?=<\/)/gi;

export function stampLive(html, values) {
  if (!values || typeof html !== 'string' || !html.includes('data-live="')) return html;
  const first = /<[a-z0-9]+\b[^>]*\bdata-live="n_jobs"[^>]*>([^<]*)<\//i.exec(html);
  const baked = first ? first[1].trim() : '';
  let out = html.replace(SLOT, (m, tag, key) => {
    if (!Object.prototype.hasOwnProperty.call(values, key)) return m;
    return tag.replace(/(\bdata-count=")[^"]*(")/, `$1${values[key]}$2`) + values[key];
  });
  if (/^\d+$/.test(baked) && /^\d+$/.test(values.n_jobs) && baked !== values.n_jobs) {
    const end = out.indexOf('</head>');
    if (end > 0) out = out.slice(0, end).replace(new RegExp(`(^|[^\\d.,])${baked}(?= live\\b)`, 'g'), `$1${values.n_jobs}`) + out.slice(end);
  }
  return out;
}
