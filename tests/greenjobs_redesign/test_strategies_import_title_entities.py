"""3 Dec switch: Strategies exports job titles HTML-escaped; the importer stores plain text."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "execution" / "gtm_client_workflows" / "greenjobs_redesign"))
import strategies_import as si  # noqa: E402


class _Ctx:
    def __getattr__(self, name):
        return lambda *a, **k: None


def test_title_entities_are_decoded(monkeypatch):
    monkeypatch.setattr(si, "rescued", lambda *a, **k: None)
    t = si.rescue_title({"title": "Senior Civil Engineer – Building &amp; Infrastructure", "company_name": "Gaia"}, _Ctx(), "x")
    assert t == "Senior Civil Engineer – Building & Infrastructure"
    assert si.rescue_title({"title": "R&amp;D &#39;Lead&#39;"}, _Ctx(), "x") == "R&D 'Lead'"
