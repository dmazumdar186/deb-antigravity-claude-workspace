"""Strategies FULL database export -> GreenJobs D1: schema discovery gate + jobs / applications / files / answers / history.

description: Reads the full database export Strategies was asked for (DATA_INVENTORY_2026-11-21 section 3): a
  directory of CSV files (one per table, file stem = table name) or one SQL dump (CREATE TABLE + INSERT, MSSQL or
  MySQL quoting). Step 1, schema discovery: lists every table and column with a verdict (mapped / ignored /
  preserved_verbatim / archived / unmapped_empty / UNMAPPED_DATA) from strategies_full_export_mapping.json, checks the
  stated row counts per table, and FAILS (exit 3) on any unmapped table or column that holds data, so nothing is
  silently dropped (operator ruling 2026-11-22: zero data loss). Step 2 (only when discovery passes): jobs and
  applications go through strategies_import.py's own validator (REAL header names + the dump's aliases), every job
  and every application, no retention, every source row verbatim (migration 0009); filter questions / answers, job
  history and application files are emitted too. Files: each one is checked against the Strategies manifest (path,
  record id, size, sha256) and the downloaded file (--files-dir); a verified file gets an R2 key and a line in the
  upload plan, an unverified one keeps its reference with no key (reconcile_jobs.py counts it missing).
  Offline: no network, no D1 call, no upload. Output never carries a cell value (names, counts, ids only).
inputs: --site ie|uk, --export DIR|FILE.sql (outside the repo, or tests/**/fixtures/), --dialect auto|mssql|mysql,
  --row-counts FILE (CSV table,rows: Strategies' stated counts), --manifest FILE (CSV or JSON), --files-dir DIR,
  --as-of YYYY-MM-DD, --discover (step 1 only), --emit-sql FILE, --upload-plan-out FILE, --report-out FILE,
  --mapping-full, --mapping, --taxonomy
outputs: stdout JSON summary; --emit-sql and --upload-plan-out (member data: only inside $GJ_RUN_DIR, dpa_guard.py;
  upload plan JSON: local path -> R2 key, for `npx wrangler@4 r2 object put`), --report-out (no PII)
exit codes: 0 ok, 2 usage / parse error, 3 gate failure (discovery)
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import strategies_import as si  # noqa: E402

EXIT_OK, EXIT_USAGE, EXIT_GATE = 0, 2, 3
DEFAULT_FULL_MAPPING = HERE / "strategies_full_export_mapping.json"
PROFILE_FIELDS = HERE / "platform_worker" / "src" / "accounts" / "profile_fields.json"
REPORT_ENTITIES = ("jobs", "applications")
OTHER_ENTITIES = (
    "application_files",
    "filter_questions",
    "application_answers",
    "job_history",
    "company_profiles",
)
# E15 (migration 0011): an import never overwrites a staff edit; only for an employer the Recruiters import created.
EMPLOYER_PROFILE_UPSERT = """INSERT INTO employer_profiles (employer_id, profile_text, source, updated_at)
SELECT ?1, ?2, 'import', ?3 WHERE EXISTS (SELECT 1 FROM employers WHERE id = ?1)
ON CONFLICT (employer_id) DO UPDATE SET profile_text = excluded.profile_text, updated_at = excluded.updated_at
  WHERE employer_profiles.source = 'import' AND employer_profiles.profile_text IS NOT excluded.profile_text"""
PROFILE_MAX = 20000
FILE_EXT = {"pdf", "doc", "docx", "rtf", "txt", "odt", "jpg", "jpeg", "png", "gif"}
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "doc": "application/msword",
    "rtf": "application/rtf",
    "txt": "text/plain",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "odt": "application/vnd.oasis.opendocument.text",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "gif": "image/gif",
}
MANIFEST_COLS = {
    "path": ["path", "file", "filepath", "file_path", "filename"],
    "record_id": ["record_id", "recordid", "record", "id", "owner_id", "ownerid"],
    "record_type": ["record_type", "recordtype", "type", "table", "entity", "kind"],
    "size": ["size", "bytes", "filesize", "size_bytes"],
    "sha256": ["sha256", "sha-256", "checksum", "hash"],
}
APP_RECORD_TYPES = {"application", "applications", "jobapplication", "jobapplications"}


def tkey(name: str) -> str:
    """Table key: schema prefix and quoting dropped, case / punctuation ignored (dbo.[Jobs] = jobs)."""
    return si.norm_header(re.split(r"\.", name.strip())[-1].strip('[]`"'))


@dataclass
class Table:
    name: str
    columns: list[str]
    rows: list[list[str | None]] = field(default_factory=list)

    def cells(self) -> list[list[str]]:
        return [["" if v is None else v for v in r] for r in self.rows]


# --------------------------------------------------------------------------- reading the export


def _within(p: Path, root: Path) -> bool:
    try:
        p.relative_to(root)
        return True
    except ValueError:
        return False


def check_export_path(raw: str) -> Path:
    p = Path(raw).expanduser().resolve()
    if not p.exists():
        raise si.UsageError(f"export not found: {Path(raw).name}")
    if _within(p, si.REPO_ROOT):
        parts = p.relative_to(si.REPO_ROOT).parts
        if not (parts and parts[0] == "tests" and "fixtures" in parts[1:]):
            raise si.UsageError(
                "refused: the export holds PII and must live outside the git repo "
                "(only tests/**/fixtures/ is allowed inside it)"
            )
    return si.check_member_input(p, "--export (member data)")


def _token_re(mysql: bool) -> re.Pattern:
    s = r"[Nn]?'(?:[^'\\]|\\.|'')*'" if mysql else r"[Nn]?'(?:[^']|'')*'"
    return re.compile(
        rf"(?P<ws>\s+)|(?P<lc>--[^\n]*)|(?P<bc>/\*.*?\*/)|(?P<str>{s})|(?P<bq>`(?:[^`]|``)*`)|(?P<br>\[(?:[^\]]|\]\])*\])"
        rf"|(?P<dq>\"(?:[^\"]|\"\")*\")|(?P<hex>0[xX][0-9A-Fa-f]*)|(?P<num>[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"
        rf"|(?P<word>[A-Za-z_][A-Za-z0-9_$#@]*)|(?P<p>\S)",
        re.S,
    )


MYSQL_ESC = {"n": "\n", "t": "\t", "r": "\r", "0": "\x00", "b": "\b", "Z": "\x1a"}


def _unquote(raw: str, mysql: bool) -> str:
    body = raw[1:] if raw[:1] in "Nn" else raw
    body = body[1:-1].replace("''", "'")
    if mysql:
        body = re.sub(r"\\(.)", lambda m: MYSQL_ESC.get(m.group(1), m.group(1)), body)
    return body


def tokens(text: str, mysql: bool) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for m in _token_re(mysql).finditer(text):
        k = m.lastgroup
        v = m.group(0)
        if k in ("ws", "lc", "bc"):
            continue
        if k == "str":
            out.append(("str", _unquote(v, mysql)))
        elif k in ("bq", "br", "dq"):
            q = {"bq": "``", "br": "]]", "dq": '""'}[k]
            out.append(("id", v[1:-1].replace(q, q[0])))
        elif k in ("num", "hex"):
            out.append(("num", v))
        elif k == "word":
            out.append(("word", v))
        else:
            if v in ("'", "`", '"', "["):
                raise si.UsageError("SQL dump: unterminated quote")
            out.append(("p", v))
    return out


CONSTRAINT_WORDS = {
    "constraint",
    "primary",
    "key",
    "unique",
    "index",
    "foreign",
    "check",
    "fulltext",
    "spatial",
}


def parse_sql_dump(text: str, dialect: str = "auto") -> dict[str, Table]:
    mysql = dialect == "mysql" or (
        dialect == "auto" and ("`" in text[:200000] or "ENGINE=" in text[:200000])
    )
    toks = tokens(text, mysql)
    n = len(toks)
    tables: dict[str, Table] = {}

    def word(i, w):
        return i < n and toks[i][0] == "word" and toks[i][1].lower() == w

    def read_name(i):
        parts = []
        while i < n and toks[i][0] in ("id", "word"):
            parts.append(toks[i][1])
            i += 1
            if i < n and toks[i] == ("p", "."):
                i += 1
                continue
            break
        if not parts:
            raise si.UsageError("SQL dump: table name expected")
        return parts[-1], i

    def table_for(name):
        k = tkey(name)
        if k not in tables:
            tables[k] = Table(name, [])
        return tables[k]

    i = 0
    while i < n:
        if word(i, "create") and word(i + 1, "table"):
            i += 2
            if word(i, "if") and word(i + 1, "not") and word(i + 2, "exists"):
                i += 3
            name, i = read_name(i)
            t = table_for(name)
            if i >= n or toks[i] != ("p", "("):
                continue
            depth, i, first = 1, i + 1, True
            while i < n and depth:
                kind, v = toks[i]
                if kind == "p" and v == "(":
                    depth += 1
                elif kind == "p" and v == ")":
                    depth -= 1
                elif kind == "p" and v == "," and depth == 1:
                    first = True
                    i += 1
                    continue
                elif first and depth == 1 and kind in ("id", "word"):
                    if (
                        not (kind == "word" and v.lower() in CONSTRAINT_WORDS)
                        and v not in t.columns
                    ):
                        t.columns.append(v)
                    first = False
                else:
                    first = False
                i += 1
            continue
        if word(i, "insert"):
            i += 1
            if word(i, "into"):
                i += 1
            name, i = read_name(i)
            t = table_for(name)
            cols = None
            if i < n and toks[i] == ("p", "("):
                cols, i = [], i + 1
                while i < n and toks[i] != ("p", ")"):
                    if toks[i][0] in ("id", "word"):
                        cols.append(toks[i][1])
                    i += 1
                i += 1
            if not word(i, "values"):
                raise si.UsageError(
                    f"SQL dump: INSERT INTO {name}: only INSERT ... VALUES is supported"
                )
            i += 1
            if cols is None:
                if not t.columns:
                    raise si.UsageError(
                        f"SQL dump: INSERT INTO {name} has no column list and no CREATE TABLE"
                    )
                cols = list(t.columns)
            for c in cols:
                if c not in t.columns:
                    t.columns.append(c)
                    for r in t.rows:
                        r.append(None)
            pos = [t.columns.index(c) for c in cols]
            while i < n and toks[i] == ("p", "("):
                i += 1
                vals: list[str | None] = []
                while i < n and toks[i] != ("p", ")"):
                    kind, v = toks[i]
                    if kind == "p" and v == ",":
                        i += 1
                        continue
                    if kind in ("str", "num"):
                        vals.append(v)
                    elif kind == "word" and v.lower() == "null":
                        vals.append(None)
                    elif kind == "word" and v.lower() in ("true", "false"):
                        vals.append("1" if v.lower() == "true" else "0")
                    else:
                        raise si.UsageError(
                            f"SQL dump: INSERT INTO {name}: unsupported value expression "
                            f"(token kind {kind}); export plain literals"
                        )
                    i += 1
                i += 1
                if len(vals) != len(cols):
                    raise si.UsageError(
                        f"SQL dump: INSERT INTO {name}: {len(vals)} values for {len(cols)} columns"
                    )
                row: list[str | None] = [None] * len(t.columns)
                for p_, v in zip(pos, vals):
                    row[p_] = v
                t.rows.append(row)
                if i < n and toks[i] == ("p", ","):
                    i += 1
            continue
        i += 1
    return tables


def load_export(path: Path, dialect: str = "auto") -> dict[str, Table]:
    if path.is_dir():
        tables: dict[str, Table] = {}
        files = sorted(
            p
            for p in path.iterdir()
            if p.is_file() and p.suffix.lower() in (".csv", ".tsv", ".txt")
        )
        if not files:
            raise si.UsageError("export directory holds no .csv files")
        for f in files:
            data = si.read_csv(f)
            k = tkey(f.stem)
            if k in tables:
                raise si.UsageError(f"two export files name the same table: {f.name}")
            tables[k] = Table(
                f.stem, list(data["header"]), [list(c) for _, c in data["rows"]]
            )
        return tables
    if path.suffix.lower() == ".sql":
        raw = path.read_bytes()
        if len(raw) > 4 * si.MAX_FILE_BYTES:
            raise si.UsageError(
                "SQL dump larger than 800 MB: export CSV per table instead"
            )
        text, _, _ = si.decode_bytes(raw, path.name)
        return parse_sql_dump(text.replace("\x00", ""), dialect)
    raise si.UsageError("--export must be a directory of CSV files or a .sql dump")


def load_row_counts(path: Path) -> dict[str, int]:
    data = si.read_csv(path)
    hdr = [si.norm_header(h) for h in data["header"]]
    try:
        ti = next(i for i, h in enumerate(hdr) if h in ("table", "tablename", "name"))
        ci = next(
            i for i, h in enumerate(hdr) if h in ("rows", "rowcount", "count", "n")
        )
    except StopIteration as e:
        raise si.UsageError("--row-counts needs columns 'table' and 'rows'") from e
    out = {}
    for _, cells in data["rows"]:
        try:
            out[tkey(cells[ti])] = int(re.sub(r"[ ,]", "", cells[ci]))
        except (ValueError, IndexError) as e:
            raise si.UsageError("--row-counts: a row count is not an integer") from e
    return out


# --------------------------------------------------------------------------- mapping


def load_full_mapping(path: Path) -> dict:
    try:
        m = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise si.UsageError(f"full-export mapping unreadable: {e}") from e
    ents = m.get("entities") or {}
    for e in REPORT_ENTITIES + OTHER_ENTITIES:
        if e not in ents or not ents[e].get("tables"):
            raise si.UsageError(f"full-export mapping: entity '{e}' needs 'tables'")
    for e in OTHER_ENTITIES:
        cols = ents[e].get("columns") or {}
        if not all(r in cols for r in ents[e].get("required", [])):
            raise si.UsageError(
                f"full-export mapping: {e}.required names an unknown column"
            )
    return m


def merged_report_mapping(smap: dict, fmap: dict) -> dict:
    """strategies_mapping.json + the dump's own aliases (field_aliases) and columns the reports lack (extra_fields)."""
    m = copy.deepcopy(smap)
    for ent in REPORT_ENTITIES:
        e = fmap["entities"][ent]
        rep = m["reports"][e["report"]]
        for f, al in (e.get("field_aliases") or {}).items():
            if f not in rep["fields"]:
                raise si.UsageError(
                    f"full-export mapping: {ent}.field_aliases names unknown field {f}"
                )
            have = {si.norm_header(a) for a in rep["fields"][f]["aliases"]}
            rep["fields"][f]["aliases"] += [
                a for a in al if si.norm_header(a) not in have
            ]
        for f, spec in (e.get("extra_fields") or {}).items():
            if f not in rep["fields"]:
                if spec.get("type") not in si.TYPES or not spec.get("aliases"):
                    raise si.UsageError(
                        f"full-export mapping: {ent}.extra_fields.{f} needs a type and aliases"
                    )
                rep["fields"][f] = spec
    return m


