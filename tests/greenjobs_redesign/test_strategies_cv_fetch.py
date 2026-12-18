"""strategies_cv_fetch.py: Strategies' CV link -> the Controller's R2 through one run folder (DPA 8.1, 8.2, 8.4, 1.4).

Offline: the link is a file:// URL to a synthetic zip; R2 is the export-bot tests' mock (SigV4 re-checked).
"""

from __future__ import annotations

import io
import json
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import unquote

import pytest

import dpa_guard
import strategies_cv_fetch as cvf

from test_strategies_export_bot import (
    mock,
)  # noqa: F401  (mock admin + mock R2 + R2 env)

PREFIX = "greenjobs-archive/cv_inbox/"


def _zip(path: Path, entries: dict[str, bytes]) -> str:
    with zipfile.ZipFile(path, "w") as z:
        for name, body in entries.items():
            z.writestr(name, body)
    return path.as_uri()


def _keys(mock) -> set[str]:
    return {unquote(k[len(PREFIX) :]) for k in mock.s3 if k.startswith(PREFIX)}


def test_zip_is_extracted_in_the_run_folder_keyed_by_member_and_wiped(
    mock, tmp_path, monkeypatch, capsys
):
    url = _zip(
        tmp_path / "cvs.zip",
        {
            "ie/12345/cv.pdf": b"%PDF-1 a",
            "67890.docx": b"PK-docx",
            "jane.doe@example.ie/My CV.pdf": b"%PDF-1 b",
            "Mary Smith CV.pdf": b"%PDF-1 c",  # no member id or email: kept, under _unmatched/
            "notes.exe": b"MZ",  # not a CV type: skipped
        },
    )
    made: list[Path] = []
    real = tempfile.mkdtemp

    def spy(*a, **k):
        made.append(Path(real(*a, **k)))
        return str(made[-1])

    monkeypatch.setattr(dpa_guard.tempfile, "mkdtemp", spy)
    assert cvf.main(["--url", url, "--site", "ie", "--live", "--r2"]) == 0
    keys = _keys(mock)
    assert {
        "ie/12345/cv.pdf",
        "ie/67890/67890.docx",
        "ie/jane.doe@example.ie/My CV.pdf",
    } <= keys
    assert sum(k.startswith("ie/_unmatched/") for k in keys) == 1 and len(keys) == 4
    assert mock.s3_bad_sig == 0
    out = capsys.readouterr().out
    assert "4 CV file(s)" in out and "3 keyed by member, 1 under _unmatched/" in out
    for leak in ("jane.doe", "Mary", "Smith", "My CV"):
        assert leak not in out
    assert len(made) == 1 and not made[0].exists(), "the run folder is wiped"


def test_live_needs_the_signed_marker_and_r2_before_any_upload(
    mock, tmp_path, monkeypatch, capsys
):
    url = _zip(tmp_path / "cvs.zip", {"12345.pdf": b"%PDF"})
    monkeypatch.setattr(dpa_guard, "DPA_MARKER", tmp_path / "absent.json")
    assert cvf.main(["--url", url, "--site", "ie", "--live", "--r2"]) == 2
    assert "DPA is signed" in capsys.readouterr().out
    assert cvf.main(["--url", url, "--site", "ie", "--live"]) == 2  # no --r2
    assert cvf.main(["--url", url, "--site", "ie"]) == 0  # dry run: plan only
    assert not mock.s3 and mock.requests == 0


def test_unsafe_zip_and_bad_urls_are_refused(mock, tmp_path, monkeypatch):
    evil = _zip(tmp_path / "evil.zip", {"../../escape.pdf": b"%PDF"})
    assert cvf.main(["--url", evil, "--site", "ie", "--live", "--r2"]) == 3
    assert not mock.s3
    for bad in ("http://example.com/cvs.zip", "ftp://x/y.zip"):
        assert cvf.main(["--url", bad, "--site", "ie"]) == 2
    monkeypatch.setattr(
        dpa_guard, "TEST_ROOTS", []
    )  # a file outside the run folder is member data elsewhere
    stray = _zip(tmp_path / "stray.zip", {"12345.pdf": b"%PDF"})
    assert cvf.main(["--url", stray, "--site", "ie"]) == 2


def test_single_cv_needs_a_member_and_is_keyed_by_it(mock, tmp_path):
    p = tmp_path / "one.pdf"
    p.write_bytes(b"%PDF-1.7 single")
    assert cvf.main(["--url", p.as_uri(), "--site", "uk", "--live", "--r2"]) == 2
    assert (
        cvf.main(
            ["--url", p.as_uri(), "--site", "uk", "--live", "--r2", "--member", "4321"]
        )
        == 0
    )
    assert _keys(mock) == {"uk/4321/cv.pdf"}


# --------------------------------------------------------------------------- password-protected zip (plan: password sent separately)


