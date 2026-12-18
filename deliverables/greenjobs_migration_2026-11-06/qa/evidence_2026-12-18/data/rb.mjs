const mod = await import(process.argv[2]);
const h = mod.createHandler({ originFetch: async (req) => new Response('PAGES:' + new URL(req.url).pathname, { status: 200 }) });
const base = { CANONICAL_ORIGIN_IE: 'https://www.greenjobs.ie', CANONICAL_ORIGIN_UK: 'https://www.greenjobs.co.uk', ACCOUNTS_ENABLED: '1', DB: { prepare() { throw new Error('nodb'); }, batch() { throw new Error('nodb'); } } };
const cases = [['ie', 'www.greenjobs.ie', '/uk/account/'], ['ie', 'www.greenjobs.ie', '/uk/jobs/'], ['ie', 'www.greenjobs.ie', '/uk/account/verify?t=X'], ['uk', 'www.greenjobs.co.uk', '/ie/'], ['uk', 'www.greenjobs.co.uk', '/ie/account/']];
const out = [];
for (const [s, host, p] of cases) for (const m of ['GET', 'POST']) {
  const env = { ...base, HOST_SITE_MAP: JSON.stringify({ [host]: s }) };
  const init = { method: m, headers: { Accept: 'text/html' } }; if (m === 'POST') { init.body = 'email=a%40b.c'; init.headers['Content-Type'] = 'application/x-www-form-urlencoded'; }
  let st, loc = '', body = '';
  try { const r = await h.fetch(new Request(`https://${host}${p}`, init), env, { waitUntil() {} }); st = r.status; loc = r.headers.get('location') || ''; body = (await r.text()).slice(0, 40); } catch (e) { st = 'THROW ' + e.message.slice(0, 30); }
  out.push(`${host}${p} ${m} -> ${st} ${loc} ${body.replace(/\s+/g, ' ')}`);
}
console.log(out.join('\n'));
