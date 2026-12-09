"""
description: Worker check for the Strategies CV import: the live Worker serves each sampled account's imported CV byte-identical to D1.
inputs: --site ie|uk, --target staging|production, --sample N (default 10), --seed, --report path;
        env CLOUDFLARE_ACCOUNT_ID + the Cloudflare API tokens strategies_cv_link.CF reads.
outputs: stdout summary (counts and account ids only, no PII) + JSON report; exit 0 on SERVE PASS, 1 on FAIL.

For each sampled account whose current CV is an import: insert a 10-minute account_sessions row (sha256 of a random
token, the same shape createSession writes in platform_worker/src/accounts/core.js), GET /<site>/account/cv on the
site host with the __Host-gj_acct cookie, compare sha256 of the body to account_cvs.sha256, then delete the session
row (always, in finally). A request without the cookie must answer 401 (proves the check is not reading a public URL).
Re-runs converge: each run deletes every row it inserted; no other table is written.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import random
import secrets
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent))
load_dotenv()
import strategies_cv_link as link  # noqa: E402
import strategies_export_bot as bot  # noqa: E402

HOSTS = {  # deploy/environments.json board_urls (staging-gj: Pages hosts; workers.dev 301s there)
    "staging": {
        "ie": "https://greenjobs-gj-stg-ie.pages.dev",
        "uk": "https://greenjobs-gj-stg-uk.pages.dev",
    },
    "production": {"ie": "https://www.greenjobs.ie", "uk": "https://www.greenjobs.co.uk"},
}
COOKIE = "__Host-gj_acct"


def iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    p.add_argument("--site", required=True, choices=["ie", "uk"])
    p.add_argument("--target", required=True, choices=sorted(link.TARGETS))
    p.add_argument("--sample", type=int, default=10)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--report", type=Path)
    a = p.parse_args(argv)
    link.DB_ID, link.CV_BUCKET = link.TARGETS[a.target]
    cf = link.CF(bot.Out())
    base = HOSTS[a.target][a.site]
    pool = cf.rows(
        "SELECT c.account_id, c.sha256 FROM account_cvs c JOIN accounts a ON a.id = c.account_id "
        "WHERE c.origin = 'import' AND c.status = 'current' AND a.status = 'active' AND a.email_norm IS NOT NULL "
        f"AND c.account_id IN (SELECT account_id FROM account_sources WHERE site = {link.L(a.site)} AND kind = 'candidate') "
        "ORDER BY c.account_id"
    )
    if not pool:
        print("SERVE FAIL: no current import CVs for this site")
        return 1
    sample = random.Random(a.seed).sample(pool, min(a.sample, len(pool)))
    anon = requests.get(
        f"{base}/{a.site}/account/cv", timeout=30, allow_redirects=False
    ).status_code
    res, ok, made = [], 0, []
    for r in sample:
        tok = secrets.token_urlsafe(32)
        h = hashlib.sha256(tok.encode()).hexdigest()
        made.append(h)
        now = dt.datetime.now(dt.timezone.utc)
        o = {"account_id": r["account_id"]}
        try:
            cf.d1(
                "INSERT INTO account_sessions (session_hash, account_id, site, created_at, expires_at, last_seen_at) "
                "VALUES (?1, ?2, ?3, ?4, ?5, ?4)",
                [
                    h,
                    r["account_id"],
                    a.site,
                    iso(now),
                    iso(now + dt.timedelta(minutes=10)),
                ],
            )
            g = requests.get(
                f"{base}/{a.site}/account/cv",
                headers={"Cookie": f"{COOKIE}={tok}"},
                timeout=60,
                allow_redirects=False,
            )
            o["status"] = g.status_code
            o["sha_ok"] = (
                g.status_code == 200
                and hashlib.sha256(g.content).hexdigest() == r["sha256"]
            )
        except Exception as e:  # recorded as a failed sample, never swallowed
            o["status"], o["sha_ok"], o["error"] = None, False, type(e).__name__
        finally:
            cf.d1("DELETE FROM account_sessions WHERE session_hash = ?1", [h])
        ok += bool(o["sha_ok"])
        res.append(o)
    inl = ",".join(link.L(x) for x in made)
    left = cf.rows(f"SELECT COUNT(*) AS n FROM account_sessions WHERE session_hash IN ({inl})")[0]["n"]
    rep = {
        "site": a.site,
        "target": a.target,
        "host": base,
        "pool": len(pool),
        "sampled": len(sample),
        "served_identical": ok,
        "anonymous_status": anon,
        "pass": ok == len(sample) and anon == 401 and left == 0,
        "samples": res,
        "sessions_left": left,
    }
    if a.report:
        a.report.write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: v for k, v in rep.items() if k != "samples"}))
    print("SERVE PASS" if rep["pass"] else "SERVE FAIL")
    return 0 if rep["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
