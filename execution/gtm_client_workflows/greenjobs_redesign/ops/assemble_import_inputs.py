"""Switch day: assemble the importer inputs ($R/<site>_<name>.csv) from an export bot pull's manifest in R2.

description: The export bot (strategies_export_bot.py --live --r2) writes `<prefix>/<site>/<report>/<window>[@pull].csv`
  plus `<prefix>/manifest.json`; the importers and reconciles of CUTOVER_RUNBOOK rows 5, 6 and 9b read
  `$R/<site>_<name>.csv` (name map below: candidates -> registration). This script reads the manifest of each
  --prefix, takes every current (not superseded) entry per site and report, checks each file's sha256 against the
  manifest, and writes ONE CSV per site and report into the run folder (several windows are concatenated under the
  first window's header; a single window is copied byte for byte). A site/report with no entry fails loud (exit 3):
  a missing report is never silently an empty import.
  --changed-since PREFIX (repeatable; 9b catch-up): for reports with a stable id (recruiters ClientPK, candidates and
  profiles CandidatePK, jobs JobPK) keep only rows whose content differs from the LATEST earlier download of the
  same id across those prefixes' manifests (ordered by downloaded_at), plus ids never seen before. The full file is
  also written as `<site>_<name><suffix>_full.csv` (reconcile input). Reports without an id (applications, alerts)
  are never filtered. A registration (candidates) row is also kept when its CandidatePK is in this assembly's alerts
  rows or kept profile rows (accounts_import reads alerts and profile changes only for holders in --registration-csv).
  A row is dropped only when an identical copy of the same id was downloaded later than any
  other copy, i.e. what the earlier import applied. Pass EVERY pull that was imported (archive + Wednesday's delta
  in strategies_export/, then the 08:15 cut-off): a left-out pull can hide a revert to an older version (the row
  equals an older copy); the reconcile on the `_full` file is the backstop.
  Dry run by default: reads only the manifests (counts, no member data) and prints the plan. --execute downloads into
  --out-dir, which must be this run's $GJ_RUN_DIR (dpa_guard.py run), and needs the signed-DPA marker.
inputs: --prefix P (repeatable) | --from-dir DIR (offline: DIR/manifest.json + files; tests), --out-dir (default
  $GJ_RUN_DIR), --sites ie,uk, --reports (default all six), --suffix (e.g. _cu), --changed-since P (repeatable),
  --changed-since-dir DIR (offline), --execute; env R2_BUCKET, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY,
  R2_ENDPOINT|CLOUDFLARE_ACCOUNT_ID (R2 reads only).
outputs: the CSVs + `inputs<suffix>.json` (per file: source keys, sha256, rows in / kept; counts only) in --out-dir;
  stdout one line per file (counts only). Exit 0 ok, 2 usage/refusal, 3 data contract (missing report, sha256
  mismatch, header differs between windows), 5 R2 transport. Read-only on R2; spend 0.00.

Directive: directives/gtm_client_workflows/greenjobs_redesign.md ("Switch-day helpers").
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import sys
from pathlib import Path
from typing import Protocol

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import dpa_guard  # noqa: E402
import strategies_export_bot as bot  # noqa: E402  (R2 client, decode(), manifest layout)

NAMES = {  # export bot report key -> the importer file name the runbook's acct()/row5()/row6() read
    "recruiters": "recruiters",
    "candidates": "registration",
    "profiles": "profiles",
    "jobs": "jobs",
    "applications": "applications",
    "alerts": "alerts",
}
EXIT_OK, EXIT_USAGE, EXIT_DATA, EXIT_TRANSPORT = 0, 2, 3, 5
CONFIG = json.loads(bot.DEFAULT_CONFIG.read_text(encoding="utf-8"))


class Refusal(Exception):
    pass


class DataError(Exception):
    pass


class Source(Protocol):
    label: str

    def manifest(self) -> dict | None: ...

    def get(self, rel: str) -> bytes | None: ...


class R2Source:
    def __init__(self, prefix: str):
        self.label = prefix.strip("/")
        self.r2 = bot.R2.from_env(prefix, bot.Out())

    def manifest(self) -> dict | None:
        return self.r2.get_json("manifest.json")

    def get(self, rel: str) -> bytes | None:
        return self.r2.get_bytes(rel)


class DirSource:
    def __init__(self, path: str | Path):
        self.root = Path(path)
        self.label = str(path)

    def manifest(self) -> dict | None:
        p = self.root / "manifest.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None

    def get(self, rel: str) -> bytes | None:
        p = (self.root / rel).resolve()
        if not p.is_relative_to(self.root.resolve()):
            raise Refusal("manifest file path leaves the source folder")
        return p.read_bytes() if p.is_file() else None


def id_column(report: str) -> str | None:
    return CONFIG["reports"][report].get("id_column")


def active_entries(
    src: Source, sites: list[str], reports: list[str]
) -> list[tuple[Source, dict]]:
    m = src.manifest()
    if not m:
        raise Refusal(f"no manifest.json under {src.label}")
    return [
        (src, e)
        for e in m.get("entries", {}).values()
        if not e.get("superseded_by") and e["site"] in sites and e["report"] in reports
    ]


def fetch(src: Source, e: dict) -> bytes:
    body = src.get(e["file"])
    if body is None:
        raise DataError(
            f"{src.label}: {e['site']}/{e['report']} file listed in the manifest is missing"
        )
    if hashlib.sha256(body).hexdigest() != e["sha256"]:
        raise DataError(
            f"{src.label}: sha256 mismatch on a {e['site']} {e['report']} file"
        )
    return body


def parse(body: bytes) -> tuple[str, list[str], list[list[str]]]:
    """(delimiter, header, data rows) with the export bot's own decode and delimiter rule (check_csv)."""
    text = bot.decode(body)
    first = text.splitlines()[0] if text.strip() else ""
    delim = (
        max([",", ";", "\t", "|"], key=first.count)
        if any(c in first for c in ",;\t|")
        else ","
    )
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delim))
    if not rows:
        raise DataError("empty file (no header row)")
    return delim, rows[0], [r for r in rows[1:] if any(c.strip() for c in r)]


