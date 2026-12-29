"""GreenJobs read-only boards mirror on Vercel (continuity layer public_boards.backups[1]); dry run by default.

description: Builds the static boards with build_site.py (noindex) from the live jobs and deploys the tree to the
  Vercel project greenjobs-mirror through the Vercel REST API (vercel.app URL only, no domain). Job source: the public
  board API of each edition (default; no login, no personal data), or with --sqlite a D1 export (the SQLite file
  ops/d1_dump_to_sqlite.py writes from the daily R2 dump) read with release.py's own live SELECT: use that one when
  Cloudflare is down. Injects a "Temporary read-only copy" banner, replaces every on-site application form with an email
  link carrying the job title, drops _headers/_redirects (Cloudflare-only) and the build records.
  The API gives the first 1,500 characters of an advert and no employer apply link: from it a longer advert ends in an
  ellipsis and every job applies by email. The export gives full adverts and links.
  Refuses (exit 2, the published copy stays) when a board cannot be read, is incomplete, or before publishing has under
  LIVE_JOBS_FLOOR jobs or under half of the published copy's. Idempotent: the published gj-mirror.json carries a hash of
  the tree; the same tree is not deployed again. Dry run builds and lists; --live uploads + deploys.
inputs: [--sqlite PATH [--at ISO, default now]] [--live] [--project greenjobs-mirror] [--out .tmp/mirror_site]
  [--evidence PATH]; public GETs: /api/jobs?view=board of both boards, <project>.vercel.app/gj-mirror.json;
  env (live): VERCEL_GREENJOBS_MIRROR_TOKEN, else VERCEL_TOKEN (a proxy-injected api.vercel.com secret overrides either)
outputs: <out>/ static tree incl. gj-mirror.json (job counts, build time, tree hash); Vercel deployment (live); evidence
  JSON (live, with --evidence): statuses and counts only. Exit 0 done or already up to date, 1 deploy failed, 2 refused
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BUILD = HERE.parent / "build_site.py"
SNAPSHOT = ROOT / "deliverables" / "greenjobs_redesign_2026-09-22" / "src" / "data"  # non-job metadata only (rule A)
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "deploy")]
import build_site  # noqa: E402
import dpa_guard  # noqa: E402
import release  # noqa: E402  (live_jobs_sql: the one definition of "live")

API = "https://api.vercel.com"
BANNER = (
    '<div id="gj-mirror-banner" style="position:sticky;top:0;z-index:99999;background:#fff3cd;color:#333;'
    'padding:10px 16px;text-align:center;font:600 15px/1.4 system-ui,sans-serif;border-bottom:2px solid #e0a800">'
    "Temporary read-only copy. To apply or get in touch, email "
    '<a href="mailto:info@greenjobs.ie">info@greenjobs.ie</a> (Ireland) or '
    '<a href="mailto:info@greenjobs.co.uk">info@greenjobs.co.uk</a> (UK).</div>'
)
SKIP = {"_headers", "_redirects"}
INBOX = {"ie": "info@greenjobs.ie", "uk": "info@greenjobs.co.uk"}
BOARD_API = {
    "ie": "https://www.greenjobs.ie/api/jobs?site=ie&view=board",
    "uk": "https://www.greenjobs.co.uk/api/jobs?site=uk&view=board",
}
MAX_PAGES = 40  # 200 jobs a page
GET_TRIES = 3
TEXT_MAX = 1500  # the board API cuts an advert's text here (platform_worker routes/board.js)
MIN_SHARE = 0.5  # of the published copy's jobs; the same share as build_site.live_floor_problem
RECORD = "gj-mirror.json"
SLUG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,119}")
APPLY_FORM_RE = re.compile(r'<form class="job__apply-form"[\s\S]*?</form>')


class Refusal(Exception):
    """Nothing is published; the copy already on Vercel stays."""


def get(url: str) -> tuple[int, bytes]:
    """Public GET through release.py's reader, with bounded retries on network errors, 429 and 5xx."""
    for attempt in range(GET_TRIES):
        try:
            status, body = release.urllib_get(url)
        except release.StepError as e:
            status, body, why = 0, b"", str(e)
        else:
            why = f"HTTP {status}"
        if status and status != 429 and status < 500:
            return status, body
        if attempt < GET_TRIES - 1:
            time.sleep(5 * (attempt + 1))
    raise Refusal(f"GET {url}: {why} after {GET_TRIES} tries")


