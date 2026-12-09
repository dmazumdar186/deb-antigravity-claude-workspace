"""GreenJobs access invariants: prove over EVERY production account that every customer can still reach their own data.

Directive: directives/gtm_client_workflows/greenjobs_access_invariants.md

Deterministic, read-only, zero LLM, zero spend. Release gate + daily job. Exit 0 = every invariant holds, 1 = at least
one fails, 2 = the check itself could not run (never a silent pass).

Why it exists: 9 Dec 2026 the biggest employer could not sign in on greenjobs.co.uk because its login was mapped only
to the expired .ie employer; staging has 3 accounts, production ~171k, so no sample test could see it.

Access model mirrored from the Worker (platform_worker/src):
  * sign-in session needs accounts.status = 'active' AND email_norm NOT NULL            (accounts/core.js)
  * employer scope on a site = employer_accounts row for the login email, status 'active', not expired, mapped to an
    employers row OF THAT SITE                                                          (sql_0003.js EMPLOYER_SCOPE)
  * candidate profile = account_sources(site, 'candidate', source_id) -> account_id    (accounts/entitlements.js)
  * CV = account_cvs row status 'current' -> R2 object store_key                        (accounts/routes.js currentCv)

Output: counts and internal ids only (acct:..., {site}:strat:N, account#vN). No emails, names, CV text: no query below
selects a personal column.  Read-only: only SELECT statements and R2 list calls are issued (asserted in Db.rows).

Usage:
  python3 access_invariants.py --target production --report ../../../deliverables/.../evidence_access_invariants_2026-12-09.md
  python3 access_invariants.py --sqlite fixture.db --no-r2          # offline (tests)
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

SITES = ("ie", "uk")
ID_CAP = (
    100  # ids listed per failing invariant in the report; the count is always complete
)

# ---------------------------------------------------------------- SQL (SELECT only; ?1 = site, ?2 = now ISO)
SCOPE_ON_SITE = (
    "EXISTS (SELECT 1 FROM employer_accounts ea JOIN employers e ON e.id = ea.employer_id "
    "WHERE ea.email_norm = a.email_norm AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2) "
    "AND e.site = ?1)"
)
LOGIN_OK = "a.status = 'active' AND a.email_norm IS NOT NULL"
# Every (login email -> employer) link the data holds: the allow-list plus the import's own source rows.
LINKS = (
    "links AS (SELECT ea.email_norm AS email_norm, ea.employer_id AS employer_id FROM employer_accounts ea "
    "UNION SELECT a.email_norm, s.employer_id FROM account_sources s JOIN accounts a ON a.id = s.account_id "
    "WHERE s.kind = 'employer' AND s.employer_id IS NOT NULL AND a.email_norm IS NOT NULL)"
)

# I1 population: active logins that own a profile on the site, or whose company has a jobs-bearing employer there.
I1_POP = f"""WITH {LINKS}
SELECT a.id AS id FROM accounts a WHERE {LOGIN_OK}
  AND EXISTS (SELECT 1 FROM account_sources s WHERE s.account_id = a.id AND s.site = ?1)
UNION
SELECT a.id FROM accounts a WHERE {LOGIN_OK} AND ?2 IS NOT NULL
  AND EXISTS (SELECT 1 FROM links l JOIN employers o ON o.id = l.employer_id
              JOIN employers h ON h.site = ?1 AND h.name_norm = o.name_norm AND o.site <> ?1
              WHERE l.email_norm = a.email_norm AND EXISTS (SELECT 1 FROM jobs j WHERE j.employer_id = h.id))"""
I1_FAIL = f"""WITH {LINKS}
SELECT a.id AS id, 'employer_profile_no_scope_on_site' AS why FROM accounts a WHERE {LOGIN_OK}
  AND EXISTS (SELECT 1 FROM account_sources s WHERE s.account_id = a.id AND s.site = ?1 AND s.kind = 'employer')
  AND NOT {SCOPE_ON_SITE}
