"""G67: the client's company registration number renders on the invoice."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "execution" / "finance"))
import invoice_render as ir  # noqa: E402

INV = {
    "client": {"name": "GreenJobs", "reg": "615983"},
    "number": "T-1",
    "issue_date": "2026-12-07",
    "currency": "USD",
    "items": [{"description": "Work", "unit_price": "10"}],
}


def test_client_reg_rendered():
    assert "Reg. No. 615983" in ir.render_html(ir.compute(INV))


def test_issuer_has_no_client_reg():
    assert "reg" not in ir.ISSUER