def get_json(url: str) -> dict:
    status, body = get(url)
    try:
        data = json.loads(body) if status == 200 else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise Refusal(f"GET {url}: HTTP {status} without a usable JSON body")
    return data


def api_row(j: dict, ed: str) -> dict:
    """One board API job in the D1 columns build_site.d1_dataset reads. The API already hides contacts the employer
    hid; it carries no apply mode, so the job applies by email."""
    text = str(j.get("text") or "")
    if len(text) >= TEXT_MAX:
        text = text.rsplit(None, 1)[0] + "\u2026"
    return {
        "id": f"{ed}:strat:{j['id']}",  # slug_of() gives back the public id, so the page address equals the live one
        "title": j["title"], "employer": j.get("employer"), "location": j.get("location"),
        "regions_json": json.dumps(j.get("regions") or []), "job_type": j.get("type"),
        "sal_min": j.get("sal_min"), "sal_max": j.get("sal_max"), "currency": j.get("cur"), "period": j.get("period"),
        "sal_text": j.get("sal_text"), "sectors_json": json.dumps(j.get("sectors") or []),
        "posted_at": j.get("posted"), "closing_at": j.get("closing"), "summary": j.get("summary"),
        "description": text, "apply_mode": "email",
    }


def fetch_board(ed: str) -> tuple[list[dict], str]:
    """Every live job of one board from its public API, and the API's date. Refuses an empty or incomplete answer."""
    jobs: dict[str, dict] = {}
    after, total, today = "", 0, ""
    for _ in range(MAX_PAGES):
        d = get_json(BOARD_API[ed] + (f"&after={after}" if after else ""))
        page, total, today = d.get("jobs"), d.get("total"), str(d.get("today") or "")
        if d.get("site") != ed or not isinstance(page, list) or not isinstance(total, int):
            raise Refusal(f"{ed}: the board API answered without a usable jobs list")
        for j in page:
            if not (isinstance(j, dict) and SLUG_RE.fullmatch(str(j.get("id") or "")) and str(j.get("title") or "").strip()):
                raise Refusal(f"{ed}: the board API returned a job without a usable id or title")
            jobs[str(j["id"])] = j
        after = d.get("next") or ""
        if not after:
            break
        if not SLUG_RE.fullmatch(str(after)):
            raise Refusal(f"{ed}: the board API returned an unusable next page")
    if not jobs:
        raise Refusal(f"{ed}: the board API returned 0 jobs")
    if len(jobs) != total:
        raise Refusal(f"{ed}: the board API returned {len(jobs)} of {total} jobs")
    now = datetime.now(timezone.utc).date()
    if today not in {(now + timedelta(days=x)).isoformat() for x in (-1, 0, 1)}:
        raise Refusal(f"{ed}: the board API answer is dated {today[:10]!r}, not today")
    return list(jobs.values()), today


def write_dataset(rows: list[dict], ed: str, today: str, data_dir: Path) -> list[str]:
    """{data_dir}/{ed}.json for build_site.py; returns the public job ids. Every row is on the live board, so
    build_site's own location rule must not drop it (29 Dec: it dropped 85 of the 169 jobs the UK board lists)."""
    meta = json.loads((SNAPSHOT / f"{ed}.json").read_text(encoding="utf-8"))
    data = build_site.d1_dataset(rows, ed, meta, today)  # ValueError on 0 jobs
    for j in data["jobs"]:
        j["on_live_board"] = True
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / f"{ed}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return [j["id"] for j in data["jobs"]]


def api_dataset(data_dir: Path) -> tuple[dict[str, list[str]], str]:
    """Both boards from the public API to {data_dir}/{ie,uk}.json. Nothing is written unless both are complete."""
    got = {ed: fetch_board(ed) for ed in ("ie", "uk")}
    today = max(d for _, d in got.values())
    return {ed: write_dataset([api_row(j, ed) for j in jobs], ed, today, data_dir) for ed, (jobs, _) in got.items()}, today


