"""Capacity-safe D1 backup upload: split into parts + manifest, read-back verification, verified reassembly on
restore, backward-compatible single-object restore. Offline: an in-memory fake of the R2 bucket, synthetic data."""

from __future__ import annotations

import functools
import gzip
import hashlib
import json
from pathlib import Path

import common as C
import d1_backup as BK
import d1_restore_drill as RD
import pytest
import test_backup_acceptance as T

NOT_FOUND = "✘ [ERROR] The specified key does not exist."
KEY = "d1/2026-12-16.sql.gz"


class FakeR2:
    """`wrangler r2 object put|get` over a dict; everything else goes to `inner` (the fake D1). Nothing here can
    delete: a delete command is recorded and refused."""

    def __init__(self, inner=None):
        self.store: dict[str, bytes] = {}
        self.calls: list[list[str]] = []
        self.puts: list[str] = []
        self.inner = inner
        self.fail_put = lambda key: False  # the put exits non-zero
        self.mangle_put = lambda key, body: body  # what the bucket really stores
        self.get_error: dict[str, str] = {}  # key -> a non-"not found" error

    def __call__(self, cmd):
        self.calls.append(cmd)
        if cmd[4:6] == ["r2", "object"]:
            key = cmd[7].split("/", 1)[1]
            file = Path(cmd[cmd.index("--file") + 1])
            if cmd[6] == "put":
                if self.fail_put(key):
                    return 1, "✘ [ERROR] A request to the Cloudflare API failed. (503)"
                self.puts.append(key)
                self.store[key] = self.mangle_put(key, file.read_bytes())
                return 0, ""
            if cmd[6] == "get":
                if key in self.get_error:
                    return 1, self.get_error[key]
                if key not in self.store:
                    file.write_bytes(b"")  # wrangler opens the output file before it learns the key is missing
                    return 1, NOT_FOUND
                file.write_bytes(self.store[key])
                return 0, ""
            return 1, "refused: this fake never deletes"
        return self.inner(cmd) if self.inner else (1, "unexpected")

    @property
    def deletes(self):
        return [c for c in self.calls if "delete" in c[4:8] and c[4:6] == ["r2", "object"]]


def blob(n: int) -> bytes:
    """n deterministic, non-repeating synthetic bytes."""
    out, i = b"", 0
    while len(out) < n:
        out += hashlib.sha256(str(i).encode()).digest()
        i += 1
    return out[:n]


def put_parts(tmp_path: Path, r2: FakeR2, data: bytes, part: int, key: str = KEY, meta=None):
    gz = tmp_path / "up.gz"
    gz.write_bytes(data)
    return BK.upload_parts(gz, "b", key, len(data), hashlib.sha256(data).hexdigest(), part, meta or {}, r2)


def manifest(r2: FakeR2, key: str = KEY) -> dict:
    return json.loads(r2.store[key + BK.MANIFEST_SUFFIX])


def set_manifest(r2: FakeR2, m: dict, key: str = KEY) -> None:
    r2.store[key + BK.MANIFEST_SUFFIX] = json.dumps(m).encode()


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fakeTok_0123456789abcdefghijklmnopqrstuv")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    for v in ("GITHUB_ACTIONS", "GJ_BACKUP_PART_BYTES", "GJ_BACKUP_LIMIT_MARGIN"):
        monkeypatch.delenv(v, raising=False)


