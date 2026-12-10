"""Correspondence library: every client email stored verbatim, timestamped, and checked against before a claim ships.

description: Timestamped, sha-pinned client correspondence library (ingest, search, verify drafts, decision log, stats).
inputs: ingest --raw raw_messages.jsonl; search --q TEXT [--from X] [--since D] [--until D] [--json]; verify --draft FILE [--json]; decision add --kind assumption|decision --text T --basis msg:<id>|operator:<date quote>|none --by claude|operator [--supersedes D0001]; decision list; stats [--json]; all take [--lib DIR] (default GreenJobs correspondence folder).
outputs: DIR/messages/<YYYY-MM-DD>_<HHMM>_<sender>_<msgid12>.txt (header + verbatim body + sha256), DIR/index.jsonl, DIR/INDEX.md, DIR/thread.json (answer_map format), DIR/decisions.jsonl (append-only); verify exits 1 on any CONTRADICTED, 3 on bad input.

Directive: directives/crm_and_pm/correspondence_library.md. Stdlib only; no network, no LLM, no spend.
Reuses execution/infrastructure/answer_map.py text utilities (tokens, sentences) so the library and the answer map
normalise text the same way; thread.json feeds `answer_map.py build --thread`.
"""

from __future__ import annotations

import argparse
import email.utils
import hashlib
import json
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from execution.infrastructure.answer_map import sentences, tokens  # noqa: E402

DEFAULT_LIB = (
    ROOT / "deliverables" / "greenjobs_migration_2026-11-06" / "correspondence"
)
PROJECT = "greenjobs"
US_DOMAINS = ("prodcraft.fyi",)
US_MARKERS = ("debolshop",)

SUPPORT_COVER = 0.5  # share of the claim's content tokens a library sentence must hold
CONTRA_COVER = 0.6  # a conflicting sentence needs a stronger match before it counts as a contradiction
MIN_SHARED = 2

MONTHS = {
    m: i + 1
    for i, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ]
    )
    for m in names
}
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
ISO_D = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
DAY_MON = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MON + r"\b", re.I)
MON_DAY = re.compile(r"\b" + _MON + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)
WEEKDAY = re.compile(
    r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I
)
NUM_RE = re.compile(r"\d+(?:[.,:]\d+)*")
NEG_RE = re.compile(
    r"\b(not|never|no|cannot|nobody|nothing|none|neither|nor)\b|n't\b", re.I
)
QUOTE_RE = re.compile(r"[\"\u201c]([^\"\u201c\u201d]{3,})[\"\u201d]")

TRIGGERS = {
    "date": re.compile(
        f"{ISO_D.pattern}|{DAY_MON.pattern}|{MON_DAY.pattern}|{WEEKDAY.pattern}", re.I
    ),
    "promise": re.compile(
        r"\b(promis\w*|commit(?:ted|ment)?|undert(?:ook|ake)|guarantee\w*|we will|we'll|i will|i'll|you will|you'll)\b",
        re.I,
    ),
    "you_asked": re.compile(r"\byou (?:asked|requested|wanted)\b", re.I),
    "you_told": re.compile(
        r"\byou (?:told us|told me|said|mentioned|confirmed|wrote)\b", re.I
    ),
    "agreed": re.compile(
        r"\b(as agreed|as discussed|we agreed|agreed (?:that|to|on))\b", re.I
    ),
    "figure": re.compile(r"\d"),
    "quote": QUOTE_RE,
}
THEM_SPEAKER = re.compile(
    r"\byou (?:asked|requested|wanted|told|said|mentioned|confirmed|wrote)\b", re.I
)
US_SPEAKER = re.compile(
    r"\b(?:we|i) (?:promised|said|told you|wrote|committed|confirmed)\b", re.I
)
CLAIM_STOP = {
    "asked",
    "told",
    "said",
    "agreed",
    "promised",
    "promise",
    "mentioned",
    "confirmed",
    "wrote",
    "requested",
    "wanted",
    "discussed",
    "committed",
    "agreed",
    "email",
    "emailed",
    "message",
}
FWD_RE = re.compile(
    r"^-{3,}\s*Forwarded message\s*-{3,}\s*$|^Begin forwarded message:\s*$", re.I | re.M
)
WROTE_RE = re.compile(r"^On [^\n]{3,200}(?:\n[^\n]{0,200})?wrote:\s*$", re.M)
LIST_MARK = re.compile(r"^[ \t]*(?:\d{1,2}[.)]|[-*\u2022])[ \t]+", re.M)
CONTRA_MIN_TOKENS = 2  # claims with fewer content words never contradict
CONTRA_DENSITY = 0.3  # the shared words must also be this share of the library sentence (not one long paragraph)
BASIS_RE = re.compile(r"^(msg:\S+|operator:.+|none)$", re.S)


