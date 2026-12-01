"""Jobs + applications reconciliation (CUTOVER hard gate, next to reconcile_accounts.py): Strategies source vs D1.

description: Operator ruling 2026-11-22: zero data loss, customers see no change except the UI. For one site, rebuilds
  what D1 must hold from the source with the importers' own code (strategies_import.py for the report CSVs,
  strategies_full_import.py for the full database export, whose discovery gate must also pass) and checks D1:
  jobs and applications per status (counts source vs D1), every row present with the same per-row hash over its
  canonical fields, its verbatim source row (strategies_source_rows sha256), filter answers, job history events, and
  every application file: D1 application_files row = Strategies manifest (path, record id, size, sha256) = the
  downloaded file = the stored R2 object (staff manifest GET /api/employer/application-files/manifest). Rows the
  platform changed on purpose since the import (an employer's edit, a staff close) are listed as explained, not
  mismatched. Per job, the imported application count is listed next to Strategies' NoApplications (information).
  Exit 1 unless missing == 0 and mismatched == 0 (every entity, files included, and the discovery gate), and, with
  --max-explained N, unless at most N rows are explained (the switch-day reconcile uses 0: nobody can edit yet).
inputs: --site ie|uk; source: --jobs-csv / --applications-csv (repeat; the report CSVs the import used) and/or
  --export DIR|FILE.sql (+ --dialect, --row-counts, --manifest, --files-dir); D1: --d1-sqlite FILE or --d1-dump FILE
  (`npx wrangler@4 d1 export greenjobs --remote --output FILE`); --store-manifest FILE (required when files are
  expected); --as-of YYYY-MM-DD (the import's); --out FILE (JSON: ids and counts only, no names or emails)
outputs: stdout table of totals + the first 20 problems; --out JSON. No network.
exit codes: 0 gate passes, 1 gate fails, 2 usage error
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import strategies_full_import as fi  # noqa: E402
import strategies_import as si  # noqa: E402

EXIT_PASS, EXIT_FAIL, EXIT_USAGE = 0, 1, 2
PROBLEM_CAP = 200
JOB_FIELDS = (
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
    "summary",
    "description",
    "apply_mode",
    "apply_email",
    "apply_url",
    "posted_at",
    "closing_at",
)
APP_FIELDS = (
    "job_id",
    "applicant_name",
    "applicant_email",
    "phone",
    "cover_note",
    "submitted_at",
    "dedupe_key",
)
NEED_TABLES = {
    "jobs",
    "applications",
    "employers",
    "strategies_source_rows",
    "job_strategies_meta",
    "job_history",
    "application_files",
    "application_answers",
    "application_accounts",
}


def row_hash(values: list) -> str:
    return si.hashlib.sha256(si.cjson(values).encode("utf-8")).hexdigest()


def open_d1(args) -> sqlite3.Connection:
    if args.d1_sqlite:
        p = Path(args.d1_sqlite)
        if not p.is_file():
            raise si.UsageError("--d1-sqlite not found")
        c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    elif args.d1_dump:
        p = Path(args.d1_dump)
        if not p.is_file():
            raise si.UsageError("--d1-dump not found")
        c = sqlite3.connect(":memory:")
        c.executescript(p.read_text(encoding="utf-8"))
    else:
        raise si.UsageError("give --d1-sqlite or --d1-dump")
    c.row_factory = sqlite3.Row
    have = {
        r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    if NEED_TABLES - have:
        raise si.UsageError(
            f"D1 view lacks table(s) {', '.join(sorted(NEED_TABLES - have))} (migration 0009 not applied?)"
        )
    return c


def load_store_manifest(path: str | None) -> dict[str, dict] | None:
    if not path:
        return None
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise si.UsageError(f"--store-manifest unreadable: {e}") from e
    rows = d.get("files") if isinstance(d, dict) else d
    if not isinstance(rows, list):
        raise si.UsageError(
            '--store-manifest must be {"files": [...]} (every page merged)'
        )
    return {
        r["store_key"]: r for r in rows if isinstance(r, dict) and r.get("store_key")
    }


# --------------------------------------------------------------------------- expectation from the source


def expected(args, mapping: dict, as_of: date) -> dict:
    """{'jobs': process() result | None, 'applications': ..., 'built': full-export build | None, 'discovery': ...}"""
    out: dict = {"jobs": None, "applications": None, "built": None, "discovery": None}
    if args.export:
        ns = argparse.Namespace(
            site=args.site,
            export=args.export,
            dialect=args.dialect,
            mapping=args.mapping,
            mapping_full=args.mapping_full,
            as_of=as_of.isoformat(),
        )
        tables, smap, fmap, merged, _ = fi.prepare(ns)
        counts = (
            fi.load_row_counts(si.check_input(args.row_counts))
            if args.row_counts
            else None
        )
        out["discovery"] = fi.discover(tables, fmap, smap, merged, counts)
        manifest = (
            fi.load_manifest(si.check_input(args.manifest)) if args.manifest else None
        )
        files_dir = (
            Path(args.files_dir).expanduser().resolve() if args.files_dir else None
        )
        built = fi.build_all(
            tables, fmap, merged, args.site, as_of, files_dir, manifest, args.taxonomy
        )
        out.update(jobs=built["jobs"], applications=built["applications"], built=built)
    if args.jobs_csv or args.applications_csv:
        if args.export:
            raise si.UsageError(
                "give the report CSVs or --export, not both (one source of truth per run)"
            )
        job_ids: set[str] = set()
        if args.jobs_csv:
            ctx = si.Ctx(
                site=args.site,
                report="jobs",
                as_of=as_of,
                cutoff_iso="0000",
                date_formats=mapping["date_formats"],
                taxonomy_path=args.taxonomy,
            )
            res = si.process(
                "jobs",
                [si.check_input(p) for p in args.jobs_csv],
                mapping,
                ctx,
                {"expect_site_tag": args.expect_site_tag, "policy": None},
                set(),
            )
            if args.site == "ie":
                twins: dict = {}
                if (
                    args.uk_jobs_csv
                ):  # the same sterling twins the import used (--uk-jobs-csv)
                    sub = si.Ctx(
                        site="uk",
                        report="jobs",
                        as_of=as_of,
                        cutoff_iso="0000",
                        date_formats=mapping["date_formats"],
                        taxonomy_path=args.taxonomy,
                    )
                    uk = si.process(
                        "jobs",
                        [si.check_input(p) for p in args.uk_jobs_csv],
                        mapping,
                        sub,
                        {"expect_site_tag": None},
                        set(),
                    )
                    twins = si.sterling_twin_index(uk["records"])
                si.apply_sterling_rule(res["records"], twins)
            res["source_table"] = "jobs"
            out["jobs"] = res
            job_ids = {r["source_id"] for r in res["records"]}
        if args.applications_csv:
            if not args.jobs_csv:
                raise si.UsageError(
                    "--applications-csv needs --jobs-csv (the orphan rule of the import)"
                )
            ctx = si.Ctx(
                site=args.site,
                report="applications",
                as_of=as_of,
                cutoff_iso="0000",
                date_formats=mapping["date_formats"],
            )
            res = si.process(
                "applications",
                [si.check_input(p) for p in args.applications_csv],
                mapping,
                ctx,
                {
                    "expect_site_tag": args.expect_site_tag,
                    "policy": None,
                    "job_ids": job_ids,
                },
                set(),
            )
            res["source_table"] = "applications"
            out["applications"] = res
    if out["jobs"] is None and out["applications"] is None:
        raise si.UsageError(
            "no source: give --jobs-csv [--applications-csv] or --export"
        )
    return out


# --------------------------------------------------------------------------- checks


class Tally:
    def __init__(self, name: str):
        self.name = name
        self.t = {
            "source": 0,
            "d1": 0,
            "imported": 0,
            "missing": 0,
            "mismatched": 0,
            "explained": {},
            "extra_in_d1": 0,
        }
        self.problems: list[dict] = []

    def problem(self, kind: str, ident: str, reason: str) -> None:
        self.t[kind] += 1
        if len(self.problems) < PROBLEM_CAP:
            self.problems.append(
                {"entity": self.name, "id": ident, "problem": kind, "reason": reason}
            )

    def explain(self, reason: str) -> None:
        self.t["explained"][reason] = self.t["explained"].get(reason, 0) + 1


def expected_employer(db: sqlite3.Connection, rec: dict):
    v = rec.get("employer_id")
    if isinstance(v, si.Raw):
        eid = v.sql.split("WHERE id = ", 1)[1].rstrip(")").strip("'").replace("''", "'")
        return (
            eid
            if db.execute("SELECT 1 FROM employers WHERE id = ?", (eid,)).fetchone()
            else None
        )
    return v


def check_source_rows(db, site: str, res: dict, entity: str, tally: Tally) -> None:
    table = res.get("source_table") or entity
    for h in res.get("held", []):
        row = db.execute(
            "SELECT row_sha256 FROM strategies_source_rows WHERE site=? AND source_table=? AND source_id=?",
            (site, table, h["source_id"]),
        ).fetchone()
        if row is None:
            tally.problem(
                "missing", h["source_id"], f"source_row_not_in_d1 ({h['disposition']})"
            )
        elif row["row_sha256"] != si.row_sha(h["raw"]):
            tally.problem("mismatched", h["source_id"], "source_row_hash")
        elif h["disposition"] == "excluded:other_site_tag":
            tally.explain("excluded_other_site_tag")
        else:
            # refused by a D1 rule: kept verbatim, but the customer would not see it -> missing until fixed
            tally.problem("missing", h["source_id"], h["disposition"])
    for r in res["records"]:
        row = db.execute(
            "SELECT row_sha256, target_id FROM strategies_source_rows WHERE site=? AND source_table=? AND source_id=?",
            (site, table, r["_source_key"]),
        ).fetchone()
        if row is None:
            tally.problem("missing", r["id"], "source_row_not_in_d1")
        elif row["row_sha256"] != si.row_sha(r["_raw"]) or row["target_id"] != r["id"]:
            tally.problem("mismatched", r["id"], "source_row_hash")


def check_jobs(db, site: str, res: dict, today: str) -> tuple[dict, list[dict]]:
    tally = Tally("job")
    by_status = {"source": {}, "d1": {}}
    want_ids = set()
    for r in res["records"]:
        want_ids.add(r["id"])
        tally.t["source"] += 1
        by_status["source"][r["status"]] = by_status["source"].get(r["status"], 0) + 1
        d = db.execute("SELECT * FROM jobs WHERE id = ?", (r["id"],)).fetchone()
        if d is None:
            tally.problem("missing", r["id"], "not_in_d1")
            continue
        tally.t["d1"] += 1
        by_status["d1"][d["status"]] = by_status["d1"].get(d["status"], 0) + 1
        want = {
            **{k: r.get(k) for k in JOB_FIELDS},
            "employer_id": expected_employer(db, r),
        }
        got = {k: d[k] for k in JOB_FIELDS}
        if d["source"] != "strategies":
            tally.explain(
                "edited_on_platform"
            )  # an employer / staff edit after the import (console source)
        elif row_hash([want[k] for k in JOB_FIELDS]) != row_hash(
            [got[k] for k in JOB_FIELDS]
        ):
            diff = [k for k in JOB_FIELDS if want[k] != got[k]]
            tally.problem("mismatched", r["id"], "fields:" + ",".join(diff)[:120])
            continue
        if d["status"] != r["status"]:
            if d["status"] == "closed" and (
                d["closed_at"] or d["source"] != "strategies"
            ):
                tally.explain("closed_on_platform")
            elif (
                r["status"] == "closed"
                and d["status"] == "live"
                and d["closing_at"]
                and d["closing_at"][:10] < today
            ):
                tally.explain(
                    "expired_since_import"
                )  # the board's live rule closes it on the closing date
            else:
                tally.problem(
                    "mismatched", r["id"], f"status {r['status']}->{d['status']}"
                )
                continue
        tally.t["imported"] += 1
    check_source_rows(db, site, res, "jobs", tally)
    extra = db.execute(
        "SELECT id, created_by FROM jobs WHERE site = ? AND source = 'strategies'", (site,)
    ).fetchall()
    tally.t["extra_in_d1"] = sum(1 for x in extra if x["id"] not in want_ids and x["created_by"] != "import:stub")
    # closed placeholders for applications whose job was missing from the jobs export (strategies_import rescue)
    tally.t["stub_jobs"] = sum(1 for x in extra if x["id"] not in want_ids and x["created_by"] == "import:stub")
    tally.t["by_status"] = by_status
    return tally.t, tally.problems


def check_applications(
    db, site: str, res: dict, jobs_res: dict | None, answers: list[dict] | None
) -> tuple[dict, list[dict]]:
    tally = Tally("application")
    per_job: dict[str, list[int]] = {}
    want_ids = set()
    for r in res["records"]:
        want_ids.add(r["id"])
        tally.t["source"] += 1
        per_job.setdefault(r["job_id"], [0, 0])[0] += 1
        d = db.execute("SELECT * FROM applications WHERE id = ?", (r["id"],)).fetchone()
        if d is None:
            other = db.execute(
                "SELECT id FROM applications WHERE dedupe_key = ?", (r["dedupe_key"],)
            ).fetchone()
            tally.problem(
                "missing",
                r["id"],
                "dedupe_key_taken_by:" + other["id"] if other else "not_in_d1",
            )
            continue
        tally.t["d1"] += 1
        per_job[r["job_id"]][1] += 1
        want = [r.get(k) for k in APP_FIELDS]
        got = [d[k] for k in APP_FIELDS]
        if row_hash(want) != row_hash(got):
            diff = [k for k, a, b in zip(APP_FIELDS, want, got) if a != b]
            tally.problem("mismatched", r["id"], "fields:" + ",".join(diff))
            continue
        tally.t["imported"] += 1
    check_source_rows(db, site, res, "applications", tally)
    extra = db.execute(
        "SELECT id FROM applications WHERE site = ? AND source = 'strategies'", (site,)
    ).fetchall()
    tally.t["extra_in_d1"] = sum(1 for x in extra if x["id"] not in want_ids)
    # per job: imported vs Strategies' own NoApplications counter (information: the counter may count deleted ones)
    counters = {}
    if jobs_res is not None:
        counters = {
            r["id"]: (r.get("_meta") or {}).get("no_applications")
            for r in jobs_res["records"]
        }
    diffs = []
    for jid, (src, got) in sorted(per_job.items()):
        n = counters.get(jid)
        if n is not None and n != src:
            diffs.append(
                {"job_id": jid, "source_rows": src, "d1_rows": got, "NoApplications": n}
            )
    for jid, n in counters.items():
        if n and jid not in per_job:
            diffs.append(
                {"job_id": jid, "source_rows": 0, "d1_rows": 0, "NoApplications": n}
            )
    tally.t["per_job_vs_NoApplications"] = {
        "jobs_differing": len(diffs),
        "first": diffs[:50],
    }
    if answers is not None:
        a = Tally("answer")
        for x in answers:
            a.t["source"] += 1
            d = db.execute(
                "SELECT question, answer, position FROM application_answers WHERE application_id=? AND question_key=?",
                (x["application_id"], x["question_key"]),
            ).fetchone()
            if d is None:
                a.problem(
                    "missing", f"{x['application_id']}#{x['question_key']}", "not_in_d1"
                )
            elif (d["question"], d["answer"], d["position"]) != (
                x["question"],
                x["answer"],
                x["position"],
            ):
                a.problem(
                    "mismatched",
                    f"{x['application_id']}#{x['question_key']}",
                    "answer_hash",
                )
            else:
                a.t["d1"] += 1
                a.t["imported"] += 1
        tally.t["answers"] = a.t
        tally.t["missing"] += a.t["missing"]
        tally.t["mismatched"] += a.t["mismatched"]
        tally.problems += a.problems
    return tally.t, tally.problems


def check_files(
    db, files: list[dict], store: dict[str, dict] | None
) -> tuple[dict, list[dict]]:
    tally = Tally("file")
    tally.t["store_checked"] = store is not None
    for f in files:
        ident = f"{f['application_id']}#{f['source_path']}"
        tally.t["source"] += 1
        if f["status"] != "ok":
            tally.problem(
                (
                    "missing"
                    if f["status"]
                    in (
                        "missing_local",
                        "files_dir_not_given",
                        "orphan_application",
                        "not_in_manifest",
                    )
                    else "mismatched"
                ),
                ident,
                f["status"],
            )
            continue
        d = db.execute(
            "SELECT store_key, sha256, bytes FROM application_files WHERE application_id=? AND kind=? AND source_path=?",
            (f["application_id"], f["kind"], f["source_path"]),
        ).fetchone()
        if d is None or not d["store_key"]:
            tally.problem(
                "missing", ident, "no_d1_row" if d is None else "no_store_key"
            )
            continue
        tally.t["d1"] += 1
        if d["sha256"] != f["sha256"] or d["bytes"] != f["bytes"]:
            tally.problem("mismatched", ident, "d1_sha256_or_size")
            continue
        if store is None:
            tally.problem("missing", ident, "store_not_checked (give --store-manifest)")
            continue
        s = store.get(d["store_key"])
        if s is None or not s.get("present", True):
            tally.problem("missing", ident, "not_in_store")
        elif s.get("sha256") != f["sha256"] or (
            s.get("bytes") is not None and s.get("bytes") != f["bytes"]
        ):
            tally.problem("mismatched", ident, "store_sha256_or_size")
        else:
            tally.t["imported"] += 1
    return tally.t, tally.problems


def check_other_rows(db, site: str, built: dict) -> tuple[dict, list[dict]]:
    tally = Tally("source_row")
    for s in built["source_rows"]:
        tally.t["source"] += 1
        row = db.execute(
            "SELECT row_sha256, disposition FROM strategies_source_rows WHERE site=? AND source_table=? AND source_id=?",
            (site, s["table"], s["source_id"]),
        ).fetchone()
        if row is None:
            tally.problem(
                "missing", s["source_id"], f"{s['entity']} source_row_not_in_d1"
            )
        elif row["row_sha256"] != si.row_sha(s["raw"]):
            tally.problem(
                "mismatched", s["source_id"], f"{s['entity']} source_row_hash"
            )
        elif s["disposition"] != "imported":
            tally.problem(
                "missing", s["source_id"], f"{s['entity']} {s['disposition']}"
            )
        else:
            tally.t["imported"] += 1
    ev = Tally("job_event")
    for e in built["events"]:
        ev.t["source"] += 1
        d = db.execute(
            "SELECT job_id, action, actor, at FROM job_history WHERE id = ?", (e["id"],)
        ).fetchone()
        if d is None:
            ev.problem("missing", e["id"], "not_in_d1")
        elif (d["job_id"], d["action"], d["actor"], d["at"]) != (
            e["job_id"],
            e["action"],
            e["actor"],
            e["at"],
        ):
            ev.problem("mismatched", e["id"], "event_hash")
        else:
            ev.t["imported"] += 1
    tally.t["events"] = ev.t
    tally.t["missing"] += ev.t["missing"]
    tally.t["mismatched"] += ev.t["mismatched"]
    return tally.t, tally.problems + ev.problems


def reconcile(args) -> dict:
    mapping = si.load_mapping(Path(args.mapping))
    as_of = (
        date.fromisoformat(args.as_of)
        if args.as_of
        else datetime.now(timezone.utc).date()
    )
    exp = expected(args, mapping, as_of)
    db = open_d1(args)
    store = load_store_manifest(args.store_manifest)
    today = datetime.now(timezone.utc).date().isoformat()
    report: dict = {
        "tool": "reconcile_jobs",
        "site": args.site,
        "as_of": as_of.isoformat(),
        "problems": [],
    }
    if exp["discovery"] is not None:
        d = exp["discovery"]
        report["discovery"] = {"pass": d["pass"], "failures": d["failures"][:50]}
    if exp["jobs"] is not None:
        report["jobs"], p = check_jobs(db, args.site, exp["jobs"], today)
        report["problems"] += p
    if exp["applications"] is not None:
        answers = exp["built"]["answers"] if exp["built"] is not None else None
        report["applications"], p = check_applications(
            db, args.site, exp["applications"], exp["jobs"], answers
        )
        report["problems"] += p
    if exp["built"] is not None:
        report["files"], p = check_files(db, [f for f in exp["built"]["files"]], store)
        report["problems"] += p
        report["other_source_rows"], p = check_other_rows(db, args.site, exp["built"])
        report["problems"] += p
    missing = sum(
        report[k]["missing"]
        for k in ("jobs", "applications", "files", "other_source_rows")
        if k in report
    )
    mismatched = sum(
        report[k]["mismatched"]
        for k in ("jobs", "applications", "files", "other_source_rows")
        if k in report
    )
    disc_ok = exp["discovery"] is None or exp["discovery"]["pass"]
    explained = sum(
        sum(report[k]["explained"].values())
        for k in ("jobs", "applications", "files", "other_source_rows")
        if k in report
    )
    # audit 2026-12-01 M3: an explained row is not content-checked (e.g. source != 'strategies'), so at the switch
    # (freeze, nobody can edit yet) the caller caps it: --max-explained 0 turns any explained row into a failure
    cap = getattr(args, "max_explained", None)
    explained_ok = cap is None or explained <= cap
    report["gate"] = {
        "missing": missing,
        "mismatched": mismatched,
        "explained": explained,
        "max_explained": cap,
        "explained_ok": explained_ok,
        "discovery_pass": disc_ok,
        "pass": missing == 0 and mismatched == 0 and disc_ok and explained_ok,
    }
    return report


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Jobs + applications reconciliation: Strategies source vs D1 (hard gate)"
    )
    ap.add_argument("--site", required=True, choices=["ie", "uk"])
    ap.add_argument("--jobs-csv", action="append", default=[])
    ap.add_argument("--applications-csv", action="append", default=[])
    ap.add_argument("--uk-jobs-csv", action="append", default=[], help="--site ie: the sterling twins the import used")
    ap.add_argument("--export")
    ap.add_argument("--dialect", choices=["auto", "mssql", "mysql"], default="auto")
    ap.add_argument("--row-counts")
    ap.add_argument("--manifest")
    ap.add_argument("--files-dir")
    ap.add_argument("--store-manifest")
    ap.add_argument("--expect-site-tag")
    ap.add_argument("--as-of")
    ap.add_argument("--taxonomy")
    ap.add_argument("--d1-sqlite")
    ap.add_argument("--d1-dump")
    ap.add_argument("--out")
    ap.add_argument("--max-explained", type=int, help="fail when more than N rows are explained (platform edits, "
                    "closes, expiries, other site tag) instead of compared; the switch-day reconcile uses 0")
    ap.add_argument("--mapping", default=str(si.DEFAULT_MAPPING))
    ap.add_argument("--mapping-full", default=str(fi.DEFAULT_FULL_MAPPING))
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        out_path = si.check_output(args.out, True, []) if args.out else None
        si.refuse_uk_site_tag(args.site, args.expect_site_tag)
        if args.max_explained is not None and args.max_explained < 0:
            raise si.UsageError("--max-explained must be >= 0")
        report = reconcile(args)
    except si.UsageError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_USAGE
    g = report["gate"]
    print(
        f"reconcile_jobs site={args.site}: {'PASS' if g['pass'] else 'FAIL'} missing={g['missing']} "
        f"mismatched={g['mismatched']} discovery={'pass' if g['discovery_pass'] else 'FAIL'}"
        + ("" if g["max_explained"] is None else f" explained={g['explained']} (max {g['max_explained']})")
    )
    for k in ("jobs", "applications", "files", "other_source_rows"):
        if k in report:
            t = report[k]
            print(
                f"  {k:18} source={t['source']:6} d1={t['d1']:6} imported={t['imported']:6} missing={t['missing']:5} "
                f"mismatched={t['mismatched']:5} explained={json.dumps(t['explained'])}"
            )
    for p in report["problems"][:20]:
        print(f"  - {p['entity']} {p['id']}: {p['problem']} ({p['reason']})")
    if out_path:
        si.atomic_write(
            out_path, json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        )
    return EXIT_PASS if g["pass"] else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