def sized(tmp_path, monkeypatch, share: float, parts: int = 3, max_parts: int = 40):
    """A synthetic dump whose .gz is `share` of a (patched) put limit and splits into `parts` parts."""
    dump = tmp_path / "src.sql"
    counts = T.make_dump(dump)
    size = T_gz_size(dump, tmp_path)
    monkeypatch.setattr(BK, "R2_PUT_MAX_BYTES", int(size / share))
    monkeypatch.setattr(BK, "PART_BYTES", -(-size // parts))
    monkeypatch.setattr(BK, "MAX_PARTS", max_parts)
    return dump, counts, size


def T_gz_size(dump: Path, tmp_path: Path) -> int:
    out = tmp_path / "probe.sql.gz"
    BK.gzip_file(dump, out)  # deterministic: the same bytes the backup uploads
    size = out.stat().st_size
    out.unlink()
    return size


# ---- split / reassemble ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("size, part, n, last", [
    (3000, 1000, 3, 1000),  # exactly on a part boundary
    (3001, 1000, 4, 1),  # one byte over the boundary
    (2999, 1000, 3, 999),  # one byte under
    (1000, 1000, 1, 1000),  # exactly one part
    (1, 1000, 1, 1),  # a single byte
    (1001, 1000, 2, 1),
])
def test_split_and_reassemble_round_trip_at_and_around_part_boundaries(tmp_path, size, part, n, last):
    data, r2 = blob(size), FakeR2()
    code, out, info = put_parts(tmp_path, r2, data, part)
    assert code == 0, out
    m = manifest(r2)
    assert info["parts"] == n == len(m["parts"]) and m["parts"][-1]["bytes"] == last
    assert [p["bytes"] for p in m["parts"][:-1]] == [part] * (n - 1)
    assert sum(p["bytes"] for p in m["parts"]) == size == m["bytes"]
    assert m["sha256"] == hashlib.sha256(data).hexdigest()
    assert all(hashlib.sha256(r2.store[p["key"]]).hexdigest() == p["sha256"] for p in m["parts"])
    assert r2.puts[-1] == KEY + BK.MANIFEST_SUFFIX, "the manifest is the commit marker: written last"
    assert KEY not in r2.store, "no single object beside the parts"
    assert info["manifest_sha256"] == hashlib.sha256(r2.store[KEY + BK.MANIFEST_SUFFIX]).hexdigest()
    dest = tmp_path / "restored.gz"
    code, out, src = BK.fetch_backup("b", KEY, dest, r2, expect_sha256=m["sha256"])
    assert code == 0, out
    assert dest.read_bytes() == data and src["source"] == "parts" and src["parts"] == n
    assert sorted(x.name for x in tmp_path.iterdir()) == ["restored.gz", "up.gz"], "no scratch files left behind"


def test_every_part_and_the_manifest_are_read_back_after_upload(tmp_path):
    r2 = FakeR2()
    assert put_parts(tmp_path, r2, blob(2500), 1000)[0] == 0
    gets = [c[7].split("/", 1)[1] for c in r2.calls if c[4:7] == ["r2", "object", "get"]]
    assert gets == r2.puts and len(gets) == 4  # 3 parts + manifest, each verified straight after its put


def test_missing_part_fails_the_restore_naming_the_part(tmp_path):
    r2 = FakeR2()
    put_parts(tmp_path, r2, blob(2500), 1000)
    del r2.store[manifest(r2)["parts"][1]["key"]]  # test-side removal from the fake bucket
    code, out, src = BK.fetch_backup("b", KEY, tmp_path / "r.gz", r2)
    assert code != 0 and "part 2 of 3 missing" in out and src == {}


@pytest.mark.parametrize("how", ["flip", "truncate", "swap"])
def test_corrupted_part_fails_the_restore(tmp_path, how):
    r2 = FakeR2()
    put_parts(tmp_path, r2, blob(3000), 1000)
    k = [p["key"] for p in manifest(r2)["parts"]]
    if how == "flip":
        r2.store[k[2]] = r2.store[k[2]][:-1] + bytes([r2.store[k[2]][-1] ^ 1])
    elif how == "truncate":
        r2.store[k[0]] = r2.store[k[0]][:-1]
    else:  # two equal-sized parts exchanged
        r2.store[k[0]], r2.store[k[1]] = r2.store[k[1]], r2.store[k[0]]
    code, out, _ = BK.fetch_backup("b", KEY, tmp_path / "r.gz", r2)
    assert code != 0 and "part " in out and ("sha256 differs" in out or "manifest says" in out)


