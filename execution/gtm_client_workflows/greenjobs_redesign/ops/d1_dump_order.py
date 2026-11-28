"""Reorder a D1 export dump so it replays cleanly into an empty D1 database.

description: `wrangler d1 export` writes each table (CREATE TABLE, then its
  INSERT rows) in sqlite_master order. A table rebuilt by a migration (GreenJobs
  `jobs`) comes after child tables that REFERENCES it, so replaying the dump into
  an empty D1 fails with `no such table: main.jobs` at the first child INSERT,
  even under `PRAGMA defer_foreign_keys=TRUE`. This script streams the dump
  (bounded memory: one statement at a time, each table spilled to its own temp
  file next to OUT) and writes: the leading PRAGMA(s); then every table in
  topological order of its FOREIGN KEY REFERENCES (parents first, ties in
  original order, self-references ignored), each CREATE TABLE immediately
  followed by its INSERTs; then sqlite_sequence statements; then every other
  statement (CREATE INDEX / TRIGGER / VIEW, anything else) in original order.
  Every input statement appears exactly once in the output; ordering an
  already ordered dump is byte-identical. Local file work only: no network.
inputs: --in DUMP.sql --out OUT.sql [--force]
outputs: OUT.sql (written to OUT.sql.tmp, then renamed); one JSON line on
  stdout {ok, statements_in, statements_out, pragmas, tables: {name: inserts},
  sqlite_sequence, other, missing_parents}; exit 0 ok, 1 parse or FK-cycle
  error, 2 usage (bad arguments, missing input, OUT exists without --force).
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import IO, Iterator

CHUNK = 1 << 20  # characters read per call; one statement is the memory bound
ENCODING = "utf-8"
ERRORS = "surrogateescape"  # round-trips any byte sequence unchanged


class DumpError(Exception):
    """Parse or ordering failure (exit 1)."""


# --------------------------------------------------------------------------- splitting


def split_statements(f: IO[str]) -> Iterator[str]:
    """Yield each statement of a SQL stream, including its terminating `;`.

    Tracks '...' strings ('' escape), "..." / `...` / [...] identifiers, and
    -- / /* */ comments outside them; a statement ends at `;` outside all of
    these, except inside a CREATE TRIGGER body (until `END;`). Text between statements (whitespace, comments) is attached to the
    following statement. A pure-comment/whitespace tail is yielded as-is
    without `;`; any other unterminated tail is a DumpError. Memory holds the
    current statement plus one read chunk.
    """
    buf = ""
    pos = 0  # scan position in buf
    start = 0  # start of the current statement in buf
    state = None  # None | "'" | '"' | "`" | "[" | "--" | "/*"
    closers = {"'": "'", '"': '"', "`": "`", "[": "]"}
    special = re.compile(r"[;'\"`\[\-/]")
    eof = False
    while True:
        if not eof and len(buf) - pos < 2:  # two-char tokens need one char of lookahead
            chunk = f.read(CHUNK)
            if chunk:
                buf = buf[start:] + chunk
                pos -= start
                start = 0
                continue
            eof = True
        n = len(buf)
        if pos >= n:
            break
        if state is None:
            m = special.search(buf, pos)
            if m is None:
                pos = n
                continue
            i = m.start()
            c = buf[i]
            if c in "-/" and i + 1 >= n and not eof:
                pos = i  # refill, then decide
                continue
            nxt = buf[i + 1] if i + 1 < n else ""
            if c == ";":
                if _open_trigger(buf, start, i):
                    pos = i + 1  # `;` inside a CREATE TRIGGER ... BEGIN ... END body
                    continue
                yield buf[start : i + 1]
                start = pos = i + 1
            elif c in closers:
                state, pos = c, i + 1
            elif c == "-" and nxt == "-":
                state, pos = "--", i + 2
            elif c == "/" and nxt == "*":
                state, pos = "/*", i + 2
            else:
                pos = i + 1
        elif state == "--":
            j = buf.find("\n", pos)
            if j < 0:
                pos = n
            else:
                state, pos = None, j + 1
        elif state == "/*":
            j = buf.find("*/", pos)
            if j < 0:
                pos = (
                    n if eof else max(pos, n - 1)
                )  # keep a trailing '*' for the next chunk
            else:
                state, pos = None, j + 2
        else:
            close = closers[state]
            j = buf.find(close, pos)
            if j < 0:
                pos = n
            elif close != "]" and j + 1 >= n and not eof:
                pos = j  # a doubled-quote escape may straddle the chunk edge
            elif close != "]" and j + 1 < n and buf[j + 1] == close:
                pos = j + 2  # '' / "" / `` escape
            else:
                state, pos = None, j + 1
    tail = buf[start:]
    if tail.strip():
        if state in closers:
            raise DumpError(f"unterminated {state} quote at end of dump")
        if _strip_comments(tail).strip():
            raise DumpError(
                f"unterminated statement at end of dump: {tail.strip()[:120]!r}"
            )
        yield tail  # comment-only tail


# --------------------------------------------------------------------------- tokenising

_TOKEN = re.compile(
    r"""\s+|--[^\n]*(?:\n|$)|/\*.*?(?:\*/|$)|'(?:[^']|'')*'?|"(?:[^"]|"")*"?|`(?:[^`]|``)*`?|\[[^\]]*\]?|[A-Za-z_][A-Za-z0-9_$]*|.""",
    re.DOTALL,
)