class LibError(Exception):
    """Bad input (file, json, path). Exit 3."""


# ------------------------------------------------------------------------------------------- helpers
def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def safe_lib(path: str | Path) -> Path:
    p = Path(path)
    p = (p if p.is_absolute() else Path.cwd() / p).resolve()
    if not any(
        p.is_relative_to(r.resolve()) for r in (ROOT, Path(tempfile.gettempdir()))
    ):
        raise LibError(f"refusing to use a library outside the repo or temp dir: {p}")
    return p


def write_if_changed(path: Path, text: str) -> bool:
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def parse_date(value: Any) -> datetime | None:
    """Epoch (s or ms), RFC 2822, ISO 8601 or Gmail/Outlook forward-header dates -> aware UTC datetime."""
    if value is None or value == "":
        return None
    s = re.sub(r"[\u202f\u00a0]", " ", str(value)).strip()
    s = re.sub(r"\s*\((?:UTC|GMT)[^)]*\)$", "", s)  # Outlook "dd/mm/yyyy hh:mm (UTC+00:00)"
    if re.fullmatch(r"\d{10,13}", s):
        n = int(s)
        return datetime.fromtimestamp(n / 1000 if n > 10**11 else n, tz=timezone.utc)
    dt = None
    try:
        dt = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        dt = None
    if dt is None:
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            dt = None
    if dt is None:
        t = re.sub(r"\s+at\s+", " ", s)
        t = re.sub(r"\s*\(?(?!AM\b|PM\b)[A-Z]{2,5}\)?$", "", t).replace(",", "")
        t = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", t)
        for fmt in (
            "%a %b %d %Y %I:%M %p",
            "%A %B %d %Y %I:%M %p",
            "%a %d %b %Y %H:%M",
            "%A %d %B %Y %H:%M",
            "%d %B %Y %H:%M",
            "%d %b %Y %H:%M",
            "%B %d %Y %I:%M %p",
            "%A %B %d %Y %H:%M",
            "%d/%m/%Y %H:%M",
            "%a %b %d %Y",
            "%d %B %Y",
            "%d %b %Y",
        ):
            try:
                dt = datetime.strptime(t.strip(), fmt)
                break
            except ValueError:
                continue
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _get(rec: dict[str, Any], *names: str) -> Any:
    low = {k.lower(): v for k, v in rec.items()}
    payload = rec.get("payload") if isinstance(rec.get("payload"), dict) else {}
    hdrs = rec.get("headers") or payload.get(
        "headers"
    )  # Gmail API shape: [{name, value}]
    if isinstance(hdrs, list):
        hdrs = {
            str(h.get("name", "")).lower(): h.get("value")
            for h in hdrs
            if isinstance(h, dict)
        }
    elif isinstance(hdrs, dict):
        hdrs = {str(k).lower(): v for k, v in hdrs.items()}
    for n in names:
        v = low.get(n.lower())
        if v not in (None, "", []):
            return v
        if hdrs and hdrs.get(n.lower()) not in (None, ""):
            return hdrs[n.lower()]
    return None


