"""Strategies' secure CV download link -> the Controller's R2, through one temporary run folder (DPA 8.1, 8.2).

description: Streams the file behind Strategies' CV link into this run's gj_run_ folder (dpa_guard.RunDir), and
  uploads each CV to the Controller's R2 under <prefix>/<site>/<CandidatePK or email>/<file>, the layout
  accounts_import.py --cv-dir matches (pull that prefix into $GJ_RUN_DIR for the import). A zip is extracted
  inside the run folder (zip-slip and size guarded). Each member's id or email comes from the path in the zip:
  <site>/<member>/<file>, <member>/<file>, or a flat <member>.<ext>. A file with no readable member goes under
  <site>/_unmatched/ so nothing is lost, and it is counted. The run folder is deleted afterwards on every exit path.
  Dry run by default: it checks the arguments and prints the plan, with no network and no file written.
inputs: --url (https; http only for localhost; file:// only inside the run folder or a test fixture), --site ie|uk,
  --live, --r2 (required with --live), --r2-prefix (default cv_inbox), --member ID|EMAIL (a single non-zip file),
  --progress-every N (default 500; resume: keys already in R2 with the same size are skipped);
  the zip password from env GJ_CV_ZIP_PASSWORD or --password-stdin (never an argument; ZipCrypto zips; AES refused);
  R2 env as for strategies_export_bot.py (R2_BUCKET, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ENDPOINT or
  CLOUDFLARE_ACCOUNT_ID); the signed-DPA marker .tmp/greenjobs_dpa_signed.json for --live.
outputs: R2 objects (x-amz-meta-sha256); stdout counts only (files, bytes, matched, unmatched), never a file name
  or an unmasked email; one deletion-log line per run.
exit codes: 0 ok, 2 usage or refusal (no marker, no --r2, bad URL), 3 not a usable download (empty, too big,
  unsafe zip), 5 transport failure.

Directive: directives/gtm_client_workflows/greenjobs_redesign.md ("DPA guards", CV link).
"""

from __future__ import annotations

import argparse
import hashlib
import mimetypes
import os
import re
import shutil
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote, urlsplit

try:  # optional, as in strategies_export_bot.py
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # env vars set by the shell work without it
    pass

import requests

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import dpa_guard  # noqa: E402
import strategies_export_bot as bot  # noqa: E402  (its R2 client and redacting Out)

EXIT_OK, EXIT_USAGE, EXIT_DATA, EXIT_TRANSPORT = 0, 2, 3, 5
MAX_DOWNLOAD = 12 * 1024**3  # 12 GiB: one site archive (5105.zip = 7.7 GiB, 7 Dec)
MAX_FILE = 25 * 1024**2  # one CV
MAX_MEMBERS = 200_000
# .wps (MS Works), .htm/.html (CV saved as a web page) and .dotx (Word template) were in the 7 Dec UK zip: 29 files
# the first list dropped. Any document type a member could have uploaded is kept; staff sort the odd ones by hand.
CV_EXT = {".pdf", ".doc", ".docx", ".rtf", ".odt", ".txt", ".wps", ".htm", ".html", ".dotx"}
# Never store a member file as something a browser renders (stored XSS if R2 ever serves it inline).
NO_RENDER = {".htm", ".html"}
ID_RE = re.compile(r"^[0-9]{1,12}$")
EMAIL_RE = re.compile(r"^[^\s@/\\]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")
SITES = ("ie", "uk")


def already_stored(obj: dict | None, f: Path) -> bool:
    """Size must match; a single-part ETag (32 hex) must also equal the local MD5."""
    if not obj or obj["size"] != f.stat().st_size:
        return False
    etag = (obj.get("etag") or "").strip('"').lower()
    if re.fullmatch(r"[0-9a-f]{32}", etag):
        return etag == hashlib.md5(f.read_bytes()).hexdigest()
    return True


class DataError(Exception):
    """The download is not a usable CV file or archive (exit 3)."""


def check_url(url: str) -> str:
    u = urlsplit(url)
    if u.scheme == "https" and u.hostname:
        return "https"
    if u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost"):
        return "http"
    if u.scheme == "file":
        dpa_guard.require_member_input(unquote(u.path), "--url file:// (member data)")
        return "file"
    raise bot.Refusal(
        "refused: --url must be https (http only for localhost; file:// only in the run folder)"
    )


RANGE_CHUNK = 64 * 1024 * 1024


def _range_get(url: str, start: int, end: int) -> requests.Response:
    return requests.get(
        url, headers={"Range": f"bytes={start}-{end}"}, timeout=(15, 300)
    )


