"""GreenJobs A13: delete the 11 leftover rows that name already deleted test jobs of our own (one exact list).

description: test_data_cleanup.py finds rows through an existing test job, so rows left behind by jobs that are gone
  cannot be reached with it. This deletes exactly the 11 rows reviewed on 2 Jan 2027: 6 counters, 3 saved jobs of the
  test account, 2 disable records of test companies. Dry run by default. Every statement does nothing while its job exists.
inputs: [--execute]; env GREENJOBS_CF_TOKEN (never printed)
outputs: counts; an undo export in .tmp/greenjobs_ops/test_data_leftovers; exit 0 ok or already gone, 1 stopped
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cleanup_common as C  # noqa: E402
import test_data_cleanup as T  # noqa: E402

ROWS = {
    "job_counters": ("uk:gj:4e2cefe1-5968-44ee-8794-93014d94c66a", "uk:gj:8b8113cc-58eb-433d-bd29-2c3a93ea37bd",
                     "uk:gj:fd3183f2-4c6a-4020-a817-e3f71153b9d5", "uk:gj:9599bf0d-1d84-4c4e-9080-60f3ed887880",
                     "ie:gj:fa063c2e-2156-4315-9138-e545f8ec27f0", "uk:gj:a5fe9776-30f3-4e0b-a799-4f0a043c8e2a"),
    "account_saved_jobs": ("ie:gj:b86e1d78-2389-434d-bc47-64c73def6b8c", "uk:gj:6904243f-b005-477c-874a-3f3f1be5f8f4",
                           "uk:gj:5879cd39-5807-4e33-8b62-ee3aeb39cc5b"),
    "employer_disable_jobs": ("ie:gj:fa063c2e-2156-4315-9138-e545f8ec27f0", "uk:gj:a5fe9776-30f3-4e0b-a799-4f0a043c8e2a"),
}


def where(table: str) -> str:
    ids = ", ".join(f"'{i}'" for i in ROWS[table])
    own = {"account_saved_jobs": f" AND account_id = '{T.ACCOUNT}'",
           "employer_disable_jobs": " AND employer_id IN (" + ", ".join(f"'{c}'" for c in T.COMPANIES) + ")"}.get(table, "")
    return f"job_id IN ({ids}){own} AND NOT EXISTS (SELECT 1 FROM jobs WHERE jobs.id = {table}.job_id)"


def main(argv: list[str] | None = None, cf: C.Cf | None = None, busy: Callable = C.active_runs,
         state: Path = C.STATE / "test_data_leftovers") -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", action="store_true", help="delete; without it nothing is changed")
    a = ap.parse_args(argv)
    try:
        state = C.private_dir(state)
        with C.Lock(state / "lock"):
            cf = cf or C.Cf(live=a.execute)
            found = {t: cf.select(f"SELECT * FROM {t} WHERE {where(t)}") for t in ROWS}
            n = {t: len(r) for t, r in found.items()}
            print("found: " + ", ".join(f"{t} {k}" for t, k in n.items()))
            if not any(n.values()):
                print("nothing to do: all rows are already gone")
                return 0
            if n != {t: len(ids) for t, ids in ROWS.items()}:
                raise C.Stop("the rows found are not exactly the reviewed 11")
            export = state / f"undo_{C.now_iso().replace(':', '')}.json"
            C.save_json(export, found)
            print(f"undo export: {export}")
            if not a.execute:
                print("DRY RUN, nothing deleted")
                return 0
            C.refuse_if_active(busy)
            changed = cf.write([f"DELETE FROM {t} WHERE {where(t)}" for t in ROWS])
            if changed != list(n.values()):
                raise C.Stop(f"changed-row counts {changed} are not the expected {list(n.values())}")
            left = sum(len(cf.select(f"SELECT job_id FROM {t} WHERE {where(t)}")) for t in ROWS)
            if left:
                raise C.Stop(f"{left} rows are still there after the delete")
            print(f"deleted {sum(changed)} rows; read again: 0 left")
            return 0
    except C.Stop as e:
        print(f"STOPPED: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
