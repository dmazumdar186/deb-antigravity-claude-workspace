"""description: Classify R2 CVs under cv_inbox/uk/_unmatched/ as ie / uk / unclear / unreadable (dry-run default; guarded move of ie).
inputs: --dry-run | --execute --confirm-count N, --workers; env R2_ENDPOINT R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY [R2_BUCKET]
outputs: .tmp/greenjobs_a1/site_classification.csv, label counts on stdout; with --execute, R2 copy+verify+delete

Classify R2 CVs under cv_inbox/uk/_unmatched/ as ie / uk / unclear / unreadable.

Directive: directives/gtm_client_workflows/cv_inbox_site_classify.md

Default (--dry-run): read-only. Lists every object (paginated), extracts text in
memory, counts regex signals, writes .tmp/greenjobs_a1/site_classification.csv
(key,size,label,ie_hits,uk_hits). No text or PII is written or printed.

--execute --confirm-count N: for label=ie only, copy to cv_inbox/ie/_unmatched/,
verify (HEAD size match for each, then total count == N), then delete sources.
Idempotent: a key whose destination already exists with the same size is not
re-copied; a re-run after a completed move finds no ie sources and is a no-op.
Env: R2_ENDPOINT, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY (R2_BUCKET optional).
"""

from __future__ import annotations

import argparse
import csv
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BUCKET = os.environ.get("R2_BUCKET", "greenjobs-archive")
SRC_PREFIX = "cv_inbox/uk/_unmatched/"
DST_PREFIX = "cv_inbox/ie/_unmatched/"
OUT = Path(".tmp/greenjobs_a1/site_classification.csv")

IE_PATTERNS = [
    r"\+\s?353",
    r"\b00\s?353",
    r"(?<![\d+])08[35679][\s-]?\d{3}[\s-]?\d{3,4}\b",
    r"\b(?:[AC-FHKNPRTV-Y]\d{2}|D6W)\s?[0-9AC-FHKNPRTV-Y]{4}\b",  # Eircode
    r"\bIreland\b",
    r"\bIrish\b",
    r"\bDublin\b",
    r"\bCork\b",
    r"\bGalway\b",
    r"\bLimerick\b",
    r"\bWaterford\b",
    r"\bKilkenny\b",
    r"\bAthlone\b",
    r"\bCo\.?\s+(?:Dublin|Cork|Galway|Limerick|Kerry|Clare|Mayo|Kildare|Meath|Wicklow|Wexford|"
    r"Waterford|Kilkenny|Tipperary|Offaly|Laois|Westmeath|Longford|Louth|Sligo|Leitrim|Roscommon|"
    r"Donegal|Cavan|Monaghan|Carlow)\b",
]
UK_PATTERNS = [
    r"\+\s?44",
    r"\b00\s?44",
    r"(?<![\d+])07\d{3}[\s-]?\d{6}\b",
    r"\b(?:[A-Z]{1,2}\d[A-Z\d]?)\s?\d[ABD-HJLNP-UW-Z]{2}\b",  # UK postcode
    r"\bUnited Kingdom\b",
    r"\bU\.?K\.?\b",
    r"\bEngland\b",
    r"\bScotland\b",
    r"\bWales\b",
    r"\bLondon\b",
    r"\bManchester\b",
    r"\bBirmingham\b",
    r"\bGlasgow\b",
    r"\bEdinburgh\b",
    r"\bLeeds\b",
    r"\bBristol\b",
    r"\bLiverpool\b",
    r"\bBelfast\b",
    r"\bNorthern Ireland\b",
]
IE_RE = [re.compile(p) for p in IE_PATTERNS]
UK_RE = [re.compile(p) for p in UK_PATTERNS]
NI_RE = re.compile(r"\bNorthern Ireland\b")


def count(text: str) -> tuple[int, int]:
    uk = sum(len(r.findall(text)) for r in UK_RE)
    # "Northern Ireland" also matches \bIreland\b; don't credit it to IE
    ie = sum(len(r.findall(text)) for r in IE_RE) - len(NI_RE.findall(text))
    return max(ie, 0), uk


def label_for(ie: int, uk: int) -> str:
    if ie > uk and ie >= 2:
        return "ie"
    if uk > ie and uk >= 2:
        return "uk"
    return "unclear"


