"""R19: the candidate's own Node unit tests run with a minimal environment and scrubbed output."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "execution" / "gtm_client_workflows" / "greenjobs_redesign"))
import matrix_run as mr  # noqa: E402
import matrix_signin as ms  # noqa: E402

SECRET = "s3cr3t-runner-value-0123456789"


class Rec:
    def __init__(self):
        self.rows, self.notes = [], []

    def check(self, name, ok, detail=""):
        self.rows.append((name, bool(ok), detail))
        return bool(ok)


def test_env_is_an_allowlist():
    env = ms.node_test_env({"PATH": "/bin", "HOME": "/h", "CF_API_TOKEN": SECRET, "GITHUB_TOKEN": SECRET, "FOO": "bar"})
    assert env == {"PATH": "/bin", "HOME": "/h", "NODE_ENV": "test"}


def test_scrub_replaces_runner_values_but_not_allowlisted_or_short_ones():
    src = {"CF_API_TOKEN": SECRET, "PATH": "/usr/local/bin", "SHORT": "abc"}
    out = ms.scrub_env_values(f"token {SECRET} path /usr/local/bin abc", src)
    assert SECRET not in out and "<CF_API_TOKEN>" in out
    assert "/usr/local/bin" in out and "abc" in out


def _payload(tmp_path, body):
    d = tmp_path.joinpath(*ms.PAYLOAD_TESTS)
    d.mkdir(parents=True)
    (d / "probe.test.mjs").write_text(body)
    return tmp_path


@pytest.mark.skipif(not __import__("shutil").which("node"), reason="node not installed")
def test_candidate_test_cannot_see_a_runner_secret(tmp_path, monkeypatch):
    """Positive proof on real input: a candidate test that asserts the secret is absent passes."""
    monkeypatch.setenv("GJ_FAKE_SECRET", SECRET)
    monkeypatch.setattr(mr, "_PAYLOAD", _payload(tmp_path, (
        "import test from 'node:test';\nimport assert from 'node:assert';\n"
        "test('no runner secret', () => { assert.equal(process.env.GJ_FAKE_SECRET, undefined); });\n")))
    rec = Rec()
    ms.payload_node_tests(rec, ("probe.test.mjs",), required=("no runner secret",))
    assert rec.rows and all(ok for _, ok, _ in rec.rows), rec.rows


@pytest.mark.skipif(not __import__("shutil").which("node"), reason="node not installed")
def test_a_failing_candidate_test_cannot_print_a_runner_value_into_the_detail(tmp_path, monkeypatch):
    """A candidate that knows a value (hard-coded here) and prints it still cannot get it into a check detail."""
    monkeypatch.setenv("GJ_FAKE_SECRET", SECRET)
    monkeypatch.setattr(mr, "_PAYLOAD", _payload(tmp_path, (
        "import test from 'node:test';\n"
        f"test('leak', () => {{ console.error('{SECRET}'); throw new Error('{SECRET}'); }});\n")))
    rec = Rec()
    ms.payload_node_tests(rec, ("probe.test.mjs",))
    assert any(not ok for _, ok, _ in rec.rows)
    assert all(SECRET not in d for _, _, d in rec.rows)
