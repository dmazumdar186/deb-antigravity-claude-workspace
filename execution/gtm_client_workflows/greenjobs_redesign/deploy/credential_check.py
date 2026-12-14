"""GreenJobs credential inventory: which existing secret names are visible, and what each can do. Read-only.

description: Probe every candidate secret name for each canonical release role (credential_map.json) and report
    OK / WRONG_NAME / WRONG_TOKEN / NO_PERMISSION / MISSING, so a missing or misnamed secret is found before a
    deploy, not one deploy at a time (operator, 14 Dec 2026). Never prints a value.
inputs: --scope LABEL, --require ROLE..., --json PATH; env: every candidate name in credential_map.json.
outputs: markdown table on stdout (and $GITHUB_STEP_SUMMARY when set); optional JSON file; read-only HTTP GETs to
    the Cloudflare API, the staging board's /api/admin path and Telegram getMe. Exit 0, or 1 when a --require role
    is not OK.

Statuses:
  OK            a candidate is present and its read-only probe passed
  WRONG_NAME    present only under a name the consuming workflow does not read (fix the mapping, not the settings)
  WRONG_TOKEN   an Access client id is present but is not the service token the target's Access policy admits
                (14 Dec: the smoke id ended ...cef5702, the staging-gj policy admits only ...c88cef8)
  NO_PERMISSION present, but the probe was refused (a permission the operator must grant)
  MISSING       no candidate name is present in this job's scope (repo-level, or the job's environment)
Evidence holds names, HTTP status codes and the public last 7 chars of an Access client id only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except (
    ImportError
):  # CI runners may lack python-dotenv; there the workflow sets the env, so nothing is lost
    pass

HERE = Path(__file__).resolve().parent
MAP = HERE / "credential_map.json"
CF = "https://api.cloudflare.com/client/v4"


def http_status(url: str, headers: dict[str, str], timeout: float = 15.0) -> int:
    """GET without following redirects; return the status (0 on network failure)."""

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):  # noqa: D401
            return None

    req = urllib.request.Request(
        url, headers={"User-Agent": "gj-credential-check", **headers}
    )
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (
        Exception
    ) as e:  # network failure is reported as status 0; the URL can hold a token, so log the type only
        print(f"credential_check: request failed ({type(e).__name__})", file=sys.stderr)
        return 0


def id_tail(cid: str) -> str:
    return cid.replace(".access", "")[-7:]


def probe_cf_token(token: str, cfg: dict, get=http_status) -> tuple[bool, str]:
    acct = cfg["account_id"]
    h = {"Authorization": f"Bearer {token}"}
    checks = {"verify": f"{CF}/user/tokens/verify"}
    for name, path in cfg["cf_probes"].items():
        checks[name] = f"{CF}/accounts/{acct}/{path}"
    res = {k: get(u, h) for k, u in checks.items()}
    return all(v == 200 for v in res.values()), " ".join(
        f"{k}={v}" for k, v in res.items()
    )


def probe_access(cid: str, sec: str, cfg: dict, get=http_status) -> tuple[bool, str]:
    s = get(
        cfg["access_probe_url"],
        {"CF-Access-Client-Id": cid, "CF-Access-Client-Secret": sec},
    )
    # Access answers 302 (login) or 401/403 for a bad token; a valid, Worker-listed token gets 2xx.
    return 200 <= s < 300, f"id=...{id_tail(cid)} board_admin={s}"


def probe_bearer(token: str, url: str, get=http_status) -> tuple[bool, str]:
    s = get(url, {"Authorization": f"Bearer {token}"})
    return s == 200, f"status={s}"


def probe_telegram(token: str, get=http_status) -> tuple[bool, str]:
    s = get(f"https://api.telegram.org/bot{token}/getMe", {})
    return s == 200, f"getMe={s}"


def check(env: dict[str, str], cfg: dict, get=http_status) -> list[dict]:
    rows = []
    for role in cfg["roles"]:
        kind, read_by = role["probe"], set(role.get("read_by", []))
        tried, ok_names, refused, wrong_token = [], [], [], []
        if kind == "access_pair":
            expect = role.get("expect_id_tail")
            for cid_n, sec_n in role["candidates"]:
                cid = env.get(cid_n, "")
                if expect and cid and id_tail(cid) != expect:
                    tried.append(
                        f"{cid_n}: id=...{id_tail(cid)}, policy admits ...{expect}"
                    )
                    wrong_token.append(cid_n)
                    continue
                if not (cid and env.get(sec_n)):
                    tried.append(f"{cid_n}+{sec_n}: absent")
                    continue
                ok, ev = probe_access(cid, env[sec_n], cfg, get)
                tried.append(f"{cid_n}+{sec_n}: {ev}")
                (ok_names if ok else refused).append(cid_n)
        else:
            for n in role["candidates"]:
                v = env.get(n, "")
                if not v:
                    tried.append(f"{n}: absent")
                    continue
                if kind == "cf_token":
                    ok, ev = probe_cf_token(v, cfg, get)
                elif kind == "bearer":
                    ok, ev = probe_bearer(v, role["url"], get)
                elif kind == "telegram":
                    ok, ev = probe_telegram(v, get)
                else:  # presence
                    ok, ev = True, "present"
                tried.append(f"{n}: {ev}")
                (ok_names if ok else refused).append(n)
        if ok_names:
            status = "OK" if (not read_by or read_by & set(ok_names)) else "WRONG_NAME"
        elif refused:
            status = "NO_PERMISSION"
        elif wrong_token:
            status = "WRONG_TOKEN"
        else:
            status = "MISSING"
        rows.append(
            {
                "role": role["role"],
                "status": status,
                "usable": ok_names,
                "evidence": tried,
            }
        )
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="GreenJobs credential inventory (read-only)"
    )
    ap.add_argument("--scope", default="repo")
    ap.add_argument("--require", nargs="*", default=[])
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    cfg = json.loads(MAP.read_text(encoding="utf-8"))
    rows = check(dict(os.environ), cfg)
    lines = [
        f"## Credential inventory ({a.scope} scope)",
        "",
        "| role | status | usable names | evidence |",
        "|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['role']} | {r['status']} | {', '.join(r['usable']) or '-'} | {'; '.join(r['evidence'])} |"
        )
    text = "\n".join(lines) + "\n"
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)
    if a.json:
        Path(a.json).write_text(
            json.dumps({"scope": a.scope, "rows": rows}, indent=1), encoding="utf-8"
        )
    unknown = [r for r in a.require if r not in {row["role"] for row in rows}]
    bad = [
        r["role"] for r in rows if r["role"] in a.require and r["status"] != "OK"
    ] + unknown
    if bad:
        print(f"REQUIRED ROLES NOT OK: {', '.join(bad)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
