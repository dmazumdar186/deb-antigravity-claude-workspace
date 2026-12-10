"""description: Tag untagged imported account_cvs rows with their board (ie/uk) from source evidence (dry-run default).
inputs: --target production|staging, --execute, --workers N; env CLOUDFLARE_ACCOUNT_ID, GREENJOBS_CF_TOKEN, R2_* (archive read)
outputs: counts only on stdout (tagged ie / uk, still NULL per reason); with --execute, UPDATE account_cvs SET site

Migration 0018 added account_cvs.site. Imported CVs of accounts that have candidate sources on BOTH boards stay NULL
until this runs. Evidence, in order, never a guess:
  1. archive: the import key is accounts/{aid}/cv/import-{sha16}.{ext} where sha16 is the archive object's sha256
     (strategies_cv_link.py). The archive lists each object under cv_inbox/{ie|uk}/...; a sha16 found under exactly one
     board names that board.
  2. otherwise the account's candidate account_sources: exactly one board -> that board.
  Anything else stays NULL with a reason: both_boards_in_archive, not_in_archive_dual_source, no_source.
Idempotent: only `site IS NULL` rows are touched; a re-run finds nothing new. Dry-run default; prod runs in the release.
"""

from __future__ import annotations

import argparse
import collections
import re
import sys
from concurrent.futures import ThreadPoolExecutor

KEY = re.compile(r"^accounts/[^/]+/cv/import-([0-9a-f]{16})\.")


def decide(
    key: str, source_sites: set[str], archive: dict[str, set[str]]
) -> tuple[str | None, str]:
    """-> (site or None, reason). Pure."""
    m = KEY.match(key)
    boards = archive.get(m.group(1), set()) if m else set()
    if len(boards) == 1:
        return next(iter(boards)), "archive"
    if len(source_sites) == 1:
        return next(iter(source_sites)), "single_source"
    if len(boards) > 1:
        return None, "both_boards_in_archive"
    return (None, "not_in_archive_dual_source") if source_sites else (None, "no_source")


def plan(rows: list[dict], sources: dict[str, set[str]], archive: dict[str, set[str]]):
    """rows: [{account_id, store_key}] -> (updates [(site, key)], Counter of outcomes)."""
    ups, n = [], collections.Counter()
    for r in rows:
        site, why = decide(r["store_key"], sources.get(r["account_id"], set()), archive)
        if site:
            ups.append((site, r["store_key"]))
            n[f"tag_{site}"] += 1
        else:
            n[f"null_{why}"] += 1
    return ups, n


def sql_for(site: str, key: str) -> str:
    assert site in ("ie", "uk") and "'" not in key
    return f"UPDATE account_cvs SET site = '{site}' WHERE store_key = '{key}' AND site IS NULL AND origin = 'import';"


def main() -> int:
    import strategies_cv_link as L
    import strategies_export_bot as bot

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", choices=sorted(L.TARGETS), default="staging")
    ap.add_argument(
        "--execute",
        action="store_true",
        help="write the tags (default: dry run, counts only)",
    )
    ap.add_argument("--pre-migration", action="store_true", help="dry-run count before 0018 is applied (no site column yet; treats every import row as untagged)")
    ap.add_argument("--prefix", default="cv_inbox")
    ap.add_argument("--workers", type=int, default=12)
    a = ap.parse_args()
    L.DB_ID, L.CV_BUCKET = L.TARGETS[a.target]
    out = bot.Out()
    cf = L.CF(out)
    if a.pre_migration and a.execute:
        ap.error("--pre-migration is a count only")
    untagged = "1 = 1" if a.pre_migration else "site IS NULL"
    rows = cf.rows(
        f"SELECT account_id, store_key FROM account_cvs WHERE {untagged} AND origin = 'import' AND status <> 'deleted' ORDER BY store_key"
    )
    sources: dict[str, set[str]] = collections.defaultdict(set)
    for r in cf.rows(
        "SELECT account_id, site FROM account_sources WHERE kind = 'candidate'"
    ):
        sources[r["account_id"]].add(r["site"])
    arc = bot.R2.from_env(a.prefix, out)
    archive: dict[str, set[str]] = collections.defaultdict(set)
    for board in ("ie", "uk"):
        objs = [
            o["rel"]
            for o in arc.list_objects(f"{board}/")
            if o["rel"].startswith(f"{board}/")
        ]
        with ThreadPoolExecutor(a.workers) as ex:
            for sha in ex.map(arc.head_sha, objs):
                if sha:
                    archive[sha[:16]].add(board)
    ups, n = plan(rows, sources, archive)
    print(
        f"target {a.target} untagged_import_rows {len(rows)}",
        *[f"{k} {v}" for k, v in sorted(n.items())],
    )
    if a.execute:
        for i in range(0, len(ups), 50):
            cf.d1(";".join(sql_for(s, k) for s, k in ups[i : i + 50]))
        print(f"executed {len(ups)} updates")
    else:
        print("dry run: nothing written (use --execute)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
