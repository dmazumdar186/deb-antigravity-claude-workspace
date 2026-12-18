"""Read-only SELECT runner against GreenJobs prod D1 (refuses anything but SELECT)."""

import json, os, sys, urllib.request

DB = "80afd052-3b92-419e-8ad9-b5b3d8fc445b"
sql = open(sys.argv[1]).read().strip()
assert sql.upper().startswith("SELECT"), "read-only: SELECT only"
url = f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}/d1/database/{DB}/query"
req = urllib.request.Request(
    url,
    data=json.dumps({"sql": sql}).encode(),
    method="POST",
    headers={
        "Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"],
        "Content-Type": "application/json",
    },
)
d = json.load(urllib.request.urlopen(req))
rows = d["result"][0]["results"]
if len(sys.argv) > 2:
    json.dump(rows, open(sys.argv[2], "w"), indent=1)
print(json.dumps(rows)[:4000])