def row_key(header: list[str], row: list[str]) -> str:
    """Content hash by column NAME (order free, as the export bot's header check); blank names by position."""
    pairs = sorted(
        ((h.strip() or f"#col{i}"), row[i] if i < len(row) else "")
        for i, h in enumerate(header)
    )
    return hashlib.sha256(
        json.dumps(pairs, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def id_of(header: list[str], row: list[str], col: str) -> str | None:
    names = [h.strip() for h in header]
    if col not in names:
        return None
    i = names.index(col)
    return row[i].strip() if i < len(row) else None


def baseline(
    sources: list[Source], sites: list[str], reports: list[str]
) -> dict[tuple[str, str], dict[str, frozenset]]:
    """(site, report) -> {id: frozenset(row hashes of the LATEST download holding that id)}, ids only."""
    ents = [
        x
        for s in sources
        for x in active_entries(s, sites, [r for r in reports if id_column(r)])
    ]
    ents.sort(key=lambda x: x[1].get("downloaded_at") or "")
    out: dict[tuple[str, str], dict[str, frozenset]] = {}
    for src, e in ents:
        col = id_column(e["report"])
        _, header, rows = parse(fetch(src, e))
        per: dict[str, set] = {}
        for r in rows:
            k = id_of(header, r, col)
            if k:
                per.setdefault(k, set()).add(row_key(header, r))
        tgt = out.setdefault((e["site"], e["report"]), {})
        for k, v in per.items():
            tgt[k] = frozenset(
                v
            )  # a later download replaces the earlier copy of that id
    return out


def write_csv(path: Path, delim: str, header: list[str], rows: list[list[str]]) -> None:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, delimiter=delim, lineterminator="\r\n")
    w.writerow(header)
    w.writerows(rows)
    path.write_bytes(buf.getvalue().encode("utf-8"))


def assemble(
    sources: list[Source],
    out_dir: Path | None,
    sites: list[str],
    reports: list[str],
    suffix: str = "",
    since: list[Source] | None = None,
    execute: bool = False,
    say=print,
) -> dict:
    ents = [x for s in sources for x in active_entries(s, sites, reports)]
    plan: dict[tuple[str, str], list[tuple[Source, dict]]] = {}
    for src, e in ents:
        plan.setdefault((e["site"], e["report"]), []).append((src, e))
    missing = [f"{s}/{r}" for s in sites for r in reports if (s, r) not in plan]
    if missing:
        raise DataError(
            f"no current file for {', '.join(missing)} in {', '.join(x.label for x in sources)}"
        )
    base = baseline(since, sites, reports) if (since and execute) else {}
    index: dict = {
        "suffix": suffix,
        "sources": [x.label for x in sources],
        "changed_since": [x.label for x in since or []],
        "files": {},
    }
    # alerts and profiles first: their CandidatePKs are the registration rows the importers need beside them
    order = {"alerts": 0, "profiles": 1}
    companions: dict[str, set[str]] = {}
    for (site, rep), items in sorted(plan.items(), key=lambda kv: (kv[0][0], order.get(kv[0][1], 2), kv[0][1])):
        items.sort(
            key=lambda x: (x[1]["window_start"] or "", x[1].get("downloaded_at") or "")
        )
        name = f"{site}_{NAMES[rep]}{suffix}.csv"
        rows_manifest = sum(int(e.get("rows") or 0) for _, e in items)
        filt = bool(since) and id_column(rep) is not None
        rec = {
            "report": rep,
            "keys": [e["file"] for _, e in items],
            "sha256": [e["sha256"] for _, e in items],
            "rows_manifest": rows_manifest,
            "filtered": filt,
        }
        if not execute:
            say(
                f"plan {name}: {len(items)} file(s), {rows_manifest} rows in the manifest"
                + (" (changed rows only; full copy alongside)" if filt else "")
            )
            index["files"][name] = rec
            continue
        bodies = [fetch(src, e) for src, e in items]
        if len(bodies) == 1 and not filt:
            (out_dir / name).write_bytes(bodies[0])
            rec.update(rows_in=rows_manifest, rows_out=rows_manifest)
            if rep in order and since:
                _, h1, r1 = parse(bodies[0])
                companions.setdefault(site, set()).update(k for r in r1 if (k := id_of(h1, r, "CandidatePK")))
        else:
            delim, header, all_rows = None, None, []
            for b in bodies:
                d, h, rows = parse(b)
                if header is None:
                    delim, header = d, h
                elif [x.strip() for x in h] != [x.strip() for x in header]:
                    raise DataError(
                        f"{site}/{rep}: header differs between windows (same report, same server)"
                    )
                all_rows += rows
            kept = all_rows
            if filt:
                old = base.get((site, rep), {})
                col = id_column(rep)
                by_id: dict[str, list[list[str]]] = {}
                no_id: list[list[str]] = []
                for r in all_rows:
                    k = id_of(header, r, col)
                    (by_id.setdefault(k, []) if k else no_id).append(r)
                kept = list(
                    no_id
                )  # a row without its id is never dropped (the importer reports it)
                need = companions.get(site, set()) if rep == "candidates" else set()
                for k, rs in by_id.items():
                    if k in need or frozenset(row_key(header, r) for r in rs) != old.get(k):
                        kept += rs
                write_csv(
                    out_dir / f"{site}_{NAMES[rep]}{suffix}_full.csv",
                    delim,
                    header,
                    all_rows,
                )
            write_csv(out_dir / name, delim, header, kept)
            rec.update(rows_in=len(all_rows), rows_out=len(kept))
            if rep in order:
                companions.setdefault(site, set()).update(
                    k for r in kept if (k := id_of(header, r, "CandidatePK")))
        say(
            f"wrote {name}: {rec['rows_in']} rows in, {rec['rows_out']} kept"
            + (f" (+ {site}_{NAMES[rep]}{suffix}_full.csv)" if filt else "")
        )
        index["files"][name] = rec
    if execute:
        (out_dir / f"inputs{suffix}.json").write_text(
            json.dumps(index, indent=1), encoding="utf-8"
        )
    return index


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--prefix",
        action="append",
        default=[],
        help="R2 prefix of a bot pull (repeatable)",
    )
    ap.add_argument(
        "--from-dir", action="append", default=[], help="offline source folder (tests)"
    )
    ap.add_argument(
        "--changed-since",
        action="append",
        default=[],
        help="R2 prefix of an earlier imported pull",
    )
    ap.add_argument("--changed-since-dir", action="append", default=[])
    ap.add_argument("--out-dir", default=os.environ.get("GJ_RUN_DIR", ""))
    ap.add_argument("--sites", default="ie,uk")
    ap.add_argument("--reports", default=",".join(NAMES))
    ap.add_argument("--suffix", default="")
    ap.add_argument(
        "--execute",
        action="store_true",
        help="download and write (default: plan from the manifests)",
    )
    a = ap.parse_args(argv)
    try:
        sites = [s for s in a.sites.split(",") if s]
        reports = [r for r in a.reports.split(",") if r]
        if not sites or any(s not in ("ie", "uk") for s in sites):
            raise Refusal("--sites must be from ie,uk")
        if not reports or any(r not in NAMES for r in reports):
            raise Refusal(f"--reports must be from {','.join(NAMES)}")
        if a.suffix and not all(c.isalnum() or c in "_-" for c in a.suffix):
            raise Refusal("--suffix: letters, digits, '_' and '-' only")
        if not a.prefix and not a.from_dir:
            raise Refusal("give --prefix (R2) or --from-dir")
        out_dir = None
        if a.execute:
            if not a.out_dir:
                raise Refusal(
                    "refused: --execute writes member data: run inside `dpa_guard.py run --` ($GJ_RUN_DIR)"
                )
            out_dir = dpa_guard.require_run_path(
                a.out_dir, "--out-dir (importer inputs)"
            )
            out_dir.mkdir(parents=True, exist_ok=True)
            dpa_guard.require_dpa_signed()
        sources = [R2Source(p) for p in a.prefix] + [DirSource(d) for d in a.from_dir]
        since = [R2Source(p) for p in a.changed_since] + [
            DirSource(d) for d in a.changed_since_dir
        ]
        assemble(sources, out_dir, sites, reports, a.suffix, since, a.execute)
        if not a.execute:
            print(
                "dry run: manifests read only; add --execute inside the run folder to download"
            )
        return EXIT_OK
    except (Refusal, bot.Refusal, dpa_guard.DpaRefusal) as e:
        print(str(e), file=sys.stderr)
        return EXIT_USAGE
    except (DataError, bot.DataContractError) as e:
        print(f"DATA: {e}", file=sys.stderr)
        return EXIT_DATA
    except bot.TransportError as e:
        print(f"TRANSPORT: {e}", file=sys.stderr)
        return EXIT_TRANSPORT


if __name__ == "__main__":
    sys.exit(main())