def owned_known_columns(smap: dict) -> set[str]:
    names: set[str] = set()
    for rep in smap["reports"].values():
        for f in rep["fields"].values():
            names |= {si.norm_header(a) for a in f["aliases"]}
        names |= {si.norm_header(h) for h in rep.get("ignored_headers", [])}
    try:
        pf = json.loads(PROFILE_FIELDS.read_text(encoding="utf-8"))
        for f in pf.get("fields", []):
            for k in ("registration", "profiles"):
                names |= {si.norm_header(h) for h in f.get(k) or []}
        for hs in (pf.get("identity") or {}).values():
            names |= {si.norm_header(h) for h in hs}
    except (
        OSError,
        json.JSONDecodeError,
    ) as e:  # advice-only: a missing file just leaves those columns unmapped
        print(
            f"warning: profile_fields.json unreadable ({e}); owned-table columns may show as unmapped",
            file=sys.stderr,
        )
    try:
        import accounts_import as ai  # noqa: PLC0415

        for spec in getattr(ai, "SAVED_JOBS_SPEC", {}).get("fields", {}).values():
            names |= {si.norm_header(a) for a in spec.get("aliases", [])}
        # migration 0010: credit history, saved-candidate folders, newsletter recipients, suppression (accounts_import)
        names |= {
            si.norm_header(a) for a in getattr(ai, "owned_aliases", lambda: set())()
        }
    except ImportError as e:  # same: advice only
        print(f"warning: accounts_import not importable ({e})", file=sys.stderr)
    return names


