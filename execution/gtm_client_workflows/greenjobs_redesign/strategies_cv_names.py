"""
description: Rebuild the strategies_cv_link names map {archive key -> original zip file name} from a zip's central
  directory, read by HTTP Range requests (no full download, no password: zip file names are not encrypted).
inputs: --url (https URL that honours Range, e.g. a link-shared Drive file's usercontent download URL), --site ie|uk,
  --out FILE.zip (a zip holding names.json; the UK map is >2 MB), optional --archive-keys FILE (one R2 key per line,
  from the archive listing) to also write --exclude-out (archive keys that are not in this zip).
outputs: --out zip; optional --exclude-out text file; stdout counts only (never a file name: they can carry PII).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import struct
import sys
import zipfile
from pathlib import Path, PurePosixPath

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from strategies_cv_fetch import CV_EXT, member_of  # noqa: E402  same filter + key rule as the fetch step


def get(url: str, start: int, end: int) -> bytes:
    for attempt in range(5):
        try:
            r = requests.get(url, headers={"Range": f"bytes={start}-{end}"}, timeout=(15, 300))
            if r.status_code == 206 and len(r.content) == end - start + 1:
                return r.content
            print(f"range read got HTTP {r.status_code} len {len(r.content)}; retry")
        except requests.RequestException as e:
            print(f"range read error {type(e).__name__}; retry")
    raise SystemExit("range read failed 5 times")


def size_of(url: str) -> int:
    r = requests.get(url, headers={"Range": "bytes=0-0"}, timeout=(15, 60))
    cr = r.headers.get("Content-Range", "")
    if r.status_code != 206 or "/" not in cr:
        raise SystemExit(f"server does not honour Range (HTTP {r.status_code})")
    return int(cr.rsplit("/", 1)[1])


def central_directory(url: str) -> list[tuple[str, int]]:
    n = size_of(url)
    tail = get(url, max(0, n - 66000), n - 1)
    base = max(0, n - 66000)
    i = tail.rfind(b"PK\x05\x06")
    if i < 0:
        raise SystemExit("no end-of-central-directory record")
    _, _, _, _, total, cd_size, cd_off, _ = struct.unpack("<4sHHHHIIH", tail[i : i + 22])
    if cd_off == 0xFFFFFFFF or total == 0xFFFF:
        j = tail.rfind(b"PK\x06\x06")
        if j < 0:
            raise SystemExit("zip64 marker without zip64 end record")
        total, _, cd_size, cd_off = struct.unpack("<QQQQ", tail[j + 24 : j + 56])
    cd = get(url, cd_off, cd_off + cd_size - 1) if cd_off < base else tail[cd_off - base : cd_off - base + cd_size]
    out, p = [], 0
    while p < len(cd):
        if cd[p : p + 4] != b"PK\x01\x02":
            raise SystemExit(f"bad central directory entry at {p}")
        flags = struct.unpack("<H", cd[p + 8 : p + 10])[0]
        usize = struct.unpack("<I", cd[p + 24 : p + 28])[0]
        ln, le, lc = struct.unpack("<HHH", cd[p + 28 : p + 34])
        raw = cd[p + 46 : p + 46 + ln]
        extra = cd[p + 46 + ln : p + 46 + ln + le]
        name = raw.decode("utf-8") if flags & 0x800 else raw.decode("cp437")
        if usize == 0xFFFFFFFF:  # zip64 extra field 0x0001 holds the real size first
            q = 0
            while q + 4 <= len(extra):
                hid, hl = struct.unpack("<HH", extra[q : q + 4])
                if hid == 1:
                    usize = struct.unpack("<Q", extra[q + 4 : q + 12])[0]
                    break
                q += 4 + hl
        out.append((name, usize))
        p += 46 + ln + le + lc
    if len(out) != total:
        raise SystemExit(f"central directory count {len(out)} != EOCD total {total}")
    return out


def build(entries: list[tuple[str, int]], site: str) -> tuple[dict, dict]:
    names, sizes = {}, {}
    for name, usize in entries:
        if name.endswith("/"):
            continue
        parts = list(PurePosixPath(name).parts)
        suffix = PurePosixPath(name).suffix
        if suffix.lower() not in CV_EXT:
            continue
        m = member_of(parts, site)
        rel = (
            f"{site}/{m}/{parts[-1]}"
            if m
            else f"{site}/_unmatched/{hashlib.sha256('/'.join(parts).encode()).hexdigest()[:12]}{suffix.lower()}"
        )
        if rel in names:
            raise SystemExit("two zip members map to one archive key")
        names[rel], sizes[rel] = parts[-1], usize
    return names, sizes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", required=True)
    ap.add_argument("--site", choices=["ie", "uk"], required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--archive-keys", type=Path)
    ap.add_argument("--exclude-out", type=Path)
    a = ap.parse_args()
    entries = central_directory(a.url)
    names, sizes = build(entries, a.site)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("names.json", json.dumps(names, sort_keys=True))
    a.out.write_bytes(buf.getvalue())
    (a.out.with_suffix(".sizes.json")).write_text(json.dumps(sizes, sort_keys=True))
    print(f"zip entries {len(entries)} cv files {len(names)} -> {a.out}")
    if a.archive_keys:
        keys = {k.strip() for k in a.archive_keys.read_text().splitlines() if k.strip()}
        extra = sorted(keys - set(names))
        missing = set(names) - keys
        print(f"archive keys {len(keys)} in names {len(keys & set(names))} not in zip {len(extra)} "
              f"zip files missing from archive {len(missing)}")
        if a.exclude_out:
            a.exclude_out.write_text("".join(k + "\n" for k in extra))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
