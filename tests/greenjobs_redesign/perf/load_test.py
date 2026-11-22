"""GreenJobs staging load test: job list, job page, search and apply POST (dry-run) at 10x today's peak.

description: Gentle, capped load against STAGING only (refuses any host that is not *.pages.dev or
  *.workers.dev). Paces requests at a fixed rate from a thread pool, records p50/p95/p99 latency and
  error rate per scenario, then (optional) reads Worker CPU time for the run window from the Cloudflare
  GraphQL Analytics API (CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID from the environment; never printed).
  Apply POSTs go to the staging Worker, which pins DRY_RUN=1 + MAIL_PROVIDER=none, so nothing is sent;
  the per-IP apply limit (RATE_APPLY_PER_10MIN=5) is a guardrail, so posts beyond it must answer 429
  (counted as "guardrail_ok", not as errors).
inputs: [--rps 15] [--duration 60] [--max-requests 1000] [--apply 8] [--out FILE] [--check]
outputs: JSON summary (stdout and --out); exit 1 when p95 >= 800 ms or errors >= 0.5%.

Traffic model (derivation, see qa/PERF_TEST_2026-11-22.md):
  members 177,778 (147,681 UK + 30,097 IE; DATA_INVENTORY KA:24 via deploy/ENVIRONMENTS.md "Mail capacity");
  5% of members active a day (the activity figure ENVIRONMENTS.md uses for sign-in mail) = 8,889 visits/day;
  4 page requests a visit (1 list, 1 search, 2 job pages) = 35,556/day; peak hour carries 15% of the day
  = 1.48 req/s today; 10x = 14.8 req/s -> --rps 15. Applications: 2% of visits = 178/day, peak-hour 10x =
  0.74/s; one IP may make 5 per 10 min, so the run sends --apply posts and expects 5 accepted, the rest 429.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

BOARDS = {
    "ie": "https://greenjobs-stg-ie.pages.dev",
    "uk": "https://greenjobs-stg-uk.pages.dev",
}
WORKERS = {
    "ie": "https://greenjobs-platform-staging.debanjan186.workers.dev",
    "uk": "https://greenjobs-platform-staging-uk.debanjan186.workers.dev",
}
QUERIES = [
    "ecolog",
    "engineer",
    "solar",
    "water",
    "manager",
    "consultant",
    "waste",
    "energy",
    "planning",
    "safety",
]
P95_BAR_MS, ERR_BAR = 800.0, 0.005
UA = "greenjobs-staging-loadtest/1.0"


def staging_only(url: str) -> None:
    host = urlparse(url).hostname or ""
    if not (host.endswith(".pages.dev") or host.endswith(".workers.dev")):
        raise SystemExit(f"refusing non-staging host {host}")


def http(
    method: str,
    url: str,
    data: bytes | None = None,
    headers: dict | None = None,
    timeout: float = 20.0,
):
    staging_only(url)
    h = {"User-Agent": UA, **(headers or {})}
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            code = r.status
    except urllib.error.HTTPError as e:
        body, code = e.read(), e.code
    except Exception as e:  # timeout, reset: an error sample
        return 0, (time.perf_counter() - t0) * 1000, str(type(e).__name__).encode()
    return code, (time.perf_counter() - t0) * 1000, body


def job_ids(site: str) -> list[str]:
    code, _, body = http("GET", f"{WORKERS[site]}/api/jobs?limit=500")
    if code != 200:
        return []
    return [j["id"] for j in json.loads(body).get("jobs", [])]


def page_id(full: str) -> str:
    """D1 id 'ie:strat:11501460' -> page id '11501460'; 'ie:gaia:9360' -> 'gaia-9360'."""
    _, src, n = full.split(":", 2)
    return n if src == "strat" else f"{src}-{n}"


def plan(
    rps: float, duration: int, cap: int, ids: dict[str, list[str]]
) -> list[tuple[str, str]]:
    n = min(int(rps * duration), cap)
    rnd = random.Random(20261122)
    out = []
    for _ in range(n):
        site = rnd.choice(["ie", "uk"])
        r = rnd.random()
        if r < 0.25:
            out.append(("job_list", f"{BOARDS[site]}/{site}/jobs/"))
        elif r < 0.50:
            q = rnd.choice(QUERIES)
            if rnd.random() < 0.5:
                out.append(("search", f"{BOARDS[site]}/{site}/jobs/?q={quote(q)}"))
            else:
                out.append(
                    ("search", f"{WORKERS[site]}/api/jobs?q={quote(q)}&site={site}")
                )
        else:
            jid = page_id(rnd.choice(ids[site])) if ids[site] else "0"
            out.append(("job_page", f"{BOARDS[site]}/{site}/jobs/{jid}/"))
    return out


def multipart(fields: dict[str, str]) -> tuple[bytes, str]:
    b = f"----gjperf{uuid.uuid4().hex}"
    parts = []
    for k, v in fields.items():
        parts.append(
            f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
        )
    parts.append(f"--{b}--\r\n")
    return "".join(parts).encode(), f"multipart/form-data; boundary={b}"


def email_apply_job(site: str, ids: list[str]) -> str | None:
    for jid in ids[:40]:
        code, _, body = http(
            "GET",
            f"{WORKERS[site]}/api/jobs/{site}:{'gaia' if jid.startswith('gaia') else 'strat'}:{jid.removeprefix('gaia-')}",
        )
        if code == 200 and json.loads(body).get("apply_mode") == "email":
            return jid
    return None


def run_apply(n: int, ids: dict[str, list[str]]) -> list[dict]:
    site = "uk"
    jid = email_apply_job(site, ids[site]) or (ids[site][0] if ids[site] else "0")
    out = []
    ts = str(
        int(time.time() * 1000) - 10_000
    )  # rendered 10 s ago (the form's anti-bot minimum is 3 s)
    for i in range(n):
        body, ct = multipart(
            {
                "job_id": jid,
                "name": "Perf Test",
                "email": f"perf-{uuid.uuid4().hex[:10]}@example.com",
                "phone": "",
                "cover_note": "staging load test, dry-run",
                "consent": "yes",
                "website": "",
                "ts": ts,
            }
        )
        code, ms, resp = http(
            "POST",
            f"{WORKERS[site]}/api/apply",
            body,
            {"Content-Type": ct, "Accept": "application/json"},
        )
        out.append(
            {
                "scenario": "apply_post",
                "code": code,
                "ms": ms,
                "detail": resp[:120].decode("utf-8", "replace"),
            }
        )
        time.sleep(1.0)
    return out


def pct(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    k = max(0, min(len(xs) - 1, int(round(p / 100 * len(xs) + 0.5)) - 1))
    return round(xs[k], 1)


def summarise(samples: list[dict]) -> dict:
    by: dict[str, list[dict]] = {}
    for s in samples:
        by.setdefault(s["scenario"], []).append(s)
    res = {}
    for name, ss in by.items():
        ok_codes = {200, 201, 301, 302, 304}
        lat = [s["ms"] for s in ss]
        if name == "apply_post":
            accepted = [s for s in ss if s["code"] in (200, 201)]
            guard = [s for s in ss if s["code"] == 429]
            errs = [s for s in ss if s not in accepted and s not in guard]
            res[name] = {
                "n": len(ss),
                "accepted": len(accepted),
                "guardrail_429": len(guard),
                "errors": len(errs),
                "error_codes": sorted({s["code"] for s in errs}),
                "p50_ms": pct([s["ms"] for s in accepted], 50),
                "p95_ms": pct([s["ms"] for s in accepted], 95),
                "p99_ms": pct([s["ms"] for s in accepted], 99),
                "all_p95_ms": pct(lat, 95),
                "first_detail": ss[0]["detail"] if ss else "",
            }
        else:
            errs = [s for s in ss if s["code"] not in ok_codes]
            res[name] = {
                "n": len(ss),
                "errors": len(errs),
                "error_codes": sorted({s["code"] for s in errs}),
                "p50_ms": pct(lat, 50),
                "p95_ms": pct(lat, 95),
                "p99_ms": pct(lat, 99),
                "mean_ms": round(statistics.fmean(lat), 1) if lat else 0,
            }
    gets = [s for s in samples if s["scenario"] != "apply_post"]
    apply_errs = res.get("apply_post", {}).get("errors", 0)
    n_all = len(samples)
    err_all = (
        sum(1 for s in gets if s["code"] not in {200, 201, 301, 302, 304}) + apply_errs
    )
    res["overall"] = {
        "n": n_all,
        "errors": err_all,
        "error_rate": round(err_all / n_all, 5) if n_all else 0,
        "p50_ms": pct([s["ms"] for s in gets], 50),
        "p95_ms": pct([s["ms"] for s in gets], 95),
        "p99_ms": pct([s["ms"] for s in gets], 99),
    }
    return res


def worker_cpu(start: str, end: str) -> dict:
    tok, acct = os.environ.get("CLOUDFLARE_API_TOKEN"), os.environ.get(
        "CLOUDFLARE_ACCOUNT_ID"
    )
    if not tok or not acct:
        return {
            "status": "not_measured",
            "reason": "CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID not set",
        }
    q = """query($a:String!,$s:Time!,$e:Time!){viewer{accounts(filter:{accountTag:$a}){
      workersInvocationsAdaptive(limit:20,filter:{datetime_geq:$s,datetime_leq:$e,
        scriptName_in:["greenjobs-platform-staging","greenjobs-platform-staging-uk"]}){
        dimensions{scriptName} sum{requests errors subrequests}
        quantiles{cpuTimeP50 cpuTimeP90 cpuTimeP99 cpuTimeP999 wallTimeP50 wallTimeP99}}}}}"""
    body = json.dumps(
        {"query": q, "variables": {"a": acct, "s": start, "e": end}}
    ).encode()
    req = urllib.request.Request(
        "https://api.cloudflare.com/client/v4/graphql",
        data=body,
        method="POST",
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read())
    except Exception as e:
        return {"status": "not_measured", "reason": type(e).__name__}
    if d.get("errors"):
        return {"status": "not_measured", "reason": str(d["errors"])[:300]}
    rows = d["data"]["viewer"]["accounts"][0]["workersInvocationsAdaptive"]
    return {"status": "measured", "unit": "microseconds", "rows": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rps", type=float, default=15.0)
    ap.add_argument("--duration", type=int, default=60)
    ap.add_argument(
        "--max-requests",
        type=int,
        default=1000,
        help="hard ceiling on GET requests (gentle on Cloudflare)",
    )
    ap.add_argument(
        "--apply",
        type=int,
        default=8,
        help="apply POSTs (5 per IP per 10 min are accepted)",
    )
    ap.add_argument("--out")
    ap.add_argument(
        "--check", action="store_true", help="print the plan only, send nothing"
    )
    a = ap.parse_args()
    if a.rps > 30 or a.max_requests > 2000 or a.apply > 12:
        raise SystemExit(
            "ceiling: rps <= 30, max-requests <= 2000, apply <= 12 (staging is not a soak target)"
        )
    ids = {s: job_ids(s) for s in BOARDS} if not a.check else {"ie": ["ie:strat:1"], "uk": ["uk:strat:1"]}
    p = plan(a.rps, a.duration, a.max_requests, ids)
    if a.check:
        print(json.dumps({"planned_get": len(p), "apply": a.apply, "rps": a.rps}))
        return 0
    samples: list[dict] = []
    lock = threading.Lock()
    start = datetime.now(timezone.utc)

    def one(item):
        name, url = item
        code, ms, _ = http("GET", url)
        with lock:
            samples.append({"scenario": name, "code": code, "ms": ms, "url": url})

    interval = 1.0 / a.rps
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=32) as pool:
        apply_f = pool.submit(run_apply, a.apply, ids)
        for i, item in enumerate(p):
            delay = t0 + i * interval - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            pool.submit(one, item)
        apply_samples = apply_f.result()
    samples.extend(apply_samples)
    end = datetime.now(timezone.utc)
    time.sleep(5)
    summary = {
        "target": "staging",
        "started": start.isoformat(timespec="seconds"),
        "ended": end.isoformat(timespec="seconds"),
        "rps_target": a.rps,
        "achieved_rps": round(len(p) / max(1e-6, (end - start).total_seconds()), 2),
        "jobs_seen": {k: len(v) for k, v in ids.items()},
        "results": summarise(samples),
        "bars": {"p95_ms": P95_BAR_MS, "error_rate": ERR_BAR},
    }
    summary["worker_cpu"] = worker_cpu(
        start.strftime("%Y-%m-%dT%H:%M:%SZ"), end.strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    o = summary["results"]["overall"]
    per = [
        v for k, v in summary["results"].items() if k not in ("overall", "apply_post")
    ]
    ap95 = summary["results"].get("apply_post", {}).get("p95_ms", 0)
    summary["verdict"] = (
        "PASS"
        if (
            o["error_rate"] < ERR_BAR
            and all(v["p95_ms"] < P95_BAR_MS for v in per)
            and ap95 < P95_BAR_MS
        )
        else "FAIL"
    )
    txt = json.dumps(summary, indent=2)
    print(txt)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(txt + "\n")
    return 0 if summary["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
