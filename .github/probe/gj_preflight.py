"""GreenJobs consolidated release preflight (14 Dec mandate s5). Non-deploying.
Prints secret NAMES, HTTP codes, id tails and yes/no only; never a secret value.
Inputs (env): ALL = toJSON(secrets), VARS = toJSON(vars), SCOPE, ACCESS_URL, PAGES_PROJECT, LEDGER_ENV, WRITE_PROBE, RUN."""
import json, os, re, urllib.error, urllib.request

A = "6b0991735e0b119bf486ac8a99291402"  # environments.json staging-gj account_id (config identifier)
CF = "https://api.cloudflare.com/client/v4"
E = os.environ
ALL = {k: v for k, v in json.loads(E.get("ALL") or "{}").items() if k.lower() != "github_token"}
VARS = json.loads(E.get("VARS") or "{}")
SCOPE = E.get("SCOPE", "?")


def req(method, url, headers=None, data=None):
    r = urllib.request.Request(url, method=method, data=data, headers={"User-Agent": "gj-preflight", **(headers or {})})
    try:
        with urllib.request.urlopen(r, timeout=25) as x:
            return x.status, x.headers.get("content-type", ""), x.read(3000)
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("content-type", ""), e.read(600)
    except Exception as e:  # noqa: BLE001 - probe reports the failure class, never raises
        return "ERR:" + type(e).__name__, "", b""


def cf_codes(body):
    try:
        return ",".join(str(x.get("code")) for x in json.loads(body).get("errors", []))
    except Exception:  # noqa: BLE001
        return ""


print(f"== scope {SCOPE}")
print("secret names:", " ".join(sorted(ALL)) or "(none)")
print("vars:", " ".join(f"{k}={v}" for k, v in sorted(VARS.items()) if k.startswith("GREENJOBS_")) or "(no GREENJOBS_* vars visible)")
for k, v in sorted(ALL.items()):
    if "ACCOUNT_ID" in k:
        print(f"account id {k}: equals pinned GreenJobs account = {'yes' if v.strip() == A else 'no'}")

# Access service-token pairs: id tail + one read-only GET through Access (html 401/403/302 = Access refused it).
url = E.get("ACCESS_URL", "")
for k in sorted(ALL):
    if "ACCESS" in k and k.endswith("CLIENT_ID"):
        tail = ALL[k].split(".")[0][-7:]
        sk = k[: -len("CLIENT_ID")] + "CLIENT_SECRET"
        if sk not in ALL:
            print(f"access {k}: id ...{tail}; no {sk} in this scope")
            continue
        code, ct, _ = req("GET", url, {"CF-Access-Client-Id": ALL[k], "CF-Access-Client-Secret": ALL[sk]}) if url else ("-", "", b"")
        verdict = "PASSED Access" if ("json" in ct) else "refused by Access" if ("html" in ct or code in (302,)) else "unclear"
        print(f"access {k}+{sk}: id ...{tail}; GET {url} -> {code} {ct.split(';')[0]} ({verdict})")

# Cloudflare tokens: read checks + Pages Edit (upload-token) + R2 read; optional R2 write/delete on a scratch key.
proj, lenv, run = E.get("PAGES_PROJECT", ""), E.get("LEDGER_ENV", ""), E.get("RUN", "0")
for k in sorted(ALL):
    if not (k.endswith("TOKEN") and re.search(r"CF|CLOUDFLARE|R2", k)):
        continue
    h = {"Authorization": "Bearer " + ALL[k]}
    out = []
    for label, path in (
        ("verify", "/user/tokens/verify"),
        ("workers", f"/accounts/{A}/workers/scripts"),
        ("d1", f"/accounts/{A}/d1/database"),
        ("pages_edit", f"/accounts/{A}/pages/projects/{proj}/upload-token"),
        ("r2_list", f"/accounts/{A}/r2/buckets"),
        ("r2_read", f"/accounts/{A}/r2/buckets/greenjobs-backups/objects/release/{lenv}/lock.json"),
    ):
        code, _, body = req("GET", CF + path, h)
        out.append(f"{label}={code}" + (f"({cf_codes(body)})" if code != 200 else ""))
    if E.get("WRITE_PROBE") == "1":
        key = f"release/_preflight/{run}-{k}.txt"
        p = f"{CF}/accounts/{A}/r2/buckets/greenjobs-backups/objects/{key}"
        code, _, body = req("PUT", p, {**h, "Content-Type": "text/plain"}, b"gj preflight scratch")
        out.append(f"r2_write={code}" + (f"({cf_codes(body)})" if code != 200 else ""))
        if code == 200:
            dcode, _, _ = req("DELETE", p, h)
            out.append(f"r2_delete={dcode}")
    print(f"cf {k}: " + " ".join(out))