def _ai_owned_tables() -> list[str]:
    """Tables accounts_import.py imports since migration 0010 (credit history, CV folders, newsletter recipients)."""
    try:
        import accounts_import as ai  # noqa: PLC0415

        return list(getattr(ai, "OWNED_TABLES", []))
    except (
        ImportError
    ) as e:  # advice only: those tables then show as unmapped (a loud gate failure, never a loss)
        print(f"warning: accounts_import not importable ({e})", file=sys.stderr)
        return []


def entity_columns(ent: str, fmap: dict, merged: dict) -> tuple[set[str], set[str]]:
    """(mapped column keys, ignored column keys) for an entity's table."""
    e = fmap["entities"][ent]
    if ent in REPORT_ENTITIES:
        rep = merged["reports"][e["report"]]
        mapped = {
            si.norm_header(a) for f in rep["fields"].values() for a in f["aliases"]
        }
        return mapped, {si.norm_header(h) for h in rep.get("ignored_headers", [])}
    return {si.norm_header(a) for al in e["columns"].values() for a in al}, set()


def client_profile_columns(fmap: dict, table_key: str) -> set[str]:
    """E15: profile-text columns that count as mapped on a Clients table (the importer reads them into employer_profiles)."""
    cp = fmap["entities"].get("company_profiles") or {}
    if table_key not in {tkey(t) for t in cp.get("client_tables", [])}:
        return set()
    return {si.norm_header(c) for c in cp.get("profile_columns_on_clients", [])}