_END_TAIL = re.compile(r"\bEND\s*$", re.IGNORECASE)


def _open_trigger(buf: str, start: int, semi: int) -> bool:
    """True when the statement buf[start:semi] is a CREATE TRIGGER not yet closed by `END`.

    Same rule as sqlite3_complete(): a trigger body ends at `END ;`. Cheap for
    the millions of INSERT rows: only statements whose text starts with CREATE
    (or a comment) are tokenised.
    """
    head = buf[start : start + 256].lstrip()
    if head[:6].upper() != "CREATE" and not head.startswith(("--", "/*")):
        return False
    words = [
        v.upper()
        for k, v in tokens(buf[start : min(semi, start + 4096)])[:4]
        if k == "word"
    ]
    if words[:1] != ["CREATE"] or "TRIGGER" not in words[1:3]:
        return False
    return _END_TAIL.search(buf, start, semi) is None


def _strip_comments(text: str) -> str:
    return "".join(t for t in _TOKEN.findall(text) if not t.startswith(("--", "/*")))


def tokens(text: str) -> list[tuple[str, str]]:
    """(kind, value) tokens, comments and whitespace dropped. kind: word|ident|string|punct."""
    out: list[tuple[str, str]] = []
    for t in _TOKEN.findall(text):
        if t.isspace() or t.startswith(("--", "/*")):
            continue
        if t[0] == "'":
            out.append(("string", t))
        elif t[0] in '"`':
            out.append(("ident", t[1:-1].replace(t[0] * 2, t[0])))
        elif t[0] == "[":
            out.append(("ident", t[1:-1]))
        elif t[0].isalpha() or t[0] == "_":
            out.append(("word", t))
        else:
            out.append(("punct", t))
    return out


def _name_at(toks: list[tuple[str, str]], i: int) -> tuple[str | None, int]:
    """Read `[schema.]name` at toks[i]; return (lower-case name, next index)."""
    if i >= len(toks) or toks[i][0] not in ("word", "ident"):
        return None, i
    name, i = toks[i][1], i + 1
    if (
        i + 1 < len(toks)
        and toks[i] == ("punct", ".")
        and toks[i + 1][0] in ("word", "ident")
    ):
        name, i = toks[i + 1][1], i + 2
    return name.lower(), i