def _encrypted_zip(tmp_path: Path, password: str) -> str:
    import shutil as _sh
    import subprocess

    if not _sh.which("zip"):
        pytest.skip("the zip CLI is needed to build a ZipCrypto fixture")
    src = tmp_path / "src"
    for rel, body in {"ie/12345/cv.pdf": b"%PDF-1 enc a", "jane.doe@example.ie/Jane Doe CV.pdf": b"%PDF-1 enc b"}.items():
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_bytes(body)
    out = tmp_path / "enc.zip"
    subprocess.run(["zip", "-q", "-r", "-P", password, str(out), "."], cwd=src, check=True,
                   stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace")
    _sh.rmtree(src)
    return out.as_uri()


def _spy_run_folders(monkeypatch) -> list[Path]:
    made: list[Path] = []
    real = tempfile.mkdtemp

    def spy(*a, **k):
        made.append(Path(real(*a, **k)))
        return str(made[-1])

    monkeypatch.setattr(dpa_guard.tempfile, "mkdtemp", spy)
    return made


def test_encrypted_zip_with_the_right_password_extracts(mock, tmp_path, monkeypatch, capsys):
    url = _encrypted_zip(tmp_path, "s3cret-Pw!")
    made = _spy_run_folders(monkeypatch)
    monkeypatch.setenv("GJ_CV_ZIP_PASSWORD", "s3cret-Pw!")
    assert cvf.main(["--url", url, "--site", "ie", "--live", "--r2"]) == 0
    assert _keys(mock) == {"ie/12345/cv.pdf", "ie/jane.doe@example.ie/Jane Doe CV.pdf"}
    cap = capsys.readouterr()
    assert "s3cret-Pw!" not in cap.out + cap.err and "jane.doe" not in cap.out + cap.err
    assert made and not any(p.exists() for p in made)


def test_password_from_stdin_never_argv(mock, tmp_path, monkeypatch):
    import io as _io

    url = _encrypted_zip(tmp_path, "pw-from-stdin")
    monkeypatch.delenv("GJ_CV_ZIP_PASSWORD", raising=False)
    monkeypatch.setattr("sys.stdin", _io.StringIO("pw-from-stdin\n"))
    assert cvf.main(["--url", url, "--site", "ie", "--live", "--r2", "--password-stdin"]) == 0
    with pytest.raises(SystemExit):  # there is no argv form of the password
        cvf.main(["--url", url, "--site", "ie", "--password", "x"])


def test_wrong_password_that_slips_the_zipcrypto_check_still_says_password(
    mock, tmp_path, monkeypatch, capsys
):
    """ZipCrypto's 1-byte check passes a wrong password ~1 in 256 times; the read then fails CRC (CI run 50263371420)."""
    import zipfile as _zf

    url = _encrypted_zip(tmp_path, "the-right-one")
    monkeypatch.setenv("GJ_CV_ZIP_PASSWORD", "wrong-password")

    def crc_fail(self, *a, **k):
        raise _zf.BadZipFile(
            "Bad CRC-32 for file 'jane.doe@example.ie/Jane Doe CV.pdf'"
        )

    monkeypatch.setattr(_zf.ZipFile, "open", crc_fail)
    assert cvf.main(["--url", url, "--site", "ie", "--live", "--r2"]) == 3
    text = "".join(capsys.readouterr())
    assert "password-protected" in text
    for leak in ("jane.doe", "Jane Doe", "wrong-password", "the-right-one"):
        assert leak not in text
    assert not any(k.endswith(".pdf") for k in mock.s3)


@pytest.mark.parametrize("password", [None, "wrong-password"])
def test_encrypted_zip_wrong_or_missing_password_fails_loud_masked_and_wiped(
    mock, tmp_path, monkeypatch, capsys, password
):
    url = _encrypted_zip(tmp_path, "the-right-one")
    made = _spy_run_folders(monkeypatch)
    if password:
        monkeypatch.setenv("GJ_CV_ZIP_PASSWORD", password)
    else:
        monkeypatch.delenv("GJ_CV_ZIP_PASSWORD", raising=False)
    assert cvf.main(["--url", url, "--site", "ie", "--live", "--r2"]) == 3
    cap = capsys.readouterr()
    text = cap.out + cap.err
    assert "password-protected" in text
    for leak in ("jane.doe", "Jane Doe", "example.ie", "12345", "wrong-password", "the-right-one"):
        assert leak not in text
    assert not any(k.endswith(".pdf") for k in mock.s3), "nothing uploaded"
    assert made and not any(
        p.exists() for p in made
    ), "the run folder is wiped after the failure"


def test_resume_skips_keys_already_in_r2_and_uploads_only_new_ones(
    mock, tmp_path, capsys, monkeypatch
):
    """Resume by key: a second run lists R2 (paginated), skips every stored key, uploads only the new file."""
    monkeypatch.setattr(
        mock, "s3_page", 1, raising=False
    )  # force ListObjectsV2 pagination in the mock
    first = {"ie/111/cv.pdf": b"%PDF-1 a", "ie/222/cv.pdf": b"%PDF-1 b"}
    url = _zip(tmp_path / "a.zip", first)
    assert cvf.main(["--url", url, "--site", "ie", "--live", "--r2"]) == 0
    assert _keys(mock) == {"ie/111/cv.pdf", "ie/222/cv.pdf"}
    capsys.readouterr()

    stored = dict(mock.s3)
    put_calls: list[str] = []
    real_put = cvf.bot.R2.put_file

    def spy(self, rel, *a, **k):
        put_calls.append(rel)
        return real_put(self, rel, *a, **k)

    monkeypatch.setattr(cvf.bot.R2, "put_file", spy)
    url2 = _zip(tmp_path / "b.zip", {**first, "ie/333/cv.pdf": b"%PDF-1 new"})
    assert (
        cvf.main(
            ["--url", url2, "--site", "ie", "--live", "--r2", "--progress-every", "1"]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert put_calls == [
        "ie/333/cv.pdf"
    ], "only the new key is uploaded; existing keys are skipped"
    assert "ie/333/cv.pdf" in _keys(mock) and len(_keys(mock)) == 3
    for k, v in stored.items():
        assert mock.s3[k] == v, "existing objects untouched"
    assert "2 already in R2 (skipped), 0 failed" in out
    assert (
        out.count("progress ie:") == 3
        and "progress ie: 3/3 done, 2 skipped, 0 failed" in out
    )
    assert mock.s3_bad_sig == 0

    put_calls.clear()  # a third identical run is a no-op
    assert cvf.main(["--url", url2, "--site", "ie", "--live", "--r2"]) == 0
    assert put_calls == [] and "3 already in R2 (skipped)" in capsys.readouterr().out


def test_failed_upload_is_counted_and_exits_transport(
    mock, tmp_path, capsys, monkeypatch
):
    def boom(self, rel, *a, **k):
        raise cvf.bot.TransportError("R2 PUT HTTP 500")

    monkeypatch.setattr(cvf.bot.R2, "put_file", boom)
    url = _zip(tmp_path / "a.zip", {"ie/111/cv.pdf": b"%PDF"})
    assert (
        cvf.main(["--url", url, "--site", "ie", "--live", "--r2"]) == cvf.EXIT_TRANSPORT
    )
    assert "1 failed" in capsys.readouterr().out


def test_resume_reuploads_a_same_size_object_whose_md5_differs(mock, tmp_path, monkeypatch, capsys):
    """Size-equal but MD5-different stored object (single-part ETag) is re-uploaded, not skipped."""
    url = _zip(tmp_path / "a.zip", {"ie/111/cv.pdf": b"%PDF-1 a"})
    assert cvf.main(["--url", url, "--site", "ie", "--live", "--r2"]) == 0
    capsys.readouterr()
    put_calls: list[str] = []
    real_put = cvf.bot.R2.put_file
    monkeypatch.setattr(cvf.bot.R2, "put_file", lambda self, rel, *a, **k: (put_calls.append(rel), real_put(self, rel, *a, **k))[1])
    url2 = _zip(tmp_path / "b.zip", {"ie/111/cv.pdf": b"%PDF-1 b"})  # same size, different bytes
    assert cvf.main(["--url", url2, "--site", "ie", "--live", "--r2"]) == 0
    assert put_calls == ["ie/111/cv.pdf"] and "0 already in R2 (skipped)" in capsys.readouterr().out


def test_already_stored_falls_back_to_size_for_multipart_etag(tmp_path):
    f = tmp_path / "cv.pdf"
    f.write_bytes(b"abc")
    assert cvf.already_stored({"size": 3, "etag": "deadbeef-2"}, f)
    assert not cvf.already_stored({"size": 4, "etag": "deadbeef-2"}, f)
    assert not cvf.already_stored({"size": 3, "etag": "0" * 32}, f)
    assert not cvf.already_stored(None, f)


def test_works_html_and_template_cvs_are_kept_and_html_never_renders(mock, tmp_path, monkeypatch):
    """7 Dec UK zip: 21 .wps, 6 .htm/.html and 2 .dotx were dropped by the first extension list."""
    url = _zip(
        tmp_path / "cvs.zip",
        {"a.wps": b"\xd0\xcf", "b.htm": b"<script>x</script>", "c.HTML": b"<p>", "d.dotx": b"PK", "e.exe": b"MZ"},
    )
    types: dict[str, str] = {}
    real_put = cvf.bot.R2.put_file

    def spy(self, rel, f, digest, ctype, *a, **k):
        types[Path(rel).suffix] = ctype
        return real_put(self, rel, f, digest, ctype, *a, **k)

    monkeypatch.setattr(cvf.bot.R2, "put_file", spy)
    assert cvf.main(["--url", url, "--site", "uk", "--live", "--r2"]) == 0
    keys = _keys(mock)
    assert len(keys) == 4 and not any(k.endswith(".exe") for k in keys)
    assert types[".htm"] == types[".html"] == "application/octet-stream"
