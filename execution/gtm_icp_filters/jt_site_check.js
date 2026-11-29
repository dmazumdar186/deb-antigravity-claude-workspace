// jt_site_check.js: read-only Playwright site check for jt_trigger_candidates.py.
// usage: node jt_site_check.js [--mode check|resolve] <in.json> <out.jsonl>
// check   in.json: [{"domain": "...", "token": "..."}]. One JSON line per domain in out.jsonl.
// resolve in.json: [{"key": "...", "candidates": [{"domain": "x.com", "need": ["phrase", ...]}]}].
//         Accepts the first candidate whose homepage answers 200, is not a parked/for-sale page, and whose
//         title or body contains every `need` phrase (whole words, case-insensitive). One line per key.
// Desktop 1440, Chrome UA, 30 s timeout, concurrency 6. No form posts, no clicks: GETs only.
const fs = require("fs");
const { chromium } = require("playwright");

const UA =
  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36";
const TIMEOUT = 30000;
const CONCURRENCY = 6;
const NO_RESULTS =
  /(nothing found|no results|nothing matched|did not match any|no posts found|sorry, but nothing|0 results|no matches|couldn['’]t find|could not find|no products were found|no items found|returned no results)/i;

function tokenRegex(token) {
  const esc = token.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  // All-caps acronyms (VA, GSA) match case-sensitively; words match case-insensitively.
  const flags = /^[A-Z0-9&]+$/.test(token) ? "g" : "gi";
  return new RegExp(`(^|[^A-Za-z0-9])${esc}(?=$|[^A-Za-z0-9])`, flags);
}
const count = (text, re) => (text.match(re) || []).length;
const RESOLVE_TIMEOUT = 15000;
const PARKED =
  /(domain (name )?(is |may be )?for sale|\.(com|net|org|us|co) is for sale|aftermarket\.com|buy this domain|this domain is parked|parked free|domain parking|hugedomains|sedo domain|dan\.com|afternic|godaddy\.com\/domainsearch|is available for purchase)/i;

function phraseRegex(phrase) {
  const esc = phrase
    .split(/\s+/)
    .map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
    .join("[\\s\\-&.,]+");
  return new RegExp(`(^|[^A-Za-z0-9])${esc}(?=$|[^A-Za-z0-9])`, "i");
}

async function resolve(ctx, item) {
  const out = { key: item.key, domain: "", tried: [] };
  for (const cand of item.candidates) {
    for (const url of [`https://${cand.domain}/`, `https://www.${cand.domain}/`]) {
      let note;
      // A fresh page per URL: a late redirect on a reused page interrupts the next goto.
      const page = await ctx.newPage();
      try {
        try {
          const resp = await page.goto(url, { waitUntil: "domcontentloaded", timeout: RESOLVE_TIMEOUT });
          await page.waitForTimeout(1000);
          const status = resp ? resp.status() : 0;
          const title = await page.title().catch(() => "");
          const body = await page.evaluate(() => (document.body ? document.body.innerText : "")).catch(() => "");
          const text = title + "\n" + body;
          if (status !== 200) note = `HTTP ${status}`;
          else if (PARKED.test(text)) note = "parked";
          else if (!cand.need.every((p) => phraseRegex(p).test(text))) note = "name not on page";
          else {
            out.domain = cand.domain;
            out.status = status;
            out.final_url = page.url();
            out.title = title.slice(0, 120);
            out.tried.push(`${url} ok`);
            return out;
          }
        } catch (e) {
          note = String(e.message || e).split("\n")[0].slice(0, 80);
        }
      } finally {
        await page.close().catch(() => {});
      }
      out.tried.push(`${url} ${note}`);
      // Unknown host (direct DNS, or the egress proxy refusing the tunnel): www. will fail too.
      if (/ERR_NAME_NOT_RESOLVED|ERR_TUNNEL_CONNECTION_FAILED/.test(note)) break;
    }
  }
  return out;
}

async function pageFacts(page) {
  return page.evaluate(() => {
    const meta = (n) => {
      const el = document.querySelector(`meta[name="${n}" i]`);
      return el ? el.getAttribute("content") || "" : null;
    };
    const footerEl = document.querySelector("footer, #footer, .footer, .site-footer");
    let footer = footerEl ? footerEl.innerText : "";
    const body = document.body ? document.body.innerText : "";
    const m = (footer || body).match(/(©|&copy;|copyright)[^\n]{0,80}/i);
    return {
      text: body,
      title: document.title || "",
      copyright: m ? m[0].trim() : "",
      viewport: meta("viewport") !== null,
      generator: meta("generator") || "",
      links: Array.from(document.querySelectorAll("a[href]"))
        .filter((a) => !a.closest("header, nav, footer, form"))
        .map((a) => [a.getAttribute("href") || "", (a.innerText || "").trim()]),
    };
  });
}

async function check(ctx, item) {
  const out = { domain: item.domain, token: item.token };
  const re = tokenRegex(item.token);
  const page = await ctx.newPage();
  try {
    let resp = null;
    let lastErr = "";
    for (const url of [`https://${item.domain}/`, `https://www.${item.domain}/`, `http://${item.domain}/`]) {
      try {
        resp = await page.goto(url, { waitUntil: "domcontentloaded", timeout: TIMEOUT });
        await page.waitForTimeout(1500);
        break;
      } catch (e) {
        lastErr = String(e.message || e).split("\n")[0];
      }
    }
    if (!resp) {
      out.error = lastErr || "no response";
      return out;
    }
    out.home_status = resp.status();
    out.final_url = page.url();
    const home = await pageFacts(page);
    out.home_has_token = count(home.text, tokenRegex(item.token)) > 0;
    out.copyright = home.copyright;
    out.viewport = home.viewport;
    out.generator = home.generator;
    if (out.home_status >= 400) out.error = `homepage HTTP ${out.home_status}`;

    const origin = new URL(out.final_url).origin;
    const searchUrl = `${origin}/?s=${encodeURIComponent(item.token)}`;
    out.search_url = searchUrl;
    try {
      const sr = await page.goto(searchUrl, { waitUntil: "domcontentloaded", timeout: TIMEOUT });
      await page.waitForTimeout(1500);
      const s = await pageFacts(page);
      const finalSearch = page.url();
      out.search_status = sr ? sr.status() : 0;
      const keptQuery = /[?&]s=/.test(finalSearch) || /\/search\//.test(finalSearch);
      const sameAsHome = s.text.trim() === home.text.trim();
      out.search_supported = out.search_status < 400 && keptQuery && !sameAsHome;
      if (!out.search_supported)
        out.search_note = out.search_status >= 400 ? `HTTP ${out.search_status}` : sameAsHome ? "homepage again" : "query dropped";
      out.search_token_count = count(s.text, re);
      out.search_no_results = NO_RESULTS.test(s.text);
      out.search_result_links = s.links.filter(
        ([href, txt]) => !/[?&]s=/.test(href) && (count(href, tokenRegex(item.token)) > 0 || count(txt, tokenRegex(item.token)) > 0)
      ).length;
    } catch (e) {
      out.search_supported = false;
      out.search_note = "error: " + String(e.message || e).split("\n")[0].slice(0, 120);
    }
  } catch (e) {
    out.error = String(e.message || e).split("\n")[0].slice(0, 200);
  } finally {
    await page.close().catch(() => {});
  }
  return out;
}

(async () => {
  let args = process.argv.slice(2);
  let mode = "check";
  if (args[0] === "--mode") {
    mode = args[1];
    args = args.slice(2);
  }
  if (!["check", "resolve"].includes(mode)) throw new Error(`unknown mode ${mode}`);
  const [inPath, outPath] = args;
  const items = JSON.parse(fs.readFileSync(inPath, "utf8"));
  fs.writeFileSync(outPath, "");
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ userAgent: UA, viewport: { width: 1440, height: 900 }, ignoreHTTPSErrors: true });
  let i = 0;
  async function worker() {
    while (i < items.length) {
      const item = items[i++];
      let res;
      const fail = (msg) =>
        mode === "resolve" ? { key: item.key, domain: "", error: msg } : { domain: item.domain, token: item.token, error: msg };
      try {
        res = await Promise.race([
          mode === "resolve" ? resolve(ctx, item) : check(ctx, item),
          new Promise((r) => setTimeout(() => r(fail(`${mode} timeout`)), mode === "resolve" ? 8 * RESOLVE_TIMEOUT : 4 * TIMEOUT)),
        ]);
      } catch (e) {
        res = fail(String(e).slice(0, 200));
      }
      fs.appendFileSync(outPath, JSON.stringify(res) + "\n");
    }
  }
  await Promise.all(Array.from({ length: Math.min(CONCURRENCY, items.length) }, worker));
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(2);
});