UNION ALL
SELECT a.id, 'company_has_jobs_here_login_has_no_scope_here' FROM accounts a WHERE {LOGIN_OK}
  AND EXISTS (SELECT 1 FROM links l JOIN employers o ON o.id = l.employer_id
              JOIN employers h ON h.site = ?1 AND h.name_norm = o.name_norm AND o.site <> ?1
              WHERE l.email_norm = a.email_norm AND EXISTS (SELECT 1 FROM jobs j WHERE j.employer_id = h.id))
  AND NOT {SCOPE_ON_SITE}
UNION ALL
SELECT s.account_id, 'profile_owner_account_missing' FROM account_sources s WHERE s.site = ?1
  AND NOT EXISTS (SELECT 1 FROM accounts a WHERE a.id = s.account_id) AND ?2 IS NOT NULL
ORDER BY 1, 2"""

# I2: employers with jobs (any status) must have an active, unexpired, signed-in-able login.
I2_POP = "SELECT e.id AS id FROM employers e WHERE e.site = ?1 AND ?2 IS NOT NULL AND EXISTS (SELECT 1 FROM jobs j WHERE j.employer_id = e.id) ORDER BY 1"
I2_FAIL = """SELECT e.id AS id, 'no_login_can_reach_employer' AS why FROM employers e WHERE e.site = ?1 AND EXISTS (SELECT 1 FROM jobs j WHERE j.employer_id = e.id)
  AND NOT EXISTS (SELECT 1 FROM employer_accounts ea JOIN accounts a ON a.email_norm = ea.email_norm
                  WHERE ea.employer_id = e.id AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2)
                  AND a.status = 'active')
ORDER BY 1"""

# I3: candidate profile <-> exactly one owning login.
I3_POP = "SELECT s.source_id AS id FROM account_sources s WHERE s.site = ?1 AND s.kind = 'candidate' AND ?2 IS NOT NULL ORDER BY 1"
I3_FAIL = """SELECT s.source_id AS id, 'owner_account_missing' AS why FROM account_sources s WHERE s.site = ?1 AND s.kind = 'candidate'
  AND NOT EXISTS (SELECT 1 FROM accounts a WHERE a.id = s.account_id) AND ?2 IS NOT NULL
UNION ALL
SELECT s.source_id, 'owner_login_holds_several_profiles_on_site' FROM account_sources s WHERE s.site = ?1 AND s.kind = 'candidate'
  AND (SELECT COUNT(*) FROM account_sources t WHERE t.account_id = s.account_id AND t.site = s.site AND t.kind = 'candidate') > 1 AND ?2 IS NOT NULL
UNION ALL
SELECT s.source_id, 'owner_login_cannot_sign_in' FROM account_sources s JOIN accounts a ON a.id = s.account_id
  WHERE s.site = ?1 AND s.kind = 'candidate' AND NOT (a.status = 'active' AND a.email_norm IS NOT NULL)
  AND NOT (a.status = 'needs_recovery' AND a.recovery_reason IS NOT NULL) AND ?2 IS NOT NULL
