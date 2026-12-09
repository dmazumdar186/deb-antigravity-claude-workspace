"""Panel review 24 Nov 2026 (rethink_2026-11-24): importer fixes 2 (alert policy, no confirm mail), 3 (legacy Pending
recruiters keep posting rights, counted in reconcile), 9 (CV linkage by site + CandidatePK, ambiguous refused).
Synthetic fixtures only (fake people)."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_accounts_import as T  # noqa: E402

ai, rc = T.ai, T.rc


def _alert_state(tmp_path: Path, extra: list[str]):
    code, s, sql = T.run_import(tmp_path, extra, args=T.MAIL_ARGS)
    assert code == 0, s
    c = T.fresh_db(tmp_path / "d1.sqlite")
    c.executescript(sql.read_text())
    rows = c.execute(
        "SELECT s.status, ic.verdict, ic.mail_ok FROM alert_subscriptions s JOIN alert_import_consent ic ON ic.sub_id = s.id"
    ).fetchall()
    return s, sql, c, rows


def test_default_policy_holds_no_consent_alerts_without_any_mail(tmp_path):
    s, _sql, _c, rows = _alert_state(tmp_path, [])
    st = s["stats"]
    assert st["alert_policy"] == "hold"
    assert st["alerts_pending_confirm_mail"] == 0 and st["alerts_held_no_consent"] == 1
    none_rows = [r for r in rows if r[1] == "none"]
    assert none_rows and all(r[0] == "pending" and r[2] == 0 for r in none_rows)
    assert all(r[2] == 0 for r in rows)  # no row is allowed a confirm mail


def test_consented_only_policy_also_sends_nothing(tmp_path):
    s, _sql, _c, rows = _alert_state(tmp_path, ["--alert-policy", "consented_only"])
    assert s["stats"]["alerts_pending_confirm_mail"] == 0
    assert all(r[0] == "pending" and r[2] == 0 for r in rows if r[1] == "none")


def test_carry_policy_activates_no_consent_alerts_and_reimport_converges(tmp_path):
    # first import with the default (hold), then the client decides 'carry': the re-import upgrades the held rows
    _s, _sql, c, before = _alert_state(tmp_path, [])
    assert any(r == ("pending", "none", 0) for r in before)
    code, s2, sql2 = T.run_import(
        tmp_path,
        ["--alert-policy", "carry"],
        args=T.MAIL_ARGS,
    )
    assert code == 0 and s2["stats"]["alerts_carried_no_consent"] == 1
    for _ in range(2):
        c.executescript(sql2.read_text())
    after = c.execute(
        "SELECT s.status, ic.verdict, ic.mail_ok FROM alert_subscriptions s JOIN alert_import_consent ic ON ic.sub_id = s.id WHERE ic.verdict = 'none'"
    ).fetchall()
    assert after and all(r[0] == "active" and r[2] == 0 for r in after)
    # an explicit Consent = 0 is never carried
    assert all(
        r[0] != "active"
        for r in c.execute(
            "SELECT s.status FROM alert_subscriptions s JOIN alert_import_consent ic ON ic.sub_id = s.id WHERE ic.verdict = 'refused'"
        )
    )


def test_confirm_mail_only_with_explicit_flag(tmp_path):
    s, *_ = _alert_state(tmp_path, ["--alert-confirm-mail"])
    assert s["stats"]["alerts_pending_confirm_mail"] == 1


def test_reconcile_counts_legacy_pending_recruiters_granted(tmp_path):
    rec = T._recruiters(tmp_path)
    code, s, sql = T.run_import(
        tmp_path, args=["--site", "ie", "--recruiters-csv", str(rec)]
    )
    assert code == 0 and s["stats"]["employers_legacy_pending_granted"] == 1
    db = tmp_path / "d1.sqlite"
    c = T.fresh_db(db)
    c.executescript(sql.read_text())
    c.close()
    rc_code = rc.main(
        [
            "--site",
            "ie",
            "--recruiters-csv",
            str(rec),
            "--d1-sqlite",
            str(db),
            "--out",
            str(tmp_path / "r.json"),
        ]
    )
    import json

    rep = json.loads((tmp_path / "r.json").read_text())
    assert rep["totals"]["legacy_pending_recruiters_granted"] == 1
    assert rc_code in (
        0,
        1,
    )  # gate result depends on other checks; the count is what this test pins


def _cv_args(cv_dir: Path, extra: list[str] | None = None) -> list[str]:
    a = list(T.IE_ARGS)
    a[a.index("--cv-dir") + 1] = str(cv_dir)
    return a + ["--skip-cross-site-gate"] + (extra or [])  # single-site fixture; not a cross-site test


def test_cv_never_linked_by_bare_file_name(tmp_path):
    flat = tmp_path / "flat"
    flat.mkdir()
    shutil.copy(
        T.F / "cvs/ie/5001/ana_cv.pdf", flat / "ana_cv.pdf"
    )  # named as CVName, but no CandidatePK path
    code, s = ai.run(_cv_args(flat))
    assert (
        code == 0 and s["stats"]["cv_found"] == 0 and s["stats"]["cv_not_supplied"] >= 1
    )


def test_cv_index_joins_on_candidate_pk_and_refuses_ambiguous(tmp_path):
    d = tmp_path / "cvs"
    d.mkdir()
    shutil.copy(T.F / "cvs/ie/5001/ana_cv.pdf", d / "a.pdf")
    shutil.copy(T.F / "cvs/ie/5001/ana_cv.pdf", d / "shared.pdf")
    idx = tmp_path / "index.csv"
    # 5001 -> a.pdf (clean); 5006 and 5003 both claim shared.pdf (ambiguous); a UK row is ignored on IE
    idx.write_text(
        "SiteTag,CandidatePK,path\nIE,5001,a.pdf\nIE,5006,shared.pdf\nIE,5003,shared.pdf\nUK,5001,shared.pdf\n"
    )
    code, s = ai.run(_cv_args(d, ["--cv-index", str(idx)]))
    assert code == 0
    st = s["stats"]
    assert st["cv_found"] == 1 and st["cv_ambiguous"] == 2
    assert {a["candidate_id"] for a in s["cv_ambiguous"]} == {"5003", "5006"}


def test_cv_layout_several_files_for_one_candidate_refused(tmp_path):
    d = tmp_path / "cvs"
    (d / "ie" / "5001").mkdir(parents=True)
    shutil.copy(T.F / "cvs/ie/5001/ana_cv.pdf", d / "ie/5001/one.pdf")
    (d / "ie/5001/two.pdf").write_bytes(b"%PDF-1.4\n% other\n%%EOF\n")
    code, s = ai.run(_cv_args(d))
    assert code == 0 and s["stats"]["cv_found"] == 0 and s["stats"]["cv_ambiguous"] == 1
