"""CV files labelled by member email (final check 25 Nov, operator risk 2): email -> CandidatePK via the same site's
registration report, exact + case-insensitive; 0 or >1 matches refused and listed, never guessed.
Synthetic fixtures only (fake people)."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_accounts_import as T  # noqa: E402

ai = T.ai
PDF = T.F / "cvs/ie/5001/ana_cv.pdf"


def _ie(
    cv_dir: Path, extra: list[str] | None = None, reg: Path | None = None
) -> list[str]:
    a = list(T.IE_ARGS)
    a[a.index("--cv-dir") + 1] = str(cv_dir)
    if reg is not None:
        a[a.index("--registration-csv") + 1] = str(reg)
    return a + ["--skip-cross-site-gate"] + (extra or [])  # single-site fixture; not a cross-site test


def _dir_with(tmp_path: Path, *names: str) -> Path:
    d = tmp_path / "cvs"
    d.mkdir(exist_ok=True)
    for n in names:
        (d / n).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(PDF, d / n)
    return d


def test_email_keyed_index_maps_case_insensitive(tmp_path):
    d = _dir_with(tmp_path, "a.pdf")
    idx = tmp_path / "index.csv"
    idx.write_text(
        "Email,path\nANA.TEST@example.COM,a.pdf\n"
    )  # registration has Ana.Test@Example.com (5001)
    plan = tmp_path / "plan.json"
    code, s = ai.run(_ie(d, ["--cv-index", str(idx), "--cv-manifest-out", str(plan)]))
    assert code == 0 and s["stats"]["cv_found"] == 1 and s["stats"]["cv_ambiguous"] == 0
    assert s["cv_unmatched"] == [] and s["stats"]["cv_unmatched"] == 0
    cvs = json.loads(plan.read_text())["cvs"]
    assert len(cvs) == 1 and cvs[0]["path"] == str((d / "a.pdf").resolve())


def test_email_in_candidate_column_and_email_named_layout(tmp_path):
    d = _dir_with(tmp_path, "x.pdf")
    idx = tmp_path / "index.csv"
    idx.write_text("CandidatePK,path\nana.test@example.com,x.pdf\n")
    code, s = ai.run(_ie(d, ["--cv-index", str(idx)]))
    assert code == 0 and s["stats"]["cv_found"] == 1
    lay = tmp_path / "lay"
    (lay / "ie").mkdir(parents=True)
    shutil.copy(PDF, lay / "ie" / "Ana.Test@example.com.pdf")
    code, s = ai.run(_ie(lay))
    assert code == 0 and s["stats"]["cv_found"] == 1 and s["stats"]["cv_unmatched"] == 0


def test_duplicate_email_refused_never_guessed(tmp_path):
    reg = tmp_path / "ie_registration.csv"
    lines = (T.F / "ie_registration.csv").read_text().splitlines()
    dup = next(line for line in lines if line.startswith("IE,5005,")).replace(
        "IE,5005,", "IE,5007,", 1
    )
    reg.write_text("\n".join([*lines, dup]) + "\n")
    d = _dir_with(tmp_path, "o.pdf")
    idx = tmp_path / "index.csv"
    idx.write_text("Email,path\nold.timer@example.org,o.pdf\n")
    code, s = ai.run(_ie(d, ["--cv-index", str(idx)], reg=reg))
    assert code == 0 and s["stats"]["cv_found"] == 0
    amb = {a["candidate_id"]: a["reason"] for a in s["cv_ambiguous"]}
    assert amb == {
        "5005": "email_matches_several_candidates",
        "5007": "email_matches_several_candidates",
    }


def test_cross_site_email_not_matched(tmp_path):
    d = _dir_with(tmp_path, "a.pdf")
    idx = tmp_path / "index.csv"
    # ana.test is an IE member only; on the UK run the email must not match anyone
    idx.write_text("Email,path\nana.test@example.com,a.pdf\n")
    uk = [
        "--site",
        "uk",
        "--registration-csv",
        str(T.F / "uk_registration.csv"),
        "--cv-dir",
        str(d),
        "--cv-index",
        str(idx),
    ]
    code, s = ai.run(uk)
    assert code == 0 and s["stats"]["cv_found"] == 0 and s["stats"]["cv_unmatched"] == 1
    # shared@example.com exists on IE (5002) and UK (7001): the IE run links only the IE holder, no ambiguity
    idx.write_text("Email,path\nshared@example.com,a.pdf\n")
    code, s = ai.run(_ie(d, ["--cv-index", str(idx)]))
    assert code == 0 and s["stats"]["cv_found"] == 1 and s["cv_ambiguous"] == []


def test_unknown_email_listed_masked(tmp_path):
    d = _dir_with(tmp_path, "a.pdf", "ie/nobody.here@example.net.pdf")
    idx = tmp_path / "index.csv"
    idx.write_text("Email,path\nnobody.here@example.net,a.pdf\n")
    code, s = ai.run(_ie(d, ["--cv-index", str(idx)]))
    assert code == 0 and s["stats"]["cv_found"] == 0
    assert s["cv_unmatched"] == [
        {
            "source": "index",
            "line": 2,
            "email": "n***@e***.net",
            "reason": "email_no_candidate_on_site",
        }
    ]
    code, s = ai.run(_ie(d))  # layout mode: <site>/<email>.pdf
    assert (
        code == 0
        and s["stats"]["cv_unmatched"] == 1
        and s["cv_unmatched"][0]["source"] == "layout"
    )
    assert "nobody.here" not in json.dumps(
        s
    )  # the summary never carries the plain address