def classify(stmt: str) -> tuple[str, str | None]:
    """Return (kind, table): kind in pragma|create_table|insert|sqlite_sequence|other."""
    head = tokens(stmt[:4096])
    words = [v.upper() if k == "word" else v for k, v in head[:8]]
    if not words:
        return "other", None
    if words[0] == "PRAGMA":
        return "pragma", None
    if words[0] == "CREATE":
        i = 1
        if i < len(words) and words[i] in ("TEMP", "TEMPORARY"):
            i += 1
        if i < len(words) and words[i] == "TABLE":
            i += 1
            if words[i : i + 3] == ["IF", "NOT", "EXISTS"]:
                i += 3
            name, _ = _name_at(head, i)
            if name is None:
                raise DumpError(f"cannot read table name: {stmt.strip()[:120]!r}")
            if name == "sqlite_sequence":
                return "sqlite_sequence", name
            return "create_table", name
        return "other", None
    if words[0] in ("INSERT", "REPLACE"):
        i = 1
        while i < len(words) and words[i] != "INTO":
            i += 1
        name, _ = _name_at(head, i + 1)
        if name == "sqlite_sequence":
            return "sqlite_sequence", name
        return ("insert", name) if name else ("other", None)
    if words[0] in ("DELETE", "UPDATE"):
        i = 2 if words[0] == "DELETE" and len(words) > 1 and words[1] == "FROM" else 1
        name, _ = _name_at(head, i)
        if name == "sqlite_sequence":
            return "sqlite_sequence", name
    return "other", None


def references(create_sql: str) -> list[str]:
    """Lower-case parent table names named after REFERENCES in a CREATE TABLE."""
    toks = tokens(create_sql)
    out: list[str] = []
    for i, (k, v) in enumerate(toks):
        if k == "word" and v.upper() == "REFERENCES":
            name, _ = _name_at(toks, i + 1)
            if name and name not in out:
                out.append(name)
    return out


# --------------------------------------------------------------------------- ordering


def topo_order(tables: list[str], deps: dict[str, list[str]]) -> list[str]:
    """Stable topological sort: parents first, ties broken by original position."""
    index = {t: n for n, t in enumerate(tables)}
    parents = {t: {p for p in deps.get(t, []) if p in index and p != t} for t in tables}
    done: set[str] = set()
    order: list[str] = []
    remaining = list(tables)
    while remaining:
        ready = next((t for t in remaining if parents[t] <= done), None)
        if ready is None:
            raise DumpError(
                "foreign-key cycle between tables: "
                + " -> ".join(_find_cycle(remaining, parents))
            )
        order.append(ready)
        done.add(ready)
        remaining.remove(ready)
    return order


def _find_cycle(nodes: list[str], parents: dict[str, set[str]]) -> list[str]:
    left = set(nodes)
    path: list[str] = []
    cur = nodes[0]
    while cur not in path:
        path.append(cur)
        cur = min(p for p in parents[cur] if p in left)
    return path[path.index(cur) :] + [cur]


# --------------------------------------------------------------------------- main work