def profile_text(s: str | None) -> str | None:
    """Plain text of a profile cell: tags dropped, entities decoded, whitespace tidied, capped at PROFILE_MAX."""
    if not s:
        return None
    import html as _html  # noqa: PLC0415

    t = re.sub(r"(?i)<\s*(br|/p|/div|/li)\b[^>]*>", "\n", s)
    t = _html.unescape(re.sub(r"<[^>]*>", " ", t))
    t = "\n".join(re.sub(r"[ \t\u00a0]+", " ", ln).strip() for ln in t.splitlines())
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t[:PROFILE_MAX] or None


def col_index(t: Table, aliases: list[str]) -> int | None:
    keys = [si.norm_header(c) for c in t.columns]
    for a in aliases:
        k = si.norm_header(a)
        if k in keys:
            return keys.index(k)
    return None


# --------------------------------------------------------------------------- step 1: discovery


def discover(
    tables: dict[str, Table],
    fmap: dict,
    smap: dict,
    merged: dict,
    row_counts: dict[str, int] | None,
) -> dict:
    ent_by_key = {
        tkey(t): ent for ent, e in fmap["entities"].items() for t in e["tables"]
    }
    owned = {tkey(t) for t in (fmap.get("owned_elsewhere") or {}).get("tables", [])}
    owned |= {tkey(t) for t in _ai_owned_tables()}
    arch = fmap.get("archive_ok") or {}
    arch_tables = {tkey(t): r for t, r in (arch.get("tables") or {}).items()}
    arch_cols = {
        tkey(t): {si.norm_header(c): r for c, r in cols.items()}
        for t, cols in (arch.get("columns") or {}).items()
    }
    owned_cols = owned_known_columns(smap)
    failures: list[dict] = []
    out_tables = []
    entity_tables: dict[str, list[str]] = {}
    for k, t in sorted(tables.items()):
        ent = ent_by_key.get(k)
        role = ent or (
            "owned_elsewhere"
            if k in owned
            else "archived" if k in arch_tables else "unmapped"
        )
        if ent:
            entity_tables.setdefault(ent, []).append(t.name)
            mapped, ignored = entity_columns(ent, fmap, merged)
            verbatim = {
                si.norm_header(c)
                for c in fmap["entities"][ent].get("preserved_verbatim", [])
            }
        elif role == "owned_elsewhere":
            mapped, ignored, verbatim = owned_cols | client_profile_columns(fmap, k), set(), set()
        else:
            mapped, ignored, verbatim = set(), set(), set()
        cols = []
        data_rows = 0
        for ci, c in enumerate(t.columns):
            nonempty = sum(
                1
                for r in t.rows
                if ci < len(r) and r[ci] is not None and str(r[ci]).strip() != ""
            )
            ck = si.norm_header(c)
            if role == "archived" or ck in arch_cols.get(k, {}):
                verdict = "archived"
            elif ck in mapped:
                verdict = "mapped"
            elif ck in ignored:
                verdict = "ignored"  # a real header deliberately not typed: kept verbatim in strategies_source_rows
            elif ck in verbatim:
                verdict = "preserved_verbatim"
            elif nonempty == 0:
                verdict = "unmapped_empty"
            else:
                verdict = "UNMAPPED_DATA"
            data_rows = max(data_rows, nonempty)
            cols.append(
                {"column": si.show_header(c), "verdict": verdict, "non_empty": nonempty}
            )
            if verdict == "UNMAPPED_DATA" and role != "unmapped":
                failures.append(
                    {
                        "table": t.name,
                        "column": si.show_header(c),
                        "reason": "unmapped_column_with_data",
                        "non_empty": nonempty,
                        "role": role,
                    }
                )
        if role == "unmapped" and t.rows:
            failures.append(
                {
                    "table": t.name,
                    "column": None,
                    "reason": "unmapped_table_with_data",
                    "rows": len(t.rows),
                }
            )
        if ent in OTHER_ENTITIES:
            for r in fmap["entities"][ent].get("required", []):
                if col_index(t, fmap["entities"][ent]["columns"][r]) is None:
                    failures.append(
                        {
                            "table": t.name,
                            "column": r,
                            "reason": "required_column_missing",
                        }
                    )
        if ent in REPORT_ENTITIES:
            rep = merged["reports"][fmap["entities"][ent]["report"]]
            _, missing, _ = si.match_headers(rep, t.columns)
            for f in missing:
                failures.append(
                    {"table": t.name, "column": f, "reason": "required_column_missing"}
                )
        out_tables.append(
            {"table": t.name, "role": role, "rows": len(t.rows), "columns": cols}
        )
    for ent, names in entity_tables.items():
        if len(names) > 1:
            failures.append(
                {
                    "table": ", ".join(names),
                    "column": None,
                    "reason": "ambiguous_entity",
                    "entity": ent,
                }
            )
    counts = None
    if row_counts is not None:
        counts = []
        for k, stated in sorted(row_counts.items()):
            got = len(tables[k].rows) if k in tables else None
            counts.append({"table": k, "stated": stated, "read": got})
            if got is None:
                failures.append(
                    {
                        "table": k,
                        "column": None,
                        "reason": "table_missing_from_export",
                        "stated": stated,
                    }
                )
            elif got != stated:
                failures.append(
                    {
                        "table": k,
                        "column": None,
                        "reason": "row_count_mismatch",
                        "stated": stated,
                        "read": got,
                    }
                )
        for k, t in tables.items():
            if k not in row_counts:
                failures.append(
                    {
                        "table": t.name,
                        "column": None,
                        "reason": "table_not_in_stated_counts",
                    }
                )
    return {
        "tables": out_tables,
        "row_counts": counts,
        "entities_found": entity_tables,
        "failures": failures,
        "pass": not failures,
        "unmapped_data_columns": sum(
            1 for f in failures if f["reason"] == "unmapped_column_with_data"
        ),
        "unmapped_tables": sum(
            1 for f in failures if f["reason"] == "unmapped_table_with_data"
        ),
    }


# --------------------------------------------------------------------------- step 2: build