def fetch_ranged(url: str, dest: Path, workers: int = 8, tries: int = 6) -> int | None:
    """Download by parallel HTTP Range requests (Google Drive serves byte ranges when a whole-file GET hits its
    download quota). Returns bytes, or None when the server does not serve ranges (caller then streams normally).
    Every chunk must come back 206, non-HTML, exact length; the file is assembled at its offsets in dest.
    """
    try:
        probe = _range_get(url, 0, 0)
    except requests.RequestException:
        return None
    cr = probe.headers.get("Content-Range", "")
    if (
        probe.status_code != 206
        or "html" in probe.headers.get("Content-Type", "")
        or "/" not in cr
    ):
        return None
    total = int(cr.rsplit("/", 1)[1])
    if total > MAX_DOWNLOAD:
        raise DataError("download larger than the cap")
    with dest.open("wb") as fh:
        fh.truncate(total)

    def chunk(start: int) -> int:
        end = min(start + RANGE_CHUNK, total) - 1
        last = "no answer"
        for attempt in range(tries):
            try:
                r = _range_get(url, start, end)
                body = r.content
                if (
                    r.status_code == 206
                    and "html" not in r.headers.get("Content-Type", "")
                    and len(body) == end - start + 1
                ):
                    fd = os.open(dest, os.O_WRONLY)
                    try:
                        os.pwrite(fd, body, start)
                    finally:
                        os.close(fd)
                    return len(body)
                last = f"HTTP {r.status_code}"
            except requests.RequestException as e:
                last = type(e).__name__
            time.sleep(min(60, 2**attempt))
        raise bot.TransportError(f"CV link range failed after {tries} tries: {last}")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        got = sum(pool.map(chunk, range(0, total, RANGE_CHUNK)))
    if got != total or dest.stat().st_size != total:
        raise bot.TransportError("CV link ranged download incomplete")
    return total


def fetch(url: str, dest: Path) -> int:
    """Stream the link into dest (inside the run folder). Returns bytes."""
    n = 0
    if urlsplit(url).scheme == "file":
        src = Path(unquote(urlsplit(url).path))
        if src.stat().st_size > MAX_DOWNLOAD:
            raise DataError("download larger than the cap")
        shutil.copyfile(src, dest)
        return dest.stat().st_size
    ranged = fetch_ranged(url, dest)
    if ranged is not None:
        return ranged
    try:
        with requests.get(url, stream=True, timeout=(15, 300)) as r:
            if r.status_code != 200:
                raise bot.TransportError(f"CV link answered HTTP {r.status_code}")
            with dest.open("wb") as fh:
                for chunk in r.iter_content(1024 * 1024):
                    n += len(chunk)
                    if n > MAX_DOWNLOAD:
                        raise DataError("download larger than the cap")
                    fh.write(chunk)
    except requests.RequestException as e:
        raise bot.TransportError(f"CV link: {type(e).__name__}") from None
    return n


def member_of(parts: list[str], site: str) -> str | None:
    """CandidatePK or email from a path inside the archive, as accounts_import.py's cv layout expects."""
    if len(parts) >= 2 and parts[0].lower() == site:
        parts = parts[1:]
    cand = parts[0] if len(parts) >= 2 else Path(parts[0]).stem
    cand = cand.strip()
    if ID_RE.match(cand):
        return cand
    if EMAIL_RE.match(cand):
        return cand.lower()
    return None


def extract(archive: Path, into: Path, password: str | None = None) -> list[Path]:
    """Safe extract: no absolute paths or '..', per-file and total caps, CV extensions only. A password-protected zip
    (standard ZipCrypto) opens with `password`; a wrong or missing password, or AES encryption, is a DataError whose
    message never names a member (a CV file name can carry a member's name or email)."""
    out: list[Path] = []
    total = 0
    with zipfile.ZipFile(archive) as z:
        if password:
            z.setpassword(password.encode("utf-8"))
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > MAX_MEMBERS:
            raise DataError("archive has too many files")
        for i in infos:
            target = (into / i.filename).resolve()
            if not target.is_relative_to(into.resolve()):
                raise DataError("archive entry escapes the run folder")
            if Path(i.filename).suffix.lower() not in CV_EXT:
                continue
            if i.file_size > MAX_FILE:
                raise DataError("an archive entry is larger than the per-CV cap")
            total += i.file_size
            if total > MAX_DOWNLOAD:
                raise DataError("archive expands beyond the cap")
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with z.open(i) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
            except RuntimeError:  # zipfile: "Bad password for file ..." / "... is encrypted, password required ..."
                raise DataError(
                    "the zip is password-protected and the password is missing or wrong "
                    "(set GJ_CV_ZIP_PASSWORD or pass --password-stdin)"
                ) from None
            except NotImplementedError:  # AES-encrypted members: zipfile reads ZipCrypto only
                raise DataError("the zip uses AES encryption, which this tool cannot open: ask Strategies for a "
                                "standard (ZipCrypto) password zip") from None
            except zipfile.BadZipFile:  # its message can name the member
                raise DataError("an archive entry is corrupt (CRC or header check failed)") from None
            out.append(target)
    return out