def _addr_str(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, list):
        return ", ".join(_addr_str(x) for x in v if x)
    if isinstance(v, dict):
        name, addr = v.get("name") or "", v.get("email") or v.get("address") or ""
        return email.utils.formataddr((name, addr)) if addr else name
    return str(v).strip()


def is_us(from_: str) -> bool:
    addr = email.utils.parseaddr(from_)[1].lower() or from_.lower()
    dom = addr.rsplit("@", 1)[-1]
    return any(dom == d or dom.endswith("." + d) for d in US_DOMAINS) or any(
        m in addr for m in US_MARKERS
    )


def author_of(from_: str) -> str:
    if is_us(from_):
        return "us"
    name, addr = email.utils.parseaddr(from_)
    return name.strip().strip('"') or addr.split("@")[0] or "unknown"


def _slug(s: str, n: int = 24) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", s.lower()).strip("-.")[:n] or "unknown"


def msgid12(mid: str) -> str:
    """12-char file tag. Gmail ids are hex counters that share a prefix within a thread, so take the LAST 12;
    anything else (RFC Message-ID with <>@) is hashed."""
    if re.fullmatch(r"[A-Za-z0-9]{12,}", mid):
        return mid[-12:].lower()
    return hashlib.sha1(mid.encode()).hexdigest()[:12]


def free_path(lib: Path, base: str, mid: str) -> str:
    """base.txt unless another message already owns that file name (tag collision): then base_<n>.txt."""
    n, rel = 1, f"{base}.txt"
    while (lib / rel).exists() and _file_mid(lib / rel) != mid:
        n += 1
        rel = f"{base}_{n}.txt"
    return rel


def _file_mid(p: Path) -> str:
    first = p.read_text(encoding="utf-8").split("\n", 1)[0]
    return first.split(":", 1)[1].strip() if first.startswith("Message-ID:") else ""


def forwarded_origin(body: str) -> tuple[str, str]:
    """(original_from, original_date ISO or raw) of the first forwarded block, else ('', '')."""
    m = FWD_RE.search(body)
    if not m:
        return "", ""
    ofrom = odate = ""
    for ln in body[m.end() :].lstrip("\n").splitlines()[:10]:
        k, _, v = ln.partition(":")
        k = k.strip().lower().strip("*")
        if k == "from" and not ofrom:
            ofrom = v.strip()
        elif k in ("date", "sent") and not odate:
            dt = parse_date(v.strip())
            odate = dt.isoformat() if dt else v.strip()
        if not ln.strip() and (ofrom or odate):
            break
    return ofrom, odate


def own_text(body: str) -> str:
    """Body minus quoted reply history ('>' lines and everything after an 'On ... wrote:' line)."""
    m = WROTE_RE.search(body)
    if m:
        body = body[: m.start()]
    return strip_markers("\n".join(ln for ln in body.splitlines() if not ln.lstrip().startswith(">")))


def strip_markers(text: str) -> str:
    """Drop list numbering ("5. ", "3) ", "- ") at line starts: a list number is not a figure claim."""
    return LIST_MARK.sub("", text)


def normalise(text: str) -> str:
    t = (
        text.lower()
        .replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )
    return re.sub(r"\s+", " ", t).strip()


# ------------------------------------------------------------------------------------------- library io
def load_index(lib: Path) -> dict[str, dict[str, Any]]:
    p = lib / "index.jsonl"
    out: dict[str, dict[str, Any]] = {}
    if not p.exists():
        return out
    for i, ln in enumerate(p.read_text(encoding="utf-8").splitlines()):
        if ln.strip():
            try:
                row = json.loads(ln)
            except json.JSONDecodeError as exc:
                raise LibError(f"bad json in {p} line {i + 1}: {exc}") from exc
            out[row["id"]] = row
    return out


def read_body(lib: Path, rel: str) -> str:
    text = (lib / rel).read_text(encoding="utf-8")
    return text.split("\n\n", 1)[1] if "\n\n" in text else ""