def _tamper(m: dict, how: str) -> dict:
    p = m["parts"]
    if how == "whole_sha":
        m["sha256"] = "0" * 64  # also changes the expected part names
    elif how == "part_points_at_another_backup":
        p[0]["key"] = "d1/2026-12-01.sql.gz"
    elif how == "part_path_traversal":
        p[0]["key"] = "../" + p[0]["key"]
    elif how == "part_size":
        p[0]["bytes"] -= 1
    elif how == "total_size":
        m["bytes"] += 1
    elif how == "reordered":
        p[0], p[1] = p[1], p[0]
    elif how == "dropped_last_part":
        p.pop()
    elif how == "duplicated_part":
        p[1] = dict(p[0])
    elif how == "version":
        m["version"] = 2
    elif how == "other_date":
        m["key"] = "d1/2026-12-15.sql.gz"
    elif how == "part_sha_malformed":
        p[1]["sha256"] = "zz"
    elif how == "part_sha_changed":
        p[1]["sha256"] = "1" * 64
    elif how == "no_parts":
        m["parts"] = []
    elif how == "huge_part_bytes":
        m["part_bytes"] = BK.R2_PUT_MAX_BYTES + 1
    return m


@pytest.mark.parametrize("how", [
    "whole_sha", "part_points_at_another_backup", "part_path_traversal", "part_size", "total_size", "reordered",
    "dropped_last_part", "duplicated_part", "version", "other_date", "part_sha_malformed", "part_sha_changed",
    "no_parts", "huge_part_bytes",
])
def test_tampered_manifest_is_refused(tmp_path, how):
    r2 = FakeR2()
    put_parts(tmp_path, r2, blob(3000), 1000)
    r2.store["d1/2026-12-01.sql.gz"] = blob(1000)  # another object in the bucket a manifest must not pull in
    set_manifest(r2, _tamper(manifest(r2), how))
    code, out, src = BK.fetch_backup("b", KEY, tmp_path / "r.gz", r2)
    assert code != 0 and src == {}, how


@pytest.mark.parametrize("text", ["", "not json", "[]", "null", '{"version": 1}'])
def test_unreadable_manifest_is_refused(tmp_path, text):
    r2 = FakeR2()
    r2.store[KEY + BK.MANIFEST_SUFFIX] = text.encode()
    code, out, _ = BK.fetch_backup("b", KEY, tmp_path / "r.gz", r2)
    assert code != 0 and "ManifestError" in out


def test_a_self_consistent_forged_backup_fails_the_recorded_sha256(tmp_path):
    """Someone who can write the bucket can replace parts AND manifest consistently; the whole-file sha256 from the
    backup run's log line (or the backup_log row) is the anchor outside the bucket."""
    r2 = FakeR2()
    put_parts(tmp_path, r2, blob(3000), 1000)
    genuine = manifest(r2)["sha256"]
    forged = FakeR2()
    put_parts(tmp_path, forged, blob(3000)[::-1], 1000)
    code, out, _ = BK.fetch_backup("b", KEY, tmp_path / "r.gz", forged, expect_sha256=genuine)
    assert code != 0 and "differs from the recorded one" in out
    assert BK.fetch_backup("b", KEY, tmp_path / "r.gz", r2, expect_sha256=genuine)[0] == 0


# ---- backward compatibility ------------------------------------------------------------------------------------

