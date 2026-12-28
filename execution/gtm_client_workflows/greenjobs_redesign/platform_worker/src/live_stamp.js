// Live figures stamped into a static page as it is served (operator 11 Dec: "Number of live jobs need to be counted
// and shown. Anything gets added or removed, the counter moves."). The static pages (home, insights, guides, footer
// of every page) carry the job count of the moment they were built; the browser script (js/live.js) corrects it
// after load, but the page source, the <title> and the description kept the build-time number. stampLive writes the
// current figures into the same [data-live] slots and the "<n> live" head texts, exactly as live.js does, so the
// page leaves the edge already right. Pure string work: a page with no slot comes back unchanged.
import { edition, esc, qs } from './render/lib.js';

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
  const live = (list) => list.filter((x) => x && x.n > 0 && x.on_map !== false).length;
  if (Array.isArray(stats.sectors)) out.n_sectors = String(live(stats.sectors));
  if (Array.isArray(stats.regions)) out.n_regions = String(live(stats.regions));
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

// H30 (28 Dec): the numbers per sector, per salary band and per market page, which a page read without scripts (search
// engines, AI assistants) still showed as built. Each block is the markup build_site.py writes, from the same stats
// answer; a block whose data is missing or malformed stays as built.
const count = (n) => Number.isInteger(n) && n >= 0;
const cell = (v) => `<td class="num">${esc(v)}</td>`;
const ROWS = {
  sectors: (s) => s.sectors.map((x) => `<a class="secrow" data-secrow="${esc(x.name)}" href="../jobs/index.html?sector=${qs(x.name)}"><span><i style="background:${esc(x.color)}"></i>${esc(x.name)}</span><b class="num">${x.n}</b></a>`),
  bands: (s, sym) => s.bands.map((b) => `<tr><th scope="row">${esc(sym)}${esc(b.l)}</th>${cell(b.n)}</tr>`),
  regions: (s) => s.regions.filter((r) => r.on_map).map((r) => `<a href="jobs/index.html?loc=${qs(r.name)}"${r.n ? '' : ' class="is-zero"'}><span>${esc(r.name)}</span><b class="num">${r.n}</b></a>`),
  off_map: (s) => {
    const rows = s.regions.filter((r) => !r.on_map && r.n > 0);
    const total = rows.reduce((t, r) => t + r.n, 0);
    return rows.length ? [` ${total} ${total === 1 ? 'role is' : 'roles are'} not on the map: ${rows.map((r) => `<a href="jobs/index.html?loc=${qs(r.name)}">${esc(r.name)} (${r.n})</a>`).join(', ')}.`] : [];
  },
  sector_pay: (s) => s.sectors.map((x) => `<tr><th scope="row">${esc(x.name)}</th>${cell(x.n)}${cell(x.n_disc)}${cell(`${x.disc_pct}%`)}${cell(x.median)}</tr>`),
};

/** The home map (UK): data-counts, which main.js reads, and each region's number and colour step, as build_site.map_svg writes them. */
function stampMap(html, regions) {
  if (!regions.length || !html.includes(' data-live-map')) return html;
  const n = new Map(regions.filter((r) => r.on_map).map((r) => [esc(r.name), r.n]));
  const max = Math.max(0, ...n.values());
  const json = esc(JSON.stringify(Object.fromEntries(regions.filter((r) => r.on_map).map((r) => [r.name, r.n]))));
  return html.replace(/(\bdata-home-map data-counts=")[^"]*/, (m, tag) => tag + json)
    .replace(/<g class="gmap__r(?: is-zero)?" data-region="([^"]*)"([^>]*?) data-n="\d+" data-lvl="\d"([^>]*>(?:(?!<\/g>)[\s\S])*?<text [^>]*?)(?: class="is-zero")?>\d+(?=<\/text>)/g, (m, name, attrs, body) => {
      if (!n.has(name)) return m;
      const v = n.get(name);
      const lvl = v === 0 ? 0 : v >= max * 0.6 ? 3 : v >= max * 0.25 ? 2 : 1;
      return `<g class="gmap__r${v ? '' : ' is-zero'}" data-region="${name}"${attrs} data-n="${v}" data-lvl="${lvl}"${body}${v ? '' : ' class="is-zero"'}>${v}`;
    });
}

/** The whole page: stampLive's slots, then the sector tiles, the row lists and the market-page counts. */
export function stampPage(html, stats, site) {
  const values = liveValues(stats);
  let out = stampLive(html, values);
  if (!values || typeof out !== 'string' || !out.includes('data-live-')) return out;
  const all = (Array.isArray(stats.sectors) ? stats.sectors : []).filter((x) => x && typeof x.name === 'string' && count(x.n));
  const bands = (Array.isArray(stats.salary.bands) ? stats.salary.bands : []).filter((b) => b && count(b.n));
  const regions = (Array.isArray(stats.regions) ? stats.regions : []).filter((r) => r && typeof r.name === 'string' && count(r.n));
  const data = { sectors: all.filter((x) => x.n > 0), bands, regions };
  const has = { sectors: data.sectors.length, bands: bands.length, regions: regions.length, off_map: regions.length, sector_pay: data.sectors.length && data.sectors.every((x) => count(x.n_disc)) };
  out = out.replace(/(<(div|tbody|span)\b[^>]*\bdata-live-rows="([a-z_]+)"[^>]*>)[\s\S]*?(?=<\/\2>)/g,
    (m, tag, el, key) => (Object.hasOwn(ROWS, key) && has[key] ? tag + ROWS[key](data, edition(site).sym).join('') : m));
  if (values.n_sectors) out = out.replace(/(<span data-live-sectors>[^<]*<b class="num">)\d+/g, (m, tag) => tag + values.n_sectors);
  out = stampMap(out, regions);
  const tile = new Map(all.map((x) => [esc(x.name), x]));
  out = out.replace(/(<a\b[^>]*\bdata-live-sector="([^"]*)"[^>]*>(?:(?!<\/a>)[\s\S])*?<p class="n num">)\d+<small>[^<]*(?=<\/small>)/g, (m, before, name) => {
    const x = tile.get(name);
    return x ? `${before}${x.n}<small>${x.n === 1 ? 'role' : 'roles'} · ${esc(x.stat || 'no disclosed salaries yet')}` : m;
  });
  const landing = new Map((Array.isArray(stats.landings) ? stats.landings : []).filter((x) => x && count(x.n)).map((x) => [x.slug, x.n]));
  return out.replace(/(<span\b[^>]*\bdata-live-landing="([^"]*)"[^>]*>)[^<]*/g, (m, tag, slug) => (landing.has(slug) ? `${tag}· ${landing.get(slug)} live` : m));
}
