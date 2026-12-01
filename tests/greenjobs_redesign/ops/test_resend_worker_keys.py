"""resend_worker_keys.py: keys go Resend -> Worker secret via stdin only; failures leave no orphan; re-runs converge."""

from __future__ import annotations

import itertools

import pytest

import resend_worker_keys as R

TOK = "re_FAKEtoken"
WH = "whsec_FAKEsigningsecret123"


class FakeResend:
    def __init__(self, keys=None, hooks=None, fail_list=False):
        self.keys = list(keys or [])
        self.hooks = (
            hooks
            if hooks is not None
            else [
                {"id": "wh-t", "endpoint": R.HOOKS[0].endpoint, "status": "enabled"},
                {"id": "wh-l", "endpoint": R.HOOKS[1].endpoint, "status": "enabled"},
            ]
        )
        self.domains = [
            {"id": f"d-{n}", "name": n, "status": "verified"}
            for k in R.KEYS
            for n in k.domains
        ]
        self.fail_list, self.calls, self.seq = fail_list, [], itertools.count(1)
        self.tokens: list[str] = []

    def __call__(self, method, path, body):
        self.calls.append((method, path, body))
        base = path.split("?")[0]
        if method == "GET" and base == "/api-keys":
            if self.fail_list:
                raise R.ResendError("resend GET /api-keys: HTTP 401 restricted_api_key")
            return {
                "has_more": False,
                "data": [{"id": k["id"], "name": k["name"]} for k in self.keys],
            }
        if method == "GET" and base == "/domains":
            return {"has_more": False, "data": self.domains}
        if method == "GET" and base == "/webhooks":
            return {"has_more": False, "data": self.hooks}
        if method == "GET" and base.startswith("/webhooks/"):
            return {"id": base.rsplit("/", 1)[1], "signing_secret": WH + base[-1]}
        if method == "POST" and base == "/api-keys":
            n = next(self.seq)
            tok = f"{TOK}{n}"
            self.tokens.append(tok)
            self.keys.append({"id": f"new-{n}", "name": body["name"]})
            return {"id": f"new-{n}", "token": tok}
        if method == "DELETE" and base.startswith("/api-keys/"):
            kid = base.rsplit("/", 1)[1]
            self.keys = [k for k in self.keys if k["id"] != kid]
            return {}
        raise AssertionError(f"unexpected {method} {path}")


class FakeRunner:
    def __init__(self, worker="exists", put_ok=True):
        self.worker, self.put_ok, self.calls, self.secrets = worker, put_ok, [], {}

    def __call__(self, argv, stdin):
        self.calls.append((list(argv), stdin))
        if argv[4:6] == ["secret", "list"]:
            if self.worker == "exists":
                return 0, '[{"name": "BUILD_TOKEN", "type": "secret_text"}]'
            return (
                1,
                "X [ERROR] This Worker does not exist on your account. [code: 10007]",
            )
        if argv[4:6] == ["secret", "put"]:
            if not self.put_ok:
                return 1, f"X [ERROR] Authentication error echoing {stdin}"
            self.secrets[argv[6]] = stdin
            return 0, f"Success! Uploaded secret {argv[6]}"
        raise AssertionError(argv)


def run(capsys, http, runner, *argv):
    rc = R.main(list(argv), http=http, run=runner)
    o = capsys.readouterr()
    return rc, o.out + o.err


def assert_no_secret(text, http, runner):
    for t in http.tokens + [WH]:
        assert t not in text
    assert "re_FAKE" not in text and "whsec_FAKE" not in text
    for argv, _ in runner.calls:
        assert not any("re_" in a or "whsec_" in a for a in argv)


def test_check_is_read_only_and_reports_missing_worker(capsys):
    http, runner = FakeResend(
        keys=[{"id": "k1", "name": "greenjobs-transactional"}]
    ), FakeRunner(worker="missing")
    rc, out = run(capsys, http, runner)
    assert rc == 0
    assert all(m == "GET" for m, _, _ in http.calls)
    assert "MISSING" in out and "not deployed yet" in out
    assert "key greenjobs-transactional: 1 existing" in out
    assert "domain send.greenjobs.co.uk: d-send.greenjobs.co.uk verified" in out
    assert "webhooks API: available" in out


def test_check_admin_token_without_list_access(capsys):
    rc, out = run(capsys, FakeResend(fail_list=True), FakeRunner())
    assert rc == 2 and "not a full-access key" in out


def test_live_refused_when_worker_missing(capsys):
    http, runner = FakeResend(), FakeRunner(worker="missing")
    rc, out = run(capsys, http, runner, "--live", "--env", "production")
    assert rc == 2 and "refused" in out
    assert not [c for c in http.calls if c[0] != "GET"]
    assert not [a for a, _ in runner.calls if "put" in a]


