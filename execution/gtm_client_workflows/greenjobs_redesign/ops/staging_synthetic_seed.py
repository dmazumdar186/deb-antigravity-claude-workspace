"""Prod-scale SYNTHETIC data for a staging D1 (staging-gj): jobs, employers, applications, accounts at production's row counts.

description: Writes deterministic synthetic rows (never production data: every value is generated here, every address
  is @example.com) at production's 6 Dec 2026 row counts (read-only COUNTs, split IE/UK as prod): 73,177 jobs (closed,
  as 99.7% of prod is; public boards unchanged), their job_facets + job_flags rows (the staff console list joins both),
  2,049 employers, 278,361 applications, 171,527 accounts + 180,075 account_sources. All ids carry a `syn` marker
  (`{site}:strat:syn…`, `acct:` + sha of `syn|n`) so they never collide with the Gaia/test seed and can be counted.
  Idempotent: INSERT … ON CONFLICT DO NOTHING; a marker row in audit_log (action staging.synthetic_seed, entity_id =
  SEED_VERSION) is written last, and a run that finds the marker AND the expected synthetic job count is a no-op.
  Refuses any environment that is not kind staging and any D1 named / id'd like production. Spend 0.00 (D1 writes are
  inside the plan); never sends mail.
inputs: --env (environments.json env, default staging-gj); --out DIR (default .tmp/staging_synthetic_seed);
  --scale F (default 1.0; <1 for a quick rehearsal); --execute (load into the remote D1; default: write the SQL files
  and print the wrangler commands only); --force (load even when the marker is present);
  env CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID (the staging env's account; release.py's pinned account id is checked)
outputs: DIR/NN_<table>.sql files (each statement < 90 KB, D1's limit is 100 KB) and DIR/manifest.json {counts, files,
  bytes}; with --execute, `wrangler d1 execute <d1> --remote --file` per file, then a COUNT check; stdout summary JSON
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
CFG = (
    ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy/environments.json"
)
WORKER_DIR = "execution/gtm_client_workflows/greenjobs_redesign/platform_worker"
TAXONOMY = ROOT / WORKER_DIR / "src/taxonomy.json"
PRODUCTION_D1 = ("greenjobs", "80afd052-3b92-419e-8ad9-b5b3d8fc445b")
SEED_VERSION = "syn-v1-2026-12-06"
MARKER_ACTION = "staging.synthetic_seed"
MAX_STMT = 90_000
FILE_BYTES = 90_000_000

# Production row counts, read-only COUNT(*) on D1 `greenjobs` 2026-12-06 (no row values were read).
PROD = {
    "jobs": {"ie": 19499, "uk": 53678},
    "employers": {"ie": 423, "uk": 1626},
    "applications": {"ie": 24113, "uk": 254248},
    "accounts": 171527,
    "candidate_sources": {"ie": 30188, "uk": 147847},
    "employer_sources": {"ie": 419, "uk": 1621},
}
TS0 = "2026-12-06T00:00:00Z"
WORDS = [
    "renewable", "energy", "project", "engineer", "site", "survey", "wind", "solar", "grid", "storage", "carbon",
    "retrofit", "ecology", "consultant", "planning", "environmental", "impact", "assessment", "water",
    "treatment", "biodiversity", "heat", "pump", "insulation", "offshore", "turbine", "maintenance", "technician",
    "commissioning", "permitting", "stakeholder", "reporting", "sustainability", "analyst", "circular", "economy",
    "waste", "recycling", "hydrogen", "electrolyser", "transmission", "substation", "design", "compliance",
    "safety", "delivery", "programme", "manager", "graduate", "senior", "principal", "director", "hybrid",
    "remote", "office", "travel", "team", "client", "budget", "schedule", "data"
]
LOCS = {
    "ie": [
        "Dublin",
        "Cork",
        "Galway",
        "Limerick",
        "Waterford",
        "Kildare",
        "Remote, Ireland",
    ],
    "uk": [
        "London",
        "Manchester",
        "Bristol",
        "Edinburgh",
        "Glasgow",
        "Leeds",
        "Belfast",
        "Remote, UK",
    ],
}


def q(v: object) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, int):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def h(s: str, n: int = 24) -> str:
    return hashlib.sha256(s.encode()).hexdigest()[:n]


def ts(rnd: random.Random) -> str:
    y = rnd.randint(2008, 2026)
    return f"{y}-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}T{rnd.randint(0, 23):02d}:{rnd.randint(0, 59):02d}:00Z"


def text(rnd: random.Random, n_chars: int) -> str:
    out, size = [], 0
    while size < n_chars:
        w = rnd.choice(WORDS)
        out.append(w)
        size += len(w) + 1
    return " ".join(out)[:n_chars]


def scaled(n: int, scale: float) -> int:
    return max(1, int(round(n * scale)))


class Writer:
    """Multi-row INSERT … ON CONFLICT DO NOTHING statements, each < MAX_STMT bytes, files < FILE_BYTES."""

    def __init__(self, out: Path) -> None:
        self.out, self.files, self.idx, self.path, self.size, self.total = (
            out,
            [],
            0,
            None,
            0,
            0,
        )

    def _file(self, table: str) -> None:
        if self.path is None or self.size > FILE_BYTES:
            self.idx += 1
            p = self.out / f"{self.idx:02d}_{table}.sql"
            self.files.append(p.name)
            p.write_text("", encoding="utf-8")  # create / truncate; statements are appended below
            self.path, self.size = p, 0

    def table(self, table: str, cols: list[str], rows) -> int:
        head = f"INSERT INTO {table} ({', '.join(cols)}) VALUES\n"
        tail = " ON CONFLICT DO NOTHING;\n"
        batch: list[str] = []
        blen, n = 0, 0

        def flush() -> None:
            nonlocal batch, blen
            if batch:
                self._file(table)
                s = head + ",\n".join(batch) + tail
                with self.path.open("a", encoding="utf-8", newline="\n") as fh:
                    fh.write(s)
                self.size += len(s)
                self.total += len(s)
                batch, blen = [], 0

        for r in rows:
            v = "(" + ", ".join(q(x) for x in r) + ")"
            if blen + len(v) + len(head) + 40 > MAX_STMT:
                flush()
            batch.append(v)
            blen += len(v) + 2
            n += 1
        flush()
        self.path = None  # one table never shares a file with the next (load order = file order)
        return n


def build(out: Path, scale: float) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.sql"):
        old.unlink()
    sectors = [
        s["name"] for s in json.loads(TAXONOMY.read_text(encoding="utf-8"))["sectors"]
    ]
    tax_v = json.loads(TAXONOMY.read_text(encoding="utf-8"))["version"]
    w, counts = Writer(out), {}
    rnd = random.Random(20261206)
    emp_ids = {
        s: [f"{s}:strat:syn-e{i}" for i in range(scaled(PROD["employers"][s], scale))]
        for s in ("ie", "uk")
    }

    def employers():
        for s, ids in emp_ids.items():
            for i, eid in enumerate(ids):
                name = f"Synthetic Employer {s.upper()} {i:04d}"
                t = ts(rnd)
                yield (
                    eid,
                    s,
                    "strategies",
                    f"syn-e{i}",
                    name,
                    name.lower(),
                    None,
                    None,
                    None,
                    None,
                    None,
                    t,
                    t,
                    t,
                )

    counts["employers"] = w.table(
        "employers",
        [
            "id",
            "site",
            "source",
            "source_id",
            "name",
            "name_norm",
            "contact_name",
            "contact_email",
            "phone",
            "website",
            "logo_key",
            "last_active_at",
            "created_at",
            "updated_at",
        ],
        employers(),
    )
    job_ids = {
        s: [f"{s}:strat:syn{i}" for i in range(scaled(PROD["jobs"][s], scale))]
        for s in ("ie", "uk")
    }
    job_meta: dict[str, tuple[str, str]] = {}

    def jobs():
        for s, ids in job_ids.items():
            cur = "EUR" if s == "ie" else "GBP"
            for i, jid in enumerate(ids):
                t = ts(rnd)
                sec = rnd.sample(sectors, rnd.randint(1, 3))
                lo = rnd.randrange(25000, 90000, 1000)
                desc = text(rnd, rnd.randint(1800, 3800))  # prod mean 2,839 chars
                job_meta[jid] = (t, desc)
                yield (
                    jid,
                    s,
                    "strategies",
                    f"syn{i}",
                    rnd.choice(emp_ids[s]),
                    f"Synthetic {rnd.choice(WORDS).title()} {rnd.choice(WORDS).title()} {i}",
                    rnd.choice(LOCS[s]),
                    None,
                    "Permanent",
                    lo,
                    lo + 10000,
                    cur,
                    "year",
                    None,
                    json.dumps(sec),
                    None,
                    desc,
                    "email",
                    f"synthetic-employer-{s}@example.com",
                    None,
                    "closed",
                    t,
                    t,
                    t,
                    "import",
                    1,
                    t,
                    t,
                )

    counts["jobs"] = w.table(
        "jobs",
        [
            "id",
            "site",
            "source",
            "source_id",
            "employer_id",
            "title",
            "location",
            "region",
            "job_type",
            "sal_min",
            "sal_max",
            "currency",
            "period",
            "sal_text",
            "sectors_json",
            "summary",
            "description",
            "apply_mode",
            "apply_email",
            "apply_url",
            "status",
            "posted_at",
            "closing_at",
            "closed_at",
            "created_by",
            "version",
            "created_at",
            "updated_at",
        ],
        jobs(),
    )

    def facets():
        for s, ids in job_ids.items():
            for jid in ids:
                t, desc = job_meta[jid]
                yield (
                    jid,
                    json.dumps(rnd.sample(sectors, 2)),
                    "[]",
                    "Permanent",
                    "unspecified",
                    "[]",
                    s,
                    0,
                    desc[:1400],
                    tax_v,
                    "import",
                    t,
                )

    counts["job_facets"] = w.table(
        "job_facets",
        [
            "job_id",
            "sectors_json",
            "regions_json",
            "job_type",
            "workplace",
            "contract_json",
            "loc_class",
            "is_agency",
            "search_text",
            "taxonomy_version",
            "set_by",
            "updated_at",
        ],
        facets(),
    )
    counts["job_flags"] = w.table(
        "job_flags",
        ["job_id", "featured", "source", "updated_at"],
        ((jid, 0, "import", job_meta[jid][0]) for s in job_ids for jid in job_ids[s]),
    )
    job_meta.clear()

    def applications():
        for s in ("ie", "uk"):
            for i in range(scaled(PROD["applications"][s], scale)):
                t = ts(rnd)
                yield (
                    f"{s}:strat:app-syn{i}",
                    s,
                    "strategies",
                    f"app-syn{i}",
                    rnd.choice(job_ids[s]),
                    None,
                    f"Synthetic Applicant {i}",
                    f"synthetic-applicant-{s}-{i}@example.com",
                    None,
                    None,
                    None,
                    None,
                    "imported",
                    hashlib.sha256(f"syn|{s}|{i}".encode()).hexdigest(),
                    t,
                    t,
                    t,
                )

    counts["applications"] = w.table(
        "applications",
        [
            "id",
            "site",
            "source",
            "source_id",
            "job_id",
            "candidate_id",
            "applicant_name",
            "applicant_email",
            "phone",
            "cover_note",
            "cv_key",
            "routed_to",
            "delivery_status",
            "dedupe_key",
            "submitted_at",
            "created_at",
            "updated_at",
        ],
        applications(),
    )
    n_acc = scaled(PROD["accounts"], scale)
    acct = [f"acct:{h(f'syn|{i}')}" for i in range(n_acc)]

    def accounts():
        for i, aid in enumerate(acct):
            t = ts(rnd)
            yield (
                aid,
                f"synthetic-{i}@example.com",
                "active",
                "Synthetic",
                f"Account{i}",
                t,
                t,
            )

    counts["accounts"] = w.table(
        "accounts",
        [
            "id",
            "email_norm",
            "status",
            "first_name",
            "last_name",
            "created_at",
            "updated_at",
        ],
        accounts(),
    )

    def sources():
        uk_n = min(scaled(PROD["candidate_sources"]["uk"], scale), n_acc)
        ie_n = min(scaled(PROD["candidate_sources"]["ie"], scale), n_acc)
        for i in range(uk_n):  # accounts 0..uk_n-1 hold a UK candidate record
            yield ("uk", "candidate", f"syn{i}", acct[i], None, None, None, TS0)
        for k in range(
            ie_n
        ):  # the last ie_n accounts hold an IE one (overlap = members of both boards, as prod)
            i = n_acc - ie_n + k
            yield ("ie", "candidate", f"syn{i}", acct[i], None, None, None, TS0)
        for s in ("ie", "uk"):
            for e in range(
                min(scaled(PROD["employer_sources"][s], scale), len(emp_ids[s]))
            ):
                yield (
                    s,
                    "employer",
                    f"syn-e{e}",
                    acct[rnd.randrange(n_acc)],
                    emp_ids[s][e],
                    None,
                    None,
                    TS0,
                )

    counts["account_sources"] = w.table(
        "account_sources",
        [
            "site",
            "kind",
            "source_id",
            "account_id",
            "employer_id",
            "source_email_hash",
            "cv_filename",
            "imported_at",
        ],
        sources(),
    )
    marker = (
        TS0,
        "staging-synthetic-seed",
        MARKER_ACTION,
        "seed",
        SEED_VERSION,
        f"staging-synthetic-seed:{SEED_VERSION}",
        json.dumps({"counts": counts, "scale": scale}),
    )
    counts_marker = w.table(
        "audit_log",
        ["at", "actor", "action", "entity", "entity_id", "request_id", "detail_json"],
        [marker],
    )
    assert counts_marker == 1
    m = {
        "seed_version": SEED_VERSION,
        "scale": scale,
        "counts": counts,
        "files": w.files,
        "bytes": w.total,
    }
    (out / "manifest.json").write_text(json.dumps(m, indent=1) + "\n", encoding="utf-8")
    return m


def staging_target(env: str) -> dict:
    cfg = json.loads(CFG.read_text(encoding="utf-8"))
    ec = cfg["envs"].get(env)
    if not ec:
        raise SystemExit(f"unknown env {env!r}")
    if ec.get("kind") != "staging" or env == "production":
        raise SystemExit(f"refused: {env} is not a staging environment")
    toml = (ROOT / WORKER_DIR / "wrangler.toml").read_text(encoding="utf-8")
    if ec["d1"] in PRODUCTION_D1 or f'[env.{ec["wrangler_env"]}]' not in toml:
        raise SystemExit(
            "refused: the target D1 is production's (or the wrangler env is missing)"
        )
    want = ec.get("account_id")
    if want and os.environ.get("CLOUDFLARE_ACCOUNT_ID") != want:
        raise SystemExit(
            f"refused: CLOUDFLARE_ACCOUNT_ID is not {env}'s pinned account"
        )
    return ec


def wrangler(ec: dict, *args: str, timeout: int = 3600) -> subprocess.CompletedProcess:
    cmd = [
        "npx",
        "--no-install",
        f"--prefix={WORKER_DIR}",
        "wrangler",
        "d1",
        "execute",
        ec["d1"],
        "--remote",
        *args,
        "--config",
        f"{WORKER_DIR}/wrangler.toml",
        "--env",
        ec["wrangler_env"],
    ]
    return subprocess.run(
        cmd,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def query(ec: dict, sql: str) -> list[dict]:
    p = wrangler(ec, "--json", "--command", sql, timeout=300)
    if p.returncode != 0:
        raise SystemExit(
            f"wrangler query failed (exit {p.returncode}): {(p.stderr or p.stdout)[-300:]}"
        )
    try:
        return json.loads(p.stdout)[0]["results"]
    except (ValueError, KeyError, IndexError) as e:
        raise SystemExit(f"wrangler query output unreadable: {type(e).__name__}") from e


def synthetic_counts(ec: dict) -> dict:
    r = query(
        ec,
        "SELECT (SELECT count(1) FROM jobs WHERE id LIKE '__:strat:syn%') AS jobs, "
        "(SELECT count(1) FROM applications WHERE id LIKE '__:strat:app-syn%') AS applications, "
        "(SELECT count(1) FROM employers WHERE id LIKE '__:strat:syn-e%') AS employers, "
        "(SELECT count(1) FROM accounts WHERE email_norm LIKE 'synthetic-%@example.com') AS accounts, "
        f"(SELECT count(1) FROM audit_log WHERE action = '{MARKER_ACTION}' AND entity_id = '{SEED_VERSION}') AS marker",
    )
    return r[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="prod-scale synthetic staging D1 seed")
    ap.add_argument("--env", default="staging-gj")
    ap.add_argument("--out", type=Path, default=ROOT / ".tmp/staging_synthetic_seed")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    if not 0 < a.scale <= 1:
        raise SystemExit("--scale must be in (0, 1]")
    ec = staging_target(a.env)
    want_jobs = sum(scaled(n, a.scale) for n in PROD["jobs"].values())
    if a.execute and not a.force:
        before = synthetic_counts(ec)
        if before.get("marker") and before.get("jobs") == want_jobs:
            print(
                json.dumps(
                    {
                        "status": "noop",
                        "reason": "marker present and job count matches",
                        "counts": before,
                    }
                )
            )
            return 0
    m = build(a.out, a.scale)
    if not a.execute:
        for f in m["files"]:
            print(
                f"would run: wrangler d1 execute {ec['d1']} --remote --file {a.out / f} --env {ec['wrangler_env']} --config {WORKER_DIR}/wrangler.toml"
            )
        print(
            json.dumps({"status": "dry_run", **{k: m[k] for k in ("counts", "bytes")}})
        )
        return 0
    for f in m["files"]:
        p = wrangler(ec, "--yes", "--file", str(a.out / f))
        if p.returncode != 0:
            print(
                f"FAILED on {f} (exit {p.returncode}): {(p.stderr or p.stdout)[-400:]}",
                file=sys.stderr,
            )
            return 1
        print(f"loaded {f}", flush=True)
    after = synthetic_counts(ec)
    ok = after.get("marker") == 1 and after.get("jobs") == m["counts"]["jobs"]
    print(
        json.dumps(
            {
                "status": "loaded" if ok else "count_mismatch",
                "expected": m["counts"],
                "found": after,
            }
        )
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