def run(a: argparse.Namespace, out: bot.Out) -> int:
    if a.site not in SITES:
        raise bot.Refusal(f"--site must be one of {SITES}")
    kind = check_url(a.url)
    if a.member and not (ID_RE.match(a.member) or EMAIL_RE.match(a.member)):
        raise bot.Refusal("--member must be a CandidatePK or an email")
    if not a.live:
        out.say(
            f"dry run: would fetch one {kind} link for {a.site} and upload each CV to R2 {a.r2_prefix}/{a.site}/; "
            "nothing contacted (add --live --r2)"
        )
        return EXIT_OK
    if not a.r2:
        raise bot.Refusal(
            "refused: --live needs --r2 (CVs go straight to the Controller's R2, DPA 8.1)"
        )
    dpa_guard.require_dpa_signed()  # DPA 1.4: before any network call
    r2 = bot.R2.from_env(a.r2_prefix, out)
    with dpa_guard.RunDir() as d:
        dl = d / "download.bin"
        n = fetch(a.url, dl)
        if n == 0:
            raise DataError("the link returned an empty file")
        if zipfile.is_zipfile(dl):
            files = extract(dl, d / "x", a.zip_password)
            base = d / "x"
        else:
            if not a.member:
                raise bot.Refusal(
                    "a single CV (not a zip) needs --member CandidatePK|email"
                )
            ext = (
                mimetypes.guess_extension(
                    mimetypes.guess_type(urlsplit(a.url).path)[0] or ""
                )
                or ".pdf"
            )
            one = d / "x" / a.site / a.member.lower() / f"cv{ext}"
            one.parent.mkdir(parents=True)
            dl.rename(one)
            files, base = [one], d / "x"
        # Resume by key: list what is already in R2 for this site once (paginated), then skip any key already
        # stored with the same size, so a re-run after an interruption uploads only what is missing.
        existing = {o["rel"]: o for o in r2.list_objects(f"{a.site}/")}
        matched = unmatched = size = skipped = failed = 0
        every = max(1, a.progress_every)

        def one(f: Path) -> tuple[str, bool, int]:
            """Upload one file; returns (status, keyed_by_member, bytes)."""
            parts = list(f.relative_to(base).parts)
            m = member_of(parts, a.site)
            rel = (
                f"{a.site}/{m}/{f.name}"
                if m
                else f"{a.site}/_unmatched/{hashlib.sha256('/'.join(parts).encode()).hexdigest()[:12]}{f.suffix.lower()}"
            )
            if already_stored(existing.get(rel), f):  # already uploaded (resume / idempotent re-run)
                return "skipped", bool(m), 0
            body = f.read_bytes()
            digest = hashlib.sha256(body).hexdigest()
            ctype = (
                "application/octet-stream"
                if f.suffix.lower() in NO_RENDER
                else mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            )
            try:
                r2.put_file(rel, f, digest, ctype)
            except bot.TransportError:  # counted and reported; the re-run resumes it
                return "failed", bool(m), 0
            return "ok", bool(m), len(body)

        # Uploads run in parallel (--workers); R2 calls are stateless requests with their own retries.
        with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
            for idx, (status, keyed, n) in enumerate(pool.map(one, files), 1):
                if status == "skipped":
                    skipped += 1
                elif status == "failed":
                    failed += 1
                else:
                    matched += keyed
                    unmatched += not keyed
                    size += n
                if idx % every == 0:
                    out.say(f"progress {a.site}: {idx}/{len(files)} done, {skipped} skipped, {failed} failed, {size} bytes")
        out.say(
            f"{a.site}: {len(files)} CV file(s), {size} bytes uploaded to R2 {a.r2_prefix}/{a.site}/: "
            f"{matched} keyed by member, {unmatched} under _unmatched/ (staff match them by hand), "
            f"{skipped} already in R2 (skipped), {failed} failed"
        )
        if failed:
            out.say(f"FAIL (transport): {failed} upload(s) failed; re-run the same command to resume")
            return EXIT_TRANSPORT
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Strategies CV link -> the Controller's R2 (dry run by default)"
    )
    ap.add_argument("--url", required=True)
    ap.add_argument("--site", required=True)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--r2", action="store_true")
    ap.add_argument("--r2-prefix", default="cv_inbox")
    ap.add_argument("--member")
    ap.add_argument("--workers", type=int, default=8, help="parallel R2 uploads (default 8)")
    ap.add_argument("--progress-every", type=int, default=500, help="log a progress line every N files")
    ap.add_argument("--password-stdin", action="store_true",
                    help="read the zip password from stdin (one line); else env GJ_CV_ZIP_PASSWORD. Never an argument")
    a = ap.parse_args(argv)
    out = bot.Out()
    a.zip_password = os.environ.get("GJ_CV_ZIP_PASSWORD") or None
    if a.password_stdin:
        a.zip_password = sys.stdin.readline().rstrip("\r\n") or None
    if a.zip_password:
        out.secret(a.zip_password)  # redacted from every line printed
    try:
        return run(a, out)
    except (bot.Refusal, dpa_guard.DpaRefusal) as e:
        out.say(str(e))
        return EXIT_USAGE
    except DataError as e:
        out.say(f"FAIL (download): {e}")
        return EXIT_DATA
    except zipfile.BadZipFile:  # its message can name a member: say nothing more specific
        out.say("FAIL (download): not a readable zip archive")
        return EXIT_DATA
    except bot.TransportError as e:
        out.say(f"FAIL (transport): {e}")
        return EXIT_TRANSPORT


if __name__ == "__main__":
    sys.exit(main())
