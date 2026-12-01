"""GreenJobs switch day: mint Resend API keys and write them straight into Cloudflare Worker secrets.

description: Uses GreenJobs' full-access Resend key (the one that created the domains via
  ops/resend_domains.py) to create one sending-access API key per Worker secret and pipes each
  token on stdin into `wrangler secret put` for the production Worker, so no human ever sees a key.
  After a confirmed put it deletes OLDER keys with the same name, so re-runs converge to one key per
  name. If the put fails, the just-created key is deleted and the run exits non-zero (no orphan key).
  Webhook signing secrets: Resend's GET /webhooks/{id} returns `signing_secret`, so the secrets of the
  existing webhooks to the transactional and list endpoints are read and put the same way (no webhook is
  created: a missing webhook prints the exact manual step).
  Domain scope: Resend's `domain_id` takes ONE domain. A spec that needs one domain gets a restricted
  key; both specs here need two (.ie + .co.uk; MAIL_FROM_IE/UK, LIST_FROM_*), so they get unrestricted
  sending_access (a .ie-only key would fail every UK send).
  --check (default) is read-only: lists keys (names only), domains, webhooks, and whether the Worker
  exists (`wrangler secret list`; before the first deploy, switch-day row 2, it does not: reported, not
  an error). Nothing is ever printed that contains a key, token or secret. Spend 0.00 (keys are free).
inputs: [--check | --live --env production] [--only NAME]
  env: GREENJOBS_RESEND_TOKEN (GreenJobs' full-access Resend key); CLOUDFLARE_API_TOKEN,
  CLOUDFLARE_ACCOUNT_ID (wrangler reads them; `npm ci` in platform_worker once)
outputs: stdout report (names, ids, statuses only); exit 0 ok, 1 failure (fail loud), 2 refused
  (--live without --env production, Worker missing or unknown, admin token cannot list keys)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # dpa_guard

import dpa_guard  # noqa: E402

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # cloud sessions carry env vars only
    pass

API = "https://api.resend.com"
ROOT = Path(__file__).resolve().parents[4]
PW = "execution/gtm_client_workflows/greenjobs_redesign/platform_worker"
WRANGLER = [
    "npx",
    "--no-install",
    f"--prefix={PW}",
    "wrangler",
]  # pinned (package-lock.json)
WCFG = ["--config", f"{PW}/wrangler.toml", "--env", "production"]
WEBHOOK_BASE = "https://www.greenjobs.ie/api/mail/events"


@dataclass(frozen=True)
class KeySpec:
    secret: str
    name: str
    domains: tuple[
        str, ...
    ]  # one domain -> restricted key; more -> unrestricted sending_access


@dataclass(frozen=True)
class HookSpec:
    secret: str
    endpoint: str


KEYS = (
    KeySpec(
        "RESEND_API_KEY",
        "greenjobs-transactional",
        ("send.greenjobs.ie", "send.greenjobs.co.uk"),
    ),
    KeySpec(
        "RESEND_ALERTS_API_KEY",
        "greenjobs-alerts-list-stream",
        ("alerts.greenjobs.ie", "alerts.greenjobs.co.uk"),
    ),
)
HOOKS = (
    HookSpec("RESEND_WEBHOOK_SECRET", f"{WEBHOOK_BASE}/transactional"),
    HookSpec("RESEND_ALERTS_WEBHOOK_SECRET", f"{WEBHOOK_BASE}/list"),
)

Http = Callable[[str, str, "dict | None"], dict]
Runner = Callable[[list[str], "str | None"], tuple[int, str]]
SECRET_RE = re.compile(r"\b(re|whsec)_[A-Za-z0-9_\-+/=]+")


class ResendError(RuntimeError):
    pass


def scrub(text: str, extra: tuple[str, ...] = ()) -> str:
    """Remove every Resend key / webhook secret (and any known secret value) from free text, mask emails."""
    for v in extra:
        if v:
            text = text.replace(v, "[redacted]")
    return dpa_guard.scrub(SECRET_RE.sub(lambda m: m.group(1) + "_[redacted]", text))


def admin_token() -> str:
    return os.environ.get("GREENJOBS_RESEND_TOKEN") or "proxy-injected"


def urllib_http(method: str, path: str, body: dict | None = None) -> dict:
    token = admin_token()
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "greenjobs-ops/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise ResendError(
            scrub(f"resend {method} {path}: HTTP {exc.code} {detail}", (token,))
        ) from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ResendError(
            scrub(f"resend {method} {path}: {getattr(exc, 'reason', exc)}", (token,))
        ) from None


def subprocess_runner(argv: list[str], stdin: str | None = None) -> tuple[int, str]:
    try:
        p = subprocess.run(
            argv,
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=ROOT,
            timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, f"{type(e).__name__}: {e}"
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def list_all(http: Http, path: str) -> list[dict]:
    """Every item of a Resend list endpoint (cursor pagination: limit + after, until has_more is false)."""
    out: list[dict] = []
    after = None
    for _ in range(100):  # ceiling: 10,000 items
        q = {"limit": 100, **({"after": after} if after else {})}
        page = http("GET", f"{path}?{urllib.parse.urlencode(q)}", None)
        data = page.get("data") or []
        out.extend(data)
        if not page.get("has_more") or not data:
            return out
        after = data[-1]["id"]
    raise ResendError(f"resend {path}: more than 100 pages, refusing to guess")


def worker_state(run: Runner) -> tuple[str, str]:
    """('exists'|'missing'|'unknown', detail) from a read-only `wrangler secret list`."""
    code, out = run(WRANGLER + ["secret", "list", *WCFG], None)
    if code == 0:
        names: list = []
        for m in re.finditer(
            r"\[", out
        ):  # skip "[WARNING]"-style prefixes before the JSON array (audit 1 Dec)
            try:
                names = [
                    s.get("name")
                    for s in json.loads(out[m.start() : out.rfind("]") + 1])
                ]
                break
            except (ValueError, AttributeError):
                continue
        return (
            "exists",
            f"{len(names)} secret(s): {', '.join(sorted(n for n in names if n)) or '-'}",
        )
    if re.search(r"10007|does not exist|not found|could not be found", out, re.I):
        return (
            "missing",
            "the production Worker is not deployed yet (first deploy is switch-day row 2)",
        )
    return "unknown", scrub(out.strip())[-300:]


def put_secret(run: Runner, name: str, value: str) -> tuple[bool, str]:
    code, out = run(WRANGLER + ["secret", "put", name, *WCFG], value)
    ok = (
        code == 0
    )  # the exit code is the contract; wrangler's wording can change (audit 1 Dec)
    return (
        ok,
        scrub(out.strip(), (value,))[-300:],
    )  # scrub BEFORE truncating, or a cut secret leaks its tail


def find_hook(hooks: list[dict], endpoint: str) -> tuple[dict | None, str]:
    match = [h for h in hooks if h.get("endpoint") == endpoint]
    if not match:
        return None, "missing"
    if len(match) > 1:
        return (
            None,
            f"{len(match)} webhooks on this endpoint (ambiguous: delete all but one in the Resend dashboard)",
        )
    return match[0], f"{match[0].get('id')} ({match[0].get('status')})"


def manual_hook_step(h: HookSpec) -> str:
    return (
        f"MANUAL: in GreenJobs' Resend team, Webhooks, add endpoint {h.endpoint} (email events), then re-run "
        f"this script with --live --env production --only {h.secret}; or copy its signing secret into "
        f"`$WR secret put {h.secret} $WCFG` at the prompt"
    )


def check(http: Http, run: Runner, out=print) -> int:
    try:
        keys = list_all(http, "/api-keys")
    except ResendError as e:
        out(
            f"admin token: cannot list API keys ({e}); it is not a full-access key of GreenJobs' team"
        )
        return 2
    out(f"admin token: lists API keys ({len(keys)} in team): full access confirmed")
    for k in KEYS:
        same = [x for x in keys if x.get("name") == k.name]
        out(
            f"key {k.name}: {len(same)} existing"
            + (f" (ids {', '.join(x['id'] for x in same)})" if same else "")
        )
    rc = 0
    try:
        doms = {d.get("name"): d for d in list_all(http, "/domains")}
        for k in KEYS:
            for name in k.domains:
                d = doms.get(name)
                out(
                    f"domain {name}: "
                    + (f"{d.get('id')} {d.get('status')}" if d else "MISSING")
                )
                rc = rc or (0 if d else 1)
    except ResendError as e:
        out(f"domains: FAILED {e}")
        rc = 1
    try:
        hooks = list_all(http, "/webhooks")
        out(
            f"webhooks API: available ({len(hooks)} webhook(s)); GET /webhooks/{{id}} returns the signing secret"
        )
        for h in HOOKS:
            _, desc = find_hook(hooks, h.endpoint)
            out(f"webhook {h.endpoint}: {desc}")
    except ResendError as e:
        out(f"webhooks API: not available ({e}); the two webhook secrets stay manual")
    state, detail = worker_state(run)
    out(f"worker greenjobs-platform (production): {state.upper()}: {detail}")
    out("mode: check (read-only); spend 0.00")
    return rc


def rotate_key(
    http: Http, run: Runner, k: KeySpec, doms: dict[str, dict], out=print
) -> bool:
    body: dict = {"name": k.name, "permission": "sending_access"}
    if len(k.domains) == 1:
        d = doms.get(k.domains[0])
        if not d:
            out(f"{k.secret}: domain {k.domains[0]} missing in Resend, not created")
            return False
        body["domain_id"] = d["id"]
    older = [x["id"] for x in list_all(http, "/api-keys") if x.get("name") == k.name]
    created = http("POST", "/api-keys", body)
    new_id, token = created.get("id"), created.get("token") or ""
    if not new_id or not token:
        out(f"{k.secret}: Resend returned no key id/token")
        return False
    ok, detail = put_secret(run, k.secret, token)
    token = ""  # drop the only reference as soon as it is in the Worker
    if not ok:
        try:
            http("DELETE", f"/api-keys/{new_id}", None)
            out(
                f"{k.secret}: secret put FAILED ({detail}); new key {new_id} deleted (no orphan)"
            )
        except ResendError as e:
            out(
                f"{k.secret}: secret put FAILED ({detail}); deleting new key {new_id} ALSO FAILED ({e}): delete it in the Resend dashboard"
            )
        return False
    out(
        f"{k.secret}: new key {k.name} {new_id} ({'restricted to ' + k.domains[0] if 'domain_id' in body else 'sending_access, all team domains'}) -> Worker secret ok"
    )
    good = True
    for old in older:
        try:
            http("DELETE", f"/api-keys/{old}", None)
            out(f"{k.secret}: older key {old} deleted")
        except ResendError as e:
            out(f"{k.secret}: older key {old} NOT deleted ({e}); re-run to converge")
            good = False
    return good


def put_hook(
    http: Http, run: Runner, h: HookSpec, hooks: list[dict] | None, out=print
) -> bool:
    if hooks is None:
        out(f"{h.secret}: webhooks API not available. {manual_hook_step(h)}")
        return False
    hook, desc = find_hook(hooks, h.endpoint)
    if hook is None:
        out(f"{h.secret}: webhook {desc}. {manual_hook_step(h)}")
        return False
    secret = http("GET", f"/webhooks/{hook['id']}", None).get("signing_secret") or ""
    if len(secret) < 16:
        out(
            f"{h.secret}: Resend returned no signing secret for webhook {hook['id']}. {manual_hook_step(h)}"
        )
        return False
    ok, detail = put_secret(run, h.secret, secret)
    out(
        f"{h.secret}: webhook {hook['id']} signing secret -> Worker secret "
        + ("ok" if ok else f"FAILED ({detail})")
    )
    return ok


def live(http: Http, run: Runner, only: str | None, out=print) -> int:
    state, detail = worker_state(run)
    if state != "exists":
        out(
            f"refused: Worker {state} ({detail}); --live runs after switch-day row 2 (first deploy)"
        )
        return 2
    try:
        list_all(http, "/api-keys")
    except ResendError as e:
        out(f"refused: admin token cannot list API keys ({e})")
        return 2
    keys = [k for k in KEYS if only in (None, k.secret)]
    hooks_wanted = [h for h in HOOKS if only in (None, h.secret)]
    if only and not keys and not hooks_wanted:
        out(
            f"refused: --only {only} is not one of {', '.join(s.secret for s in KEYS + HOOKS)}"
        )
        return 2
    ok = True
    try:
        doms = {d.get("name"): d for d in list_all(http, "/domains")}
        for k in keys:
            try:  # one failing key must not stop the others (audit 1 Dec)
                ok = rotate_key(http, run, k, doms, out) and ok
            except ResendError as e:
                out(f"FAILED {k.secret}: {e}")
                ok = False
        hooks: list[dict] | None
        try:
            hooks = list_all(http, "/webhooks") if hooks_wanted else []
        except ResendError as e:
            out(f"webhooks API: {e}")
            hooks = None
        for h in hooks_wanted:
            try:
                ok = put_hook(http, run, h, hooks, out) and ok
            except ResendError as e:
                out(f"FAILED {h.secret}: {e}")
                ok = False
    except ResendError as e:
        out(f"FAILED: {e}")
        ok = False
    out("mode: live; spend 0.00 (Resend API keys and webhooks are free)")
    return 0 if ok else 1


def main(
    argv: list[str] | None = None,
    http: Http = urllib_http,
    run: Runner = subprocess_runner,
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="read-only report (default)")
    ap.add_argument(
        "--live", action="store_true", help="create keys and write Worker secrets"
    )
    ap.add_argument("--env", choices=["production"], help="required with --live")
    ap.add_argument("--only", help="one secret name, e.g. RESEND_ALERTS_API_KEY")
    args = ap.parse_args(argv)
    if args.live and args.check:
        ap.error("--check and --live are exclusive")
    if not args.live:
        return check(http, run)
    if args.env != "production":
        print("refused: --live needs --env production")
        return 2
    return live(http, run, args.only)


if __name__ == "__main__":
    sys.exit(main())