def test_legacy_single_object_is_fetched_as_before_and_the_manifest_is_never_asked_for(tmp_path):
    r2 = FakeR2()
    r2.store[KEY] = body = gzip.compress(b"-- dump")
    r2.store["d1/2026-11-28.sql"] = b"-- legacy plain dump"
    code, out, src = BK.fetch_backup("b", KEY, tmp_path / "r.gz", r2)
    assert code == 0 and src == {"source": "single", "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
    assert BK.fetch_backup("b", "d1/2026-11-28.sql", tmp_path / "r.sql", r2)[0] == 0
    assert (tmp_path / "r.sql").read_bytes() == b"-- legacy plain dump"
    assert not any(BK.MANIFEST_SUFFIX in c[7] for c in r2.calls)


def test_single_object_with_a_wrong_recorded_sha256_fails(tmp_path):
    r2 = FakeR2()
    r2.store[KEY] = b"changed after the backup"
    code, out, _ = BK.fetch_backup("b", KEY, tmp_path / "r.gz", r2, expect_sha256="a" * 64)
    assert code != 0 and "differs from the recorded one" in out


def test_a_download_error_is_not_mistaken_for_a_missing_object(tmp_path):
    r2 = FakeR2()
    put_parts(tmp_path, r2, blob(2000), 1000)
    r2.get_error[KEY] = "✘ [ERROR] A request to the Cloudflare API failed. (500)"
    r2.calls.clear()
    code, out, _ = BK.fetch_backup("b", KEY, tmp_path / "r.gz", r2)
    assert code != 0 and "500" in out
    assert not any(BK.MANIFEST_SUFFIX in c[7] for c in r2.calls if c[6] == "get"), "no fallthrough to the parts"


def test_neither_object_nor_manifest_fails(tmp_path):
    code, out, _ = BK.fetch_backup("b", KEY, tmp_path / "r.gz", FakeR2())
    assert code != 0 and "no single object and no manifest" in out


def test_small_backup_still_uploads_one_object_with_no_parts_and_no_read_back(tmp_path, monkeypatch, env):
    dump, counts, size = sized(tmp_path, monkeypatch, share=0.84)
    r2 = FakeR2(T.fake_wrangler(dump, counts, []))
    r = BK.backup(tmp_path, "2026-12-16", "greenjobs", "b", True, r2)
    assert r["status"] == "ok" and r["upload"] == "single" and "degraded" not in r and "parts" not in r
    assert list(r2.store) == [KEY] and gzip.decompress(r2.store[KEY]) == dump.read_bytes()
    assert not any(c[4:7] == ["r2", "object", "get"] for c in r2.calls)  # the path that worked is untouched


# ---- backup() end to end ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("share, parts", [(0.85, 3), (0.917, 3), (1.0, 3), (1.4, 4), (3.0, 6)])
def test_backup_from_85_percent_of_the_put_limit_uploads_verified_parts(tmp_path, monkeypatch, env, share, parts):
    """16 Dec: 288,315,603 bytes = 91.7% of the 300 MiB put limit. Parts start at 85% and keep working past 100%."""
    dump, counts, size = sized(tmp_path, monkeypatch, share, parts=parts)
    assert size >= BK.SIZE_WARN_SHARE * BK.R2_PUT_MAX_BYTES and BK.PART_BYTES <= 0.85 * BK.R2_PUT_MAX_BYTES
    r2 = FakeR2(T.fake_wrangler(dump, counts, []))
    r = BK.backup(tmp_path, "2026-12-16", "greenjobs", "b", True, r2)
    assert r["status"] == "ok" and r["upload"] == "parts" and "degraded" not in r, r
    m = manifest(r2)
    assert KEY not in r2.store and len(r2.store) == len(m["parts"]) + 1 == r["parts"] + 1
    # (the manifest is ~1 KB in production; against this test's ~2 KB put limit only the parts are comparable)
    assert max(len(r2.store[p["key"]]) for p in m["parts"]) <= 0.85 * BK.R2_PUT_MAX_BYTES, "every part clears the margin"
    assert m["counts"] == counts == r["counts"] and m["raw_bytes"] == dump.stat().st_size and m["db"] == "greenjobs"
    assert r["bytes"] == size == m["bytes"] and r["sha256"] == m["sha256"]
    row = C.read_jsonl(tmp_path / "backup_log.jsonl")[-1]
    assert row["manifest_key"] == KEY + BK.MANIFEST_SUFFIX and row["manifest_sha256"] == r["manifest_sha256"]
    dest = tmp_path / "r.gz"
    assert BK.fetch_backup("b", KEY, dest, r2, expect_sha256=row["sha256"])[0] == 0
    assert gzip.decompress(dest.read_bytes()) == dump.read_bytes()
    assert r2.deletes == []


def test_split_backup_restores_through_the_existing_drill_and_checks_before_creating_a_database(tmp_path, monkeypatch, env):
    dump, counts, size = sized(tmp_path, monkeypatch, 0.917)
    r2 = FakeR2(T.fake_wrangler(dump, counts, []))
    b = BK.backup(tmp_path, "2026-12-16", "greenjobs", "b", True, r2)
    assert b["upload"] == "parts"
    run, seen = T._fake_d1(b"unused: every r2 call is answered by the fake bucket")
    r2.inner = run
    row = RD.drill(tmp_path, "b", True, runner=r2, key=KEY, expect_sha256=b["sha256"])
    assert row["ok"] is True, row["detail"]
    assert row["source"]["source"] == "parts" and row["source"]["parts"] == 3 and row["source"]["sha256"] == b["sha256"]
    assert row["verify"]["rows"] == row["verify"]["dump_rows"] == 3 and row["verify"]["quick_check"] == ["ok"]
    assert sum(c[4:6] == ["d1", "delete"] for c in seen) == 1 and r2.deletes == []
    # the newest logged backup (no --key) restores the same way, with the logged sha256 as the anchor
    r2.inner, _ = T._fake_d1(b"")
    assert RD.drill(tmp_path, "b", True, runner=r2)["ok"] is True
    r2.inner, seen = T._fake_d1(b"")
    # a corrupted part: the drill fails before any scratch database exists
    k = manifest(r2)["parts"][0]["key"]
    r2.store[k] = r2.store[k][::-1]
    bad = RD.drill(tmp_path, "b", True, runner=r2, key=KEY)
    assert bad["ok"] is False and "part 1" in bad["detail"]
    assert not any(c[4:6] == ["d1", "create"] for c in seen) and not any(c[4:6] == ["d1", "delete"] for c in seen)
    with pytest.raises(ValueError):
        RD.drill(tmp_path, "b", False, key=KEY, expect_sha256="not-a-sha")


def test_drill_fails_on_a_wrong_expected_sha256_without_creating_a_database(tmp_path, monkeypatch, env):
    dump, counts, _ = sized(tmp_path, monkeypatch, 0.917)
    r2 = FakeR2(T.fake_wrangler(dump, counts, []))
    BK.backup(tmp_path, "2026-12-16", "greenjobs", "b", True, r2)
    run, seen = T._fake_d1(b"")
    r2.inner = run
    row = RD.drill(tmp_path, "b", True, runner=r2, key=KEY, expect_sha256="b" * 64)
    assert row["ok"] is False and "recorded" in row["detail"] and not any(c[4:6] == ["d1", "create"] for c in seen)


# ---- failure detection -----------------------------------------------------------------------------------------

def _main_with(monkeypatch, runner, tmp_path, date="2026-12-16") -> int:
    monkeypatch.setattr(BK, "backup", functools.partial(BK.backup, runner=runner))
    return BK.main(["--live", "--state-dir", str(tmp_path), "--date", date, "--bucket", "b"])


@pytest.mark.parametrize("fault", ["part_put_fails", "part_stored_corrupt", "manifest_put_fails", "manifest_stored_corrupt"])
def test_failed_split_under_the_put_limit_falls_back_to_one_object_and_still_exits_1(tmp_path, monkeypatch, env, capsys, fault):
    """The mechanism that worked until 16 Dec is kept as the fallback; the run still alerts (exit 1)."""
    dump, counts, size = sized(tmp_path, monkeypatch, 0.917)
    r2 = FakeR2(T.fake_wrangler(dump, counts, []))
    if fault == "part_put_fails":
        r2.fail_put = lambda k: "part-0002" in k
    elif fault == "part_stored_corrupt":
        r2.mangle_put = lambda k, body: bytes([body[0] ^ 1]) + body[1:] if "part-0003" in k else body
    elif fault == "manifest_put_fails":
        r2.fail_put = lambda k: k.endswith(BK.MANIFEST_SUFFIX)
    else:
        r2.mangle_put = lambda k, body: body + b" " if k.endswith(BK.MANIFEST_SUFFIX) else body
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert _main_with(monkeypatch, r2, tmp_path) == 1
    out = capsys.readouterr().out
    assert "::error::backup DEGRADED: split upload failed" in out and "stored as one object" in out
    row = C.read_jsonl(tmp_path / "backup_log.jsonl")[-1]
    assert row["ok"] is True and row["upload"] == "single" and "manifest_key" not in row and row["degraded"]
    assert gzip.decompress(r2.store[KEY]) == dump.read_bytes()
    if fault != "manifest_stored_corrupt":
        assert KEY + BK.MANIFEST_SUFFIX not in r2.store, "no manifest for an incomplete set of parts"
    dest = tmp_path / "r.gz"
    assert BK.fetch_backup("b", KEY, dest, r2, expect_sha256=row["sha256"])[0] == 0  # the day is recoverable


@pytest.mark.parametrize("fault", ["part_put_fails", "part_stored_corrupt", "manifest_put_fails"])
def test_failed_split_over_the_put_limit_is_a_failed_backup(tmp_path, monkeypatch, env, capsys, fault):
    dump, counts, size = sized(tmp_path, monkeypatch, 1.4, parts=4)
    r2 = FakeR2(T.fake_wrangler(dump, counts, []))
    if fault == "part_put_fails":
        r2.fail_put = lambda k: "part-0004" in k
    elif fault == "part_stored_corrupt":
        r2.mangle_put = lambda k, body: body[:-1] if "part-0001" in k else body
    else:
        r2.fail_put = lambda k: k.endswith(BK.MANIFEST_SUFFIX)
    assert _main_with(monkeypatch, r2, tmp_path) == 1
    assert "backup failed: d1/2026-12-16.sql.gz" in capsys.readouterr().out
    row = C.read_jsonl(tmp_path / "backup_log.jsonl")[-1]
    assert row["ok"] is False and "part-000" in row["error"] or BK.MANIFEST_SUFFIX in row["error"]
    assert KEY not in r2.store and KEY + BK.MANIFEST_SUFFIX not in r2.store
    assert BK.fetch_backup("b", KEY, tmp_path / "r.gz", r2)[0] != 0, "an incomplete backup is not restorable by mistake"
    assert not (tmp_path / "cost_ledger.jsonl").exists()


def test_over_the_split_capacity_fails_loud_and_uploads_nothing(tmp_path, monkeypatch, env):
    dump, counts, size = sized(tmp_path, monkeypatch, 0.917, parts=3, max_parts=2)
    r2 = FakeR2(T.fake_wrangler(dump, counts, []))
    r = BK.backup(tmp_path, "2026-12-16", "greenjobs", "b", True, r2)
    assert r["status"] == "failed" and "split-upload capacity" in r["error"] and "not uploaded" in r["error"]
    assert r2.store == {} and r2.puts == []


@pytest.mark.parametrize("max_parts, alert", [(3, True), (4, False), (40, False)])
def test_within_the_margin_of_the_split_capacity_uploads_and_exits_1(tmp_path, monkeypatch, env, capsys, max_parts, alert):
    """3 parts of capacity 3 is ~100% of the hard limit: stored, and loud. 3 of 4 (75%) is below the 85% alert."""
    dump, counts, size = sized(tmp_path, monkeypatch, 0.917, parts=3, max_parts=max_parts)
    r2 = FakeR2(T.fake_wrangler(dump, counts, []))
    assert _main_with(monkeypatch, r2, tmp_path) == (1 if alert else 0)
    row = C.read_jsonl(tmp_path / "backup_log.jsonl")[-1]
    out = capsys.readouterr().out
    assert row["ok"] is True and row["upload"] == "parts" and KEY + BK.MANIFEST_SUFFIX in r2.store
    assert f"sha256={row['sha256']}" in out and f"manifest_sha256={row['manifest_sha256']}" in out
    if alert:
        assert "split capacity" in row["degraded"] and row["size_warning"]["limit_bytes"] == BK.PART_BYTES * max_parts
        assert "backup DEGRADED" in out
    else:
        assert "degraded" not in row and "size_warning" not in row and "DEGRADED" not in out


def test_configurable_margin_moves_the_split_and_alert_thresholds(tmp_path, monkeypatch, env):
    dump, counts, size = sized(tmp_path, monkeypatch, 0.80, parts=3, max_parts=4)
    r2 = FakeR2(T.fake_wrangler(dump, counts, []))
    assert BK.backup(tmp_path, "2026-12-16", "greenjobs", "b", True, r2)["upload"] == "single"  # 80% < 85%
    monkeypatch.setenv("GJ_BACKUP_LIMIT_MARGIN", "0.3")  # split and alert from 70%
    r = BK.backup(tmp_path / "s2", "2026-12-16", "greenjobs", "b", True, r2)
    assert r["upload"] == "parts" and "split capacity" in r["degraded"]  # 3 of 4 parts = 75% >= 70%


@pytest.mark.parametrize("name, value, needle", [
    ("GJ_BACKUP_PART_BYTES", "abc", "must be an integer"),
    ("GJ_BACKUP_PART_BYTES", "-5", "part size"),
    ("GJ_BACKUP_PART_BYTES", str(300 * 1024 * 1024), "part size"),  # a part at the put limit itself
    ("GJ_BACKUP_PART_BYTES", str(int(0.85 * 300 * 1024 * 1024) + 1), "part size"),  # just inside the margin
    ("GJ_BACKUP_LIMIT_MARGIN", "0", "GJ_BACKUP_LIMIT_MARGIN"),
    ("GJ_BACKUP_LIMIT_MARGIN", "1", "GJ_BACKUP_LIMIT_MARGIN"),
    ("GJ_BACKUP_LIMIT_MARGIN", "nan", "GJ_BACKUP_LIMIT_MARGIN"),
])
def test_unusable_split_settings_fail_loud_before_any_upload(tmp_path, monkeypatch, env, name, value, needle):
    dump = tmp_path / "src.sql"
    counts = T.make_dump(dump)
    monkeypatch.setenv(name, value)
    r2 = FakeR2(T.fake_wrangler(dump, counts, []))
    r = BK.backup(tmp_path, "2026-12-16", "greenjobs", "b", True, r2)
    assert r["status"] == "failed" and needle in r["error"] and r2.puts == []


def test_default_settings_keep_every_part_inside_the_margin_of_the_real_limit(env):
    part, share = BK.part_config()
    assert BK.R2_PUT_MAX_BYTES == 300 * 1024 * 1024 and part == 100 * 1024 * 1024 and share == 0.85
    assert part <= share * BK.R2_PUT_MAX_BYTES
    assert -(-288_315_603 // part) == 3  # the 16 Dec dump
    assert BK.size_warning(288_315_603, part * BK.MAX_PARTS, share) is None  # 6.9% of the split capacity
    assert part * BK.MAX_PARTS >= 14 * 288_315_603


# ---- idempotence and dry run -----------------------------------------------------------------------------------

def test_rerun_is_a_no_op_with_state_and_converges_without_it(tmp_path, monkeypatch, env):
    dump, counts, size = sized(tmp_path, monkeypatch, 0.917)
    r2 = FakeR2(T.fake_wrangler(dump, counts, []))
    first = BK.backup(tmp_path, "2026-12-16", "greenjobs", "b", True, r2)
    before, n_calls = dict(r2.store), len(r2.calls)
    again = BK.backup(tmp_path, "2026-12-16", "greenjobs", "b", True, r2)
    assert again == {"status": "skipped", "key": KEY} and len(r2.calls) == n_calls, "same state dir: nothing runs"
    # a fresh runner (CI keeps no state) with the same data: same object names, byte-identical objects
    fresh = BK.backup(tmp_path / "fresh", "2026-12-16", "greenjobs", "b", True, r2)
    assert fresh["status"] == "ok" and r2.store == before
    assert fresh["sha256"] == first["sha256"] and fresh["manifest_sha256"] == first["manifest_sha256"]
    assert r2.deletes == []


def test_same_day_rerun_with_new_data_never_overwrites_the_parts_the_manifest_points_at(tmp_path, monkeypatch, env):
    dump, counts, size = sized(tmp_path, monkeypatch, 1.0)  # the put limit is this dump's size: it splits, and
    # the second, larger dump is over the limit, so a failed split has no single-object fallback to hide behind
    r2 = FakeR2(T.fake_wrangler(dump, counts, []))
    one = BK.backup(tmp_path / "a", "2026-12-16", "greenjobs", "b", True, r2)
    old_parts = {p["key"]: r2.store[p["key"]] for p in manifest(r2)["parts"]}
    dump2 = tmp_path / "src2.sql"
    counts2 = T.make_dump(dump2, extra_job=True)
    r2.inner = T.fake_wrangler(dump2, counts2, [])
    r2.fail_put = lambda k: k.endswith(BK.MANIFEST_SUFFIX)  # the second run dies before its manifest
    two = BK.backup(tmp_path / "b", "2026-12-16", "greenjobs", "b", True, r2)
    assert two["status"] == "failed" and KEY not in r2.store
    assert all(r2.store[k] == v for k, v in old_parts.items()), "the first run's parts are intact"
    dest = tmp_path / "r.gz"
    assert BK.fetch_backup("b", KEY, dest, r2, expect_sha256=one["sha256"])[0] == 0  # still the first backup, whole
    assert gzip.decompress(dest.read_bytes()) == dump.read_bytes()
    r2.fail_put = lambda k: False
    three = BK.backup(tmp_path / "c", "2026-12-16", "greenjobs", "b", True, r2)
    assert three["status"] == "ok" and manifest(r2)["sha256"] == three["sha256"] != one["sha256"]
    assert BK.fetch_backup("b", KEY, dest, r2, expect_sha256=three["sha256"])[0] == 0
    assert gzip.decompress(dest.read_bytes()) == dump2.read_bytes() and r2.deletes == []


def test_dry_run_is_the_default_runs_nothing_and_states_the_plan(tmp_path, capsys):
    calls = []
    r = BK.backup(tmp_path, "2026-12-16", "greenjobs", "b", live=False, runner=lambda c: calls.append(c) or (0, ""))
    assert r["status"] == "dry_run" and calls == [] and r["spend_usd"] == 0.0
    assert "part-NNNN-of-MMMM" in r["upload_plan"] and BK.MANIFEST_SUFFIX in r["upload_plan"]
    assert BK.main(["--state-dir", str(tmp_path), "--date", "2026-12-16"]) == 0
    assert "plan: one object below 85%" in capsys.readouterr().out
    d = RD.drill(tmp_path, "b", False, key=KEY, runner=lambda c: calls.append(c) or (0, ""))
    assert d["mode"] == "dry_run" and d["ok"] is None and calls == []