def table_loader(t: Table):
    """A strategies_import.process() loader serving one dump table in the read_csv() shape."""

    def load(_path):
        cells = t.cells()
        digest = hashlib.sha256(
            si.cjson([t.columns, cells]).encode("utf-8")
        ).hexdigest()
        return {
            "sha256": digest,
            "encoding": "dump",
            "delimiter": None,
            "header": list(t.columns),
            "rows": [(i + 2, r) for i, r in enumerate(cells)],
            "nul_removed": 0,
        }

    return load


def _norm_path(p: str) -> str:
    return re.sub(r"/+", "/", p.strip().replace("\\", "/")).lstrip("/")


def load_manifest(path: Path) -> list[dict]:
    """Strategies file manifest: path, record id, (record type), size, sha256. CSV or JSON (list or {"files": [...]})."""
    raw = path.read_bytes()
    text, _, _ = si.decode_bytes(raw, path.name)
    if path.suffix.lower() == ".json":
        try:
            d = json.loads(text)
        except json.JSONDecodeError as e:
            raise si.UsageError(f"--manifest: bad JSON: {e}") from e
        rows = d.get("files") if isinstance(d, dict) else d
        if not isinstance(rows, list):
            raise si.UsageError('--manifest JSON must be a list or {"files": [...]}')
        recs = [
            {si.norm_header(k): ("" if v is None else str(v)) for k, v in r.items()}
            for r in rows
            if isinstance(r, dict)
        ]
    else:
        data = si.read_csv(path)
        hdr = [si.norm_header(h) for h in data["header"]]
        recs = [dict(zip(hdr, c)) for _, c in data["rows"]]
    out = []
    for r in recs:

        def get(k):
            for a in MANIFEST_COLS[k]:
                v = r.get(si.norm_header(a))
                if v not in (None, ""):
                    return str(v).strip()
            return None

        p = get("path")
        if not p:
            raise si.UsageError("--manifest: a line has no path")
        sha = (get("sha256") or "").lower()
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise si.UsageError("--manifest: a line has no valid sha256")
        try:
            size = int(get("size") or "")
        except ValueError as e:
            raise si.UsageError("--manifest: a line has no integer size") from e
        out.append(
            {
                "path": _norm_path(p),
                "record_id": get("record_id"),
                "record_type": (get("record_type") or "").lower(),
                "size": size,
                "sha256": sha,
            }
        )
    return out


def file_kind(v: str | None, path: str) -> str:
    s = f"{v or ''} {path}".lower()
    if "cover" in s:
        return "cover"
    if re.search(r"\b(cv|resume|curriculum)|/cv|cv[_./-]", s):
        return "cv"
    return "attachment"


def check_local(
    files_dir: Path | None, rel: str, want_sha: str | None, want_size: int | None
) -> tuple[str, dict]:
    if files_dir is None:
        return "files_dir_not_given", {}
    if not rel or ".." in rel.split("/") or ":" in rel:
        return "unsafe_path", {}
    p = (files_dir / rel).resolve()
    if not p.is_relative_to(files_dir.resolve()):
        return "unsafe_path", {}
    if not p.is_file():
        return "missing_local", {}
    h = hashlib.sha256()
    size = 0
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
            size += len(chunk)
    got = {"sha256": h.hexdigest(), "bytes": size, "local": str(p)}
    if want_sha is None:
        return "not_in_manifest", got
    if got["sha256"] != want_sha:
        return "sha_mismatch", got
    if want_size is not None and size != want_size:
        return "size_mismatch", got
    return "ok", got


def store_key_for(
    site: str, app_id: str, kind: str, sha: str, name: str | None
) -> tuple[str, str]:
    ext = (name or "").rsplit(".", 1)[-1].lower() if name and "." in name else "bin"
    ext = ext if ext in FILE_EXT else "bin"
    aid = hashlib.sha256(app_id.encode("utf-8")).hexdigest()[:24]
    return f"applications/{site}/{aid}/{kind}-{sha[:16]}.{ext}", CONTENT_TYPES.get(
        ext, "application/octet-stream"
    )


def clean_text(s: str | None, max_len: int) -> str | None:
    if s is None:
        return None
    s = si.CONTROL_RE.sub("", s).strip()
    return s[:max_len] if s else None


def _src(
    entity: str,
    table: Table,
    row: list[str],
    id_aliases: list[str],
    target: str | None,
    disposition: str,
) -> dict:
    raw = si.raw_row(table.columns, row)
    ix = col_index(table, id_aliases)
    sid = (
        row[ix].strip()
        if ix is not None and row[ix].strip()
        else "row-" + si.row_sha(raw)[:32]
    )
    return {
        "entity": entity,
        "table": table.name,
        "source_id": sid[:80],
        "target_id": target,
        "disposition": disposition,
        "raw": raw,
    }


