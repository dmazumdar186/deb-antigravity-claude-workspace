"""Backfill account_cv_sites (which edition each imported CV came from).

Directive: directives/gtm_client_workflows/cv_site_backfill.md

Reads every imported account_cvs row (origin 'import') and decides its edition from the link-run mapping
file -> candidate -> account_sources.site:
  * the account has candidate sources on ONE site            -> every imported CV of the account is that site;
  * the account has sources on BOTH sites (the ~3,046 dual)  -> the row's file is found in the R2 archive
    (store_key import-<sha16> = first 16 hex of the archive object's sha256; archive path starts <site>/):
    present on one site -> that site; present on both (byte-identical copy) -> left untagged ("both");
  * no candidate source / file not in the archive            -> left untagged and listed with a reason.
Upserts INSERT ... ON CONFLICT DO NOTHING into account_cv_sites: idempotent, never overwrites an existing tag
(a user upload is tagged by the worker). A re-run reports 0 to write.
Sandboxed: --dry-run is the default and reads only. --apply needs --env staging-gj|production; production also
needs --confirm-prod. Output is counts and internal ids only.

Usage:
  python3 cv_site_backfill.py --env production                      # dry run (read-only), prints counts
  python3 cv_site_backfill.py --env staging-gj --apply
  python3 cv_site_backfill.py --env production --apply --confirm-prod
Env: as strategies_cv_link.py (CLOUDFLARE_ACCOUNT_ID, a D1 token; R2_* for the archive, dual accounts only).
"""

from __future__ import annotations

import argparse
import collections
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))

KEY = re.compile(r"/cv/import-([0-9a-f]{16})\.[a-z]+$")
ENVS = {"staging-gj": "staging", "production": "production"}
BATCH = 200


def table_exists(store) -> bool:
    return bool(
        store.rows(
            "SELECT 1 AS x FROM sqlite_master WHERE type = 'table' AND name = 'account_cv_sites'"
        )
    )


def plan(store, sha_sites: Callable[[], dict[str, set[str]]] | None) -> dict:
    """Pure over `store.rows`. -> write list, counts, untagged list with reasons."""
    cvs = store.rows(
        "SELECT account_id, version, store_key FROM account_cvs WHERE origin = 'import' AND status <> 'deleted' "
        "ORDER BY account_id, version"
    )
    srcs = collections.defaultdict(set)
    for r in store.rows(
        "SELECT account_id, site FROM account_sources WHERE kind = 'candidate'"
    ):
        srcs[r["account_id"]].add(r["site"])
    exists = table_exists(store)
    have = (
        {
            (r["account_id"], r["version"])
            for r in store.rows("SELECT account_id, version FROM account_cv_sites")
        }
        if exists
        else set()
    )
    shamap = None
    write, untagged, c, reasons = [], [], collections.Counter(), collections.Counter()

    def skip(r, reason, bucket):
        untagged.append((r["account_id"], r["version"], reason))
        c[bucket] += 1
        reasons[reason] += 1

    for r in cvs:
        if (r["account_id"], r["version"]) in have:
            c["already_tagged"] += 1
            continue
        sites = srcs.get(r["account_id"], set())
        if not sites:
            skip(r, "no_candidate_source_for_account", "no_source")
        elif len(sites) == 1:
            s = next(iter(sites))
            write.append((r["account_id"], r["version"], s))
            c["tagged_" + s] += 1
            reasons["single_site_account"] += 1
        else:
            m = KEY.search(r["store_key"])
            if not m:
                skip(r, "unparseable_store_key", "no_source")
            elif sha_sites is None:
                skip(r, "dual_account_archive_not_read", "no_source")
            else:
                if shamap is None:
                    shamap = sha_sites()
                f = shamap.get(m.group(1), set())
                if len(f) == 1:
                    s = next(iter(f))
                    write.append((r["account_id"], r["version"], s))
                    c["tagged_" + s] += 1
                    reasons["dual_account_file_on_one_site"] += 1
                elif len(f) == 2:
                    skip(r, "dual_account_file_identical_on_both_sites", "both")
                else:
                    skip(r, "dual_account_file_not_in_archive", "no_source")
    return {
        "write": write,
        "untagged": untagged,
        "counts": c,
        "reasons": reasons,
        "rows": len(cvs),
        "table": exists,
    }


