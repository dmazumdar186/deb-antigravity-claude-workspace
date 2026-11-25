"""record is bound to the project fact register and answer map (offline; tmp repo root)."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from execution.infrastructure import redteam_gate as g  # noqa: E402

FACTS = {"facts": [{"id": "F1", "statement": "Alerts are held.", "topics": ["alert"],
                    "contradicts": [r"alerts? (are|is) (on|live)"], "source": "x:1", "since": "2020-01-01"}]}
AMAP = {"project": "acme", "questions": [{"qid": "q1", "date": "2026-11-20", "text": "Could you send the full data export for both sites?",
         "answered": True, "answers": [{"sid": "s1", "author": "paul", "date": "2026-11-21", "quote": "We cannot send a full export.",
         "method": "jev", "confidence": 0.9, "status": "mapped"}]}], "segments": []}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / "evals" / "acme").mkdir(parents=True)
    (tmp_path / "evals" / "acme" / "facts.json").write_text(json.dumps(FACTS), encoding="utf-8")
    (tmp_path / ".tmp" / "answer_map" / "acme").mkdir(parents=True)
    (tmp_path / ".tmp" / "answer_map" / "acme" / "answer_map.json").write_text(json.dumps(AMAP), encoding="utf-8")
    monkeypatch.setattr(g, "REPO_ROOT", tmp_path)
    from execution.infrastructure import fact_register as fr
    monkeypatch.setattr(fr, "EVALS_ROOT", tmp_path / "evals")
    return tmp_path


def draft(repo, name, body):
    p = repo / "acme_out" / name
    p.parent.mkdir(exist_ok=True)
    p.write_text(body, encoding="utf-8")
    return p


def test_contradiction_and_reask_refuse(repo):
    p = draft(repo, "m.txt", "Subject: x\n\nHi,\n\nJob alerts are on now.\n1. Could you send the full data export for both sites?\n\nThanks,\n")
    reasons = g.project_check_reasons(p, None, None)
    assert any("contradicts F1" in r for r in reasons) and any("re-ask" in r for r in reasons)


def test_clean_draft_and_unrelated_project_pass(repo):
    assert g.project_check_reasons(draft(repo, "ok.txt", "Subject: x\n\nHi,\n\nAlerts stay held.\n\nThanks,\n"), None, None) == []
    other = repo / "elsewhere.txt"
    other.write_text("Job alerts are on.", encoding="utf-8")
    assert g.project_check_reasons(other, "Other client", None) == []  # no slug in path/subject
    assert g.project_check_reasons(other, None, "acme")  # explicit --project binds it


def test_subject_names_project(repo):
    other = repo / "x.txt"
    other.write_text("Job alerts are on.", encoding="utf-8")
    assert g.project_check_reasons(other, "ACME: status", None)


def test_broken_register_refuses(repo):
    (repo / "evals" / "acme" / "facts.json").write_text("{bad", encoding="utf-8")
    p = draft(repo, "m.txt", "Alerts stay held.")
    assert any("fact register broken" in r for r in g.project_check_reasons(p, None, None))


def test_format_lint_runs_for_every_project(repo):
    other = repo / "anywhere.txt"
    other.write_text("Subject: hi\n\nHi Bob,\n\n- a dash bullet\n\nThanks,\nName\n", encoding="utf-8")
    reasons = g.project_check_reasons(other, "Unrelated client", None)
    assert any("dash_bullet" in r for r in reasons) and any("signature_block" in r for r in reasons)


def test_new_deliverables_folder_without_register_refuses(repo, monkeypatch):
    d = repo / "deliverables" / "newclient_site_2026-12-01" / "EMAIL.txt"
    d.parent.mkdir(parents=True)
    d.write_text("Subject: x\n\nHi,\n\n1. All good.\n\nThanks,\n", encoding="utf-8")
    monkeypatch.setattr(g, "_new_project_folder", lambda p: "newclient_site_2026-12-01")
    assert any("has no fact register" in r for r in g.project_check_reasons(d, None, None))
    monkeypatch.setattr(g, "_new_project_folder", lambda p: None)  # pre-2026-11-25 folder: universal checks only
    assert g.project_check_reasons(d, None, None) == []


def test_new_project_folder_detection_untracked_is_new(repo):
    d = repo / "deliverables" / "fresh" / "x.txt"
    d.parent.mkdir(parents=True)
    d.write_text("x", encoding="utf-8")
    assert g._new_project_folder(d) == "fresh"  # not in git -> new -> must have a register
    assert g._new_project_folder(repo / "x.txt") is None