def build_all(
    tables: dict[str, Table],
    fmap: dict,
    merged: dict,
    site: str,
    as_of: date,
    files_dir: Path | None,
    manifest: list[dict] | None,
    taxonomy: str | None,
) -> dict:
    """Everything the full export says should be in D1 for one site (also reconcile_jobs.py's expectation)."""
    by_ent: dict[str, Table] = {}
    for ent, e in fmap["entities"].items():
        for t in e["tables"]:
            if tkey(t) in tables:
                by_ent.setdefault(ent, tables[tkey(t)])
    out: dict = {
        "jobs": None,
        "applications": None,
        "questions": [],
        "answers": [],
        "files": [],
        "events": [],
        "source_rows": [],
        "profiles": [],
        "manifest_other_records": 0,
    }
    jobs_ids: set[str] = set()
    if "jobs" in by_ent:
        t = by_ent["jobs"]
        ctx = si.Ctx(
            site=site,
            report="jobs",
            as_of=as_of,
            cutoff_iso="0000",
            date_formats=merged["date_formats"],
            taxonomy_path=taxonomy,
        )
        res = si.process(
            "jobs",
            [Path(t.name)],
            merged,
            ctx,
            {"expect_site_tag": None, "policy": None},
            set(),
            loader=table_loader(t),
        )
        if site == "ie":
            si.apply_sterling_rule(res["records"], {})
        res["source_table"], res["ctx"] = t.name, ctx
        out["jobs"] = res
        jobs_ids = {r["source_id"] for r in res["records"]}
    job_d1 = {sid: si.stable_id(site, sid) for sid in jobs_ids}
    apps_by_sid: dict[str, dict] = {}
    if "applications" in by_ent:
        t = by_ent["applications"]
        ctx = si.Ctx(
            site=site,
            report="applications",
            as_of=as_of,
            cutoff_iso="0000",
            date_formats=merged["date_formats"],
        )
        res = si.process(
            "applications",
            [Path(t.name)],
            merged,
            ctx,
            {"expect_site_tag": None, "policy": None, "job_ids": jobs_ids},
            set(),
            loader=table_loader(t),
        )
        res["source_table"], res["ctx"] = t.name, ctx
        out["applications"] = res
        apps_by_sid = {r["source_id"]: r for r in res["records"] if r.get("source_id")}
    fe = fmap["entities"]
    questions: dict[str, dict] = {}
    if "filter_questions" in by_ent:
        t, cols = by_ent["filter_questions"], fe["filter_questions"]["columns"]
        ix = {k: col_index(t, al) for k, al in cols.items()}
        for row in t.cells():
            g = lambda k: (
                row[ix[k]].strip()
                if ix.get(k) is not None and row[ix[k]].strip()
                else None
            )  # noqa: E731
            qid, job = g("question_id"), g("job_id")
            target = job_d1.get(job) if job else None
            questions[qid or ""] = {
                "question": clean_text(g("question"), 2000) or "",
                "position": g("position"),
            }
            out["source_rows"].append(
                _src(
                    "job_question",
                    t,
                    row,
                    cols["question_id"],
                    target,
                    (
                        "imported"
                        if (qid and (target or not job))
                        else (
                            "rejected:orphan_job"
                            if qid
                            else "rejected:missing_question_id"
                        )
                    ),
                )
            )
    if "application_answers" in by_ent:
        t, cols = by_ent["application_answers"], fe["application_answers"]["columns"]
        ix = {k: col_index(t, al) for k, al in cols.items()}
        for n, row in enumerate(t.cells()):
            g = lambda k: (
                row[ix[k]].strip()
                if ix.get(k) is not None and row[ix[k]].strip()
                else None
            )  # noqa: E731
            app = apps_by_sid.get(g("application_id") or "")
            ans = (
                si.CONTROL_RE.sub("", row[ix["answer"]]).strip()
                if ix.get("answer") is not None
                else ""
            )
            qid = g("question_id")
            qkey = (qid or g("answer_id") or f"row-{n + 1}")[:80]
            q = (
                clean_text(g("question"), 2000)
                or (questions.get(qid or "", {}).get("question"))
                or ""
            )
            pos_raw = g("position") or (questions.get(qid or "", {}).get("position"))
            pos = int(pos_raw) if pos_raw and re.fullmatch(r"-?\d{1,6}", pos_raw) else 0
            if app is None:
                disp = "rejected:orphan_application"
            elif len(ans) > 20000:
                disp = "rejected:too_long"
            else:
                disp = "imported"
                out["answers"].append(
                    {
                        "application_id": app["id"],
                        "question_key": qkey,
                        "position": pos,
                        "question": q,
                        "answer": ans,
                    }
                )
            out["source_rows"].append(
                _src(
                    "application_answer",
                    t,
                    row,
                    cols["answer_id"],
                    app["id"] if app else None,
                    disp,
                )
            )
    man_by_path = {m["path"].lower(): m for m in (manifest or [])}
    used_paths: set[str] = set()

    def add_file(
        app: dict,
        kind: str,
        path: str,
        name: str | None,
        tbl_sha: str | None,
        tbl_size: int | None,
    ):
        m = man_by_path.get(path.lower())
        want_sha = m["sha256"] if m else None
        want_size = m["size"] if m else None
        status, got = check_local(files_dir, path, want_sha, want_size)
        if m and tbl_sha and tbl_sha.lower() != m["sha256"]:
            status = "source_sha_conflict"  # the files table and the manifest disagree: never guess which is right
        if m and tbl_size is not None and tbl_size != m["size"] and status == "ok":
            status = "source_size_conflict"
        sha = want_sha or got.get("sha256")
        key, ctype = (
            store_key_for(site, app["id"], kind, sha, name or path)
            if status == "ok"
            else (None, None)
        )
        if status != "ok":
            ext = (
                (name or path).rsplit(".", 1)[-1].lower()
                if "." in (name or path)
                else "bin"
            )
            ctype = CONTENT_TYPES.get(ext, "application/octet-stream")
        out["files"].append(
            {
                "application_id": app["id"],
                "kind": kind,
                "source_path": path[:500],
                "file_name": (name or path.rsplit("/", 1)[-1])[:255],
                "store_key": key,
                "bytes": want_size if want_size is not None else got.get("bytes"),
                "sha256": sha,
                "content_type": ctype,
                "status": status,
                "local": got.get("local"),
            }
        )
        used_paths.add(path.lower())

    if "application_files" in by_ent:
        t, cols = by_ent["application_files"], fe["application_files"]["columns"]
        ix = {k: col_index(t, al) for k, al in cols.items()}
        for row in t.cells():
            g = lambda k: (
                row[ix[k]].strip()
                if ix.get(k) is not None and row[ix[k]].strip()
                else None
            )  # noqa: E731
            app = apps_by_sid.get(g("application_id") or "")
            path = _norm_path(g("path") or "")
            size_raw = g("size")
            size = (
                int(size_raw)
                if size_raw and re.fullmatch(r"\d{1,15}", size_raw)
                else None
            )
            disp = "imported"
            if app is None:
                disp = "rejected:orphan_application"
            elif not path:
                disp = "rejected:missing_path"
            else:
                add_file(
                    app,
                    file_kind(g("kind"), path),
                    path,
                    clean_text(g("file_name"), 255),
                    g("sha256"),
                    size,
                )
            out["source_rows"].append(
                _src(
                    "application_file",
                    t,
                    row,
                    cols["file_id"],
                    app["id"] if app else None,
                    disp,
                )
            )
    for m in manifest or []:
        if m["path"].lower() in used_paths:
            continue
        if m["record_type"] in APP_RECORD_TYPES:
            app = apps_by_sid.get(m["record_id"] or "")
            if app is not None:
                add_file(app, file_kind(None, m["path"]), m["path"], None, None, None)
            else:
                out["files"].append(
                    {
                        "application_id": None,
                        "kind": "attachment",
                        "source_path": m["path"],
                        "file_name": None,
                        "store_key": None,
                        "bytes": m["size"],
                        "sha256": m["sha256"],
                        "content_type": None,
                        "status": "orphan_application",
                        "local": None,
                    }
                )
        else:
            out[
                "manifest_other_records"
            ] += 1  # member CVs, logos ...: accounts_import / brand capture
    if "job_history" in by_ent:
        t, cols = by_ent["job_history"], fe["job_history"]["columns"]
        ix = {k: col_index(t, al) for k, al in cols.items()}
        for row in t.cells():
            g = lambda k: (
                row[ix[k]].strip()
                if ix.get(k) is not None and row[ix[k]].strip()
                else None
            )  # noqa: E731
            job = job_d1.get(g("job_id") or "")
            action = clean_text(g("action"), 40)
            actor = clean_text(g("actor"), 200)
            at = (
                si.parse_date(g("at") or "", merged["date_formats"])
                if g("at")
                else None
            )
            if job is None:
                disp = "rejected:orphan_job"
            elif not action:
                disp = "rejected:missing_action"
            else:
                disp = "imported"
                eid = (
                    si.stable_id(site, f"jh-{g('event_id')}")
                    if g("event_id")
                    else si.job_event_id(site, job, action, at, actor)
                )
                detail = {
                    k: v
                    for k, v in (
                        ("detail", clean_text(g("detail"), 4000)),
                        ("at_raw", g("at") if g("at") and not at else None),
                    )
                    if v
                }
                out["events"].append(
                    {
                        "id": eid,
                        "job_id": job,
                        "action": action,
                        "actor": actor,
                        "at": at,
                        "detail": detail,
                    }
                )
            out["source_rows"].append(
                _src("job_event", t, row, cols["event_id"], job, disp)
            )
    out["profiles"] = company_profiles(tables, fmap, site)
    return out


