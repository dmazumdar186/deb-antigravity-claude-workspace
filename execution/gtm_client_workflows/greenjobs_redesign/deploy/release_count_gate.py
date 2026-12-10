"""GreenJobs release count gate: a release promotes only after a 100% matrix run (offline, no network).

description: Operator order 2026-12-10: "ALL TEST CASES SHOULD BE RUN, NOTHING CAN BE SKIPPED." Reads a matrix_run
    results JSON, the smoke result JSON and tests/greenjobs_matrix/cases.json. PASSES only if every case id of
    cases.json appears (count must equal 97), every row of every id is PASS, no (case_id, site) row is duplicated,
    the results carry this release's run id (meta.run_id == --run-id) and finished within --max-age-min (default
    120) minutes, and the smoke has status pass, checks, and 0 SKIP. NOT_AUTOMATED, BLOCKED, SKIP, FAIL, missing or
    duplicate ids all fail and are listed by status. Writes
    deliverables/greenjobs_migration_2026-11-06/qa/evidence/release_gate_<run_id>.json (pass or fail).
inputs: --matrix PATH --smoke PATH --run-id ID [--max-age-min N] [--cases PATH] [--evidence-dir DIR]
outputs: the evidence report; exit 0 pass, 1 fail, 2 unreadable input.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
CASES = ROOT / "tests" / "greenjobs_matrix" / "cases.json"
EVIDENCE = ROOT / "deliverables" / "greenjobs_migration_2026-11-06" / "qa" / "evidence"
EXPECTED_CASES = 97
SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")


def _parse_ts(s: object) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def evaluate(
    matrix: dict,
    smoke: dict,
    cases_doc: dict,
    cases_sha: str,
    run_id: str,
    max_age_min: int = 120,
    now: dt.datetime | None = None,
) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    problems: list[str] = []
    want = [c["id"] for c in cases_doc["cases"]]
    if len(want) != EXPECTED_CASES or len(set(want)) != len(want):
        problems.append(
            f"cases.json has {len(want)} ids ({len(set(want))} unique), expected {EXPECTED_CASES}"
        )
    matrix = matrix if isinstance(matrix, dict) else {}
    smoke = smoke if isinstance(smoke, dict) else {}
    rows = matrix.get("rows") if isinstance(matrix.get("rows"), list) else []
    meta = matrix.get("meta") if isinstance(matrix.get("meta"), dict) else {}
    if meta.get("run_id") != run_id:
        problems.append(
            f"matrix run_id {meta.get('run_id')!r} != release run id {run_id!r}"
        )
    fin = _parse_ts(meta.get("finished_at"))
    if fin is None:
        problems.append("matrix meta.finished_at missing or unparseable")
    elif (now - fin) > dt.timedelta(minutes=max_age_min):
        problems.append(
            f"matrix results are stale: finished {meta['finished_at']}, max age {max_age_min} min"
        )
    elif fin > now + dt.timedelta(minutes=5):
        problems.append(f"matrix finished_at {meta['finished_at']} is in the future")
    by_status: dict[str, list[str]] = {}
    seen: dict[tuple, int] = {}
    case_state: dict[str, set] = {}
    for r in rows:
        cid, site, st = str(r.get("case_id")), r.get("site"), str(r.get("status"))
        seen[(cid, site)] = seen.get((cid, site), 0) + 1
        by_status.setdefault(st, []).append(cid)
        case_state.setdefault(cid, set()).add(st)
    dups = sorted({f"{k[0]}@{k[1]}" for k, n in seen.items() if n > 1})
    got = {k[0] for k in seen}
    missing = sorted(set(want) - got)
    extra = sorted(got - set(want))
    if dups:
        problems.append(f"duplicate (case, site) rows: {dups}")
    if missing:
        problems.append(f"missing case ids ({len(missing)}): {missing}")
    if extra:
        problems.append(f"ids not in cases.json: {extra}")
    not_pass = {st: sorted(set(ids)) for st, ids in by_status.items() if st != "PASS"}
    for st, ids in sorted(not_pass.items()):
        problems.append(f"{st}: {len(ids)} case(s): {ids}")
    passed = sum(1 for i in want if case_state.get(i) == {"PASS"})
    if passed != EXPECTED_CASES:
        problems.append(f"{passed}/{EXPECTED_CASES} cases PASS")
    checks = smoke.get("checks") if isinstance(smoke.get("checks"), list) else []
    sm_skips = [c.get("name") for c in checks if str(c.get("status")).lower() == "skip"]
    sm_skips += [s for s in (smoke.get("skipped") or []) if s not in sm_skips]
    if not checks:
        problems.append("smoke has no checks")
    if sm_skips:
        problems.append(f"smoke SKIP(s): {sm_skips}")
    if smoke.get("status") != "pass":
        problems.append(f"smoke status {smoke.get('status')!r} is not pass")
    return {
        "run_id": run_id,
        "verdict": "FAIL" if problems else "PASS",
        "evaluated_at": now.isoformat(timespec="seconds"),
        "cases_json_sha256": cases_sha,
        "cases_expected": EXPECTED_CASES,
        "cases_pass": passed,
        "rows": len(rows),
        "rows_by_status": {k: len(v) for k, v in sorted(by_status.items())},
        "ids_by_status": not_pass,
        "missing": missing,
        "duplicates": dups,
        "smoke_skips": sm_skips,
        "matrix_finished_at": meta.get("finished_at"),
        "problems": problems,
    }


def run_gate(
    matrix_path: Path,
    smoke_path: Path,
    run_id: str,
    max_age_min: int = 120,
    cases_path: Path = CASES,
    evidence_dir: Path = EVIDENCE,
    expect_cases_sha: str | None = None,
) -> dict:
    """Evaluate, write the evidence report, return it. Raises ValueError for unreadable input."""
    if not SAFE_ID.match(run_id or ""):
        raise ValueError(f"run id {run_id!r} must match {SAFE_ID.pattern}")
    try:
        raw = Path(cases_path).read_bytes()
        cases_doc = json.loads(raw)
        matrix = json.loads(Path(matrix_path).read_text(encoding="utf-8"))
        smoke = json.loads(Path(smoke_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"cannot read gate inputs: {e}") from e
    sha = hashlib.sha256(raw).hexdigest()
    rep = evaluate(matrix, smoke, cases_doc, sha, run_id, max_age_min)
    # the matrix run records the sha of the cases.json it ran; a different file means a different 97
    ran_sha = (
        (matrix.get("meta") or {}).get("cases_sha256")
        if isinstance(matrix, dict)
        else None
    )
    want_sha = expect_cases_sha or ran_sha
    if want_sha and want_sha != sha:
        rep["problems"].append(
            f"cases.json sha {sha[:12]} != expected/run sha {str(want_sha)[:12]}"
        )
        rep["verdict"] = "FAIL"
    evidence_dir = Path(evidence_dir)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    (evidence_dir / f"release_gate_{run_id}.json").write_text(
        json.dumps(rep, indent=1) + "\n", encoding="utf-8"
    )
    return rep


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="GreenJobs 97/97 release count gate (offline)"
    )
    ap.add_argument("--matrix", type=Path, required=True)
    ap.add_argument("--smoke", type=Path, required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--max-age-min", type=int, default=120)
    ap.add_argument("--cases", type=Path, default=CASES)
    ap.add_argument("--evidence-dir", type=Path, default=EVIDENCE)
    a = ap.parse_args(argv)
    try:
        rep = run_gate(
            a.matrix, a.smoke, a.run_id, a.max_age_min, a.cases, a.evidence_dir
        )
    except ValueError as e:
        print(f"release gate: {e}", file=sys.stderr)
        return 2
    print(
        f"release gate {rep['verdict']}: {rep['cases_pass']}/{rep['cases_expected']} cases PASS, run {rep['run_id']}"
    )
    for p in rep["problems"]:
        print(f"  - {p}", file=sys.stderr)
    return 0 if rep["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
