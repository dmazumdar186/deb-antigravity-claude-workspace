// Offline sign-in redirect probe (synthetic token, no network). Usage: node probe.mjs <worker src/index.js>
const mod = await import(process.argv[2]);
const h = mod.createHandler({ mailTransport: async () => ({ ok: true }), originFetch: async () => new Response('pages', { status: 200 }) });
const T = 'SYNTHETIC_TOKEN_abc123';
const envs = {
  prod_ie: { HOST_SITE_MAP: JSON.stringify({ 'greenjobs.ie': 'ie', 'www.greenjobs.ie': 'ie' }), CANONICAL_ORIGIN_IE: 'https://www.greenjobs.ie', CANONICAL_ORIGIN_UK: 'https://www.greenjobs.co.uk', ACCOUNTS_ENABLED: '1' },
  prod_uk: { HOST_SITE_MAP: JSON.stringify({ 'greenjobs.co.uk': 'uk', 'www.greenjobs.co.uk': 'uk' }), CANONICAL_ORIGIN_IE: 'https://www.greenjobs.ie', CANONICAL_ORIGIN_UK: 'https://www.greenjobs.co.uk', ACCOUNTS_ENABLED: '1' },
  stg_ie: { HOST_SITE_MAP: JSON.stringify({ 'greenjobs-platform-staging.greenjobs.workers.dev': 'ie', 'greenjobs-gj-stg-ie.pages.dev': 'ie' }), CANONICAL_ORIGIN_IE: 'https://greenjobs-gj-stg-ie.pages.dev', CANONICAL_ORIGIN_UK: 'https://greenjobs-gj-stg-uk.pages.dev', ACCOUNTS_ENABLED: '1' },
};
const hosts = { prod_ie: ['greenjobs.ie', 'www.greenjobs.ie'], prod_uk: ['greenjobs.co.uk', 'www.greenjobs.co.uk'], stg_ie: ['greenjobs-platform-staging.greenjobs.workers.dev', 'greenjobs-gj-stg-ie.pages.dev'] };
const paths = (e) => [`/ie/account/verify?t=${T}`, `/ie/account/verify/?t=${T}&utm=x`, `/uk/account/verify?t=${T}`, `/ie/account/`, `/uk/account/`];
const rows = [];
for (const [ek, env] of Object.entries(envs)) {
  env.DB = { prepare() { throw new Error('nodb'); }, batch() { throw new Error('nodb'); } };
  for (const host of hosts[ek]) for (const p of paths(ek)) for (const m of ['GET', 'HEAD', 'POST']) {
    const init = { method: m, headers: { Accept: 'text/html', Origin: `https://${host}` } };
    if (m === 'POST') { init.body = `t=${T}`; init.headers['Content-Type'] = 'application/x-www-form-urlencoded'; }
    let r, note = '';
    try { r = await h.fetch(new Request(`https://${host}${p}`, init), env, { waitUntil() {} }); }
    catch (e) { note = 'reached app: ' + String(e.message).slice(0, 30); }
    const loc = r?.headers.get('location') || '';
    rows.push({ env: ek, host, path: p, m, status: r?.status ?? 'ERR', loc, cache: r?.headers.get('cache-control') || '', tokenInLoc: loc.includes(T), note });
  }
}
console.log(JSON.stringify(rows));
