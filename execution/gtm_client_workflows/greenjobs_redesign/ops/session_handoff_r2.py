"""Hand a minted staging-gj Access session to the cd-staging job through the staging R2 bucket, encrypted, single use.

Directive: directives/gtm_client_workflows/mint_staging_sessions.md
description: Cloud operator sessions cannot write GitHub secrets (the proxy answers 403 on every secrets path), so
  mint_staging_sessions.py --sink r2 seals each session here and puts it at gj-ci-sessions/<role>.bin in the
  staging-gj bucket; the deploy-staging job runs `fetch`, which decrypts, checks the 2 h expiry, writes a 0600 file
  and DELETES the object. Key: HKDF-SHA256 over the staging BUILD_TOKEN (cloud env GREENJOBS_STAGING_BUILD_TOKEN =
  GitHub secret GREENJOBS_STAGING_BUILD_TOKEN, exposed to the job as GREENJOBS_SMOKE_BUILD_TOKEN), random salt and
  nonce per blob; AES-256-GCM; role + expiry bound in the AAD. Transport: the pinned wrangler
  (`r2 object put/get/delete --remote`), the route release_ledger_r2.py uses; values only in 0600 temp files.
inputs: fetch --role staff|nonstaff --out PATH (CI side). seal/upload are called by mint_staging_sessions.py.
outputs: fetch writes PATH (0600) or nothing. Never prints a value. Exit 0 file written; 3 no session file, fail
  closed (missing / expired / undecryptable object, missing key or token, non-staging account or bucket refused,
  wrangler failure or timeout, delete failed after get): identity cases stay BLOCKED; 2 only argparse usage errors.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

BUCKET = "greenjobs-cvs-staging"  # environments.json staging-gj "r2"; never a production bucket
PREFIX = "gj-ci-sessions"
TTL_S = 2 * 3600
MAGIC = b"GJS1"
KEY_ENVS = ("GREENJOBS_STAGING_BUILD_TOKEN", "GREENJOBS_SMOKE_BUILD_TOKEN")
TOKEN_ENVS = ("GREENJOBS_STAGING_GJ_CLOUDFLARE_API_TOKEN", "CLOUDFLARE_API_TOKEN")
ACCOUNT_ENVS = ("GREENJOBS_STAGING_GJ_CLOUDFLARE_ACCOUNT_ID",)
STAGING_ACCOUNT = "6b0991735e0b119bf486ac8a99291402"
ROLES = ("staff", "nonstaff")
WRANGLER_TIMEOUT_S = 120
# Only these reach wrangler: no build token, Access secrets or other job secrets in the child env.
CHILD_ENV_KEEP = (
    "PATH", "HOME", "USER", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT", "APPDATA", "USERPROFILE",
    "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy",
    "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE",
    "npm_config_cache", "XDG_CONFIG_HOME", "WRANGLER_SEND_METRICS", "CI",
)
SESSION_RE = re.compile(r"^[A-Za-z0-9._-]{20,8192}$")
PROD_BUCKETS = {"greenjobs-cvs", "greenjobs-backups"}
PAYLOAD_ROOT = Path(
    os.environ.get("GREENJOBS_PAYLOAD_DIR") or Path(__file__).resolve().parents[4]
)
WORKER_DIR = (
    PAYLOAD_ROOT / "execution/gtm_client_workflows/greenjobs_redesign/platform_worker"
)
WRANGLER = ["npx", "--no-install", f"--prefix={WORKER_DIR}", "wrangler"]

Runner = Callable[[list[str], dict], int]


class HandoffError(Exception):
    pass


def _first(names: tuple[str, ...], env: dict) -> str:
    return next((env[n] for n in names if env.get(n)), "")


def key_secret(env: dict | None = None) -> bytes:
    s = _first(KEY_ENVS, os.environ if env is None else env)
    if len(s) < 16:
        raise HandoffError("no shared key: set " + " or ".join(KEY_ENVS))
    return s.encode("utf-8")


def _aad(role: str, exp: int) -> bytes:
    return f"{PREFIX}/{role}|exp={exp}".encode()


def _derive(secret: bytes, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    return HKDF(
        algorithm=hashes.SHA256(), length=32, salt=salt, info=b"gj-ci-sessions v1"
    ).derive(secret)


def seal(value: str, role: str, secret: bytes, now: float | None = None) -> bytes:
    """MAGIC | exp (10 ascii digits) | salt 16 | nonce 12 | AES-GCM(ciphertext+tag); AAD binds role and exp."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if role not in ROLES or not SESSION_RE.match(value):
        raise HandoffError("refused: bad role or session shape")
    exp = int(now if now is not None else time.time()) + TTL_S
    salt, nonce = os.urandom(16), os.urandom(12)
    pt = json.dumps({"role": role, "exp": exp, "v": value}).encode()
    ct = AESGCM(_derive(secret, salt)).encrypt(nonce, pt, _aad(role, exp))
    return MAGIC + b"%010d" % exp + salt + nonce + ct


def unseal(blob: bytes, role: str, secret: bytes, now: float | None = None) -> str:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if (
        len(blob) < 4 + 10 + 16 + 12 + 16
        or blob[:4] != MAGIC
        or not blob[4:14].isdigit()
    ):
        raise HandoffError("not a session blob")
    exp = int(blob[4:14])
    salt, nonce, ct = blob[14:30], blob[30:42], blob[42:]
    try:
        pt = json.loads(
            AESGCM(_derive(secret, salt)).decrypt(nonce, ct, _aad(role, exp))
        )
    except (InvalidTag, ValueError) as e:
        raise HandoffError("undecryptable (wrong key, role or tampered)") from e
    t = time.time() if now is None else now
    if (
        pt.get("role") != role
        or pt.get("exp") != exp
        or t >= exp
        or exp - t > TTL_S + 60
    ):
        raise HandoffError("expired or out-of-window")
    v = pt.get("v", "")
    if not isinstance(v, str) or not SESSION_RE.match(v):
        raise HandoffError("bad session shape")
    return v


