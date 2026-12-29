"""Delete the Irish CV copies that were also stored under uk/ in the CV archive (tracker row H35).

description: Lists, and with --execute deletes, objects under cv_inbox/uk/_unmatched/ in R2 bucket greenjobs-archive
  that are byte-for-byte copies of the Irish export kept under cv_inbox/ie/_unmatched/. An object is listed only if
  ALL hold, read live: its file belongs to an Irish candidate number; the ie/ object with the same name has the same
  size and the same sha256 (and etag when both have one); it is not part of the UK export; no D1 row holds its key.
  Everything else is left out and counted by reason.
inputs: env GREENJOBS_CF_TOKEN; D1 account_sources (candidate numbers per board); optional --irish-list FILE (a
  recorded list, one key or file name per line) in place of the rebuilt one
outputs: <state>/list.json (exact keys, owner-only), <state>/ledger.jsonl; stdout counts only

The names maps of 8-9 Dec (names_ie.zip, names_uk.zip) were session files and are gone. Both lists are rebuilt: the
archive name is sha256("Cands/CV_<candidate number>.<ext>")[:12], and D1 records which board each candidate number
belongs to. An object uploaded once the UK export run had begun also counts as UK. --execute with rebuilt lists needs
--accept-rebuilt-list, given by whoever reviewed the dry run.

  python3 cv_duplicate_cleanup.py                                            # dry run
  python3 cv_duplicate_cleanup.py --execute --expect-count N --accept-rebuilt-list
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cleanup_common as C  # noqa: E402

BUCKET = "greenjobs-archive"
UK, IE = "cv_inbox/uk/_unmatched/", "cv_inbox/ie/_unmatched/"
MAX = 13484
UK_RUN_START = "2026-12-07T15:00:00"  # last Irish copy 14:27 UTC, first UK export object 21:51 UTC on 7 Dec
EXTS = ("doc", "docx", "dotx", "htm", "html", "pdf", "rtf", "txt", "wps")
NAME = re.compile(r"^([0-9a-f]{12})\.(%s)$" % "|".join(EXTS))
KEY_COLUMN = re.compile(r"(^|_)(key|path)$")
INDEXED = (("account_cvs", "store_key"), ("application_files", "store_key"), ("account_cv_blobs", "store_key"))
DELETE_GAP = 0.27  # seconds from one delete to the next: Cloudflare allows 1,200 API calls per 5 minutes


def file_names(numbers: list[str]) -> set[str]:
    """Archive names every CV file of these candidate numbers would have."""
    out = set()
    for n in numbers:
        for e in EXTS:
            for v in (e, e.upper(), e.capitalize()):
                out.add(hashlib.sha256(f"Cands/CV_{n}.{v}".encode()).hexdigest()[:12] + "." + e)
    return out


def candidate_numbers(cf: C.Cf, site: str, page: int = 20000) -> list[str]:
    out, last = [], ""
    while True:
        rows = cf.select("SELECT source_id FROM account_sources WHERE site = ?1 AND kind = 'candidate' AND source_id > ?2 "
                         f"ORDER BY source_id LIMIT {page}", [site, last])
        out += [r["source_id"] for r in rows]
        if len(rows) < page:
            if not out:
                raise C.Stop(f"no candidate numbers for {site}")
            return out
        last = rows[-1]["source_id"]


def holds_uk_key(c: str) -> str:
    """SQL: column c holds a uk/ archive key ('0' is the character after '/')."""
    return "(" + " OR ".join(f"({c} >= '{p}/' AND {c} < '{p}0')" for p in ("cv_inbox/uk", "uk/_unmatched")) + ")"


def file_part(rows: list[dict]) -> set[str]:
    return {str(r["k"]).rsplit("/", 1)[-1] for r in rows}


def referenced(cf: C.Cf) -> set[str]:
    """File names of uk/ archive keys held by any key or path column of any D1 table."""
    pairs = [(t, c) for t, cs in C.live_columns(cf).items() for c in cs if KEY_COLUMN.search(c)]
    if not set(INDEXED) <= set(pairs):
        raise C.Stop("the known key columns are not in the schema")
    hit: set[str] = set()
    for t, c in pairs:
        for lo, hi in C.scan_chunks(cf, t):
            hit |= file_part(cf.select(f"SELECT {c} AS k FROM {t} WHERE rowid > {lo} AND rowid <= {hi} AND {holds_uk_key(c)}"))
    return hit


def referenced_now(cf: C.Cf) -> set[str]:
    """The quick repeat before each batch: one query over the indexed columns that new CVs are written to."""
    return file_part(cf.select(" UNION ALL ".join(f"SELECT {c} AS k FROM {t} WHERE {holds_uk_key(c)}" for t, c in INDEXED)))


def reason(name: str, u: dict, i: dict | None, irish: set[str], uk: set[str], refs: set[str], unowned: bool) -> str | None:
    """None = may be listed; otherwise why it stays."""
    if not NAME.match(name):
        return "unexpected_name"
    if name in uk or u["modified"] >= UK_RUN_START or not u["modified"]:
        return "in_uk_export"
    if i is None:
        return "no_ie_copy"
    if name not in irish and not unowned:
        return "not_on_irish_list"
    if u["size"] != i["size"]:
        return "size_differs"
    if u["sha256"] and i["sha256"]:
        if u["sha256"] != i["sha256"]:
            return "sha256_differs"
        if u["etag"] and i["etag"] and u["etag"] != i["etag"]:
            return "etag_differs"
    elif not (u["etag"] and u["etag"] == i["etag"]):
        return "no_checksum_match"
    if name in refs:
        return "d1_reference"
    return None


def build(cf: C.Cf, irish_file: Path | None, unowned: bool) -> dict:
    uk_obj, ie_obj = cf.list(BUCKET, UK), cf.list(BUCKET, IE)
    irish = ({x.strip().rsplit("/", 1)[-1] for x in irish_file.read_text().splitlines() if x.strip()} if irish_file
             else file_names(candidate_numbers(cf, "ie")))
    uk = file_names(candidate_numbers(cf, "uk"))
    if irish & uk:
        raise C.Stop(f"{len(irish & uk)} file names belong to both boards")
    refs = referenced(cf)
    items, left = [], {}
    for k, u in sorted(uk_obj.items()):
        name = k[len(UK):]
        i = ie_obj.get(IE + name)
        why = reason(name, u, i, irish, uk, refs, unowned)
        if why:
            left.setdefault(why, []).append(name)
        else:
            items.append({"name": name, "size": u["size"], "sha256": u["sha256"], "etag": u["etag"]})
    return {"created_at": C.now_iso(), "bucket": BUCKET, "prefix": UK, "count": len(items),
            "bytes": sum(x["size"] for x in items), "digest": C.digest(x["name"] for x in items),
            "irish_list": "recorded" if irish_file else "rebuilt", "include_unowned": unowned,
            "objects": {"uk": len(uk_obj), "ie": len(ie_obj)}, "items": items,
            "left_out": {k: len(v) for k, v in left.items()},
            # full names only for the small, interesting groups; the UK export itself is 80,059 objects
            "left_out_names": {k: v for k, v in left.items() if k != "in_uk_export"}}


def execute(cf: C.Cf, plan: dict, live: dict, ledger: C.Ledger, busy: Callable) -> int:
    """Delete plan items shard by shard (first two hex digits). `live` is a plan built now, by the same rules."""
    done, intent = ledger.ids("deleted"), ledger.ids("intent")
    want = {x["name"]: x for x in plan["items"]}
    ok_now = {x["name"]: x for x in live["items"]}
    lost = [n for n in want if n not in ok_now and n not in done and n not in intent]
    changed = [n for n in want if n in ok_now and ok_now[n] != want[n]]
    if lost or changed:
        raise C.Stop(f"{len(lost)} listed objects no longer pass the checks, {len(changed)} changed: make a new dry run")
    shards: dict[str, list[str]] = {}
    for n in want:
        if n not in done:
            shards.setdefault(n[:2], []).append(n)
    deleted = 0
    for s, names in sorted(shards.items()):
        C.refuse_if_active(busy)
        uk, ie = cf.list(BUCKET, UK + s), cf.list(BUCKET, IE + s)
        refs = referenced_now(cf)
        todo, gone = [], []
        for n in sorted(names):
            u, i, w = uk.get(UK + n), ie.get(IE + n), want[n]
            if i is None or i["size"] != w["size"] or (i["sha256"], i["etag"]) != (w["sha256"], w["etag"]):
                raise C.Stop(f"shard {s}: a kept ie/ copy is missing or changed")
            if u is None:
                if n not in intent:
                    raise C.Stop(f"shard {s}: a listed object vanished and this script did not delete it")
                gone.append(n)
            elif (u["size"], u["sha256"], u["etag"]) != (w["size"], w["sha256"], w["etag"]) or n in refs:
                raise C.Stop(f"shard {s}: a listed object changed or is now in use")
            else:
                todo.append(n)
        ledger.add(event="intent", ids=todo)
        for n in todo:
            t = cf.clock()
            cf.delete(BUCKET, UK + n)
            cf.sleep(max(0.0, DELETE_GAP - (cf.clock() - t)))
        after_uk, after_ie = cf.list(BUCKET, UK + s), cf.list(BUCKET, IE + s)
        if set(uk) - set(after_uk) != {UK + n for n in todo} or after_ie != ie:
            raise C.Stop(f"shard {s}: the listing after the delete is not what was expected")
        ledger.add(event="deleted", ids=todo + gone)
        deleted += len(todo)
        print(f"shard {s}: deleted {len(todo)}, already gone {len(gone)}, total this run {deleted}", flush=True)
    return deleted


def main(argv: list[str] | None = None, cf: C.Cf | None = None, busy: Callable = C.active_runs) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--execute", action="store_true", help="delete; without it nothing is changed")
    ap.add_argument("--expect-count", type=int, help="number of objects in the reviewed list (needed with --execute)")
    ap.add_argument("--accept-rebuilt-list", action="store_true", help="the reviewer accepts the rebuilt Irish list")
    ap.add_argument("--include-unowned", action="store_true",
                    help="also list files whose candidate number D1 has on neither board (all other checks still apply)")
    ap.add_argument("--irish-list", type=Path)
    ap.add_argument("--state", type=Path, default=C.STATE / "cv_duplicate_cleanup")
    a = ap.parse_args(argv)
    t0 = time.monotonic()
    try:
        state = C.private_dir(a.state)
        with C.Lock(state / "lock"):
            listing, ledger = state / "list.json", C.Ledger(state / "ledger.jsonl")
            plan = None
            if a.execute:
                if a.expect_count is None:
                    raise C.Stop("--execute needs --expect-count")
                if not listing.exists():
                    raise C.Stop("no saved list: make a dry run first")
                plan = json.loads(listing.read_text())
                names = [x["name"] for x in plan["items"]]
                if plan["count"] != len(set(names)) or plan["digest"] != C.digest(names):
                    raise C.Stop("the saved list does not match its own checksum")
                if a.expect_count != plan["count"]:
                    raise C.Stop(f"the saved list holds {plan['count']} objects, expected {a.expect_count}")
                if not 0 <= plan["count"] <= MAX:
                    raise C.Stop(f"{plan['count']} objects is above the limit of {MAX}")
                if plan["irish_list"] == "rebuilt" and not a.accept_rebuilt_list:
                    raise C.Stop("the Irish list is rebuilt, not the recorded one: --accept-rebuilt-list is needed")
                if plan["include_unowned"] != a.include_unowned or (plan["irish_list"] == "recorded") != bool(a.irish_list):
                    raise C.Stop("the options differ from the ones of the dry run")
                if set(names) <= ledger.ids("deleted"):
                    print("nothing to do: every listed object is already deleted")
                    return 0
                C.refuse_if_active(busy)
            elif ledger.ids("intent") - ledger.ids("deleted"):
                raise C.Stop("an unfinished delete run exists: finish it with --execute before a new dry run")
            cf = cf or C.Cf(live=a.execute)
            live = build(cf, a.irish_list, a.include_unowned)
            print(f"objects: uk/ {live['objects']['uk']}, ie/ {live['objects']['ie']}; Irish list: {live['irish_list']}")
            print(f"may be deleted: {live['count']} objects, {live['bytes']} bytes")
            for k, v in sorted(live["left_out"].items()):
                print(f"left out, {k}: {v}")
            if live["count"] > MAX:
                raise C.Stop(f"{live['count']} objects is above the limit of {MAX}")
            if not a.execute:
                C.save_json(listing, live)
                try:
                    runs = busy()
                    print("backup or release running now: " + (", ".join(runs) or "no"))
                except C.Stop as e:
                    print(f"warning: {e}; --execute would refuse")
                print(f"DRY RUN, nothing deleted. List: {listing}")
            else:
                n = execute(cf, plan, live, ledger, busy)
                print(f"deleted {n} objects; {len(ledger.ids('deleted'))} of {plan['count']} in total")
            print(f"{cf.calls} API calls, {time.monotonic() - t0:.0f} s")
            return 0
    except C.Stop as e:
        print(f"STOPPED: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
