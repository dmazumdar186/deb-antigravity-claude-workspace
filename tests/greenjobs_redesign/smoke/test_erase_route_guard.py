"""smoke.check_erase_route_guarded: negative security probes for the staff-only POST /api/admin/candidates/erase.

Offline: every HTTP answer comes from an in-process fake transport; nothing is sent to staging or production.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(
    0, str(ROOT / "execution/gtm_client_workflows/greenjobs_redesign/deploy")
)
import smoke  # noqa: E402

SHA = "0123456789abcdef0123456789abcdef01234567"
SECRETS = {"access_client_id": "cid", "access_client_secret": "csec"}
ACCESS_LOGIN = "https://team.cloudflareaccess.com/cdn-cgi/access/login/x"


@pytest.fixture()
def cfg():
    return json.loads(
        (
            ROOT
            / "execution/gtm_client_workflows/greenjobs_redesign/deploy/environments.json"
        ).read_text(encoding="utf-8")
    )


class Fake:
    """Answers the erase route: `anon` for requests without service-token headers, `svc` for those with them.
    Each is a status int, a Resp, or an exception to raise."""

    def __init__(self, anon=403, svc=403):
        self.anon, self.svc, self.calls = anon, svc, []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, dict(headers), body))
        assert urlsplit(url).path == smoke.ERASE_PATH
        ans = self.svc if "CF-Access-Client-Id" in headers else self.anon
        if isinstance(ans, BaseException):
            raise ans
        if isinstance(ans, smoke.Resp):
            return ans
        code = "forbidden" if ans == 403 else "x"
        return smoke.Resp(ans, {}, json.dumps({"error": code}).encode())


def probe(cfg, fake, env="staging", mode="full", secrets=SECRETS):
    s = smoke.Smoke(cfg, env, mode, SHA, transport=fake, secrets=dict(secrets))
    s.check_erase_route_guarded()
    return {c["name"]: c for c in s.checks}


def statuses(by, prefix):
    return {n: c["status"] for n, c in by.items() if n.startswith(prefix)}


def test_403_passes_both_probes(cfg):
    by = probe(cfg, Fake(anon=403, svc=403))
    assert set(statuses(by, "erase_refused_unauthenticated").values()) == {"pass"}
    assert statuses(by, "erase_refused_service_token") == {
        "erase_refused_service_token[ie]": "pass",
        "erase_refused_service_token[uk]": "pass",
    }


def test_401_anonymous_passes(cfg):
    by = probe(cfg, Fake(anon=401))
    assert by["erase_refused_unauthenticated[ie]"]["status"] == "pass"


def test_access_login_redirect_passes(cfg):
    by = probe(cfg, Fake(anon=smoke.Resp(302, {"location": ACCESS_LOGIN})))
    c = by["erase_refused_unauthenticated[ie]"]
    assert c["status"] == "pass" and "Access login" in c["detail"]


def test_redirect_elsewhere_fails(cfg):
    by = probe(
        cfg,
        Fake(
            anon=smoke.Resp(302, {"location": "https://evil.example/cloudflareaccess"})
        ),
    )
    assert by["erase_refused_unauthenticated[ie]"]["status"] == "fail"


def test_404_passes_as_absent(cfg):
    by = probe(cfg, Fake(anon=404, svc=404))
    for site in ("ie", "uk"):
        for name in ("erase_refused_unauthenticated", "erase_refused_service_token"):
            c = by[f"{name}[{site}]"]
            assert c["status"] == "pass" and c["detail"].startswith("absent"), c


@pytest.mark.parametrize("status", [200, 201, 204, 500, 503])
def test_2xx_or_5xx_fails_anonymous(cfg, status):
    by = probe(cfg, Fake(anon=status))
    assert by["erase_refused_unauthenticated[ie]"]["status"] == "fail"
    assert f"HTTP {status}" in by["erase_refused_unauthenticated[ie]"]["detail"]


@pytest.mark.parametrize("status", [200, 401, 500])
def test_service_token_must_be_exactly_403(cfg, status):
    by = probe(cfg, Fake(anon=403, svc=status))
    assert by["erase_refused_service_token[ie]"]["status"] == "fail"


def test_timeout_fails(cfg):
    by = probe(
        cfg, Fake(anon=TimeoutError("mock timeout"), svc=TimeoutError("mock timeout"))
    )
    assert by["erase_refused_unauthenticated[ie]"]["status"] == "fail"
    assert by["erase_refused_service_token[ie]"]["status"] == "fail"
    assert "HTTP 0" in by["erase_refused_unauthenticated[ie]"]["detail"]


def test_read_only_skips_service_token_probe_but_runs_anonymous(cfg):
    fake = Fake(anon=403)
    by = probe(cfg, fake, env="production", mode="read_only", secrets=SECRETS)
    assert statuses(by, "erase_refused_service_token") == {}
    assert by["erase_refused_unauthenticated[ie]"]["status"] == "pass"
    assert by["erase_refused_unauthenticated[uk]"]["status"] == "pass"
    assert fake.calls and not any(
        "CF-Access-Client-Id" in h or "CF-Access-Client-Secret" in h
        for _, _, h, _ in fake.calls
    )


def test_full_without_service_token_fails_loud(cfg):
    by = probe(cfg, Fake(), secrets={})
    assert by["erase_refused_service_token[ie]"]["status"] == "fail"


def test_body_names_nobody_and_can_never_reach_apply(cfg):
    fake = Fake()
    probe(cfg, fake)
    assert fake.calls
    for method, _url, headers, body in fake.calls:
        assert method == "POST"
        data = json.loads(body)
        assert data["email"].endswith(".invalid.example") or data["email"].split("@")[
            1
        ].endswith(".example")
        assert data["email"] == "smoke-nobody@invalid.example"
        assert (
            "confirm_token" not in data
            and "apply" not in data
            and "account_id" not in data
        )
        assert data.get("mode") == "preview"
        assert "Cf-Access-Jwt-Assertion" not in headers and "Cookie" not in headers
        if "CF-Access-Client-Id" not in headers:  # anonymous probe: no CSRF Origin, no Idempotency-Key
            assert "Origin" not in headers and "Idempotency-Key" not in headers


def test_service_token_403_forbidden_passes_as_staff_check(cfg):
    by = probe(cfg, Fake(svc=smoke.Resp(403, {}, b'{"error":"forbidden"}')))
    c = by["erase_refused_service_token[ie]"]
    assert c["status"] == "pass" and "staff check" in c["detail"]


@pytest.mark.parametrize("body", [b'{"error":"csrf"}', b'{"error":"idempotency_key_required"}', b"", b"<html>"])
def test_service_token_403_other_code_fails_staff_check_not_reached(cfg, body):
    by = probe(cfg, Fake(svc=smoke.Resp(403, {}, body)))
    c = by["erase_refused_service_token[ie]"]
    assert c["status"] == "fail" and c["detail"].startswith("staff check not reached")


def test_service_token_probe_passes_csrf_and_idempotency_gates(cfg):
    fake = Fake()
    probe(cfg, fake)
    svc = [(u, h) for _, u, h, _ in fake.calls if "CF-Access-Client-Id" in h]
    assert len(svc) == 2
    for url, h in svc:
        u = urlsplit(url)
        assert h["Origin"] == f"{u.scheme}://{u.netloc}"
        assert smoke.uuid.UUID(h["Idempotency-Key"]).version == 4
    assert len({h["Idempotency-Key"] for _, h in svc}) == 2  # fresh per call
    again = Fake()
    probe(cfg, again)
    keys2 = {h["Idempotency-Key"] for _, _, h, _ in again.calls if "CF-Access-Client-Id" in h}
    assert keys2.isdisjoint({h["Idempotency-Key"] for _, h in svc})  # and per run


def test_no_confirm_token_ever_sent(cfg):
    for svc in (403, 404, 500):
        fake = Fake(anon=403, svc=svc)
        probe(cfg, fake)
        for _, _, h, body in fake.calls:
            assert b"confirm_token" not in body and "confirm_token" not in json.dumps(h).lower()


def test_secret_values_never_in_details(cfg):
    by = probe(cfg, Fake(anon=500, svc=500))
    for c in by.values():
        assert "csec" not in c["detail"] and "cid" not in c["detail"]


def test_registered_in_run_for_read_only(cfg):
    cfg["envs"]["production"].pop("smoke_origins", None)
    calls = []
    s = smoke.Smoke(
        cfg, "production", "read_only", SHA, transport=lambda *a: smoke.Resp(404, {})
    )
    s.check_erase_route_guarded = lambda: calls.append(1)  # type: ignore[method-assign]
    for name in dir(s):
        if name.startswith("check_") and name != "check_erase_route_guarded":
            setattr(s, name, lambda *a, **k: None)
    s.run()
    assert calls == [1]
