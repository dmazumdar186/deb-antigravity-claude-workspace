"""Shared parts of the two approved production clean-ups (cv_duplicate_cleanup.py, test_data_cleanup.py).

description: A small Cloudflare REST client that is read-only unless it is built with live=True, spaces its D1 calls,
  retries 429 only on what is safe to repeat, and stops on any other unexpected answer; plus the "is a backup or a
  release running" check, an owner-only state folder, an append-only ledger and a one-run-at-a-time lock.
inputs: env GREENJOBS_CF_TOKEN (Cloudflare), `gh` signed in (Actions run status)
outputs: none (library)
Why not strategies_cv_link.CF: it rotates several tokens, has no D1 spacing, no delete and no read-only mode.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import quote

ACCOUNT = "6b0991735e0b119bf486ac8a99291402"
DB_ID = "80afd052-3b92-419e-8ad9-b5b3d8fc445b"
REPO = Path(__file__).resolve().parents[4]
STATE = REPO / ".tmp" / "greenjobs_ops"  # git-ignored
WORKFLOWS = ("greenjobs_backup.yml", "greenjobs_promote.yml")
D1_GAP = 6.5  # seconds between production D1 calls
TRIES = 8
READ_ONLY = re.compile(r"^\s*SELECT\b", re.I)


class Stop(RuntimeError):
    """An unexpected answer or a failed check: nothing more is done. A re-run continues from the ledger."""


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def digest(keys: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(sorted(keys)).encode()).hexdigest()


def http(method: str, url: str, headers: dict, params: dict | None, body: Any) -> tuple[int, dict, bytes]:
    import requests  # lazy: the tests need no HTTP package

    if not hasattr(http, "session"):
        http.session = requests.Session()
    r = http.session.request(method, url, headers=headers, params=params, json=body, timeout=120)
    return r.status_code, dict(r.headers), r.content


class Cf:
    def __init__(self, live: bool = False, transport: Callable = http, sleep: Callable = time.sleep,
                 clock: Callable = time.monotonic, token: str | None = None) -> None:
        self.live, self.transport, self.sleep, self.clock = live, transport, sleep, clock
        self.token = token or os.environ.get("GREENJOBS_CF_TOKEN", "")
        if not self.token:
            raise SystemExit("GREENJOBS_CF_TOKEN is not set")
        self.base = f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}"
        self._last_d1 = float("-inf")
        self.calls = 0

    def _call(self, method: str, path: str, params: dict | None = None, body: Any = None, safe: bool = True,
              ok: tuple = (200,)) -> tuple[int, bytes]:
        """429 (not carried out) is retried for every call; 5xx and network errors only for reads (safe=True)."""
        for i in range(TRIES):
            try:
                code, headers, content = self.transport(
                    method, self.base + path, {"Authorization": "Bearer " + self.token}, params, body)
            except OSError as e:  # requests' exceptions are OSErrors
                if not safe:
                    raise Stop(f"{method} network error {type(e).__name__}; outcome unknown") from None
                code, headers, content = 599, {}, b""
            self.calls += 1
            if code in ok:
                return code, content
            if code == 429 or (safe and code >= 500):
                wait = str(headers.get("Retry-After") or headers.get("retry-after") or "")
                self.sleep(min(300, int(wait) if wait.isdigit() else 5 * 2**i))
                continue
            raise Stop(f"{method} answered HTTP {code}")  # never the body: it can carry data
        raise Stop(f"{method} still refused after {TRIES} tries")

    @staticmethod
    def _json(content: bytes) -> dict:
        try:
            j = json.loads(content)
        except ValueError:
            raise Stop("answer is not JSON") from None
        if not isinstance(j, dict) or j.get("success") is not True:
            raise Stop("answer without success=true")
        return j

    # ---- D1 ----
    def _d1(self, sql: str, params: list | None, safe: bool) -> list[dict]:
        gap = D1_GAP - (self.clock() - self._last_d1)
        if gap > 0:
            self.sleep(gap)
        try:
            _, c = self._call("POST", f"/d1/database/{DB_ID}/query", body={"sql": sql, "params": params or []}, safe=safe)
        finally:
            self._last_d1 = self.clock()
        res = self._json(c).get("result")
        if not isinstance(res, list) or not res or not all(x.get("success", True) for x in res):
            raise Stop("D1 answer without a result")
        return res

    def select(self, sql: str, params: list | None = None) -> list[dict]:
        if not READ_ONLY.match(sql) or ";" in sql:
            raise Stop("select() takes one SELECT only")
        rows = self._d1(sql, params, True)[0].get("results")
        if not isinstance(rows, list):
            raise Stop("D1 answer without rows")
        return rows

    def select_in(self, sql: str, ids: list[str], extra: list | None = None, size: int = 90) -> list[dict]:
        """`sql` holds {in}; D1 takes at most 100 parameters."""
        out: list[dict] = []
        for i in range(0, len(ids), size):
            part = ids[i : i + size]
            out += self.select(sql.replace("{in}", ",".join("?" * len(part))), part + (extra or []))
        return out

    def write(self, statements: list[str]) -> list[int]:
        """Several statements in one D1 call (D1 runs them as one batch). Returns the changed-row count of each."""
        if not self.live:
            raise Stop("dry run: a write was attempted")
        res = self._d1(";\n".join(statements), None, False)
        if len(res) != len(statements):
            raise Stop("D1 answered a different number of results than statements")
        return [int((r.get("meta") or {}).get("changes") or 0) for r in res]

    # ---- R2 ----
    def list(self, bucket: str, prefix: str) -> dict[str, dict]:
        out: dict[str, dict] = {}
        cursor, seen = None, set()
        while True:
            p = {"prefix": prefix, "per_page": 1000, **({"cursor": cursor} if cursor else {})}
            j = self._json(self._call("GET", f"/r2/buckets/{bucket}/objects", params=p)[1])
            rows, info = j.get("result"), j.get("result_info") or {}
            if not isinstance(rows, list):
                raise Stop("R2 listing without a result")
            for o in rows:
                if not o["key"].startswith(prefix):
                    raise Stop("R2 listing returned a key outside the prefix")
                out[o["key"]] = {"size": int(o["size"]), "etag": o.get("etag"), "modified": o.get("last_modified") or "",
                                 "sha256": (o.get("custom_metadata") or {}).get("sha256")}
            truncated = str(info.get("is_truncated", False)).lower() == "true"
            cursor = info.get("cursor")
            if not truncated:
                return out
            if not cursor or cursor in seen:
                raise Stop("R2 listing is cut short without a new cursor")
            seen.add(cursor)

    def get(self, bucket: str, key: str) -> bytes:
        return self._call("GET", f"/r2/buckets/{bucket}/objects/{quote(key, safe='/:')}")[1]

    def delete(self, bucket: str, key: str) -> None:
        if not self.live:
            raise Stop("dry run: a delete was attempted")
        self._json(self._call("DELETE", f"/r2/buckets/{bucket}/objects/{quote(key, safe='/:')}", safe=False)[1])


def active_runs(run: Callable = subprocess.run) -> list[str]:
    """Backup or release runs that have not finished. Unknown counts as active: raises Stop."""
    out = []
    for wf in WORKFLOWS:
        try:
            r = run(["gh", "run", "list", "--workflow", wf, "-L", "20", "--json", "status,databaseId"],
                    capture_output=True, text=True, timeout=60, cwd=REPO)
            rows = json.loads(r.stdout) if r.returncode == 0 else None
        except (OSError, ValueError, subprocess.TimeoutExpired):
            rows = None
        if not isinstance(rows, list) or not rows:
            raise Stop(f"cannot tell whether {wf} is running")
        out += [f"{wf} run {x['databaseId']}" for x in rows if x.get("status") != "completed"]
    return out


def refuse_if_active(check: Callable[[], list[str]]) -> None:
    busy = check()
    if busy:
        raise Stop("a backup or release run is active: " + ", ".join(busy))


# ---- owner-only state ----
def private_dir(p: Path) -> Path:
    os.umask(0o077)
    p.mkdir(parents=True, exist_ok=True)
    p.chmod(0o700)
    return p


def save_json(p: Path, data: Any) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)


class Ledger:
    """Append-only JSON lines, flushed to disk before the next step."""

    def __init__(self, path: Path) -> None:
        self.path, self.rows = path, []
        if path.exists():
            for line in path.read_text().splitlines():
                try:
                    self.rows.append(json.loads(line))
                except ValueError:
                    continue  # a line cut off by a crash: its step is checked again live

    def add(self, **row: Any) -> None:
        row["at"] = now_iso()
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(row, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())
        self.rows.append(row)

    def ids(self, event: str) -> set[str]:
        return {i for r in self.rows if r.get("event") == event for i in r.get("ids", [])}


class Lock:
    def __init__(self, path: Path) -> None:
        self.path = path

    def __enter__(self) -> "Lock":
        self.f = open(self.path, "w")
        try:
            fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.f.close()
            raise Stop("another run of this script holds the lock") from None
        return self

    def __exit__(self, *a: Any) -> None:
        self.f.close()


def live_columns(cf: Cf) -> dict[str, list[str]]:
    """{table: [columns]} of the live database."""
    out: dict[str, list[str]] = {}
    for r in cf.select("SELECT m.name AS t, p.name AS c FROM sqlite_master m JOIN pragma_table_info(m.name) p "
                       "WHERE m.type = 'table' AND m.name NOT LIKE 'sqlite_%' AND m.name NOT LIKE '_cf_%' ORDER BY 1, p.cid"):
        out.setdefault(r["t"], []).append(r["c"])
    if not out:
        raise Stop("the live schema came back empty")
    return out


def scan_chunks(cf: Cf, table: str, step: int = 50000) -> Iterable[tuple[int, int]]:
    """rowid ranges of at most `step` rows, so no single query reads a whole big table."""
    top = cf.select(f"SELECT max(rowid) AS n FROM {table}")[0]["n"] or 0
    for lo in range(0, int(top), step):
        yield lo, lo + step