def object_key(role: str) -> str:
    return f"{BUCKET}/{PREFIX}/{role}.bin"


def cf_env(env: dict | None = None) -> dict:
    """Minimal child env for wrangler: PATH/HOME/proxy/CA vars plus the staging token and account only."""
    src = dict(os.environ if env is None else env)
    tok = _first(TOKEN_ENVS, src)
    acct = _first(ACCOUNT_ENVS, src) or STAGING_ACCOUNT
    if not tok:
        raise HandoffError("no Cloudflare token: set " + " or ".join(TOKEN_ENVS))
    if acct != STAGING_ACCOUNT:
        raise HandoffError("refused: account is not the staging-gj account")
    child = {k: src[k] for k in CHILD_ENV_KEEP if src.get(k)}
    child["CLOUDFLARE_API_TOKEN"], child["CLOUDFLARE_ACCOUNT_ID"] = tok, acct
    return child


def run_cmd(argv: list[str], env: dict) -> int:
    """Run wrangler; a hang past WRANGLER_TIMEOUT_S raises HandoffError (callers fail closed)."""
    try:
        p = subprocess.run(
            argv,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=WRANGLER_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired as e:
        raise HandoffError(f"wrangler timed out after {WRANGLER_TIMEOUT_S}s") from e
    if p.returncode:  # wrangler output never holds the object body (it goes to --file)
        tail = (p.stderr or p.stdout or "").strip().splitlines()[-2:]
        print("  wrangler: " + " | ".join(tail)[:300], file=sys.stderr)
    return p.returncode


def require_wrangler(env: dict, runner: Runner | None = None) -> None:
    """Fail before a sign-in code is mailed: without the pinned wrangler the minted session cannot be stored."""
    if (runner or run_cmd)(WRANGLER + ["--version"], env):
        raise HandoffError(f"wrangler is not installed: run npm ci in {WORKER_DIR}")


def _r2(op: str, role: str, path: Path | None = None) -> list[str]:
    bucket = object_key(role).split("/", 1)[0]
    if bucket in PROD_BUCKETS or bucket != BUCKET:
        raise HandoffError("refused: not the staging bucket")
    argv = WRANGLER + ["r2", "object", op, object_key(role)]
    if path is not None:
        argv += ["--file", str(path)]
    if op == "put":
        argv += ["--content-type", "application/octet-stream"]
    return argv + ["--remote"]


def _write_0600(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def upload(
    session_file: Path, role: str, runner: Runner = run_cmd, env: dict | None = None
) -> int:
    """Seal the session read from session_file and put it in R2. Returns the exp stamp (raises on failure)."""
    value = session_file.read_text(encoding="utf-8").strip()
    blob = seal(value, role, key_secret(env))
    del value
    td = Path(tempfile.mkdtemp(prefix="gj_r2_"))
    try:
        p = td / "blob"
        _write_0600(p, blob)
        if runner(_r2("put", role, p), cf_env(env)) != 0:
            raise HandoffError("R2 put failed")
        return int(blob[4:14])
    finally:
        shutil.rmtree(td, ignore_errors=True)


def fetch(
    role: str,
    out: Path,
    runner: Runner = run_cmd,
    env: dict | None = None,
    now: float | None = None,
) -> int:
    """Get, delete (single use, whatever the outcome), decrypt, check expiry, write out (0600). 0 ok, 3 none.

    Fail closed: any guard refusal, wrangler failure or timeout, or a failed delete returns 3 with no file."""
    if out.exists():
        out.unlink()
    try:
        secret, child = key_secret(env), cf_env(env)
    except HandoffError as e:
        print(f"[{role}] {e}; no session file", file=sys.stderr)
        return 3
    td = Path(tempfile.mkdtemp(prefix="gj_r2_"))
    try:
        p = td / "blob"
        try:
            got = runner(_r2("get", role, p), child)
        except HandoffError as e:
            print(f"[{role}] {e}; no session file", file=sys.stderr)
            return 3
        if got != 0 or not p.exists():
            print(f"[{role}] no R2 session object; no session file", file=sys.stderr)
            return 3
        blob = p.read_bytes()
        try:
            deleted = runner(_r2("delete", role), child) == 0
        except HandoffError:
            deleted = False
        if not deleted:  # single use is not guaranteed: refuse to stage it
            print(
                f"::error::[{role}] R2 session object delete failed (it expires in <= 2 h); no session file",
                file=sys.stderr,
            )
            return 3
        try:
            value = unseal(blob, role, secret, now)
        except HandoffError as e:
            print(
                f"[{role}] R2 session rejected: {e}; no session file", file=sys.stderr
            )
            return 3
        old = os.umask(0o077)
        try:
            _write_0600(out, (value + "\n").encode())
        finally:
            os.umask(old)
        del value
        print(f"[{role}] session staged from R2 (object deleted)")
        return 0
    finally:
        shutil.rmtree(td, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--role", choices=ROLES, required=True)
    f.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    return fetch(a.role, Path(a.out))


if __name__ == "__main__":
    sys.exit(main())