def read_published(project: str) -> dict | None:
    """gj-mirror.json of the copy being served; None when there is none (404: no copy, or one from before 29 Dec 2026)."""
    url = f"https://{project}.vercel.app/{RECORD}"
    status, body = get(url)
    if status == 404:
        return None
    try:
        rec = json.loads(body) if status == 200 else None
        if all(type(rec["jobs"][ed]) is int for ed in ("ie", "uk")) and isinstance(rec["content"], str):
            return rec
    except (ValueError, TypeError, KeyError):
        pass  # reported just below
    raise Refusal(f"GET {url}: HTTP {status} without a usable record, so the new copy cannot be compared")


def check_size(jobs: dict[str, int], published: dict | None) -> None:
    for ed, n in jobs.items():
        if n < release.LIVE_JOBS_FLOOR:
            raise Refusal(f"{ed}: {n} jobs, below the floor of {release.LIVE_JOBS_FLOOR}")
        last = published["jobs"][ed] if published else 0
        if n < last * MIN_SHARE:
            raise Refusal(f"{ed}: {n} jobs, under half of the {last} in the published copy")


def tree_hash(out: Path) -> str:
    h = hashlib.sha256()
    for p in files(out):
        if p != out / RECORD:
            h.update(f"{p.relative_to(out).as_posix()}\0{hashlib.sha256(p.read_bytes()).hexdigest()}\n".encode())
    return h.hexdigest()