def company_profiles(tables: dict[str, Table], fmap: dict, site: str) -> list[dict]:
    """E15: {employer_id, text} per client, from the profiles table and / or a profile column on the Clients table.
    A later non-empty text for the same employer wins (the Clients column is read last)."""
    cp = fmap["entities"].get("company_profiles") or {}
    found: dict[str, str] = {}
    sources: list[tuple[Table, list[str], list[str]]] = []
    for name in cp.get("tables", []):
        if tkey(name) in tables:
            sources.append((tables[tkey(name)], cp["columns"]["employer_id"], cp["columns"]["profile_text"]))
            break
    for name in cp.get("client_tables", []):
        if tkey(name) in tables:
            sources.append((tables[tkey(name)], cp.get("client_id", []), cp.get("profile_columns_on_clients", [])))
            break
    for t, id_al, txt_al in sources:
        ii, ti = col_index(t, id_al), col_index(t, txt_al)
        if ii is None or ti is None:
            continue
        for row in t.cells():
            cid = row[ii].strip() if ii < len(row) else ""
            text = profile_text(row[ti] if ti < len(row) else None)
            if cid and text:
                found[si.stable_id(site, cid)] = text
    return [{"employer_id": k, "text": v} for k, v in sorted(found.items())]


def emit_all(site: str, built: dict, now: str) -> str:
    templates = si.load_upserts(si.DEFAULT_UPSERTS)
    t3 = si.load_named(si.DEFAULT_UPSERTS_0003)
    t8 = si.load_named(si.DEFAULT_UPSERTS_0009)
    parts = [
        f"-- GreenJobs Strategies FULL export import: site={site} generated={now}. Contains PII: never commit.",
        "-- Apply AFTER recruiters + accounts (strategies_import.py --report accounts), with migrations 0001..0009 applied:",
        "--   npx wrangler@4 d1 execute greenjobs --remote --file=THIS_FILE",
    ]
    if built["jobs"] is not None:
        parts.append(si.emit_sql("jobs", site, built["jobs"], templates, now, True, t3))
    if built["applications"] is not None:
        parts.append(
            si.emit_sql("applications", site, built["applications"], templates, now)
        )
    lines = [
        "-- filter questions / answers, application files, job history (migration 0009)"
    ]
    for s in built["source_rows"]:
        lines.append(
            si.render(
                t8["source_row_upsert"],
                [
                    site,
                    s["table"],
                    s["source_id"],
                    s["entity"],
                    s["target_id"],
                    s["disposition"],
                    si.row_sha(s["raw"]),
                    si.raw_json(s["raw"]),
                    now,
                ],
            )
        )
    for a in built["answers"]:
        lines.append(
            si.render(
                t8["application_answer_upsert"],
                [
                    a["application_id"],
                    a["question_key"],
                    a["position"],
                    a["question"],
                    a["answer"],
                    now,
                ],
            )
        )
    for f in built["files"]:
        if f["application_id"] is None:
            continue
        lines.append(
            si.render(
                t8["application_file_upsert"],
                [
                    f["application_id"],
                    f["kind"],
                    f["source_path"],
                    f["file_name"],
                    f["store_key"],
                    f["bytes"],
                    f["sha256"],
                    f["content_type"],
                    now,
                ],
            )
        )
    for e in built["events"]:
        lines.append(
            si.render(
                t8["job_history_insert"],
                [
                    e["id"],
                    site,
                    e["job_id"],
                    e["action"],
                    e["actor"],
                    e["at"],
                    si.cjson(e["detail"]),
                    now,
                ],
            )
        )
    if built.get("profiles"):
        lines.append("-- company profile text (E15, migration 0011)")
        for pr in built["profiles"]:
            lines.append(si.render(EMPLOYER_PROFILE_UPSERT, [pr["employer_id"], pr["text"], now]))
    parts.append("\n".join(lines) + "\n")
    return "\n".join(parts)