def extract(key: str, data: bytes) -> str | None:
    ext = Path(key).suffix.lower()
    try:
        if ext == ".pdf":
            from pypdf import PdfReader

            r = PdfReader(io.BytesIO(data))
            return "\n".join((p.extract_text() or "") for p in r.pages[:10])
        if ext == ".docx":
            import docx

            d = docx.Document(io.BytesIO(data))
            parts = [p.text for p in d.paragraphs]
            for t in d.tables:
                for row in t.rows:
                    parts.extend(c.text for c in row.cells)
            return "\n".join(parts)
        if ext in (".txt", ".rtf"):
            return data.decode("utf-8", "ignore")
        if ext == ".doc":
            for tool in ("antiword", "catdoc"):
                if shutil.which(tool):
                    with tempfile.NamedTemporaryFile(suffix=".doc") as f:
                        f.write(data)
                        f.flush()
                        out = subprocess.run(
                            [tool, f.name], capture_output=True, timeout=30
                        )
                        if out.returncode == 0:
                            return out.stdout.decode("utf-8", "ignore")
            # crude fallback: printable runs from the OLE stream
            txt = re.sub(rb"[^\x20-\x7e\n]+", b" ", data).decode("ascii", "ignore")
            return txt if len(txt.split()) > 50 else None
        if ext == ".odt":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                return re.sub(
                    r"<[^>]+>", " ", z.read("content.xml").decode("utf-8", "ignore")
                )
    except Exception:
        return None
    return None


def client():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=os.environ["R2_ENDPOINT"],
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        region_name="auto",
        config=Config(
            retries={"max_attempts": 8, "mode": "adaptive"}, max_pool_connections=32
        ),
    )


def list_all(s3, prefix: str) -> list[dict]:
    out = []
    for page in s3.get_paginator("list_objects_v2").paginate(
        Bucket=BUCKET, Prefix=prefix
    ):
        out.extend(o for o in page.get("Contents", []) if not o["Key"].endswith("/"))
    return out


def classify_one(s3, obj: dict) -> dict:
    key, size = obj["Key"], obj["Size"]
    try:
        data = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
        text = extract(key, data)
    except Exception:
        text = None
    if not text or not text.strip():
        return {
            "key": key,
            "size": size,
            "label": "unreadable",
            "ie_hits": 0,
            "uk_hits": 0,
        }
    ie, uk = count(text)
    return {
        "key": key,
        "size": size,
        "label": label_for(ie, uk),
        "ie_hits": ie,
        "uk_hits": uk,
    }


def execute(s3, rows: list[dict], confirm: int) -> int:
    ie = [r for r in rows if r["label"] == "ie"]
    if len(ie) != confirm:
        print(f"ABORT: ie count {len(ie)} != --confirm-count {confirm}")
        return 2
    for r in ie:  # copy (skip if already at destination with same size)
        dst = DST_PREFIX + r["key"][len(SRC_PREFIX) :]
        try:
            if s3.head_object(Bucket=BUCKET, Key=dst)["ContentLength"] == r["size"]:
                continue
        except s3.exceptions.ClientError:
            pass
        s3.copy_object(
            Bucket=BUCKET, Key=dst, CopySource={"Bucket": BUCKET, "Key": r["key"]}
        )
    bad = []
    for r in ie:  # verify every copy before any delete
        dst = DST_PREFIX + r["key"][len(SRC_PREFIX) :]
        try:
            if s3.head_object(Bucket=BUCKET, Key=dst)["ContentLength"] != r["size"]:
                bad.append(dst)
        except Exception:
            bad.append(dst)
    if bad:
        print(
            f"ABORT before delete: {len(bad)} copies failed verification; sources untouched"
        )
        return 3
    for r in ie:
        s3.delete_object(Bucket=BUCKET, Key=r["key"])
    print(f"moved {len(ie)} objects to {DST_PREFIX}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", default=True)
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--confirm-count", type=int)
    ap.add_argument("--workers", type=int, default=16)
    a = ap.parse_args()
    if a.execute and a.confirm_count is None:
        ap.error("--execute requires --confirm-count N (the ie count from the dry run)")
    t0 = time.time()
    s3 = client()
    objs = list_all(s3, SRC_PREFIX)
    with ThreadPoolExecutor(a.workers) as ex:
        rows = list(ex.map(lambda o: classify_one(s3, o), objs))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["key", "size", "label", "ie_hits", "uk_hits"])
        w.writeheader()
        w.writerows(rows)
    labels = Counter(r["label"] for r in rows)
    unread_ext = Counter(
        Path(r["key"]).suffix.lower() or "(none)"
        for r in rows
        if r["label"] == "unreadable"
    )
    print(f"objects: {len(rows)}  labels: {dict(labels)}")
    print(f"unreadable by ext: {dict(unread_ext)}")
    print(f"csv: {OUT}  runtime: {time.time() - t0:.0f}s")
    if a.execute:
        return execute(s3, rows, a.confirm_count)
    return 0


if __name__ == "__main__":
    sys.exit(main())
