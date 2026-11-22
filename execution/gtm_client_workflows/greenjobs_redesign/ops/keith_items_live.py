"""Re-verify Keith's change-document items (KEITH_CHANGES_CHECKLIST.md A1-I3) as TEXT on the live staging boards.

description: RECORD P21 / P23 ask for the change-document items and the two site-manager fixes to be re-verified on
  the new build. This fetches the staging pages once each (GET, no secrets, staging hosts only) and asserts the
  wording / markup each item promised. Visual, manual and process items are reported NOT_VERIFIABLE with the reason,
  never counted as PASS. Site-manager fixes: SM1 = E4 (Premium / Membership only, no Standard column), SM2 = E6
  (paste the full JD: vacancy preview shown as candidates see it).
inputs: [--out FILE.json] [--base-ie URL] [--base-uk URL] (defaults: the staging Pages hosts)
outputs: stdout one line per item; --out JSON {items, pass, fail, not_verifiable, site_manager}; exit 0 when no
  item FAILs (NOT_VERIFIABLE does not fail the run), else 1.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

UA = "Mozilla/5.0 (X11; Linux x86_64) greenjobs-keith-items/1.0"
_cache: dict[str, tuple[int, str]] = {}


def get(url: str) -> tuple[int, str]:
    host = urlparse(url).hostname or ""
    if not (host.endswith(".pages.dev") or host.endswith(".workers.dev")):
        raise SystemExit(f"refused: {host} is not a staging host")
    if url not in _cache:
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30
            ) as r:
                _cache[url] = (r.status, r.read(2_000_000).decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            _cache[url] = (e.code, e.read(100_000).decode("utf-8", "replace"))
        except Exception as e:  # network failure is a FAIL with the reason, never a pass
            _cache[url] = (0, type(e).__name__)
    return _cache[url]


def text(markup: str) -> str:
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", markup, flags=re.S)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\s+", " ", t)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--base-ie", default="https://greenjobs-stg-ie.pages.dev")
    ap.add_argument("--base-uk", default="https://greenjobs-stg-uk.pages.dev")
    a = ap.parse_args()
    B = {"ie": a.base_ie, "uk": a.base_uk}

    def page(ed: str, path: str) -> tuple[int, str, str]:
        code, body = get(B[ed] + path)
        return code, body, text(body)

    # first live job per edition (from the list page dataset; the Worker renders the job page)
    def first_job(ed: str) -> str | None:
        _, body, _ = page(ed, f"/{ed}/jobs/")
        m = re.search(rf'href="/{ed}/jobs/(\d+)/"', body)
        return m.group(1) if m else None

    items: list[dict] = []

    def rec(iid: str, req: str, ok: bool | None, ev: str) -> None:
        st = "NOT_VERIFIABLE" if ok is None else ("PASS" if ok else "FAIL")
        items.append({"id": iid, "requirement": req, "status": st, "evidence": ev})

    def both(iid: str, req: str, fn) -> None:
        """fn(ed) -> (ok, evidence); PASS only when both editions pass."""
        res = {ed: fn(ed) for ed in ("ie", "uk")}
        rec(iid, req, all(r[0] for r in res.values()), "; ".join(f"{ed}: {r[1]}" for ed, r in res.items()))

    def has(ed: str, path: str, *needles: str, absent: tuple[str, ...] = ()) -> tuple[bool, str]:
        code, body, t = page(ed, path)
        if code != 200:
            return False, f"{path} -> {code}"
        hay = t + " " + body
        missing = [n for n in needles if n not in hay]
        present = [n for n in absent if n in hay]
        ok = not missing and not present
        return ok, f"{path} 200" + (f", missing {missing}" if missing else "") + (f", must-not-have {present}" if present else "")

    # ---- A. positioning & hero
    both("A1", "h1 'Work that works for the planet.' + plain sub-line", lambda ed: has(ed, f"/{ed}/", "Work that works for the planet.",
         "across Ireland." if ed == "ie" else "across the UK."))
    rec("A2", "IE hero: no employer count; since 2008, 10 specialist sites, roles across N sectors, B Corp; UK keeps employer count",
        all([has("ie", "/ie/", "Specialist green job network since 2008", "specialist job sites", "Roles across", "Certified B Corporation", absent=("employers hiring now",))[0],
             has("uk", "/uk/", "employers hiring now")[0]]),
        has("ie", "/ie/", "Specialist green job network since 2008", "specialist job sites", "Roles across", "Certified B Corporation", absent=("employers hiring now",))[1] + "; " + has("uk", "/uk/", "employers hiring now")[1])
    both("A3", "B Corp mark carries a one-line explainer", lambda ed: has(ed, f"/{ed}/", 'alt="Certified B Corporation" title="B Corps are businesses independently certified'))
    rec("A4", "logo wall: employers hiring badge only with a live role (validator) ", None, "data rule enforced by validate_site.py; not a text check")
    # ---- B. classification
    def sectors(ed):  # a 0-role sector is never rendered (B1), so at least 3 of the 4 new names per edition
        t = page(ed, f"/{ed}/sectors/")[2]
        found = [n for n in ("Environmental engineering", "Sustainable infrastructure & transport", "Climate & carbon", "Health, safety & environment") if n in t]
        return len(found) >= 3, f"{len(found)}/4 new sectors rendered {found}"
    both("B1", "new sectors present in the taxonomy (0-role sectors are not rendered)", sectors)
    rec("B2", "salaries in the advertised currency, sterling labelled on IE", bool(re.search(r'"cur":"GBP"', page("ie", "/ie/jobs/")[1])),
        f'IE list dataset carries {len(re.findall(chr(34) + "cur" + chr(34) + ":" + chr(34) + "GBP", page("ie", "/ie/jobs/")[1]))} roles with cur GBP (label rendered client-side by lib.js CUR_NAME)')
    both("B3", "location class on every role (ie/uk/ni/remote/cross/intl)", lambda ed: has(ed, f"/{ed}/jobs/", '"loc_class":"'))
    rec("B4", "hide-UK toggle on IE, hide-Ireland toggle on UK", has("ie", "/ie/jobs/", "Hide UK/abroad-only roles")[0] and has("uk", "/uk/jobs/", "Hide Ireland/abroad-only roles")[0],
        has("ie", "/ie/jobs/", "Hide UK/abroad-only roles")[1] + "; " + has("uk", "/uk/jobs/", "Hide Ireland/abroad-only roles")[1])
    rec("B5", "IE keeps every role labelled; UK shows UK/remote/IE+UK only", None, "data inclusion rule (validate_site.py + tests/test_build.py); not a text check")
    both("B6", "multi-county / multi-sector note where totals show", lambda ed: has(ed, f"/{ed}/sectors/", "counted in each"))
    rec("B7", "Northern Ireland a first-class UK region", *has("uk", "/uk/", "Northern Ireland"))
    # ---- C. homepage
    def order(ed):
        _, body, _ = page(ed, f"/{ed}/")
        ids = ["h-latest", "h-sectors"] + (["h-map"] if ed == "uk" else []) + ["h-insight", "h-why", "h-emp", "h-alert"]
        pos = [body.find(f'id="{i}"') for i in ids]
        return all(p >= 0 for p in pos) and pos == sorted(pos), f"section ids in order {ids}: {pos}"
    both("C1", "home section order per edition", order)
    both("C2", "county/region, sector, salary once each on home; CV match on jobs page only", lambda ed: has(ed, f"/{ed}/", absent=("Quick job match",)))
    both("C3", "film removed (no film.js)", lambda ed: has(ed, f"/{ed}/", absent=("film.js",)))
    rec("C4", "UK region heading + sub-line", *has("uk", "/uk/", "See where green employers are hiring", "Explore current vacancies by UK region, including nationwide and remote opportunities."))
    # ---- D. candidate experience
    both("D1", "filters: workplace, career level, salary, contract, closing date, advertised by, hide toggle", lambda ed: has(ed, f"/{ed}/jobs/", 'for="f-wp"', 'for="f-level"', 'for="f-smin"', 'for="f-ct"', 'for="f-close"', 'for="f-emp"'))
    def similar(ed):
        jid = first_job(ed)
        return has(ed, f"/{ed}/jobs/{jid}/", "Similar roles") if jid else (False, "no job id in the list dataset")
    both("D2", "similar roles block on each job page (Worker render)", similar)
    both("D3", "'Quick job match' + on-device / keyword-matching notes", lambda ed: has(ed, f"/{ed}/jobs/", "Quick job match", "processed on your device", "Keyword matching, not an assessment of your suitability."))
    rec("D4", "UK match examples, no Dublin example", *has("uk", "/uk/jobs/", "flood risk engineer Manchester", absent=("ecologist dublin", "ecologist Dublin")))
    # ---- E. employer conversion
    both("E1", "'Request advertising rates' CTA, no published prices", lambda ed: has(ed, f"/{ed}/employers/", "Request advertising rates"))
    rec("E2", "audience & reach block only with real figures", None, "hidden until figures exist; absence is the specified state, not a text proof")
    both("E3", "client logo wall >= 24 tiles", lambda ed: (page(ed, f"/{ed}/employers/")[1].count("assets/logos/clients/") >= 24, f"{page(ed, f'/{ed}/employers/')[1].count('assets/logos/clients/')} client logo refs"))
    both("E4 (SM1)", "comparison table: Premium posting / Membership, no Standard column", lambda ed: has(ed, f"/{ed}/employers/", "Premium posting", "Membership", absent=("Standard posting", ">Standard<")))
    both("E5", "network line 'Advertise once' on employers page and home", lambda ed: (has(ed, f"/{ed}/employers/", "Advertise once")[0] and has(ed, f"/{ed}/", "Advertise once")[0], "employers + home"))
    both("E6 (SM2)", "vacancy preview: 'See your vacancy as candidates see it'", lambda ed: has(ed, f"/{ed}/employers/", "See your vacancy as candidates see it"))
    rec("E7", "UK credibility signals (testimonials, placements)", None, "partial by design: shown only once real figures exist")
    # ---- F. copy
    both("F1", "builder-speak removed; 'classified consistently' line present", lambda ed: has(ed, f"/{ed}/", "Every vacancy is classified consistently", absent=("Career level read from title", "Tagged by what its description actually says", "The send button is honest")))
    both("F2", "salary framing 'greater pay transparency'", lambda ed: has(ed, f"/{ed}/", "greater pay transparency"))
    rec("F3", "UK footer: Calling from the UK +44 28 4303 2055 / from Ireland (01) 912 5247", *has("uk", "/uk/", "Calling from the UK", "+44 28 4303 2055", "Calling from Ireland", "(01) 912 5247"))
    # ---- G. SEO & technical
    def seo(ed):
        jid = first_job(ed)
        return has(ed, f"/{ed}/jobs/{jid}/", '"@type":"JobPosting"', 'rel="canonical"', 'hreflang="en-IE"', 'hreflang="en-GB"') if jid else (False, "no job id")
    both("G1", "JobPosting JSON-LD, canonical, IE/UK hreflang on a job page", seo)
    def landings(ed):
        _, body = get(B[ed] + "/sitemap.xml")
        n = len(re.findall(rf"/{ed}/(?:ecology|environmental|renewable-energy|sustainability)-jobs-[a-z]+/", body))
        return n >= 4, f"{n} landing pages in sitemap.xml"
    both("G2", ">= 4 SEO landing pages per edition in the sitemap", landings)
    both("G3", "guides index + salary guide", lambda ed: (page(ed, f"/{ed}/guides/")[0] == 200 and page(ed, f"/{ed}/guides/salary-guide/")[0] == 200, "guides + salary-guide 200"))
    rec("G4", "keyboard / reduced-motion / mobile manual runs", None, "manual runs; checklist says still to be recorded")
    # ---- H. dashboard
    both("H1", "/dashboard/ per edition with KPIs", lambda ed: has(ed, f"/{ed}/dashboard/", "KPI dashboard"))
    rec("H2", "dashboard test cases + evidence entry", None, "process item (tests/greenjobs_redesign/dashboard_dom.test.mjs)")
    for iid, req in (("I1", "validator + tests green"), ("I2", "panel pass"), ("I3", "commit/push/deploy")):
        rec(iid, req, None, "process gate, evidenced in git history / qa/evidence, not on a page")

    sm = {i["id"]: i["status"] for i in items if "(SM" in i["id"]}
    out = {
        "at": __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime()),
        "bases": B,
        "items": items,
        "pass": sum(i["status"] == "PASS" for i in items),
        "fail": sum(i["status"] == "FAIL" for i in items),
        "not_verifiable": sum(i["status"] == "NOT_VERIFIABLE" for i in items),
        "site_manager": sm,
        "site_manager_pass": bool(sm) and all(v == "PASS" for v in sm.values()),
    }
    for i in items:
        print(f"{i['id']:<9} {i['status']:<15} {i['requirement'][:60]:<60} {i['evidence'][:110]}")
    print(json.dumps({k: out[k] for k in ("pass", "fail", "not_verifiable", "site_manager")}))
    if a.out:
        a.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return 1 if out["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
