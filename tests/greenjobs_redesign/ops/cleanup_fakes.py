"""A fake Cloudflare for the two clean-up scripts: R2 as a dict, D1 as in-memory SQLite with foreign keys on."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from urllib.parse import unquote


class FakeCloudflare:
    def __init__(self, schema: str, page: int = 3) -> None:
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(schema)
        self.r2: dict[tuple[str, str], dict] = {}
        self.page, self.log, self.faults = page, [], []
        self.now = 0.0
        self.sleeps: list[float] = []
        self.d1_times: list[float] = []
        self.before_delete = None

    # injected into Cf
    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.now += s

    def clock(self) -> float:
        return self.now

    def put(self, bucket: str, key: str, data: bytes = b"x", modified: str = "2026-12-07T10:00:00.000Z", sha: str | None = None,
            etag: str | None = None, size: int | None = None) -> None:
        self.r2[bucket, key] = {"key": key, "size": len(data) if size is None else size, "last_modified": modified,
                                "etag": etag or hashlib.md5(data).hexdigest(), "data": data,
                                "custom_metadata": {"sha256": sha or hashlib.sha256(data).hexdigest()}}

    def keys(self, prefix: str = "") -> set[str]:
        return {k for _, k in self.r2 if k.startswith(prefix)}

    def writes(self) -> list[tuple]:
        return [x for x in self.log if x[0] == "DELETE" or (x[0] == "SQL" and not x[1].lstrip().upper().startswith("SELECT"))]

    def __call__(self, method, url, headers, params, body):
        assert headers["Authorization"] == "Bearer fake"
        path = url.split("/accounts/", 1)[1].split("/", 1)[1]
        for f in list(self.faults):  # (method, text in url or sql, answer or exception, times)
            if f["method"] == method and f["match"] in (path + (body or {}).get("sql", "")) and f["times"] > 0:
                if f.get("skip", 0) > 0:
                    f["skip"] -= 1
                    continue
                f["times"] -= 1
                if f.get("after"):  # carried out, but the answer is lost
                    self._answer(method, path, params, body)
                if isinstance(f["answer"], Exception):
                    raise f["answer"]
                return f["answer"], f.get("headers", {}), b'{"success": false}'
        return self._answer(method, path, params, body)

    def _answer(self, method, path, params, body):
        if path.startswith("d1/"):
            self.d1_times.append(self.now)
            return self._sql(body["sql"], body["params"])
        bucket, _, key = path[len("r2/buckets/"):].partition("/objects")
        key = unquote(key.lstrip("/"))
        if method == "GET" and not key:
            ks = sorted(k for b, k in self.r2 if b == bucket and k.startswith(params["prefix"]))
            at = int(params.get("cursor") or 0)
            rows = [{x: v for x, v in self.r2[bucket, k].items() if x != "data"} for k in ks[at:at + self.page]]
            more = at + self.page < len(ks)
            return 200, {}, json.dumps({"success": True, "result": rows, "result_info": {
                "is_truncated": more, **({"cursor": str(at + self.page)} if more else {})}}).encode()
        if (bucket, key) not in self.r2:
            return 404, {}, b"{}"
        if method == "GET":
            return 200, {}, self.r2[bucket, key]["data"]
        self.log.append(("DELETE", key))
        if self.before_delete:
            self.before_delete(key)
        del self.r2[bucket, key]
        return 200, {}, b'{"success": true, "result": {}}'

    def _sql(self, sql, params):
        self.log.append(("SQL", sql))
        out = []
        self.db.execute("BEGIN")
        try:
            for s in sql.split(";\n"):
                cur = self.db.execute(s, params)
                rows = [dict(r) for r in cur.fetchall()] if cur.description else []
                out.append({"success": True, "results": rows, "meta": {"changes": max(cur.rowcount, 0)}})
            self.db.execute("COMMIT")
        except sqlite3.Error:
            self.db.execute("ROLLBACK")
            return 400, {}, b'{"success": false}'
        return 200, {}, json.dumps({"success": True, "result": out}).encode()
