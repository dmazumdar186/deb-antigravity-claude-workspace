"""Re-prefix R2 CVs filed under cv_inbox/uk/ that the source export shows are Irish members, to cv_inbox/ie/.

description: Plans (dry run, default) or executes a uk/ -> ie/ move of R2 CVs, by evidence from the source export only.
inputs: --site-map CSV (from the Strategies export: columns member,site; member = CandidatePK or email; site = ie|uk),
  --execute --confirm-count N (N = the dry run's "move" count), --r2-prefix (default cv_inbox);
  R2 env as strategies_export_bot.py (R2_BUCKET, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ENDPOINT|CLOUDFLARE_ACCOUNT_ID).
outputs: stdout plan counts only (never a key, member or email); with --execute: R2 copy, verify, then delete.

Evidence, per object under uk/ (no guessing):
  1. object header x-amz-meta-source-site (ie|uk), if a fetch recorded one; else
  2. the member in the key (uk/<CandidatePK|email>/<file>) looked up in --site-map.
  An object with neither (e.g. every uk/_unmatched/<hash> file) is "no_evidence" and is never moved.
  Conflicting evidence (header vs map) is "conflict" and is never moved.
--execute: copies each "move" object to ie/<same rest>, verifies the copy's size and ETag against the source
  (a destination already holding the same size+ETag is not re-copied: idempotent), and deletes the source only after
  every copy verified. Any failed verification aborts before the first delete. Exit 0 ok, 2 usage, 3 verify abort,
  5 transport. The text-signal classifier for uk/_unmatched/ is cv_inbox_site_classify.py (a different, heuristic tool).

Directive: directives/gtm_client_workflows/cv_inbox_site_classify.md ("Re-prefix by export evidence").
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import quote

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # env vars set by the shell work without it
    pass

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import strategies_export_bot as bot  # noqa: E402

SITES = ("ie", "uk")


def load_site_map(path: Path | None) -> dict[str, str]:
    if not path:
        return {}
    out: dict[str, str] = {}
    with path.open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            m = (row.get("member") or "").strip().lower()
            s = (row.get("site") or "").strip().lower()
            if m and s in SITES:
                out[m] = s
    return out


def classify(obj: dict, site_map: dict[str, str], header_site: str | None) -> str:
    """'move' (evidence says ie), 'stay' (evidence says uk), 'no_evidence' or 'conflict'."""
    parts = obj["rel"].split("/")
    member = parts[1].lower() if len(parts) >= 3 and parts[1] != "_unmatched" else None
    votes = {
        v for v in (header_site, site_map.get(member) if member else None) if v in SITES
    }
    if not votes:
        return "no_evidence"
    if len(votes) > 1:
        return "conflict"
    return "move" if votes == {"ie"} else "stay"


def header_site(r2: bot.R2, rel: str) -> str | None:
    r = r2._call("HEAD", rel)
    if r.status_code != 200:
        raise bot.TransportError(f"R2 HEAD HTTP {r.status_code}")
    return (r.headers.get("x-amz-meta-source-site") or "").lower() or None


def plan(
    r2: bot.R2, site_map: dict[str, str], use_headers: bool
) -> tuple[list[dict], Counter]:
    rows = r2.list_objects("uk/")
    labels: Counter = Counter()
    for o in rows:
        o["label"] = classify(
            o, site_map, header_site(r2, o["rel"]) if use_headers else None
        )
        labels[o["label"]] += 1
        labels[o["label"] + "_bytes"] += o["size"]
    return rows, labels


def execute(r2: bot.R2, rows: list[dict], confirm: int) -> int:
    moves = [o for o in rows if o["label"] == "move"]
    if len(moves) != confirm:
        print(
            f"ABORT: move count {len(moves)} != --confirm-count {confirm}; nothing changed"
        )
        return 2
    if not moves:
        print("nothing to move")
        return 0
    dst_of = lambda o: "ie/" + o["rel"][len("uk/") :]  # noqa: E731
    have = {o["rel"]: o for o in r2.list_objects("ie/")}
    conflicts = [
        o
        for o in moves
        if have.get(dst_of(o))
        and (have[dst_of(o)]["size"], have[dst_of(o)]["etag"]) != (o["size"], o["etag"])
    ]
    for o in conflicts:
        o["label"] = "conflict"  # differing ie/ object exists: never overwrite; staff resolve by hand
    moves = [o for o in moves if o["label"] == "move"]
    for o in moves:
        if have.get(dst_of(o)):
            continue  # already copied (re-run)
        src = quote(f"/{r2.bucket}/{o['key']}", safe="/~")
        r = r2._call("PUT", dst_of(o), b"", {"x-amz-copy-source": src})
        if r.status_code not in (200, 201):
            raise bot.TransportError(f"R2 COPY HTTP {r.status_code}")
    have = {o["rel"]: o for o in r2.list_objects("ie/")}
    bad = [
        o
        for o in moves
        if not (
            have.get(dst_of(o))
            and have[dst_of(o)]["size"] == o["size"]
            and have[dst_of(o)]["etag"] == o["etag"]
        )
    ]
    if bad:
        print(
            f"ABORT before delete: {len(bad)} copies failed size/ETag verification; sources untouched"
        )
        return 3
    for o in moves:
        r = r2._call("DELETE", o["rel"])
        if r.status_code not in (200, 204):
            raise bot.TransportError(f"R2 DELETE HTTP {r.status_code}")
    print(
        f"moved {len(moves)} objects uk/ -> ie/ (copied, verified, deleted); "
        f"{len(conflicts)} conflict(s) skipped (differing ie/ object exists)"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="uk/ -> ie/ re-prefix of R2 CVs by export evidence (dry run default)"
    )
    ap.add_argument(
        "--site-map", type=Path, help="CSV member,site from the Strategies export"
    )
    ap.add_argument(
        "--no-headers",
        action="store_true",
        help="skip the per-object x-amz-meta-source-site HEAD",
    )
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--confirm-count", type=int)
    ap.add_argument("--r2-prefix", default="cv_inbox")
    a = ap.parse_args(argv)
    if a.execute and a.confirm_count is None:
        ap.error(
            "--execute requires --confirm-count N (the move count from the dry run)"
        )
    out = bot.Out()
    try:
        r2 = bot.R2.from_env(a.r2_prefix, out)
        rows, labels = plan(r2, load_site_map(a.site_map), not a.no_headers)
        print(
            f"uk/ objects: {len(rows)}  "
            + "  ".join(
                f"{k}: {labels[k]} ({labels[k + '_bytes']} bytes)"
                for k in ("move", "stay", "no_evidence", "conflict")
            )
        )
        if not a.execute:
            print("dry run: nothing changed (add --execute --confirm-count <move>)")
            return 0
        return execute(r2, rows, a.confirm_count)
    except bot.Refusal as e:
        print(str(e))
        return 2
    except bot.TransportError as e:
        print(f"FAIL (transport): {e}")
        return 5


if __name__ == "__main__":
    sys.exit(main())
