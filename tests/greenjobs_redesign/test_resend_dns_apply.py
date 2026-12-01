"""ops/resend_dns_apply.py: offline scope guard (only names under the chosen sending domain are ever planned)."""

import json
import sys
from pathlib import Path

import pytest

OPS = (
    Path(__file__).resolve().parents[2]
    / "execution/gtm_client_workflows/greenjobs_redesign/ops"
)
sys.path.insert(0, str(OPS))
import resend_dns_apply as A  # noqa: E402

RECS = [
    {
        "record": "DKIM",
        "type": "TXT",
        "name": "resend._domainkey.alerts",
        "value": "p=ABC",
        "priority": None,
    },
    {
        "record": "SPF",
        "type": "MX",
        "name": "send.alerts",
        "value": "feedback-smtp.eu-west-1.amazonses.com",
        "priority": 10,
    },
    {
        "record": "SPF",
        "type": "TXT",
        "name": "send.alerts",
        "value": "v=spf1 include:amazonses.com ~all",
        "priority": None,
    },
]


def _write(tmp_path, data):
    p = tmp_path / "dns.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_plans_only_the_chosen_domains_under_their_zone(tmp_path):
    p = _write(tmp_path, {"alerts.greenjobs.ie": RECS, "send.greenjobs.ie": RECS[:1]})
    plan = A.planned(p, ["alerts.greenjobs.ie"])
    assert list(plan) == ["greenjobs.ie"]
    names = {r["name"] for r in plan["greenjobs.ie"]}
    assert names == {
        "resend._domainkey.alerts.greenjobs.ie",
        "send.alerts.greenjobs.ie",
    }
    assert not (tmp_path / ".resend_dns_apply_subset.json").exists()


def test_refuses_a_record_outside_the_domain(tmp_path):
    p = _write(tmp_path, {"alerts.greenjobs.ie": [{**RECS[0], "name": "www"}]})
    with pytest.raises(A.Z.InputError):
        A.planned(p, ["alerts.greenjobs.ie"])


def test_refuses_a_domain_missing_from_the_export(tmp_path):
    p = _write(tmp_path, {"alerts.greenjobs.ie": RECS})
    with pytest.raises(A.Z.InputError):
        A.planned(p, ["alerts.greenjobs.co.uk"])
