"""Offline tests: classification must keep repliers, interest (incl. 0), mid-sequence, never-sent completed."""
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("m", Path(__file__).resolve().parents[1] / "execution/lead_sourcing/instantly_free_lead_space.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
C = {"c1": {"status": 1}, "c2": {"status": 2}}
TS = "2026-11-01T00:00:00Z"
def k(**l): return m.classify(dict({"campaign": "c1"}, **l), C)[0]
def test_cases():
    assert k(status=3, timestamp_last_contact=TS) == "A"
    assert k(status=3, timestamp_last_contact=TS, email_reply_count=1) == "KEEP"
    assert k(status=3, timestamp_last_contact=TS, lt_interest_status=0) == "KEEP"   # out-of-office = 0
    assert k(status=3) == "KEEP"                                                    # completed, never sent
    assert k(status=3, timestamp_last_contact=TS, status_summary={"domain_complete": True}) == "KEEP"
    assert k(status=-1) == "A" and k(status=-2) == "A" and k(status=-3) == "A"
    assert k(status=-1, email_reply_count=2) == "KEEP"
    assert k(status=1) == "B"
    assert k(status=1, status_summary={"lastStep": {"stepID": "x"}}) == "KEEP"      # mid-sequence
    assert k(status=1, campaign="c2") == "KEEP"                                     # campaign not active
    assert k(status=1, timestamp_last_contact=TS) == "KEEP"
    assert k(status=1, campaign="other") == "KEEP"                                  # not my campaign
    assert k(status=2) == "KEEP"
def test_csv_injection():
    assert m.csv_cell("=HYPERLINK()") == "'=HYPERLINK()" and m.csv_cell("-5") == "-5"

def test_eligibility():
    camps = {"done": {"status": 3, "name": "x"}, "dead": {"status": 1, "name": "y"}, "live": {"status": 1, "name": "z"},
             "over": {"status": 1, "name": "w"}, "jt": {"status": 3, "name": "DM_Jacob Tyler"}}
    TS = "t"
    L = ([{"campaign": "done", "status": 3}] +
         [{"campaign": "dead", "status": 1, "timestamp_last_contact": TS}] * 50 +
         [{"campaign": "live", "status": 1, "timestamp_last_contact": TS, "email_reply_count": 1}] * 5 + [{"campaign": "live", "status": 1}] * 95 +
         [{"campaign": "over", "status": 3, "timestamp_last_contact": TS, "email_reply_count": 1}] * 9 + [{"campaign": "over", "status": 1, "timestamp_last_contact": TS}] +
         [{"campaign": "jt", "status": 3}])
    e = m.campaign_eligibility(L, camps, 0.001, 0.25, r"jacob|tyler|taylor")
    assert e["done"]["prune"] and e["dead"]["why"] == "active_low_reply" and not e["live"]["prune"]
    assert e["over"]["why"] == "active_almost_over" and e["jt"]["why"] == "excluded_by_name"

if __name__ == "__main__":
    test_cases(); test_csv_injection(); test_eligibility(); print("PASS")
