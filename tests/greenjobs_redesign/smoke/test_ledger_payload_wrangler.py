"""release_ledger_r2.py runs from main's _gate checkout but must use the payload's pinned wrangler (15 Dec staging
run 49514778759: unlock failed with `npx canceled due to missing packages` because WORKER_DIR pointed into _gate)."""
import importlib
import sys
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[3] / "execution/gtm_client_workflows/greenjobs_redesign/deploy"
sys.path.insert(0, str(DEPLOY))


def _load(monkeypatch, payload):
    if payload is None:
        monkeypatch.delenv("GREENJOBS_PAYLOAD_DIR", raising=False)
    else:
        monkeypatch.setenv("GREENJOBS_PAYLOAD_DIR", str(payload))
    import release_ledger_r2 as L
    return importlib.reload(L)


def test_wrangler_prefix_follows_payload_dir(monkeypatch, tmp_path):
    L = _load(monkeypatch, tmp_path)
    want = tmp_path.resolve() / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker"
    assert L.WORKER_DIR == want
    assert f"--prefix={want}" in L.WRANGLER
    assert "--no-install" in L.WRANGLER


def test_unset_payload_dir_keeps_own_repo(monkeypatch):
    L = _load(monkeypatch, None)
    assert L.WORKER_DIR == L.ROOT / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker"
    _load(monkeypatch, None)