ORDER BY 1, 2"""

# I5: no login stranded on dead scope while a live counterpart exists.
DEAD_ONLY = (
    "EXISTS (SELECT 1 FROM employer_accounts d WHERE d.email_norm = a.email_norm) "
    "AND NOT EXISTS (SELECT 1 FROM employer_accounts ea WHERE ea.email_norm = a.email_norm AND ea.status = 'active' "
    "AND (ea.expires_at IS NULL OR ea.expires_at > ?2))"
)
LIVE_PEER = (
    "EXISTS (SELECT 1 FROM employer_accounts d JOIN employers o ON o.id = d.employer_id "
    "JOIN employers h ON h.name_norm = o.name_norm AND h.id <> o.id "
    "WHERE d.email_norm = a.email_norm AND o.site = ?1 AND (EXISTS (SELECT 1 FROM jobs j WHERE j.employer_id = h.id AND j.status = 'live') "
    "OR EXISTS (SELECT 1 FROM employer_accounts x WHERE x.employer_id = h.id AND x.status = 'active' AND (x.expires_at IS NULL OR x.expires_at > ?2))))"
)
I5_POP = f"""SELECT a.id AS id FROM accounts a WHERE {LOGIN_OK} AND {DEAD_ONLY}
  AND EXISTS (SELECT 1 FROM employer_accounts d JOIN employers o ON o.id = d.employer_id WHERE d.email_norm = a.email_norm AND o.site = ?1) ORDER BY 1"""
I5_FAIL = f"""SELECT a.id AS id, 'only_scope_dead_while_live_counterpart_exists' AS why FROM accounts a WHERE {LOGIN_OK} AND {DEAD_ONLY} AND {LIVE_PEER} ORDER BY 1"""

# X1: an active allow-list row whose email cannot sign in (no active account) grants nothing.
X1_POP = "SELECT ea.email_norm || '|' || ea.employer_id AS id FROM employer_accounts ea JOIN employers e ON e.id = ea.employer_id WHERE e.site = ?1 AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2)"
X1_FAIL = """SELECT e.id AS id, 'active_scope_row_without_active_account' AS why FROM employer_accounts ea JOIN employers e ON e.id = ea.employer_id
  WHERE e.site = ?1 AND ea.status = 'active' AND (ea.expires_at IS NULL OR ea.expires_at > ?2)
  AND NOT EXISTS (SELECT 1 FROM accounts a WHERE a.email_norm = ea.email_norm AND a.status = 'active') ORDER BY 1"""

# X2: every imported employer profile (account_sources) keeps its allow-list row (admin.js 9 Dec carry-over), and no
# allow-list / source row points at an employer that does not exist.
X2_POP = "SELECT s.account_id || '|' || s.source_id AS id FROM account_sources s WHERE s.site = ?1 AND s.kind = 'employer' AND ?2 IS NOT NULL"
X2_FAIL = """SELECT s.account_id || '#' || s.source_id AS id, 'employer_source_without_allowlist_row' AS why FROM account_sources s JOIN accounts a ON a.id = s.account_id
  WHERE s.site = ?1 AND s.kind = 'employer' AND a.email_norm IS NOT NULL AND ?2 IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM employer_accounts ea WHERE ea.email_norm = a.email_norm AND ea.employer_id = s.employer_id)
UNION ALL
SELECT s.account_id || '#' || s.source_id, 'employer_source_points_at_missing_employer' FROM account_sources s
  WHERE s.site = ?1 AND s.kind = 'employer' AND ?2 IS NOT NULL AND (s.employer_id IS NULL OR NOT EXISTS (SELECT 1 FROM employers e WHERE e.id = s.employer_id))
UNION ALL
SELECT ea.employer_id, 'allowlist_row_points_at_missing_employer' FROM employer_accounts ea
  WHERE ea.employer_id LIKE ?1 || ':%' AND ?2 IS NOT NULL AND NOT EXISTS (SELECT 1 FROM employers e WHERE e.id = ea.employer_id)
ORDER BY 1, 2"""

# X3: a job whose employer is on the other board is invisible to the employer scope filter (employers.site = site).
X3_POP = "SELECT j.id AS id FROM jobs j WHERE j.site = ?1 AND j.employer_id IS NOT NULL AND ?2 IS NOT NULL"
X3_FAIL = """SELECT j.id AS id, 'job_employer_on_other_site' AS why FROM jobs j JOIN employers e ON e.id = j.employer_id
  WHERE j.site = ?1 AND e.site <> j.site AND ?2 IS NOT NULL ORDER BY 1"""

CV_SQL = """SELECT c.account_id AS account_id, c.version AS version, c.store_key AS store_key, c.bytes AS bytes, c.status AS status,
  (SELECT group_concat(DISTINCT s.site) FROM account_sources s WHERE s.account_id = c.account_id AND s.kind = 'candidate') AS sites,
  EXISTS (SELECT 1 FROM accounts a WHERE a.id = c.account_id) AS owner_ok