def summarize(built: dict) -> dict:
    def res(r):
        if r is None:
            return None
        return {
            "records": len(r["records"]),
            "held": len(r["held"]),
            "rejected": len(r["ctx"].rejects),
            "reject_reasons": _count(x["reason"] for x in r["ctx"].rejects),
            "live": sum(1 for x in r["records"] if x.get("status") == "live"),
        }

    return {
        "jobs": res(built["jobs"]),
        "applications": res(built["applications"]),
        "answers": len(built["answers"]),
        "files": _count(f["status"] for f in built["files"]),
        "events": len(built["events"]),
        "profiles": len(built.get("profiles") or []),
        "source_rows_other": _count(s["disposition"] for s in built["source_rows"]),
        "manifest_other_records": built["manifest_other_records"],
    }


def _count(it) -> dict[str, int]:
    out: dict[str, int] = {}
    for k in it:
        out[k] = out.get(k, 0) + 1
    return out


def upload_plan(built: dict) -> dict:
    return {
        "bucket": "greenjobs-cvs",
        "command": "npx wrangler@4 r2 object put greenjobs-cvs/<store_key> --file <local> "
        "--content-type <content_type> --remote",
        "files": [
            {
                "store_key": f["store_key"],
                "local": f["local"],
                "content_type": f["content_type"],
                "sha256": f["sha256"],
                "bytes": f["bytes"],
            }
            for f in built["files"]
            if f["store_key"]
        ],
    }


# --------------------------------------------------------------------------- CLI


def prepare(args) -> tuple[dict[str, Table], dict, dict, dict, date]:
    if not args.site:
        raise si.UsageError("--site is required")
    exp = check_export_path(args.export)
    smap = si.load_mapping(Path(args.mapping))
    fmap = load_full_mapping(Path(args.mapping_full))
    merged = merged_report_mapping(smap, fmap)
    as_of = (
        date.fromisoformat(args.as_of)
        if args.as_of
        else datetime.now(timezone.utc).date()
    )
    return load_export(exp, args.dialect), smap, fmap, merged, as_of


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Strategies full DB export -> D1 (discovery gate; offline; dry run by default)"
    )
    ap.add_argument("--site", choices=["ie", "uk"])
    ap.add_argument(
        "--export",
        required=True,
        help="directory of CSV (one per table) or a .sql dump",
    )
    ap.add_argument("--dialect", choices=["auto", "mssql", "mysql"], default="auto")
    ap.add_argument(
        "--row-counts",
        help="CSV table,rows: the row counts Strategies states per table",
    )
    ap.add_argument(
        "--manifest",
        help="Strategies file manifest (path, record id, size, sha256): CSV or JSON",
    )
    ap.add_argument(
        "--files-dir",
        help="where the exported files were downloaded (manifest paths are relative to it)",
    )
    ap.add_argument(
        "--as-of", help="YYYY-MM-DD (default today UTC): decides live vs closed"
    )
    ap.add_argument(
        "--discover",
        action="store_true",
        help="step 1 only: list tables/columns and run the gate",
    )
    ap.add_argument("--emit-sql")
    ap.add_argument("--upload-plan-out")
    ap.add_argument("--report-out")
    ap.add_argument("--taxonomy")
    ap.add_argument("--mapping", default=str(si.DEFAULT_MAPPING))
    ap.add_argument("--mapping-full", default=str(DEFAULT_FULL_MAPPING))
    return ap


def run(args) -> tuple[int, dict]:
    tables, smap, fmap, merged, as_of = prepare(args)
    counts = (
        load_row_counts(si.check_input(args.row_counts)) if args.row_counts else None
    )
    disc = discover(tables, fmap, smap, merged, counts)
    summary: dict = {
        "tool": "strategies_full_import",
        "site": args.site,
        "as_of": as_of.isoformat(),
        "discovery": disc,
        "sql_written": False,
    }
    outs = [Path(p).resolve() for p in (args.emit_sql, args.upload_plan_out) if p]
    src = [Path(args.export).expanduser().resolve()]  # synthetic fixture export -> no member data
    sql_out = si.check_output(args.emit_sql, False, src, member_data=True) if args.emit_sql else None
    plan_out = (
        si.check_output(args.upload_plan_out, False, src, member_data=True)
        if args.upload_plan_out
        else None
    )
    rep_out = si.check_output(args.report_out, True, outs) if args.report_out else None
    if not disc["pass"]:
        summary.update(status="gate_failed", exit_code=EXIT_GATE)
    elif args.discover:
        summary.update(status="ok", exit_code=EXIT_OK)
    else:
        manifest = (
            load_manifest(si.check_input(args.manifest)) if args.manifest else None
        )
        files_dir = (
            Path(args.files_dir).expanduser().resolve() if args.files_dir else None
        )
        if files_dir is not None and not files_dir.is_dir():
            raise si.UsageError("--files-dir is not a directory")
        if files_dir is not None:
            si.check_member_input(files_dir, "--files-dir (CV and application files)")
        built = build_all(
            tables, fmap, merged, args.site, as_of, files_dir, manifest, args.taxonomy
        )
        summary["built"] = summarize(built)
        summary.update(status="ok", exit_code=EXIT_OK)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if sql_out:
            si.atomic_write(sql_out, emit_all(args.site, built, now))
            summary["sql_written"] = True
        if plan_out:
            si.atomic_write(plan_out, json.dumps(upload_plan(built), indent=2) + "\n")
    if rep_out:
        si.atomic_write(
            rep_out, json.dumps(summary, indent=2, ensure_ascii=False) + "\n"
        )
    return summary["exit_code"], summary


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        code, summary = run(args)
    except si.UsageError as e:
        print(
            json.dumps(
                {
                    "tool": "strategies_full_import",
                    "status": "error",
                    "exit_code": EXIT_USAGE,
                    "error": si.dpa_guard.scrub(str(e)),
                }
            )
        )
        return EXIT_USAGE
    print(si.dpa_guard.scrub(json.dumps(summary, indent=2, ensure_ascii=False)))
    return code


if __name__ == "__main__":
    sys.exit(main())
