"""Read-only GETs: server-rendered board search counts and pagination per keyword."""

import json, re, urllib.request

H = {"User-Agent": "gj-evidence-readonly"}
out = []
for host in ["www.greenjobs.ie", "www.greenjobs.co.uk"]:
    for q in ["", "solar", "engineer", "ecology"]:
        req = urllib.request.Request(f"https://{host}/jobs/?q={q}", headers=H)
        r = urllib.request.urlopen(req)
        t = r.read().decode("utf-8", "replace")
        rows = len(re.findall(r'<article class="row', t))
        nxt = sorted(set(re.findall(r'href="(\?[^"]*page=\d+[^"]*)"', t)))
        hdr = re.findall(r"(\d+)\s+(?:live\s+)?(?:jobs?|roles?|results?)\b", t)[:3]
        out.append(
            {
                "host": host,
                "q": q,
                "url": r.geturl(),
                "rows_page1": rows,
                "page_links": nxt[:4],
                "count_text": hdr,
            }
        )
json.dump(
    out, open("/tmp/claude-0/s/097048707507/scratchpad/ssr_search.json", "w"), indent=1
)
for o in out:
    print(o)
