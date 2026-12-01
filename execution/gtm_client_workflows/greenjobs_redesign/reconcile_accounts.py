"""Accounts reconciliation (CUTOVER release gate): Strategies export vs D1 (+ the CV store), per account holder.

description: Operator ruling 2026-11-21: nobody loses access to their account. For every candidate and employer
  account holder in the Strategies export of one site (the same parser as accounts_import.py, REAL header names),
  checks D1: account present, email (or a verified staff recovery), saved jobs count, alerts count (only alerts with
  recorded consent are expected; the rest are reported as withheld), CV present with the same sha256 (D1 row AND the
  store, via the staff CV manifest), every profile field (field-level counts + a per-account hash, migration 0007),
  and for employers the employer_accounts mapping, the entitlements and every other Recruiters column. Per account: imported |
  needs-staff-recovery (reason) | deleted-by-holder | missing (reason). Totals. Exit 1 unless missing == 0, where a
  needs-staff-recovery account counts as missing unless a recovery ticket exists for it (account_recoveries) or EVERY
  one of its recovery reasons was accepted with --accept-recovery-reason (listed per reason, with ids, in --out).
inputs: --site ie|uk; --registration-csv / --profiles-csv / --alerts-csv / --saved-jobs-csv / --recruiters-csv
  (repeat; the same files the import used), --cv-dir DIR, --d1-sqlite FILE or --d1-dump FILE (wrangler d1 export
  --output), --cv-manifest FILE (JSON from GET /api/admin/accounts/cv-manifest, pages merged: {"cvs":[...]}),
  --out FILE (JSON report: ids, statuses and masked emails only), --accept-recovery-reason REASON (repeat; one of
  cv_not_in_export | cv_ambiguous_match | email_absent | email_invalid; the operator's recorded exception)
outputs: stdout table of totals (+ first 20 problems); --out JSON. No network.
exit codes: 0 gate passes (missing == 0), 1 gate fails, 2 usage error
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import accounts_import as ai  # noqa: E402
import strategies_import as si  # noqa: E402

EXIT_PASS, EXIT_FAIL, EXIT_USAGE = 0, 1, 2
# needs-staff-recovery reasons this script emits; --accept-recovery-reason may name only these (audit 2026-12-01 H2)
RECOVERY_REASONS = ("cv_not_in_export", "cv_ambiguous_match", "email_absent", "email_invalid")


def mask(e: str | None) -> str | None:
    return si.mask_email(e) if e else None


def open_d1(args: argparse.Namespace) -> sqlite3.Connection:
    if args.d1_sqlite:
        p = Path(args.d1_sqlite)
        if not p.is_file():
            raise si.UsageError("--d1-sqlite not found")
        si.check_member_input(p, "--d1-sqlite (member data)")
        c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    elif args.d1_dump:
        p = Path(args.d1_dump)
        if not p.is_file():
            raise si.UsageError("--d1-dump not found")
        si.check_member_input(p, "--d1-dump (member data)")
        c = sqlite3.connect(":memory:")
        c.executescript(p.read_text(encoding="utf-8"))
    else:
        raise si.UsageError("give --d1-sqlite or --d1-dump")
    c.row_factory = sqlite3.Row
    need = {
        "accounts",
        "account_sources",
        "account_saved_jobs",
        "account_cvs",
        "account_recoveries",
        "account_profile_fields",
        "employer_entitlements",
        "employer_entitlement_ledger",
        "employer_source_fields",
        "alert_subscriptions",
        "employer_accounts",
        "employers",
    }
    have = {
        r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    if need - have:
        raise si.UsageError(
            f"D1 view lacks table(s) {', '.join(sorted(need - have))} (migrations 0006 / 0007 not applied?)"
        )
    return c


def load_manifest(path: str | None) -> dict[str, dict] | None:
    if not path:
        return None
    si.check_member_input(path, "--cv-manifest (member data)")
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise si.UsageError(f"--cv-manifest unreadable: {type(e).__name__}") from e
    return {
        c["key"]: c for c in doc.get("cvs", []) if isinstance(c, dict) and c.get("key")
    }


def check_profile(db: sqlite3.Connection, aid: str, site: str, want: dict[str, str]) -> dict:
    """Field-level comparison of one holder's export profile with D1. A field the holder changed after signing in
    (origin 'account') is their choice, never missing; it is left out of both sides of the hash."""
    have = {
        r["field"]: (r["value"], r["origin"])
        for r in db.execute(
            "SELECT field, value, origin FROM account_profile_fields WHERE account_id = ? AND site = ?",
            (aid, site),
        )
    }
    out = {"expected": len(want), "found": 0, "edited_by_holder": 0, "missing": 0, "mismatched": 0}
    keep = {}
    for k, v in want.items():
        h = have.get(k)
        if h is None:
            out["missing"] += 1
        elif h[1] == "account":
            out["edited_by_holder"] += 1
            continue
        elif h[0] != v:
            out["mismatched"] += 1
        else:
            out["found"] += 1
        keep[k] = v
    out["source_hash"] = ai.profile_hash(keep)
    out["d1_hash"] = ai.profile_hash({k: have[k][0] for k in keep if k in have})
    out["hash_match"] = out["source_hash"] == out["d1_hash"]
    return out


ENT_COLS = list(ai.ENTITLEMENT_COLUMNS)


def check_entitlements(db: sqlite3.Connection, emp: str, want: dict, raw: dict[str, str]) -> dict:
    """Employer entitlements (typed) + every other Recruiters column (raw). Staff-adjusted or already spent balances
    are reported, not compared (the ledger explains them)."""
    out: dict = {"problems": [], "source_fields": {"expected": len(raw), "found": 0}}
    row = db.execute("SELECT * FROM employer_entitlements WHERE employer_id = ?", (emp,)).fetchone()
    if row is None:
        out["problems"].append("entitlements_absent")
    else:
        spent = db.execute(
            "SELECT COUNT(*) FROM employer_entitlement_ledger WHERE employer_id = ?", (emp,)
        ).fetchone()[0]
        out["source"], out["ledger_rows"] = row["source"], spent
        if row["source"] == "import" and not spent:
            bad = [c for c in ENT_COLS if row[c] != want.get(c)]
            out["mismatched"] = bad
            if bad:
                out["problems"].append(f"entitlements_mismatch {','.join(bad)}")
    have = {
        r["field"]: r["value"]
        for r in db.execute("SELECT field, value FROM employer_source_fields WHERE employer_id = ?", (emp,))
    }
    out["source_fields"]["found"] = sum(1 for k, v in raw.items() if have.get(k) == v)
    if out["source_fields"]["found"] != len(raw):
        out["problems"].append(f"employer_source_fields {out['source_fields']['found']}/{len(raw)}")
    return out


def reconcile(args: argparse.Namespace) -> dict:
    for k in (
        "registration_csv",
        "profiles_csv",
        "alerts_csv",
        "saved_jobs_csv",
        "recruiters_csv",
    ):
        setattr(args, k, [si.check_input(p) for p in getattr(args, k)])
    if not args.registration_csv and not args.recruiters_csv:
        raise si.UsageError("give --registration-csv and/or --recruiters-csv")
    accepted = set(getattr(args, "accept_recovery_reason", None) or [])
    unknown = sorted(accepted - set(RECOVERY_REASONS))
    if unknown:
        raise si.UsageError(
            f"--accept-recovery-reason {', '.join(unknown)}: not a recovery reason (one of {', '.join(RECOVERY_REASONS)})"
        )
    mapping = si.load_mapping(Path(args.mapping))
    args.done_sha256 = None
    src = ai.build(args, mapping)
    db = open_d1(args)
    manifest = load_manifest(args.cv_manifest)
    site = args.site
    cvs_by_sid = {c["sid"]: c for c in src["cvs"]}
    amb_sids = {a["candidate_id"] for a in src.get("cv_ambiguous", [])}
    saved_by_sid: dict[str, set[str]] = {}
    for r in src["saved"]:
        saved_by_sid.setdefault(r["sid"], set()).add(r["job_id"])
    alerts_by_sid: dict[str, set[str]] = {}
    for r in src["alerts"]:
        alerts_by_sid.setdefault(r["sid"], set()).add(r["query_hash"])
    rows = []
    for s in src["sources"]:
        a_src = s["account"]
        kind, sid = s["kind"], s["sid"]
        rec = {
            "site": site,
            "kind": kind,
            "source_id": sid,
            "account_id": None,
            "email": mask(a_src.get("email")),
            "status": "imported",
            "reasons": [],
        }
        miss = rec["reasons"].append
        srow = db.execute(
            "SELECT account_id, employer_id FROM account_sources WHERE site = ? AND kind = ? AND source_id = ?",
            (site, kind, sid),
        ).fetchone()
        acct = (
            db.execute(
                "SELECT * FROM accounts WHERE id = ?", (srow["account_id"],)
            ).fetchone()
            if srow
            else None
        )
        if not srow or not acct:
            rec["status"] = "missing"
            miss("account_absent")
            rows.append(rec)
            continue
        aid = acct["id"]
        rec["account_id"] = aid
        if acct["status"] == "deleted":
            rec["status"] = "deleted-by-holder"
            rows.append(rec)
            continue
        recov = db.execute(
            "SELECT kind, status, ticket FROM account_recoveries WHERE account_id = ? AND status IN ('pending','verified')",
            (aid,),
        ).fetchall()
        verified_email = any(
            r["kind"] == "email" and r["status"] == "verified" for r in recov
        )
        tickets = [r["ticket"] for r in recov]
        recovery: list[str] = []
        # email
        if a_src.get("email"):
            if acct["email_norm"] != a_src["email"] and not verified_email:
                miss("email_mismatch")
        elif acct["status"] == "needs_recovery" or not acct["email_norm"]:
            recovery.append(a_src.get("reason") or "email_absent")
        signed_in = bool(acct["last_sign_in_at"])
        # saved jobs + alerts (a holder who has signed in may have removed some: fewer is their choice then)
        if kind == "candidate":
            want = saved_by_sid.get(sid, set())
            have = {
                r[0]
                for r in db.execute(
                    "SELECT job_id FROM account_saved_jobs WHERE account_id = ?", (aid,)
                )
            }
            rec["saved_jobs"] = {"expected": len(want), "found": len(want & have)}
            if len(want - have) and not signed_in:
                miss(f"saved_jobs {len(want & have)}/{len(want)}")
            want_a = alerts_by_sid.get(sid, set())
            have_a = {
                r[0]
                for r in db.execute(
                    "SELECT query_hash FROM alert_subscriptions WHERE site = ? AND email_norm IS ?",
                    (site, acct["email_norm"]),
                )
            }
            rec["alerts"] = {"expected": len(want_a), "found": len(want_a & have_a)}
            if len(want_a - have_a) and not signed_in:
                miss(f"alerts {len(want_a & have_a)}/{len(want_a)}")
            # CV
            if s.get("cv_filename"):
                c = cvs_by_sid.get(sid)
                if c is None:
                    recovery.append("cv_ambiguous_match" if sid in amb_sids else "cv_not_in_export")
                    rec["cv"] = {"expected": True, "source_file": False}
                else:
                    row = db.execute(
                        "SELECT store_key FROM account_cvs WHERE account_id = ? AND sha256 = ? AND status <> 'deleted'",
                        (aid, c["sha256"]),
                    ).fetchone()
                    deleted_by_holder = (
                        signed_in
                        and db.execute(
                            "SELECT 1 FROM account_cvs WHERE account_id = ? AND sha256 = ? AND status = 'deleted'",
                            (aid, c["sha256"]),
                        ).fetchone()
                    )
                    stored = None
                    if row and manifest is not None:
                        m = manifest.get(row["store_key"])
                        stored = bool(
                            m
                            and m.get("present")
                            and m.get("stored_sha256") == c["sha256"]
                        )
                    rec["cv"] = {
                        "expected": True,
                        "source_file": True,
                        "d1": bool(row),
                        "store_sha256_match": stored,
                    }
                    if deleted_by_holder and not row:
                        pass  # the holder deleted their CV after signing in
                    elif not row:
                        miss("cv_absent_in_d1")
                    elif manifest is None:
                        miss("cv_store_unverified (no --cv-manifest)")
                    elif not stored:
                        miss("cv_store_missing_or_sha256_mismatch")
            # every profile field of the export (migration 0007), field by field + a per-account hash
            pf = check_profile(db, aid, site, s.get("profile") or {})
            rec["profile_fields"] = pf
            if pf["missing"] or pf["mismatched"] or not pf["hash_match"]:
                miss(f"profile_fields missing={pf['missing']} mismatched={pf['mismatched']} of {pf['expected']}")
        else:
            emp = s["employer_id"]
            if s.get("entitlements") is not None:
                ent = check_entitlements(db, emp, s["entitlements"], s.get("source_fields") or {})
                rec["entitlements"] = ent
                for r_ in ent["problems"]:
                    miss(r_)
            if not db.execute(
                "SELECT 1 FROM employers WHERE id = ?", (emp,)
            ).fetchone():
                miss("employer_absent")
            elif (
                acct["email_norm"]
                and not db.execute(
                    "SELECT 1 FROM employer_accounts WHERE email_norm = ? AND employer_id = ? AND status = 'active'",
                    (acct["email_norm"], emp),
                ).fetchone()
            ):
                miss("employer_mapping_absent")
        if rec["reasons"]:
            rec["status"] = "missing"
        elif recovery:
            rec["status"] = "needs-staff-recovery"
            rec["recovery"] = recovery
            rec["ticket"] = bool(tickets)
            # explained only when the recovery is the holder's ONLY problem and every reason of it is accepted
            rec["accepted"] = not tickets and bool(accepted) and set(recovery) <= accepted
        rows.append(rec)
    totals = {"source_accounts": len(rows)}
    for r in rows:
        totals[r["status"]] = totals.get(r["status"], 0) + 1
    no_ticket = sum(
        1 for r in rows if r["status"] == "needs-staff-recovery" and not r.get("ticket")
    )
    totals["needs-staff-recovery_without_ticket"] = no_ticket
    accepted_recovery: dict[str, dict] = {}
    for r in rows:
        if r.get("accepted"):
            for reason in r["recovery"]:
                a = accepted_recovery.setdefault(reason, {"count": 0, "ids": []})
                a["count"] += 1
                a["ids"].append(f"{r['site']}:{r['kind']}:{r['source_id']}")
    n_accepted = sum(1 for r in rows if r.get("accepted"))
    totals["needs-staff-recovery_accepted"] = n_accepted
    for k in ("expected", "found", "edited_by_holder", "missing", "mismatched"):
        totals[f"profile_fields_{k}"] = sum(r.get("profile_fields", {}).get(k, 0) for r in rows)
    totals["profile_hash_mismatch"] = sum(
        1 for r in rows if "profile_fields" in r and not r["profile_fields"]["hash_match"]
    )
    totals["missing_for_gate"] = totals.get("missing", 0) + no_ticket - n_accepted
    # Panel B L2.2: legacy recruiters flagged Pending on Strategies that were imported WITH posting rights
    totals["legacy_pending_recruiters_granted"] = src["stats"].get("employers_legacy_pending_granted", 0)
    # Panel D L1.5: CVs refused because the (site, CandidatePK) match was ambiguous (listed in cv_ambiguous)
    totals["cv_ambiguous"] = src["stats"].get("cv_ambiguous", 0)
    # 24 Nov: alerts without recorded consent held unmailed until the client sets the policy
    totals["alerts_held_no_consent"] = src["stats"].get("alerts_held_no_consent", 0)
    return {
        "tool": "reconcile_accounts",
        "site": site,
        "totals": totals,
        "gate": "pass" if totals["missing_for_gate"] == 0 else "fail",
        "accepted_recovery_reasons": sorted(accepted),
        "accepted_recovery": accepted_recovery,
        "accounts": rows,
        "source_rejects": len(src["ctx"].rejects),
        "cv_ambiguous": src.get("cv_ambiguous", []),
        "must_request_from_strategies": ai.MUST_REQUEST,
    }


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="GreenJobs accounts reconciliation gate")
    ap.add_argument("--site", required=True, choices=["ie", "uk"])
    for name in (
        "registration-csv",
        "profiles-csv",
        "alerts-csv",
        "saved-jobs-csv",
        "recruiters-csv",
    ):
        ap.add_argument(f"--{name}", action="append", default=[])
    ap.add_argument("--cv-dir")
    ap.add_argument("--cv-index")
    ap.add_argument("--alert-policy", choices=ai.ALERT_POLICIES, default=ai.ALERT_POLICY_DEFAULT)
    ap.add_argument("--as-of")
    ap.add_argument("--d1-sqlite")
    ap.add_argument("--d1-dump")
    ap.add_argument("--cv-manifest")
    ap.add_argument("--out")
    ap.add_argument(
        "--accept-recovery-reason",
        action="append",
        default=[],
        metavar="REASON",
        help="needs-staff-recovery holders whose ONLY problem is this reason count as explained (repeat; "
        f"one of {', '.join(RECOVERY_REASONS)}); every other reason still needs a ticket",
    )
    ap.add_argument("--mapping", default=str(si.DEFAULT_MAPPING))
    return ap


def say(*parts, **kw) -> None:
    """DPA 8.4: every printed line passes the one masking helper (emails -> a***@d***.ie)."""
    print(*(si.dpa_guard.scrub(str(p)) for p in parts), **kw)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        rep = reconcile(args)
    except si.UsageError as e:
        say(f"error: {e}", file=sys.stderr)
        return EXIT_USAGE
    t = rep["totals"]
    say(
        f"accounts reconciliation {rep['site']}: "
        + ", ".join(f"{k}={v}" for k, v in t.items())
    )
    if rep["source_rejects"]:
        say(
            f"  source rows with no readable account id: {rep['source_rejects']} (fix the export: these holders are unaccounted for)"
        )
    for r in [
        r for r in rep["accounts"] if r["status"] in ("missing", "needs-staff-recovery")
    ][:20]:
        say(
            f"  {r['status']:22} {r['kind']:9} {r['site']}:{r['source_id']:<10} {r['account_id'] or '-':30} "
            f"{', '.join(r['reasons'] or r.get('recovery') or [])}{'' if r['status'] == 'missing' else (' [ticket]' if r.get('ticket') else (' [accepted]' if r.get('accepted') else ' [NO TICKET]'))}"
        )
    if rep["source_rejects"]:
        rep["gate"] = "fail"
    if args.out:
        si.atomic_write(si.check_output(args.out, True, []), si.dpa_guard.scrub(json.dumps(rep, indent=2)) + "\n")
    say(f"GATE {rep['gate'].upper()}")
    return EXIT_PASS if rep["gate"] == "pass" else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