def render_file(row: dict[str, Any], body: str, raw_date: str) -> str:
    hdr = [
        f"Message-ID: {row['id']}",
        f"Thread-ID: {row['thread']}",
        f"Date: {raw_date}",
        f"Date-UTC: {row['date']}",
        f"From: {row['from']}",
        f"To: {row['to']}",
        f"Cc: {row['cc']}",
        f"Subject: {row['subject']}",
        f"Body-SHA256: {row['sha']}",
    ]
    if row.get("original_from") or row.get("original_date"):
        hdr += [
            f"Original-From: {row['original_from']}",
            f"Original-Date: {row['original_date']}",
        ]
    return "\n".join(h.replace("\n", " ") for h in hdr) + "\n\n" + body


def read_raw(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise LibError(f"raw file not found: {path}")
    recs = []
    for i, ln in enumerate(
        path.read_text(encoding="utf-8", errors="replace").splitlines()
    ):
        if not ln.strip():
            continue
        try:
            rec = json.loads(ln)
        except json.JSONDecodeError as exc:
            raise LibError(f"bad json in {path} line {i + 1}: {exc}") from exc
        if not isinstance(rec, dict):
            raise LibError(f"{path} line {i + 1}: expected an object")
        recs.append(rec)
    return recs


# ------------------------------------------------------------------------------------------- ingest
def ingest(raw: Path, lib: Path) -> dict[str, int]:
    recs = read_raw(raw)
    counts = {
        "read": len(recs),
        "new": 0,
        "unchanged": 0,
        "changed": 0,
        "restored": 0,
        "skipped": 0,
    }
    if not recs:
        print("ingest: 0 messages in input; nothing to do")
        return counts
    index = load_index(lib)
    for rec in recs:
        mid = _get(rec, "message_id", "id", "messageId", "message-id")
        body = _get(rec, "body", "body_text", "text", "plain", "snippet")
        if body is None and any(rec.get(k) == "" for k in ("body", "body_text", "text")):
            body = ""  # attachment-only / empty mail is still part of the record
        if not mid or not isinstance(body, str):
            counts["skipped"] += 1
            print(f"skip: record without id or text body (id={mid!r})", file=sys.stderr)
            continue
        mid = str(mid).strip()
        raw_date = str(
            _get(rec, "date", "internalDate", "internal_date", "sent_at", "timestamp")
            or ""
        )
        dt = parse_date(raw_date)
        from_ = _addr_str(_get(rec, "from", "sender"))
        ofrom, odate = forwarded_origin(body)
        if _get(rec, "original_from") or _get(rec, "original_date"):  # the capture already parsed the forward
            ofrom = str(_get(rec, "original_from") or ofrom)
            raw_od = _get(rec, "original_date")
            odt = parse_date(raw_od) if raw_od else None
            odate = odt.isoformat() if odt else str(raw_od or odate)
        sha = sha256(body)
        row = {
            "id": mid,
            "thread": str(_get(rec, "thread_id", "threadId", "thread") or ""),
            "date": dt.isoformat() if dt else "",
            "from": from_,
            "to": _addr_str(_get(rec, "to")),
            "cc": _addr_str(_get(rec, "cc")),
            "subject": str(_get(rec, "subject") or "").replace("\n", " ").strip(),
            "sha": sha,
            "path": "",
            "original_from": ofrom,
            "original_date": odate,
        }
        stamp = dt.strftime("%Y-%m-%d_%H%M") if dt else "0000-00-00_0000"
        sender = _slug(email.utils.parseaddr(from_)[1].split("@")[0] or from_)
        base = f"messages/{stamp}_{sender}_{msgid12(mid)}"
        old = index.get(mid)
        if old is None:
            row["path"] = free_path(lib, base, mid)
            row["versions"] = [{"sha": sha, "path": row["path"]}]
            write_if_changed(lib / row["path"], render_file(row, body, raw_date))
            index[mid] = row
            counts["new"] += 1
            continue
        known = {
            v["sha"]: v["path"]
            for v in old.get("versions", [{"sha": old["sha"], "path": old["path"]}])
        }
        if sha in known:
            if not (
                lib / known[sha]
            ).exists():  # file deleted by hand: restore it, never rewrite a present one
                write_if_changed(
                    lib / known[sha], render_file({**old, "sha": sha}, body, raw_date)
                )
                counts["restored"] += 1
            else:
                counts["unchanged"] += 1
            continue
        n = len(known) + 1
        vpath = free_path(lib, f"{base}_v{n}", mid)
        write_if_changed(
            lib / vpath, render_file({**row, "path": vpath}, body, raw_date)
        )
        old.setdefault("versions", [{"sha": old["sha"], "path": old["path"]}]).append(
            {"sha": sha, "path": vpath}
        )
        old["flag"] = "body_changed"
        counts["changed"] += 1
        print(
            f"FLAG body changed: msg {mid} now has {n} versions (kept all; latest {vpath})",
            file=sys.stderr,
        )
    write_outputs(lib, index)
    print("ingest: " + " ".join(f"{k}={v}" for k, v in counts.items()))
    return counts


def _sort_key(r: dict[str, Any]) -> tuple[str, str]:
    return (r.get("date") or "", r["id"])


def write_outputs(lib: Path, index: dict[str, dict[str, Any]]) -> None:
    rows = sorted(index.values(), key=_sort_key)
    write_if_changed(
        lib / "index.jsonl",
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
    )
    md = [
        "# Correspondence index",
        "",
        "Generated by `execution/crm_and_pm/correspondence_library.py ingest`; do not edit by hand. Dates are UTC.",
        "",
        "| Date (UTC) | From | To | Subject | Message | Flag |",
        "|---|---|---|---|---|---|",
    ]
    cell = lambda s: str(s).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    for r in rows:
        md.append(
            f"| {cell(r['date'][:16].replace('T', ' '))} | {cell(r['from'])} | {cell(r['to'])} | {cell(r['subject'])} "
            f"| [{cell(r['id'])}]({r['path']}) | {cell(r.get('flag', ''))} |"
        )
    write_if_changed(lib / "INDEX.md", "\n".join(md) + "\n")
    msgs = []
    for r in rows:
        latest = r.get("versions", [{"path": r["path"]}])[-1]["path"]
        msgs.append(
            {
                "id": r["id"],
                "author": author_of(r["from"]),
                "date": (r["date"] or "0000-00-00")[:10],
                "subject": r["subject"],
                "body": read_body(lib, latest) if (lib / latest).exists() else "",
                "source": latest,
            }
        )
    thread = {
        "project": PROJECT,
        "messages": [m for m in msgs if m["date"] != "0000-00-00"],
    }
    write_if_changed(
        lib / "thread.json", json.dumps(thread, ensure_ascii=False, indent=1) + "\n"
    )


# ------------------------------------------------------------------------------------------- sentence store
def library_sentences(lib: Path) -> list[dict[str, Any]]:
    out = []
    for r in sorted(load_index(lib).values(), key=_sort_key):
        for v in r.get("versions", [{"path": r["path"]}]):
            p = lib / v["path"]
            if not p.exists():
                continue
            body = own_text(read_body(lib, v["path"]))
            for s in sentences(body):
                out.append(
                    {
                        "id": r["id"],
                        "date": r["date"],
                        "from": r["from"],
                        "path": v["path"],
                        "us": is_us(r["from"]),
                        "original_date": r.get("original_date", ""),
                        "text": s,
                    }
                )
    return out


def _in_range(date: str, since: str | None, until: str | None) -> bool:
    d = (date or "")[:10]
    return (not since or d >= since) and (not until or d <= until)


def search(
    lib: Path, q: str, from_: str | None, since: str | None, until: str | None
) -> list[dict[str, Any]]:
    nq, tq = normalise(q), tokens(q)
    hits = []
    for s in library_sentences(lib):
        if from_ and from_.lower() not in s["from"].lower():
            continue
        if not _in_range(s["date"], since, until):
            continue
        if nq in normalise(s["text"]) or (tq and tq <= tokens(s["text"])):
            hits.append({k: s[k] for k in ("date", "from", "id", "path", "text")})
    return hits


# ------------------------------------------------------------------------------------------- verify
def dates_in(text: str) -> set[str]:
    out = set()
    for y, m, d in ISO_D.findall(text):
        out.add(f"{int(m):02d}-{int(d):02d}")
    for d, mon in DAY_MON.findall(text):
        out.add(f"{MONTHS[mon.lower().rstrip('.')]:02d}-{int(d):02d}")
    for mon, d in MON_DAY.findall(text):
        if 1 <= int(d) <= 31:
            out.add(f"{MONTHS[mon.lower().rstrip('.')]:02d}-{int(d):02d}")
    return out


def numbers_in(text: str) -> set[str]:
    t = ISO_D.sub(" ", text)
    t = DAY_MON.sub(" ", t)
    t = MON_DAY.sub(" ", t)
    out = set()
    for n in NUM_RE.findall(t):
        n = n.replace(",", "")
        if re.fullmatch(r"(19|20)\d\d", n):
            continue
        out.add(n)
    return out


def content_tokens(text: str) -> set[str]:
    return {
        t
        for t in tokens(text)
        if not any(c.isdigit() for c in t) and t not in CLAIM_STOP
    }


def negated(text: str) -> bool:
    return bool(NEG_RE.search(text))


def claim_kinds(sent: str) -> list[str]:
    return [k for k, rx in TRIGGERS.items() if rx.search(sent)]


def _msg_dates(s: dict[str, Any]) -> set[str]:
    out = set()
    for d in (s["date"], s.get("original_date") or ""):
        if re.match(r"\d{4}-\d{2}-\d{2}", d):
            out.add(d[5:10])
    return out


def judge(sent: str, store: list[dict[str, Any]]) -> dict[str, Any]:
    kinds = claim_kinds(sent)
    res: dict[str, Any] = {
        "sentence": sent,
        "kinds": kinds,
        "verdict": "NOT FOUND",
        "evidence": None,
    }
    pool = store
    if THEM_SPEAKER.search(sent):
        pool = [s for s in store if not s["us"]]
    elif US_SPEAKER.search(sent):
        pool = [s for s in store if s["us"]]
    quotes = [normalise(q) for q in QUOTE_RE.findall(sent)]
    if quotes:
        for q in quotes:
            hit = next((s for s in pool if q in normalise(s["text"])), None)
            if hit is None:
                res["note"] = f'quoted phrase not found verbatim: "{q}"'
                return res
            res["evidence"] = hit
        res["verdict"] = "SUPPORTED"
        return res
    ct = content_tokens(sent)
    if len(ct) < MIN_SHARED:
        res["note"] = "too few content words to match"
        return res
    cd, cn, cneg = dates_in(sent), numbers_in(sent), negated(sent)
    scored = []
    for s in pool:
        st = content_tokens(s["text"])
        shared = len(ct & st)
        if shared >= MIN_SHARED:
            scored.append((shared / len(ct), s, shared / len(st)))
    scored.sort(key=lambda x: (-x[0], x[1]["date"]))
    conflict = None
    for cover, s, density in scored:
        if cover < SUPPORT_COVER:
            break
        sd, sn = dates_in(s["text"]), numbers_in(s["text"])
        ok_dates = cd <= (sd | _msg_dates(s))
        ok_nums = cn <= sn
        same_neg = negated(s["text"]) == cneg
        if ok_dates and ok_nums and same_neg:
            res.update(verdict="SUPPORTED", evidence=s, cover=round(cover, 2))
            return res
        if conflict is None and cover >= CONTRA_COVER and density >= CONTRA_DENSITY and len(ct) >= CONTRA_MIN_TOKENS:
            why = []
            if cd and sd and not (cd & (sd | _msg_dates(s))):
                why.append(f"dates {sorted(cd)} vs {sorted(sd)}")
            if cn and sn and not (cn & sn):
                why.append(f"figures {sorted(cn)} vs {sorted(sn)}")
            if not same_neg:
                why.append("negation differs")
            if why:
                conflict = (cover, s, "; ".join(why))
    if conflict:
        res.update(
            verdict="CONTRADICTED",
            evidence=conflict[1],
            cover=round(conflict[0], 2),
            note=conflict[2],
        )
    return res


def load_decisions(lib: Path) -> list[dict[str, Any]]:
    p = lib / "decisions.jsonl"
    if not p.exists():
        return []
    rows = []
    for i, ln in enumerate(p.read_text(encoding="utf-8").splitlines()):
        if ln.strip():
            try:
                rows.append(json.loads(ln))
            except json.JSONDecodeError as exc:
                raise LibError(f"bad json in {p} line {i + 1}: {exc}") from exc
    return rows


def decision_findings(lib: Path) -> list[dict[str, Any]]:
    rows = load_decisions(lib)
    superseded = {r["supersedes"] for r in rows if r.get("supersedes")}
    ids = set(load_index(lib))
    out = []
    for r in rows:
        if r["seq"] in superseded:
            continue
        if r["basis"] == "none":
            out.append(
                {
                    "seq": r["seq"],
                    "kind": r["kind"],
                    "issue": "basis none",
                    "text": r["text"],
                }
            )
        elif r["basis"].startswith("msg:") and r["basis"][4:] not in ids:
            out.append(
                {
                    "seq": r["seq"],
                    "kind": r["kind"],
                    "issue": "basis message not in library",
                    "text": r["text"],
                }
            )
    return out


def verify(lib: Path, draft: Path) -> dict[str, Any]:
    if not draft.exists():
        raise LibError(f"draft not found: {draft}")
    text = draft.read_text(encoding="utf-8", errors="replace")
    text = "\n".join(
        ln for ln in text.splitlines() if not ln.lower().startswith("subject:")
    )
    text = strip_markers(text)
    store = library_sentences(lib)
    results = [judge(s, store) for s in sentences(text) if claim_kinds(s)]
    counts = {
        v: sum(r["verdict"] == v for r in results)
        for v in ("SUPPORTED", "CONTRADICTED", "NOT FOUND")
    }
    return {
        "draft": str(draft),
        "library_messages": len(load_index(lib)),
        "counts": counts,
        "results": results,
        "decisions_without_basis": decision_findings(lib),
    }


def print_verify(res: dict[str, Any]) -> None:
    for r in res["results"]:
        line = f"{r['verdict']}: {r['sentence']}"
        e = r.get("evidence")
        if e:
            line += f"\n    -> msg {e['id']} {e['date'][:16]} ({e['path']}): \"{e['text']}\""
        if r.get("note"):
            line += f"\n    note: {r['note']}"
        print(line)
    for d in res["decisions_without_basis"]:
        print(f"DECISION {d['seq']} ({d['kind']}): {d['issue']}: {d['text']}")
    c = res["counts"]
    print(
        f"verify: claims={len(res['results'])} supported={c['SUPPORTED']} contradicted={c['CONTRADICTED']} "
        f"not_found={c['NOT FOUND']} decisions_flagged={len(res['decisions_without_basis'])} "
        f"library_messages={res['library_messages']}"
    )


# ------------------------------------------------------------------------------------------- decisions
def decision_add(
    lib: Path, kind: str, text: str, basis: str, by: str, supersedes: str | None
) -> dict[str, Any]:
    if not text.strip():
        raise LibError("decision text is empty")
    if not BASIS_RE.match(basis.strip()):
        raise LibError('basis must be "msg:<id>", "operator:<date quote>" or "none"')
    rows = load_decisions(lib)
    if supersedes and supersedes not in {r["seq"] for r in rows}:
        raise LibError(f"supersedes {supersedes}: no such decision")
    row = {
        "seq": f"D{len(rows) + 1:04d}",
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kind": kind,
        "text": text.strip(),
        "basis": basis.strip(),
        "by": by,
        "supersedes": supersedes,
    }
    lib.mkdir(parents=True, exist_ok=True)
    with (lib / "decisions.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def decision_list(lib: Path) -> None:
    rows = load_decisions(lib)
    superseded = {r["supersedes"] for r in rows if r.get("supersedes")}
    for r in rows:
        state = "superseded" if r["seq"] in superseded else "active"
        sup = f" supersedes {r['supersedes']}" if r.get("supersedes") else ""
        print(
            f"{r['seq']} {r['ts']} {r['kind']} by {r['by']} [{state}]{sup} basis={r['basis']}: {r['text']}"
        )
    print(f"decisions: {len(rows)} ({len(rows) - len(superseded)} active)")


# ------------------------------------------------------------------------------------------- stats
def stats(lib: Path) -> dict[str, Any]:
    rows = sorted(load_index(lib).values(), key=_sort_key)
    per: dict[str, dict[str, int]] = {}
    for r in rows:
        sender = email.utils.parseaddr(r["from"])[1].lower() or r["from"] or "unknown"
        month = r["date"][:7] or "unknown"
        per.setdefault(sender, {})
        per[sender][month] = per[sender].get(month, 0) + 1
    dated = [r["date"] for r in rows if r["date"]]
    return {
        "messages": len(rows),
        "senders": len(per),
        "first": min(dated) if dated else None,
        "last": max(dated) if dated else None,
        "flagged": sum(1 for r in rows if r.get("flag")),
        "per_sender_month": per,
    }


# ------------------------------------------------------------------------------------------- cli
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--lib", default=str(DEFAULT_LIB), help="library folder")
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("ingest")
    i.add_argument("--raw", required=True)
    s = sub.add_parser("search")
    s.add_argument("--q", required=True)
    s.add_argument("--from", dest="from_")
    s.add_argument("--since")
    s.add_argument("--until")
    s.add_argument("--json", action="store_true")
    v = sub.add_parser("verify")
    v.add_argument("--draft", required=True)
    v.add_argument("--json", action="store_true")
    d = sub.add_parser("decision")
    dsub = d.add_subparsers(dest="dcmd", required=True)
    da = dsub.add_parser("add")
    da.add_argument("--kind", required=True, choices=["assumption", "decision"])
    da.add_argument("--text", required=True)
    da.add_argument("--basis", required=True)
    da.add_argument("--by", required=True, choices=["claude", "operator"])
    da.add_argument("--supersedes")
    dsub.add_parser("list")
    st = sub.add_parser("stats")
    st.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        lib = safe_lib(a.lib)
        if a.cmd == "ingest":
            ingest(Path(a.raw), lib)
        elif a.cmd == "search":
            hits = search(lib, a.q, a.from_, a.since, a.until)
            if a.json:
                print(json.dumps(hits, ensure_ascii=False, indent=1))
            else:
                for h in hits:
                    print(
                        f"{h['date'][:16]} {h['from']} msg {h['id']} ({h['path']}): {h['text']}"
                    )
                print(f"search: {len(hits)} sentences")
        elif a.cmd == "verify":
            res = verify(lib, Path(a.draft))
            if a.json:
                print(json.dumps(res, ensure_ascii=False, indent=1))
            else:
                print_verify(res)
            return 1 if res["counts"]["CONTRADICTED"] else 0
        elif a.cmd == "decision":
            if a.dcmd == "add":
                row = decision_add(lib, a.kind, a.text, a.basis, a.by, a.supersedes)
                print(f"decision: appended {row['seq']} at {row['ts']}")
            else:
                decision_list(lib)
        elif a.cmd == "stats":
            res = stats(lib)
            if a.json:
                print(json.dumps(res, ensure_ascii=False, indent=1))
            else:
                print(
                    f"messages={res['messages']} senders={res['senders']} first={res['first']} "
                    f"last={res['last']} flagged={res['flagged']}"
                )
                for sender, months in sorted(res["per_sender_month"].items()):
                    print(
                        f"  {sender}: "
                        + ", ".join(f"{m} {n}" for m, n in sorted(months.items()))
                    )
    except LibError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
