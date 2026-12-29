"""Delete our own closed test jobs from the live boards, with the test applications and test CV files (rows A13, H16).

description: Finds the jobs of the four internal test companies by exact company id. A job is listed only if it is
  closed, was made in the staff or employer console, has been quiet for --min-age-hours, and every application to it
  comes from our own test account. Any other applicant puts the application on the "do not delete, ask" list and holds
  the whole job. Rows that a foreign key ties to the job or application go with it. Never touched: the companies, the
  test account and its CVs, audit_log, the credit and mail ledgers.
inputs: env GREENJOBS_CF_TOKEN; D1 greenjobs; R2 greenjobs-cvs
outputs: <state>/list.json (ids), <state>/export_<time>.json (full rows and test files for undo, owner-only),
  <state>/ledger.jsonl; stdout counts and ids only

  python3 test_data_cleanup.py                                        # dry run, writes the list and the undo export
  python3 test_data_cleanup.py --execute --expect-count JOBS/APPLICATIONS/FILES
  --include-orphans          also delete rows that name a deleted job without a foreign key (counters, saves of the
                             test account, the "closed when the company was disabled" list)
  --include-application ID   the owner said this application on the ask list is a test and may go
  --show-kept                count the rows that hang on the kept companies and test account (there is no delete for them)
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cleanup_common as C  # noqa: E402

BUCKET = "greenjobs-cvs"
COMPANIES = ("ie:gj:8a795adb-2879-41be-821d-4981d3ee0515", "uk:gj:24bf052b-4934-4212-9ff5-70abbfb9f17d",
             "uk:gj:a1414caa-5220-4028-b5b9-78269992a2f8", "uk:gj:afd2c50a-0b8a-4b12-b15d-2ee80debf6f7")
ACCOUNT = "acct:f5c1d4bd571abf8291a56902"
MAX_JOBS, MAX_FILE = 60, 1_000_000
UUID = "[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
JOB_ID = re.compile(rf"^(ie|uk):gj:{UUID}$")
APP_ID = re.compile(rf"^(ie|uk):apply:{UUID}$")
CV_KEY = re.compile(rf"^cv/(ie|uk)/\d{{4}}/\d{{2}}/{UUID}\.[a-z]{{3,4}}$")
STAMP = re.compile(r"^[0-9T:.Z-]{10,30}$")

# table: column. "with" = a foreign key requires it; "orphan" = names the job, no foreign key; "hold" = a real link
# to something else, so the job is not plain test data; "keep" = records that always stay.
JOB_REFS = {
    "with": {"job_facets": "job_id", "job_flags": "job_id", "job_promotions": "job_id", "job_strategies_meta": "job_id"},
    "orphan": {"job_counters": "job_id", "account_saved_jobs": "job_id", "employer_disable_jobs": "job_id",
               "job_expiry_reminders": "job_id", "job_history": "job_id", "job_review": "job_id"},
    "hold": {"job_links": "board_job_id", "strategies_source_rows": "target_id"},
    "keep": {"audit_log": "entity_id", "employer_entitlement_ledger": "ref", "employer_credit_history": "ref",
             "list_mail_ledger": "key"},
}
APP_REFS = {
    "with": {"application_accounts": "application_id", "application_answers": "application_id"},
    "hold": {"application_files": "application_id"},
    "keep": {"audit_log": "entity_id"},
}
KEY_COLUMNS = {"account_cvs": "store_key", "account_cv_blobs": "store_key", "application_files": "store_key",
               "candidates": "cv_key"}


def check_schema(cf: C.Cf) -> None:
    """Stop if the live database has a link to jobs or applications that this script does not know."""
    known = {("jobs", t) for g in JOB_REFS.values() for t in g} | {("applications", t) for g in APP_REFS.values() for t in g}
    fks = cf.select("SELECT m.name AS t, f.\"table\" AS parent FROM sqlite_master m JOIN pragma_foreign_key_list(m.name) f "
                    "WHERE m.type = 'table' AND m.name NOT LIKE '_cf_%' AND f.\"table\" IN ('jobs', 'applications')")
    cols = C.live_columns(cf)
    found = {(r["parent"], r["t"]) for r in fks}
    found |= {("jobs", t) for t, cs in cols.items() if "job_id" in cs or "board_job_id" in cs}
    found |= {("applications", t) for t, cs in cols.items() if "application_id" in cs}
    unknown = found - known - {("jobs", "applications")}
    if unknown:
        raise C.Stop("unknown tables refer to jobs or applications: " + ", ".join(sorted(t for _, t in unknown)))
    for p, t in {(r["parent"], r["t"]) for r in fks}:
        group = JOB_REFS if p == "jobs" else APP_REFS
        if t != "applications" and t not in group["with"] and t not in group["hold"]:
            raise C.Stop(f"{t} now has a foreign key to {p}")
    if cf.select("SELECT name FROM sqlite_master WHERE type = 'trigger'"):
        raise C.Stop("the database now has triggers: check what a delete would start")


def by_id(cf: C.Cf, table: str, col: str, ids: list[str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in cf.select_in(f"SELECT * FROM {table} WHERE {col} IN ({{in}})", ids) if ids else []:
        out.setdefault(r[col], []).append(r)
    return out


def build(cf: C.Cf, allowed: set[str], min_age_h: float, now: datetime) -> dict:
    check_schema(cf)
    have = {r["id"] for r in cf.select_in("SELECT id FROM employers WHERE id IN ({in})", list(COMPANIES))}
    acct = cf.select("SELECT email_norm FROM accounts WHERE id = ?1", [ACCOUNT])
    if have != set(COMPANIES) or len(acct) != 1 or "@" not in (acct[0]["email_norm"] or ""):
        raise C.Stop("a test company or the test account is not there")
    ours = acct[0]["email_norm"].lower()
    jobs = {r["id"]: r for r in cf.select_in("SELECT * FROM jobs WHERE employer_id IN ({in})", list(COMPANIES))}
    apps = {r["id"]: r for r in cf.select_in("SELECT * FROM applications WHERE job_id IN ({in})", sorted(jobs))} if jobs else {}
    jref = {g: {t: by_id(cf, t, c, sorted(jobs)) for t, c in d.items()} for g, d in JOB_REFS.items()}
    aref = {g: {t: by_id(cf, t, c, sorted(apps)) for t, c in d.items()} for g, d in APP_REFS.items()}

    # who else uses these CV keys
    keys = sorted({a["cv_key"] for a in apps.values() if a["cv_key"]})
    shared: set[str] = set()
    for t, c in KEY_COLUMNS.items():
        shared |= set(by_id(cf, t, c, keys)) if keys else set()
    owners: dict[str, set[str]] = {}
    if keys:
        for lo, hi in C.scan_chunks(cf, "applications"):
            for r in cf.select_in(f"SELECT id, cv_key FROM applications WHERE rowid > {lo} AND rowid <= {hi} "
                                  "AND cv_key IN ({in})", keys):
                owners.setdefault(r["cv_key"], set()).add(r["id"])
    # one listing per month folder; only the wanted keys are kept in memory
    objects: dict[str, dict] = {}
    for p in sorted({k.rsplit("/", 1)[0] + "/" for k in keys}):
        objects.update({k: v for k, v in cf.list(BUCKET, p).items() if k in keys})

    ask: dict[str, str] = {}
    for i, a in apps.items():
        why = None
        if (a["applicant_email"] or "").lower() != ours:
            why = "applicant is not the test account"
        elif a["candidate_id"] or a["source"] != "apply" or not APP_ID.match(i):
            why = "not made through the application form"
        elif any(r["account_id"] != ACCOUNT for r in aref["with"]["application_accounts"].get(i, [])):
            why = "linked to another account"
        elif any(aref["hold"][t].get(i) for t in aref["hold"]):
            why = "has extra files"
        if why and i not in allowed:
            ask[i] = why
    if allowed - set(apps):
        raise C.Stop("--include-application names an application that is not on a test job")

    cutoff = (now - timedelta(hours=min_age_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    items, held, export, missing = [], {}, {}, []
    for j, r in sorted(jobs.items()):
        mine = sorted(i for i, a in apps.items() if a["job_id"] == j)
        files = sorted(apps[i]["cv_key"] for i in mine if apps[i]["cv_key"])
        why = None
        if r["status"] != "closed":
            why = "not closed"
        elif not JOB_ID.match(j) or r["source"] != "console" or r["employer_id"] not in COMPANIES:
            why = "not made in the console"
        elif not STAMP.match(r["updated_at"] or "") or r["updated_at"] > cutoff:
            why = "changed too recently"
        elif any(i in ask for i in mine):
            why = "has an application on the ask list"
        elif any(jref["hold"][t].get(j) for t in jref["hold"]):
            why = "linked to an imported job"
        elif any(s["account_id"] != ACCOUNT for s in jref["orphan"]["account_saved_jobs"].get(j, [])):
            why = "saved by another account"
        elif any(not CV_KEY.match(k) or k in shared or owners.get(k, set()) - set(mine) for k in files):
            why = "CV file is used elsewhere or has an unexpected name"
        elif any(k in objects and objects[k]["size"] > MAX_FILE for k in files):
            why = "CV file is too big for a test file"
        if why:
            held[j] = why
            continue
        missing += [k for k in files if k not in objects]
        rows = {"jobs": [r], "applications": [apps[i] for i in mine]}
        for t in JOB_REFS["with"]:
            rows[t] = jref["with"][t].get(j, [])
        for t in APP_REFS["with"]:
            rows[t] = [x for i in mine for x in aref["with"][t].get(i, [])]
        orphans = {t: jref["orphan"][t].get(j, []) for t in JOB_REFS["orphan"]}
        export[j] = {"rows": rows, "no_foreign_key": orphans}
        items.append({
            "job": j, "company": r["employer_id"], "updated_at": r["updated_at"], "version": r["version"],
            "applications": mine, "files": [k for k in files if k in objects],
            "fingerprint": hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
            "refs": {**{t: len(v) for t, v in rows.items()}, **{t: len(v) for t, v in orphans.items()}},
            "kept_refs": {**{t: len(jref["keep"][t].get(j, [])) for t in JOB_REFS["keep"]},
                          "audit_log_applications": sum(len(aref["keep"]["audit_log"].get(i, [])) for i in mine)},
        })
    return {"created_at": C.now_iso(), "items": items, "held": held, "ask": ask, "files_missing": len(missing),
            "found": {"jobs": len(jobs), "applications": len(apps)}, "include_applications": sorted(allowed),
            "digest": C.digest(x["job"] + x["fingerprint"] for x in items), "_export": export}


def totals(plan: dict) -> tuple[int, int, int]:
    return (len(plan["items"]), sum(len(x["applications"]) for x in plan["items"]), sum(len(x["files"]) for x in plan["items"]))


def save_export(cf: C.Cf, state: Path, live: dict, jobs: set[str]) -> Path:
    """Full rows and the test CV files of `jobs`: enough to put everything back (jobs first, then the rest)."""
    out = {"created_at": C.now_iso(), "database": C.DB_ID, "bucket": BUCKET, "restore_order":
           ["jobs", *JOB_REFS["with"], "applications", *APP_REFS["with"], "no_foreign_key", "files"], "jobs": {}, "files": {}}
    for x in live["items"]:
        if x["job"] not in jobs:
            continue
        out["jobs"][x["job"]] = live["_export"][x["job"]]
        for k in x["files"]:
            out["files"][k] = base64.b64encode(cf.get(BUCKET, k)).decode()
    p = state / f"export_{datetime.now(timezone.utc):%Y%m%dT%H%M%S%f}.json"
    C.save_json(p, out)
    return p


def statements(x: dict, orphans: bool) -> list[tuple[str, int]]:
    """(SQL, rows it must change) for one job. Every statement does nothing unless the job is exactly as listed.

    D1 runs them as one batch; a new application makes the last one fail on its foreign key and undoes them all."""
    j = x["job"]
    if not (JOB_ID.match(j) and x["company"] in COMPANIES and STAMP.match(x["updated_at"]) and isinstance(x["version"], int)
            and all(APP_ID.match(i) for i in x["applications"])):
        raise C.Stop("a listed value has an unexpected shape")
    same = (f"id = '{j}' AND employer_id = '{x['company']}' AND status = 'closed' AND version = {x['version']} "
            f"AND updated_at = '{x['updated_at']}'")
    guard = f"EXISTS (SELECT 1 FROM jobs WHERE {same})"
    out = []
    if x["applications"]:
        ids = ", ".join(f"'{i}'" for i in x["applications"])
        for t, c in APP_REFS["with"].items():
            out.append((f"DELETE FROM {t} WHERE {c} IN ({ids}) AND {guard}", x["refs"][t]))
        out.append((f"DELETE FROM applications WHERE id IN ({ids}) AND job_id = '{j}' AND {guard}", len(x["applications"])))
    for t, c in JOB_REFS["with"].items():
        out.append((f"DELETE FROM {t} WHERE {c} = '{j}' AND {guard}", x["refs"][t]))
    if orphans:
        for t, c in JOB_REFS["orphan"].items():
            only = f" AND account_id = '{ACCOUNT}'" if t == "account_saved_jobs" else ""
            out.append((f"DELETE FROM {t} WHERE {c} = '{j}'{only} AND {guard}", -1))  # counters move: any number is fine
    out.append((f"DELETE FROM jobs WHERE {same}", 1))
    return out


def execute(cf: C.Cf, plan: dict, live: dict, ledger: C.Ledger, orphans: bool, busy: Callable, state: Path) -> tuple[int, int]:
    now_ok = {x["job"]: x for x in live["items"]}
    rows_done, files_done, tried = ledger.ids("rows_deleted"), ledger.ids("file_deleted"), ledger.ids("intent")
    unsure = [x["job"] for x in plan["items"] if x["job"] not in rows_done and x["job"] not in now_ok]
    if unsure:  # the answer to the last delete was lost: look whether the rows went
        left = {r["id"] for r in cf.select_in("SELECT id FROM jobs WHERE id IN ({in})", unsure)}
        if left or set(unsure) - tried:
            raise C.Stop(f"{len(unsure)} listed jobs no longer pass the checks: make a new dry run")
        ledger.add(event="rows_deleted", ids=unsure)
        rows_done |= set(unsure)
    todo = [x for x in plan["items"] if x["job"] not in rows_done]
    if any(now_ok[x["job"]]["fingerprint"] != x["fingerprint"] for x in todo):
        raise C.Stop("a listed job or one of its rows changed since the dry run: make a new dry run")
    if todo:
        print(f"undo export: {save_export(cf, state, live, {x['job'] for x in todo})}")
    n_rows = n_files = 0
    for x in plan["items"]:
        if x["job"] not in rows_done:
            C.refuse_if_active(busy)
            st = statements(x, orphans)
            ledger.add(event="intent", ids=[x["job"]])
            changed = cf.write([s for s, _ in st])
            if any(want >= 0 and got != want for got, (_, want) in zip(changed, st)):
                raise C.Stop(f"{x['job']}: the changed-row counts are not the expected ones")
            if cf.select("SELECT id FROM jobs WHERE id = ?1 UNION ALL SELECT id FROM applications WHERE job_id = ?1", [x["job"]]):
                raise C.Stop(f"{x['job']}: rows are still there after the delete")
            ledger.add(event="rows_deleted", ids=[x["job"]])
            n_rows += 1
        for k in x["files"]:
            if k in files_done:
                continue
            if not CV_KEY.match(k):
                raise C.Stop("a listed file has an unexpected name")
            if cf.list(BUCKET, k):
                cf.delete(BUCKET, k)
                if cf.list(BUCKET, k):
                    raise C.Stop("a file is still there after the delete")
            ledger.add(event="file_deleted", ids=[k])
            n_files += 1
        print(f"{x['job']}: done", flush=True)
    return n_rows, n_files


def show(plan: dict, orphans: bool) -> None:
    j, a, f = totals(plan)
    print(f"found: {plan['found']['jobs']} jobs, {plan['found']['applications']} applications of the test companies")
    print(f"may be deleted: {j} jobs, {a} applications, {f} CV files (--expect-count {j}/{a}/{f}); "
          f"{plan['files_missing']} CV files are already absent")
    for x in plan["items"]:
        refs = ", ".join(f"{t} {n}" for t, n in {**x["refs"], **{"kept " + t: n for t, n in x["kept_refs"].items()}}.items() if n)
        print(f"  {x['job']}  files {len(x['files'])}; {refs}")
    for group, note in (("with", "deleted with the job"),
                        ("orphan", "deleted too (--include-orphans)" if orphans else "LEFT, would name a deleted job")):
        s = {t: sum(x["refs"][t] for x in plan["items"]) for t in JOB_REFS[group]}
        print(f"{note}: " + (", ".join(f"{t} {n}" for t, n in s.items() if n) or "none"))
    s = {t: sum(x["kept_refs"][t] for x in plan["items"]) for t in (plan["items"][0]["kept_refs"] if plan["items"] else {})}
    print("always kept: " + (", ".join(f"{t} {n}" for t, n in s.items() if n) or "none"))
    for i, why in sorted(plan["held"].items()):
        print(f"HELD {i}: {why}")
    for i, why in sorted(plan["ask"].items()):
        print(f"ASK, do not delete {i}: {why}")


def show_kept(cf: C.Cf) -> None:
    cols = C.live_columns(cf)
    for col, ids in (("employer_id", list(COMPANIES)), ("account_id", [ACCOUNT])):
        for t, cs in sorted(cols.items()):
            if col in cs:
                n = cf.select_in(f"SELECT count(*) AS n FROM {t} WHERE {col} IN ({{in}})", ids)[0]["n"]
                if n:
                    print(f"kept, {col} in {t}: {n}")


def main(argv: list[str] | None = None, cf: C.Cf | None = None, busy: Callable = C.active_runs,
         now: datetime | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", action="store_true", help="delete; without it nothing is changed")
    ap.add_argument("--expect-count", help="JOBS/APPLICATIONS/FILES of the reviewed list (needed with --execute)")
    ap.add_argument("--include-orphans", action="store_true")
    ap.add_argument("--include-application", action="append", default=[], metavar="ID")
    ap.add_argument("--show-kept", action="store_true")
    ap.add_argument("--min-age-hours", type=float, default=2.0)
    ap.add_argument("--state", type=Path, default=C.STATE / "test_data_cleanup")
    a = ap.parse_args(argv)
    t0, allowed = time.monotonic(), set(a.include_application)
    try:
        if not all(APP_ID.match(i) for i in allowed):
            raise C.Stop("--include-application needs a full application id")
        state = C.private_dir(a.state)
        with C.Lock(state / "lock"):
            listing, ledger, plan = state / "list.json", C.Ledger(state / "ledger.jsonl"), None
            if a.execute:
                if not a.expect_count:
                    raise C.Stop("--execute needs --expect-count")
                if not listing.exists():
                    raise C.Stop("no saved list: make a dry run first")
                plan = json.loads(listing.read_text())
                if plan["digest"] != C.digest(x["job"] + x["fingerprint"] for x in plan["items"]):
                    raise C.Stop("the saved list does not match its own checksum")
                if a.expect_count != "%d/%d/%d" % totals(plan):
                    raise C.Stop("the saved list holds %d/%d/%d" % totals(plan))
                if len(plan["items"]) > MAX_JOBS:
                    raise C.Stop(f"more than {MAX_JOBS} jobs")
                if sorted(allowed) != plan["include_applications"]:
                    raise C.Stop("--include-application differs from the dry run")
                if ({x["job"] for x in plan["items"]} <= ledger.ids("rows_deleted")
                        and {k for x in plan["items"] for k in x["files"]} <= ledger.ids("file_deleted")):
                    print("nothing to do: everything on the list is already deleted")
                    return 0
                C.refuse_if_active(busy)
            elif listing.exists():
                old = json.loads(listing.read_text())
                begun = ledger.ids("intent") & {x["job"] for x in old["items"]}
                open_jobs = begun - ledger.ids("rows_deleted")
                open_files = {k for x in old["items"] if x["job"] in begun for k in x["files"]} - ledger.ids("file_deleted")
                if open_jobs or open_files:
                    raise C.Stop("an unfinished delete run exists: finish it with --execute before a new dry run")
            cf = cf or C.Cf(live=a.execute)
            gone = {i for x in plan["items"] if x["job"] in ledger.ids("intent") for i in x["applications"]} if plan else set()
            live = build(cf, allowed - gone, a.min_age_hours, now or datetime.now(timezone.utc))
            if a.execute:
                r, f = execute(cf, plan, live, ledger, a.include_orphans, busy, state)
                print(f"deleted {r} jobs with their rows and {f} CV files")
            else:
                if len(live["items"]) > MAX_JOBS:
                    raise C.Stop(f"more than {MAX_JOBS} jobs")
                show(live, a.include_orphans)
                exp = save_export(cf, state, live, {x["job"] for x in live["items"]})
                C.save_json(listing, {k: v for k, v in live.items() if k != "_export"})
                if a.show_kept:
                    show_kept(cf)
                try:
                    print("backup or release running now: " + (", ".join(busy()) or "no"))
                except C.Stop as e:
                    print(f"warning: {e}; --execute would refuse")
                print(f"DRY RUN, nothing deleted. List: {listing}  Undo export: {exp}")
            print(f"{cf.calls} API calls, {time.monotonic() - t0:.0f} s")
            return 0
    except C.Stop as e:
        print(f"STOPPED: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
