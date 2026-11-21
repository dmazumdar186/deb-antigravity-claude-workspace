// GAP J16: the old Strategies feed URL /jobboard/xmlfeeds/jobfeed.asp (footer "RSS Feed" on both live boards,
// ops/legacy_feeds.json) answers RSS 2.0 built from the same live-jobs query as /sitemap-jobs.xml.
import assert from 'node:assert/strict';
import test from 'node:test';
import { makeWorld, seedJob, workerModule } from './helpers.mjs';

const get = (w, host, path) => w.fetch(new Request(`https://${host}${path}`));
const items = (xml) => xml.match(/<item>[\s\S]*?<\/item>/g) || [];

test('legacy RSS feed: both boards, bare + www, any ?type=, only live jobs of the host site', async () => {
  const w = await makeWorld();
  seedJob(w, { site: 'ie', title: 'Ecologist', employer: 'Acme', posted_at: '2026-11-03T09:00:00Z' });
  seedJob(w, { site: 'ie', title: 'Closed role', status: 'closed' });
  seedJob(w, { site: 'uk', title: 'Solar Designer', employer: 'Sun Ltd' });
  for (const [host, site, title, other] of [['greenjobs.ie', 'ie', 'Ecologist', 'Solar Designer'], ['www.greenjobs.ie', 'ie', 'Ecologist', 'Solar Designer'],
    ['greenjobs.co.uk', 'uk', 'Solar Designer', 'Ecologist'], ['www.greenjobs.co.uk', 'uk', 'Solar Designer', 'Ecologist']]) {
    for (const q of ['?type=RSS', '?type=Indeed', '']) {
      const r = await get(w, host, `/jobboard/xmlfeeds/jobfeed.asp${q}`);
      assert.equal(r.status, 200, `${host} ${q}`);
      assert.match(r.headers.get('Content-Type'), /^application\/rss\+xml/);
      assert.match(r.headers.get('Cache-Control'), /s-maxage=300/);
      const xml = await r.text();
      assert.match(xml, /^<\?xml version="1.0" encoding="UTF-8"\?>\n<rss version="2.0"/);
      assert.equal(items(xml).length, 1, `${host}: one live job`);
      assert.match(xml, new RegExp(`<title>${title}</title><link>https://[^<]+/${site}/jobs/[^<]+/</link>`));
      assert.doesNotMatch(xml, new RegExp(other));
      assert.doesNotMatch(xml, /Closed role/);
    }
  }
  const ie = await (await get(w, 'greenjobs.ie', '/JobBoard/XMLFeeds/JobFeed.asp?type=RSS')).text();  // ASP paths are case-insensitive
  assert.match(ie, /<dc:creator>Acme<\/dc:creator>/);
  assert.match(ie, /<pubDate>Tue, 03 Nov 2026 00:00:00 GMT<\/pubDate>/);
  assert.doesNotMatch((await get(w, 'greenjobs.ie', '/jobboard/xmlfeeds/other.asp')).headers.get('Content-Type') || '', /rss/);
});

test('legacy RSS feed: title, link, employer, summary are XML-escaped; no raw markup survives', async () => {
  const w = await makeWorld();
  seedJob(w, { site: 'uk', title: 'R&D <Lead> "Wind"', employer: "O'Neill & Sons <b>", summary: 'Pay > 50k & <script>alert(1)</script>\u0001' });
  const xml = await (await get(w, 'greenjobs.co.uk', '/jobboard/xmlfeeds/jobfeed.asp?type=RSS')).text();
  assert.match(xml, /<title>R&amp;D &lt;Lead&gt; &quot;Wind&quot;<\/title>/);
  assert.match(xml, /<dc:creator>O&apos;Neill &amp; Sons &lt;b&gt;<\/dc:creator>/);
  assert.match(xml, /<description>Pay &gt; 50k &amp; &lt;script&gt;alert\(1\)&lt;\/script&gt;<\/description>/);
  assert.doesNotMatch(xml, /<script>|<b>|\u0001/);
});

test('rssFeed / xmlEsc / rfc822 units', async () => {
  const { rssFeed, xmlEsc, rfc822 } = await workerModule('routes/board.js');
  assert.equal(xmlEsc(`a&b<c>"d"'e`), 'a&amp;b&lt;c&gt;&quot;d&quot;&apos;e');
  assert.equal(rfc822('2026-11-21'), 'Sat, 21 Nov 2026 00:00:00 GMT');
  assert.equal(rfc822(''), '');
  const xml = rssFeed([{ title: 't', url: 'https://x/ie/jobs/1/?a=1&b=2', employer: 'e', summary: 's', posted: '' }], 'ie', 'https://x', '2026-11-21');
  assert.match(xml, /<link>https:\/\/x\/ie\/jobs\/1\/\?a=1&amp;b=2<\/link>/);
  assert.doesNotMatch(xml, /<pubDate>/);  // a job without a posted date carries no pubDate rather than a wrong one
  assert.equal(items(rssFeed([], 'uk', 'https://x', '2026-11-21')).length, 0);
});