FROM account_cvs c WHERE c.status <> 'deleted' ORDER BY c.account_id, c.version"""

# (key, title, reason it is needed, pop_sql, fail_sql)
SQL_INVARIANTS = [
    (
        "I1",
        "Every login owning a profile resolves to >=1 scope on each site where that profile exists (CHM class)",
        "Worker EMPLOYER_SCOPE filters employers.site = session site; a login scoped only to the other board shows a candidate page.",
        I1_POP,
        I1_FAIL,
    ),
    (
        "I2",
        "Every employer with jobs (live or past) has >=1 login that can reach it",
        "Employer console lists only employers in the login's active, unexpired scope.",
        I2_POP,
        I2_FAIL,
    ),
    (
        "I3",
        "Every candidate profile has exactly one owning login that exists and can sign in",
        "account_sources PK gives one owner per profile; many:1 or a missing/dead owner means a customer sees the wrong data or none.",
        I3_POP,
        I3_FAIL,
    ),
    (
        "I5",
        "No login is left on a dead (expired/disabled) employer as its only scope while a live counterpart exists",
        "The 9 Dec failure mode: expired .ie scope, live company on .co.uk.",
        I5_POP,
        I5_FAIL,
    ),
    (
        "X1",
        "Every active allow-list row belongs to an email that has an active account",
        "Sessions require an active accounts row (accounts/core.js); an allow-list row alone cannot sign in.",
        X1_POP,
        X1_FAIL,
    ),
    (
        "X2",
        "Every imported employer profile keeps its allow-list row and points at an existing employer",
        "admin.js carries links forward on re-keying; a dropped row silently removes scope.",
        X2_POP,
        X2_FAIL,
    ),
    (
        "X3",
        "Every job belongs to an employer on the same site",
        "EMPLOYER_SCOPE joins employers.site = session site, so a cross-site job is unreachable by its owner.",
        X3_POP,
        X3_FAIL,
    ),
]


# ---------------------------------------------------------------- database access (SELECT only)
class Db:
    """Thin read-only wrapper: a SQLite connection (tests) or Cloudflare D1 REST (production)."""

    def __init__(self, sqlite_path: str | None = None, cf=None) -> None:
        self.cf = cf
        self.con = (
            sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
            if sqlite_path
            else None
        )
        if self.con:
            self.con.row_factory = sqlite3.Row

    @staticmethod
    def _bind(sql: str, params: dict) -> list:
        n = max([int(m) for m in re.findall(r"\?(\d+)", sql)] or [0])
        return [params[i] for i in range(1, n + 1)]

    def rows(
        self, sql: str, params: dict | None = None, page: int = 20000
    ) -> list[dict]:
        if not re.match(r"\s*(WITH|SELECT)\b", sql, re.I) or re.search(
            r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|PRAGMA)\b", sql, re.I
        ):
            raise SystemExit("refusing non-SELECT statement")
        bound = self._bind(sql, params or {})
        if self.con:
            return [dict(r) for r in self.con.execute(sql, bound)]
        out, off = [], 0
        while True:  # keyset-free paging: every query carries a total ORDER BY
            got = self.cf.d1(f"SELECT * FROM ({sql}) LIMIT {page} OFFSET {off}", bound)[
                0
            ]
            out += got
            if len(got) < page:
                return out
            off += page


def run_sql_invariant(db: Db, key, title, why, pop_sql, fail_sql, site, now) -> dict:
    p = {1: site, 2: now}
    total = db.rows(
        f"SELECT COUNT(*) AS n FROM (SELECT DISTINCT id FROM ({pop_sql}))", p
    )[0]["n"]
    fails = db.rows(fail_sql, p)
    ids = sorted({str(r["id"]) for r in fails})
    reasons: dict[str, int] = {}
    for r in fails:
        reasons[r["why"]] = reasons.get(r["why"], 0) + 1
    fail = len(ids)
    total = max(total, fail)  # a failing id is by definition inside the population
    return {
        "total": total,
        "pass": total - fail,
        "fail": fail,
        "reasons": reasons,
        "ids": ids[:ID_CAP],
    }


# ---------------------------------------------------------------- I4: CV rows <-> R2 objects
def run_cv_invariant(
    db: Db, r2_index: dict[str, int] | None, confirm_missing=None
) -> dict:
    """r2_index: {store_key: size} from a full R2 listing; None = R2 not checked (offline). confirm_missing(key)->bool
    re-checks an object that the listing did not show (guards against a truncated listing).
    """
    rows = db.rows(CV_SQL)
    by_acct: dict[str, list[dict]] = {}
    for r in rows:
        by_acct.setdefault(r["account_id"], []).append(r)
    res = {s: {"total": 0, "fail_ids": set(), "reasons": {}} for s in (*SITES, "none")}

    def mark(buckets, ident, why):
        for b in buckets:
            res[b]["fail_ids"].add(ident)
            res[b]["reasons"][why] = res[b]["reasons"].get(why, 0) + 1

    for r in rows:
        buckets = [s for s in (r["sites"] or "").split(",") if s in SITES] or ["none"]
        ident = f"{r['account_id']}#v{r['version']}"
        for b in buckets:
            res[b]["total"] += 1
        if not r["owner_ok"]:
            mark(buckets, ident, "owner_account_missing")
        if not str(r["store_key"]).startswith(f"accounts/{r['account_id']}/cv/"):
            mark(buckets, ident, "store_key_not_owned_by_row_account")
        if r2_index is not None:
            if r["store_key"] not in r2_index:
                if not (confirm_missing and confirm_missing(r["store_key"])):
                    mark(buckets, ident, "r2_object_missing")
            elif int(r2_index[r["store_key"]]) != int(r["bytes"]):
                mark(buckets, ident, "r2_size_differs_from_row")
    for (
        aid,
        rs,
    ) in by_acct.items():  # the customer's "current CV" must exist exactly once
        cur = [x for x in rs if x["status"] == "current"]
        if len(cur) != 1:
            buckets = [s for s in (rs[0]["sites"] or "").split(",") if s in SITES] or [
                "none"
            ]
            mark(buckets, aid, "no_current_cv" if not cur else "several_current_cvs")
            for b in buckets:
                res[b]["total"] += 0
    out = {}
    for s, v in res.items():
        total = max(v["total"], len(v["fail_ids"]))
        out[s] = {
            "total": total,
            "pass": total - len(v["fail_ids"]),
            "fail": len(v["fail_ids"]),
            "reasons": v["reasons"],
            "ids": sorted(v["fail_ids"])[:ID_CAP],
        }
    return out


# ---------------------------------------------------------------- orchestration
def check_all(
    db: Db, r2_index: dict[str, int] | None, now: str, confirm_missing=None
) -> dict:
    result: dict = {"now": now, "r2_checked": r2_index is not None, "invariants": {}}
    for key, title, why, pop, fail in SQL_INVARIANTS:
        result["invariants"][key] = {
            "title": title,
            "why": why,
            "sites": {
                s: run_sql_invariant(db, key, title, why, pop, fail, s, now)
                for s in SITES
            },
        }
    result["invariants"]["I4"] = {
        "title": "Every CV row points to an R2 object that exists (size matches) and to exactly one owner; one current CV per account",
        "why": "Worker currentCv reads R2 by store_key; a missing object is a 404 on the customer's own CV.",
        "sites": run_cv_invariant(db, r2_index, confirm_missing),
    }
    result["failed"] = sorted(
        k
        for k, v in result["invariants"].items()
        if any(x["fail"] for x in v["sites"].values())
    )
    return result


def render_md(res: dict, meta: dict) -> str:
    L = [
        f"# GreenJobs access invariants: production evidence {res['now'][:10]}",
        "",
        f"Run (UTC): {res['now']} | target: {meta['target']} | accounts: {meta.get('accounts', 'n/a')} | "
        f"R2 objects listed: {meta.get('r2_listed', 'not checked')} | read-only, 0 writes, 0 LLM calls, spend 0.00",
        "",
        f"Verdict: **{'FAIL' if res['failed'] else 'PASS'}**"
        + (f" ({', '.join(res['failed'])})" if res["failed"] else ""),
        "",
        "Counts and internal ids only; no names, emails or CV text. Ids capped at "
        f"{ID_CAP} per cell (count is complete).",
        "",
        "| Invariant | Site | Total | Pass | Fail |",
        "|---|---|---:|---:|---:|",
    ]
    for k, v in sorted(res["invariants"].items()):
        for s, x in v["sites"].items():
            L.append(f"| {k} | {s} | {x['total']} | {x['pass']} | {x['fail']} |")
    L.append("")
    for k, v in sorted(res["invariants"].items()):
        L += [f"## {k}: {v['title']}", "", f"Reason needed: {v['why']}", ""]
        for s, x in v["sites"].items():
            L.append(
                f"- {s}: total {x['total']}, pass {x['pass']}, fail {x['fail']}"
                + (f"; reasons {json.dumps(x['reasons'])}" if x["reasons"] else "")
            )
            if x["ids"]:
                L.append(
                    f"  - failing ids ({min(len(x['ids']), x['fail'])} of {x['fail']}): "
                    + ", ".join(x["ids"])
                )
        sql = [q for q in SQL_INVARIANTS if q[0] == k]
        L.append("")
        if sql:
            L += [
                "Population SQL (?1 = site, ?2 = now):",
                "```sql",
                sql[0][3].strip(),
                "```",
                "Failure SQL:",
                "```sql",
                sql[0][4].strip(),
                "```",
                "",
            ]
        else:
            L += [
                "Rows SQL:",
                "```sql",
                CV_SQL,
                "```",
                "R2: full paginated listing of prefix `accounts/` in the CV bucket (all objects, per_page 1000, cursor), compared by key and size; "
                "any key absent from the listing is re-checked by an exact-prefix list before it counts as missing. "
                "Listing replaces one HEAD per row: 100% of rows covered in ~100 calls instead of ~90k.",
                "",
            ]
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--target", default="production", choices=["production", "staging"])
    ap.add_argument(
        "--sqlite",
        help="offline: a SQLite file (tests); implies --no-r2 unless --r2-json",
    )
    ap.add_argument(
        "--r2-json",
        help="offline: JSON {store_key: size} used in place of the R2 listing",
    )
    ap.add_argument(
        "--no-r2", action="store_true", help="skip invariant I4's R2 existence half"
    )
    ap.add_argument("--report", help="markdown evidence path")
    ap.add_argument("--json", help="machine-readable result path")
    ap.add_argument("--now", help="ISO time override (tests)")
    a = ap.parse_args(argv)
    now = a.now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    meta: dict = {"target": a.target if not a.sqlite else "sqlite fixture"}
    try:
        cf = None
        r2 = None
        confirm = None
        if a.sqlite:
            db = Db(sqlite_path=a.sqlite)
            if a.r2_json:
                r2 = json.loads(Path(a.r2_json).read_text())
        else:
            here = str(Path(__file__).resolve().parent)
            sys.path.insert(0, here)
            import strategies_cv_link as L  # noqa: E402
            import strategies_export_bot as bot  # noqa: E402

            L.DB_ID, L.CV_BUCKET = L.TARGETS[a.target]
            cf = L.CF(bot.Out())
            db = Db(cf=cf)
            if not a.no_r2:
                r2 = cf.list("accounts/")
                meta["r2_listed"] = len(r2)
                confirm = lambda k: k in cf.list(k)  # noqa: E731  exact-prefix re-check
        meta["accounts"] = db.rows("SELECT COUNT(*) AS n FROM accounts")[0]["n"]
        res = check_all(db, r2, now, confirm)
    except SystemExit:
        raise
    except Exception as e:  # the check could not run: loud, never a pass
        print(
            f"ACCESS INVARIANTS: could not run ({type(e).__name__}: {str(e)[:200]})",
            file=sys.stderr,
        )
        return 2
    md = render_md(res, meta)
    if a.report:
        Path(a.report).parent.mkdir(parents=True, exist_ok=True)
        Path(a.report).write_text(md)
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1))
    for k, v in sorted(res["invariants"].items()):
        print(
            k,
            " ".join(
                f"{s}:{x['pass']}/{x['total']}(fail {x['fail']})"
                for s, x in v["sites"].items()
            ),
        )
    print("RESULT", "FAIL " + ",".join(res["failed"]) if res["failed"] else "PASS")
    return 1 if res["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