def test_live_needs_env_production(capsys):
    rc, out = run(capsys, FakeResend(), FakeRunner(), "--live")
    assert rc == 2


def test_live_puts_keys_and_webhook_secrets_via_stdin_only(capsys):
    http, runner = FakeResend(), FakeRunner()
    rc, out = run(capsys, http, runner, "--live", "--env", "production")
    assert rc == 0, out
    assert set(runner.secrets) == {
        "RESEND_API_KEY",
        "RESEND_ALERTS_API_KEY",
        "RESEND_WEBHOOK_SECRET",
        "RESEND_ALERTS_WEBHOOK_SECRET",
    }
    assert runner.secrets["RESEND_API_KEY"] in http.tokens
    posts = [b for m, p, b in http.calls if m == "POST"]
    assert all(
        b["permission"] == "sending_access" and "domain_id" not in b for b in posts
    )  # 2 domains each
    assert_no_secret(out, http, runner)


def test_single_domain_spec_gets_domain_id(capsys, monkeypatch):
    monkeypatch.setattr(
        R,
        "KEYS",
        (
            R.KeySpec(
                "RESEND_API_KEY", "greenjobs-transactional", ("send.greenjobs.ie",)
            ),
        ),
    )
    http, runner = FakeResend(), FakeRunner()
    rc, _ = run(
        capsys,
        http,
        runner,
        "--live",
        "--env",
        "production",
        "--only",
        "RESEND_API_KEY",
    )
    assert rc == 0
    assert [b for m, _, b in http.calls if m == "POST"][0][
        "domain_id"
    ] == "d-send.greenjobs.ie"


def test_failed_put_deletes_new_key_and_exits_nonzero(capsys):
    http, runner = FakeResend(
        keys=[{"id": "old", "name": "greenjobs-transactional"}]
    ), FakeRunner(put_ok=False)
    rc, out = run(
        capsys,
        http,
        runner,
        "--live",
        "--env",
        "production",
        "--only",
        "RESEND_API_KEY",
    )
    assert rc == 1
    assert ("DELETE", "/api-keys/new-1", None) in http.calls
    assert [k["id"] for k in http.keys] == ["old"]  # no orphan, old key untouched
    assert "deleted (no orphan)" in out
    assert_no_secret(out, http, runner)  # the runner echoed the token in its error


def test_rerun_converges_to_one_key_per_name(capsys):
    http, runner = (
        FakeResend(
            keys=[
                {"id": "old1", "name": "greenjobs-alerts-list-stream"},
                {"id": "other", "name": "Production"},
            ]
        ),
        FakeRunner(),
    )
    for _ in range(2):
        rc, out = run(
            capsys,
            http,
            runner,
            "--live",
            "--env",
            "production",
            "--only",
            "RESEND_ALERTS_API_KEY",
        )
        assert rc == 0, out
        same = [k for k in http.keys if k["name"] == "greenjobs-alerts-list-stream"]
        assert len(same) == 1
    assert [k["id"] for k in http.keys] == ["other", "new-2"]
    assert_no_secret(out, http, runner)


def test_missing_webhook_prints_manual_step(capsys):
    http, runner = FakeResend(hooks=[]), FakeRunner()
    rc, out = run(
        capsys,
        http,
        runner,
        "--live",
        "--env",
        "production",
        "--only",
        "RESEND_WEBHOOK_SECRET",
    )
    assert rc == 1 and "MANUAL:" in out and R.HOOKS[0].endpoint in out
    assert not [c for c in http.calls if c[0] in ("POST", "DELETE")]


@pytest.mark.parametrize(
    "text", ["HTTP 401 key re_abc123XYZ bad", "secret whsec_abcDEF/+= leaked"]
)
def test_scrub_removes_secrets(text):
    s = R.scrub(text)
    assert "abc" not in s and "[redacted]" in s


def test_put_secret_scrubs_before_truncating_and_trusts_exit_code():
    """Audit 1 Dec: a secret straddling the 300-char window must not leak its tail; exit 0 without 'Success' is ok."""
    secret = "re_" + "Z" * 60
    out = "x" * 250 + secret + "y" * 20
    ok, msg = R.put_secret(lambda cmd, inp: (0, out), "RESEND_API_KEY", secret)
    assert ok is True
    assert "ZZZZZZZZ" not in msg


def test_worker_state_parses_json_after_warning_prefix():
    out = '[WARNING] something\n[{"name": "A", "type": "secret_text"}, {"name": "B", "type": "secret_text"}]'
    state, detail = R.worker_state(lambda cmd, inp: (0, out))
    assert state == "exists" and detail.startswith("2 secret(s)")