def reorder(src: Path, dst: Path) -> dict:
    """Write the reordered dump to dst; return the summary dict."""
    with (
        tempfile.TemporaryDirectory(prefix="d1_dump_order_", dir=dst.parent) as tmp,
        contextlib.ExitStack() as open_spills,
    ):
        tmpdir = Path(tmp)
        spills: dict[str, IO[str]] = {}
        counts: dict[str, int] = {}  # statements per spill group
        inserts: dict[str, int] = {}
        creates: dict[str, str] = {}
        table_seen: list[str] = []  # tables in first-appearance order of their CREATE
        insert_only: list[str] = []
        stats = {"in": 0, "pragmas": 0, "sqlite_sequence": 0, "other": 0}
        tail = ""
        leading = True

        def spill(group: str, text: str) -> None:
            fh = spills.get(group)
            if fh is None:
                fh = spills[group] = open_spills.enter_context(
                    open(
                        tmpdir / f"{len(spills):04d}.sql",
                        "w",
                        encoding=ENCODING,
                        errors=ERRORS,
                        newline="",
                    )
                )
            fh.write(text.strip() + "\n")
            counts[group] = counts.get(group, 0) + 1

        with open(src, encoding=ENCODING, errors=ERRORS, newline="") as f:
            for stmt in split_statements(f):
                if not _strip_comments(stmt).strip():
                    tail = stmt  # comment-only tail, kept verbatim at the end
                    continue
                stats["in"] += 1
                kind, table = classify(stmt)
                if kind == "pragma" and leading:
                    stats["pragmas"] += 1
                    spill("\0pragma", stmt)
                    continue
                leading = False
                if kind == "create_table":
                    if table in creates:
                        raise DumpError(f"table {table} is created twice")
                    creates[table] = stmt
                    table_seen.append(table)
                    spill("\0create:" + table, stmt)
                elif kind == "insert":
                    inserts[table] = inserts.get(table, 0) + 1
                    if table not in table_seen and table not in insert_only:
                        insert_only.append(table)
                    spill("\0rows:" + table, stmt)
                elif kind == "sqlite_sequence":
                    stats["sqlite_sequence"] += 1
                    spill("\0seq", stmt)
                else:
                    stats["other"] += 1
                    spill("\0other", stmt)
        for fh in spills.values():
            fh.flush()

        # An INSERT into a table the dump never creates cannot replay: fail loud.
        orphan = [t for t in insert_only if t not in creates]
        if orphan:
            raise DumpError(
                "INSERT into table(s) with no CREATE TABLE in the dump: "
                + ", ".join(orphan)
            )

        deps = {t: references(creates[t]) for t in table_seen}
        missing = sorted(
            {p for t in table_seen for p in deps[t] if p not in creates and p != t}
        )
        order = topo_order(table_seen, deps)

        groups = ["\0pragma"]
        for t in order:
            groups += ["\0create:" + t, "\0rows:" + t]
        groups += ["\0seq", "\0other"]
        out_count = 0
        with open(dst, "w", encoding=ENCODING, errors=ERRORS, newline="") as out:
            for g in groups:
                fh = spills.get(g)
                if fh is None:
                    continue
                with open(
                    fh.name, encoding=ENCODING, errors=ERRORS, newline=""
                ) as part:
                    while True:
                        block = part.read(CHUNK)
                        if not block:
                            break
                        out.write(block)
                out_count += counts[g]
            if tail:
                out.write(tail.strip() + "\n")
    if out_count != stats["in"]:
        raise DumpError(f"statement count mismatch: in {stats['in']} out {out_count}")
    return {
        "ok": True,
        "statements_in": stats["in"],
        "statements_out": out_count,
        "pragmas": stats["pragmas"],
        "tables": {t: inserts.get(t, 0) for t in order},
        "sqlite_sequence": stats["sqlite_sequence"],
        "other": stats["other"],
        "missing_parents": missing,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Reorder a D1 export so it replays into an empty D1."
    )
    ap.add_argument(
        "--in", dest="src", required=True, type=Path, help="D1 export dump (.sql)"
    )
    ap.add_argument(
        "--out", dest="dst", required=True, type=Path, help="reordered dump to write"
    )
    ap.add_argument("--force", action="store_true", help="overwrite OUT if it exists")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    src: Path = args.src
    dst: Path = args.dst
    if not src.is_file():
        print(json.dumps({"ok": False, "error": f"input not found: {src}"}))
        return 2
    if dst.exists() and not args.force:
        print(json.dumps({"ok": False, "error": f"output exists (use --force): {dst}"}))
        return 2
    if dst.resolve() == src.resolve():
        print(json.dumps({"ok": False, "error": "--out must differ from --in"}))
        return 2
    tmp = dst.with_name(dst.name + ".tmp")
    try:
        summary = reorder(src, tmp)
    except DumpError as e:
        tmp.unlink(missing_ok=True)
        print(json.dumps({"ok": False, "error": str(e)}))
        return 1
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(dst)
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
