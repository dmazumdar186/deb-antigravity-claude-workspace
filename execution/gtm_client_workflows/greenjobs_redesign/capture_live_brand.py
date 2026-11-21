"""Capture the live boards' employer logos, paid banners and featured flags before Strategies switches off.

description: Operator ruling 2026-11-21: the job posters' logos and banners stay on
    through the migration, exactly as on the live sites (USER_IMPACT_DIFF GAP 4/5/7).
    The files live on the Strategies servers (/jobboard/public/510x/), which go dark on
    6 Dec 2026. This read-only crawler walks both boards (home page sampled N times to
    see the banner rotation, every /latest-jobs/ and /featured-jobs/ page, every job
    page, /for-employers.asp), then downloads every logo and banner image it saw and
    writes one manifest: per file the source URL, sha256, bytes and pixel size; per site
    the job -> logo map (Strategies JobPK, the D1 source_id), the employer -> logo map
    (normalised name, strategies_import.name_norm), the featured job ids and the banner
    slots (top 468x60 leaderboard, responsive 468x60 under the hero, 120x60 Featured
    Employer tiles) with each banner's click-through target (decoded from
    adredirect.asp?u=) and how often it appeared in the samples (rotation).
    Idempotent: a file already on disk with the same sha256 is not rewritten; a re-run
    converges on the same manifest for the same live state. Pure public GETs, no spend.
inputs: --site ie|uk|both (default both), --home-samples N (default 6), --sleep S
    (default 0.4), --src DIR (redesign src, default deliverables/greenjobs_redesign_2026-09-22/src),
    --max-jobs N (cap job pages per site, default 600), --dry-run (crawl + report, write nothing)
outputs: {src}/assets/logos/<file> (job/employer logos), {src}/assets/banners/<file>,
    {src}/assets/logos/clients/<file> (missing logo-wall files), {src}/data/brand_live.json,
    and stdout counts. Exit 1 when a site's home page or any list page fails (fail loud).
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
SRC = REPO / "deliverables" / "greenjobs_redesign_2026-09-22" / "src"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
SITES = {"ie": "https://www.greenjobs.ie", "uk": "https://www.greenjobs.co.uk"}
IMG_EXT = (".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp")


def name_norm(name: str) -> str:
    """Same rule as strategies_import.name_norm (employers.name_norm in D1)."""
    s = unicodedata.normalize("NFKC", html.unescape(name or "")).lower().lstrip("'")
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\b(ltd|limited|plc)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


class Fetcher:
    def __init__(self, sleep: float):
        self.sleep = sleep
        self.errors: list[str] = []

    def get(self, url: str, binary: bool = False, tries: int = 3) -> bytes | str | None:
        for i in range(tries):
            try:
                req = urllib.request.Request(
                    url, headers={"User-Agent": UA, "Accept": "*/*"}
                )
                with urllib.request.urlopen(req, timeout=30) as r:
                    body = r.read()
                time.sleep(self.sleep)
                return body if binary else body.decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                if e.code in (404, 410):
                    break
                time.sleep(2 * (i + 1))
            except Exception:  # timeout, reset: back off and retry
                time.sleep(2 * (i + 1))
        self.errors.append(url)
        return None


def attr(tag: str, name: str) -> str:
    m = re.search(rf'\b{name}="([^"]*)"', tag)
    return html.unescape(m.group(1)) if m else ""


def banner_target(href: str, base: str) -> tuple[str, str]:
    """adredirect.asp?b=<id>&u=<target> -> (id, decoded target)."""
    h = html.unescape(href)
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(h).query)
    bid = (q.get("b") or [""])[0]
    u = (q.get("u") or [""])[0]
    return bid, (u or urllib.parse.urljoin(base, h))


def parse_banners(page: str, base: str) -> dict[str, list[dict]]:
    """Every banner slot on a page. top = the header leaderboard, responsive = the second 468x60
    under the hero, featured = the Featured Employers / Featured Recruiters 120x60 tiles.
    """
    out: dict[str, list[dict]] = {"top": [], "responsive": [], "featured": []}
    for m in re.finditer(
        r'<a href="(/jobboard/scripts/vbs/adredirect\.asp\?[^"]+)"[^>]*>\s*(<img [^>]*>)',
        page,
    ):
        href, img = m.group(1), m.group(2)
        src = attr(img, "src")
        if "/banners/" not in src:
            continue
        before = page[max(0, m.start() - 3000) : m.start()]
        kind = "featured" if "BANNER_fea_" in src else "ban"
        if kind == "ban":
            # the header copy sits in headerTop; the second copy in responsiveBAN
            last_hdr = before.rfind('id="headerTop"')
            last_resp = before.rfind("responsiveBAN")
            slot = "responsive" if last_resp > last_hdr else "top"
        else:
            slot = "featured"
        bid, target = banner_target(href, base)
        out[slot].append(
            {
                "id": bid,
                "src": urllib.parse.urljoin(base, src),
                "file": Path(urllib.parse.urlsplit(src).path).name,
                "w": int(attr(img, "width") or 0),
                "h": int(attr(img, "height") or 0),
                "alt": attr(img, "alt") or attr(img, "title"),
                "href": target,
            }
        )
    return out


CARD_RE = re.compile(
    r'<div id="jobResult(\d+)" class="jobInfo([^"]*)">(.*?)<p class="jobDescription">',
    re.S,
)


def parse_cards(page: str, base: str) -> list[dict]:
    rows = []
    for m in CARD_RE.finditer(page):
        jid, cls, body = m.group(1), m.group(2), m.group(3)
        img = re.search(r"<img [^>]*>", body)
        href = re.search(r'href="(/jobs/\d+/[^"]+)"', body)
        score = re.search(r"\bscore(\d+)\b", cls)
        rows.append(
            {
                "id": jid,
                "featured": "featuredJob" in cls.split(),
                "score": int(score.group(1)) if score else 0,
                "logo_src": (
                    urllib.parse.urljoin(base, attr(img.group(0), "src")) if img else ""
                ),
                "employer": attr(img.group(0), "alt") if img else "",
                "path": href.group(1) if href else "",
            }
        )
    return rows


def list_pages(f: Fetcher, base: str, root: str) -> tuple[list[dict], int, list[str]]:
    """Every page of /latest-jobs/ or /featured-jobs/ -> (cards, total, html pages)."""
    first = f.get(f"{base}{root}")
    if first is None:
        raise SystemExit(f"FAIL  {base}{root} did not load")
    total_m = re.search(r'numResultsTop"><strong>(\d+)</strong>', first)
    total = int(total_m.group(1)) if total_m else 0
    cards = parse_cards(first, base)
    pages = [first]
    per = max(1, len(cards))
    n_pages = -(-total // per) if total else 1
    for p in range(2, n_pages + 1):
        page = f.get(f"{base}{root}page-{p}/")
        if page is None:
            raise SystemExit(f"FAIL  {base}{root}page-{p}/ did not load")
        pages.append(page)
        cards += parse_cards(page, base)
    seen: dict[str, dict] = {}
    for c in cards:
        seen.setdefault(c["id"], c)
    return list(seen.values()), total, pages


def job_page_logo(page: str, base: str) -> tuple[str, str]:
    m = re.search(r'<div class="jobLogo">(.*?)</div>', page, re.S)
    if not m:
        return "", ""
    img = re.search(r"<img [^>]*>", m.group(1))
    if not img:
        return "", ""
    return urllib.parse.urljoin(base, attr(img.group(0), "src")), attr(
        img.group(0), "alt"
    ) or attr(img.group(0), "title")


def company_slug(page: str) -> str:
    m = re.search(r'href="[^"]*/companies/([a-z0-9-]+)', page)
    return m.group(1) if m else ""


def image_size(data: bytes) -> tuple[int, int]:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
    if data[:2] == b"\xff\xd8":
        i = 2
        while i < len(data) - 9:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (
                0xC0,
                0xC1,
                0xC2,
                0xC3,
                0xC5,
                0xC6,
                0xC7,
                0xC9,
                0xCA,
                0xCB,
                0xCD,
                0xCE,
                0xCF,
            ):
                return int.from_bytes(data[i + 7 : i + 9], "big"), int.from_bytes(
                    data[i + 5 : i + 7], "big"
                )
            i += 2 + int.from_bytes(data[i + 2 : i + 4], "big")
    return 0, 0


def is_image(data: bytes) -> bool:
    return (
        data[:8] == b"\x89PNG\r\n\x1a\n"
        or data[:6] in (b"GIF87a", b"GIF89a")
        or data[:2] == b"\xff\xd8"
        or data[:5] in (b"<?xml", b"<svg ")
        or data[:4] == b"RIFF"
    )


def crawl_site(f: Fetcher, ed: str, samples: int, max_jobs: int) -> dict:
    base = SITES[ed]
    slots: dict[str, dict[str, dict]] = {"top": {}, "responsive": {}, "featured": {}}
    pages_seen = 0

    def take(page: str, where: str) -> None:
        nonlocal pages_seen
        pages_seen += 1
        for slot, items in parse_banners(page, base).items():
            for pos, b in enumerate(items):
                rec = slots[slot].setdefault(
                    b["id"], {**b, "seen": 0, "pages": set(), "first_pos": pos}
                )
                rec["seen"] += 1
                rec["pages"].add(where)
                rec["first_pos"] = min(rec["first_pos"], pos)

    for _ in range(samples):
        home = f.get(f"{base}/")
        if home is None:
            raise SystemExit(f"FAIL  {base}/ did not load")
        take(home, "home")
    latest, total, lpages = list_pages(f, base, "/latest-jobs/")
    for p in lpages:
        take(p, "list")
    featured, ftotal, fpages = list_pages(f, base, "/featured-jobs/")
    for p in fpages:
        take(p, "list")
    fids = {c["id"] for c in featured}
    jobs: dict[str, dict] = {}
    for c in latest:
        jobs[c["id"]] = {
            "employer": c["employer"],
            "logo_src": c["logo_src"],
            "featured": c["id"] in fids or c["featured"],
            "score": c["score"],
            "path": c["path"],
        }
    for (
        c
    ) in (
        featured
    ):  # a featured job missing from latest (should not happen) still counts
        jobs.setdefault(
            c["id"],
            {
                "employer": c["employer"],
                "logo_src": c["logo_src"],
                "featured": True,
                "score": c["score"],
                "path": c["path"],
            },
        )
    for jid, j in list(jobs.items())[:max_jobs]:
        if not j["path"]:
            continue
        page = f.get(f"{base}{j['path']}")
        if page is None:
            continue
        take(page, "job")
        src, alt = job_page_logo(page, base)
        j["page_logo_src"], j["company"] = src, company_slug(page)
        if alt and not j["employer"]:
            j["employer"] = alt
    wall_page = f.get(f"{base}/for-employers.asp") or ""
    if wall_page:
        take(wall_page, "for-employers")
    wall = []
    for img in re.findall(r"<img [^>]*>", wall_page):
        src = attr(img, "src")
        if "/images/logos/advertise/" in src:
            wall.append(
                {
                    "name": attr(img, "alt") or attr(img, "title"),
                    "src": urllib.parse.urljoin(base, src),
                }
            )
    return {
        "jobs": jobs,
        "total": total,
        "featured_total": ftotal,
        "slots": slots,
        "pages_seen": pages_seen,
        "wall": wall,
    }


OLD_BOARD_HOST = re.compile(r"^(?:www\.)?greenjobs\.(?:ie|co\.uk)$", re.I)
SOCIAL = {"facebook": ("facebook.com",), "linkedin": ("linkedin.com",), "x": ("twitter.com", "x.com"), "twitter": ("twitter.com", "x.com")}


def resolve_target(f: Fetcher, ed: str, b: dict, cache: dict) -> tuple[str, str]:
    """(href to render, rule). A target on the retired board (/browse-jobs/<employer>, *.cms.asp) is never rendered
    (oldplatform.js): an employer page becomes our board's search for that employer, the social-network page the
    matching GreenJobs profile, any other info page the first outbound link on it (the advertiser's own site)."""
    live = b["href"]
    u = urllib.parse.urlsplit(live)
    if not OLD_BOARD_HOST.fullmatch(u.hostname or ""):
        return live, "external"
    path = u.path.lower()
    if path.startswith("/browse-jobs/") or path.startswith("/companies/"):
        return f"/{ed}/jobs/?q={urllib.parse.quote(b['alt'])}", "employer_search"
    if path.endswith(".cms.asp"):
        page = cache.get(live)
        if page is None:
            page = cache[live] = f.get(live) or ""
        links = [html.unescape(x) for x in re.findall(r'href="(https?://[^"]+)"', page)]
        hosts = SOCIAL.get(b["alt"].strip().lower())
        if (
            not hosts and "social-media" in path
        ):  # the "Join our social media network" banner: the board's own Facebook page
            own = [
                x
                for x in links
                if "facebook.com/greenjobs" + ("ireland" if ed == "ie" else "uk")
                in x.lower()
            ]
            if own:
                return own[0], "social_profile"
        if hosts:
            cands = [x for x in links if (urllib.parse.urlsplit(x).hostname or "").lower().removeprefix("www.") in hosts]
            mine = [x for x in cands if "greenjobs" in x.lower()]
            if mine or cands:
                return (mine or cands)[0], "social_profile"
        out = [x for x in links if not OLD_BOARD_HOST.fullmatch(urllib.parse.urlsplit(x).hostname or "")
               and not re.search(r"strategies|facebook|twitter|linkedin|instagram|youtube|localenterprise|x\.com", x, re.I)]
        if out:
            return out[0], "info_page_outbound"
    return f"/{ed}/", "home_fallback"


def store(
    f: Fetcher, url: str, dest_dir: Path, files: dict, dry: bool, prefix: str = ""
) -> str:
    """Download url into dest_dir (skip when the same bytes are there); return the stored filename or ''."""
    if not url:
        return ""
    name = Path(urllib.parse.urlsplit(url).path).name
    if not name.lower().endswith(IMG_EXT):
        return ""
    for k, meta in files.items():
        if meta["source"] == url:
            return Path(k).name
    data = f.get(url, binary=True)
    if not data or not is_image(data):
        return ""
    sha = hashlib.sha256(data).hexdigest()
    path = dest_dir / name
    existing = [k for k in files if Path(k).name == name and files[k]["sha256"] != sha]
    if existing:  # same filename, different bytes on the other site: keep both
        name = f"{prefix}{name}"
        path = dest_dir / name
    w, h = image_size(data)
    if not dry:
        dest_dir.mkdir(parents=True, exist_ok=True)
        if not (
            path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == sha
        ):
            path.write_bytes(data)
    files[f"assets/{dest_dir.as_posix().split('/assets/', 1)[1]}/{name}"] = {
        "source": url,
        "sha256": sha,
        "bytes": len(data),
        "w": w,
        "h": h,
    }
    return name


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--site", choices=["ie", "uk", "both"], default="both")
    ap.add_argument("--home-samples", type=int, default=6)
    ap.add_argument("--sleep", type=float, default=0.4)
    ap.add_argument("--src", type=Path, default=SRC)
    ap.add_argument("--max-jobs", type=int, default=600)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(
        "--resolve-only",
        action="store_true",
        help="re-resolve banner click-throughs in the existing manifest",
    )
    a = ap.parse_args()
    f = Fetcher(a.sleep)
    src: Path = a.src
    logos_dir, ban_dir, wall_dir = (
        src / "assets" / "logos",
        src / "assets" / "banners",
        src / "assets" / "logos" / "clients",
    )
    out_path = src / "data" / "brand_live.json"
    prev = (
        json.loads(out_path.read_text(encoding="utf-8")) if out_path.is_file() else {}
    )
    if (
        a.resolve_only
    ):  # re-derive click-throughs from href_live without re-crawling (the files stay as they are)
        if not prev:
            raise SystemExit(f"FAIL  {out_path} is missing")
        cache: dict[str, str] = {}
        for ed, site in (prev.get("sites") or {}).items():
            for rows in (site.get("banners") or {}).values():
                for b in rows:
                    b.setdefault("href_live", b["href"])
                    b["href"], b["href_rule"] = resolve_target(
                        f, ed, {**b, "href": b["href_live"]}, cache
                    )
        if not a.dry_run:
            out_path.write_text(
                json.dumps(prev, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
            )
        print(f"resolved banner targets in {out_path}")
        return 0
    files: dict = {}
    sites_out: dict = dict(prev.get("sites") or {})
    for ed in (["ie", "uk"] if a.site == "both" else [a.site]):
        c = crawl_site(f, ed, a.home_samples, a.max_jobs)
        jobs_out, employers = {}, {}
        for jid, j in sorted(c["jobs"].items()):
            src_url = j.get("page_logo_src") or j["logo_src"]
            logo = store(f, src_url, logos_dir, files, a.dry_run, prefix=f"{ed}_")
            if not logo and j["logo_src"] and j["logo_src"] != src_url:
                logo = store(
                    f, j["logo_src"], logos_dir, files, a.dry_run, prefix=f"{ed}_"
                )
            jobs_out[jid] = {
                "employer": j["employer"],
                "logo": logo,
                "featured": bool(j["featured"]),
                "score": j["score"],
                "company": j.get("company", ""),
            }
            nn = name_norm(j["employer"])
            if nn and logo:
                employers.setdefault(
                    nn,
                    {
                        "name": j["employer"],
                        "logo": logo,
                        "company": j.get("company", ""),
                    },
                )
        banners: dict[str, list] = {}
        page_cache: dict[str, str] = {}
        for slot, items in c["slots"].items():
            rows = []
            for b in sorted(
                items.values(), key=lambda r: (r["first_pos"], -r["seen"], r["id"])
            ):
                file = store(f, b["src"], ban_dir, files, a.dry_run, prefix=f"{ed}_")
                if not file:
                    continue
                href, rule = resolve_target(f, ed, b, page_cache)
                rows.append(
                    {
                        "id": b["id"],
                        "file": file,
                        "w": b["w"],
                        "h": b["h"],
                        "alt": b["alt"],
                        "href": href,
                        "href_rule": rule,
                        "href_live": b["href"],
                        "seen": b["seen"],
                        "pages": sorted(b["pages"]),
                    }
                )
            banners[slot] = rows
        wall_new = []
        for w in c["wall"]:
            name = Path(urllib.parse.urlsplit(w["src"]).path).name
            if not (wall_dir / name).is_file():
                if store(f, w["src"], wall_dir, files, a.dry_run):
                    wall_new.append(
                        {"name": w["name"], "file": name, "source": w["src"]}
                    )
        sites_out[ed] = {
            "base": SITES[ed],
            "live_jobs": c["total"],
            "featured_total": c["featured_total"],
            "pages_sampled": c["pages_seen"],
            "jobs": jobs_out,
            "employers": dict(sorted(employers.items())),
            "banners": banners,
            "wall": {"live": len(c["wall"]), "added": wall_new},
        }
        n_logo = sum(1 for j in jobs_out.values() if j["logo"])
        print(
            f"{ed}: {len(jobs_out)} jobs ({c['total']} live), {n_logo} with a logo, {len(employers)} employers, "
            f"{sum(1 for j in jobs_out.values() if j['featured'])} featured ({c['featured_total']} on /featured-jobs/), "
            f"banners top={len(banners['top'])} responsive={len(banners['responsive'])} featured={len(banners['featured'])}, "
            f"wall {len(c['wall'])} (+{len(wall_new)} new)"
        )
    # keep earlier files that this run did not touch (the other site on a --site run)
    for k, meta in (prev.get("files") or {}).items():
        files.setdefault(k, meta)
    out = {
        "note": "Captured from the live Strategies boards by capture_live_brand.py. Operator ruling 2026-11-21: logos and banners stay on.",
        "fetched": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files": dict(sorted(files.items())),
        "sites": sites_out,
        "unfetched": sorted(set(f.errors)),
        # hand-kept, never captured (eye r5 R5-3): each advertiser's own site, the banner target while it has no live
        # roles (build_site.banner_targets). The retired board's employer page is not a destination.
        "advertisers": prev.get("advertisers") or {},
    }
    if a.dry_run:
        print(f"dry-run: {len(files)} files, nothing written")
    else:
        out_path.write_text(
            json.dumps(out, indent=1, ensure_ascii=False, sort_keys=False) + "\n",
            encoding="utf-8",
        )
        print(f"wrote {out_path} ({len(files)} files)")
    if f.errors:
        print(
            f"UNFETCHED {len(set(f.errors))}: " + ", ".join(sorted(set(f.errors))[:20])
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
