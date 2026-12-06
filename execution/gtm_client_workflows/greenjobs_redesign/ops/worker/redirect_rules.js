// Legacy-URL fallback rules for GreenJobs (pure; no I/O). The Cloudflare Bulk Redirects list
// (ops/generated/bulk_redirects.json) runs first; this Worker only sees what it missed.
// Table: ops/generated/worker_redirects.json (python3 ops/redirects.py build). Returns a 301 target URL or null.
// Every target carries the edition prefix (/ie/, /uk/): the Pages tree and the Worker routes serve only those
// paths (USER_IMPACT_DIFF X3). Filters use the keys the board reads: ?loc=<region name> (J14).

const slug = (s) => String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
const own = (o, k) => Boolean(o) && Object.prototype.hasOwnProperty.call(o, k);

export function redirectFor(urlString, table) {
  let u;
  try {
    u = new URL(urlString);
  } catch {
    return null;
  }
  const ed = own(table.hosts, u.hostname.toLowerCase()) ? table.hosts[u.hostname.toLowerCase()] : null;
  if (!ed) return null;
  const base = table.canonical[ed] + ((table.prefix && table.prefix[ed]) || `/${ed}`);
  const path = u.pathname;
  const lower = path.toLowerCase();
  const q = u.searchParams;
  const live = new Set(table.live_ids[ed] || []);
  // B4: the old Strategies staff admin (/jobboard/admin/...) -> the new staff console on the board host (Access-gated).
  // Checked first, so no other /jobboard/ rule (or the edition-home fallback) catches a staff bookmark.
  if (lower === '/jobboard/admin' || lower.startsWith('/jobboard/admin/')) return `${table.canonical[ed]}/admin/`;
  const job = (id) => (id && /^[A-Za-z0-9_-]+$/.test(id) && live.has(id) ? `${base}/jobs/${id}/` : `${base}/jobs/`);

  if (lower === '/jobboard/cands/jobresults.asp') {
    const r = q.get('lstVicinity') || q.get('lstRegion');
    const regions = table.regions[ed] || {};
    const key = slug(r);
    const name = r && own(regions, key) ? regions[key] : null;
    return name ? `${base}/jobs/?loc=${encodeURIComponent(name)}` : `${base}/jobs/`;
  }
  if (lower === '/jobboard/cands/jobview.asp') return job(q.get('v'));
  const pages = (table.pages && table.pages[ed]) || {};
  if (own(pages, lower)) return pages[lower];
  let m = path.match(/^\/jobs\/([A-Za-z0-9_-]+)\/[^/]+\.asp$/i);
  if (m) return job(m[1]);
  m = path.match(/^\/browse-jobs\/([A-Za-z0-9_.-]+)\/?$/i);
  if (m) {
    const canonical = `/browse-jobs/${m[1].toLowerCase()}/`;
    // One normalising hop (the bulk list holds the lowercase form); an already-canonical miss goes to the board.
    return path !== canonical ? `https://${u.hostname.toLowerCase()}${canonical}` : `${base}/jobs/`;
  }
  if (lower.startsWith('/browse-jobs/')) return `${base}/jobs/`;
  if (lower.startsWith('/jobboard/') || lower.endsWith('.asp')) return `${base}/`;
  return null;
}