def export_dataset(sqlite: Path, data_dir: Path, at: str) -> dict[str, list[str]]:
    """Live jobs of both editions at instant `at`, from the export to {data_dir}/{ie,uk}.json (public columns only)."""
    c = sqlite3.connect(f"{sqlite.resolve().as_uri()}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    ids = {}
    try:
        for ed in ("ie", "uk"):
            rows: list[dict] = []
            after = None
            while True:
                page = [dict(r) for r in c.execute(release.live_jobs_sql(ed, at, after))]
                rows += page
                if len(page) < release.LIVE_PAGE:
                    break
                after = page[-1]["id"]
            ids[ed] = write_dataset(rows, ed, at, data_dir)
    finally:
        c.close()
    return ids


def build(out: Path, data_dir: Path, today: str) -> None:
    r = subprocess.run(
        [
            sys.executable,
            str(BUILD),
            "--edition",
            "both",
            "--out",
            str(out),
            "--board-site",
            "ie",
            "--data-dir",
            str(data_dir),
            "--today",
            today,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
        cwd=ROOT,
    )
    if r.returncode:
        raise SystemExit(f"build failed: {r.stdout[-300:]}{r.stderr[-300:]}")


def inject(out: Path) -> int:
    n = 0
    for p in out.rglob("*.html"):
        t = p.read_text(encoding="utf-8")
        if "gj-mirror-banner" in t:
            continue
        t2 = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + BANNER, t, count=1)
        if t2 != t:
            p.write_text(t2, encoding="utf-8")
            n += 1
    return n


def job_title(page: str) -> str:
    """The title in the page's JobPosting data, not its layout: a template change must not alter the mail subject."""
    for raw in re.findall(r"<script[^>]*application/ld\+json[^>]*>([\s\S]*?)</script>", page):
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        for x in d if isinstance(d, list) else d.get("@graph", [d]):
            if isinstance(x, dict) and x.get("@type") == "JobPosting":
                return html.unescape(str(x.get("title") or "")).strip()
    return ""


def email_apply(out: Path) -> int:
    """The mirror has no /api: each application form becomes an email link to that board's inbox, job title in the subject."""
    n = 0
    for ed, inbox in INBOX.items():
        for p in (out / ed).rglob("*.html"):
            t = p.read_text(encoding="utf-8")
            if not APPLY_FORM_RE.search(t):
                continue
            title = job_title(t)
            if not title:
                raise SystemExit(f"no JobPosting title on {p.relative_to(out)}: its apply link would have no job name")
            subject = urllib.parse.quote(f"Application: {title} ({p.parent.name})")
            link = (
                f'<div id="apply-form"><p>To apply, email your CV and a short note to {inbox}.</p>'
                f'<p><a class="btn btn--lime" href="mailto:{inbox}?subject={subject}">Apply by email</a></p></div>'
            )
            p.write_text(APPLY_FORM_RE.sub(lambda _m: link, t), encoding="utf-8")
            n += 1
    return n


def files(out: Path) -> list[Path]:
    """What is uploaded: never the Cloudflare-only files or a .greenjobs* build record."""
    return sorted(
        p for p in out.rglob("*") if p.is_file() and p.name not in SKIP and not p.name.startswith(".greenjobs")
    )


def call(
    tok: str,
    method: str,
    path: str,
    body: bytes | None = None,
    headers: dict | None = None,
) -> tuple[int, dict]:
    h = {"Authorization": f"Bearer {tok}", **(headers or {})}
    if body is not None and "Content-Type" not in h:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(API + path, data=body, method=method, headers=h)
    # bounded retry: timeouts, connection drops and 5xx (uploads are sha-deduped, so a resend is safe)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            raw = e.read()
            if e.code >= 500 and attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, {"error": raw[:200].decode("utf-8", "replace")}
        except (TimeoutError, urllib.error.URLError, ConnectionError) as e:
            if attempt == 2:
                raise SystemExit(
                    f"{method} {path.split('?')[0]} failed after 3 tries: {type(e).__name__}"
                )
            time.sleep(5 * (attempt + 1))
    raise SystemExit("unreachable")


def deploy(tok: str, project: str, out: Path) -> dict:
    code, _ = call(tok, "GET", f"/v9/projects/{project}")
    if code == 404:
        code, js = call(
            tok, "POST", "/v10/projects", json.dumps({"name": project}).encode()
        )
        if code >= 300:
            raise SystemExit(f"project create failed: {code} {js.get('error')}")
    elif code >= 300:
        raise SystemExit(f"project lookup failed: {code}")
    # a vercel.json header keeps the mirror noindex even if a page lost its meta
    manifest, cfg = [], {
        "headers": [
            {
                "source": "/(.*)",
                "headers": [{"key": "X-Robots-Tag", "value": "noindex, nofollow"}],
            }
        ]
    }
    blobs = {}
    for p in files(out):
        data = p.read_bytes()
        sha = hashlib.sha1(
            data
        ).hexdigest()  # noqa: S324  (Vercel's file digest, not security)
        blobs[sha] = data
        manifest.append(
            {"file": p.relative_to(out).as_posix(), "sha": sha, "size": len(data)}
        )
    for sha, data in blobs.items():
        c, js = call(
            tok,
            "POST",
            "/v2/files",
            data,
            {
                "Content-Type": "application/octet-stream",
                "x-vercel-digest": sha,
                "Content-Length": str(len(data)),
            },
        )
        if c >= 300:
            raise SystemExit(f"file upload failed: {c} {js.get('error')}")
    body = {
        "name": project,
        "project": project,
        "target": "production",
        "files": manifest,
        "projectSettings": {"framework": None},
        "meta": {"purpose": "greenjobs read-only mirror"},
    }
    body["files"].append(
        {
            "file": "vercel.json",
            "sha": hashlib.sha1(json.dumps(cfg).encode()).hexdigest(),
            "size": len(json.dumps(cfg)),
        }
    )  # noqa: S324
    call(
        tok,
        "POST",
        "/v2/files",
        json.dumps(cfg).encode(),
        {
            "Content-Type": "application/octet-stream",
            "x-vercel-digest": body["files"][-1]["sha"],
        },
    )
    c, js = call(tok, "POST", "/v13/deployments?forceNew=1", json.dumps(body).encode())
    if c >= 300:
        raise SystemExit(f"deploy failed: {c} {js.get('error')}")
    return js


def probe(url: str) -> dict:
    res = {}
    for ed in ("ie", "uk"):
        try:
            with urllib.request.urlopen(f"{url}/{ed}/", timeout=60) as r:
                res[ed] = {
                    "status": r.status,
                    "banner": "Temporary read-only copy"
                    in r.read().decode("utf-8", "replace"),
                }
        except urllib.error.HTTPError as e:
            res[ed] = {"status": e.code, "banner": False}
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sqlite", type=Path, help="job source: a D1 export as SQLite (ops/d1_dump_to_sqlite.py), inside $GJ_RUN_DIR; default: the public board API")
    ap.add_argument("--at", default=None, help="with --sqlite: instant the jobs must be live at, ISO (default: now)")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--project", default="greenjobs-mirror")
    ap.add_argument("--out", type=Path, default=ROOT / ".tmp" / "mirror_site")
    ap.add_argument("--evidence", type=Path)
    a = ap.parse_args(argv)
    if a.at and not a.sqlite:
        ap.error("--at needs --sqlite")
    at = a.at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    a.out = a.out.resolve()
    try:
        return run(a, at)
    except (Refusal, dpa_guard.DpaRefusal, ValueError, sqlite3.Error) as e:
        print(f"MIRROR NOT UPDATED, the published copy stays: {dpa_guard.scrub(str(e))}", file=sys.stderr)
        return 2


def run(a: argparse.Namespace, at: str) -> int:
    published = None
    if a.sqlite:
        src = dpa_guard.require_run_path(a.sqlite)
        data_dir, today = src.parent / "mirror_live_data", at[:10]
        ids = export_dataset(src, data_dir, at)
    else:
        data_dir = a.out.parent / f"{a.out.name}_data"  # public data only
        ids, today = api_dataset(data_dir)
    jobs = {ed: len(x) for ed, x in ids.items()}
    if a.live or not a.sqlite:  # a dry run from an export stays offline
        try:
            published = read_published(a.project)
        except Refusal as e:
            if a.live:
                raise
            print(f"WARNING {e}")
        check_size(jobs, published)
    build(a.out, data_dir, today)
    missing = [f"{ed}/{i}" for ed, x in ids.items() for i in x if not (a.out / ed / "jobs" / i / "index.html").is_file()]
    if missing:
        raise Refusal(f"{len(missing)} live jobs have no page in the build, e.g. {missing[0]}")
    n = inject(a.out)
    print(f"live jobs at {at}: ie {jobs['ie']}, uk {jobs['uk']}; email apply link on {email_apply(a.out)} pages")
    if published:
        print(f"published copy: ie {published['jobs']['ie']}, uk {published['jobs']['uk']}")
    content = tree_hash(a.out)
    record = {"jobs": jobs, "jobs_live_at": at, "content": content}
    (a.out / RECORD).write_text(json.dumps(record) + "\n", encoding="utf-8")
    fl = files(a.out)
    print(
        f"built {len(fl)} files, banner on {n} pages (dry run)"
        if not a.live
        else f"built {len(fl)} files, banner on {n} pages"
    )
    if published and published["content"] == content:
        print("the published copy is already this one: nothing to publish")
        return 0
    if not a.live:
        return 0
    tok = os.environ.get("VERCEL_GREENJOBS_MIRROR_TOKEN") or os.environ.get("VERCEL_TOKEN")
    if not tok:
        print("VERCEL_GREENJOBS_MIRROR_TOKEN or VERCEL_TOKEN not set", file=sys.stderr)
        return 1
    d = deploy(tok, a.project, a.out)

    host = f"{a.project}.vercel.app"
    state = d.get("readyState")
    for _ in range(60):
        c, js = call(tok, "GET", f"/v13/deployments/{d['id']}")
        state = js.get("readyState")
        if state in ("READY", "ERROR", "CANCELED"):
            break
        time.sleep(5)
    res = probe(f"https://{host}") if state == "READY" else {}
    served = None
    for _ in range(6 if state == "READY" else 0):  # the public name can follow READY by some seconds
        try:
            served = read_published(a.project)
        except Refusal as e:
            print(f"after the deployment: {e}", file=sys.stderr)
        if served and served["content"] == content:
            break
        time.sleep(5)
    ok = (
        state == "READY"
        and bool(served) and served["content"] == content  # the old copy also has the banner
        and all(v["status"] == 200 and v["banner"] for v in res.values())
        and len(res) == 2
    )
    ev = {
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "jobs_live_at": at,
        "jobs": jobs,
        "project": a.project,
        "url": f"https://{host}",
        "deployment_id": d.get("id"),
        "state": state,
        "files": len(fl),
        "banner_pages": n,
        "probe": res,
        "pass": ok,
    }
    if a.evidence:
        a.evidence.write_text(json.dumps(ev, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: ev[k] for k in ("url", "state", "probe", "pass")}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
