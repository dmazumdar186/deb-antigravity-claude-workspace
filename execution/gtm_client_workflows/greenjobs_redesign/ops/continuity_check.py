"""GreenJobs continuity checker: everything that can expire or lapse and silently stop the platform.

description: Read-only sweep (GET / TLS handshake / S3 GET-list only; never sends, posts, deletes or spends) of
  every clock that can run out: the Cloudflare API token (and whether it can read Access), the domain
  registrations (RDAP; greenjobs.ie has no public RDAP), the TLS certificates served on www and apex of both
  boards, the Resend send.* domains, the GitHub Actions billing state of greenjobs-ci, the freshness of the
  daily D1 backup and the hourly monitor state in R2, and the Workers Paid plan. One line per check with
  status OK / WARN (expires within --warn-days, or degraded) / FAIL (expired, stale or broken) / UNKNOWN
  (cannot be read from here; the reason is printed). Secrets are never printed: only statuses, dates, counts.
inputs: [--json] [--warn-days 30] [--ie-expiry YYYY-MM-DD] [--account-id ID] [--backup-bucket NAME]
  [--monitor-state BUCKET/KEY] [--only NAME,NAME]
  env GREENJOBS_CF_TOKEN (else CLOUDFLARE_API_TOKEN, else GREENJOBS_CF_TOKEN_B; placeholders skipped, common.cf_token),
  GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID (default GreenJobs' account), GREENJOBS_RESEND_TOKEN (via
  ops/resend_domains.py), R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY / R2_ENDPOINT (S3 API of GreenJobs' account),
  GJ_BACKUP_BUCKET (default greenjobs-backups), `gh` CLI authenticated for the workspace repo.
outputs: stdout one line per check "STATUS  name: detail" (or one JSON object with --json);
  exit 0 all OK, 1 any WARN (no FAIL), 2 any FAIL. UNKNOWN alone does not change the exit code.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import socket
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

try:  # optional locally; the cloud has env vars only
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # no python-dotenv: env vars come from the process environment
    pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common as C  # noqa: E402  (cf_token: placeholder-safe Cloudflare token resolution)
ROOT = HERE.parents[3]
CF_API = "https://api.cloudflare.com/client/v4"
GJ_ACCOUNT = "6b0991735e0b119bf486ac8a99291402"  # GreenJobs' Cloudflare account (not a secret; see the workflows)
REPO = "dmazumdar186/deb-antigravity-claude-workspace"
RDAP_DOMAINS = [
    "greenjobs.co.uk",
    "conservationjobsuk.com",
    "ecologyjobsuk.com",
    "environmentaljobsuk.com",
    "renewableenergyjobsuk.com",
    "windjobsuk.com",
    "solarjobsuk.com",
    "wastejobsuk.com",
    "waterjobsuk.com",
]
TLS_HOSTS = [
    "www.greenjobs.ie",
    "greenjobs.ie",
    "www.greenjobs.co.uk",
    "greenjobs.co.uk",
]
SEND_DOMAINS = ["send.greenjobs.ie", "send.greenjobs.co.uk"]
BACKUP_PREFIX = "d1/"
BACKUP_MAX_H = 26
MONITOR_MAX_H = 3
BILLING_MARKERS = ("payments have failed", "spending limit")
INTERCEPT_MARKERS = (
    "Egress Gateway",
)  # a sandbox TLS-inspecting proxy, not the site's real certificate

OK, WARN, FAIL, UNKNOWN = "OK", "WARN", "FAIL", "UNKNOWN"
RANK = {OK: 0, UNKNOWN: 0, WARN: 1, FAIL: 2}

# Transport: (url, headers, timeout) -> (http_status, body). Status 0 = network error (body = reason).
HttpGet = Callable[[str, dict, float], "tuple[int, bytes]"]


@dataclass
class Result:
    name: str
    status: str
    detail: str


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_ts(s: str) -> datetime:
    s = s.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def days_left(when: datetime, now: datetime) -> float:
    return (when - now).total_seconds() / 86400


def expiry_status(when: datetime, now: datetime, warn_days: int) -> str:
    d = days_left(when, now)
    return FAIL if d <= 0 else WARN if d <= warn_days else OK


def http_get(url: str, headers: dict, timeout: float = 20) -> tuple[int, bytes]:
    req = urllib.request.Request(
        url, headers={"User-Agent": "greenjobs-ops/1.0", **headers}, method="GET"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read() or b""
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        return 0, f"{type(exc).__name__}: {reason}".encode()[:200]


def _json(body: bytes) -> dict:
    try:
        out = json.loads(body or b"{}")
        return out if isinstance(out, dict) else {}
    except ValueError:
        return {}


def _cf_errors(body: bytes) -> str:
    errs = _json(body).get("errors") or []
    return "; ".join(str(e.get("message", e)) for e in errs if isinstance(e, dict))[
        :200
    ]


def _cf_headers() -> dict:
    hit = C.cf_token_source(("GREENJOBS_CF_TOKEN", "CLOUDFLARE_API_TOKEN", "GREENJOBS_CF_TOKEN_B"))
    token = hit[1] if hit else "missing"  # no usable token: verify answers 401 and the check fails loud
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------- 1. Cloudflare API token + Access
def check_cf_token(
    get: HttpGet, account: str, now: datetime, warn_days: int
) -> list[Result]:
    out: list[Result] = []
    code, body = get(f"{CF_API}/user/tokens/verify", _cf_headers(), 20)
    res = _json(body).get("result") or {}
    if code != 200 or not res:
        out.append(
            Result(
                "cf_token",
                FAIL if code in (401, 403) else UNKNOWN,
                f"verify HTTP {code} {_cf_errors(body) or body[:120].decode('utf-8', 'replace')}",
            )
        )
    else:
        exp = res.get("expires_on")
        if res.get("status") != "active":
            out.append(Result("cf_token", FAIL, f"token status {res.get('status')}"))
        elif not exp:
            out.append(Result("cf_token", OK, "active, no expiry"))
        else:
            when = parse_ts(exp)
            out.append(
                Result(
                    "cf_token",
                    expiry_status(when, now, warn_days),
                    f"expires {when:%Y-%m-%d %H:%MZ} ({days_left(when, now):.0f} d left)",
                )
            )
    code, body = get(f"{CF_API}/accounts/{account}/access/apps", _cf_headers(), 20)
    if code == 200:
        n = len(_json(body).get("result") or [])
        out.append(Result("cf_access", OK, f"token reads Access ({n} app(s))"))
    else:
        err = _cf_errors(body) or f"HTTP {code}"
        if "not enabled" in err.lower():
            out.append(Result("cf_access", WARN, err))
        else:
            out.append(Result("cf_access", UNKNOWN, f"HTTP {code}: {err}"))
    return out


# ---------------------------------------------------------------- 2. domain registrations
def rdap_expiry(doc: dict) -> datetime | None:
    for ev in doc.get("events") or []:
        if ev.get("eventAction") == "expiration" and ev.get("eventDate"):
            return parse_ts(ev["eventDate"])
    return None


def check_domains(
    get: HttpGet, now: datetime, warn_days: int, ie_expiry: str | None
) -> list[Result]:
    out: list[Result] = []
    for d in RDAP_DOMAINS:
        code, body = get(
            f"https://rdap.org/domain/{d}", {"Accept": "application/rdap+json"}, 25
        )
        when = rdap_expiry(_json(body)) if code == 200 else None
        if when is None:
            out.append(
                Result(f"domain {d}", UNKNOWN, f"RDAP HTTP {code}, no expiration event")
            )
        else:
            out.append(
                Result(
                    f"domain {d}",
                    expiry_status(when, now, warn_days),
                    f"expires {when:%Y-%m-%d} ({days_left(when, now):.0f} d left)",
                )
            )
    if ie_expiry:
        when = parse_ts(ie_expiry + "T00:00:00Z" if len(ie_expiry) == 10 else ie_expiry)
        out.append(
            Result(
                "domain greenjobs.ie",
                expiry_status(when, now, warn_days),
                f"expires {when:%Y-%m-%d} ({days_left(when, now):.0f} d left, pinned --ie-expiry)",
            )
        )
    else:
        out.append(
            Result(
                "domain greenjobs.ie",
                UNKNOWN,
                "no public .ie RDAP and whois port 43 blocked here: check at Hosting Ireland "
                "(or pass --ie-expiry YYYY-MM-DD)",
            )
        )
    return out


# ---------------------------------------------------------------- 3. TLS certificates
def fetch_cert(host: str, timeout: float = 15) -> dict:
    """Served leaf certificate of host:443 -> {not_after: datetime, issuer: str}. Tunnels through HTTPS_PROXY
    when set (a direct socket in a sandbox may be TLS-inspected). Verification is off on purpose: an
    expired or wrong certificate must still be read and reported, not raise."""
    from cryptography import x509  # local import: only this check needs it

    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if proxy:
        p = urllib.parse.urlsplit(proxy if "://" in proxy else "http://" + proxy)
        sock = socket.create_connection((p.hostname, p.port or 80), timeout=timeout)
        sock.sendall(
            f"CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n".encode()
        )
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = sock.recv(4096)
            if not chunk:
                raise OSError("proxy closed the CONNECT")
            head += chunk
        status_line = head.split(b"\r\n", 1)[0].decode("latin-1")
        if " 200" not in status_line:
            sock.close()
            raise OSError(f"proxy CONNECT refused: {status_line[:80]}")
    else:
        sock = socket.create_connection((host, 443), timeout=timeout)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with ctx.wrap_socket(sock, server_hostname=host) as tls:
        der = tls.getpeercert(binary_form=True)
    cert = x509.load_der_x509_certificate(der)
    issuer = cert.issuer.rfc4514_string()
    org = [a.value for a in cert.issuer if a.oid == x509.NameOID.ORGANIZATION_NAME]
    cn = [a.value for a in cert.issuer if a.oid == x509.NameOID.COMMON_NAME]
    return {
        "not_after": cert.not_valid_after_utc,
        "issuer": " ".join(org + cn) or issuer,
    }


def check_tls(
    fetch: Callable[[str], dict], now: datetime, warn_days: int
) -> list[Result]:
    out: list[Result] = []
    for h in TLS_HOSTS:
        try:
            c = fetch(h)
        except ImportError:
            out.append(
                Result(f"tls {h}", UNKNOWN, "python 'cryptography' not installed")
            )
            continue
        except (OSError, ssl.SSLError) as exc:
            out.append(
                Result(
                    f"tls {h}",
                    UNKNOWN,
                    f"no TLS handshake from here ({type(exc).__name__}: {str(exc)[:80]})",
                )
            )
            continue
        if any(m in c["issuer"] for m in INTERCEPT_MARKERS):
            out.append(
                Result(
                    f"tls {h}",
                    UNKNOWN,
                    f"intercepted by a sandbox proxy ({c['issuer'][:60]})",
                )
            )
            continue
        when = c["not_after"]
        out.append(
            Result(
                f"tls {h}",
                expiry_status(when, now, warn_days),
                f"notAfter {when:%Y-%m-%d %H:%MZ} ({days_left(when, now):.1f} d left), {c['issuer']}",
            )
        )
    return out


# ---------------------------------------------------------------- 4. Resend sending domains
def resend_list_domains() -> list[dict]:
    spec = importlib.util.spec_from_file_location(
        "gj_resend_domains", HERE / "resend_domains.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.list_domains()


def check_resend(lister: Callable[[], list[dict]]) -> list[Result]:
    try:
        doms = {d.get("name"): d for d in lister()}
    except SystemExit as exc:  # resend_domains fails loud with SystemExit(message)
        return [Result(f"resend {d}", UNKNOWN, str(exc)[:160]) for d in SEND_DOMAINS]
    out = []
    for d in SEND_DOMAINS:
        st = (doms.get(d) or {}).get("status")
        if st is None:
            out.append(Result(f"resend {d}", FAIL, "missing from the Resend team"))
        else:
            out.append(
                Result(f"resend {d}", OK if st == "verified" else FAIL, f"status {st}")
            )
    return out


# ---------------------------------------------------------------- 5. GitHub Actions
def gh_api(path: str) -> Any:
    r = subprocess.run(
        ["gh", "api", path],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:160])
    return json.loads(r.stdout or "null")


def check_ci(gh: Callable[[str], Any]) -> list[Result]:
    name = "ci greenjobs-ci"
    try:
        runs = (gh(f"repos/{REPO}/actions/runs?per_page=10") or {}).get(
            "workflow_runs"
        ) or []
        run = next((r for r in runs if r.get("name") == "greenjobs-ci"), None)
        if run is None:
            return [
                Result(name, UNKNOWN, "no greenjobs-ci run among the latest 10 runs")
            ]
        label = f"run {run.get('id')} {run.get('created_at', '')[:16]} {run.get('conclusion') or run.get('status')}"
        if run.get("conclusion") == "success":
            return [Result(name, OK, label)]
        jobs = (gh(f"repos/{REPO}/actions/runs/{run['id']}/jobs") or {}).get(
            "jobs"
        ) or []
        for job in jobs:
            for a in gh(f"repos/{REPO}/check-runs/{job['id']}/annotations") or []:
                msg = str(a.get("message", ""))
                if any(m in msg.lower() for m in BILLING_MARKERS):
                    return [
                        Result(
                            name,
                            WARN,
                            f"{label}: {msg[:200]} (CI runs via the cloud runner; not a production outage)",
                        )
                    ]
        status = OK if run.get("status") != "completed" else WARN
        return [Result(name, status, label)]
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        return [Result(name, UNKNOWN, f"gh api failed: {str(exc)[:120]}")]


# ---------------------------------------------------------------- 6. R2 backups + monitor freshness
class R2S3:
    """Minimal read-only S3 client (path-style) for R2, signed with the workspace's SigV4
    (execution/personal_workflows/prodcraft_medspa/preview/r2.py). GET only."""

    def __init__(self, endpoint: str, access_key: str, secret_key: str):
        self.endpoint, self._ak, self._sk = endpoint.rstrip("/"), access_key, secret_key
        mod_path = (
            ROOT
            / "execution"
            / "personal_workflows"
            / "prodcraft_medspa"
            / "preview"
            / "r2.py"
        )
        spec = importlib.util.spec_from_file_location("gj_r2_sigv4", mod_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self._sign = mod.sigv4_sign

    @classmethod
    def from_env(cls) -> "R2S3":
        need = ["R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_ENDPOINT"]
        missing = [n for n in need if not os.environ.get(n)]
        if missing:
            raise LookupError(f"env missing: {', '.join(missing)}")
        return cls(
            os.environ["R2_ENDPOINT"],
            os.environ["R2_ACCESS_KEY_ID"],
            os.environ["R2_SECRET_ACCESS_KEY"],
        )

    def _get(self, url: str) -> tuple[int, bytes]:
        headers = self._sign("GET", url, {}, b"", self._ak, self._sk, "auto", "s3")
        return http_get(url, headers, 30)

    def list(self, bucket: str, prefix: str) -> tuple[int, list[dict], str]:
        """All objects under prefix (paginated) -> (http_status, [{key, last_modified}], error_code)."""
        items: list[dict] = []
        token = None
        for _ in range(100):
            q = {"list-type": "2", "prefix": prefix}
            if token:
                q["continuation-token"] = token
            qs = "&".join(
                f"{k}={urllib.parse.quote(v, safe='')}" for k, v in sorted(q.items())
            )
            code, body = self._get(f"{self.endpoint}/{bucket}?{qs}")
            if code != 200:
                return code, items, _s3_code(body)
            root = ET.fromstring(body)
            ns = (
                {"s": root.tag.split("}")[0].strip("{")}
                if root.tag.startswith("{")
                else {}
            )
            p = "s:" if ns else ""
            for c in root.findall(f"{p}Contents", ns):
                items.append(
                    {
                        "key": c.findtext(f"{p}Key", "", ns),
                        "last_modified": c.findtext(f"{p}LastModified", "", ns),
                    }
                )
            token = root.findtext(f"{p}NextContinuationToken", None, ns)
            if (
                root.findtext(f"{p}IsTruncated", "false", ns) or ""
            ).lower() != "true" or not token:
                break
        return 200, items, ""

    def get(self, bucket: str, key: str) -> tuple[int, bytes]:
        return self._get(
            f"{self.endpoint}/{bucket}/{urllib.parse.quote(key, safe='/')}"
        )


def _s3_code(body: bytes) -> str:
    try:
        return ET.fromstring(body).findtext(".//Code") or ""
    except ET.ParseError:
        return body[:80].decode("utf-8", "replace")


def check_r2(
    r2_factory: Callable[[], Any], bucket: str, monitor: str, now: datetime
) -> list[Result]:
    try:
        r2 = r2_factory()
    except (LookupError, OSError, ImportError) as exc:
        return [
            Result("backup d1", UNKNOWN, str(exc)),
            Result("monitor state", UNKNOWN, str(exc)),
        ]
    out: list[Result] = []
    # newest d1/<date>.sql
    try:
        code, items, err = r2.list(bucket, BACKUP_PREFIX)
        if code != 200:
            why = (
                "bucket not created yet (production not live)"
                if err == "NoSuchBucket"
                else f"HTTP {code} {err}"
            )
            out.append(Result("backup d1", UNKNOWN, f"{bucket}/{BACKUP_PREFIX}: {why}"))
        elif not items:
            out.append(
                Result(
                    "backup d1",
                    UNKNOWN,
                    f"{bucket}/{BACKUP_PREFIX} empty: not producing yet (production not live)",
                )
            )
        elif not (done := [i for i in items if ".part-" not in i["key"]]):
            # split upload (d1_backup.upload_parts): parts without a manifest are not a backup
            out.append(Result("backup d1", FAIL, f"{bucket}/{BACKUP_PREFIX}: {len(items)} part(s), no manifest or whole backup"))
        else:
            # a part is never the freshness signal: the manifest is written last and is the commit marker
            newest = max(done, key=lambda i: parse_ts(i["last_modified"]))
            age = (now - parse_ts(newest["last_modified"])).total_seconds() / 3600
            out.append(
                Result(
                    "backup d1",
                    FAIL if age > BACKUP_MAX_H else OK,
                    f"newest {newest['key']} {age:.1f} h old (limit {BACKUP_MAX_H} h, {len(items)} object(s))",
                )
            )
    except (OSError, ET.ParseError, ValueError) as exc:
        out.append(Result("backup d1", UNKNOWN, f"list failed: {type(exc).__name__}"))
    # monitor state last_run
    mb, _, mk = monitor.partition("/")
    try:
        code, body = r2.get(mb, mk)
        if code != 200:
            err = _s3_code(body)
            why = (
                "not producing yet (production not live)"
                if err in ("NoSuchKey", "NoSuchBucket")
                else f"HTTP {code} {err}"
            )
            out.append(Result("monitor state", UNKNOWN, f"{monitor}: {why}"))
        else:
            last = _json(body).get("last_run")
            if not last:
                out.append(Result("monitor state", FAIL, f"{monitor} has no last_run"))
            else:
                age = (now - parse_ts(last)).total_seconds() / 3600
                out.append(
                    Result(
                        "monitor state",
                        FAIL if age > MONITOR_MAX_H else OK,
                        f"last_run {age:.1f} h ago (limit {MONITOR_MAX_H} h)",
                    )
                )
    except (OSError, ValueError) as exc:
        out.append(
            Result("monitor state", UNKNOWN, f"read failed: {type(exc).__name__}")
        )
    return out


# ---------------------------------------------------------------- 7. Workers Paid plan
def check_workers_plan(get: HttpGet, account: str) -> list[Result]:
    code, body = get(f"{CF_API}/accounts/{account}/subscriptions", _cf_headers(), 20)
    if code != 200:
        return [
            Result(
                "workers plan",
                UNKNOWN,
                f"subscriptions HTTP {code} (not readable with this token): verify in dashboard",
            )
        ]
    subs = _json(body).get("result") or []
    plans = [
        f"{(s.get('rate_plan') or {}).get('public_name') or (s.get('rate_plan') or {}).get('id')} ({s.get('state')})"
        for s in subs
        if "worker" in json.dumps(s.get("rate_plan") or {}).lower()
        or "worker" in str((s.get("component_values") or "")).lower()
    ]
    if not plans:
        return [
            Result(
                "workers plan",
                WARN,
                f"no Workers subscription among {len(subs)} subscription(s)",
            )
        ]
    bad = [p for p in plans if "(Paid)" not in p and "(Active)" not in p.title()]
    return [Result("workers plan", WARN if bad else OK, ", ".join(plans)[:160])]


# ---------------------------------------------------------------- roll-up
def exit_code(results: list[Result]) -> int:
    return max((RANK[r.status] for r in results), default=0)


def run_all(
    args,
    *,
    get: HttpGet = http_get,
    fetch: Callable[[str], dict] = fetch_cert,
    lister: Callable[[], list[dict]] = resend_list_domains,
    gh: Callable[[str], Any] = gh_api,
    r2_factory: Callable[[], Any] = R2S3.from_env,
    now: datetime | None = None,
) -> list[Result]:
    now = now or now_utc()
    only = set(filter(None, (args.only or "").split(",")))
    checks = {
        "cloudflare": lambda: check_cf_token(get, args.account_id, now, args.warn_days),
        "domains": lambda: check_domains(get, now, args.warn_days, args.ie_expiry),
        "tls": lambda: check_tls(fetch, now, args.warn_days),
        "resend": lambda: check_resend(lister),
        "ci": lambda: check_ci(gh),
        "r2": lambda: check_r2(r2_factory, args.backup_bucket, args.monitor_state, now),
        "workers": lambda: check_workers_plan(get, args.account_id),
    }
    results: list[Result] = []
    for name, fn in checks.items():
        if only and name not in only:
            continue
        try:
            results.extend(fn())
        except Exception as exc:  # a broken check must report, never hide the rest
            results.append(
                Result(
                    name,
                    UNKNOWN,
                    f"check crashed: {type(exc).__name__}: {str(exc)[:100]}",
                )
            )
    return results


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--json", action="store_true", help="one JSON object instead of lines"
    )
    ap.add_argument(
        "--warn-days",
        type=int,
        default=30,
        help="WARN when something expires within N days",
    )
    ap.add_argument(
        "--ie-expiry", help="pinned greenjobs.ie expiry YYYY-MM-DD (no public .ie RDAP)"
    )
    ap.add_argument(
        "--account-id",
        default=os.environ.get("GREENJOBS_PROD_CLOUDFLARE_ACCOUNT_ID") or GJ_ACCOUNT,
    )
    ap.add_argument(
        "--backup-bucket",
        default=os.environ.get("GJ_BACKUP_BUCKET", "greenjobs-backups"),
    )
    ap.add_argument(
        "--monitor-state",
        default="greenjobs-backups/monitor/state.json",
        help="BUCKET/KEY",
    )
    ap.add_argument(
        "--only", help="comma list of: cloudflare,domains,tls,resend,ci,r2,workers"
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.ie_expiry:
        try:
            datetime.strptime(args.ie_expiry, "%Y-%m-%d")
        except ValueError:
            print("--ie-expiry wants YYYY-MM-DD", file=sys.stderr)
            return 2
    results = run_all(args)
    code = exit_code(results)
    if args.json:
        print(
            json.dumps({"exit": code, "checks": [asdict(r) for r in results]}, indent=1)
        )
    else:
        for r in results:
            print(f"{r.status:<7} {r.name}: {r.detail}")
    return code


if __name__ == "__main__":
    sys.exit(main())