def upsert_sql(write: list[tuple]) -> list[str]:
    out = []
    for i in range(0, len(write), BATCH):
        vals = ",".join(
            f"('{a.replace(chr(39), chr(39) * 2)}',{int(v)},'{s}')"
            for a, v, s in write[i : i + BATCH]
        )
        out.append(
            f"INSERT INTO account_cv_sites (account_id, version, site) VALUES {vals} "
            "ON CONFLICT (account_id, version) DO NOTHING;"
        )
    return out


def apply(store, p: dict) -> int:
    if not p["table"]:
        raise SystemExit(
            "account_cv_sites does not exist here: apply migration 0018 first"
        )
    for s in upsert_sql(p["write"]):
        store.run(s)
    return len(p["write"])


class CFStore:
    """The staging/production D1 over Cloudflare REST (reuses the link script's client)."""

    def __init__(self, target: str):
        import strategies_cv_link as L
        import strategies_export_bot as bot

        L.DB_ID, L.CV_BUCKET = L.TARGETS[target]
        self.cf = L.CF(bot.Out())

    def rows(self, sql: str) -> list[dict]:
        return self.cf.rows(sql)

    def run(self, sql: str) -> None:
        self.cf.d1(sql)


def archive_sha_sites(
    prefix: str = "cv_inbox", workers: int = 16
) -> dict[str, set[str]]:
    import strategies_export_bot as bot

    arc = bot.R2.from_env(prefix, bot.Out())
    out: dict[str, set[str]] = collections.defaultdict(set)
    for site in ("ie", "uk"):
        rels = [
            o["rel"]
            for o in arc.list_objects(f"{site}/")
            if o["rel"].startswith(f"{site}/")
        ]
        with ThreadPoolExecutor(workers) as ex:
            for sha in ex.map(arc.head_sha, rels):
                if sha:
                    out[sha[:16]].add(site)
    return out


def report(p: dict) -> None:
    c = p["counts"]
    print(
        f"imported rows {p['rows']} | account_cv_sites present: {p['table']} | already tagged {c['already_tagged']}"
    )
    print(
        f"tagged ie {c['tagged_ie']} | tagged uk {c['tagged_uk']} | both {c['both']} | no source {c['no_source']}"
    )
    print("to write", len(p["write"]), "| reasons", dict(sorted(p["reasons"].items())))
    for aid, v, why in p["untagged"][:20]:
        print(f"  untagged {aid} v{v}: {why}")
    if len(p["untagged"]) > 20:
        print(f"  ... {len(p['untagged']) - 20} more untagged")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--env", required=True, choices=sorted(ENVS))
    ap.add_argument(
        "--apply", action="store_true", help="write (default: dry run, read-only)"
    )
    ap.add_argument("--confirm-prod", action="store_true")
    ap.add_argument(
        "--no-archive",
        action="store_true",
        help="do not read the R2 archive; dual accounts stay untagged",
    )
    ap.add_argument("--prefix", default="cv_inbox")
    a = ap.parse_args(argv)
    if a.apply and a.env == "production" and not a.confirm_prod:
        print("refused: production --apply needs --confirm-prod")
        return 2
    store = CFStore(ENVS[a.env])
    p = plan(store, None if a.no_archive else (lambda: archive_sha_sites(a.prefix)))
    report(p)
    if not a.apply:
        print("dry run: nothing written")
        return 0
    print("written", apply(store, p))
    return 0


if __name__ == "__main__":
    sys.exit(main())
