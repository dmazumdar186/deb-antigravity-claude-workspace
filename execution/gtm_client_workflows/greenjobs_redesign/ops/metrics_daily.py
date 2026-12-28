"""GreenJobs daily metrics: one read-only run of metrics.py plus the MASTER_OPEN_ITEMS C7 measures, against the targets.

description: Reads production D1 with SELECT statements only (go_live_monitor.d1_query; or a local SQLite file with
  --d1-sqlite) and the two public /api/stats pages, builds the d1_export.json that ops/metrics.py grades inside a
  temporary directory that is deleted at the end, then writes ONE counts-only JSON: metric id, value, target, status and
  numeric counts. No row, name, email, title or id leaves the process.
  Targets come from ops/metrics_targets.json (each copied from a written source; null = recorded without a target).
  Status: met / missed / undetermined / no_target / not_measured / error. `missed` and `error` fail the run, so does
  `not_measured` on a metric marked required; `undetermined` is a warning, never a pass.
  Availability (M3): the Worker cron checks the board pages every 10 min and stores one `uptime.down` row per page per
  UTC hour with a failure, so a row means 1 to 6 failed checks. Best case (1 per row) under the target = missed; worst
  case (all per row) at or over it = met; between = undetermined. It needs the Worker's daily `ops.heartbeat` rows with no
  gap over 26 h across the window, else not measured; a scheduler gap shorter than that is not visible here.
inputs: [--d1-id ID | --d1-sqlite PATH] [--targets FILE] [--out FILE] [--summary FILE (markdown, appended)] [--now ISO]
  [--timeout S]; env GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID and the first usable of GREENJOBS_CF_TOKEN /
  CLOUDFLARE_API_TOKEN / GREENJOBS_CF_TOKEN_B (D1 HTTP mode)
outputs: --out JSON (default <state>/status/metrics_daily.json), a table on stdout; exit 0 ok, 1 target missed / read
  failed / required metric not measured, 2 usage error. Spends nothing, writes nothing remote, sends nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402
import go_live_monitor as G  # noqa: E402
import metrics as M  # noqa: E402

TARGETS = HERE / "metrics_targets.json"
WRANGLER_TOML = HERE.parent / "platform_worker/wrangler.toml"
STATS = {"ie": "https://www.greenjobs.ie/api/stats?site=ie", "uk": "https://www.greenjobs.co.uk/api/stats?site=uk"}
DAYS = 7
HEARTBEAT_GAP_H = 26  # opscheck.js writes one a day in the 08 UTC hour
PAGE = 2000
MET, MISSED, UNDETERMINED = "met", "missed", "undetermined"
NO_TARGET, NOT_MEASURED, ERROR = "no_target", "not_measured", "error"
OPS = {">=": lambda v, t: v >= t, "<=": lambda v, t: v <= t}
# platform_worker/src/live.js liveWhere(), the rule /api/stats counts by (a test keeps the two identical)
LIVE_WHERE = (
    "status = 'live' AND (closing_at IS NULL OR CASE WHEN length(closing_at) <= 10 OR length(?1) <= 10 "
    "THEN substr(closing_at, 1, 10) >= substr(?1, 1, 10) ELSE closing_at > ?1 END)"
)
# only the columns metrics.py reads; never an applicant column
EXPORT = {
    "jobs": ("id, site, source, employer_id, title, status, posted_at, closing_at, created_at", ""),
    "employers": ("id, name_norm", ""),
    "applications": ("id, site, source, delivery_status, submitted_at",
                     " AND (source = 'apply' OR delivery_status IN ('sent', 'failed'))"),
}

Row = dict[str, Any]
RETRY_WAITS_S = (30, 90)  # Cloudflare's API answers 429 when the account's calls bunch up


def retrying(q: G.Query, sleep: Callable[[float], None] = time.sleep) -> G.Query:
    """Two more tries for a throttled read; any other error, and a third 429, still fails the read."""

    def run(sql: str, params: list[Any]) -> list[dict[str, Any]]:
        for wait in RETRY_WAITS_S:
            try:
                return q(sql, params)
            except G.CheckError as exc:
                if str(exc) != "HTTP 429":
                    raise
                print(f"D1 read throttled (HTTP 429), next try in {wait} s", file=sys.stderr)
                sleep(wait)
        return q(sql, params)

    return run


def row(value: float | int | None, counts: dict[str, Any] | None = None, status: str | None = None) -> Row:
    return {"value": value, "counts": counts or {}, "status": status}


def export_d1(q: G.Query) -> dict[str, Any]:
    tables: dict[str, list[Row]] = {}
    for table, (cols, where) in EXPORT.items():
        rows: list[Row] = []
        after = ""
        while True:
            page = q(f"SELECT {cols} FROM {table} WHERE id > ?{where} ORDER BY id LIMIT {PAGE}", [after])  # nosec B608: constants
            rows += page
            if len(page) < PAGE:
                break
            after = page[-1]["id"]
        for r in rows:
            if table == "applications":
                del r["id"]
        tables[table] = rows
    return {"tables": tables}


def uptime_config(toml: Path = WRANGLER_TOML) -> tuple[int, int]:
    """(pages checked, minutes between checks) of the committed production config; (0, n) when the check is off."""
    v = tomllib.loads(toml.read_text(encoding="utf-8"))["env"]["production"]["vars"]
    every = int(v.get("UPTIME_EVERY_MIN") or 10)
    pages = [u for u in str(v.get("UPTIME_TARGETS", "")).split(",") if u.strip().startswith("https://")]
    return (len(pages) if v.get("UPTIME_ENABLED") == "1" else 0), every


def availability(q: G.Query, now: datetime, target: float | None, conf: tuple[int, int]) -> Row:
    pages, every = conf
    span = [G.iso(now - timedelta(days=DAYS)), G.iso(now)]
    window = "julianday(at) > julianday(?) AND julianday(at) <= julianday(?)"
    gap = timedelta(hours=HEARTBEAT_GAP_H)
    beats = [G.parse_iso(r["at"]) for r in q(
        f"SELECT at FROM audit_log WHERE action = 'ops.heartbeat' AND {window} ORDER BY julianday(at)",
        [G.iso(now - timedelta(days=DAYS) - gap), G.iso(now)])]
    alive = bool(beats) and beats[0] <= now - timedelta(days=DAYS) + gap and all(
        b - a <= gap for a, b in zip(beats, [*beats[1:], now]))
    down = G._count(q, f"SELECT COUNT(*) AS n FROM audit_log WHERE action = 'uptime.down' AND {window}", span)
    per_hour = max(1, 60 // every)
    checks = pages * per_hour * 24 * DAYS
    counts = {"pages": pages, "checks": checks, "page_hours_with_a_failure": down, "heartbeats": len(beats)}
    if not pages or not alive:
        return row(None, counts)
    best = max(0.0, 1 - down / checks)
    worst = max(0.0, 1 - per_hour * down / checks)
    counts |= {"best_case": round(best, 5), "worst_case": round(worst, 5)}
    if target is None:
        return row(round(worst, 5), counts)
    st = MISSED if best < target else MET if worst >= target else UNDETERMINED
    return row(round(best if st == MISSED else worst, 5), counts, st)


def share(num: int, den: int) -> float | None:
    return round(num / den, 4) if den > 0 else None


def apply_7d(export: dict[str, Any], now: datetime) -> Row:
    n = {"sent": 0, "failed": 0, "pending": 0, "dry_run": 0}
    for a in export["tables"]["applications"]:
        at = C.parse_iso(a["submitted_at"])
        if a["source"] == "apply" and at and now - timedelta(days=DAYS) <= at <= now and a["delivery_status"] in n:
            n[a["delivery_status"]] += 1
    return row(share(n["sent"], n["sent"] + n["failed"]), n)


def email_7d(q: G.Query, now: datetime) -> Row:
    since = now - timedelta(days=DAYS)
    sends = G._count(
        q, "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'mail.send' AND entity NOT LIKE 'list%' AND entity <> 'alert' "
        "AND julianday(at) >= julianday(?)", [G.iso(since)])
    ev = {r["kind"]: int(r["n"]) for r in q(
        "SELECT kind, COUNT(*) AS n FROM mail_events WHERE stream = 'transactional' AND day >= ? GROUP BY kind",
        [since.date().isoformat()])}
    ever = G._count(q, "SELECT COUNT(*) AS n FROM mail_events WHERE stream = 'transactional'", [])
    hard = ev.get("hard_bounce", 0)
    counts = {"sends": sends, "hard_bounces": hard, "soft_bounces": ev.get("soft_bounce", 0),
              "complaints": ev.get("complaint", 0), "bounce_events_ever": ever}
    # no bounce event ever = the provider webhook is not proven to report, so 0 bounces is not a measurement
    return row(share(max(0, sends - hard), sends) if ever else None, counts)


def signin_7d(q: G.Query, now: datetime) -> Row:
    since = G.iso(now - timedelta(days=DAYS))
    r = q("SELECT COUNT(*) AS issued, COALESCE(SUM(used_at IS NOT NULL), 0) AS used FROM account_login_tokens "
          "WHERE purpose = 'sign_in' AND julianday(created_at) >= julianday(?)", [since])[0]
    issued, used = int(r["issued"]), int(r["used"])
    ok = G._count(q, "SELECT COUNT(*) AS n FROM audit_log WHERE action = 'account.sign_in' AND julianday(at) >= julianday(?)", [since])
    return row(share(used, issued), {"links_issued": issued, "links_used": used, "sign_ins": ok})


def jobs_vs_stats(q: G.Query, now: datetime, site: str, fetch: C.Fetch, timeout: float) -> Row:
    code, body = fetch(STATS[site], {"Accept": "application/json"}, timeout)
    if code != 200:
        raise G.CheckError(f"/api/stats answered HTTP {code}")
    data = json.loads(body.decode("utf-8"))
    shown = data.get("live_jobs") if isinstance(data, dict) else None
    if not isinstance(shown, int):
        raise G.CheckError("/api/stats has no live_jobs number")
    n = G._count(q, f"SELECT COUNT(*) AS n FROM jobs WHERE {LIVE_WHERE} AND site = ?2", [G.iso(now), site])  # nosec B608: constants
    return row(shown - n, {"stats": shown, "database": n})


def judge(r: Row, t: dict[str, Any]) -> str:
    if r["status"]:
        return r["status"]
    if r["value"] is None:
        return NOT_MEASURED
    if t.get("target") is None:
        return NO_TARGET
    return MET if OPS[t["op"]](r["value"], t["target"]) else MISSED


def from_metrics_py(export: dict[str, Any], now: datetime) -> dict[str, Row]:
    with tempfile.TemporaryDirectory(prefix="gj_metrics_") as td_:
        td = Path(td_)
        C.write_json(td / "in/d1_export.json", export)
        ms = M.run(td / "in", td / "state", td / "out", now)["metrics"]
    out = {}
    for m in ms:
        v = m["value"] if isinstance(m["value"], (int, float)) and m["grade"] != M.UNMEASURED else None
        out[m["id"]] = row(v)
        # metrics.py also grades side conditions (field diffs, a failed drill): below its PASS is never "met"
        if v is not None and m["grade"] in (M.WARN, M.FAIL):
            out[m["id"]]["status"] = MISSED
    return out


def collect(q: G.Query, now: datetime, targets: dict[str, Any], fetch: C.Fetch = C.http_get, timeout: float = 20.0,
            conf: Callable[[], tuple[int, int]] = uptime_config) -> dict[str, Any]:
    spec = targets["metrics"]
    rows: dict[str, Row] = {}

    def attempt(ids: list[str], fn: Callable[[], dict[str, Row]]) -> None:
        try:
            rows.update(fn())
        except (G.CheckError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            why = str(exc) if isinstance(exc, G.CheckError) else type(exc).__name__  # CheckError text carries no row data
            print(f"read failed ({', '.join(ids)}): {why}", file=sys.stderr)
            rows.update({i: row(None, status=ERROR) for i in ids})

    def base() -> dict[str, Row]:
        export = export_d1(q)
        graded = from_metrics_py(export, now)
        return {i: graded[i] for i in own} | {"APPLY_7D": apply_7d(export, now)}

    extra = {"M3", "APPLY_7D", "EMAIL_7D", "SIGNIN_7D", "JOBS_IE", "JOBS_UK"}
    own = [i for i in spec if i not in extra]
    attempt([*own, "APPLY_7D"], base)
    attempt(["M3"], lambda: {"M3": availability(q, now, spec["M3"]["target"], conf())})
    attempt(["EMAIL_7D"], lambda: {"EMAIL_7D": email_7d(q, now)})
    attempt(["SIGNIN_7D"], lambda: {"SIGNIN_7D": signin_7d(q, now)})
    for site in STATS:
        attempt([f"JOBS_{site.upper()}"], lambda s=site: {f"JOBS_{s.upper()}": jobs_vs_stats(q, now, s, fetch, timeout)})

    out = []
    for i, t in spec.items():
        out.append({"id": i, "name": t["name"], "value": rows[i]["value"], "op": t.get("op"), "target": t.get("target"),
                    "status": judge(rows[i], t), "required": bool(t.get("required")), "report_only": bool(t.get("report_only")),
                    "reason": t.get("reason"), "counts": rows[i]["counts"]})
    bad = [m["id"] for m in out if m["status"] == ERROR or (m["status"] == MISSED and not m["report_only"])
           or (m["required"] and m["status"] == NOT_MEASURED)]
    for m in out:
        if m["report_only"] and m["status"] == MISSED:
            print(f"::warning::{m['id']} {m['name']}: {m['value']}, target {m['op']} {m['target']}, missed; {m['reason']}")
    return {"schema_version": 1, "generated_at": G.iso(now), "status": "failed" if bad else "ok", "failed": bad, "metrics": out}


def load_targets(path: Path) -> dict[str, Any]:
    t = json.loads(path.read_text(encoding="utf-8"))
    for i, m in t["metrics"].items():
        if "name" not in m or "target" not in m:
            raise ValueError(f"{i}: name and target are needed (null = no written target)")
        if m["target"] is not None and (m.get("op") not in OPS or not m.get("source")):
            raise ValueError(f"{i}: a target needs an op (>= or <=) and its written source")
        if m.get("report_only") and (m.get("required") or not m.get("reason")):
            raise ValueError(f"{i}: report_only needs a reason and cannot be required")
    return t


def table(res: dict[str, Any]) -> str:
    lines = [f"GreenJobs daily metrics {res['generated_at']}: {res['status'].upper()}", "",
             "| Id | Metric | Value | Target | Status | Counts |", "|---|---|---|---|---|---|"]
    for m in res["metrics"]:
        tgt = "none written" if m["target"] is None else f"{m['op']} {m['target']}"
        cnt = ", ".join(f"{k} {v}" for k, v in m["counts"].items())
        lines.append(f"| {m['id']} | {m['name']} | {'-' if m['value'] is None else m['value']} | {tgt} | {m['status']}{' (report only)' if m['report_only'] else ''} | {cnt} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--d1-id", default=G.DEFAULT_D1_ID)
    src.add_argument("--d1-sqlite", type=Path, help="run the same SQL against a local SQLite file (tests)")
    ap.add_argument("--targets", type=Path, default=TARGETS)
    ap.add_argument("--out", type=Path, default=C.STATE_DIR / "status/metrics_daily.json")
    ap.add_argument("--summary", type=Path, help="append the table to this markdown file (GITHUB_STEP_SUMMARY)")
    ap.add_argument("--now", help="ISO time to measure at (tests, replays)")
    ap.add_argument("--timeout", type=float, default=20.0)
    a = ap.parse_args(argv)
    try:
        now = G.parse_iso(a.now) if a.now else datetime.now(timezone.utc)
        targets = load_targets(a.targets)
        if a.d1_sqlite:
            q = G.sqlite_query(a.d1_sqlite)
        else:
            token = C.cf_token(("GREENJOBS_CF_TOKEN", "CLOUDFLARE_API_TOKEN", "GREENJOBS_CF_TOKEN_B"))
            q = retrying(G.d1_query(os.environ.get("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID", "").strip(), a.d1_id, token, a.timeout))
    except (ValueError, KeyError, OSError, C.CfTokenError) as exc:
        print(f"usage error: {exc}", file=sys.stderr)
        return 2
    res = collect(q, now, targets, timeout=a.timeout)
    C.write_json(a.out, res)
    text = table(res)
    print(text)
    if a.summary:
        with a.summary.open("a", encoding="utf-8") as f:
            f.write(text + "\n")
    for m in res["metrics"]:
        if m["status"] == UNDETERMINED:
            print(f"::warning::{m['id']} {m['name']}: undetermined ({m['counts']})")
    if res["failed"]:
        print(f"::error::GreenJobs daily metrics failed: {', '.join(res['failed'])}")
    return 1 if res["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
